@echo off
chcp 65001 >nul
echo ==========================================
echo    正在为你配置 Anywhere-Antigravity 开机静默启动...
echo ==========================================

set "VBS_PATH=%~dp0run_hidden.vbs"
set "STARTUP_FOLDER=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT_PATH=%STARTUP_FOLDER%\AnywhereAntigravity.lnk"

REM 使用临时 VBS 脚本创建快捷方式
echo Set oWS = WScript.CreateObject("WScript.Shell") > CreateShortcut.vbs
echo sLinkFile = "%SHORTCUT_PATH%" >> CreateShortcut.vbs
echo Set oLink = oWS.CreateShortcut(sLinkFile) >> CreateShortcut.vbs
echo oLink.TargetPath = "%VBS_PATH%" >> CreateShortcut.vbs
echo oLink.WorkingDirectory = "%~dp0" >> CreateShortcut.vbs
echo oLink.Save >> CreateShortcut.vbs

cscript /nologo CreateShortcut.vbs
del CreateShortcut.vbs

echo.
echo ✅ 配置成功！
echo 快捷方式已添加至: %STARTUP_FOLDER%
echo 下次开机，系统将在后台默默启动飞书控制桥。
echo.
pause
