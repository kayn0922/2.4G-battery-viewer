# -*- coding: utf-8 -*-
"""我的设备电量 —— 显示 RK 键盘 + 雷柏鼠标的简洁面板

用法：
    python my_devices.py            打开界面（默认自动刷新）
    python my_devices.py --once     命令行读一次就退出

界面显示 RK 2.4G 键盘与雷柏鼠标。RK 电量响应须完成身份确认后才显示；
雷柏 MT760 使用只读被动状态报告。
"""

from __future__ import annotations

import argparse
import queue
import threading
import time
import traceback
from dataclasses import dataclass
from typing import Optional

import hid_win as hw
import battery as bt
import darkrim_proto as drp
import tray_common as tc
import win_link
from hid_win import HidInterface


# ==========================================================================
# 读取层
# ==========================================================================
@dataclass
class Reading:
    title: str
    subtitle: str
    level: Optional[int] = None
    status: str = ""
    detail: str = ""
    error: str = ""
    extra: str = ""

    @property
    def ok(self) -> bool:
        return self.level is not None


def _find(vid: int, usage_page: int, output_len: int = 0) -> Optional[HidInterface]:
    for d in hw.enumerate_hid():
        if d.vid == vid and d.usage_page == usage_page:
            if not output_len or d.output_len == output_len:
                return d
    return None


RK_VID, RK_PID = 0x258A, 0x0150
RK_USAGE_PAGE, RK_USAGE = 0xFF02, 0x0002
RAPOO_VID, RAPOO_PID = 0x24AE, 0x1870
RAPOO_USAGE_PAGE, RAPOO_USAGE = 0xFF00, 0x0002


def _rk_request(command: int) -> bytes:
    """RK receiver command 0x13 frame; checksum covers bytes 0..18."""
    frame = bytearray(20)
    frame[0:3] = bytes((0x13, command, 0x01))
    frame[19] = sum(frame[:19]) & 0xFF
    return bytes(frame)


def _rk_valid(reply: bytes, command: int, minimum_payload: int) -> bool:
    """Validate a complete 20-byte RK receiver response and its checksum."""
    if len(reply) != 20:
        return False
    checksum = sum(reply[:19]) & 0xFF
    return (reply[0] == 0x13 and reply[1] == command
            and reply[2] == 0x01 and reply[3] == 0
            and (reply[4] & 0x0F) >= minimum_payload
            and checksum == reply[19])


def _rk_identity(reply: bytes) -> Optional[tuple[int, int]]:
    """Return (family, model number) for a structurally valid identity reply."""
    if not _rk_valid(reply, 0x05, 6) or reply[6:9] != bytes(3):
        return None
    return reply[5], reply[9] << 8 | reply[10]


def _rk_battery(reply: bytes) -> Optional[tuple[int, bool]]:
    """Decode the documented two-byte battery payload: percent, status flags."""
    if not _rk_valid(reply, 0x4A, 2) or not 1 <= reply[5] <= 100:
        return None
    return reply[5], bool(reply[6] & 0xF0)


def _read_reply(dev: hw.HidDevice, command: int, minimum_payload: int,
                timeout: float = 1.0, diagnostics: Optional[dict] = None) -> Optional[bytes]:
    """Send one documented receiver query and wait for its matching reply."""
    dev.drain()
    dev.write_output(_rk_request(command))
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        report = dev.read_input(timeout_ms=min(200, max(1, int((deadline - time.monotonic()) * 1000))))
        if report:
            if diagnostics is not None:
                diagnostics["count"] = diagnostics.get("count", 0) + 1
                diagnostics["last"] = report
            if _rk_valid(report, command, minimum_payload):
                return report
    return None


def _rk_read_diagnostic(diagnostics: dict) -> str:
    count = diagnostics.get("count", 0)
    if not count:
        return "1 秒内未收到任何 Input Report"
    last = diagnostics.get("last", b"")
    return f"收到 {count} 条非匹配报告；末帧={last.hex(' ').upper()}"


