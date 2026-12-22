Unicode True
RequestExecutionLevel user

!include "MUI2.nsh"

Name "设备电量查看器"
OutFile "dist\DeviceBatteryViewer-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\DeviceBatteryViewer"
InstallDirRegKey HKCU "Software\DeviceBatteryViewer" "InstallDir"

!define MUI_ABORTWARNING
!define MUI_ICON "${NSISDIR}\Contrib\Graphics\Icons\modern-install.ico"
!define MUI_UNICON "${NSISDIR}\Contrib\Graphics\Icons\modern-uninstall.ico"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Section "主程序" SEC_MAIN
  SetOutPath "$INSTDIR"
  File "dist\DeviceBatteryViewer.exe"
  WriteRegStr HKCU "Software\DeviceBatteryViewer" "InstallDir" "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\设备电量查看器"
  CreateShortcut "$SMPROGRAMS\设备电量查看器\设备电量查看器.lnk" "$INSTDIR\DeviceBatteryViewer.exe"
  CreateShortcut "$SMPROGRAMS\设备电量查看器\卸载设备电量查看器.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\设备电量查看器.lnk" "$INSTDIR\DeviceBatteryViewer.exe"
  CreateShortcut "$SMSTARTUP\电量托盘.lnk" "$INSTDIR\DeviceBatteryViewer.exe" "--tray"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Uninstall"
  Delete "$SMSTARTUP\电量托盘.lnk"
  Delete "$DESKTOP\设备电量查看器.lnk"
  Delete "$SMPROGRAMS\设备电量查看器\设备电量查看器.lnk"
  Delete "$SMPROGRAMS\设备电量查看器\卸载设备电量查看器.lnk"
  RMDir "$SMPROGRAMS\设备电量查看器"
  Delete "$INSTDIR\DeviceBatteryViewer.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\DeviceBatteryViewer"
SectionEnd
