# -*- coding: utf-8 -*-
"""Per-user install and uninstall support for the packaged executable."""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import tempfile

import win_shell

USER32 = ctypes.WinDLL("user32", use_last_error=True)
USER32.MessageBoxW.restype = ctypes.c_int
USER32.MessageBoxW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p,
                               ctypes.c_wchar_p, ctypes.c_uint]

APP_TITLE = "设备电量查看器"
INSTALL_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                           "Programs", "DeviceBatteryViewer")
START_MENU_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                              "Microsoft", "Windows", "Start Menu", "Programs")
START_MENU_LINK = os.path.join(START_MENU_DIR, f"{APP_TITLE}.lnk")
DESKTOP_LINK = os.path.join(win_shell.desktop_dir(), f"{APP_TITLE}.lnk")
STARTUP_LINK = os.path.join(win_shell.startup_dir(), "电量托盘.lnk")
UNINSTALL_LINK = os.path.join(START_MENU_DIR, f"卸载{APP_TITLE}.lnk")


def notify(title: str, message: str, error: bool = False) -> None:
    USER32.MessageBoxW(None, message, title, 0x10 if error else 0x40)


def _source_exe() -> str:
    return os.path.abspath(sys.executable)


def _copy_exe() -> None:
    source = _source_exe()
    os.makedirs(INSTALL_DIR, exist_ok=True)
    target = os.path.join(INSTALL_DIR, "DeviceBatteryViewer.exe")
    if os.path.normcase(source) == os.path.normcase(target):
        return
    fd, temp_path = tempfile.mkstemp(prefix="DeviceBatteryViewer-", suffix=".exe",
                                     dir=INSTALL_DIR)
    os.close(fd)
    try:
        shutil.copy2(source, temp_path)
        os.replace(temp_path, target)
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass


def install() -> int:
    _copy_exe()
    exe = os.path.join(INSTALL_DIR, "DeviceBatteryViewer.exe")
    os.makedirs(START_MENU_DIR, exist_ok=True)
    links = (
        (START_MENU_LINK, "", "查看 RK 键盘和雷柏鼠标电量"),
        (DESKTOP_LINK, "", "查看 RK 键盘和雷柏鼠标电量"),
        (STARTUP_LINK, "--tray", "RK 键盘 / 雷柏鼠标电量托盘"),
        (UNINSTALL_LINK, "--uninstall", f"卸载{APP_TITLE}"),
    )
    for path, arguments, description in links:
        if not win_shell.create_shortcut(path, exe, arguments=arguments,
                                         workdir=INSTALL_DIR,
                                         description=description, icon=exe):
            raise RuntimeError(f"无法创建快捷方式：{path}")
    notify("安装完成", f"{APP_TITLE} 已安装到当前用户目录。")
    return 0


def uninstall() -> int:
    for path in (STARTUP_LINK, DESKTOP_LINK, START_MENU_LINK, UNINSTALL_LINK):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    exe = os.path.join(INSTALL_DIR, "DeviceBatteryViewer.exe")
    if os.path.normcase(_source_exe()) == os.path.normcase(exe):
        import subprocess
        command = f'ping -n 2 127.0.0.1 >nul & del /f /q "{exe}" & rmdir "{INSTALL_DIR}"'
        subprocess.Popen([os.environ.get("COMSPEC", "cmd.exe"), "/c", command],
                         creationflags=0x08000000,
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         close_fds=True)
    else:
        try:
            os.remove(exe)
        except FileNotFoundError:
            pass
        try:
            os.rmdir(INSTALL_DIR)
        except OSError:
            pass
    notify("卸载完成", f"{APP_TITLE} 已从当前用户目录移除。用户配置数据保留在 LocalAppData。")
    return 0
