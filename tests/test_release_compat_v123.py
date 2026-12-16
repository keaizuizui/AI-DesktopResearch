#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.2.3 发布兼容性：跨平台换行与 GPTR 清单完整性。"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _write_manifest(package: Path, files: dict[str, bytes]) -> None:
    manifest = {
        "schema_version": 1,
        "bundle": "xiaozui-patched-gptr",
        "files": {
            name: hashlib.sha256(content).hexdigest()
            for name, content in files.items()
        },
    }
    (package / "vendor_manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )


@pytest.mark.parametrize(("manifest_content", "checkout_content"), [
    (b"value = 1\n", b"value = 1\r\n"),
    (b"value = 1\r\n", b"value = 1\n"),
])
def test_vendor_hash_accepts_lf_and_crlf_without_ignoring_content_changes(
        tmp_path, manifest_content, checkout_content):
    from gptr_service.core.vendor_guard import verify_vendor_files

    package = tmp_path / "gpt_researcher"
    package.mkdir()
    _write_manifest(package, {"mod.py": manifest_content})
    (package / "mod.py").write_bytes(checkout_content)

    result = verify_vendor_files(package)
    assert result["ok"] is True

    changed = checkout_content.replace(b"1", b"2")
    (package / "mod.py").write_bytes(changed)
    try:
        verify_vendor_files(package)
    except RuntimeError as exc:
        assert "mod.py" in str(exc)
    else:
        raise AssertionError("正文发生变化后，来源清单校验必须失败")


def test_research_tool_package_data_never_includes_real_local_config():
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = project["tool"]["setuptools"]["package-data"]["research_tool"]
    assert "research_config.example.json" in patterns
    assert "research_config.json" not in patterns
    assert "*.json" not in patterns
    assert not any("research_config*" in pattern and "example" not in pattern
                   for pattern in patterns)


def test_current_vendor_manifest_matches_checkout_after_line_ending_normalization():
    from gptr_service.core.vendor_guard import verify_vendor_files

    package = ROOT / "third_party" / "gpt_researcher" / "gpt_researcher"
    result = verify_vendor_files(package)
    assert result["ok"] is True
