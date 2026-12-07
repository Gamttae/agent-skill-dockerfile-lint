"""Lint a Dockerfile for the mistakes that make images big, slow, or insecure.

Parses the Dockerfile (line continuations with backslash, full-line
comments ignored) and checks seven rules: unpinned base images,
apt-get without install or cleanup in the same layer, ADD used for
local files, running as root, duplicate CMD/ENTRYPOINT, and copying
the whole build context without a .dockerignore.

Exit codes: 0 = clean, 2 = findings, 1 = usage error.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

APT_CLEANUP = re.compile(r"rm\s+(?:-[rf]+\s+)*/?var/lib/apt/lists", re.IGNORECASE)
APT_UPDATE = re.compile(r"\bapt(?:-get)?\s+update\b", re.IGNORECASE)
APT_INSTALL = re.compile(r"\bapt(?:-get)?\s+install\b", re.IGNORECASE)


def parse_instructions(text: str) -> list[dict]:
    """Join backslash continuations and return one dict per instruction."""
    instructions: list[dict] = []
    current: list[str] = []
    start_line = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not current:
            start_line = number
        if stripped.endswith("\\"):
            current.append(stripped[:-1].rstrip())
            continue
        current.append(stripped)
        joined = " ".join(current)
        current = []
        parts = joined.split(None, 1)
        instructions.append(
            {
                "name": parts[0].upper(),
                "args": parts[1] if len(parts) > 1 else "",
                "line": start_line,
            }
        )
    if current:
        joined = " ".join(current)
        parts = joined.split(None, 1)
        instructions.append(
            {
                "name": parts[0].upper(),
                "args": parts[1] if len(parts) > 1 else "",
                "line": start_line,
            }
        )
    return instructions


def base_image(args: str) -> str:
    """The image name of a FROM instruction, skipping --platform flags."""
    tokens = args.split()
    skip_next = False
    for token in tokens:
        if skip_next:
            skip_next = False
            continue
        if token.startswith("--"):
            if "=" not in token:
                skip_next = True
            continue
        if token.upper() == "AS":
            break
        return token
    return ""


def stage_alias(args: str) -> str:
    """The stage name after AS in a FROM instruction, or ''."""
    tokens = args.split()
    for i, token in enumerate(tokens):
        if token.upper() == "AS" and i + 1 < len(tokens):
            return tokens[i + 1]
    return ""


def image_is_pinned(image: str) -> bool:
    """True when the image has a tag other than :latest, or a digest."""
    if not image or image == "scratch":
        return True
    if "@" in image:
        return True
    name = image.rsplit("/", 1)[-1]
    if ":" not in name:
        return False
    return name.rsplit(":", 1)[-1].lower() != "latest"


def check_dockerfile(text: str, dockerfile_dir: pathlib.Path | None = None) -> list[dict]:
    findings: list[dict] = []
    instructions = parse_instructions(text)

    froms = [i for i in instructions if i["name"] == "FROM"]
    if not froms:
        findings.append(
            {
                "id": "DL001",
                "severity": "error",
                "line": 1,
                "message": "No FROM instruction: every Dockerfile starts with a base image.",
            }
        )
    seen_aliases: set[str] = set()
    for instruction in froms:
        image = base_image(instruction["args"])
        alias = stage_alias(instruction["args"])
        # A FROM that builds on an earlier stage (FROM builder) is not an
        # unpinned image: the stage was defined above. Aliases match
        # case-insensitively, like Docker itself. The alias of this FROM
        # is recorded after the check, so a FROM cannot reference itself.
        if image and image.lower() not in seen_aliases and not image_is_pinned(image):
            findings.append(
                {
                    "id": "DL002",
                    "severity": "warn",
                    "line": instruction["line"],
                    "message": f"Unpinned base image {image!r}: pin a tag other than :latest.",
                }
            )
        if alias:
            seen_aliases.add(alias.lower())

    for instruction in instructions:
        if instruction["name"] != "RUN":
            continue
        body = instruction["args"]
        if APT_UPDATE.search(body) and not APT_INSTALL.search(body):
            findings.append(
                {
                    "id": "DL003",
                    "severity": "warn",
                    "line": instruction["line"],
                    "message": "apt-get update without apt-get install in the same RUN: the layer cache goes stale.",
                }
            )
        if APT_INSTALL.search(body) and not APT_CLEANUP.search(body):
            findings.append(
                {
                    "id": "DL003",
                    "severity": "warn",
                    "line": instruction["line"],
                    "message": "apt-get install without 'rm -rf /var/lib/apt/lists/*' in the same RUN: the cache bloats the image.",
                }
            )

    for instruction in instructions:
        if instruction["name"] != "ADD":
            continue
        tokens = instruction["args"].split()
        sources = tokens[:-1] if len(tokens) > 1 else []
        if any(not s.startswith(("http://", "https://")) for s in sources):
            findings.append(
                {
                    "id": "DL004",
                    "severity": "warn",
                    "line": instruction["line"],
                    "message": "ADD used for a local file: use COPY for local files, ADD only for URLs.",
                }
            )

    if not any(i["name"] == "USER" for i in instructions):
        findings.append(
            {
                "id": "DL005",
                "severity": "warn",
                "line": 1,
                "message": "No USER instruction: the image runs as root.",
            }
        )

    for kind in ("CMD", "ENTRYPOINT"):
        seen = [i for i in instructions if i["name"] == kind]
        for extra in seen[1:]:
            findings.append(
                {
                    "id": "DL006",
                    "severity": "warn",
                    "line": extra["line"],
                    "message": f"More than one {kind}: only the last one takes effect.",
                }
            )

    has_dockerignore = bool(
        dockerfile_dir and (dockerfile_dir / ".dockerignore").is_file()
    )
    for instruction in instructions:
        if instruction["name"] not in ("COPY", "ADD"):
            continue
        tokens = instruction["args"].split()
        sources = tokens[:-1] if len(tokens) > 1 else []
        if any(s in (".", "./", "*") for s in sources) and not has_dockerignore:
            findings.append(
                {
                    "id": "DL007",
                    "severity": "warn",
                    "line": instruction["line"],
                    "message": "Copies the whole build context with no .dockerignore next to the Dockerfile.",
                }
            )
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dockerfile-lint",
        description="Lint a Dockerfile for unpinned images, missing cleanup and root user.",
    )
    parser.add_argument("dockerfile", help="path to the Dockerfile")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args(argv)

    path = pathlib.Path(args.dockerfile)
    if not path.is_file():
        print(f"dockerfile-lint: not a file: {args.dockerfile}", file=sys.stderr)
        return 1
    findings = check_dockerfile(path.read_text(errors="ignore"), path.parent)

    if args.format == "json":
        print(json.dumps(findings, indent=2))
    else:
        for finding in findings:
            print(f"{finding['id']} [{finding['severity']}] line {finding['line']}: {finding['message']}")
        if findings:
            errors = sum(1 for f in findings if f["severity"] == "error")
            print(f"{len(findings)} finding(s), {errors} error(s)")
        else:
            print("Dockerfile is clean.")
    return 2 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