def read_rk() -> Reading:
    """Read RK battery only after the receiver identifies a known RK keyboard."""
    r = Reading("RK 键盘", "未连接")
    r.subtitle = "VID:PID 258A:0150"
    iface = next((d for d in hw.enumerate_hid()
                  if (d.vid, d.pid, d.usage_page, d.usage, d.input_len, d.output_len)
                  == (RK_VID, RK_PID, RK_USAGE_PAGE, RK_USAGE, 20, 20)), None)
    if iface is None:
        r.error = "未找到可访问的 RK 接收器接口 FF02:0002 (258A:0150)；请切到 2.4G 模式并重插接收器"
        return r
    r.subtitle = f"{iface.vid_pid} · {iface.product or 'RK 2.4G 接收器'}"
    try:
        with hw.HidDevice(iface.path, write=True) as dev:
            if not dev.write_access:
                r.error = "接收器只读打开，无法发送身份查询；请关闭 RK 驱动后重试"
                return r
            identity_diag: dict = {}
            identity = _read_reply(dev, 0x05, 6, diagnostics=identity_diag)
            model = _rk_identity(identity) if identity is not None else None
            if model is None:
                r.error = "未确认键盘身份；为避免向共享接收器后的非 RK 设备发查询，已停止。" \
                          + _rk_read_diagnostic(identity_diag)
                return r
            known = _rk_known_models()
            if model not in known:
                r.error = f"身份帧有效，但型号 {model[0]:02X}:{model[1]:04X} 不在已知 RK 电池型号表；未发送电量请求"
                return r
            r.title = f"RK {known[model]} 键盘"
            battery_diag: dict = {}
            battery = _read_reply(dev, 0x4A, 2, diagnostics=battery_diag)
            decoded = _rk_battery(battery) if battery is not None else None
            if decoded is None:
                r.error = f"已识别 {known[model]}，但 0x4A 电量回复无效；{_rk_read_diagnostic(battery_diag)}"
                return r
            r.level, charging = decoded
            r.status = "充电中" if charging else ""
            r.detail = "RK 2.4G 接收器电量回复（命令 0x4A）"
            return r
    except Exception as e:
        r.error = f"读取失败：{e}"
        return r


