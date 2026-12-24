# -*- coding: utf-8 -*-
"""默认输出目录跨平台路径回归测试（P5）。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "调研工具"
for _p in (ROOT, TOOL):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import config as desktop_config  # noqa: E402


def test_default_output_dir_prefers_xdg_desktop_on_linux(tmp_path, monkeypatch):
    desktop = tmp_path / "桌面"
    desktop.mkdir()
    monkeypatch.setattr(desktop_config.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DESKTOP_DIR", str(desktop))
    assert desktop_config._default_output_dir() == str(desktop / "docs")


def test_default_output_dir_reads_user_dirs_when_xdg_env_missing(tmp_path, monkeypatch):
    desktop = tmp_path / "桌面"
    desktop.mkdir()
    xdg_config = tmp_path / "xdg-config"
    xdg_config.mkdir()
    (xdg_config / "user-dirs.dirs").write_text(
        f'XDG_DESKTOP_DIR="{desktop}"\n', encoding="utf-8")
    monkeypatch.setattr(desktop_config.sys, "platform", "linux")
    monkeypatch.delenv("XDG_DESKTOP_DIR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg_config))
    assert desktop_config._default_output_dir() == str(desktop / "docs")


def test_default_output_dir_falls_back_to_desktop_docs(monkeypatch):
    monkeypatch.delenv("XDG_DESKTOP_DIR", raising=False)
    assert (
        desktop_config._default_output_dir(home="/home/demo", platform_name="linux")
        == os.path.join("/home/demo", "Desktop", "docs")
    )
    assert (
        desktop_config._default_output_dir(home=r"C:\Users\demo", platform_name="win32")
        == os.path.join(r"C:\Users\demo", "Desktop", "docs")
    )
