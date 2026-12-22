# 设备电量查看器

Windows 10/11 上读取 RK 2.4G 键盘与雷柏鼠标电量的小工具。通过 HID 接口直接读取，不联网、不上传设备数据。

## 支持设备

| 设备 | VID:PID | 读取方式 |
|---|---|---|
| RK 2.4G 键盘 | `258A:0150` | 先验证接收器返回的 RK 键盘身份，再尝试电量命令 `0x4A`。型号未确认时不会继续发送电量查询，也不会猜测电量。|
| 雷柏 2.4G 鼠标 | `24AE:1870` | 被动监听接收器的 `BB B0` 状态帧，不发送未验证命令。 |

> RK 协议来源于 RK 驱动静态协议分析及社区交叉参考，尚未在所有键盘型号上实测。若身份请求没有任何回应，界面会显示“未收到 Input Report”；这是当前已知的实机限制，不代表 RK 电量已支持。若接收器枚举为其他 PID（例如 `258A:01AF`），应用会报告未找到目标接口。

## 安装

运行 `dist/DeviceBatteryViewer-Setup.exe`。它会安装到当前 Windows 用户的 `%LOCALAPPDATA%\Programs\DeviceBatteryViewer`，不需要管理员权限；并创建桌面、开始菜单、卸载和托盘启动快捷方式。

卸载：开始菜单 →「设备电量查看器」→「卸载设备电量查看器」。卸载保留 `%LOCALAPPDATA%\DeviceBatteryViewer` 用户配置。

## 使用

- 双击桌面或开始菜单「设备电量查看器」打开简洁面板。
- 托盘显示两个设备电量；左键托盘图标刷新，右键打开面板。
- 雷柏若未上报状态，移动鼠标后再刷新。
- 面板可调托盘刷新间隔、开关开机自启和退出托盘。
- RK 读数需要目标接收器接口、已识别型号身份及有效电量回复；未满足时会显示原因。

## 从源码构建

需要 Windows、Python 3.10+（含 tkinter）和 PyInstaller：

```powershell
python -m pip install pyinstaller
python -m PyInstaller --clean --noconfirm --distpath dist --workpath build DeviceBatteryViewer.spec
```

产物：`dist/DeviceBatteryViewer-Setup.exe`。

## GitHub 云构建

- 推送到 `main` 或 `workbuddy/rk-rapoo-battery`，或提交面向这些分支的 PR 时自动构建。
- 也可在 GitHub 仓库的 **Actions → Windows installer build → Run workflow** 手动启动。
- 成功后进入对应运行记录，在 **Artifacts** 下载 `DeviceBatteryViewer-Windows-Setup`（保留 14 天）。
- 云构建只上传 Actions 工件，不创建 GitHub Release。

## 隐私

- 不联网、不发送遥测。
- 不创建日志文件。
- 运行设置和 PID 文件写入当前用户的 `%LOCALAPPDATA%\DeviceBatteryViewer`。