def _rk_known_models() -> dict[tuple[int, int], str]:
    """Known battery-capable RK identities from the receiver protocol reference."""
    models = [
        (0x03, 0x0001, "H81RGB"), (0x03, 0x0005, "M75"), (0x03, 0x0011, "R87RGB"),
        (0x03, 0x003E, "H81RGB N"), (0x03, 0x0053, "R98 RGB"), (0x03, 0x006E, "R65RGB"),
        (0x03, 0x0071, "G98"), (0x03, 0x007F, "R75RGB"), (0x03, 0x00A7, "M75RGB"),
        (0x03, 0x00B1, "S75RGB"), (0x03, 0x00B9, "H81RGB N"), (0x03, 0x012F, "R65RGB"),
        (0x03, 0x0133, "R75"), (0x03, 0x0156, "R87Pro"), (0x03, 0x0180, "R87Pro"),
        (0x03, 0x0199, "F75"), (0x03, 0x01CC, "F75"), (0x03, 0x01FC, "L75"),
        (0x03, 0x0226, "R65"), (0x03, 0x0301, "R75"), (0x03, 0x0305, "M65"),
        (0x03, 0x0306, "M70"), (0x03, 0x030F, "R98Pro"), (0x03, 0x0311, "L75"),
        (0x03, 0x0316, "M65"), (0x03, 0x031C, "M70"), (0x03, 0x0341, "F99"),
        (0x03, 0x0345, "756"), (0x03, 0x0352, "M70"), (0x03, 0x0353, "M70"),
        (0x03, 0x0354, "M65"), (0x03, 0x0355, "M65"), (0x03, 0x0357, "Mono61"),
        (0x03, 0x037B, "R87S"), (0x03, 0x0390, "M70"), (0x03, 0x0395, "L75"),
        (0x03, 0x0396, "L75"), (0x03, 0x0397, "M65"), (0x03, 0x03A9, "X104"),
        (0x03, 0x03AA, "G87"), (0x03, 0x03AE, "K99"), (0x03, 0x03CD, "L75"),
        (0x03, 0x0405, "RK68"), (0x03, 0x0524, "R75Pro V2"), (0x03, 0x0528, "RK61"),
        (0x03, 0x054E, "R104Pro"), (0x03, 0x0554, "R104Pro"), (0x03, 0x0556, "R104Pro"),
        (0x03, 0x055A, "CB68"), (0x03, 0x055B, "CB75"), (0x03, 0x055D, "R104Pro"),
        (0x03, 0x0560, "R104Pro"), (0x03, 0x0572, "L75"), (0x03, 0x0576, "L75"),
        (0x03, 0x0578, "RK84"), (0x03, 0x0579, "F99"), (0x03, 0x057A, "F99"),
        (0x03, 0x0587, "Mono75"), (0x06, 0x0003, "S98"), (0x06, 0x0004, "M75"),
        (0x06, 0x000C, "N80"), (0x06, 0x000F, "S85"), (0x06, 0x001E, "M75N"),
        (0x06, 0x0023, "S98"), (0x06, 0x0029, "N99"), (0x06, 0x002A, "M87"),
        (0x06, 0x002C, "S98"), (0x06, 0x0039, "M87"), (0x06, 0x0049, "M87"),
        (0x06, 0x004C, "S85"), (0x06, 0x004E, "L98"), (0x06, 0x0054, "M20"),
        (0x06, 0x0056, "A70"), (0x06, 0x0060, "M100"), (0x06, 0x006B, "S98"),
        (0x06, 0x006C, "N80"), (0x06, 0x006D, "S98"), (0x06, 0x006E, "S98"),
        (0x06, 0x0072, "S98"), (0x06, 0x0073, "S98"), (0x06, 0x0074, "S98"),
        (0x06, 0x0076, "M100"), (0x06, 0x0077, "S98"), (0x06, 0x0078, "S98"),
        (0x06, 0x0079, "S98"), (0x06, 0x0089, "S104"), (0x06, 0x008A, "N99"),
        (0x06, 0x008B, "N99"), (0x06, 0x008E, "S85"), (0x06, 0x008F, "S85"),
        (0x06, 0x0090, "S85"), (0x06, 0x0091, "M100"), (0x06, 0x0093, "M100"),
        (0x06, 0x0096, "M87"), (0x06, 0x0097, "M87"), (0x06, 0x0098, "M87"),
        (0x06, 0x0099, "M87"), (0x06, 0x009A, "M87"), (0x06, 0x00B1, "L75Pro"),
        (0x06, 0x00C6, "M100"), (0x06, 0x00CD, "N99"), (0x06, 0x00D1, "M75"),
        (0x06, 0x00D2, "M75"), (0x06, 0x00D6, "S104"), (0x06, 0x00E1, "S104"),
        (0x06, 0x00E2, "S104"), (0x06, 0x00F0, "M75"), (0x06, 0x00F1, "M75"),
        (0x06, 0x0109, "S104"), (0x06, 0x0112, "M75"),
        (0x0A, 0x0004, "R87Pro"), (0x0A, 0x0006, "F75"), (0x0A, 0x0015, "T75"),
        (0x0A, 0x0020, "R98Pro"), (0x0A, 0x0021, "X87"), (0x0A, 0x0022, "R98Pro"),
        (0x0A, 0x0025, "A72"), (0x0A, 0x003B, "R108Pro"), (0x0A, 0x003D, "X87"),
        (0x0A, 0x003F, "R98Pro"), (0x0A, 0x0043, "R98Pro"),
        (0x0A, 0x0045, "K71R Pro"), (0x0A, 0x0046, "R98Pro V2"),
    ]
    return {(family, number): name for family, number, name in models}


