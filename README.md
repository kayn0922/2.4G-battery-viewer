# 设备电量查看器

Windows 10/11 上读取 RK 2.4G 键盘与雷柏鼠标电量的小工具。通过 HID 接口直接读取，不联网、不上传设备数据。

## 支持设备

| 设备 | VID:PID | 读取方式 |
|---|---|---|
| RK 2.4G 键盘 | `258A:0150` | 先验证接收器返回的 RK 键盘身份，再尝试电量命令 `0x4A`。当前型号/接口未验证或无有效回复时会明确报错，不猜测电量。|
| 雷柏 2.4G 鼠标 | `24AE:1870` | 被动监听接收器的 `BB B0` 状态帧，不发送未验证命令。 |

> 设备 VID/PID 和协议支持范围有限。当前 RK 接收器若枚举为其他 PID（例如 `258A:01AF`），应用会报告未找到目标接口。

## 安装

- 推荐：安装 NSIS 后，在仓库目录运行 `makensis installer.nsi`。生成 `dist/DeviceBatteryViewer-Setup.exe`，安装到当前 Windows 用户的 `%LOCALAPPDATA%\Programs\DeviceBatteryViewer`，无需管理员权限。
- 单文件应用：`dist/DeviceBatteryViewer.exe`。
- 安装会建立桌面、开始菜单、卸载和启动文件夹快捷方式。
- 卸载：开始菜单 →「设备电量查看器」→「卸载设备电量查看器」。卸载保留 `%LOCALAPPDATA%\DeviceBatteryViewer` 用户配置。

## 使用

- 双击桌面或开始菜单「设备电量查看器」打开简洁面板。
- 托盘显示两个设备电量；左键托盘图标刷新，右键打开面板。
- 雷柏若未上报状态，移动鼠标后再刷新。
- 面板可调托盘刷新间隔、开关开机自启和退出托盘。
- RK 读数需要目标接收器接口、已识别型号身份及有效电量回复；未满足时会显示原因。

## 从源码构建

需要 Windows、Python 3.10+（含 tkinter）、PyInstaller 和 NSIS：

```powershell
python -m pip install pyinstaller
python -m PyInstaller --clean --noconfirm --distpath dist --workpath build DeviceBatteryViewer.spec
makensis installer.nsi
```

产物：`dist/DeviceBatteryViewer.exe` 与 `dist/DeviceBatteryViewer-Setup.exe`。

## 隐私

- 不联网、不发送遥测。
- 不创建日志文件。
- 运行设置和 PID 文件写入当前用户的 `%LOCALAPPDATA%\DeviceBatteryViewer`。
