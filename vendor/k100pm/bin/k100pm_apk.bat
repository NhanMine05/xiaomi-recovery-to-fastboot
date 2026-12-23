@echo off
rem ============================================================
rem   Keo tha cai dat APK   bin\k100pm_apk.bat
rem
rem   Cach 1: Keo apk tha vao file cai APK o thu muc goc
rem   Cach 2: Nhap dup file nay, mo hop thoai chon nhieu file
rem   Cach 3: Cong cu chinh [15] Them cong cu - [9]
rem
rem   Tai sao khong dung adb install:
rem     ROM dong may nay chan cai qua USB, adb install tra thang
rem     INSTALL_FAILED_USER_RESTRICTED; bat buoc push vao /data/local/tmp
rem     roi chay pm install (giong cach cai Trinh quan ly KSU, da test thanh cong)
rem
rem   Ho tro .apk .apks .xapk .apkm, ho tro keo thang thu muc (tu tim apk ben trong)
rem   Bien moi truong: SER / ADBFLAGS tu cong cu chinh truyen vao; K100_NOPAUSE=1 cai xong khong tam dung
rem ============================================================
chcp 936 >nul
setlocal enabledelayedexpansion
set "PWSH="
if exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramFiles%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramW6432%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramW6432%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH set "PWSH=powershell"
cd /d "%~dp0"

set "ADB=%~dp0adb.exe"
if not exist "!ADB!" set "ADB=adb.exe"
set "ROOT=%~dp0.."
set "OUT=!ROOT!\_out"
if not exist "!OUT!" md "!OUT!" >nul 2>&1
set "TMPD=!ROOT!\_tmp\apkdrop"
if not exist "!TMPD!" md "!TMPD!" >nul 2>&1
set "RES=!TMPD!\_res.txt"
set "LOG=!OUT!\apk_install.log"
if not defined ADBFLAGS set "ADBFLAGS="
set "N=0"
set "OKN=0"
set "BADN=0"

echo ==================================================
echo    Cai dat APK  (push + pm install)
echo ==================================================
call :PICKDEV
if not defined SER (
    echo    [That bai] Khong co thiet bi da cap quyen
    echo    Cam USB truoc, bam Cho phep Go loi USB tren dien thoai, roi keo tha lai
    goto :DONE
)
echo    Thiet bi: !SER!

rem ---- Mo chan kiem tra cai dat adb cua ROM (chi dong 4 cong tac lien quan kiem tra cai dat) ----
"!ADB!" !ADBFLAGS! -s !SER! shell settings put global verifier_verify_adb_installs 0 >nul 2>&1
"!ADB!" !ADBFLAGS! -s !SER! shell settings put global package_verifier_enable 0 >nul 2>&1
"!ADB!" !ADBFLAGS! -s !SER! shell settings put secure install_non_market_apps 1 >nul 2>&1
"!ADB!" !ADBFLAGS! -s !SER! shell settings put global adb_install_need_confirm 0 >nul 2>&1
echo --------------------------------------------------

:ARGLOOP
if "%~1"=="" goto :NOARG
if exist "%~1\" (
    for /f "delims=" %%p in ('dir /b /s "%~1\*.apk" 2^>nul') do call :INSTALL_FILE "%%p"
) else (
    call :INSTALL_FILE "%~1"
)
shift
goto :ARGLOOP

:NOARG
if !N! GTR 0 goto :DONE
call :PICKFILE
goto :DONE

rem ------------------------------------------------------------
rem  File don le
rem ------------------------------------------------------------
:INSTALL_FILE
set "F=%~1"
set "EXT=%~x1"
set /a N+=1
echo.
echo [!N!] !F!
if /i "!EXT!"==".apk" goto :INS_APK
if /i "!EXT!"==".apks" goto :INS_SPLIT
if /i "!EXT!"==".xapk" goto :INS_SPLIT
if /i "!EXT!"==".apkm" goto :INS_SPLIT
echo     [Bo qua] Chi nhan apk / apks / xapk / apkm
set /a BADN+=1
exit /b 1

