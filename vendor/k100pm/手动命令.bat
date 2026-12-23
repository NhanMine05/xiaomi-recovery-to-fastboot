@echo off
setlocal enabledelayedexpansion
chcp 936 >nul
cd /d "%~dp0bin" 2>nul
if not exist "adb.exe" pushd "%~dp0bin" 2>nul
if not exist "adb.exe" (
    echo [FAIL] Khong tim thay adb.exe, thu muc hien tai: "%CD%"
    echo        Vui long dat toan bo thu muc cong cu vao o dia cuc bo roi chay lai
    pause
    exit /b 1
)
title Bang dieu khien lenh K100 Pro / Pro Max

set "ADB=adb.exe"
set "FB=fastboot.exe"

rem ---- Cach ly thu muc log/tam cua adb ----
rem   adb platform-tools 37 khi khoi dong daemon se ghi <TEMP>\adb.log, khong ghi duoc la bao
rem   failed to start daemon. O day chuyen ca log va thu muc tam ve _tmp\ cua cong cu
set "ADBLOGDIR=%~dp0_tmp"
if not exist "!ADBLOGDIR!" md "!ADBLOGDIR!" >nul 2>&1
set "ANDROID_ADB_LOG_PATH=!ADBLOGDIR!\adb.log"
set "TEMP=!ADBLOGDIR!"
set "TMP=!ADBLOGDIR!"

rem ====================================================
rem  Bang dieu khien lenh (nhap dup de chay, dat o thu muc chinh)
rem
rem  Nua tren man hinh: Tra cuu nhanh lenh (cach dung + chu thich)
rem  Nua duoi man hinh: Nhap truc tiep lenh day du, bam Enter de thuc thi
rem     q      Thoat
rem  Cac lenh flash/xoa se hoi xac nhan Y them mot lan, tranh truot tay xoa du lieu
rem  Quy trinh tu dong vui long dung k100pm_tool.bat
rem ====================================================

:LOOP
cls
call :STATUS
echo ==================================================
echo   Bang dieu khien lenh K100 Pro (athens) / Pro Max (songyuan)
echo ==================================================
echo   Thiet bi: !DEVTXT!
echo --------------------------------------------------
echo   [Tra cuu]
echo     fastboot getvar unlocked              Kiem tra BL da mo khoa chua
echo     fastboot oem device-info              Kiem tra phan vung quan trong da mo khoa chua
echo     fastboot devices  /  adb devices      Xem thiet bi co ket noi khong
echo     adb shell getprop ro.boot.flash.locked    1=Da khoa 0=Da mo khoa
echo     adb shell getprop ro.build.version.incremental
echo   [Khoi dong lai]
echo     adb reboot bootloader                 Vao fastboot
echo     fastboot reboot bootloader            Lan khoi dong binh thuong tiep theo vao fastboot chinh hang
echo     fastboot reboot                       Khoi dong lai binh thuong
echo     fastboot reboot recovery              Vao Recovery
echo   [Khoi dong tam thoi]
echo     fastboot boot xxx.efi                 Khoi dong tam thoi EFI, khong ghi phan vung
echo   [Mo khoa] Phai gui ca 2 lenh, thieu 1 lenh se khong du quyen
echo     fastboot flashing unlock              Mo khoa, khong xoa du lieu
echo     fastboot flashing unlock_critical     Mo khoa phan vung quan trong
echo     Da mo khoa ma gui lai se bao already unlocked + Command failed, dung oem device-info de kiem tra lai
echo   [Flash/Ghi] Se hoi xac nhan lan 2
echo     fastboot flash ^<phan_vung^> ^<file_anh^>  VD: flash abl_a athens\306\abl306.img
echo     fastboot erase ^<phan_vung^>              VD: erase efisp
echo --------------------------------------------------
echo   Luu y: Khi bat may hien chu trang nho phai bam giu [Giam am luong] moi vao duoc Superfastboot
echo          Phan vung quan trong chua mo khoa ma flash abl se bao OKAY o tren nhung FAILED o duoi
echo ==================================================
echo   [Voc may]
echo     adb -s ^<seri^> exec-out screencap -p ^> shot.png    Chup man hinh (khong dung shell, se hong anh)
echo     adb -s ^<seri^> tcpip 5555                          Bat go loi khong day
echo     adb connect ^<IP_may^>:5555                         Ket noi khong day
echo     adb -s ^<seri^> pair ^<IP:cong^> ^<ma_6_so^>        Ghep doi Android 11+
echo   [Module] Module KSU
echo     adb push ^<module.zip^> /data/local/tmp/k100pm.zip  Day len thiet bi
echo     adb shell "su -c 'ksud module install /data/local/tmp/k100pm.zip'"
echo     adb shell "su -c 'ls /data/adb/modules'"            Xem cac module da cai
echo     Cai hang loat: 拖ZIP模块到这里安装.bat  hoac  Menu chinh [15] - [10]
echo --------------------------------------------------
echo   [Nhieu may] Moi lenh phai kem -s ^<seri^>, khong kem se bao more than one device
echo     adb devices                                         Xem danh sach so seri
echo --------------------------------------------------
set "CMD="
set /p "CMD=Lenh: "
if not defined CMD goto LOOP
if /i "!CMD!"=="q"     goto END
if /i "!CMD!"=="quit"  goto END
if /i "!CMD!"=="exit"  goto END

set "RUN=!CMD!"

rem ---- Xac nhan lan 2 voi cac lenh ghi/xoa ----
set "DANG="
echo(!RUN!|findstr /i /c:"flash " /c:"erase " /c:"flashing lock" /c:"oem lock" /c:"format" /c:" -w" >nul && set "DANG=1"
if defined DANG (
    set "ANS="
    set /p "ANS=   [Canh bao] Lenh nay se ghi hoac xoa phan vung, nhap Y de xac nhan: "
    if /i not "!ANS!"=="Y" (
        echo    Da huy
        ping -n 2 127.0.0.1 >nul
        goto LOOP
    )
)

echo.
echo ^>^>^> !RUN!
echo --------------------------------------------------
cmd /c "!RUN!"
echo --------------------------------------------------
echo Thuc thi ket thuc (bam phim bat ky de tiep tuc)
pause >nul
goto LOOP

rem ---------------- Trang thai thiet bi ----------------
:STATUS
set "ADBST="
for /f "skip=1 tokens=1,2" %%a in ('%ADB% devices 2^>nul') do if not "%%a"=="" set "ADBST=%%a %%b"
set "FBST="
for /f "tokens=1,2" %%a in ('%FB% devices 2^>nul') do set "FBST=%%a %%b"
set "DEVTXT=Chua ket noi"
if defined ADBST set "DEVTXT=adb !ADBST!"
if defined FBST set "DEVTXT=fastboot !FBST!"
exit /b 0

:END
endlocal
exit /b 0
