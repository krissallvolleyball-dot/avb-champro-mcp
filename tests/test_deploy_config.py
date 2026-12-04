"""Guardrails on render.yaml and the repo: locked installs, key only in Render, never in git."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RENDER_YAML = (ROOT / "render.yaml").read_text()


def _command(key: str) -> str:
    for line in RENDER_YAML.splitlines():
        if line.strip().startswith(f"{key}:"):
            return line.split(":", 1)[1].strip()
    raise AssertionError(f"{key} not found in render.yaml")


def test_build_installs_from_lockfile_and_fails_if_stale():
    build = _command("buildCommand")
    assert "uv sync --locked" in build and "--no-dev" in build
    assert "pip install -e" not in build


def test_start_runs_from_the_locked_environment():
    assert _command("startCommand").startswith(".venv/bin/python -m champro_mcp.server_http")


def test_starter_plan():
    assert re.search(r"^\s*plan:\s*starter\s*$", RENDER_YAML, re.M)


def test_api_key_is_set_in_render_dashboard_not_in_yaml():
    block = RENDER_YAML.split("key: CHAMPRO_API_KEY", 1)[1].split("- key:", 1)[0]
    assert "sync: false" in block
    assert "value:" not in block


def test_dotenv_is_gitignored():
    lines = [l.strip() for l in (ROOT / ".gitignore").read_text().splitlines()]
    assert ".env" in lines


def test_no_champro_key_in_any_tracked_file():
    """A Champro key is a GUID. Only the all-X / all-zero / test placeholders may appear."""
    try:
        files = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        files = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file() and ".venv" not in p.parts and ".git" not in p.parts]
    guid = re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b")
    allowed = {"00000000-0000-0000-0000-000000000000", "11111111-2222-3333-4444-555555555555"}
    for name in files:
        if name.endswith(".lock"):
            continue
        text = (ROOT / name).read_text(errors="ignore")
        found = set(guid.findall(text)) - allowed
        assert not found, f"possible API key in {name}"
