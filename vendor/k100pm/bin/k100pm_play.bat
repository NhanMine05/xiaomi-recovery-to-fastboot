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
rem  Module con voc may  (k100pm_tool.bat goi qua call, cung co the nhap dup chay rieng)
rem  Cach dung: k100pm_play.bat screen|wifi|shot|file|app|ota
rem  Bien moi truong do script chinh truyen vao: SER / ADBFLAGS / ADBLOGDIR / SUPATH / BIN
rem ============================================================

set "TASK=%~1"
set "NOPAUSE=%~2"
set "ADB=adb.exe"
if not exist "adb.exe" (
    echo [That bai] Khong tim thay adb.exe, thu muc hien tai "%CD%"
    pause & exit /b 1
)
set "BIN=/data/local/tmp"
if not defined ADBLOGDIR set "ADBLOGDIR=%~dp0..\_tmp"
if not exist "!ADBLOGDIR!" md "!ADBLOGDIR!" >nul 2>&1
set "ANDROID_ADB_LOG_PATH=!ADBLOGDIR!\adb.log"
set "OUT=%~dp0..\_out"
if not exist "!OUT!" md "!OUT!" >nul 2>&1
call :GETTS

if not defined SER call :PICK
if defined TASK goto RUN_!TASK!

:MENU
cls
echo ==================================================
echo    Voc may
echo ==================================================
echo    Thiet bi: !SER!
echo --------------------------------------------------
echo    [1] Phan chieu man hinh (scrcpy)
echo    [2] ADB khong day (Wireless ADB)
echo    [3] Chup man hinh / Quay man hinh
echo    [4] Chan cap nhat he thong (com.android.updater)
echo    [0] Quay lai
echo ==================================================
set "C="
set /p "C=  Lua chon: "
if "!C!"=="1" goto RUN_screen
if "!C!"=="2" goto RUN_wifi
if "!C!"=="3" goto RUN_shot
if "!C!"=="4" goto RUN_ota
exit /b 0

rem ------------------------------------------------------------
rem  Phan chieu man hinh
rem ------------------------------------------------------------