rem ---- 1 apk: chep vao thu muc tam cua cong cu (tranh duong dan co tieng Trung) -> push -> pm install ----
:INS_APK
if not exist "!F!" (
    echo     [That bai] File khong ton tai hoac da bi di chuyen
    set /a BADN+=1
    exit /b 1
)
set "LOCAL=!TMPD!\p!N!.apk"
rem File pN.apk ton dong tu lan truoc phai xoa truoc, tranh copy loi ma van tinh thanh cong cai nham goi cu
if exist "!LOCAL!" del /f /q "!LOCAL!" >nul 2>&1
copy /y "!F!" "!LOCAL!" >nul 2>&1
if not exist "!LOCAL!" (
    echo     [That bai] Chep vao thu muc tam that bai, doi vi tri khac roi keo tha lai
    set /a BADN+=1
    exit /b 1
)
set "DEVAPK=/data/local/tmp/k100_apk_!N!.apk"
call :PUSH "!LOCAL!" "!DEVAPK!"
if errorlevel 1 (
    set /a BADN+=1
    exit /b 1
)
set "OK="
call :PMINSTALL "!DEVAPK!"
if not defined OK call :ADBINSTALL "!LOCAL!"
"!ADB!" !ADBFLAGS! -s !SER! shell rm -f "!DEVAPK!" >nul 2>&1
del /f /q "!LOCAL!" >nul 2>&1
if defined OK (
    echo     [Thanh cong]
    set /a OKN+=1
    exit /b 0
)
echo     [That bai] Nguyen nhan:
call :SHOWERR
set /a BADN+=1
exit /b 1

rem ---- Goi chia tach (split): giai nen -> push tung file -> pm install-create / write / commit ----
:INS_SPLIT
set "SDIR=!TMPD!\x!N!"
if exist "!SDIR!" rd /s /q "!SDIR!" >nul 2>&1
echo     Dang giai nen goi chia tach ...
%PWSH% -NoProfile -Command "Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::ExtractToDirectory('!F!','!SDIR!')" >nul 2>&1
set "SCNT=0"
for /f "delims=" %%p in ('dir /b /s "!SDIR!\*.apk" 2^>nul') do set /a SCNT+=1
if !SCNT!==0 (
    echo     [That bai] Khong tim thay apk trong file nen, co the khong phai goi chia tach
    set /a BADN+=1
    exit /b 1
)
echo     So apk trong goi: !SCNT! file

set "CR="
for /f "delims=" %%l in ('"!ADB!" !ADBFLAGS! -s !SER! shell pm install-create -r -d -g --user 0 2^>nul') do set "CR=%%l"
set "SID="
for /f "tokens=2 delims=[]" %%s in ("!CR!") do set "SID=%%s"
if not defined SID (
    echo     [That bai] Tao phien cai dat that bai: !CR!
    set /a BADN+=1
    exit /b 1
)
echo     Phien cai dat: !SID!

set "SI=0"
set "SFAIL="
for /f "delims=" %%p in ('dir /b /s "!SDIR!\*.apk" 2^>nul') do (
    set /a SI+=1
    set "SDEV=/data/local/tmp/k100_s!N!_!SI!.apk"
    "!ADB!" !ADBFLAGS! -s !SER! push "%%p" "!SDEV!" >nul 2>&1
    "!ADB!" !ADBFLAGS! -s !SER! shell pm install-write !SID! s!SI!.apk "!SDEV!" > "!RES!" 2>&1
    findstr /i /c:"Success" "!RES!" >nul 2>&1 || set "SFAIL=1"
    "!ADB!" !ADBFLAGS! -s !SER! shell rm -f "!SDEV!" >nul 2>&1
)
set "OK="
if not defined SFAIL (
    "!ADB!" !ADBFLAGS! -s !SER! shell pm install-commit !SID! > "!RES!" 2>&1
    call :CHKOK
)
if not defined OK (
    "!ADB!" !ADBFLAGS! -s !SER! shell pm install-abandon !SID! >nul 2>&1
    set "MLIST="
    for /f "delims=" %%p in ('dir /b /s "!SDIR!\*.apk" 2^>nul') do set "MLIST=!MLIST! "%%p""
    "!ADB!" !ADBFLAGS! -s !SER! install-multiple -r -d -g !MLIST! > "!RES!" 2>&1
    call :CHKOK
)
rd /s /q "!SDIR!" >nul 2>&1
if defined OK (
    echo     [Thanh cong]
    set /a OKN+=1
    exit /b 0
)
echo     [That bai] Nguyen nhan:
call :SHOWERR
set /a BADN+=1
exit /b 1

