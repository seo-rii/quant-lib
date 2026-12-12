"""Absolute entry point for an MCP client whose working directory may change."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apthq.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
