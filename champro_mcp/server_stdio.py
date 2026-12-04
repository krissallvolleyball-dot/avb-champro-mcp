"""Stdio entry point for local use (Claude Desktop / Claude Code on an allowlisted PC)."""

import os
from pathlib import Path

from dotenv import load_dotenv

from .server import create_mcp_server


def main():
    load_dotenv(Path(__file__).parent.parent / ".env")
    if not (os.getenv("CHAMPRO_API_KEY") or "").strip():
        raise RuntimeError("Missing CHAMPRO_API_KEY. Copy .env.example to .env and set it.")
    create_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()
