@echo off
cd /d "%~dp0"
echo YouTube Shorts Uploader UI を起動します...
echo ブラウザで http://localhost:8000 を開いてください
echo 停止するには Ctrl+C を押してください
echo.
uvicorn web_ui.server:app --host 127.0.0.1 --port 8000
pause