def _parse_rapoo_report(report: Optional[bytes]) -> Optional[tuple[int, bool]]:
    """Decode the documented seven-byte Rapoo battery/status push frame."""
    if (report and len(report) == 7 and report[0:2] == bytes((0xBB, 0xB0))
            and report[2] == 0x01 and report[5] in (0x01, 0x02)
            and 1 <= report[6] <= 100):
        return report[6], report[5] == 0x02
    return None


def read_rapoo() -> Reading:
    """Passively read documented Rapoo MT760 receiver battery status."""
    r = Reading("雷柏鼠标", "未收到状态")
    iface = next((d for d in hw.enumerate_hid()
                  if (d.vid, d.pid, d.usage_page, d.usage, d.input_len)
                  == (RAPOO_VID, RAPOO_PID, RAPOO_USAGE_PAGE, RAPOO_USAGE, 7)), None)
    if iface is None:
        r.error = "未找到雷柏 2.4G 状态接口 (24AE:1870)"
        return r
    r.subtitle = f"{iface.vid_pid} · {iface.product or 'Rapoo 2.4G 接收器'}"
    try:
        with hw.HidDevice(iface.path, write=False) as dev:
            # MT760's receiver pushes status every ~3s while the mouse is active.
            # Listening is read-only; never send an undocumented command.
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                report = dev.read_input(timeout_ms=min(500, max(1, int((deadline - time.monotonic()) * 1000))))
                decoded = _parse_rapoo_report(report)
                if decoded is not None:
                    r.level, charging = decoded
                    r.status = "充电中" if charging else ""
                    r.detail = "Rapoo MT760 2.4G 被动状态报告（BB B0）"
                    return r
        r.error = "等待 4 秒未收到有效状态；请移动鼠标后重试"
    except Exception as e:
        r.error = f"读取失败：{e}"
    return r


def read_all() -> list[Reading]:
    return [read_rk(), read_rapoo()]


# ==========================================================================
# 命令行模式
# ==========================================================================
def cli_once() -> None:
    for r in read_all():
        if r.ok:
            print(f"{r.title}: {r.level}%   {r.detail}")
            if r.extra:
                print(f"    {r.extra}")
        else:
            print(f"{r.title}: 读取失败 —— {r.error}")


# ==========================================================================
# 界面
# ==========================================================================
BG = "#f4f6fa"
PANEL = "#ffffff"
PANEL2 = "#e9edf4"
FG = "#182230"
MUTED = "#667085"
FONT = ("Microsoft YaHei UI", 10)

LEVEL_STYLE = [
    (60, "#16845b", "电量充足"),
    (30, "#b7791f", "电量中等"),
    (0,  "#c2413b", "电量偏低"),
]


def level_color(level: Optional[int]) -> str:
    if level is None:
        return MUTED
    for threshold, color, _ in LEVEL_STYLE:
        if level >= threshold:
            return color
    return LEVEL_STYLE[-1][1]


