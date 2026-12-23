@echo off
rem ============================================================
rem   Cai dat hang loat Module KSU   bin\k100pm_module.bat
rem
rem   Cach 1: Keo file zip tha vao file cai module ZIP o thu muc goc
rem   Cach 2: Nhap dup file nay, mo hop thoai chon nhieu file
rem   Cach 3: Cong cu chinh [15] Them cong cu - [10]
rem
rem   Tai sao khong bam chon trong trinh quan ly:
rem     Trong trinh quan ly phai bam tung cai, up ROM xong cai chuc module rat mat cong.
rem     O day push vao /data/local/tmp roi chay ksud module install,
rem     giong het lenh cai module trong Trinh quan ly KernelSU.
rem
rem   Tu dong nhan dien KernelSU / APatch / Magisk.
rem   Ho tro keo thang thu muc (tu tim zip ben trong).
rem   Bien moi truong: SER / ADBFLAGS tu cong cu chinh truyen vao; K100_NOPAUSE=1 cai xong khong tam dung
rem ============================================================
chcp 936 >nul
setlocal enabledelayedexpansion

set "PWSH="
if exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramFiles%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH set "PWSH=powershell"

cd /d "%~dp0"

set "ADB=%~dp0adb.exe"
if not exist "!ADB!" set "ADB=adb.exe"
set "ROOT=%~dp0.."
set "OUT=!ROOT!\_out"
if not exist "!OUT!" md "!OUT!" >nul 2>&1
set "TMPD=!ROOT!\_tmp\moddrop"
if not exist "!TMPD!" md "!TMPD!" >nul 2>&1
set "LOG=!OUT!\module_install.log"
if not defined ADBFLAGS set "ADBFLAGS="
set "N=0"
set "OKN=0"
set "BADN=0"

echo ==================================================
echo    Cai dat hang loat Module KSU  (push + module install)
echo ==================================================

rem ---- Nhan dien thiet bi ----
if not defined SER (
    "!ADB!" !ADBFLAGS! devices > "!TMPD!\dev.txt" 2>nul
    for /f "skip=1 tokens=1,2" %%a in ('type "!TMPD!\dev.txt" 2^>nul') do (
        if /i "%%b"=="device" if not defined SER set "SER=%%a"
    )
)
if not defined SER (
    echo    [That bai] Khong co thiet bi da cap quyen
    echo    Cam USB truoc, bam Cho phep Go loi USB tren dien thoai, roi keo tha lai
    goto :DONE
)
echo    Thiet bi: !SER!

rem ---- Kiem tra root ----
set "SUC=su"
"!ADB!" !ADBFLAGS! -s !SER! shell "su -c id" 2>nul | findstr /c:"uid=0" >nul
if errorlevel 1 (
    "!ADB!" !ADBFLAGS! -s !SER! shell "/system/bin/su -c id" 2>nul | findstr /c:"uid=0" >nul
    if errorlevel 1 (
        echo    [That bai] Khong lay duoc root
        echo    Cap quyen root cho [Shell] tren dien thoai truoc, hoac chay [1] Root 1 cham o cong cu chinh
        goto :DONE
    )
    set "SUC=/system/bin/su"
)
echo    root: OK  ^(!SUC!^)

rem ---- Nhan dien trinh quan ly ----
set "MGR="
set "ICMD="
"!ADB!" !ADBFLAGS! -s !SER! shell "su -c 'ls /data/adb/ksud 2>/dev/null'" > "!TMPD!\m1.txt" 2>&1
findstr /c:"/data/adb/ksud" "!TMPD!\m1.txt" >nul 2>&1 && (set "MGR=KernelSU / SukiSU" & set "ICMD=ksud module install")
if not defined MGR (
    "!ADB!" !ADBFLAGS! -s !SER! shell "su -c 'ls /data/adb/apd 2>/dev/null'" > "!TMPD!\m2.txt" 2>&1
    findstr /c:"/data/adb/apd" "!TMPD!\m2.txt" >nul 2>&1 && (set "MGR=APatch" & set "ICMD=apd module install")
)
if not defined MGR (
    "!ADB!" !ADBFLAGS! -s !SER! shell "su -c 'ls /data/adb/magisk.db 2>/dev/null'" > "!TMPD!\m3.txt" 2>&1
    findstr /c:"magisk.db" "!TMPD!\m3.txt" >nul 2>&1 && (set "MGR=Magisk" & set "ICMD=magisk --install-module")
)
if not defined MGR (
    echo    [That bai] Khong nhan dien duoc ca 3 loai trinh quan ly
    echo    Xac nhan da cai it nhat mot trong KernelSU / APatch / Magisk
    goto :DONE
)
echo    Trinh quan ly: !MGR!
echo    Lenh:          !ICMD!
echo --------------------------------------------------

