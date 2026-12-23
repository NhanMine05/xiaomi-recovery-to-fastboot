@echo off
setlocal enabledelayedexpansion
set "PWSH="
if exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramFiles%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramW6432%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramW6432%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH set "PWSH=powershell"
chcp 936 >nul
cd /d "%~dp0"

rem ============================================================
rem  Module con sua loi/chan doan  (k100pm_tool.bat goi qua call, cung co the nhap dup chay rieng)
rem  Cach dung: k100pm_diag.bat logcat|adbfix
rem  Bien moi truong do script chinh truyen vao: SER / ADBFLAGS / ADBLOGDIR
rem ============================================================

set "TASK=%~1"
set "NOPAUSE=%~2"
set "ADB=adb.exe"
if not exist "adb.exe" (
    echo [That bai] Khong tim thay adb.exe
    pause & exit /b 1
)
set "BIN=/data/local/tmp"
if not defined ADBLOGDIR set "ADBLOGDIR=%~dp0..\_tmp"
if not exist "!ADBLOGDIR!" md "!ADBLOGDIR!" >nul 2>&1
set "ANDROID_ADB_LOG_PATH=!ADBLOGDIR!\adb.log"
set "OUT=%~dp0..\_out"
if not exist "!OUT!" md "!OUT!" >nul 2>&1
call :GETTS

if defined TASK goto RUN_!TASK!

:MENU
cls
echo ==================================================
echo    Sua loi / Chan doan
echo ==================================================
echo    [1] Bat logcat  (Thoi gian thuc, bam Ctrl+C de ket thuc)
echo    [2] Thu thap goi crash  (crash buffer + dropbox + dmesg)
echo    [3] Sua adb daemon
echo    [0] Quay lai
echo ==================================================
set "C="
set /p "C=  Lua chon: "
if "!C!"=="1" goto RUN_logcat
if "!C!"=="2" goto RUN_crash
if "!C!"=="3" goto RUN_adbfix
goto END

rem ------------------------------------------------------------
rem  Bat logcat thoi gian thuc
rem ------------------------------------------------------------

:RUN_logcat
if not defined SER call :PICK
if not defined SER (
    echo [Canh bao] Khong co thiet bi da cap quyen
    goto END
)
set "F=!OUT!\logcat_!TS!.log"
echo.
echo    Dang ghi vao: !F!
echo    Tai hien lai loi xong bam Ctrl+C de ket thuc
echo --------------------------------------------------
%ADB% !ADBFLAGS! -s !SER! logcat -b all -v threadtime > "!F!" 2>&1
echo.
echo    Da luu: !F!
start "" explorer "!OUT!"
goto END

rem ------------------------------------------------------------
rem  Goi crash
rem ------------------------------------------------------------

:RUN_crash
if not defined SER call :PICK
if not defined SER (
    echo [Canh bao] Khong co thiet bi da cap quyen
    goto END
)
set "D=!OUT!\crash_!TS!"
if not exist "!D!" md "!D!" >nul 2>&1
echo    Dang thu thap vao: !D!
echo --------------------------------------------------
echo    [1/4] Bo dem crash ...
%ADB% !ADBFLAGS! -s !SER! logcat -b crash -d -v threadtime > "!D!\crash_buffer.txt" 2>&1
echo    [2/4] dropbox ...
%ADB% !ADBFLAGS! -s !SER! shell dumpsys dropbox --print > "!D!\dropbox.txt" 2>&1
echo    [3/4] dmesg ...
%ADB% !ADBFLAGS! -s !SER! shell "dmesg" > "!D!\dmesg.txt" 2>&1
if not exist "!D!\dmesg.txt" echo    (dmesg can root, bo qua) > "!D!\dmesg.txt"
echo    [4/4] Thu muc ANR ...
%ADB% !ADBFLAGS! -s !SER! shell "ls -l /data/anr" > "!D!\anr_list.txt" 2>&1
echo.
echo    Hoan tat. Neu can bugreport thi bam *#*#284#*#* tren ban phim goi dien thoai se nhanh hon
start "" explorer "!D!"
goto END

rem ------------------------------------------------------------
rem  Sua adb daemon
rem ------------------------------------------------------------

:RUN_adbfix
cls
echo ==================================================
echo    Sua adb daemon
echo ==================================================
echo    Moi truong hien tai:
echo      TEMP                    !TEMP!
echo      ANDROID_ADB_LOG_PATH    !ANDROID_ADB_LOG_PATH!
echo      Tham so ADB             !ADBFLAGS!
echo --------------------------------------------------
echo    [1/5] Xoa adb.log ton dong ...
if exist "!ANDROID_ADB_LOG_PATH!" (
    attrib -r -s -h "!ANDROID_ADB_LOG_PATH!" >nul 2>&1
    del /f /q "!ANDROID_ADB_LOG_PATH!" >nul 2>&1
    echo          Da don dep
) else (
    echo          Khong co file ton dong
)
echo    [2/5] Ket thuc toan bo tien trinh adb ...
%ADB% !ADBFLAGS! kill-server >nul 2>&1
taskkill /f /im adb.exe >nul 2>&1
ping -n 2 127.0.0.1 >nul 2>&1
echo          Hoan tat
echo    [3/5] Khoi dong lai cong 5037 ...
set "ADBFLAGS="
%ADB% !ADBFLAGS! start-server > "!ADBLOGDIR!\_fix.txt" 2>&1
type "!ADBLOGDIR!\_fix.txt"
set "OK="
for /f "delims=" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%a"=="List of devices attached" set "OK=1"
if defined OK (
    echo          Cong 5037 binh thuong
    goto FIX_SHOW
)
echo    [4/5] Cong 5037 khong len, thu cong 5038 ...
set "ADBFLAGS=-P 5038"
%ADB% !ADBFLAGS! start-server > "!ADBLOGDIR!\_fix.txt" 2>&1
type "!ADBLOGDIR!\_fix.txt"
for /f "delims=" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%a"=="List of devices attached" set "OK=1"
if defined OK (
    echo          Cong 5038 kha dung
    echo.
    echo    Luu y: Tu go adb devices phai them -P 5038
) else (
    echo    [5/5] Ca 2 cong deu khong khoi dong duoc, xuat chan doan ...
    echo.
    set "PID="
    for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr /r /c:"127.0.0.1:5037 .*LISTENING"') do set "PID=%%p"
    if defined PID (
        echo    Cong 5037 bi PID !PID! chiem:
        %PWSH% -NoProfile -Command "(Get-Process -Id !PID! -ErrorAction SilentlyContinue).Path"
    ) else (
        echo    Khong co tien trinh nao lang nghe cong 5037
    )
    if exist "!ANDROID_ADB_LOG_PATH!" (
        echo    adb.log da duoc tao -^> tien trinh adb chay duoc, loi o cong hoac bat tay
    ) else (
        echo    adb.log chua duoc tao -^> adb.exe chua chay duoc: diet virus chan / chinh sach nhom / file hong
    )
    echo.
    echo    Thu tu kiem tra: Tat tro ly dien thoai va gia lap -^> Them adb.exe vao danh sach trang diet virus -^> Cai lai platform-tools
)