:RUN_screen
cls
echo ==================================================
echo    Phan chieu man hinh (scrcpy)
echo ==================================================
if not exist "%~dp0scrcpy\scrcpy.exe" (
    echo    [Canh bao] Khong tim thay bin\scrcpy\scrcpy.exe
    echo.
    echo    Giai nen toan bo scrcpy-win64 vao:
    echo      %~dp0scrcpy\
    echo    Sau khi giai nen phai thay scrcpy.exe va scrcpy-server o day
    goto END
)
if not defined SER (
    echo    [Canh bao] Khong co thiet bi da cap quyen
    goto END
)
echo    Muc chat luong hinh anh:
echo      [1] Muot ma    1280 rong / 4Mbps / 30fps
echo      [2] Can bang   1920 rong / 8Mbps      (Mac dinh)
echo      [3] Sac net    Do phan giai goc / 16Mbps
echo --------------------------------------------------
echo    Tuy chon bo sung (co the ghep nhieu so, bam Enter de bo qua):
echo      [4] Che do chi xem   (May tinh khong dieu khien dien thoai)
echo      [5] Tat man hinh may (Dien thoai tat man, may tinh van xem binh thuong)
echo      [6] Quay video luu vao _out\
echo --------------------------------------------------
set "Q="
set /p "Q=  Chon muc [1-3], mac dinh 2: "
set "OPTS="
set "REC="
if "!Q!"=="1" set "OPTS=--max-size=1280 --video-bit-rate=4M --max-fps=30"
if "!Q!"=="3" set "OPTS=--max-size=0 --video-bit-rate=16M"
if not defined OPTS set "OPTS=--max-size=1920 --video-bit-rate=8M"
set "X="
set /p "X=  Tuy chon bo sung (4/5/6, co the viet lien VD 56, Enter de bo qua): "
echo(!X!|findstr /c:"4" >nul && set "OPTS=!OPTS! --no-control"
echo(!X!|findstr /c:"5" >nul && set "OPTS=!OPTS! --turn-screen-off --stay-awake"
echo(!X!|findstr /c:"6" >nul && set "REC=--record=%~dp0..\_out\screen_!TS!.mp4"

rem scrcpy nhan bien moi truong ADB, tro ve adb cua cong cu nay tranh xung dot ban khac
set "ADB_SAVE=!ADB!"
set "ADB=%~dp0adb.exe"
pushd "%~dp0scrcpy"
echo.
echo    Khoi chay phan chieu: !SER!   !OPTS! !REC!
echo    Dong cua so phan chieu de ket thuc
rem Keo apk vao cua so phan chieu se dung adb install va bi ROM may nay chan; chi sang cong keo tha rieng
echo    Cai apk: Khong keo vao cua so phan chieu ^(dung adb install se bi ROM chan^)
echo             Hay keo vao Thu_muc_cong_cu\拖APK到这里安装.bat de dung push + pm install
echo --------------------------------------------------
scrcpy.exe -s !SER! --no-audio --window-title "K100 - !SER!" !OPTS! !REC!
popd
set "ADB=!ADB_SAVE!"
if defined REC if exist "%~dp0..\_out\screen_!TS!.mp4" echo    File da quay: %~dp0..\_out\screen_!TS!.mp4
goto END

rem ------------------------------------------------------------
rem  ADB khong day
rem ------------------------------------------------------------

:RUN_wifi
cls
echo ==================================================
echo    ADB khong day (Wireless ADB)
echo ==================================================
echo    [1] Ghep doi ket noi  (Android 11+, can ma ghep doi tren dien thoai)
echo    [2] Cach cu           (adb tcpip 5555, yeu cau dien thoai va PC cung mang WiFi)
echo    [3] Ngat ket noi khong day
echo    [4] Quay ve USB
echo    [0] Quay lai
echo ==================================================
set "C="
set /p "C=  Lua chon: "
if "!C!"=="1" goto WIFI_PAIR
if "!C!"=="2" goto WIFI_TCPIP
if "!C!"=="3" goto WIFI_OFF
if "!C!"=="4" goto WIFI_USB
goto END

:WIFI_PAIR
echo.
echo    Tren dien thoai: Cai dat - Tuy chon nha phat trien - Go loi khong day - Ghep doi bang ma
echo    Dien IP:Cong va ma ghep doi 6 so tren man hinh vao ben duoi
set "PA="
set /p "PA=  Dia chi ghep doi (VD 192.168.1.5:37123): "
set "PC="
set /p "PC=  Ma ghep doi 6 so: "
if not defined PA goto END
if not defined PC goto END
%ADB% !ADBFLAGS! pair !PA! !PC!
echo.
set "CA="
set /p "CA=  Dia chi ket noi (IP:Cong tren trang Go loi khong day, VD 192.168.1.5:5555): "
if not defined CA goto END
%ADB% !ADBFLAGS! connect !CA!
echo !CA!>"!ADBLOGDIR!\wifi_dev.txt"
echo.
echo    Ghep doi hoan tat. Sau nay chon [3] de ngat / ket noi lai dung cung dia chi
goto END

:WIFI_TCPIP
set "IP="
for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! -s !SER! shell ip route 2^>nul') do if /i "%%a"=="src" set "IP=%%b"
if not defined IP for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! -s !SER! shell ip route 2^>nul') do if "%%a"=="192.168.0.0/16" set "IP=%%b"
if not defined IP (
    echo    [Canh bao] Khong doc duoc IP dien thoai, co the may chua ket noi WiFi
    goto END
)
echo    IP dien thoai: !IP!
%ADB% !ADBFLAGS! -s !SER! tcpip 5555
ping -n 3 127.0.0.1 >nul 2>&1
%ADB% !ADBFLAGS! connect !IP!:5555
echo !IP!:5555>"!ADBLOGDIR!\wifi_dev.txt"
echo.
echo    Ket noi xong co the rut cap du lieu ra
goto END

:WIFI_OFF
if exist "!ADBLOGDIR!\wifi_dev.txt" (
    set /p WD=<"!ADBLOGDIR!\wifi_dev.txt"
    %ADB% !ADBFLAGS! disconnect !WD!
) else (
    %ADB% !ADBFLAGS! disconnect
)
echo    Da ngat ket noi khong day
goto END

:WIFI_USB
%ADB% !ADBFLAGS! -s !SER! usb
echo    Da chuyen ve USB
goto END

rem ------------------------------------------------------------
rem  Chup man hinh / Quay man hinh
rem ------------------------------------------------------------

:RUN_shot
cls
echo ==================================================
echo    Chup man hinh / Quay man hinh
echo ==================================================
echo    [1] Chup man hinh  (Luu ngay vao _out\)
echo    [2] Quay man hinh  (Toi da 180 giay)
echo    [0] Quay lai
echo ==================================================
set "C="
set /p "C=  Lua chon: "
if "!C!"=="1" goto SHOT_ONE
if "!C!"=="2" goto SHOT_REC
goto END

:SHOT_ONE
rem Bat buoc dung exec-out: dung shell se bien doi CRLF trong du lieu nhi phan, lam hong anh
%ADB% !ADBFLAGS! -s !SER! exec-out screencap -p > "!OUT!\shot_!TS!.png"
if exist "!OUT!\shot_!TS!.png" (
    for %%s in ("!OUT!\shot_!TS!.png") do echo    [OK] !OUT!\shot_!TS!.png  %%~zs byte
    start "" explorer "!OUT!"
) else (
    echo    [That bai] Chup man hinh that bai
)
goto END

:SHOT_REC
set "SEC="
set /p "SEC=  Quay bao nhieu giay (mac dinh 30, toi da 180): "
if not defined SEC set "SEC=30"
%ADB% !ADBFLAGS! -s !SER! shell screenrecord --time-limit !SEC! --bit-rate 8000000 /sdcard/k100_!TS!.mp4
%ADB% !ADBFLAGS! -s !SER! pull /sdcard/k100_!TS!.mp4 "!OUT!\rec_!TS!.mp4"
%ADB% !ADBFLAGS! -s !SER! shell "rm -f /sdcard/k100_!TS!.mp4" >nul 2>&1
if exist "!OUT!\rec_!TS!.mp4" (
    echo    [OK] !OUT!\rec_!TS!.mp4
    start "" explorer "!OUT!"
) else (
    echo    [That bai] Quay man hinh that bai
)
goto END

rem ------------------------------------------------------------
rem  Chan cap nhat he thong
rem ------------------------------------------------------------

:RUN_ota
cls
echo ==================================================
echo    Chan cap nhat he thong (Tranh OTA ghi de mat root)
echo ==================================================
rem Ten goi cap nhat da kiem chung tren dong may nay, co dinh; doi may chi sua dong nay
set "OTAPKG=com.android.updater"
echo    Goi muc tieu: !OTAPKG!
echo --------------------------------------------------
set "HAS="
%ADB% !ADBFLAGS! -s !SER! shell "pm list packages !OTAPKG!" > "!ADBLOGDIR!\_ota.txt" 2>&1
findstr /c:"!OTAPKG!" "!ADBLOGDIR!\_ota.txt" >nul 2>&1 && set "HAS=1"
if not defined HAS (
    echo    [Canh bao] Tren may nay khong co !OTAPKG!
    echo    Duoi day la cac goi nghi ngo quet duoc, xac nhan roi sua OTAPKG trong k100pm_play.bat:
    %ADB% !ADBFLAGS! -s !SER! shell pm list packages ^| findstr /i "ota update fota"
    goto END
)
%ADB% !ADBFLAGS! -s !SER! shell "pm list packages -d !OTAPKG!" > "!ADBLOGDIR!\_ota2.txt" 2>&1
echo    Trang thai hien tai:
findstr /c:"!OTAPKG!" "!ADBLOGDIR!\_ota2.txt" >nul 2>&1 && echo      Da tat || echo      Dang bat
echo --------------------------------------------------
echo    [1] Tat cap nhat    [2] Bat lai cap nhat    [0] Quay lai
echo ==================================================
set "C="
set /p "C=  Lua chon: "
if "!C!"=="1" goto OTA_OFF
if "!C!"=="2" goto OTA_ON
goto END

:OTA_OFF
%ADB% !ADBFLAGS! -s !SER! shell pm disable-user --user 0 !OTAPKG!
echo.
echo    Da tat !OTAPKG! , se khong cai duoc ban cap nhat he thong nua
echo    Muon nang cap he thong hay chon [2] de bat lai truoc, neu khong goi nang cap se bi tu choi
goto END

:OTA_ON
%ADB% !ADBFLAGS! -s !SER! shell pm enable !OTAPKG!
echo    Da bat lai !OTAPKG!
goto END

rem ------------------------------------------------------------
rem  Tu tim thiet bi khi chay doc lap
rem ------------------------------------------------------------

:PICK
set "SER="
%ADB% !ADBFLAGS! start-server >nul 2>&1
set /a PN=0
for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do (
    if /i "%%b"=="device" (
        set /a PN+=1
        set "PS_!PN!=%%a"
    )
)
if !PN! EQU 0 exit /b 0
set "SER=!PS_1!"
if !PN! GTR 1 (
    echo Phat hien !PN! thiet bi, mac dinh dung may dau tien !PS_1!
    echo Muon doi may vui long vao tu menu chinh ^(menu chinh co chon may^)
)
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