class DeviceCard:
    """一块设备卡片。"""

    def __init__(self, parent, title: str, style):
        from tkinter import ttk

        self.style = style
        self.progress_style = f"Card{id(self)}.Horizontal.TProgressbar"
        self.style.configure(self.progress_style, background="#356AE6",
                             troughcolor="#E9EDF4", borderwidth=0, thickness=9)
        self.frame = ttk.Frame(parent, style="Card.TFrame", padding=(20, 18))
        head = ttk.Frame(self.frame, style="Card.TFrame")
        head.pack(fill="x")
        self.lab_title = ttk.Label(head, text=title, style="CardTitle.TLabel")
        self.lab_title.pack(side="left")
        self.lab_badge = ttk.Label(head, text="等待读取", style="BadgeIdle.TLabel", padding=(9, 3))
        self.lab_badge.pack(side="right")

        self.lab_sub = ttk.Label(self.frame, text="正在读取…", style="CardSub.TLabel")
        self.lab_sub.pack(anchor="w", pady=(5, 13))
        ttk.Separator(self.frame).pack(fill="x")

        levelrow = ttk.Frame(self.frame, style="Card.TFrame")
        levelrow.pack(fill="x", pady=(14, 0))
        self.lab_level = ttk.Label(levelrow, text="--", style="CardBig.TLabel")
        self.lab_level.pack(side="left")
        self.lab_status = ttk.Label(levelrow, text="", style="CardStatus.TLabel")
        self.lab_status.pack(side="left", padx=(12, 0), pady=(12, 0))

        self.bar = ttk.Progressbar(self.frame, mode="determinate", maximum=100,
                                   style=self.progress_style)
        self.bar.pack(fill="x", pady=(12, 16))

        self.lab_detail = ttk.Label(self.frame, text="", style="CardSub.TLabel",
                                    wraplength=310, justify="left")
        self.lab_detail.pack(anchor="w", fill="x")
        self.lab_extra = ttk.Label(self.frame, text="", style="CardSub.TLabel",
                                   wraplength=310, justify="left")
        self.lab_extra.pack(anchor="w", fill="x", pady=(5, 0))

    def update(self, r: Reading) -> None:
        self.lab_sub.configure(text=r.subtitle)
        if r.ok:
            color = level_color(r.level)
            self.lab_level.configure(text=f"{r.level}%", foreground=color)
            self.lab_status.configure(text=r.status if r.status not in ("未知", "状态未知") else "")
            self.lab_badge.configure(text="已连接", style="BadgeGood.TLabel")
            self.bar["value"] = r.level or 0
            self.style.configure(self.progress_style, background=color)
            self.lab_detail.configure(text=r.detail)
            self.lab_extra.configure(text=r.extra)
        else:
            self.lab_level.configure(text="--", foreground=MUTED)
            self.lab_status.configure(text="")
            self.lab_badge.configure(text="需检查", style="BadgeWarn.TLabel")
            self.bar["value"] = 0
            self.style.configure(self.progress_style, background="#98A2B3")
            self.lab_detail.configure(text=r.error or "暂未读取到设备电量")
            self.lab_extra.configure(text=r.extra)


