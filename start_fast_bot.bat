@echo off
cd /d C:\Users\Administrator\telemusic
title Fast Music Bot

echo ====================================
echo    ULTRA-FAST MUSIC BOT LAUNCHER
echo ====================================
echo.

REM Set FFmpeg path
set FFMPEG_PATH=C:\Users\Administrator\Downloads\ffmpeg-master-latest-win64-gpl-shared\ffmpeg-master-latest-win64-gpl-shared\bin
set PATH=%FFMPEG_PATH%;%PATH%

echo [1/3] Checking FFmpeg...
%FFMPEG_PATH%\ffmpeg.exe -version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ FFmpeg not found!
    pause
    exit /b
)
echo ✅ FFmpeg ready

echo [2/3] Creating fast temp directory...
if not exist C:\TempMusic mkdir C:\TempMusic
echo ✅ Temp dir ready

echo [3/3] Starting bot...
echo.
echo ====================================
echo 🚀 Bot is running in FAST mode!
echo ⚡ Expected response time: 2-3 seconds
echo ====================================
echo.

python fast_music_bot.py

pause