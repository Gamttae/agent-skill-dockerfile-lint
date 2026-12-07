# agent-skill-dockerfile-lint

A portable agent skill for linting a Dockerfile for the mistakes
that make images big, slow, or insecure: unpinned base images,
apt-get without install or cleanup in the same layer, ADD used for
local files, running as root, duplicate CMD, and copying the whole
build context without a .dockerignore. It works in Claude Code,
Codex, and Gemini CLI as a skill, and in ChatGPT or Gemini chat as
a pasted playbook.

Most Dockerfiles fail in the same seven ways. This skill finds
them before the build does.

## Install

```bash
git clone https://github.com/Gamttae/agent-skill-dockerfile-lint.git
```

Then copy the directory into your agent's skills folder (same `SKILL.md`
format works in all of them):

| Tool | Skills folder |
| --- | --- |
| Claude Code | `~/.claude/skills/dockerfile-lint` |
| Codex | `~/.codex/skills/dockerfile-lint` |
| Gemini CLI | `~/.gemini/skills/dockerfile-lint` |
| ChatGPT / Gemini chat | paste `SKILL.md` into a Custom GPT's or Gem's instructions, or attach it and say "follow this skill" |

`SKILL.md` at the repo root is the skill; `scripts/` holds its tool.

## Use the script directly

No Claude needed — the script is plain Python 3.9+, zero dependencies.

```bash
python scripts/dockerfile_lint.py Dockerfile
python scripts/dockerfile_lint.py Dockerfile --format json
```

It prints one line per finding (`DL002 [warn] line 1: ...`) and a
summary. Exit codes: `0` clean, `2` findings, `1` usage error.

## Example

```dockerfile
FROM python
RUN apt-get update && apt-get install -y curl
ADD app.tar.gz /app/
```

```
DL002 [warn] line 1: Unpinned base image 'python': pin a tag other than :latest.
DL003 [warn] line 2: apt-get install without 'rm -rf /var/lib/apt/lists/*' in the same RUN: the cache bloats the image.
DL004 [warn] line 3: ADD used for a local file: use COPY for local files, ADD only for URLs.
DL005 [warn] line 1: No USER instruction: the image runs as root.
4 finding(s), 0 error(s)
```

## Development

Tests need pytest (`pip install pytest`); `python -m unittest` finds
0 tests because the suite uses pytest fixtures.

```bash
python -m pytest          # 28 tests
```

## License

MIT
