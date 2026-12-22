# -*- coding: utf-8 -*-
"""Single executable entry point for the installed application."""

from __future__ import annotations

import os
import sys


def main() -> int:
    args = sys.argv[1:]
    is_setup_exe = (getattr(sys, "frozen", False)
                    and os.path.basename(sys.executable).lower().endswith("-setup.exe"))
    if is_setup_exe or (args and args[0] == "--install"):
        import installer_support
        try:
            return installer_support.install()
        except Exception as exc:
            installer_support.notify("安装失败", str(exc), error=True)
            return 1
    if args and args[0] == "--uninstall":
        import installer_support
        try:
            return installer_support.uninstall()
        except Exception as exc:
            installer_support.notify("卸载失败", str(exc), error=True)
            return 1
    if "--tray" in args:
        sys.argv.remove("--tray")
        from tray_app import main as tray_main
        return tray_main()
    from my_devices import main as ui_main
    ui_main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
