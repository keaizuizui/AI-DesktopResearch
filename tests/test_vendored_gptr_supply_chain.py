#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vendored GPTR 来源、许可证与延迟加载的离线契约。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GPTR_DIST = ROOT / "third_party" / "gpt_researcher"
GPTR_PKG = GPTR_DIST / "gpt_researcher"


def test_vendor_manifest_identifies_patched_bundle():
    manifest = json.loads((GPTR_PKG / "vendor_manifest.json").read_text(encoding="utf-8"))

    assert manifest["bundle"] == "xiaozui-patched-gptr"
    assert manifest["schema_version"] == 1
    assert manifest["source"]["upstream"] == "assafelovic/gpt-researcher"
    assert manifest["source"]["baseline"] == "0.14.8-0.15.0-near-match-not-exact"
    assert manifest["source"]["exact_commit"] is None
    assert manifest["files"]
    assert "utils/tools.py" not in manifest["files"]


def test_vendor_license_and_upstream_notes_are_present():
    license_text = (GPTR_DIST / "LICENSE").read_text(encoding="utf-8")
    upstream = (GPTR_DIST / "UPSTREAM.md").read_text(encoding="utf-8")

    assert "Apache License" in license_text
    assert "Version 2.0" in license_text
    assert "0.14.8" in upstream and "0.15.0" in upstream
    assert "MIT" in upstream and "Apache" in upstream
    assert "精确" in upstream or "exact" in upstream.lower()


def test_requirements_never_install_unpinned_upstream_fallback():
    requirement_lines = (ROOT / "gptr_service" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    requirement_text = "\n".join(
        line for line in requirement_lines
        if line.strip() and not line.lstrip().startswith("#")
    )
    project_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert "gpt-researcher" not in requirement_text.lower()
    assert "gpt-researcher>=" not in project_text.lower()


def test_vendored_tools_module_is_removed_after_reference_audit():
    assert not (GPTR_PKG / "utils" / "tools.py").exists()


def test_unused_websocket_cost_callback_chain_is_removed():
    source = (GPTR_PKG / "actions" / "utils.py").read_text(encoding="utf-8")
    assert "def stream_output" in source
    assert "def create_cost_callback" not in source
    assert "def calculate_cost" not in source
    assert "def safe_send_json" not in source


def test_validate_vendor_accepts_bundle_and_rejects_other_root(tmp_path, monkeypatch):
    from gptr_service.core.vendor_guard import validate_vendored_gptr

    monkeypatch.delitem(sys.modules, "gpt_researcher", raising=False)
    info = validate_vendored_gptr(search_paths=[str(GPTR_DIST)])
    assert info["bundle"] == "xiaozui-patched-gptr"
    assert Path(info["origin"]).resolve() == (GPTR_PKG / "__init__.py").resolve()

    monkeypatch.delitem(sys.modules, "gpt_researcher", raising=False)
    other = tmp_path / "site-packages"
    (other / "gpt_researcher").mkdir(parents=True)
    (other / "gpt_researcher" / "__init__.py").write_text(
        "GPTResearcher = object\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="vendor_manifest"):
        validate_vendored_gptr(search_paths=[str(other)])


def test_preimported_upstream_package_is_not_trusted(tmp_path, monkeypatch):
    from gptr_service.core.vendor_guard import validate_vendored_gptr

    other = tmp_path / "upstream" / "gpt_researcher"
    other.mkdir(parents=True)
    init = other / "__init__.py"
    init.write_text("GPTResearcher = object\n", encoding="utf-8")
    module = type(sys)("gpt_researcher")
    module.__file__ = str(init)
    monkeypatch.setitem(sys.modules, "gpt_researcher", module)

    with pytest.raises(RuntimeError, match="提前导入|没有 vendor_manifest"):
        validate_vendored_gptr(search_paths=[str(GPTR_DIST)])


def test_missing_vendor_directory_is_a_configuration_error(tmp_path):
    from gptr_service.core.vendor_guard import vendored_gptr_root

    with pytest.raises(RuntimeError, match="vendored GPTR"):
        vendored_gptr_root(ROOT / "does-not-exist")


def test_vendor_root_auto_detects_wheel_style_layout(tmp_path, monkeypatch):
    from gptr_service.core import vendor_guard

    package = tmp_path / "gpt_researcher"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "vendor_manifest.json").write_text(
        json.dumps({"bundle": "xiaozui-patched-gptr", "schema_version": 1}),
        encoding="utf-8",
    )
    monkeypatch.setattr(vendor_guard, "_repository_root", lambda: tmp_path)

    assert vendor_guard.vendored_gptr_root() == tmp_path


def test_manifest_hashes_match_every_retained_python_file():
    from gptr_service.core.vendor_guard import verify_vendor_files

    result = verify_vendor_files(GPTR_PKG)
    assert result["ok"] is True
    assert result["files"] == 109


def test_cli_dependency_check_accepts_patched_source_bundle():
    import cli

    assert "gpt_researcher[xiaozui-patched-bundle]" not in cli.missing_gptr_modules()
    assert "gpt_researcher[patched-vendor-manifest]" not in cli.missing_gptr_modules()


def test_gptr_package_import_is_lazy_for_optional_heavy_modules():
    script = """
import sys
sys.path.insert(0, {root!r})
import gpt_researcher
assert 'gpt_researcher.document.document' not in sys.modules
assert 'gpt_researcher.vector_store.vector_store' not in sys.modules
assert 'gpt_researcher.context.compression' not in sys.modules
assert 'langchain_community.vectorstores' not in sys.modules
print('lazy-imports-ok')
""".format(root=str(GPTR_DIST))
    proc = subprocess.run(
        [sys.executable, "-c", script], text=True, capture_output=True,
        cwd=ROOT, timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    assert "lazy-imports-ok" in proc.stdout


def test_vendored_pdf_parser_uses_mit_pdfplumber_not_agpl_pymupdf():
    """PDF 功能保留，但必须走 MIT 的 pdfplumber，不得回退到 AGPL 的 PyMuPDF/fitz。"""
    import ast

    loader_path = GPTR_PKG / "patches" / "pdfplumber_loader.py"
    scraper_path = GPTR_PKG / "scraper" / "pdfplumber" / "pdfplumber.py"
    loader_src = loader_path.read_text(encoding="utf-8")
    scraper_src = scraper_path.read_text(encoding="utf-8")

    tree = ast.parse(loader_src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "fitz" not in imported
    assert "pymupdf" not in imported
    assert "pdfplumber" in imported
    assert "pdfplumber" in scraper_src
    assert "fitz" not in scraper_src

    project_text = (ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()
    assert "pdfplumber" in project_text
    assert "pymupdf" not in project_text
    req_text = (ROOT / "gptr_service" / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pymupdf" not in req_text

    manifest = json.loads((GPTR_PKG / "vendor_manifest.json").read_text(encoding="utf-8"))
    assert "patches/pdfplumber_loader.py" in manifest["files"]
    assert "scraper/pdfplumber/pdfplumber.py" in manifest["files"]