rem ------------------------------------------------------------
rem  Cong cu ho tro
rem ------------------------------------------------------------
:PICKDEV
if defined SER exit /b 0
set "CNT=0"
set "UNAUTH="
for /f "skip=1 tokens=1,2" %%a in ('"!ADB!" !ADBFLAGS! devices 2^>nul') do (
    if /i "%%b"=="device" (
        set /a CNT+=1
        set "D!CNT!=%%a"
    )
    if /i "%%b"=="unauthorized" set "UNAUTH=1"
)
if !CNT!==0 (
    if defined UNAUTH echo    [Goi y] Thiet bi chua cap quyen: Bam Cho phep Go loi USB tren dien thoai roi thu lai
    exit /b 0
)
if !CNT!==1 (
    set "SER=!D1!"
    exit /b 0
)
echo    Phat hien !CNT! thiet bi:
for /l %%i in (1,1,!CNT!) do echo       [%%i] !D%%i!
set "K="
set /p "K=  Chon may nao: "
if not defined K exit /b 0
call set "SER=%%D!K!%%"
exit /b 0

:PICKFILE
for /f "delims=" %%f in ('%PWSH% -NoProfile -Command "Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.OpenFileDialog; $d.Multiselect=$true; $d.Filter='APK|*.apk;*.apks;*.xapk;*.apkm|All|*.*'; if($d.ShowDialog() -eq 'OK'){ $d.FileNames }"') do call :INSTALL_FILE "%%f"
exit /b 0

:PUSH
"!ADB!" !ADBFLAGS! -s !SER! push "%~1" "%~2" > "!RES!" 2>&1
if errorlevel 1 (
    echo     [That bai] Day file len dien thoai that bai:
    type "!RES!"
    exit /b 1
)
exit /b 0

:PMINSTALL
"!ADB!" !ADBFLAGS! -s !SER! shell pm install -r -d -g --user 0 "%~1" > "!RES!" 2>&1
call :CHKOK
if defined OK exit /b 0
"!ADB!" !ADBFLAGS! -s !SER! shell pm install -r -d --user 0 "%~1" > "!RES!" 2>&1
call :CHKOK
if defined OK exit /b 0
"!ADB!" !ADBFLAGS! -s !SER! shell pm install -r "%~1" > "!RES!" 2>&1
call :CHKOK
exit /b 0

:ADBINSTALL
"!ADB!" !ADBFLAGS! -s !SER! install -r -d -g "%~1" > "!RES!" 2>&1
call :CHKOK
exit /b 0

:CHKOK
set "OK="
findstr /i /c:"Success" "!RES!" >nul 2>&1 && set "OK=1"
exit /b 0

:SHOWERR
if exist "!RES!" type "!RES!"
findstr /i /c:"USER_RESTRICTED" "!RES!" >nul 2>&1 && echo      He thong dien thoai chan cai qua USB: Vao Cai dat - Tuy chon nha phat trien bat Cai dat qua USB / Cho phep nguon khong ro
findstr /i /c:"UPDATE_INCOMPATIBLE" "!RES!" >nul 2>&1 && echo      Chu ky khac phien ban da cai: Go ban cu tren dien thoai truoc roi cai lai
findstr /i /c:"VERSION_DOWNGRADE" "!RES!" >nul 2>&1 && echo      Phien ban thap hon ban da cai: Go ban cu hoac dung ban moi hon
findstr /i /c:"INSUFFICIENT_STORAGE" "!RES!" >nul 2>&1 && echo      Dien thoai khong du bo nho trong
findstr /i /c:"MISSING_SPLIT" "!RES!" >nul 2>&1 && echo      Day la goi chia tach, phai cai ca goi .apks / .xapk, khong the cai le 1 apk
findstr /i /c:"NO_CERTIFICATES" /c:"PARSE_FAILED" "!RES!" >nul 2>&1 && echo      File cai dat bi hong hoac khong phai apk hop le
exit /b 0

:DONE
echo.
echo --------------------------------------------------
if !N!==0 echo    Khong nhan duoc file apk nao
if !N! GTR 0 echo    Tong !N! file, Thanh cong !OKN!, That bai !BADN!
if !N! GTR 0 >>"!LOG!" echo [%DATE% %TIME%] Tong !N! file, Thanh cong !OKN!, That bai !BADN!
echo ==================================================
if not defined K100_NOPAUSE pause
endlocal & exit /b 0