rem ---- Thu thap file: Uu tien tham so keo tha vao ----
:ARGLOOP
if "%~1"=="" goto :PICK
if exist "%~1\" (
    for /r "%~1" %%f in (*.zip) do call :ONE "%%f"
) else (
    call :ONE "%~1"
)
shift
goto :ARGLOOP

:PICK
if !N! GTR 0 goto :SUM
echo    Khong co file keo tha, mo hop thoai chon file ...
for /f "usebackq delims=" %%f in (`%PWSH% -NoProfile -ExecutionPolicy Bypass -File "%~dp0_pick_zip.ps1"`) do call :ONE "%%f"

:SUM
echo --------------------------------------------------
echo    Hoan tat: Thanh cong !OKN! module, That bai !BADN! module
>>"!LOG!" echo [!DATE! !TIME!] Cai dat module Thanh cong !OKN! That bai !BADN!
if !OKN! EQU 0 goto :DONE
if defined K100_NOPAUSE goto :DONE

%PWSH% -NoProfile -ExecutionPolicy Bypass -File "%~dp0_confirm_ui.ps1" -Msg "Da cai xong module, khoi dong lai may ngay de module co hieu luc?" -Title "Cong cu K100 Pro Max" -OkText "Khoi dong lai" -NoText "De sau" -HintFmt "Enter = Khoi dong lai     Esc = De sau     Tu dong huy sau {0} giay" -Secs 60
if errorlevel 7 goto :DONE
if errorlevel 6 goto :REBOOT
goto :DONE

:REBOOT
echo    Dang khoi dong lai ...
"!ADB!" !ADBFLAGS! -s !SER! reboot
goto :DONE

rem ============================================================
rem  Tung module: day /data/local/tmp/kmod.zip -> cai -> xoa -> kiem tra
rem ============================================================
:ONE
if /i not "%~x1"==".zip" exit /b 0
set /a N+=1
echo.
echo   [!N!] %~nx1
"!ADB!" !ADBFLAGS! -s !SER! shell "su -c 'ls /data/adb/modules 2>/dev/null'" > "!TMPD!\before.txt" 2>nul
"!ADB!" !ADBFLAGS! -s !SER! push "%~1" /data/local/tmp/kmod.zip > "!TMPD!\push.txt" 2>&1
if errorlevel 1 (
    echo       [That bai] Day file that bai
    type "!TMPD!\push.txt"
    set /a BADN+=1
    exit /b 1
)
"!ADB!" !ADBFLAGS! -s !SER! shell "su -c '!ICMD! /data/local/tmp/kmod.zip'" > "!TMPD!\ins.txt" 2>&1
if errorlevel 1 (
    rem Magisk doi khi khong tim thay PATH duoi su -c, thu lai voi mount namespace toan cuc
    "!ADB!" !ADBFLAGS! -s !SER! shell "su -mm -c '!ICMD! /data/local/tmp/kmod.zip'" > "!TMPD!\ins.txt" 2>&1
)
"!ADB!" !ADBFLAGS! -s !SER! shell "su -c 'rm -f /data/local/tmp/kmod.zip'" >nul 2>&1

set "GOT="
findstr /i /c:"success" /c:"done" /c:"installed" /c:"inflating" /c:"extracting" "!TMPD!\ins.txt" >nul 2>&1 && set "GOT=1"
if not defined GOT (
    "!ADB!" !ADBFLAGS! -s !SER! shell "su -c 'ls /data/adb/modules 2>/dev/null'" > "!TMPD!\after.txt" 2>nul
    fc /b "!TMPD!\before.txt" "!TMPD!\after.txt" >nul 2>&1
    if errorlevel 1 set "GOT=1"
)
if defined GOT (
    echo       [Thanh cong]
    set /a OKN+=1
    >>"!LOG!" echo [OK]   %~nx1
    exit /b 0
)
echo       [That bai]
type "!TMPD!\ins.txt"
set /a BADN+=1
>>"!LOG!" echo [FAIL] %~nx1
exit /b 1

:DONE
if not defined K100_NOPAUSE (
    echo.
    pause
)
endlocal
exit /b 0
