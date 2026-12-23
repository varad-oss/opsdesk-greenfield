"""Dependency code with a known vulnerability and no patched release stays out of reach.

CVE-2026-137940: Pillow's ImageMath can crash the process on integer division or modulo. Every Pillow release
up to 13.0.0 is affected and none is patched yet. pdfplumber, reportlab and fastembed need Pillow, so it stays,
but nothing here or in those libraries uses ImageMath. Upgrade Pillow once a fixed release ships.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "opsdesk"


def test_no_source_file_uses_pillow_imagemath() -> None:
    users = [str(path) for path in SOURCE.rglob("*.py") if "ImageMath" in path.read_text(encoding="utf-8")]
    assert users == []


def test_loading_the_whole_app_does_not_import_imagemath() -> None:
    # A fresh interpreter, so modules other tests imported cannot hide or cause a load.
    probe = "import sys, opsdesk.main; print('PIL.ImageMath' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