def build_ui():
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title(tc.UI_TITLE)
    root.configure(bg=BG)
    root.geometry("780x570")
    root.minsize(700, 530)

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=FG, font=FONT)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("TLabel", background=BG, foreground=FG, font=FONT)
    style.configure("H1.TLabel", background=BG, foreground=FG,
                    font=("Microsoft YaHei UI", 20, "bold"))
    style.configure("Muted.TLabel", background=BG, foreground=MUTED,
                    font=("Microsoft YaHei UI", 9))
    style.configure("CardTitle.TLabel", background=PANEL, foreground=FG,
                    font=("Microsoft YaHei UI", 13, "bold"))
    style.configure("CardSub.TLabel", background=PANEL, foreground=MUTED,
                    font=("Microsoft YaHei UI", 9))
    style.configure("CardStatus.TLabel", background=PANEL, foreground=MUTED,
                    font=("Microsoft YaHei UI", 10, "bold"))
    style.configure("CardBig.TLabel", background=PANEL, foreground="#16845b",
                    font=("Microsoft YaHei UI", 42, "bold"))
    style.configure("BadgeIdle.TLabel", background="#EEF1F6", foreground="#667085",
                    font=("Microsoft YaHei UI", 9, "bold"))
    style.configure("BadgeGood.TLabel", background="#E7F6EE", foreground="#147A4B",
                    font=("Microsoft YaHei UI", 9, "bold"))
    style.configure("BadgeWarn.TLabel", background="#FFF2E5", foreground="#A85A13",
                    font=("Microsoft YaHei UI", 9, "bold"))
    style.configure("TButton", background="#E8EDF6", foreground=FG, borderwidth=0,
                    focusthickness=0, padding=(14, 8), font=FONT)
    style.map("TButton", background=[("active", "#DDE5F2"), ("disabled", "#E8EBF0")],
              foreground=[("disabled", "#8A93A2")])
    style.configure("Accent.TButton", background="#356AE6", foreground="#ffffff")
    style.map("Accent.TButton", background=[("active", "#2859C5")])
    style.configure("TCheckbutton", background=BG, foreground=FG, font=FONT)
    style.configure("TCombobox", fieldbackground="#EEF1F6", background="#EEF1F6",
                    foreground=FG)

    state = {"busy": False, "auto": True, "interval": 60, "after_id": None,
             "starting": False, "started_at": 0.0}
    # Tkinter 不是线程安全的：后台线程只往队列里放结果，主线程统一取出来处理
    results: "queue.Queue[tuple]" = queue.Queue()

    cfg = tc.load_config()
    state["interval"] = int(cfg["interval"])

    # ---- 顶部 ----
    head = ttk.Frame(root, padding=(22, 20, 22, 12))
    head.pack(fill="x")
    titlebox = ttk.Frame(head)
    titlebox.pack(side="left", fill="x", expand=True)
    ttk.Label(titlebox, text=tc.UI_TITLE, style="H1.TLabel").pack(anchor="w")
    ttk.Label(titlebox, text="查看 2.4G 键盘与鼠标电量 · 本地读取，不上传数据",
              style="Muted.TLabel").pack(anchor="w", pady=(3, 0))

    v_auto = tk.BooleanVar(value=True)
    v_interval = tk.StringVar(
        value=dict((s, l) for s, l in tc.INTERVAL_CHOICES).get(state["interval"], "1 分钟"))

    def on_auto():
        state["auto"] = v_auto.get()
        _reschedule()

    btn = ttk.Button(head, text="立即刷新", style="Accent.TButton")
    btn.pack(side="right")
    ttk.Checkbutton(head, text="自动刷新", variable=v_auto,
                    command=on_auto).pack(side="right", padx=(0, 12))

    # ---- 卡片 ----
    body = ttk.Frame(root, padding=(22, 2, 22, 12))
    body.pack(fill="both", expand=True)
    body.columnconfigure(0, weight=1, uniform="card")
    body.columnconfigure(1, weight=1, uniform="card")
    body.rowconfigure(0, weight=1)

    card_keyboard = DeviceCard(body, "RK 无线键盘", style)
    card_keyboard.frame.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
    card_mouse = DeviceCard(body, "雷柏无线鼠标", style)
    card_mouse.frame.grid(row=0, column=1, sticky="nsew", padx=(9, 0))

    foot = ttk.Label(root, text="正在读取…", style="Muted.TLabel", padding=(22, 5))
    foot.pack(fill="x", side="bottom")

    # ---- 设置区 ----
    setbar = ttk.Frame(root, style="Panel.TFrame", padding=(18, 13))
    setbar.pack(fill="x", padx=22, pady=(0, 8))

    def refresh_tray_state():
        if state.get("starting"):
            return                              # 正在启动，别覆盖提示文字
        if state.get("notice") and time.time() < state.get("notice_until", 0):
            lab_tray.configure(text=state["notice"])   # 临时提示优先显示
            btn_tray.configure(state="normal",
                               text="退出托盘程序" if tc.is_tray_running()
                               else "启动托盘程序")
            return
        state["notice"] = ""
        running = tc.is_tray_running()
        btn_tray.configure(state="normal",
                           text="退出托盘程序" if running else "启动托盘程序")
        lab_tray.configure(text="托盘运行中：右键托盘图标即可打开本窗口"
                                if running else "托盘未运行：不会后台自动刷新")

    def notify(text: str, seconds: float = 8.0) -> None:
        """在状态标签上显示一条临时提示。"""
        state["notice"] = text
        state["notice_until"] = time.time() + seconds
        refresh_tray_state()

    def on_interval(_event=None):
        sec = dict((label, sec) for sec, label in tc.INTERVAL_CHOICES)[v_interval.get()]
        cfg["interval"] = sec
        tc.save_config(cfg)
        state["interval"] = sec
        tc.post_to_tray(tc.MSG_RELOAD)      # 让托盘立刻换间隔
        _reschedule()
        refresh()

    def on_boot():
        want = bool(v_boot.get())
        ok = tc.set_autostart(want)
        cfg["autostart"] = want
        tc.save_config(cfg)
        tc.post_to_tray(tc.MSG_RELOAD)
        if want and not ok:
            notify("开机自启设置失败：无法创建启动文件夹快捷方式")
        elif want:
            notify("已加入开机自启（任务管理器 →「启动」标签里能看到 电量托盘）", 12)
        else:
            notify("已取消开机自启")

    def tray_done(ok: bool):
        state["starting"] = False
        refresh_tray_state()
        if not ok:
            notify("启动失败：可双击桌面「电量托盘」再试", 12)

    def on_links():
        btn_link.configure(state="disabled", text="正在创建…")

        def work():
            try:
                r = tc.install_desktop_links()
            except Exception as e:
                traceback.print_exc()
                r = {"folder": "", "links": {}, "errors": [str(e)]}
            results.put(("links", r))

        threading.Thread(target=work, daemon=True).start()

    def links_done(r: dict):
        import tkinter.messagebox as mb
        btn_link.configure(state="normal", text="重建桌面链接")
        bits = []
        kind = r.get("folder") or ""
        if kind:
            bits.append(f"文件夹→{win_link.KIND_LABEL.get(kind, kind)}")
        for name, k in (r.get("links") or {}).items():
            bits.append(f"{name}→{win_link.KIND_LABEL.get(k, k)}")
        if bits:
            notify("桌面链接已更新：" + "；".join(bits), 12)
        else:
            notify("桌面链接创建失败", 12)
        if r.get("errors"):
            mb.showwarning("桌面链接", "\n".join(r["errors"]))

    def on_tray_toggle():
        if tc.is_tray_running():
            tc.post_to_tray(tc.MSG_QUIT)
            for delay in (600, 1500, 3000):
                root.after(delay, refresh_tray_state)
            return

        # 启动要等托盘窗口真正出现（pythonw 是静默进程），放后台线程做，别卡界面
        state["starting"] = True
        state["started_at"] = time.time()
        btn_tray.configure(state="disabled", text="正在启动…")
        lab_tray.configure(text="正在启动托盘程序…")

        def work():
            try:
                ok = tc.start_tray_app()
            except Exception:
                traceback.print_exc()
                ok = False
            results.put(("tray", ok))          # 交给主线程处理

        threading.Thread(target=work, daemon=True).start()

    # 设置区：分成偏好和托盘两行，避免按钮、说明文字挤成一团。
    row_a = ttk.Frame(setbar, style="Panel.TFrame")
    row_a.pack(fill="x")
    row_b = ttk.Frame(setbar, style="Panel.TFrame")
    row_b.pack(fill="x", pady=(12, 0))

    ttk.Label(row_a, text="偏好设置", style="CardTitle.TLabel").pack(side="left")
    ttk.Label(row_a, text="刷新间隔", style="CardSub.TLabel").pack(side="left", padx=(20, 7))
    combo = ttk.Combobox(row_a, textvariable=v_interval, width=8, state="readonly",
                         values=[label for _, label in tc.INTERVAL_CHOICES])
    combo.pack(side="left")
    combo.bind("<<ComboboxSelected>>", on_interval)

    v_boot = tk.BooleanVar(value=tc.is_autostart_enabled())
    ttk.Checkbutton(row_a, text="开机自启（任务管理器可见）", variable=v_boot,
                    command=on_boot).pack(side="left", padx=(18, 0))

    btn_tray = ttk.Button(row_b, text="退出托盘程序", command=on_tray_toggle)
    btn_tray.pack(side="right")
    btn_link = ttk.Button(row_b, text="重建桌面链接", command=on_links)
    btn_link.pack(side="right", padx=(0, 8))
    lab_tray = ttk.Label(row_b, text="", style="CardSub.TLabel")
    lab_tray.pack(side="right", padx=(0, 12))
    refresh_tray_state()

    # ---- 刷新逻辑 ----
    def apply(readings: list[Reading]):
        card_keyboard.update(readings[0])
        card_mouse.update(readings[1])
        ok = sum(1 for r in readings if r.ok)
        foot.configure(text=f"更新于 {time.strftime('%H:%M:%S')}   "
                            f"成功读取 {ok}/2 个设备"
                            + ("" if state["auto"] else "   （自动刷新已关闭）"))
        state["busy"] = False
        btn.configure(state="normal")

    def worker():
        try:
            readings = read_all()
        except Exception:
            traceback.print_exc()
            readings = [Reading("RK 键盘", "", error="读取异常"),
                        Reading("雷柏鼠标", "", error="读取异常")]
        results.put(("readings", readings))

    def refresh():
        if state["busy"]:
            return
        state["busy"] = True
        btn.configure(state="disabled")
        foot.configure(text="正在读取设备电量…")
        threading.Thread(target=worker, daemon=True).start()

    def _reschedule():
        if state["after_id"]:
            root.after_cancel(state["after_id"])
            state["after_id"] = None
        if state["auto"]:
            state["after_id"] = root.after(state["interval"] * 1000, _tick)

    def _tick():
        refresh()
        _reschedule()

    btn.configure(command=refresh)

    root.after(300, refresh)
    _reschedule()

    # 主线程统一处理后台线程的结果 + 跟随托盘状态
    def pump():
        try:
            while True:
                kind, payload = results.get_nowait()
                if kind == "readings":
                    apply(payload)
                elif kind == "tray":
                    tray_done(payload)
                elif kind == "links":
                    links_done(payload)
        except queue.Empty:
            pass
        except Exception:
            traceback.print_exc()
            state["busy"] = False
            state["starting"] = False
            btn.configure(state="normal")

        # 兜底：启动流程万一卡住，20 秒后放开按钮，别让它永久禁用
        if state["starting"] and time.time() - state["started_at"] > 20:
            state["starting"] = False
            refresh_tray_state()

        refresh_tray_state()        # FindWindowW 很便宜，顺带同步托盘状态
        root.after(1000, pump)

    root.after(1000, pump)
    # 托盘右键打开时保证窗口到前台
    def raise_me():
        try:
            root.lift()
            root.focus_force()
        except Exception:
            pass
    root.after(250, raise_me)
    return root


