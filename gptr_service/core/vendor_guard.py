"""Fail closed unless GPTR resolves to the repository's patched bundle."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import sys
from pathlib import Path
from typing import Iterable, Optional

BUNDLE_NAME = "xiaozui-patched-gptr"
MANIFEST_NAME = "vendor_manifest.json"


def _repository_root() -> Path:
    # 源码：<repo>/gptr_service/core/vendor_guard.py
    # wheel：<site-packages>/gptr_service/core/vendor_guard.py
    return Path(__file__).resolve().parents[2]


def source_vendor_dist() -> Path:
    return _repository_root() / "third_party" / "gpt_researcher"


def vendored_gptr_root(path: Optional[Path] = None) -> Path:
    """Return source dist root or wheel site-packages root containing GPTR."""
    if path is not None:
        candidates = [Path(path)]
    else:
        candidates = [source_vendor_dist(), _repository_root()]
    dist = next((candidate for candidate in candidates
                 if (candidate / "gpt_researcher" / "__init__.py").is_file()), candidates[0])
    package = dist / "gpt_researcher"
    if not package.is_dir() or not (package / "__init__.py").is_file():
        raise RuntimeError(
            f"vendored GPTR 不完整或已丢失：{dist}。"
            "请恢复仓库内 third_party/gpt_researcher；不要改用 PyPI gpt-researcher。"
        )
    if not (package / MANIFEST_NAME).is_file():
        raise RuntimeError(
            f"vendored GPTR 缺少 {MANIFEST_NAME}，无法确认这是打过本地补丁的版本：{package}"
        )
    return dist


def validate_vendored_gptr(
    search_paths: Optional[Iterable[str]] = None,
    expected_package: Optional[Path] = None,
) -> dict:
    """Validate the package selected by normal import resolution.

    ``search_paths`` is used by source startup to prove the third_party copy
    wins. Wheel installs validate the same manifest next to the imported
    package. Full file hashes are checked separately by tests/release audits.
    """
    origin = None
    # PathFinder 只证明“按这些路径能找到谁”，不能发现启动前已进入
    # sys.modules 的上游包；实际运行时必须以已加载模块为准。
    loaded = sys.modules.get("gpt_researcher")
    if loaded is not None and getattr(loaded, "__file__", None):
        origin = Path(loaded.__file__).resolve()

    if origin is None:
        if search_paths is not None:
            spec = importlib.machinery.PathFinder.find_spec(
                "gpt_researcher", [str(p) for p in search_paths]
            )
        else:
            spec = importlib.util.find_spec("gpt_researcher")
        if spec is not None and spec.origin:
            origin = Path(spec.origin).resolve()

    if origin is None:
        raise RuntimeError(
            "未找到仓库补丁版 gpt_researcher。请恢复 third_party/gpt_researcher "
            "或重新安装本项目（包含 vendored GPTR 的 wheel）；不要安装 PyPI 上游包代替。"
        )

    package_dir = origin.parent
    if expected_package is not None:
        expected = Path(expected_package).resolve()
        if package_dir != expected:
            raise RuntimeError(
                f"GPTR 导入来源被其他包遮蔽：实际为 {package_dir}，应为 {expected}。"
                "请检查 PYTHONPATH、当前目录和已安装的 gpt-researcher。"
            )

    manifest_path = package_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        raise RuntimeError(
            f"GPTR 来源不受信任：{package_dir} 没有 {MANIFEST_NAME}。"
            "这通常意味着 vendored 补丁版缺失并回退到了未打补丁的上游包；"
            "请恢复仓库版本，禁止用 PyPI gpt-researcher 静默替代。"
        )

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"GPTR 来源清单无法读取：{manifest_path}: {exc}") from exc
    if manifest.get("bundle") != BUNDLE_NAME or manifest.get("schema_version") != 1:
        raise RuntimeError(f"GPTR 来源清单不是受支持的补丁包标识：{manifest_path}")

    return {
        "bundle": manifest["bundle"],
        "origin": str(origin),
        "baseline": (manifest.get("source") or {}).get("baseline", "unknown"),
        "manifest": str(manifest_path),
    }


def verify_vendor_files(package_dir: Optional[Path] = None) -> dict:
    """Verify every manifest-listed Python file against its SHA-256."""
    if package_dir is None:
        package_dir = vendored_gptr_root() / "gpt_researcher"
    package_dir = Path(package_dir).resolve()
    manifest_path = package_dir / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files") or {}
    if not isinstance(files, dict) or not files:
        raise RuntimeError("GPTR 来源清单缺少文件指纹")

    mismatched = []
    for relative, expected_hash in files.items():
        path = (package_dir / relative).resolve()
        try:
            path.relative_to(package_dir)
        except ValueError as exc:
            raise RuntimeError(f"GPTR 清单包含越界路径：{relative}") from exc
        if not path.is_file():
            mismatched.append((relative, "missing"))
            continue
        raw = path.read_bytes()
        actual = hashlib.sha256(raw).hexdigest()
        # Git autocrlf 会按平台切换工作区换行；换行差异不代表补丁内容变化。
        # 原始哈希和统一 LF 后哈希任一匹配即可，正文改动仍会失败。
        lf_bytes = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        candidates = {
            actual,
            hashlib.sha256(lf_bytes).hexdigest(),
            hashlib.sha256(lf_bytes.replace(b"\n", b"\r\n")).hexdigest(),
        }
        if expected_hash not in candidates:
            mismatched.append((relative, actual))

    actual_py_files = {
        path.relative_to(package_dir).as_posix()
        for path in package_dir.rglob("*.py")
        if "__pycache__" not in path.parts
    }
    unlisted = sorted(actual_py_files - set(files))
    if unlisted:
        mismatched.extend((name, "unlisted") for name in unlisted)
    if mismatched:
        sample = ", ".join(name for name, _ in mismatched[:8])
        raise RuntimeError(f"GPTR 文件与来源清单不一致（{len(mismatched)} 项）：{sample}")
    return {"ok": True, "files": len(files), "manifest": str(manifest_path)}
