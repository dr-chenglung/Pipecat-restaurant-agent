@echo off
setlocal
chcp 65001 >nul
rem ============================================================
rem  悅來餐廳 語音訂位客服 - 停止 bot + admin + client
rem  只結束 start.bat 啟動的視窗（依 .run\pids.txt 記錄的 PID），
rem  連同視窗裡的子行程一起結束；其他視窗與程式不受影響
rem ============================================================

echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\services.ps1" stop
echo.
endlocal
