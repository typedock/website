"""Helper to import scripts/sync-docs.py (hyphenated filename) cleanly."""

import importlib.util
from pathlib import Path


def load_sync_docs():
    path = Path(__file__).resolve().parent / "sync-docs.py"
    spec = importlib.util.spec_from_file_location("sync_docs", str(path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod.sync_docs