:FIX_SHOW
echo --------------------------------------------------
echo    Thiet bi hien tai:
%ADB% !ADBFLAGS! devices
goto END

rem ------------------------------------------------------------

:PICK
set "SER="
%ADB% !ADBFLAGS! start-server >nul 2>&1
for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%b"=="device" if not defined SER set "SER=%%a"
exit /b 0

rem ---- Dau thoi gian dinh dang co dinh: YYYYMMDD_HHMMSS ----
rem   Cach cu %DATE:~0,4% gia dinh ngay la yyyy/MM/dd; tren may dung MM/dd/yyyy hoac dd.MM.yyyy
rem   se tao ten co dau / va dau cach, lam hong thu muc log / sao luu.
rem   Thu tu lay gio: PowerShell -> wmic -> phan tich %DATE%; cuoi cung loc sach thanh so va gach duoi.

:GETTS
set "TS=" & set "_g="
for /f "delims=" %%t in ('%PWSH% -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss" 2^>nul') do if not defined _g set "_g=%%t"
if defined _g if "!_g:~8,1!"=="_" (set "TS=!_g!") else (set "TS=!_g:~0,8!_!_g:~8,6!")
if not defined TS for /f "tokens=1 delims=." %%t in ('wmic os get localdatetime 2^>nul ^| findstr /b /r "[0-9]"') do if not defined TS set "TS=%%t"
if defined TS if not "!TS:~8,1!"=="_" set "TS=!TS:~0,8!_!TS:~8,6!"
if not defined TS call :GETTS_D
if defined TS for %%c in ("/" ":" " " "-" "." "\") do set "TS=!TS:%%~c=!"
if not defined TS set "TS=19700101_000000"
exit /b 0

:GETTS_D
rem Du phong: Khi khong co PowerShell / wmic thi tach tu %DATE%; %1 co the bo trong, mac dinh dung %DATE% he thong
set "_gd=%~1"
if not defined _gd set "_gd=%DATE%"
set "_ga=" & set "_gb=" & set "_gc="
for /f "tokens=1-3 delims=/-. " %%a in ("!_gd!") do (set "_ga=%%a" & set "_gb=%%b" & set "_gc=%%c")
if not defined _gc exit /b 0
if not "!_ga:~3!"=="" goto :GETTS_D_YMD
rem Nam o cuoi: d/M/yyyy hay M/d/yyyy
set "_gy=!_gc!"
set /a _gn=1!_ga!-100
set /a _gn2=1!_gb!-100
if !_gn! GTR 12 goto :GETTS_D_DMY
if !_gn2! GTR 12 goto :GETTS_D_MDY
rem Ca 2 ben deu <=12: chi co the xem ky tu dau cua dinh dang ngay ngan he thong (d=ngay truoc, M=thang truoc)
set "_sf="
for /f "tokens=2*" %%p in ('reg query "HKCU\Control Panel\International" /v sShortDate 2^>nul ^| findstr /i "sShortDate"') do set "_sf=%%q"
if /i "!_sf:~0,1!"=="M" goto :GETTS_D_MDY
:GETTS_D_DMY
set "_gm=!_gb!" & set "_gday=!_ga!" & goto :GETTS_D_FMT
:GETTS_D_MDY
set "_gm=!_ga!" & set "_gday=!_gb!" & goto :GETTS_D_FMT
:GETTS_D_YMD
set "_gy=!_ga!" & set "_gm=!_gb!" & set "_gday=!_gc!"
:GETTS_D_FMT
set "_gm=0!_gm!" & set "_gm=!_gm:~-2!"
set "_gday=0!_gday!" & set "_gday=!_gday:~-2!"
set "_gy=!_gy:~-4!"
set "_gt=%TIME: =0%"
for /f "tokens=1-3 delims=:.," %%h in ("!_gt!") do (set "_gh=%%h" & set "_gi=%%i" & set "_gj=%%j")
set "_gh=0!_gh!" & set "_gh=!_gh:~-2!"
set "_gi=0!_gi!" & set "_gi=!_gi:~-2!"
set "_gj=0!_gj!" & set "_gj=!_gj:~-2!"
set "TS=!_gy!!_gm!!_gday!_!_gh!!_gi!!_gj!"
exit /b 0

:END
if not defined NOPAUSE pause
endlocal & exit /b 0