def main() -> None:
    parser = argparse.ArgumentParser(description="我的设备电量")
    parser.add_argument("--once", action="store_true", help="命令行读一次就退出")
    parser.add_argument("--install-links", action="store_true",
                        help="在桌面重建应用快捷方式")
    parser.add_argument("--autostart", choices=["on", "off", "status"],
                        help="开机自启：on 打开 / off 关闭 / status 查看")
    args = parser.parse_args()

    if args.install_links:
        r = tc.install_desktop_links()
        print("桌面链接：")
        print(f"  项目文件夹 {tc.DESKTOP_LINK_NAME} -> "
              f"{win_link.KIND_LABEL.get(r['folder'], r['folder'] or '创建失败')}")
        for name, kind in r["links"].items():
            print(f"  {name} -> {win_link.KIND_LABEL.get(kind, kind)}")
        for msg in r["errors"]:
            print("  注意：", msg)
        return

    if args.autostart:
        if args.autostart == "status":
            st = tc.autostart_status()
            print("开机自启：", "已启用" if st["enabled"] else "未启用")
            print("  方式：", st["method"])
            print("  快捷方式：", st["shortcut"],
                  "(存在)" if st["shortcut_exists"] else "(不存在)")
            print("  任务管理器状态：", st["taskmanager_state"])
            print("  目标：", st["target"])
            print("  旧注册表项：", "还在" if st["legacy_registry"] else "已清理")
        else:
            ok = tc.set_autostart(args.autostart == "on")
            print("已" + ("加入" if args.autostart == "on" else "取消") + "开机自启",
                  "" if ok else "（失败）")
        return

    if args.once:
        cli_once()
        return
    try:
        root = build_ui()
    except Exception:
        print("无法启动图形界面，改用命令行模式：")
        traceback.print_exc()
        cli_once()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
