"""Tests pinning runtime packaging metadata against standalone audit invariants."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_runtime_requirements_match_manifest_and_omit_ma_extra() -> None:
    """
    Runtime requirements in manifest and pyproject must match and avoid `[ma]`.

    Music Assistant provides `music-assistant-models`, so requesting the `[ma]`
    extra on `ya-passport-auth` is redundant in runtime installs and pulls
    transitive `orjson` into standalone security audits.
    """
    manifest = json.loads((_REPO_ROOT / "provider/manifest.json").read_text(encoding="utf-8"))
    with (_REPO_ROOT / "pyproject.toml").open("rb") as fh:
        pyproject = tomllib.load(fh)

    manifest_reqs = manifest["requirements"]
    pyproject_deps = pyproject["project"]["dependencies"]

    assert manifest_reqs == pyproject_deps
    assert any(req.startswith("ya-passport-auth") for req in manifest_reqs)
    assert all(not req.startswith("ya-passport-auth[") for req in manifest_reqs)
