---
name: dockerfile-lint
description: Lint a Dockerfile for the mistakes that make images big, slow, or insecure — unpinned base images, apt-get without install or cleanup in the same layer, ADD used for local files, running as root, duplicate CMD, and copying the whole build context without a .dockerignore. Works in Claude Code, Codex, and Gemini CLI as a skill, and in ChatGPT or Gemini chat as a pasted playbook. Use before building an image, when an image is too big, when a build is slow, or before shipping to production.
---

# Dockerfile lint

Most Dockerfiles fail in the same seven ways. This skill finds
them before the build does: the unpinned base image that changes
under you, the apt cache that bloats every layer, the ADD that
should have been a COPY, the container that runs as root, the
second CMD that silently does nothing, and the build context that
copies everything including the secrets.

## When to use it

- Before building an image.
- When an image is too big.
- When a build is slow.
- Before shipping an image to production.
- When a Dockerfile was written once and never reviewed.

## How it works

### 1. Run the linter

```bash
python scripts/dockerfile_lint.py Dockerfile
```

The linter checks seven rules:

| Rule | What it catches | Severity |
| --- | --- | --- |
| DL001 | No FROM instruction | error |
| DL002 | Base image with no tag, or `:latest` (stage aliases and `scratch` excluded) | warn |
| DL003 | `apt-get update` without install in the same RUN, or install without `rm -rf /var/lib/apt/lists/*` cleanup in the same RUN | warn |
| DL004 | ADD used for a local file instead of COPY | warn |
| DL005 | No USER instruction — the image runs as root | warn |
| DL006 | More than one CMD or ENTRYPOINT | warn |
| DL007 | COPY/ADD of the whole build context (`.` or `*`) with no `.dockerignore` next to the Dockerfile | warn |

Exit codes: `0` clean, `2` findings, `1` usage error.
`--format json` prints the findings as JSON.

### 2. Pin the base image first, then fix cleanup, then the rest

DL002 first: an unpinned base image means every rebuild can pull
a different image, and nothing else you fix is reproducible until
the base is pinned. Then DL003: the apt cache is the usual reason
an image is hundreds of megabytes bigger than it should be. Then
DL004–DL007 in any order.

### 3. Rebuild and compare the size

```bash
docker build -t app:old .
docker build -t app:new .
docker images app
```

A cleanup fix alone often cuts 100 MB or more. If the size did
not move, the bloat is somewhere the linter cannot see — usually
a COPY that brings in more than the app needs.

### 4. Re-lint until clean

```bash
python scripts/dockerfile_lint.py Dockerfile
```

## The five image questions

The linter catches what is wrong in the file. These questions
catch what is wrong in the thinking behind it. Answer each in one
line before shipping:

1. **What is the base image and why this tag?** If the answer is
   "the default", it is not an answer.
2. **What gets copied in and what should stay out?** Read the
   `.dockerignore` out loud.
3. **What runs as which user?** If the answer is root, say why.
4. **What is cached and what is not?** A layer that rebuilds
   every time is a layer in the wrong order.
5. **How big is it and why?** A number, not "not too big".

## Rules

- Never use `:latest` in production. Pin the tag or the digest.
- Every `apt-get update` ends with cleanup in the same layer.
  A cleanup in a later layer does not shrink the earlier one.
- COPY local files, ADD only URLs. ADD for a local file is a
  COPY with a surprise.
- The image does not run as root unless someone can say why.
- Only the last CMD or ENTRYPOINT runs. A second one is dead
  code that looks alive.
- If the build context is the whole directory, the
  `.dockerignore` is not optional.

## Scripts

- `scripts/dockerfile_lint.py` -- stdlib-only Dockerfile linter,
  rules DL001-DL007, `--format json`, exit `0`/`2`/`1`.

Runs on Python 3.9+ with no dependencies. Tests live in `tests/`
and use pytest.

## Using this skill outside Claude Code

The skill is plain Markdown plus one standalone script, so it works
anywhere:

- **Claude Code:** copy this directory to `~/.claude/skills/dockerfile-lint/`
- **Codex:** copy it to `~/.codex/skills/dockerfile-lint/`
- **Gemini CLI:** copy it to `~/.gemini/skills/dockerfile-lint/`
- **ChatGPT / Gemini chat:** paste this file into a Custom GPT's or a
  Gem's instructions (or attach it and say "follow this skill"), then
  run the script in a terminal.
