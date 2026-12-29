@echo off
chcp 65001 >nul
title github-to-video 操作台
cd /d "%~dp0"

echo.
echo   github-to-video 操作台
echo   ------------------------
echo.

where node >nul 2>nul || (echo   [缺] Node.js 没装或不在 PATH & pause & exit /b 1)
where ffmpeg >nul 2>nul || (echo   [缺] ffmpeg 没装或不在 PATH & pause & exit /b 1)

echo   正在启动，浏览器会自动打开…
echo   关掉这个黑窗口 = 停止服务
echo.

start "" http://127.0.0.1:8899/
python tools\console.py --port 8899 --root "%~dp0.."
