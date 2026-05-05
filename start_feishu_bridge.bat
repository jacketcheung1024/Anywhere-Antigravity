@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==========================================
echo    Anywhere-Antigravity Feishu Bridge
echo ==========================================
echo 正在启动桥接服务...
python feishu_bridge.py
pause
