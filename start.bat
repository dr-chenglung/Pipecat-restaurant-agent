@echo off
setlocal
chcp 65001 >nul
rem ============================================================
rem  悅來餐廳 語音訂位客服 - 一鍵啟動 bot + admin + client
rem  各自開一個新視窗執行；視窗的 PID 會記在 .run\pids.txt，
rem  stop.bat 只會關閉這裡開的視窗，不會動到其他視窗
rem ============================================================

echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\services.ps1" start
if errorlevel 1 (
    echo.
    endlocal
    exit /b 1
)

echo.
echo 三個服務已在各自的視窗啟動。
echo   - 訂位專線網頁：http://localhost:5173
echo   - 店員管理後台：http://localhost:7861/admin
echo   - bot 後端 API：http://localhost:7860
echo 要停止服務，執行 stop.bat（只會關閉上面這三個視窗）。
echo.
endlocal
