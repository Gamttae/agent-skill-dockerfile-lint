"""Tests for dockerfile-lint: every rule, positive and negative."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from dockerfile_lint import check_dockerfile  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

CLEAN = """FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ ./src/
USER appuser
CMD ["python", "src/main.py"]
"""

NO_FROM = """WORKDIR /app
RUN echo hi
"""


def ids(findings):
    return sorted(f["id"] for f in findings)


def test_clean_dockerfile_has_no_findings(tmp_path):
    assert check_dockerfile(CLEAN, tmp_path) == []


def test_missing_from_is_dl001_error():
    findings = check_dockerfile(NO_FROM)
    dl001 = [f for f in findings if f["id"] == "DL001"]
    assert len(dl001) == 1
    assert dl001[0]["severity"] == "error"


def test_untagged_base_is_dl002():
    findings = check_dockerfile("FROM python\nUSER app\n")
    assert "DL002" in ids(findings)


def test_latest_tag_is_dl002():
    findings = check_dockerfile("FROM python:latest\nUSER app\n")
    assert "DL002" in ids(findings)


def test_pinned_tag_is_clean():
    findings = check_dockerfile("FROM python:3.12-slim\nUSER app\n")
    assert "DL002" not in ids(findings)


def test_scratch_is_clean():
    findings = check_dockerfile("FROM scratch\nCOPY app /app\nUSER nobody\n")
    assert "DL002" not in ids(findings)


def test_multistage_alias_is_not_dl002():
    findings = check_dockerfile(
        "FROM python:3.12 AS b\n"
        "FROM b\n"
        "COPY --from=b /app /app\n"
        "USER app\n"
    )
    assert "DL002" not in ids(findings)


def test_multistage_alias_case_insensitive():
    findings = check_dockerfile(
        "FROM python:3.12 AS Builder\nFROM BUILDER\nUSER app\n"
    )
    assert "DL002" not in ids(findings)


def test_undefined_stage_name_is_still_dl002():
    findings = check_dockerfile("FROM builder\nUSER app\n")
    assert "DL002" in ids(findings)


def test_digest_is_clean():
    findings = check_dockerfile("FROM python@sha256:abc123\nUSER app\n")
    assert "DL002" not in ids(findings)


def test_platform_flag_skipped():
    findings = check_dockerfile("FROM --platform=linux/amd64 python:3.12\nUSER app\n")
    assert "DL002" not in ids(findings)
    findings = check_dockerfile("FROM --platform linux/amd64 python\nUSER app\n")
    assert "DL002" in ids(findings)


def test_apt_update_without_install_is_dl003():
    findings = check_dockerfile(
        "FROM debian:12\nRUN apt-get update\nUSER app\n"
    )
    assert "DL003" in ids(findings)


def test_apt_install_without_cleanup_is_dl003():
    findings = check_dockerfile(
        "FROM debian:12\nRUN apt-get update && apt-get install -y curl\nUSER app\n"
    )
    assert "DL003" in ids(findings)


def test_apt_update_install_cleanup_same_run_is_clean():
    findings = check_dockerfile(
        "FROM debian:12\n"
        "RUN apt-get update && apt-get install -y curl \\\n"
        "    && rm -rf /var/lib/apt/lists/*\n"
        "USER app\n"
    )
    assert "DL003" not in ids(findings)


def test_apt_update_and_install_in_separate_runs_flagged():
    findings = check_dockerfile(
        "FROM debian:12\n"
        "RUN apt-get update\n"
        "RUN apt-get install -y curl && rm -rf /var/lib/apt/lists/*\n"
        "USER app\n"
    )
    assert ids(findings).count("DL003") == 1


def test_add_local_file_is_dl004():
    findings = check_dockerfile("FROM python:3.12\nADD app.tar.gz /app/\nUSER app\n")
    assert "DL004" in ids(findings)


def test_add_url_is_clean():
    findings = check_dockerfile(
        "FROM python:3.12\nADD https://example.com/app.tar.gz /app/\nUSER app\n"
    )
    assert "DL004" not in ids(findings)


def test_missing_user_is_dl005():
    findings = check_dockerfile("FROM python:3.12\nCMD [\"python\"]\n")
    assert "DL005" in ids(findings)


def test_user_present_is_clean():
    findings = check_dockerfile("FROM python:3.12\nUSER app\n")
    assert "DL005" not in ids(findings)


def test_duplicate_cmd_is_dl006():
    findings = check_dockerfile(
        "FROM python:3.12\nUSER app\nCMD [\"a\"]\nCMD [\"b\"]\n"
    )
    dl006 = [f for f in findings if f["id"] == "DL006"]
    assert len(dl006) == 1
    assert dl006[0]["line"] == 4


def test_duplicate_entrypoint_is_dl006():
    findings = check_dockerfile(
        "FROM python:3.12\nUSER app\nENTRYPOINT [\"a\"]\nENTRYPOINT [\"b\"]\n"
    )
    assert "DL006" in ids(findings)


def test_copy_dot_without_dockerignore_is_dl007(tmp_path):
    findings = check_dockerfile(
        "FROM python:3.12\nCOPY . /app\nUSER app\n", tmp_path
    )
    assert "DL007" in ids(findings)


def test_copy_dot_with_dockerignore_is_clean(tmp_path):
    (tmp_path / ".dockerignore").write_text("*.pyc\n")
    findings = check_dockerfile(
        "FROM python:3.12\nCOPY . /app\nUSER app\n", tmp_path
    )
    assert "DL007" not in ids(findings)


def test_copy_named_file_is_clean(tmp_path):
    findings = check_dockerfile(
        "FROM python:3.12\nCOPY requirements.txt /app\nUSER app\n", tmp_path
    )
    assert "DL007" not in ids(findings)


def test_cli_clean_exits_zero(tmp_path):
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(CLEAN)
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "dockerfile_lint.py"), str(dockerfile)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "Dockerfile is clean." in result.stdout


def test_cli_findings_exit_two(tmp_path):
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM python\n")
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "dockerfile_lint.py"), str(dockerfile)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "DL002" in result.stdout


def test_cli_json_output(tmp_path):
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(NO_FROM)
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "dockerfile_lint.py"), str(dockerfile), "--format", "json"],
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)
    assert any(f["id"] == "DL001" for f in data)


def test_cli_missing_file_exits_one(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "dockerfile_lint.py"), str(tmp_path / "nope")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
