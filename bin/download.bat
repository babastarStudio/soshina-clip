@echo off
rem soshina-clip: double-click to download the videos listed in fetch_list.txt
rem (ASCII only + CRLF on purpose: cmd.exe misreads UTF-8 Japanese in .bat files)
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
where yt-dlp >nul 2>nul || winget install -e --id yt-dlp.yt-dlp --accept-source-agreements --accept-package-agreements
where deno >nul 2>nul || winget install -e --id DenoLand.Deno --accept-source-agreements --accept-package-agreements
where ffmpeg >nul 2>nul || winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY where python >nul 2>nul && set PY=python
if not defined PY (
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  echo.
  echo Python was installed. Please close this window and double-click download.bat again.
  pause
  exit /b
)
yt-dlp -U
%PY% pc_fetch.py
echo.
echo Done. Keep the PC on until Google Drive finishes uploading (see the Drive icon at the bottom right).
pause
