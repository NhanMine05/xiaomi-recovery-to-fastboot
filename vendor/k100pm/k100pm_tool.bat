@echo off
setlocal enabledelayedexpansion
set "PWSH="
if exist "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" for %%I in ("%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramFiles%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramFiles%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH if exist "%ProgramW6432%\PowerShell\7\pwsh.exe" for %%I in ("%ProgramW6432%\PowerShell\7\pwsh.exe") do set "PWSH=%%~sI"
if not defined PWSH set "PWSH=powershell"
chcp 936 >nul
color 07
set "TOOLVER=1.31"

rem ---- Cach xac nhan: Hop thoai he thong (Co / Khong) ----
rem   Ban cu yeu cau nhap Y trong console: bo go tieng Trung / Remote Desktop / Stream hay nuot phim Y,
rem   dan den treo hop xac nhan; doi sang bam phim bat ky lai de bam nham. Nay thong nhat bat hop thoai he thong,
rem   bat buoc bam "Co" moi tiep tuc, bam "Khong" hoac 5 phut khong thao tac deu tinh la huy.

rem ---- Chi cho phep Windows 10 / 11 ----
rem   Vista=6.0  Win7=6.1  Win8=6.2  Win8.1=6.3  Win10/11=10.0
set "VMAJ="
for /f "tokens=4 delims=. " %%a in ('ver') do if not defined VMAJ set "VMAJ=%%a"
if "!VMAJ!"=="10" goto WIN_CHK_DONE

:WIN_TOO_OLD
cls
title He dieu hanh khong duoc ho tro
echo.
echo   ==================================================
echo     Chi ho tro Windows 10 / 11
echo   ==================================================
echo.
echo     He dieu hanh hien tai:
ver
echo.
echo   ==================================================
pause
exit /b 1

:WIN_CHK_DONE

rem ---- Hai lop bao ve moi truong chay: Phai giai nen truoc + Phai dat tren Man hinh chinh (Desktop) ----
rem   1) Co nguoi nhay dup chay thang trong file nen: Phan mem giai nen tao thu muc tam, dong cua so la thu muc bi xoa,
rem      dang flash ma file anh dot ngot bien mat = brick may, nen o day chan luon.
rem   2) Cong cu can ghi logs\ _tmp\ _backup\ vao thu muc cua no, ngoai Desktop (o chi doc / USB / o mang)
rem      thuong khong ghi duoc, cung chan luon. Tac gia tu debug co the set K100PM_ANYDIR=1 de bo qua lop thu hai.
if defined K100PM_SUB goto GUARD_DONE
call :GUARD_PACK
if errorlevel 1 exit /b 1
call :GUARD_DESK
if errorlevel 1 exit /b 1
call :GUARD_FILES
:GUARD_DONE

rem ---- Bao ve duong dan ----
rem   Khi cong cu dat trong thu muc co ( ) & ^, cmd trong khoi if (...) se coi dau ) trong duong dan la ket thuc khoi,
rem   bao loi ngay "...\abl404.img was unexpected at this time", ca lenh call bi ngat, dien thoai dung im o fastboot.
rem   Xu ly: Phat hien ky tu nguy hiem thi subst thu muc nay thanh o dia chu cai tieng Anh, dung o dia moi chay lai chinh no.
set "K100PM_DIR=%~dp0"
set "K100PM_EXE=%~nx0"
set "K100PM_BAD="
echo "%K100PM_DIR%"|findstr /c:"(" >nul 2>&1 && set "K100PM_BAD=1"
echo "%K100PM_DIR%"|findstr /c:")" >nul 2>&1 && set "K100PM_BAD=1"
echo "%K100PM_DIR%"|findstr /c:"&" >nul 2>&1 && set "K100PM_BAD=1"
rem   Tien trinh con (duoc SAFE_RUN goi bang o dia subst) chay thang xuong duoi, neu khong se chay lai vo han
if defined K100PM_SUB goto SAFE_RUN_DONE
rem   Duong dan sach, chay thang xuong duoi
if not defined K100PM_BAD goto SAFE_RUN_DONE
rem   Duong dan co ( ) ^& -> anh xa o dia chay lai; bat ke anh xa thanh cong hay khong, tien trinh cha ket thuc tai day
call :SAFE_RUN
exit /b 1

:SAFE_RUN_DONE
set "BANG=^!"
rem ---- Co dinh kich thuoc cua so: Dam bao toan bo giao dien hien thi day du trong 1 man hinh ----
mode con cols=124 lines=32 >nul 2>&1
if errorlevel 1 mode con cols=110 lines=30 >nul 2>&1
cd /d "%~dp0bin" 2>nul
rem Duoi duong dan mang (UNC) cd /d se that bai, dung pushd anh xa o dia tam; van khong duoc thi bao loi ro rang
if not exist "adb.exe" pushd "%~dp0bin" 2>nul
if not exist "adb.exe" (
    echo    [!BANG!] Khong tim thay adb.exe: Thu muc hien tai "%CD%"
    echo        Vui long dat toan bo thu muc cong cu vao o dia cuc bo roi chay, khong nhay dup truc tiep trong file nen/duong dan mang
    pause
    exit /b 1
)
title Cong cu K100 Pro / Pro Max v!TOOLVER!

set "ADB=adb.exe"
set "FB=fastboot.exe"
set "BIN=/data/local/tmp"
set "SU=%BIN%/su"
set "BLK=/dev/block/by-name"
set "ADBPORT=5037"
set "SERCNT=0"
set "SERIDX=0"
set "ADBFLAGS="

rem ---- Cach ly moi truong chay adb (tai sao bat buoc phai co, khong duoc xoa) ----
rem   adb tu platform-tools 35+ khi khoi dong daemon se dung SHGetFolderPathW lay thu muc tam,
rem   ghep thanh <TEMP>\adb.log de ghi nhat ky. Thu muc do khong ghi duoc (doi ten profile / phan mem don rac
rem   sua ACL / chay boi tai khoan khac), daemon se thoat loi o main.cpp:55, phia client bao loi:
rem       could not read ok from ADB Server -> failed to start daemon -> cannot connect
rem   Day khong phai loi driver hay cap du lieu. Do do chuyen toan bo log va thu muc tam cua adb ve
rem   _tmp\ cua cong cu, khong phu thuoc %TEMP% he thong. ANDROID_ADB_LOG_PATH la bien ghi de co san cua adb.
set "ADBLOGDIR=%~dp0_tmp"
if not exist "!ADBLOGDIR!" md "!ADBLOGDIR!" >nul 2>&1
set "ADBLOG=!ADBLOGDIR!\adb.log"
set "ANDROID_ADB_LOG_PATH=!ADBLOG!"
rem Ghi lai TEMP goc cua he thong de tu kiem tra bao cho nguoi dung xem (sau do :ADB_HEAL se doi sang _tmp)
set "ORIG_TEMP=%TEMP%"

rem ---- Mau ANSI: Chi to mau tren terminal ho tro VT, neu khong thi dung van ban thuong (tranh hien <-[91m) ----
set "ESC="
for /f %%a in ('echo prompt $E ^| cmd') do set "ESC=%%a"
set "ANSI="
if defined WT_SESSION set "ANSI=1"
if not defined ANSI for /f "tokens=3" %%v in ('reg query HKCU\Console /v VirtualTerminalLevel 2^>nul ^| findstr /i VirtualTerminalLevel') do if /i "%%v"=="0x1" set "ANSI=1"
set "C0=" & set "BOLD=" & set "HOME=" & set "ED=" & set "EL=" & set "CURH=" & set "CURS="
set "CGY=" & set "CW=" & set "CC=" & set "CY=" & set "CR=" & set "CG2="
set "L1=" & set "L2=" & set "L3=" & set "L4=" & set "L5=" & set "L6="
rem ---- TrueColor chi dung cho Windows Terminal: conhost truyen thong se ep 38;2 ve 16 mau,
rem      thuc te mau Xam(148,163,184) bi bien thanh Xanh lam, Xanh la(74,222,128) cung bien thanh Xanh lam, sai het mau.
rem      Vi vay conhost dung mau co ban 30-37/90-97, WT moi dung TrueColor 24-bit ----
set "TC="
if defined WT_SESSION set "TC=1"
if defined ANSI if defined ESC (
    set "C0=%ESC%[0m"
    set "BOLD=%ESC%[1m"
    set "HOME=%ESC%[H"
    set "ED=%ESC%[J"
    set "EL=%ESC%[K"
    set "CURH=%ESC%[?25l"
    set "CURS=%ESC%[?25h"
)
if defined ANSI if defined ESC if defined TC (
    set "CC=%ESC%[38;2;34;211;238m"
    set "CW=%ESC%[38;2;229;231;235m"
    set "CGY=%ESC%[38;2;148;163;184m"
    set "CR=%ESC%[38;2;248;113;113m"
    set "CG2=%ESC%[38;2;74;222;128m"
    set "CY=%ESC%[38;2;250;204;21m"
    set "L1=%ESC%[38;2;103;232;249m"
    set "L2=%ESC%[38;2;56;200;248m"
    set "L3=%ESC%[38;2;34;211;238m"
    set "L4=%ESC%[38;2;14;170;233m"
    set "L5=%ESC%[38;2;2;140;205m"
    set "L6=%ESC%[38;2;3;110;170m"
)
if defined ANSI if defined ESC if not defined TC (
    set "CC=%ESC%[96m"
    set "CW=%ESC%[97m"
    set "CGY=%ESC%[90m"
    set "CR=%ESC%[91m"
    set "CG2=%ESC%[92m"
    set "CY=%ESC%[93m"
    set "L1=%ESC%[96m"
    set "L2=%ESC%[96m"
    set "L3=%ESC%[96m"
    set "L4=%ESC%[36m"
    set "L5=%ESC%[36m"
    set "L6=%ESC%[34m"
)
rem ---- Tu dong bat mau: Khi khong phai WT va registry chua bat VT, ghi registry muc user, roi mo lai trong cua so moi ----
rem   Registry chi doc khi tao cua so console, cua so hien tai khong doi duoc, nen phai mo cua so moi.
rem   Tien trinh mo lai co bien K100PM_VT=1, se khong mo lai nua, khong bi vong lap vo han.
rem   /selftest dung cho tu dong hoa / sua loi, khong mo cua so moi.
if not defined ANSI if not defined K100PM_VT if /i not "%~1"=="/selftest" (
    reg add HKCU\Console /v VirtualTerminalLevel /t REG_DWORD /d 1 /f >nul 2>&1
    set "K100PM_VT=1"
    start "" /d "%~dp0" "%~f0" %*
    exit /b 0
)

rem ---- Khi khoi dong tu sua adb 1 lan: cach ly moi truong + tu phuc hoi server + doi cong du phong ----
rem   Goi sau khi khoi tao mau sac de thong tin chan doan hien duoc mau
call :ADB_HEAL

rem ---- /selftest: Chi chay do tim cot loi (adb / chon may / tim su) roi thoat ----
rem   Dung cho sua loi va tu dong hoa, khong vao menu, khong dung vao thiet bi. Cach dung: k100pm_tool.bat /selftest
if /i "%~1"=="/selftest" goto SELFTEST

rem ---- File tam gom het vao _tmp\: Khi khoi dong don sach mot lan truoc ----
rem   Truoc day _fb.log / _dd.log / _say.vbs nam rai rac trong bin\, de lau khong phan biet duoc dau la file goc cua cong cu,
rem   dau la rac tam. Nay gom het vao _tmp\, khoi dong xoa sach, thoat binh thuong lai xoa sach lan nua.
set "TMPD=%~dp0_tmp"
if not exist "!TMPD!" md "!TMPD!" >nul 2>&1
call :TMP_CLEAN

rem ---- Giong noi: VBS(SAPI) chay ngam doc van ban, khong khoi dong cscript moi lan doc nua ----
rem   File hang doi chi giu lai cau moi nhat: Ghi file tam truoc roi move ghi de, tranh docua chung
rem Trinh canh giong noi / am canh bao / script don dep deu la file tinh di kem goi, khi chay khong tao moi nua
set "SAYVBS=%~dp0bin\_say.vbs"
set "SAYQ=!TMPD!\_sayq.txt"
set "SAYQT=!TMPD!\_sayq.tmp"
set "SAYALIVE=!TMPD!\_sayalive.txt"
rem ---- Duong dan am canh bao / cai driver / payload 404 ----
set "ALARMVBS=%~dp0bin\_alarm.vbs"
set "ALARMWAV=%~dp0bin\alarm.wav"
set "DRVEXE=%~dp0一键安装安卓驱动_V1.0.5\一键安装安卓驱动.exe"
set "PAYLOAD404=%~dp0bin\elf_404.bin"
set "PAYLOAD405=%~dp0bin\elf_405.bin"
set "PAYLOAD=!PAYLOAD404!"
set "SU_SRC=%~dp0bin\su"
rem Payload bien dich theo kernel: 404 / 405 moi ban mot file (hai ban cung kernel, nhung file payload khac nhau, khong dung chung duoc)
set "WANT_KERNEL404=6.12.69-android16-6-g0a1dc0413ec7-ab16271006-4k"
rem 405 va 404 la cung mot kernel (da test thuc te giong nhau), payload cung bien dich theo cung kernel
set "WANT_KERNEL405=6.12.69-android16-6-g0a1dc0413ec7-ab16271006-4k"
set "WANT_KERNEL=!WANT_KERNEL404!"
set "QRIMG=%~dp0觉得好用，赞赏支持作者.jpg"
if exist "!SAYQ!" del /f /q "!SAYQ!" >nul 2>&1
if exist "!SAYQT!" del /f /q "!SAYQT!" >nul 2>&1
if exist "!SAYALIVE!" del /f /q "!SAYALIVE!" >nul 2>&1
rem ---- Diet trinh canh giong noi con sot lai tu lan chay truoc: Neu khong se co nhieu cscript cung luc, mot cau bi doc lap lai nhieu lan ----
rem   Dung VBS + WMI tim dong lenh cscript, khong dung den PowerShell
set "KILLVBS=%~dp0bin\_kill.vbs"
if not defined NOVOICE cscript //nologo //B "!KILLVBS!" >nul 2>&1
if not defined NOVOICE call :SAY_UP

rem ---- Nhat ky chay: logs\k100pm_ngay_gio.log ----
set "LOGDIR=%~dp0logs"
if not exist "!LOGDIR!" md "!LOGDIR!" >nul 2>&1
call :GETTS
set "LOG=!LOGDIR!\k100pm_!TS!.log"
>>"!LOG!" echo ================ Nhat ky chay k100pm ================
>>"!LOG!" echo Thoi gian bat dau  %DATE% %TIME:~0,8%
>>"!LOG!" echo Thu muc cong cu    "%~dp0"
>>"!LOG!" echo He dieu hanh       %OS%  %PROCESSOR_ARCHITECTURE%
>>"!LOG!" echo ================================================

rem ---- Dinh danh duy nhat cua lan chay nay: File tam deu mang no, mo 2 cua so tren cung 1 may cung khong ghi de nhau ----
set "RUNTAG=!TS!_%RANDOM%%RANDOM%"
set "TMPFB=!TMPD!\_fb_!RUNTAG!.log"
set "TMPDD=!TMPD!\_dd_!RUNTAG!.log"
set "TMPPUSH=!TMPD!\_push_!RUNTAG!.log"
set "TMPINST=!TMPD!\_install_!RUNTAG!.log"
set "TMPEF=!TMPD!\_efchk_!RUNTAG!.bin"
set "TMPCMD=!TMPD!\_r404_cmds_!RUNTAG!.sh"

rem ---- Tham so thoi gian thong nhat (giay / lan): Chi sua o day, cac quy trinh deu doc may bien nay ----
rem   Tu 2026-11-05 noi rong thoi gian cho len gap doi: may tinh cu / cong USB cham / o cung co
rem   Truoc day 180 giay thuong khong du, dien thoai dang khoi dong lai da bi bao qua gio. Tha cho them con hon bao nham.
rem   Nguyen tac "giu nguyen hien truong" khong doi: khong rut cap / khong khoi dong lai may tinh / khong dung dien thoai / khong tat cua so.
set "T_WAIT_ADB=300"
set "T_WAIT_FB=300"
set "T_WAIT_BOOT=600"
set "T_WAIT_BACK=300"
set "T_WAIT_BACK_TRY=4"
set "T_R404_ROUNDS=10"
set "T_R404_POLL=15"
set "T_R404_MAX=1500"
set "T_R404_STALL=6"
set "T_LOG_KEEP=30"

rem Khi khoi dong tien tay don bot log cu, tranh thu muc logs\ phinh to vo han
call :LOG_CLEAN

rem ====================================================
rem  Cong cu 1 cham cho 2 dong may K100 Pro (athens) / K100 Pro Max (songyuan)
rem
rem  Quy tac dong may (Quan trong, khong sua):
rem    abl / init_boot cua 2 dong may khac nhau tung byte (da test MD5 khac nhau hoan toan), nhung so phien ban
rem    404 / 405 cua 2 ben lai giong het nhau. Vi vay file anh phai chia thu muc theo dong may, khong nhan ra dong may thi tu choi het.
rem    athens   = K100 Pro      Ho tro 306 / 307 / 404 / 405 / 406 / 407
rem    songyuan = K100 Pro Max  Ho tro 306 / 308 / 310 / 404 / 405 / 407 / 408 / 409
rem    301 / 402 da ngung ho tro
rem
rem  Quy tac phien ban file anh (Quan trong, khong sua):
rem    abl_fake.img      -> Dung chung! Ca dong 3/4 (306/307/308/310/404/405/406/407/408/409) deu khoi dong duoc,
rem                         khi cai gia khoa BL [KHONG] ep khop theo phien ban
rem    efisp_fake.img    -> Dung chung (fake_bl)
rem    {dev}\{ver}\abl{ver}.img        -> Rom goc, phu thuoc chat vao dong may + phien ban (chi dung khi go cai dat khoi phuc)
rem    {dev}\{ver}\init_boot{ver}.img  -> Rom goc, phu thuoc chat vao dong may + phien ban (chi dung khi go cai dat khoi phuc)
rem    {dev}\{ver}\kernelsu_patched_{ver}.img -> Phu thuoc dong may + phien ban
rem
rem  Quy tac an toan:
rem    * [1] Lay quyen root la [Che do vong lap]: Dien thoai khoi dong lai/den man hinh giua chung se tu dong cho ket noi lai va chay tiep,
rem      cho den khi thanh cong thi thoi (dien thoai khoi dong lai den man hinh nhieu lan la binh thuong)
rem    * superfastboot mau trang (man hinh dau tien khi bat may co 3 dong chu trang, nhan giam am luong de vao):
rem      device-info chi co "Device unlocked", khong doc duoc critical
rem      Chi gui lenh unlock / unlock_critical tai day, khong flash bat ky gi
rem    * fastboot mau cam (menu mau cam, device-info day du truong thong tin):
rem      Chi truy van + flash / erase, khong gui bat ky lenh mo khoa nao
rem      Truoc khi flash abl / xoa efisp phai dong thoi thoa man:
rem        1) device-info chua "critical unlocked" (xac nhan la giao dien mau cam)
rem        2) Device critical unlocked: true
rem      Khong thoa man -> Dung ngay lap tuc, khong flash bat ky phan vung nao
rem      (abl thuoc phan vung quan trong, chua mo khoa critical se bi "tren OKAY duoi FAILED")
rem    * Phan dinh flash fastboot: Ma thoat bang 0 va dau ra khong co FAILED / error: /
rem      not allowed / unknown partition v.v., neu khong se coi la that bai
rem      ("tren OK duoi bao loi" cung se bi tinh la that bai)
rem    * flash con phai thay Finished; mot so fastboot khong in Finished thi
rem      yeu cau phai co du 2 dong OKAY cua Sending / Writing, chi co 1 dong cung coi la chua xong
rem    * Truoc khi abl flash thanh cong, moi lenh phia sau deu khong thuc thi
rem    * adb(dd) ghi phan vung cung kiem tra dau ra dd (phai co records out va khong bao loi)
rem    * Moi lan khoi dong lai deu can xac nhan; chi can phia truoc co loi la cam khoi dong lai

rem ====================================================

:MENU
if not defined NOTICESHOWN (
    set "NOTICESHOWN=1"
    if not exist "%~dp0logs\.notice" call :NOTICE
)
if defined ANSI (<nul set /p "_x=%HOME%%ED%") else (cls)
call :TTL "Menu chinh"
set "CDOK="
set "RBOK="
set "ROOT_AUTO="
set "AUTOUNL="
set "UODONE="

set "ERR="
set "FBERR="
set "DD_DONE="
if exist "%~dp0logs\.dd_done" set "DD_DONE=1"
call :DETECT
call :CHECK_ENV
title Cong cu K100 Pro / Pro Max v!TOOLVER! - !DEVDISP! - !VER! - !SER!
call :UIHDR
call :GREET
echo    %CR%%BOLD%  [!BANG!] Vui long chuyen sang bo go Tieng Anh: Bo go khac co the nuot phim, lam liet menu va hop xac nhan%C0%
call :LOG "Menu da san sang"
echo.
set "CH="
set /p "CH=  Vui long chon [1-17]: "
call :NORM_ANS CH
if "!CH!"=="1" goto F1
if "!CH!"=="2" goto F2
if "!CH!"=="3" goto F3
if "!CH!"=="4" goto F4
if "!CH!"=="5" goto F5
if "!CH!"=="6" goto F6
if "!CH!"=="7" goto F7
if "!CH!"=="8" goto GETROOT
if "!CH!"=="9" goto FLOG
if "!CH!"=="10" goto F10
if "!CH!"=="11" goto DONATE
if "!CH!"=="12" goto F12
if "!CH!"=="13" goto F13
if "!CH!"=="14" goto F14
if "!CH!"=="15" goto MENU_MORE
if "!CH!"=="16" goto REDBANG
if "!CH!"=="17" goto F17
goto MENU


rem ====================================================
rem  [15] Them cong cu
rem   Cac muc 1-14 ban goc giu nguyen, tinh nang moi gom het vao day de khong doi thoi quen
rem ====================================================

:MENU_MORE
if defined ANSI (<nul set /p "_x=%HOME%%ED%") else (cls)
call :TTL "Them cong cu"
call :GET_ROOTMODE
echo ==================================================
echo    [15] Them cong cu
echo ==================================================
echo    Thiet bi !SER!   Dong may !DEVDISP!   Phien ban !VER!   su !SUSTATE!
echo --------------------------------------------------
echo    [1] Phan chieu man hinh (scrcpy)
echo    [2] ADB khong day (Wireless ADB)
echo    [3] Chup man hinh / Quay man hinh
echo    [4] Chan cap nhat he thong (com.android.updater)
echo    [5] Sua loi cap quyen shell cho KSU
echo    [6] Cach lay quyen: Hien tai !ROOTMODE!   (98260 mac dinh / 64560 du phong)
echo    [7] Sua loi / Chan doan (logcat / goi crash / sua adb daemon)
echo    [8] Cai dat / Cap nhat Trinh quan ly KSU
echo    [9] Cai dat APK (Keo tha / Chon file)
echo    [10] Cai dat Module KSU (Hang loat / Keo tha)
echo    [0] Quay lai
echo ==================================================
set "CH="
set /p "CH=  Vui long chon [0-10]: "
call :NORM_ANS CH
if "!CH!"=="1" goto P_SCREEN
if "!CH!"=="2" goto P_WIFI
if "!CH!"=="3" goto P_SHOT
if "!CH!"=="4" goto P_OTA
if "!CH!"=="5" goto F_ALLOWSHELL
if "!CH!"=="6" goto TOGGLE_ROOTMODE
if "!CH!"=="7" goto D_MENU
if "!CH!"=="8" goto F_APK
if "!CH!"=="9" goto F_DRAGAPK
if "!CH!"=="10" goto F_DRAGMOD
if "!CH!"=="0" goto MENU
goto MENU_MORE

rem ---- Tu cuu loi cham than do / He thong da bi hong ----
:REDBANG
cls
call :TTL "Tu cuu loi cham than do"
echo %CR%==================================================%C0%
echo %CR%   Tu cuu loi Cham than do / He thong da bi hong%C0%
echo %CR%==================================================%C0%
echo.
echo   %CR%%BOLD%Xac dinh truoc: Day co phai brick khong%C0%
echo   %CG2%  Cham than do / "The system has been destroyed" / "He thong da bi hong"%C0%
echo   %CG2%  = Khong qua kiem tra AVB ^(phan vung da sua nhung BL chua mo khoa^), khong phai hong phan cung%C0%
echo   %CG2%  Chi can van vao duoc fastboot la cuu lai duoc%C0%
echo.
echo   %CR%%BOLD%  Nguyen nhan chinh la may tinh chua co driver%C0%
echo.
echo   %CR%Buoc 1: Tat nguon cuong buc%C0%
echo   %CG2%  Bam giu [Phim Nguon] 15 giay cho den khi man hinh tat den%C0%
echo.
echo   %CR%Buoc 2: Vao fastboot thu cong ^(thu theo thu tu^)%C0%
echo   %CG2%  1^) Bam giu [Giam am luong] khong tha, roi bam giu [Nguon], giu cung luc 10 giay%C0%
echo   %CG2%  2^) Van khong duoc: Lap lai 1^) roi cam cap du lieu vao%C0%
echo   %CG2%  Dau hieu thanh cong: Hien giao dien fastboot chu cam ^(khong phai cham than do^)%C0%
echo.
echo   %CR%Buoc 3: Bam the nao cung khong vao duoc fastboot%C0%
echo   %CG2%  Cam vao may tinh xem Device Manager: thay thiet bi loi / dau cham than vang%C0%
echo   %CG2%  Doi cong USB, lap lai buoc tren cho den khi Device Manager nhan binh thuong%C0%
echo.
echo   %CR%Buoc 4: Quay ve menu chinh chay [5] Go gia khoa BL%C0%
echo   %CG2%  Khi [5] hoi che do lan truoc thi chon [Tu dong], tool se bo sung mo khoa + tra abl goc + xoa efisp%C0%
echo   %CG2%  [5] co the chay lai nhieu lan: dut o dau lam tiep o do, khong lam te hon%C0%
echo.
echo   %CY%%BOLD%  Buoc 5: Khong muon tu xu ly nua, vao muc [17] tren menu%C0%
echo.
pause
goto MENU


rem ---- [17] Ho tro tu xa va ho tro ky thuat (thong bao dich vu tra phi, chi doc) ----

:F17

cls

call :TTL "Ho tro tu xa va ky thuat"

echo ==================================================

echo    17. Ho tro tu xa va ho tro ky thuat

echo ==================================================

echo.

echo   %CW%Cong cu nay cung cap mien phi, nhung khong bao gom ho tro tu xa hay ho tro 1-1 mien phi%C0%

echo.

echo   %CGY%Neu can ho tro tu xa up ROM / cai driver / xu ly loi / sua he thong,%C0%

echo   %CGY%deu la dich vu tra phi, chi phi cu the thoa thuan theo muc do kho va khoi luong cong viec.%C0%

echo.

echo   %CGY%Vui long trao doi truoc noi dung dich vu va chi phi, xac nhan xong moi sap xep lam tu xa.%C0%

echo   %CGY%Khong trao doi truoc se khong cung cap thao tac tu xa hay xu ly ho mien phi.%C0%

echo.

echo   %BOLD%%CC%Lien he tac gia QQ: 2601459714%C0%

echo.

pause

goto MENU



rem ---- Cach lay quyen: Mac dinh 98260, trang thai luu trong logs\.rootmode ----

:GET_ROOTMODE
rem Mac dinh dung 98260 (nhanh, 15~80 giay); muon dung 64560 vao [15] chon 6 chuyen thu cong, se luu vao logs\.rootmode
set "ROOTMODE=98260"
set "ROOTMODEF=%~dp0logs\.rootmode"
if exist "!ROOTMODEF!" for /f "usebackq delims=" %%m in ("!ROOTMODEF!") do set "ROOTMODE=%%m"
if /i not "!ROOTMODE!"=="64560" set "ROOTMODE=98260"
exit /b 0

:TOGGLE_ROOTMODE
call :GET_ROOTMODE
if /i "!ROOTMODE!"=="98260" (set "NEWMODE=64560") else (set "NEWMODE=98260")
echo.
echo    Hien tai: !ROOTMODE!    Chuyen sang: !NEWMODE!
call :CONFIRM_YN "Chuyen cach lay quyen sang !NEWMODE! ?"
if errorlevel 1 goto MENU_MORE
if not exist "%~dp0logs" md "%~dp0logs" >nul 2>&1
>"!ROOTMODEF!" echo !NEWMODE!
set "ROOTMODE=!NEWMODE!"
echo    %CG2%[OK]%C0% Da chuyen sang !NEWMODE!
if /i "!NEWMODE!"=="98260" (
    echo    %CGY%  98260 ho tro 306 / 307 / 308 / 310 / 404 / 405 / 406 / 407 / 408 / 409 ^(404/405 can kernel 0a1dc0413ec7; 404~408 dung chung payload; 306/307/308 dung chung payload athens307; 310 dung payload rieng; athens 407 / songyuan 409 dung timer_songyuan409^), ban khac tu dong lui ve 64560%C0%
    echo    %CY%  98260 sau khi thanh cong co the bi kernel panic khi khoi dong lai, dung xong nho sao luu du lieu quan trong truoc%C0%
)
call :NAP 2
goto MENU_MORE

rem ====================================================
rem  Chot 1: Nhay dup truc tiep trong file nen (thu muc tam / thu muc chi doc) tu choi toan bo
rem    Phan dinh: Duong dan nam trong TEMP, hoac la thu muc tam Rar$EXa / 7zO cua phan mem giai nen,
rem               hoac thu muc hien tai khong the ghi file (thu muc ao cua file nen la chi doc)
rem ====================================================

:GUARD_PACK
for %%i in ("%~dp0.") do set "GD=%%~fi"
set "GZIP=" & set "GP=!GD!"
rem   findstr khong nhan chuan dau gach cheo nguoc, kiem tra duong dan thong nhat dung thay the chuoi (thu ca hoa thuong)
if not "!GP!"=="!GP:\Temp\=!" set "GZIP=1"
if not "!GP!"=="!GP:\temp\=!" set "GZIP=1"
if not "!GP!"=="!GP:\TEMP\=!" set "GZIP=1"
if not "!GP!"=="!GP:\tmp\=!" set "GZIP=1"
if not "!GP!"=="!GP:\TMP\=!" set "GZIP=1"
rem   Ten thu muc tam cua phan mem giai nen: Rar$EXa / Rar$DIa / 7zOxxxx / Temp1_xxx.zip
echo(!GP!|findstr /i /c:"Rar$EX" /c:"Rar$DI" /c:"7zO" /c:"Temp1_" >nul 2>&1 && set "GZIP=1"
rem   Du phong: Thu muc khong ghi duoc file (thu muc ao trong file nen chi doc)
if not defined GZIP (
    > "!GD!\_wtest.tmp" echo x 2>nul
    if not exist "!GD!\_wtest.tmp" set "GZIP=1"
    del /f /q "!GD!\_wtest.tmp" >nul 2>&1
)
if not defined GZIP exit /b 0
:GP_BLOCK
cls
title Vui long giai nen truoc khi chay
echo.
echo   ==================================================
echo      [Luu y] Khong the chay truc tiep trong file nen
echo   ==================================================
echo.
echo     Vi tri hien tai la thu muc tam do phan mem giai nen tao ra:
echo       !GD!
echo.
echo     Khi dong cua so, thu muc nay cung cac file anh ben trong se bi xoa mat.
echo     Dang flash ma file anh bien mat giua chung, dien thoai se bi brick ngay.
echo.
echo     Cach lam dung:
echo       1) Chuot phai vao file nen -^> Giai nen vao thu muc hien tai (Giai nen toan bo)
echo       2) Mo thu muc vua giai nen ra
echo       3) Nhay dup vao file k100pm_tool.bat ben trong
echo.
echo   ==================================================
pause
exit /b 1

rem ====================================================
rem  Chot 3: Kiem tra cac file ten tieng Trung con khong (giai nen loi font / mat cau truc thu muc se bi thieu)
rem    7-Zip / Bandizip / 360 mac dinh giai nen ten file GBK theo UTF-8 nen ten tieng Trung bi loi font;
rem    mot so trinh giai nen con lam mat thu muc con. bin\ toan ten tieng Anh nen khong anh huong, luong chinh van chay duoc,
rem    nhung [7] Tu kiem tra se bao thieu file, 2 loi vao Keo tha cai APK / Lenh thu cong se bien mat.
rem    O day chi thong bao chu khong chan, vi tinh nang cot loi van dung duoc.
rem ====================================================

:GUARD_FILES
set /a GFC=0
if not exist "%~dp0手动命令.bat" set /a GFC+=1
if not exist "%~dp0拖APK到这里安装.bat" set /a GFC+=1
if not exist "%~dp0一键安装安卓驱动_V1.0.5\一键安装安卓驱动.exe" set /a GFC+=1
if !GFC! EQU 0 exit /b 0
rem   Chi thieu 1 file da phan la tu xoa, khong lam phien, nhac ngan gon 1 dong
if !GFC! LSS 2 (
    echo    %CGY%[Goi y]%C0% Thieu 1 file ten tieng Trung, neu do giai nen loi font xem README_FIRST.txt
    exit /b 0
)
cls
title Ten file tieng Trung bat thuong
echo.
echo   ==================================================
echo      [Luu y] Co file ten tieng Trung bi mat hoac bi loi font
echo   ==================================================
echo.
echo     Cac file dang bi thieu:
if not exist "%~dp0手动命令.bat" echo       - 手动命令.bat
if not exist "%~dp0拖APK到这里安装.bat" echo       - 拖APK到这里安装.bat
if not exist "%~dp0一键安装安卓驱动_V1.0.5\一键安装安卓驱动.exe" echo       - file exe trong thu muc driver (V1.0.5)
echo.
echo     Nguyen nhan: Ten tieng Trung trong file nen la ma GBK, 7-Zip / Bandizip / 360
echo                  mac dinh giai nen theo UTF-8 nen bi loi ten; mot so phan mem con lam mat thu muc con.
echo                  Trinh giai nen mac dinh cua Windows va WinRAR giai theo GBK nen khong bi sao.
echo.
echo     Cach sua: Dung WinRAR giai nen lai, hoac Chuot phai -^> Extract All
echo               Hoac doi ma ten file trong phan mem giai nen sang GBK / 936 roi giai nen lai.
echo.
echo     Anh huong: bin\ toan ten tieng Anh nen luong chinh van dung binh thuong;
echo                nhung [7] Tu kiem tra se bao thieu, va 2 loi vao cai APK / lenh thu cong se khong dung duoc.
echo   ==================================================
pause
exit /b 0

rem ====================================================
rem  Chot 2: Phai dat [TRUC TIEP] tren Desktop -- cap cha chi duoc la Desktop, khong duoc long them thu muc
rem    Phan dinh: Lay cap cha cua thu muc nay, ten phai la Desktop (Man hinh chinh)
rem               (Khi Desktop bi OneDrive chuyen huong thi duong dan la ...\OneDrive\Desktop, van thoa man)
rem ====================================================

:GUARD_DESK
if defined K100PM_ANYDIR exit /b 0
for %%i in ("%~dp0.") do set "GD=%%~fi"
set "GUP=" & set "GUPN="
for %%i in ("!GD!\..") do set "GUP=%%~fi"
for %%i in ("!GUP!") do set "GUPN=%%~nxi"
if /i "!GUPN!"=="Desktop" exit /b 0
if "!GUPN!"=="桌面" exit /b 0
cls
title Vui long dat thu muc ra Man hinh chinh (Desktop)
echo.
echo   ==================================================
echo      [Luu y] Thu muc khong nam tren Desktop, da tu choi chay
echo   ==================================================
echo.
echo     Duong dan hien tai:
echo       !GD!
echo     Thu muc cha:
echo       !GUP!
echo.
echo     Cong cu nay phai duoc dat [TRUC TIEP] tren Desktop:
echo       - Cap tren chi duoc la Desktop, khong duoc long them mot tang thu muc nua
echo       - Desktop co quyen ghi (cong cu can ghi logs\ _tmp\ _backup\)
echo       - Khong chay truc tiep tren USB / o dia mang / o dia chi doc
echo.
echo     Cach lam: Giai nen ra mot thu muc, keo thu muc do ra Desktop de no nam truc tiep tren Desktop
echo               Khong giai nen bung ra Desktop, cung khong long them thu muc con
echo.
echo   ==================================================
pause
exit /b 1

rem ---- Khi duong dan co ky tu dac biet: subst thanh o dia roi chay lai chinh minh ----

:SAFE_RUN
set "K100PM_RUNDRV="
for %%d in (K L M N O P Q R S T U V W X Y Z) do (
    if not defined K100PM_RUNDRV (
        subst %%d: "!K100PM_DIR!." >nul 2>&1
        if not errorlevel 1 if not exist "%%d:\!K100PM_EXE!" subst %%d: /d >nul 2>&1
        if exist "%%d:\!K100PM_EXE!" set "K100PM_RUNDRV=%%d"
    )
)
if not defined K100PM_RUNDRV (
    echo    %CY%[Luu y] Thu muc cong cu co dau ngoac hoac ky tu ^&, nhung khong anh xa duoc o dia%C0%
    echo    %CGY%        Duong dan kieu nay khi flash chac chan se bao loi ...abl404.img, nen dung lai truoc%C0%
    echo    %CGY%        Vui long chuyen toan bo thu muc sang duong dan tieng Anh khong dau ngoac, khong khoang trang nhu D:\k100pm%C0%
    echo    %CGY%        Thu muc hien tai: !K100PM_DIR!
    pause
    exit /b 0
)
echo    %CGY%  Thu muc cong cu co ky tu dac biet, da tam anh xa thanh o dia !K100PM_RUNDRV!: de chay%C0%
set "K100PM_SUB=!K100PM_RUNDRV!"
pushd "!K100PM_DIR!"
call "!K100PM_RUNDRV!:\!K100PM_EXE!" %*
popd
subst !K100PM_RUNDRV!: /d >nul 2>&1
exit /b 0

rem ====================================================
rem ---- Chon thiet bi: 0 may -> SER rong; 1 may -> dung thang; Nhieu may -> hien menu chon ----
rem   Tai sao khong dung adb get-serialno nua: Khi co 2 may online no tra ve loi ngay
rem     error: more than one device/emulator
rem   SER thanh rong, tat ca lenh "adb -s !SER! shell" phia sau bien thanh "adb -s shell ...",
rem   thong bao loi sai han nguyen nhan that. Nen so seri phai tu liet ke, tu chon.
rem   Chon 1 lan luu vao SERSEL; rut may do ra se tu huy va hoi lai, khong nhay ngam sang may khac.

:PICK_DEV
set "SER=" & set "SERCNT=0" & set "SERIDX=0" & set "SERUNAUTH=0" & set "SERALL="
set /a _si=0
for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do (
    if /i "%%b"=="device" (
        set /a _si+=1
        set "SER_!_si!=%%a"
        set "SERALL=!SERALL! %%a"
    )
    if /i "%%b"=="unauthorized" set /a SERUNAUTH+=1
)
set "SERCNT=!_si!"
if !SERCNT! EQU 0 exit /b 0
if !SERCNT! EQU 1 (
    set "SER=!SER_1!"
    set "SERIDX=1"
    set "SERSEL=!SER!"
    exit /b 0
)

rem Nhieu may: May chon lan truoc van con thi dung tiep, khong hoi lai
if defined SERSEL (
    set /a _pk=0
    for /l %%i in (1,1,!SERCNT!) do if /i "!SER_%%i!"=="!SERSEL!" set /a _pk=%%i
    if !_pk! GTR 0 (
        set "SER=!SERSEL!"
        set "SERIDX=!_pk!"
        exit /b 0
    )
    set "SERSEL="
)

:PICK_DEV_ASK
echo.
echo    %CY%[!BANG!] Phat hien !SERCNT! thiet bi dang ket noi, hay chon 1 may de tiep tuc%C0%
echo    %CGY%  ------------------------------------------------------------%C0%
for /l %%i in (1,1,!SERCNT!) do call :PICK_DEV_ROW %%i
echo    %CGY%  ------------------------------------------------------------%C0%
if !SERUNAUTH! GTR 0 echo    %CGY%  Con !SERUNAUTH! may chua cap quyen ^(bam Cho phep Go loi USB tren dien thoai moi hien o tren^)%C0%
set "PK="
set /p "PK=  Nhap so thu tu [1-!SERCNT!] , bam Enter thang = 1 : "
if not defined PK set "PK=1"
set "PK=!PK: =!"
for /f "delims=0123456789" %%x in ("!PK!") do set "PK="
if not defined PK goto PICK_DEV_ASK
if !PK! LSS 1 goto PICK_DEV_ASK
if !PK! GTR !SERCNT! goto PICK_DEV_ASK
set "SER=!SER_%PK%!"
set "SERIDX=!PK!"
set "SERSEL=!SER!"
call :LOG "Nhieu thiet bi: Da chon may thu !SERIDX!/!SERCNT! !SER!"
exit /b 0

rem ---- Giam nhieu: Bat che do may bay / tat mang / don chay ngam de giam tranh chap bo nho ----
rem   Dung chung cho 64560 va 98260. Khi dang Go loi khong day (seri co dau hai cham) tuyet doi khong tat wifi,
rem   neu khong se tu ngat ket noi, toan bo lenh phia sau that bai het

:QUIET_DEV
if not defined SER exit /b 0
set "QW="
echo(!SER!|findstr /c:":" >nul 2>&1 && set "QW=1"
if defined QW (
    echo    Giam nhieu: Dang ket noi khong day, bo qua tat mang, chi don ung dung ngam
    %ADB% !ADBFLAGS! -s !SER! shell "am kill-all" >nul 2>&1
    exit /b 0
)
echo    Giam nhieu: Che do may bay / tat wifi tat du lieu / don ung dung ngam ...
%ADB% !ADBFLAGS! -s !SER! shell "cmd connectivity airplane-mode enable" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "svc wifi disable" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "svc data disable" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "am kill-all" >nul 2>&1
set "QUIETED=1"
exit /b 0

rem ---- Khi ket thuc bat lai nhung thu da tat khi giam nhieu, tranh dien thoai ket o che do may bay ----

:QUIET_UNDO
if not defined QUIETED exit /b 0
set "QUIETED="
if not defined SER exit /b 0
if "!SER!"=="(Chua ket noi)" exit /b 0
%ADB% !ADBFLAGS! -s !SER! shell "cmd connectivity airplane-mode disable" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "svc wifi enable" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "svc data enable" >nul 2>&1
echo    %CG2%[OK]%C0% Da khoi phuc mang dien thoai ^(Che do may bay / wifi / du lieu^)
exit /b 0

:PICK_DEV_ROW
rem %1 = So thu tu; In So thu tu / So seri / Dong may / Phien ban
set "_rs=!SER_%~1!"
set "_rm=-" & set "_rv=-"
for /f "delims=" %%m in ('%ADB% !ADBFLAGS! -s !_rs! shell getprop ro.product.model 2^>nul') do set "_rm=%%m"
for /f "delims=" %%v in ('%ADB% !ADBFLAGS! -s !_rs! shell getprop ro.build.version.incremental 2^>nul') do set "_rv=%%v"
set "_rm=!_rm: =!"
echo       [%~1]  !_rs!   !_rm!   !_rv!
exit /b 0

:DETECT
set "SER=" & set "DEV=" & set "VER=" & set "LOCKED=" & set "INCR=" & set "ST=" & set "SUSTATE="
%ADB% !ADBFLAGS! start-server >nul 2>&1
call :WAIT_DEV 2
if not "!ST!"=="device" (
    set "SER=(Chua ket noi)"
    set "DEV=-" & set "VER=-" & set "LOCKED=-" & set "SUSTATE=-"
    set "DEVDISP=Khong ro"
    goto :DETECT_STATE
)
call :PICK_DEV
if not defined SER (
    set "SER=(Chua ket noi)"
    set "DEV=-" & set "VER=-" & set "LOCKED=-" & set "SUSTATE=-"
    set "DEVDISP=Khong ro"
    goto :DETECT_STATE
)
call :DETECT_DEV
for /f "delims=" %%v in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.build.version.incremental 2^>nul') do set "INCR=%%v"
if not defined INCR for /f "delims=" %%v in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.system.build.version.incremental 2^>nul') do set "INCR=%%v"
set "VER="
rem   Chi nhan 10 ban 306 / 307 / 308 / 310 / 404 / 405 / 406 / 407 / 408 / 409; 301 / 402 da bo,
rem   chung se roi vao VER=Khong ro, bi :GUARD_SYS chan lai, khong vao bat ky nhanh flash hay lay quyen nao
echo(!INCR!|findstr /c:"3.0.306.0" >nul && set "VER=306"
echo(!INCR!|findstr /c:"3.0.307.0" >nul && set "VER=307"
echo(!INCR!|findstr /c:"3.0.308.0" >nul && set "VER=308"
echo(!INCR!|findstr /c:"3.0.310.0" /c:"310.0.WGNCNXM" >nul && set "VER=310"
echo(!INCR!|findstr /c:"4.0.4.0" >nul && set "VER=404"
echo(!INCR!|findstr /c:"4.0.5.0" >nul && set "VER=405"
echo(!INCR!|findstr /c:"4.0.6.0" >nul && set "VER=406"
echo(!INCR!|findstr /c:"4.0.7.0" >nul && set "VER=407"
echo(!INCR!|findstr /c:"4.0.8.0" >nul && set "VER=408"
echo(!INCR!|findstr /c:"4.0.9.0" >nul && set "VER=409"
if not defined VER set "VER=Khong ro"
rem Trang thai su (da lay quyen root chua) -- kiem tra truoc, can dung de phan dinh gia khoa BL
set "SUSTATE=Khong"
call :FIND_SU
if defined HASSU (
    rem Khop la tro SU thang vao do: moi lenh "su -c" phia sau dung su co san tren may,
    rem khong day them byte nao len may. Chi khi tim khong ra moi chay quy trinh lay quyen
    set "SU=!SUPATH!"
    set "SUSTATE=!SUFROM!"
)
for /f "delims=" %%l in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.boot.flash.locked 2^>nul') do set "LOCKED=%%l"
set "FAKELOCK="
if "!LOCKED!"=="1" (
    set "LOCKED=Da khoa"
    call :DETECT_FAKELOCK
    if defined FAKELOCK set "LOCKED=Da gia khoa"
) else (
    if "!LOCKED!"=="0" (set "LOCKED=Chua khoa") else (set "LOCKED=Khong ro")
)

rem ---- Nhan dien dong may: athens(PRO) / songyuan(PRO MAX) ----
rem   Tai sao bat buoc phai co: abl / init_boot cua 2 dong may khac nhau tung byte (da test MD5 khac han),
rem   trong khi so phien ban 404 / 405 o 2 ben giong het nhau. Chi dua vao so phien ban chac chan flash nham -> brick ngay.
rem   Vi vay khong lay duoc dong may thi DEV la Khong ro, phia sau :GUARD_SYS se chan cung, khong cho ghi bat ky phan vung nao.
rem   Thu tu lay gia tri: ro.product.device -> vendor.device -> hardware.sku -> ten may du phong

:DETECT_DEV
set "DEV=" & set "DEVP=" & set "DEVMODEL="
set "DEVDISP=Khong ro"
for /f "delims=" %%d in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.product.device 2^>nul') do set "DEVP=%%d"
if not defined DEVP for /f "delims=" %%d in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.product.vendor.device 2^>nul') do set "DEVP=%%d"
if not defined DEVP for /f "delims=" %%d in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.boot.product.hardware.sku 2^>nul') do set "DEVP=%%d"
for /f "delims=" %%m in ('%ADB% !ADBFLAGS! -s !SER! shell getprop ro.product.model 2^>nul') do set "DEVMODEL=%%m"
set "DEVP=!DEVP: =!"
if /i "!DEVP!"=="athens" set "DEV=athens"
if /i "!DEVP!"=="songyuan" set "DEV=songyuan"
if defined DEV goto DDEV_DONE
rem   Khong doc duoc ma ten thi dung ten model du phong. Phai kiem tra "Pro Max" truoc, neu khong "K100 Pro" se bat nham Pro Max
echo(!DEVMODEL!|findstr /i /c:"Pro Max" /c:"ProMax" /c:"PRO MAX" >nul 2>&1
if not errorlevel 1 set "DEV=songyuan"
if defined DEV goto DDEV_DONE
echo(!DEVMODEL!|findstr /i /c:"K100 Pro" /c:"K100Pro" >nul 2>&1
if not errorlevel 1 set "DEV=athens"
:DDEV_DONE
if /i "!DEV!"=="athens"   (set "DEVDISP=PRO")
if /i "!DEV!"=="songyuan" (set "DEVDISP=PRO MAX")
exit /b 0

:DETECT_STATE
set "DSTATE=!SER!|!DEV!|!VER!|!LOCKED!|!SUSTATE!"
if "!DSTATE!"=="!DLOGGED!" goto :eof
set "DLOGGED=!DSTATE!"
if "!ST!"=="device" (
    call :LOG "Thiet bi !SER!  Dong may !DEV!(!DEVDISP!)  Phien ban !VER!  Khoa !LOCKED!  su !SUSTATE!"
) else (
    call :LOG "Thiet bi chua ket noi"
)
goto :eof

rem ====================================================
rem  Kiem tra moi truong: Driver / Che do chu trang
rem    Duoc :MENU goi sau :DETECT; co van de thi nhac nho noi bat, khong chan luong

rem ====================================================

:CHECK_ENV
call :STATE
if "!DEVSTATE!"=="adb" set "ENVALERTED_NODEV="
if "!DEVSTATE!"=="adb" exit /b 0
if "!DEVSTATE!"=="white" goto CE_WHITE
if "!DEVSTATE!"=="orange" goto CE_ORANGE
call :NO_DEVICE_ALERT
if not exist "%~dp0logs\.drv_ok" echo   %CR%%BOLD%  [!] May tinh chua co lich su cai driver: Lan dau flash vui long qua cong kiem tra driver o [1]%C0%
exit /b 0

:CE_WHITE
set "ENVALERTED_NODEV="
echo.
echo   %CY%%BOLD%  ▲ Dien thoai dang dung o giao dien [superfastboot mau trang] ^(man hinh dau 3 dong chu trang^)%C0%
echo   %CGY%  Giao dien nay chi mo khoa duoc, khong flash phan vung duoc. Muon mo khoa hay chon [10].
echo   %CGY%  Neu cu ket o day khong vao duoc he thong: bam giu phim Nguon 15 giay tat han (khong can rut cap),
echo   %CGY%  sau do bat may binh thuong; khi may len hay vao Tuy chon nha phat trien bat [Mo khoa OEM].
echo.
exit /b 0

:CE_ORANGE
set "ENVALERTED_NODEV="
echo.
echo   %CG2%  ● Dien thoai dang o menu [fastboot mau cam]%C0% %CGY%(co the flash phan vung)%C0%
echo   %CGY%  Cai/go gia khoa BL dung [4] [5]; muon mo khoa hay ve giao dien trang dung [10].
if defined DD_DONE echo   %CR%%BOLD%  [!] Lan mo khoa truoc bi gian doan: Chay thang [5] de lam tiep (chay lai duoc, khong lam te hon)%C0%
echo.
exit /b 0

rem ---- Ca 3 noi deu khong thay thiet bi: 90%% la chua cai driver ----
rem ---- Ca 3 noi deu khong thay thiet bi: Kiem tra trang thai USB truoc, roi tuy truong hop dua ra ket luan ----

:NO_DEVICE_ALERT
rem Moi lan lam moi menu deu goi kiem tra, khi chua cam may khong phat canh bao lap lai: Cung trang thai chi bao 1 lan
if "!ENVALERTED_NODEV!"=="nodev" exit /b 0
set "ENVALERTED_NODEV=nodev"
call :ALARM
call :SAY "Canh bao! Khong phat hien thiet bi. Co the chua cai driver, vui long cai ngay file driver trong hop cong cu"
echo.
echo   %CR%%BOLD%  ▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲%C0%
echo   %CR%%BOLD%  ▲     C A N H   B A O  -  K H O N G   T H A Y   T H I E T   B I     ▲%C0%
echo   %CR%%BOLD%  ▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲▲%C0%
echo.
echo   %CY%  Chan doan: Ca adb devices va fastboot devices deu khong co thiet bi%C0%
echo   %CGY%  1^) Dien thoai da bat nguon chua: Man hinh den / treo logo = chua len nguon, giu Nguon 15 giay bat lai%C0%
echo   %CGY%  2^) Doi cap du lieu ^(mot so cap chi sac^), cam cong USB mat sau cay PC%C0%
echo   %CGY%  3^) Khi dien thoai o giao dien chu trang / chu cam thi adb khong thay la binh thuong, phai xem fastboot devices%C0%
echo   %CGY%  4^) Device Manager: Binh thuong phai hien Android ADB Interface hoac Android Bootloader Interface%C0%
echo   %CGY%     Co dau cham than vang = chua cai du driver, bam [D] de cai%C0%
echo.

:NDA_ACTIONS
echo   %CG2%%BOLD%  [D]  Cai driver 1 cham ngay   ←  Thu cai nay truoc%C0%
echo   %CGY%  [F]  Cai xong van khong nhan? Xem cach cai [driver fastboot] thu cong
echo   %CGY%  [R]  Kiem tra lai        [Enter]  Quay lai menu
echo.
set "DCH="
set /p "DCH=  Vui long chon: "
call :NORM_ANS DCH
if /i "!DCH!"=="D" goto DRV_INSTALL
if /i "!DCH!"=="F" goto DRV_FBHELP
if /i "!DCH!"=="R" goto MENU

:NDA_END
exit /b 0
rem ---- Huong dan cai driver fastboot thu cong (chi cai driver adb thi khong vao duoc fastboot) ----

:DRV_FBHELP
cls
call :TTL "Cach cai driver fastboot"
echo ==================================================
echo    Khong cai duoc driver fastboot thi lam sao
echo ==================================================
echo.
echo   %CW%Noi ro truoc: adb va fastboot la hai driver khac nhau%C0%
echo   %CGY%  May bat binh thuong -^> adb      (Android ADB Interface)
echo   %CGY%  Chu trang/chu cam   -^> fastboot (Android Bootloader Interface)
echo   %CGY%  Nhieu may tinh chi cai cai dau, den giao dien mo khoa la "khong nhan ra dien thoai"
echo.
echo   %CW%Cach cai thu cong ^(Win10 / Win11^)%C0%
echo   %CGY%  1) Dua dien thoai vao superfastboot trang hoac menu cam truoc, cam cap USB
echo   %CGY%  2) Chuot phai vao [Start] -^> Device Manager ^(Trinh quan ly thiet bi^)
echo   %CGY%  3) Tim [Android] hoac [Unknown device] co dau cham than mau vang
echo   %CGY%  4) Chuot phai vao no -^> Update driver -^> Browse my computer -^> Let me pick from a list
echo   %CGY%  5) Chon [Android Device] -^> [Android Bootloader Interface]
echo   %CGY%  6) Khong co muc nay thi chon [Have Disk], tro vao thu muc driver di kem cong cu nay
echo.
echo   %CY%  Cai xong trong Device Manager phai hien [Android Bootloader Interface] va khong co dau cham than%C0%
echo   %CY%  Luc nay fastboot devices moi liet ke duoc dien thoai%C0%
echo.
echo   %CGY%  Van khong duoc: Doi sang cong USB sau PC / doi cap du lieu / tat "Go loi USB (Cai dat bao mat)" tren may
echo.
pause
exit /b 0

:SAFE_BANNER
echo   %CR%%BOLD%  ▲ Giu nguyen hien truong: Khong rut cap · Khong khoi dong lai PC · Khong dung dien thoai · Khong tat cua so%C0%
exit /b 0

rem ====================================================
rem  Cong kiem tra driver: Bat buoc qua truoc khi vao [1]
rem    Tra ve 0 = Cho qua, 1 = Nguoi dung quay lai
rem ====================================================
:DRV_GATE
cls
call :TTL "Cong kiem tra driver"
echo ==================================================
echo   %CR%%BOLD%  ▲▲▲   TRUOC KHI FLASH · CONG KIEM TRA DRIVER   ▲▲▲%C0%
echo ==================================================
echo.
echo   %CR%%BOLD%  Bat buoc phai cai dat driver di kem trong bo cong cu%C0%
echo   %CR%%BOLD%  Bat buoc xac nhan trong Device Manager khong con dau cham than vang%C0%
echo   %CR%%BOLD%  Tuyet doi khong nham driver ADB mac dinh cua Windows la driver fastboot%C0%
echo.
echo   %CW%  Driver adb      Android ADB Interface         Dung khi dang mo nguon%C0%
echo   %CW%  Driver fastboot Android Bootloader Interface  Dung khi o man hinh chu trang/chu cam%C0%
echo   %CGY%  May tinh chi cai moi adb thi dien thoai vua vao fastboot se bien mat nhu chua cam cap%C0%
echo.
echo   %CGY%  Can cu kiem tra chi co 2 lenh: adb devices va fastboot devices%C0%
echo   %CGY%  Ca 2 lenh deu khong hien thiet bi = Driver chua cai chuan, hoac cap chi sac%C0%
echo.
echo   %CR%%BOLD%  [!BANG!] Vui long chuyen sang bo go Tieng Anh: Bo go khac bam 1 / 2 co the khong an%C0%
echo.
echo   %CW%  [1] Cai driver    [2] Da cai xong    [0] Quay lai%C0%
set "DG="
set /p "DG=  Lua chon: "
call :NORM_ANS DG
if "!DG!"=="1" goto DG_INSTALL
if "!DG!"=="2" goto DG_PASS
exit /b 1

:DG_INSTALL
call :DRV_INSTALL
echo.
set "DG2="
set /p "DG2=  Device Manager da het dau cham than vang? [1=Co / 0=Chua]: "
call :NORM_ANS DG2
if not "!DG2!"=="1" goto DRV_GATE

:DG_PASS
if not exist "%~dp0logs" md "%~dp0logs" >nul 2>&1
>"%~dp0logs\.drv_ok" echo 1
exit /b 0

:DRV_INSTALL
rem   Khi %1=auto khong cho bam phim, cai xong quay thang ve vong cho
set "DRVAUTO="
if /i "%~1"=="auto" set "DRVAUTO=1"
if not exist "!DRVEXE!" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong tim thay trinh cai dat driver, vui long kiem tra thu muc cong cu co du file khong
    echo    Duong dan ky vong: !DRVEXE!
    if not defined DRVAUTO pause
    exit /b 0
)
call :SAY "Dang khoi dong trinh cai driver, vui long bam Next trong cua so hien ra de hoan tat"
echo.
echo   %CG2%  Dang khoi dong trinh cai dat driver ...%C0%
if not defined DRVAUTO echo   %CGY%  Cai xong quay lai cua so nay, bam phim bat ky de kiem tra lai%C0%
start "" "!DRVEXE!"
if not defined DRVAUTO pause >nul
exit /b 0

rem ---- Phat am canh bao: Bat dong bo, khong chan, khong hien cua so ----
rem   Truoc day dung "an cua so chay PowerShell" de phat wav, Huorong/360 se bat thong bao
rem   [Phat hien chuong trinh thao tac nhay cam - Chay an PowerShell], nguoi dung nhin vao tuong bi virus.
rem   Nay doi sang cscript + WMPlayer.OCX phat truc tiep wav: Khong dung den PowerShell, cung khong tao cua so moi.
rem   Neu he thong khong co WMPlayer thi bo qua im lang (chi thieu 1 tieng chuong, khong anh huong quy trinh nao).

:ALARM
if defined NOVOICE exit /b 0
if not exist "!ALARMWAV!" exit /b 0
start "" /b cscript //nologo //B "!ALARMVBS!" "!ALARMWAV!" >nul 2>&1
exit /b 0
rem ---- Khi dang khoa BL, kiem tra xem da cai gia khoa chua: Doc block 4K cuoi cua efisp tim dau hieu SFB1 ----
rem   Can root; khong co root khong doan duoc thi giu nguyen "Da khoa", khong bao nham "Da gia khoa"

:DETECT_FAKELOCK
set "FAKELOCK="
if not defined HASSU exit /b 0
if not defined SER exit /b 0
set "EFDEV=!BIN!/ef_%RANDOM%%RANDOM%.bin"
set "EFHOST=!TMPEF!"
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !EFDEV!; touch !EFDEV!; chmod 666 !EFDEV!" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "%SU% -c 'dd if=!BLK!/efisp of=!EFDEV! bs=4096 skip=767 count=1 2>/dev/null'" >nul 2>&1
if exist "!EFHOST!" del "!EFHOST!" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! pull !EFDEV! "!EFHOST!" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !EFDEV!" >nul 2>&1
if exist "!EFHOST!" (
    findstr /c:"SFB1" "!EFHOST!" >nul 2>&1 && set "FAKELOCK=1"
    del "!EFHOST!" >nul 2>&1
)
exit /b 0

rem ---- Vong lap cho thiet bi adb san sang: %1=so lan thu toi da (moi lan cach nhau 1 giay) ----
rem   Phan tich truc tiep trang thai device cua `adb devices` (khop voi dau ra nguoi dung thay), on dinh hon get-state

:WAIT_DEV
set "ST="
for /l %%i in (1,1,%~1) do (
    if not defined ST for /f "tokens=2" %%b in ('%ADB% !ADBFLAGS! devices 2^>nul') do if "%%b"=="device" set "ST=device"
    if not defined ST call :NAP 1
)
exit /b 0

rem ---- Cho thiet bi adb trong thoi gian dai (dung cho che do vong lap, tu ket noi lai sau khi khoi dong lai): %1=so giay toi da ----

:WAIT_DEV_LONG
set "ST="
set "UNAUTHWARN="
set /a _wt=0

:WDL_LOOP
%ADB% !ADBFLAGS! start-server >nul 2>&1
for /f "tokens=2" %%b in ('%ADB% !ADBFLAGS! devices 2^>nul') do if "%%b"=="device" set "ST=device"
if defined ST (
    call :PICK_DEV
    if defined SER exit /b 0
    rem Co trang thai device nhung khong lay duoc so seri (cuc hiem), coi nhu chua san sang cho tiep
    set "ST="
)
if not defined UNAUTHWARN (
    for /f "tokens=2" %%b in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%b"=="unauthorized" set "UNAUTHWARN=1"
    if defined UNAUTHWARN echo    %CY%[Luu y] Thiet bi chua cap quyen, vui long bam "Cho phep Go loi USB" tren dien thoai%C0%
)
set /a _wt+=3
if !_wt! GEQ %~1 exit /b 0
call :NAP 3
goto WDL_LOOP

rem ====================================================
rem  [8] Lay quyen root (Che do vong lap: Chay den khi thanh cong) -- Tac gia dung test su

rem ====================================================

:GETROOT
cls
call :LOG "==== [8] Lay quyen root 1 cham ===="
call :SAY "Bat dau lay quyen root 1 cham"
echo ==================================================
echo    [8] Lay quyen root 1 cham  -- Tu dong chon phuong thuc theo he thong hien tai
echo ==================================================
call :GET_ROOTMODE
if /i "!ROOTMODE!"=="98260" echo    %CY%Cach lay quyen: 98260 (CVE-2026-98260)  Vao [15] co the chuyen sang 64560%C0%
if /i not "!ROOTMODE!"=="98260" echo    %CGY%Cach lay quyen: 64560 (chuyen thu cong)  Vao [15] co the chuyen lai 98260%C0%
rem Dung if 1 dong, khong dung khoi ( ): cau ben duoi co (Ctrl+C de thoat), dau ngoac dong se dong som khoi lenh
if /i "!ROOTMODE!"=="98260" echo    Moi lan 15~80 giay, that bai tu dong lam lai, toi da !T_R404_ROUNDS! vong
if /i "!ROOTMODE!"=="98260" echo    %CGY%Co root xong tu dong cai su daemon thuong tru, co hieu luc den lan khoi dong lai tiep theo%C0%
if /i not "!ROOTMODE!"=="98260" echo    Dien thoai khoi dong lai giua chung / den man hinh deu binh thuong, script se tu dong cho thiet bi
if /i not "!ROOTMODE!"=="98260" echo    ket noi lai va bat dau vong moi, cho den khi thanh cong.  ^(Ctrl+C de thoat^)
echo --------------------------------------------------
call :ROOT_LOOP
if errorlevel 1 (
    set "PMSG=Lay quyen chua hoan tat"
    call :SAY "Lay quyen chua hoan tat"
    echo.
    echo    %CY%[!BANG!] Lan nay chua thanh cong, khong tu dong quay ve menu chinh%C0%
    echo    %CGY%  Neu dien thoai van dang ket noi, bam phim bat ky de chay lai luon ^(se nhan dien lai phien ban va kernel^)%C0%
    call :CONFIRM_YN "Chay lai lay quyen root 1 cham ngay bay gio?"
    if not errorlevel 1 (
        set "R404_WHY="
        set "R404_ROUND=1"
        set "R404_MAX_ROUNDS=!T_R404_ROUNDS!"
        goto GETROOT
    )
    goto PM
)
rem Lay quyen chi lo cap su, khong cai Trinh quan ly KernelSU:
rem Trinh quan ly dung cho [12] flash kernelsu_patched_init_boot, lay quyen tam khong can.
rem Can Trinh quan ly vui long vao [15] chon 8.
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ---- Vong lap lay quyen (co the tai su dung boi [1][2][3]): Thanh cong 0, thieu script 1 ----

:ROOT_LOOP
if not exist "%~dp0bin\getroot.bat" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thieu getroot.bat
    exit /b 1
)
call :DETECT
if not "!ST!"=="device" (
echo    %CR%[!BANG!] Khong phat hien thiet bi da cap quyen, vui long ket noi dien thoai va cho phep Go loi USB%C0%
    exit /b 1
)
rem Tren may da co su dung duoc (KSU / Magisk / root tam lan truoc) thi dung luon,
rem khong chay payload, khong khoi dong lai may, khong day file su len may
if defined HASSU (
    set "SU=!SUPATH!"
    echo    %CG2%[OK] Thiet bi da co root: !SUPATH! ^(Nguon !SUFROM!^), khong can lay quyen%C0%
    echo    %CGY%  su daemon van dang chay, cu dung thang. Muon lay quyen lai hay khoi dong lai dien thoai ^(khoi dong lai la mat su^)%C0%
    exit /b 0
)
call :GUARD_SYS
if errorlevel 1 exit /b 1
rem Cach lay quyen: 98260 ho tro 306 / 307 / 308 / 310 / 404 / 405 / 406 / 407 / 408 / 409, ban khac tu lui ve 64560; 310/406/407/408/409 bat buoc 98260
call :GET_ROOTMODE
if "!VER!"=="310" (
    if /i not "!ROOTMODE!"=="98260" echo    %CY%[!BANG!] 310 chi ho tro 98260, lan nay bat buoc dung 98260%C0%
    goto ROOT_98260
)
if "!VER!"=="407" (
    if /i not "!ROOTMODE!"=="98260" echo    %CY%[!BANG!] 407 chi ho tro 98260, lan nay bat buoc dung 98260%C0%
    goto ROOT_98260
)
if "!VER!"=="408" (
    if /i not "!ROOTMODE!"=="98260" echo    %CY%[!BANG!] 408 chi ho tro 98260, lan nay bat buoc dung 98260%C0%
    goto ROOT_98260
)
if "!VER!"=="409" (
    if /i not "!ROOTMODE!"=="98260" echo    %CY%[!BANG!] 409 chi ho tro 98260, lan nay bat buoc dung 98260%C0%
    goto ROOT_98260
)
if "!VER!"=="406" (
    if /i not "!ROOTMODE!"=="98260" echo    %CY%[!BANG!] 406 chi ho tro 98260, lan nay bat buoc dung 98260%C0%
    goto ROOT_98260
)
if /i "!ROOTMODE!"=="98260" (
    if "!VER!"=="306" goto ROOT_98260
    if "!VER!"=="307" goto ROOT_98260
    if "!VER!"=="308" goto ROOT_98260
    if "!VER!"=="310" goto ROOT_98260
    if "!VER!"=="404" goto ROOT_98260
    if "!VER!"=="405" goto ROOT_98260
    if "!VER!"=="406" goto ROOT_98260
    if "!VER!"=="407" goto ROOT_98260
    if "!VER!"=="408" goto ROOT_98260
    if "!VER!"=="409" goto ROOT_98260
)
if "!VER!"=="404" (
    set "PAYLOAD=!PAYLOAD404!"
    set "R404_ROUND=1"
    set "R404_FRESHBOOT="
    goto :ROOT_404
)
if "!VER!"=="405" (
    set "PAYLOAD=!PAYLOAD405!"
    set "R404_ROUND=1"
    set "R404_FRESHBOOT="
    goto :ROOT_404
)
rem Di den day chi co the la 306 / 307 / 308: Kernel 3 ban nay giong nhau tung byte, dung chung elf_306.bin
set /a GR_ROUND=0

:GR_LOOP
set /a GR_ROUND+=1
echo.
echo %CC%== Vong thu !GR_ROUND!: Dang cho thiet bi (toi da !T_WAIT_BOOT! giay)...%C0%
call :WAIT_DEV_LONG !T_WAIT_BOOT!
if not "!ST!"=="device" (
    echo    Chua phat hien thiet bi da cap quyen, tiep tuc cho...
    goto GR_LOOP
)
echo    Thiet bi da ket noi: !SER!
echo %CC%== Bat dau lay quyen (nhat ky vong nay xem getroot_*.log)...%C0%
set "GR_NOPAUSE=1"
call "%~dp0bin\getroot.bat"
set "GRC=!errorlevel!"
set "GR_NOPAUSE="
if "!GRC!"=="0" goto GR_DONE
echo.
echo    %CR%[!BANG!] Vong thu !GR_ROUND! chua thanh cong (dien thoai co the dang khoi dong lai/den man hinh, la binh thuong)%C0%
echo    Tu dong bat dau vong moi sau 6 giay...
call :NAP 6
goto GR_LOOP

:GR_DONE
echo.
echo    [Thanh cong] Da lay duoc root (tong cong !GR_ROUND! vong).
exit /b 0

rem ====================================================
rem  Lay quyen 98260: CVE-2026-98260 (posix CPU timer UAF)
rem    Payload bin\p98260\ gom 5 file, day het len /tmp
rem    Tai sao la /tmp chu khong phai /data/local/tmp:
rem      Dong may nay /data/local/tmp khong ton tai va shell khong tao duoc, chi co /tmp ghi va chay duoc
rem    2 giai doan: selinux (Enforcing -^> Permissive) -^> cred (gia mao cred)
rem    Ky luat: Khong duoc kill tien trinh PARKED, thu hoi zombie se tac dong lan 2 vao node da giai phong -^> kernel panic
rem    Tra gia: Sau khi thanh cong khoi dong lai co the panic (cred gia bi huy luc tat may)
rem    Thuc te: exp/aioring/out + bo TUNE duoi day, 3/3 thanh cong, 3~5 phut
rem    Ho tro 306 / 307 / 308 / 310 / 404 / 405 / 406 / 407 / 408 / 409; 404/405 can kernel 0a1dc0413ec7;
rem    404~408 cung kernel dung chung timer_songyuan; 306/307/308 dung chung timer_athens307; 310 dung timer_songyuan310; athens 407 / songyuan 409 dung chung timer_songyuan409
rem ====================================================

:ROOT_98260
cls
set "P9826_EXE=timer_songyuan"
rem 3 ban 306/307/308 cung kernel, dung chung payload athens307; 310 khac kernel, dung payload rieng; 404~408 dung chung timer_songyuan
rem athens 407 va songyuan 409 cung kernel, dung chung timer_songyuan409
if "!VER!"=="306" set "P9826_EXE=timer_athens307"
if "!VER!"=="307" set "P9826_EXE=timer_athens307"
if "!VER!"=="308" set "P9826_EXE=timer_athens307"
if "!VER!"=="310" set "P9826_EXE=timer_songyuan310"
if "!VER!"=="408" set "P9826_EXE=timer_songyuan"
if /i "!DEV!"=="athens" if "!VER!"=="407" set "P9826_EXE=timer_songyuan409"
if "!VER!"=="409" set "P9826_EXE=timer_songyuan409"
call :LOG "==== [8] Lay quyen 1 cham (98260 !DEV!) ===="
call :SAY "Bat dau lay quyen 98260"
echo ==================================================
echo    [8] Lay quyen 1 cham  -- 98260 CVE-2026-98260
echo ==================================================
echo    Payload %CR%!P9826_EXE!%C0%   Gia mao danh tinh shell, root day du quyen
echo    Co root xong tu dong cai su daemon, dung duoc den truoc khi khoi dong lai giong 64560
echo    Cach chay That bai tu khoi dong lai chay tiep, den khi thanh cong hoac het !T_R404_ROUNDS! vong
echo --------------------------------------------------

rem Tinh toan ven payload: Giong 64560, kiem tra kich thuoc + hash truoc, thieu la tu choi luon
set "PAYLOAD=%~dp0bin\p98260\!P9826_EXE!"
call :CHK_PAYLOAD
if defined PAYERR (
    set "SCMSG=Payload !PAYLOAD! khong day du: !PAYERR!"
    call :SC_RED
    pause & exit /b 1
)
if defined PAYWARN echo    %CY%[Luu y] !PAYWARN!%C0%
echo    Payload !PAYLOAD!
echo ==================================================

call :P9826_GATE
if errorlevel 1 exit /b 1

rem ---- Buoc 1/6: Kiem tra trang thai kernel co sach khong ----
call :P9826_CLEAN
if errorlevel 1 exit /b 1

rem ---- Buoc 2/6: Day payload + su ----
call :P9826_PUSH
if errorlevel 1 exit /b 1

rem ---- Buoc 3/6: Tao script lenh ----
call :P9826_STAGEGEN

rem ---- Buoc 4/6: Kiem tra chi doc (khong ghi kernel) ----
call :P9826_PREFLIGHT
if errorlevel 1 exit /b 1

rem ---- Buoc 5/6: Khoi dong lai ve trang thai sach ----
call :P9826_FRESHBOOT
if errorlevel 1 exit /b 1

rem ---- Buoc 6/6: Bat dau lay quyen ----
rem   Cach khoi dong va logic cho giong het 64560:
rem     1) Chay ngam/chuyen huong/bien moi truong viet het trong b2.sh phia thiet bi, may tinh chi gui 1 lenh khong dau ngoac
rem     2) May tinh chi doc duoi log dinh ky, khong bao gio treo cua so chinh
rem     3) Moc boot_id phan biet "dut cap" va "dien thoai khoi dong lai", kem kiem tra treo
echo.
echo %CC%== Buoc 6/6: Bat dau lay quyen, du kien 15~80 giay moi vong ...%C0%
echo    %CR%%BOLD%  ▲ Trong qua trinh nay dien thoai se nong len, co the giat nhe tam thoi, la binh thuong%C0%
echo    %CR%%BOLD%  ▲ Khong rut cap, khong dong cua so, khong nhan Ctrl+C%C0%
echo    %CG2%%BOLD%  ▲ Sau khi ha canh se tu dong cai su, cuoi cung se xac minh su -c id%C0%
echo.
set "RUNLOG=!LOGDIR!\p98260_!TS!.log"
call :SAY "Bat dau lay quyen, moi vong muoi lam den tam muoi giay"
set /a PR=0

:P9826_ROUND
set /a PR+=1
echo.
echo    %CR%%BOLD%  ** Bat dau vong !PR!/!T_R404_ROUNDS!%C0%
rem Moi vong day lai stage.sh va b2.sh, tranh vong truoc thoat bat thuong lam hong file
%ADB% !ADBFLAGS! -s !SER! push "!PSTG!" "/data/local/tmp/p98260/stage.sh" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "cd /data/local/tmp/p98260 && tr -d '\r' < stage.sh > s2 && mv s2 stage.sh && chmod 755 stage.sh" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! push "%~dp0bin\p98260\b2.sh" "/data/local/tmp/p98260/b2.sh" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "cd /data/local/tmp/p98260 && tr -d '\r' < b2.sh > b3 && mv b3 b2.sh && chmod 755 b2.sh" >nul 2>&1
set "RLOG=/data/local/tmp/p98260/run.log"
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !RLOG! 2>/dev/null" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "sh /data/local/tmp/p98260/b2.sh /data/local/tmp/p98260 !RLOG!" > "!RUNLOG!.start" 2>&1
findstr /c:"STARTED" "!RUNLOG!.start" >nul 2>&1
if errorlevel 1 (
    echo    %CR%[!BANG!] Lenh khoi dong chay khong thanh cong, phan hoi goc:%C0%
    type "!RUNLOG!.start"
    set "P9826_WHY=Lenh khoi dong chay khong thanh cong (phia b2.sh hoac adb)"
    goto P9826_ROUND_FAIL
)
echo    %CG2%[OK] Da khoi dong, dang chay ngam tren thiet bi%C0%

rem ---- Ghi lai moc ID khoi dong: Phia sau dung no phan biet "dut cap" va "dien thoai khoi dong lai" ----
rem   boot_id chi thay doi khi khoi dong lai, rut cap cam lai khong doi, day la tieu chi dang tin cay duy nhat.
set "BOOT0="
for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell cat /proc/sys/kernel/random/boot_id 2^>nul') do set "BOOT0=%%b"
set "WAITN=0" & set "WSHOW=0" & set "STALLN=0" & set "LASTDSZ=" & set "OFFLN=0" & set "REBOOTED="
:P9826_POLL
call :NAP !T_R404_POLL!
set /a WAITN+=15
rem Kich thuoc log thuc te tren thiet bi. Cuc bo chi keo 8K cuoi, nen file cuc bo den 8K la khong doi nua,
rem lay kich thuoc cuc bo lam tien do se dung mai o con so 8267 / 8289, khong biet co dang chay hay khong.
set "DSZ="
for /f "tokens=1" %%s in ('%ADB% !ADBFLAGS! -s !SER! shell "wc -c < !RLOG! 2>/dev/null" 2^>nul') do set "DSZ=%%s"
if defined DSZ set "DSZ=!DSZ: =!"
rem ---- Ba loai gian doan phai tach rieng de xem ----
rem   Dut cap           : adb khong thay thiet bi, nhung payload tren dien thoai van dang chay, cam lai log se tiep tuc tang
rem   May khoi dong lai : Sau khi thiet bi quay lai boot_id thay doi, log khong tang nua (tien trinh da chet)
rem   Da hoan thanh     : Trong log co CMD_SCRIPT_DONE, may dong duoi dang kiem tra
rem   Vi vay khong the dung "mat thiet bi" lam tieu chi khoi dong lai, phai so sanh boot_id.
set "DEVP="
for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%b"=="device" set "DEVP=1"
if not defined DEVP (
    set /a OFFLN+=1
    if !WAITN! GEQ !T_R404_MAX! (
        echo    Mat ket noi cap qua !T_R404_MAX! giay, bo qua vong nay
        set "P9826_WHY=Cap du lieu ngat ket noi qua lau, vong nay bi ngat (cam lai roi chay lai)"
        goto P9826_ROUND_FAIL
    )
    goto P9826_POLL_SHOW
)
if !OFFLN! GTR 0 (
    set "BOOTN="
    for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell cat /proc/sys/kernel/random/boot_id 2^>nul') do set "BOOTN=%%b"
    if defined BOOT0 if defined BOOTN if not "!BOOTN!"=="!BOOT0!" set "REBOOTED=1"
    if not defined REBOOTED echo    %CG2%[OK] Da cam lai cap, dien thoai khong khoi dong lai, payload van dang chay%C0%
    set "OFFLN=0"
)
if defined REBOOTED goto P9826_REBOOTED
%ADB% !ADBFLAGS! -s !SER! shell "tail -c 8192 !RLOG! 2>/dev/null" > "!RUNLOG!.tmp" 2>nul
if exist "!RUNLOG!.tmp" move /y "!RUNLOG!.tmp" "!RUNLOG!" >nul 2>&1
findstr /c:"CMD_SCRIPT_DONE" "!RUNLOG!" >nul 2>&1
if not errorlevel 1 goto P9826_RUN_END
findstr /c:"HOLD_BOUNDED" "!RUNLOG!" >nul 2>&1
if not errorlevel 1 goto P9826_RUN_END
if !WAITN! GEQ !T_R404_MAX! goto P9826_RUN_END
rem Phan dinh treo: Chay du 2 phut truoc roi xem, sau do log tren thiet bi lien tuc 6 lan [90 giay] khong tang 1 byte nao
rem moi tinh la payload da chet [moi lan thu thuong 10-20 giay co 1 dong xuat ra, 90 giay im re chac chan bat thuong]
if !WAITN! LSS 120 goto P9826_POLL_SHOW
if not defined DSZ goto P9826_POLL_SHOW
if "!DSZ!"=="!LASTDSZ!" (set /a STALLN+=1) else (set /a STALLN=0)
set "LASTDSZ=!DSZ!"
if !STALLN! GEQ !T_R404_STALL! goto P9826_STALL
:P9826_POLL_SHOW
set /a WSHOW+=1
if !WSHOW! LSS 1 goto P9826_POLL
set "WSHOW=0"
set "KB=0"
for %%s in ("!RUNLOG!") do set "KB=%%~zs"
if defined DSZ (echo    ... Da chay !WAITN! giay, log tren may !DSZ! byte, duoi cuc bo !KB! byte) else (echo    ... Da chay !WAITN! giay, dien thoai ngoai tuyen ^(tuot cap / dang khoi dong lai^), cam lai se tu dong tiep tuc)
goto P9826_POLL

rem ---- Nhan dien tu log payload xem ket o cua nao: chi dien khi P9826_WHY rong, khong ghi de ket luan truoc ----
rem   Tai sao tach rieng 1 thu tuc: Phat hien treo (khi dang chay) va tong hop loi (khi chay xong) dung cung bo ten cua,
rem   truoc day 2 ben chep rieng 1 ban, them 1 cua phai sua 2 noi, thuong bi sot

:GATE_WHY
if defined P9826_WHY exit /b 0
if not exist "!RUNLOG!" exit /b 0
set "RLTXT=!RUNLOG!"
call :GATE_CHK "BOOTID_WRITE_MISS"        "Giai doan 1 thu 40 lan deu khong ghi vao duoc (hau het do vong truoc chua khoi dong lai, trang thai kernel ban)"
call :GATE_CHK "STAGE0_RESTORE_GATE_FAIL" "Trang thai ton dong cua kernel chua phuc hoi (vong truoc chua khoi dong lai)"
call :GATE_CHK "TARGET_PROFILE_GATE_FAIL" "Dong may/ dau van tay kernel khong khop (hang so trong payload khong khop voi may nay)"
call :GATE_CHK "TARGET_CPU_GATE_FAIL"     "So luong CPU khong khop (TARGET_CPU_GATE_FAIL)"
call :GATE_CHK "MISC_BRIDGE_RW_FAIL"      "Kiem tra doc ghi cau noi khong dat (bo cuc bo nho vong nay khong dung)"
call :GATE_CHK "MISC_BRIDGE_MISS"         "Giai doan cau noi khong trung (da dung het 40 lan)"
call :GATE_CHK "PIPE_RECLAIM_FAIL"        "Vat mang duong ong khong chiem duoc trang muc tieu"
call :GATE_CHK "PIPE_CACHE_GATE"          "Bo nho dem vat mang duong ong khong khop"
call :GATE_CHK "PHYS_LAYOUT_FAIL"         "Bo cuc bo nho khong khop (PHYS_LAYOUT_FAIL)"
call :GATE_CHK "UHID_GATE_FAIL"           "UHID khong kha dung (UHID_GATE_FAIL)"
call :GATE_CHK "STAGE8_ENV_GATE_FAIL"     "Kiem tra moi truong khong dat (STAGE8_ENV_GATE_FAIL)"
call :GATE_CHK "STAGE8_"                  "Giai doan ket thuc (buoc cuoi lay quyen) khong dat"
if defined P9826_WHY exit /b 0
findstr /c:"ENTRY_GATE" "!RLTXT!" >nul 2>&1
if errorlevel 1 set "P9826_WHY=Payload hoan toan chua khoi dong (trong log ngay ca ENTRY_GATE cung khong co)"
if not defined P9826_WHY set "P9826_WHY=Payload thoat giua chung hoac bi he thong diet, khong phai khong chiem duoc (cung chua di den cua nao da biet, xem cuoi log)"
exit /b 0

:GATE_CHK
rem   %1=chuoi cua trong log   %2=giai thich cho nguoi xem
if defined P9826_WHY exit /b 0
findstr /c:"%~1" "!RLTXT!" >nul 2>&1
if not errorlevel 1 set "P9826_WHY=%~2"
exit /b 0

:P9826_REBOOTED
echo.
echo    %CR%[!BANG!] Dien thoai da khoi dong lai ^(ma boot da doi^): Payload lam sap kernel, khong phai ket thuc binh thuong%C0%
echo    %CGY%      Log tren thiet bi truoc khi ngat la !DSZ! byte, duoi day la 30 dong cuoi:%C0%
%ADB% !ADBFLAGS! -s !SER! shell "tail -n 30 !RLOG! 2>/dev/null"
%ADB% !ADBFLAGS! -s !SER! shell "cat !RLOG! 2>/dev/null" > "!RUNLOG!" 2>nul
set "P9826_WHY="
call :GATE_WHY
if not defined P9826_WHY set "P9826_WHY=Payload lam sap kernel (truoc khi khoi dong lai khong dung o cua nao da biet, xem vai dong cuoi)"
echo    %CGY%  Phan dinh: !P9826_WHY!%C0%
goto P9826_ROUND_FAIL

:P9826_STALL
echo.
echo    %CR%[!BANG!] Dau ra payload bi ngung tre: Log tren thiet bi !STALLN! lan truy van lien tiep ^(khoang 90 giay^) khong tang, dung o !DSZ! byte%C0%
rem Log cuc bo chi co 8K duoi, tien do thuc su xem wc -c tren thiet bi; ngung tre tuc la tien trinh da mat, khong phai khong chiem duoc
set "P9826_WHY="
call :GATE_WHY
echo    %CGY%  Phan dinh: !P9826_WHY!
%ADB% !ADBFLAGS! -s !SER! shell "pkill -9 -f x_!R404_TAG! 2>/dev/null" >nul 2>&1
goto P9826_ROUND_FAIL

:P9826_RUN_END
echo.
echo %CC%== Xac minh root va su daemon ...%C0%
findstr /c:"uid=0(root)" "!RUNLOG!" >nul 2>&1
if errorlevel 1 (
    echo    %CR%[!BANG!] Trong log khong co uid=0%C0%
    set "P9826_WHY=Payload chay xong nhung khong lay duoc root"
    goto P9826_ROUND_FAIL
)
set "SUOK="
for /f "delims=" %%s in ('%ADB% !ADBFLAGS! -s !SER! shell "/data/local/tmp/su -c id" 2^>nul') do echo(%%s|findstr /c:"uid=0" >nul 2>&1 && set "SUOK=1"
if not defined SUOK (
    echo    %CR%[!BANG!] Da co root nhung su daemon khong chay len%C0%
    set "P9826_WHY=su daemon khong chay len (script stage chua chay het / setsid khong kha dung)"
    goto P9826_ROUND_FAIL
)
goto P9826_OK


:P9826_ROUND_FAIL
echo    %CR%[!BANG!] Vong !PR! khong thanh cong%C0%
if defined P9826_WHY echo    %CGY%  Nguyen nhan: !P9826_WHY!%C0%
set "P9826_WHY="
if !PR! GEQ !T_R404_ROUNDS! goto P9826_GIVE_UP
echo    Tu dong khoi dong lai ve trang thai sach de thu vong moi ...
%ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
call :R404_WAIT_BACK
if errorlevel 1 goto P9826_NODEV
call :DETECT
if not "!ST!"=="device" goto P9826_NODEV
call :WAIT_BOOT
call :QUIET_DEV
goto P9826_ROUND

:P9826_OK
echo.
echo    %CG2%%BOLD%  [OK] Lay quyen 98260 thanh cong, vong !PR!%C0%
set "HASSU=1"
set "SUPATH=/data/local/tmp/su"
set "SUFROM=Tam thoi"
echo    su -c id :
%ADB% !ADBFLAGS! -s !SER! shell "!SUPATH! -c id"
echo    Tien trinh su / socket:
%ADB% !ADBFLAGS! -s !SER! shell "ps -A -o PID,NAME | grep -w su | head -3; ls -l /data/local/temp_su.sock 2>&1" 2>&1
echo.
echo    %CGY%Giong 64560: su daemon thuong tru den truoc khi khoi dong lai, khoi dong lai phai lay quyen lai%C0%
set "OKMSG=Lay quyen 98260 thanh cong (da cai su daemon)" & call :OK
rem Nhu tren: Lay quyen khong dung den Trinh quan ly KernelSU
exit /b 0

:P9826_GIVE_UP
echo.
echo    %CR%%BOLD%  ▲ Chay lien tiep !T_R404_ROUNDS! vong deu khong thanh cong%C0%
echo    %CGY%  Day khong con la van de may rui nua: Hay gui nguyen thu muc logs ra de kiem tra%C0%
call :LOG "98260 chay lien tiep !T_R404_ROUNDS! vong deu khong thanh cong"
call :OEM_HINT
exit /b 1

:P9826_NODEV
echo.
echo    %CR%[!BANG!] Dien thoai khong ket noi lai, kiem tra cap du lieu / co bi treo khoi dong khong%C0%
exit /b 1

rem ---- Buoc 1: Kiem tra trang thai kernel co sach khong (tieu chi giong het 64560) ----
rem   SELinux dung o Permissive = vong truoc chua chay xong phan ket
rem   posix_timers doi tuong hoat dong > 400 = co ro ri (khoi dong sach la 256)
rem   Ca 2 truong hop deu tu dong khoi dong lai ve trang thai sach, buoc nay khong hoi

:P9826_CLEAN
echo.
echo %CC%== Buoc 1/6: Kiem tra trang thai kernel co sach khong ...%C0%
set "ENF0="
for /f "delims=" %%e in ('%ADB% !ADBFLAGS! -s !SER! shell getenforce 2^>nul') do set "ENF0=%%e"
set "PT="
for /f "tokens=2" %%a in ('%ADB% !ADBFLAGS! -s !SER! shell "grep posix_timers /proc/slabinfo" 2^>nul') do set "PT=%%a"
echo    SELinux hien tai !ENF0!
if defined PT echo    Doi tuong posix_timers dang hoat dong !PT! ^(khoi dong sach la 256^)
set "PDIRTY=" & set "P9826_CLEANCHK="
if /i "!ENF0!"=="Permissive" set "PDIRTY=1"
if defined PT if !PT! GTR 400 set "PDIRTY=1"
if not defined PDIRTY goto P9826_CLEAN_OK
echo    %CY%[!BANG!] Kernel khong sach: SELinux dang o Permissive, hoac posix_timers bi ro ri%C0%
echo    %CGY%      Mang trang thai nay chay thi ty le thanh cong se giam, tu dong khoi dong lai ve trang thai sach (buoc nay khong hoi)%C0%
%ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
echo    Da gui lenh khoi dong lai, dang cho thiet bi quay lai ...
call :R404_WAIT_BACK
if errorlevel 1 (
    echo    %CR%[!BANG!] Dien thoai mai khong ket noi lai, kiem tra cap du lieu%C0%
    exit /b 1
)
call :DETECT
if not "!ST!"=="device" (
    echo    %CR%[!BANG!] Sau khi khoi dong lai khong nhan ra thiet bi%C0%
    exit /b 1
)
set "P9826_FRESH=1"
set "ENF1="
for /f "delims=" %%e in ('%ADB% !ADBFLAGS! -s !SER! shell getenforce 2^>nul') do set "ENF1=%%e"
echo    SELinux sau khi khoi dong lai !ENF1!
:P9826_CLEAN_OK
rem Chi can doc duoc 1 trong 2 tin hieu la coi nhu "da xac minh sach", buoc 5 khong can khoi dong lai nua
if defined ENF0 set "P9826_CLEANCHK=1"
if defined PT set "P9826_CLEANCHK=1"
exit /b 0

rem ---- Buoc 3: Tao script root chay sau khi ha canh ----
rem   Giong bo 64560: xoa su cu truoc, roi chep su moi vao /data/local/tmp/su,
rem   chmod, setsid chay daemon, cuoi cung tu kiem tra su -c id.
rem   lenh echo cua cmd ghi ra CRLF, dua thang cho sh se khien cp tao ten file dinh CR,
rem   nen day len truoc roi dung tr tren dien thoai bo CR.

:P9826_STAGEGEN
echo %CC%== Buoc 3/6: Tao script lenh (tu dong chay sau khi ha canh)...%C0%
set "PSTG=!TMPD!\_p98260_stage.sh"
> "!PSTG!" echo echo CMD_SCRIPT_START
>>"!PSTG!" echo pkill -x su 2^>/dev/null
>>"!PSTG!" echo rm -f /data/local/temp_su.sock
>>"!PSTG!" echo rm -f /data/local/tmp/su
>>"!PSTG!" echo cp /data/local/tmp/p98260/su_new /data/local/tmp/su
>>"!PSTG!" echo chmod 755 /data/local/tmp/su
>>"!PSTG!" echo ^(setsid /data/local/tmp/su --daemon ^</dev/null ^>/dev/null 2^>^&1 ^|^| /data/local/tmp/su --daemon ^</dev/null ^>/dev/null 2^>^&1^) ^&
>>"!PSTG!" echo sleep 2
>>"!PSTG!" echo /data/local/tmp/su -c id
>>"!PSTG!" echo id
>>"!PSTG!" echo echo CMD_SCRIPT_DONE
if not exist "!PSTG!" (
    echo    %CR%[!BANG!] Khong tao duoc script lenh%C0%
    exit /b 1
)
echo    Da tao !PSTG!
exit /b 0

rem ---- Buoc 4: Kiem tra chi doc (che do ids cua payload, chi doc khong ghi kernel) ----

:P9826_PREFLIGHT
echo.
echo %CC%== Buoc 4/6: Kiem tra chi doc, khong ghi kernel ...%C0%
set "PFLOG=!LOGDIR!\pf98260_!TS!.log"
%ADB% !ADBFLAGS! -s !SER! shell "cd /data/local/tmp/p98260 && ./timer_songyuan ids 2>&1" > "!PFLOG!" 2>&1
findstr /c:"[ids]" "!PFLOG!" >nul 2>&1
if errorlevel 1 (
    set "SCMSG=Kiem tra khong dat (chi tiet xem !PFLOG!)"
    call :SC_RED
    echo    %CGY%  Nguyen nhan thuong gap: shell khong phai uid=2000 / co phuong an root khac ton dong / kernel khong khop%C0%
    exit /b 1
)
set "OKMSG=Kiem tra dat (kernel_writes=0)"
call :OK
exit /b 0

rem ---- Buoc 5: Khoi dong lai ve trang thai sach ----
rem   Khong bo buoc nay duoc: vong truoc thoat bat thuong de lai trang thai ton dong trong kernel, khong khoi dong lai se chay uong cong

:P9826_FRESHBOOT
echo.
echo %CC%== Buoc 5/6: Xac nhan trang thai khoi dong sach ...%C0%
if defined P9826_FRESH (
    echo    %CGY%  Buoc 1 vua khoi dong lai xong, da la khoi dong sach, bo qua o day%C0%
    set "P9826_FRESH="
    exit /b 0
)
if defined P9826_CLEANCHK (
    echo    %CG2%[OK] Buoc 1 da xac nhan kernel sach ^(SELinux !ENF0! / posix_timers !PT!^), khong can khoi dong lai nua%C0%
    echo    %CGY%  Khoi dong lai mot lan mat hon mot phut, trang thai von da sach thi khong can thiet%C0%
    exit /b 0
)
echo    %CY%[!BANG!] Buoc 1 khong doc duoc trang thai kernel, khong xac nhan duoc sach, bat buoc khoi dong lai 1 lan%C0%
%ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
echo    Da gui lenh khoi dong lai, dang cho thiet bi quay lai ...
call :R404_WAIT_BACK
if errorlevel 1 exit /b 1
call :DETECT
if not "!ST!"=="device" exit /b 1
set "OKMSG=Thiet bi da quay lai !SER! (da khoi dong lai ve trang thai sach)"
call :OK
call :WAIT_BOOT
exit /b 0

rem ---- Nguong chan: Phien ban / Kernel / Payload ca 3 phai khop ----

:P9826_GATE
set "P98=%~dp0bin\p98260"
if not exist "!P98!\!P9826_EXE!" (
    echo    %CR%[!BANG!] Thieu bin\p98260\!P9826_EXE!, thu muc cong cu khong day du%C0%
    exit /b 1
)
if not exist "!SU_SRC!" (
    echo    %CR%[!BANG!] Thieu bin\su, khong cai duoc su daemon%C0%
    exit /b 1
)
if not "!ST!"=="device" (
    echo    %CR%[!BANG!] Khong phat hien thiet bi da cap quyen%C0%
    exit /b 1
)
if not "!VER!"=="306" if not "!VER!"=="307" if not "!VER!"=="308" if not "!VER!"=="310" if not "!VER!"=="404" if not "!VER!"=="405" if not "!VER!"=="406" if not "!VER!"=="407" if not "!VER!"=="408" if not "!VER!"=="409" (
    echo    %CR%[!BANG!] 98260 chi ho tro 306 / 307 / 308 / 310 / 404 / 405 / 406 / 407 / 408 / 409, hien tai !VER!%C0%
    exit /b 1
)
set "KREL="
for /f "delims=" %%k in ('%ADB% !ADBFLAGS! -s !SER! shell uname -r 2^>nul') do set "KREL=%%k"
echo    Dong may !DEV! !DEVDISP!   Phien ban !VER!   Kernel !KREL!
if /i "!P9826_EXE!"=="timer_songyuan409" (
    echo    %CGY%  athens 407 / songyuan 409 dung payload rieng timer_songyuan409, chuoi kernel chua dang ky, bo qua kiem tra%C0%
) else if "!VER!"=="310" (
    echo    %CGY%  310 dung payload rieng timer_songyuan310, chuoi kernel chua dang ky, bo qua kiem tra%C0%
) else if /i "!P9826_EXE!"=="timer_athens307" (
    echo    %CGY%  306/307/308 cung kernel, dung payload rieng athens307, chuoi kernel chua dang ky, bo qua kiem tra%C0%
) else if "!VER!"=="406" (
    echo    %CGY%  406 cung kernel voi 405, payload dung chung, chuoi kernel chua dang ky, bo qua kiem tra%C0%
) else if "!VER!"=="407" (
    echo    %CGY%  407 cung kernel voi 405, payload dung chung, chuoi kernel chua dang ky, bo qua kiem tra%C0%
) else if "!VER!"=="408" (
    echo    %CGY%  408 dung payload chung timer_songyuan, chuoi kernel chua dang ky, bo qua kiem tra%C0%
) else (
    echo(!KREL!|findstr /c:"0a1dc0413ec7" >nul 2>&1
    if errorlevel 1 (
        echo    %CR%[!BANG!] Kernel khong phai 0a1dc0413ec7, hang so payload khong khop, khong the chay%C0%
        echo    %CGY%Doi lai ve 64560: vao [15] chon 6%C0%
        exit /b 1
    )
)
exit /b 0

rem ---- Buoc 2: Day payload + su vao /data/local/tmp/p98260 ----

:P9826_PUSH
set "P98=%~dp0bin\p98260"
echo %CC%== Buoc 2/6: Day payload + su ...%C0%
%ADB% !ADBFLAGS! -s !SER! shell "mkdir -p /data/local/tmp/p98260" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! push "!P98!\!P9826_EXE!" "/data/local/tmp/p98260/timer_songyuan" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! push "!SU_SRC!" "/data/local/tmp/p98260/su_new" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "cd /data/local/tmp/p98260 && chmod 755 timer_songyuan su_new" >nul 2>&1
set "PMISS="
for %%f in (timer_songyuan su_new) do (
    %ADB% !ADBFLAGS! -s !SER! shell "test -x /data/local/tmp/p98260/%%f && echo POK" > "!TMPD!\_p9.txt" 2>&1
    findstr /c:"POK" "!TMPD!\_p9.txt" >nul 2>&1 || set "PMISS=1"
)
if defined PMISS (
    echo    %CR%[!BANG!] Day payload khong day du, kiem tra cap du lieu / bo nho dien thoai%C0%
    exit /b 1
)
set "OKMSG=Payload va su da san sang"
call :OK
exit /b 0

rem ====================================================
rem  Lay quyen 404: CVE-2026-64560 (posix CPU timer UAF)
rem    Payload bin\elf_404.bin   su bin\su
rem    Ket qua: uid=0 + tien trinh su daemon (co hieu luc den truoc khi khoi dong lai), giong ket qua cua 306
rem    Cach lam: Sau khi ha canh payload se mo mot root shell, truyen script lenh cho no chay ->
rem              cp su / chmod / su --daemon -> sau khi payload thoat thi su van con
rem    Dat ten: Theo thoi quen cua 306 -- dat phang trong /data/local/tmp, hau to TAG ngau nhien
rem    Ngan sach: CVE64560_ATTEMPTS=40 (khop voi ban on dinh; profile goc mac dinh 48)

rem ====================================================

:ROOT_404
cls
cd /d "%~dp0bin" 2>nul
if not exist "adb.exe" pushd "%~dp0bin" 2>nul
call :TTL "Lay quyen 1 cham"
if not exist "%~dp0bin\adb.exe" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong tim thay adb.exe: Thu muc cong cu khong day du
    echo    Duong dan mong doi "%~dp0bin\adb.exe"
    pause & exit /b 1
)
call :LOG "==== [8] Lay quyen root 1 cham ===="
echo ==================================================
echo    [8] Lay quyen 1 cham
echo ==================================================
echo    Lo hong CVE-2026-64560   posix CPU timer UAF
echo    Ket qua uid=0 + cai xong su daemon ^(co hieu luc den khi khoi dong lai^)
echo    Ngan sach 40 lan thu, thuc te 14 vong thanh cong 13 lan, trung vi 5.5 phut
if not defined R404_MAX_ROUNDS set "R404_MAX_ROUNDS=!T_R404_ROUNDS!"
if not defined R404_ROUND set "R404_ROUND=1"
echo    Cach chay That bai tu dong khoi dong lai chay tiep, den khi thanh cong hoac het !R404_MAX_ROUNDS! vong
echo    Payload !PAYLOAD!
echo --------------------------------------------------
call :CHK_PAYLOAD
if defined PAYERR (
    set "SCMSG=Payload !PAYLOAD! khong day du: !PAYERR!"
    call :SC_RED
    pause & exit /b 1
)
if defined PAYWARN echo    %CY%[Luu y] !PAYWARN!%C0%
if not exist "!SU_SRC!" (
    set "SCMSG=Thieu file su bin\su, hop cong cu khong day du"
    call :SC_RED
    pause & exit /b 1
)
call :DETECT
if not "!ST!"=="device" (
    echo    %CY%[Dang cho] Chua phat hien thiet bi, tiep tuc cho !T_WAIT_ADB! giay ^(cam chac cap / bat sang man hinh / bam Cho phep^)%C0%
    call :WAIT_DEV_LONG !T_WAIT_ADB!
)
if not "!ST!"=="device" (
    set "WMSG=Khong tim thay thiet bi adb (adb devices khong co thiet bi nao)"
    call :WARN
    echo    Dau ra thuc te:
    %ADB% !ADBFLAGS! devices
    echo    Kiem tra: Day cap co phai chi sac / dien thoai da bat Go loi USB chua / da bam Cho phep chua
    call :NO_DEVICE_ALERT
    exit /b 1
)
rem Dien thoai moi cam trong luc cho: luc DETECT o tren chua co may, VER van la "-", nhan dien lai 1 lan
if "!VER!"=="-" call :DETECT
set "KREL="
for /f "delims=" %%k in ('%ADB% !ADBFLAGS! -s !SER! shell uname -r 2^>nul') do set "KREL=%%k"
echo    Kernel hien tai !KREL!
if "!VER!"=="404" set "WANT_KERNEL=!WANT_KERNEL404!"
if "!VER!"=="405" set "WANT_KERNEL=!WANT_KERNEL405!"
if not defined WANT_KERNEL (
    echo    %CGY%      Kernel mong doi cua phien ban !VER! chua duoc dang ky, bo qua kiem tra kernel%C0%
) else if not "!KREL!"=="!WANT_KERNEL!" (
    echo    %CY%[!BANG!] Kernel khong khop voi payload%C0%
    echo    %CGY%      Mong doi !WANT_KERNEL!
    echo    %CGY%      Hang so trong payload duoc tinh theo kernel do, doi kernel se ghi sai dia chi
    call :CONFIRM_YN "Kernel khong khop, van muon tiep tuc chu [tu chiu rui ro]"
    if errorlevel 1 exit /b 1
)
rem Theo thoi quen dat ten cua 306: Dat phang /data/local/tmp + TAG ngau nhien, dung xong xoa ngay
set "R404_TAG=%RANDOM%%RANDOM%"
set "R404_EXE=!BIN!/x_!R404_TAG!"
set "R404_SU=!BIN!/su_!R404_TAG!"
set "R404_SH=!BIN!/c_!R404_TAG!.sh"
set "R404_CRLF=!BIN!/c_!R404_TAG!.crlf"
echo.
:R404_ROUND_BODY
set "R404_HARD="
rem Moi vong doi mot ten ngau nhien moi: Neu vong truoc de lai file trung ten va bi tien trinh root chiem voi quyen 0600,
rem push se bao "remote couldn't create file: Permission denied", doi ten se tranh duoc ngay
set "R404_TAG=%RANDOM%%RANDOM%"
set "R404_EXE=!BIN!/x_!R404_TAG!"
set "R404_SU=!BIN!/su_!R404_TAG!"
set "R404_SH=!BIN!/c_!R404_TAG!.sh"
set "R404_CRLF=!BIN!/c_!R404_TAG!.crlf"
echo.
echo    %CR%%BOLD%  ** Bat dau vong !R404_ROUND!/!R404_MAX_ROUNDS!%C0%
echo %CC%== Buoc 1/6: Kiem tra trang thai kernel co sach khong ...%C0%
set "ENF0="
for /f "delims=" %%e in ('%ADB% !ADBFLAGS! -s !SER! shell getenforce 2^>nul') do set "ENF0=%%e"
set "PT="
for /f "tokens=2" %%a in ('%ADB% !ADBFLAGS! -s !SER! shell "grep posix_timers /proc/slabinfo" 2^>nul') do set "PT=%%a"
echo    SELinux hien tai !ENF0!
if defined PT echo    Doi tuong posix_timers dang hoat dong !PT! ^(khoi dong sach la 256^)
set "DIRTY="
if /i "!ENF0!"=="Permissive" set "DIRTY=1"
if defined PT if !PT! GTR 400 set "DIRTY=1"
if not defined DIRTY goto R404_CLEAN_OK
echo    %CY%[!BANG!] Kernel khong sach: SELinux dang o Permissive, hoac posix_timers bi ro ri%C0%
echo    %CGY%      Ca hai deu cho thay vong truoc chua don dep xong ^(bi ngat giua chung / that bai chua khoi dong lai^)
echo    %CGY%      Mang trang thai nay chay thi giai doan 1 se khong trung lan nao, chay het 40 lan cung uong cong
echo    %CGY%      Tu dong khoi dong lai ve trang thai sach ^(buoc nay khong hoi^)
%ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
echo    Da gui lenh khoi dong lai, dang cho thiet bi quay lai ...
call :R404_WAIT_BACK
if errorlevel 1 goto R404_NODEV
call :DETECT
call :WAIT_BOOT
set "R404_FRESHBOOT=1"
:R404_CLEAN_OK
rem Giam nhieu: Moi vong deu lam vi giua cac vong co khoi dong lai, wifi / chay ngam se bat lai
call :QUIET_DEV
call :NAP 2
echo.
echo %CC%== Buoc 2/6: Day payload + su (ten ngau nhien !R404_TAG!) ...%C0%
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !R404_EXE! !R404_SU! !R404_SH! !R404_CRLF!" >nul 2>&1
rem Vong truoc thoat bat thuong se de lai file rac ten ngau nhien, xoa luon mot the (khong dung vao /data/local/tmp/su)
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !BIN!/x_* !BIN!/su_* !BIN!/c_*.sh !BIN!/c_*.crlf" >nul 2>&1
call :PUSH_V "!PAYLOAD!" "!R404_EXE!"
if errorlevel 1 (
    echo    Day lan dau chua thanh cong, thu sua quyen /data/local/tmp mot lan roi day lai ...
    %ADB% !ADBFLAGS! -s !SER! shell "mkdir -p /data/local/tmp 2>/dev/null; chmod 771 /data/local/tmp 2>/dev/null" >nul 2>&1
    call :NAP 1
    call :PUSH_V "!PAYLOAD!" "!R404_EXE!"
)
if errorlevel 1 (
    rem Kiem tra xem /data/local co ghi duoc khong: Da so may la root:root 0751, shell khong ghi vao duoc,
    rem khong kiem tra ma day thang chi ton them 1 giay va gay hieu nham
    set "LWR="
    %ADB% !ADBFLAGS! -s !SER! shell "test -w /data/local && echo WOK" > "!TMPD!\_wchk.txt" 2>&1
    findstr /c:"WOK" "!TMPD!\_wchk.txt" >nul 2>&1 && set "LWR=1"
    del /f /q "!TMPD!\_wchk.txt" >nul 2>&1
    if defined LWR (
        echo    %CY%[Du phong] Khong day vao /data/local/tmp duoc, doi sang /data/local thu lai lan nua ...%C0%
        set "BIN=/data/local"
        set "SU=!BIN!/su"
        set "R404_EXE=!BIN!/x_!R404_TAG!"
        set "R404_SU=!BIN!/su_!R404_TAG!"
        set "R404_SH=!BIN!/c_!R404_TAG!.sh"
        set "R404_CRLF=!BIN!/c_!R404_TAG!.crlf"
        call :PUSH_V "!PAYLOAD!" "!R404_EXE!"
    ) else (
        echo    %CGY%  /data/local khong ghi duoc, chu so huu la root:root 0751, bo qua duong du phong nay%C0%
        call :SETFAIL1
    )
)
if errorlevel 1 (
    echo    Dau ra thuc te:
    type "!TMPPUSH!"
    echo    Chan doan:
    %ADB% !ADBFLAGS! -s !SER! shell "ls -ld /data/local/tmp 2>&1"
    %ADB% !ADBFLAGS! -s !SER! shell "ls -Zd /data/local/tmp 2>&1"
    %ADB% !ADBFLAGS! -s !SER! shell "getenforce 2>&1"
    %ADB% !ADBFLAGS! -s !SER! shell "df /data 2>/dev/null | tail -1"
    echo    %CGY%      Doi chieu: Quyen la drwxrwx--x shell shell ma van khong ghi duoc, tuc la nhan SELinux da bi doi
    echo    %CGY%      Nhan binh thuong phai la u:object_r:shell_data_file:s0
    echo    %CGY%      Dung luong xem cot Use phan tram o dong df, gan 100 la day bo nho%C0%
    rem Doc thu nhan: Neu nhan sai thi khoi dong lai phan lon cung khong phuc hoi duoc, dung de nguoi dung cho oan 10 vong
    set "SLBL="
    %ADB% !ADBFLAGS! -s !SER! shell "ls -Zd /data/local/tmp 2>/dev/null" > "!TMPD!\_lbl.txt" 2>&1
    findstr /c:"shell_data_file" "!TMPD!\_lbl.txt" >nul 2>&1 && set "SLBL=1"
    del /f /q "!TMPD!\_lbl.txt" >nul 2>&1
    if not defined SLBL if defined R404_PUSHBOOT (
        echo.
        echo    %CR%%BOLD%  ▲ Nhan SELinux bi hong, khoi dong lai cung khong tu sua duoc%C0%
        echo    %CGY%  Nhan /data/local/tmp cua may nay dang la system_data_file
        echo    %CGY%  Dung ra phai la u:object_r:shell_data_file:s0
        echo    %CGY%  Nhan duoc ghi trong he thong tep, khoi dong lai khong khoi phuc, chi root moi restorecon duoc
        echo    %CGY%  Do thao tac root lan truoc de lai, cong cu nay khong the bo qua buoc nay
        echo.
        echo    %CG2%  Van cuu duoc nhu sau: Quay ve menu chinh dung [12] Root 1 cham truoc%C0%
        echo    %CGY%    [12] flash thang init_boot qua fastboot, khong can day bat ky file nao vao dien thoai
        echo    %CGY%    Sau khi co root cua KernelSU, chay lenh nay trong cmd:
        echo    %CY%      adb shell su -c "restorecon -v /data/local/tmp"%C0%
        echo    %CGY%    Sau khi sua nhan xong, quay lai chay [8] se binh thuong
        echo.
        echo    %CGY%  Hoac: Khoi phuc cai dat goc / flash lai goi OTA day du chinh hang
        call :SAY "Nhan he thong bi hong, co the dung chuc nang so 12 lay root truoc roi sua"
        pause
        exit /b 1
    )
    if not defined R404_PUSHBOOT (
        set "R404_PUSHBOOT=1"
        set "BIN=/data/local/tmp"
        set "SU=!BIN!/su"
        echo    %CY%[Sua chua] Dang khoi dong lai dien thoai, xem nhan co duoc init dat lai khong ...
        %ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
        call :R404_WAIT_BACK
        if errorlevel 1 goto R404_NODEV
        call :DETECT
        call :WAIT_BOOT
        set "R404_FRESHBOOT=1"
        goto R404_ROUND_BODY
    )
    set "SCMSG=Day payload that bai, bo qua vong nay va tu dong thu lai"
    call :SC_RED
    set "R404_WHY=Day payload that bai (/data/local/tmp khong ghi duoc / cap du lieu / cap quyen / day bo nho)"
    goto R404_RETRY
)
call :PUSH_V "!SU_SRC!" "!R404_SU!"
if errorlevel 1 (
    echo    Dau ra thuc te:
    type "!TMPPUSH!"
    set "SCMSG=Day su that bai, bo qua vong nay va tu dong thu lai"
    call :SC_RED
    set "R404_WHY=Day su that bai (cap du lieu / cap quyen adb / day bo nho dien thoai)"
    goto R404_RETRY
)
%ADB% !ADBFLAGS! -s !SER! shell "chmod 755 !R404_EXE! !R404_SU!" >nul 2>&1
set "OKMSG=Da day payload va su"
call :OK
echo.
echo %CC%== Buoc 3/6: Tao script lenh (tu dong chay sau khi ha canh)...%C0%
rem Luu y: Lenh echo cua cmd xuat ra la CRLF. Dua thang script CRLF cho sh se loi toan bo:
rem   cp ... /data/local/tmp/su^<CR^>  -> ten file tao ra co chua CR, phia sau khong tim thay
rem   sleep 1^<CR^>                    -> sleep: Unknown suffix
rem Vi vay day len truoc, roi dung tr tren thiet bi xoa CR di, va kiem tra so dong.
set "CMDSSH=!TMPCMD!"
> "!CMDSSH!" echo echo CMD_SCRIPT_START
>>"!CMDSSH!" echo pkill -x su 2^>/dev/null
>>"!CMDSSH!" echo rm -f /data/local/temp_su.sock
>>"!CMDSSH!" echo rm -f !BIN!/su
>>"!CMDSSH!" echo cp !R404_SU! !BIN!/su
>>"!CMDSSH!" echo chmod 755 !BIN!/su
>>"!CMDSSH!" echo ^(setsid !BIN!/su --daemon ^</dev/null ^>/dev/null 2^>^&1 ^|^| !BIN!/su --daemon ^</dev/null ^>/dev/null 2^>^&1^) ^&
>>"!CMDSSH!" echo sleep 2
>>"!CMDSSH!" echo !BIN!/su -c id
>>"!CMDSSH!" echo id
>>"!CMDSSH!" echo echo CMD_SCRIPT_DONE
>>"!CMDSSH!" echo sleep 1
>>"!CMDSSH!" echo kill -9 $$
call :PUSH_V "!CMDSSH!" "!R404_CRLF!"
if errorlevel 1 (
    set "SCMSG=Day script lenh that bai, bo qua vong nay va tu dong thu lai"
    call :SC_RED
    set "R404_WHY=Day script lenh that bai"
    goto R404_RETRY
)
%ADB% !ADBFLAGS! -s !SER! shell "tr -d '\r' < !R404_CRLF! > !R404_SH!" >nul 2>&1
set "CLN="
for /f "tokens=1" %%c in ('%ADB% !ADBFLAGS! -s !SER! shell wc -l !R404_SH! 2^>nul') do set "CLN=%%c"
if defined CLN set "CLN=!CLN: =!"
if not defined CLN for /f "tokens=1" %%c in ('%ADB% !ADBFLAGS! -s !SER! shell "grep -c . !R404_SH! 2^>nul"') do set "CLN=%%c"
if defined CLN set "CLN=!CLN: =!"
if not defined CLN set "CLN=Khong ro"
echo    So dong script lenh !CLN! ^(phai la 13^)
if "!CLN!"=="Khong ro" echo    %CY%[Luu y] Khong doc duoc so dong tren may, da bo qua kiem tra so dong (script cuc bo co dinh 10 dong)%C0%
if not "!CLN!"=="13" if not "!CLN!"=="Khong ro" (
    set "SCMSG=Tao script lenh bat thuong (so dong !CLN!), vui long kiem tra adb co binh thuong khong"
    call :SC_RED
    pause & exit /b 1
)
set "OKMSG=Script lenh da san sang (ket thuc dong LF, tu dong cai su sau khi ha canh)"
call :OK
echo.
echo %CC%== Buoc 4/6: Kiem tra chi doc, khong ghi kernel ...%C0%
set "PFLOG=!LOGDIR!\pf_!TS!.log"
%ADB% !ADBFLAGS! -s !SER! shell "FG_EVID_OFF=1 !R404_EXE! --preflight 2>&1" > "!PFLOG!" 2>&1
findstr /c:"PREFLIGHT_PASS" "!PFLOG!" >nul 2>&1
if errorlevel 1 (
    set "SCMSG=Kiem tra khong dat, bo qua vong nay (chi tiet xem !PFLOG!)"
    call :SC_RED
    echo    %CGY%  Nguyen nhan pho bien: shell khong phai uid=2000 / con sot phuong an root khac / kernel khong khop
    set "R404_WHY=Kiem tra chi doc khong dat (xem log pf_ trong thu muc logs)"
    goto R404_RETRY
)
set "OKMSG=Kiem tra dat (kernel_writes=0)"
call :OK
echo.
echo %CC%== Buoc 5/6: Khoi dong lai ve trang thai sach ...%C0%
echo    %CY%[!BANG!] Buoc nay khong the bo qua: Vong truoc thoat bat thuong se de lai trang thai ton dong trong kernel,
echo    %CY%[!BANG!] Khong khoi dong lai vong sau se chay uong cong (se ket o cong phuc hoi lay quyen)
rem Buoc nay la yeu cau bat buoc, khong hoi nua: Khong khoi dong lai la chay cong coc
if defined R404_FRESHBOOT (
    echo    %CGY%  Buoc 1 da khoi dong lai ve trang thai sach, bo qua o day ^(moi vong chi khoi dong lai 1 lan^)%C0%
    set "R404_FRESHBOOT="
    goto R404_REBOOT_DONE
)
%ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
echo    Da gui lenh khoi dong lai, dang cho thiet bi quay lai ...
call :R404_WAIT_BACK
if errorlevel 1 goto R404_NODEV
call :DETECT
set "OKMSG=Thiet bi da quay lai !SER! (da khoi dong lai ve trang thai sach)"
call :OK
call :WAIT_BOOT
:R404_REBOOT_DONE
echo.
echo %CC%== Buoc 6/6: Bat dau lay quyen (du kien 3~12 phut) ...%C0%
echo    %CR%%BOLD%  ▲ Trong qua trinh nay dien thoai se nong len, co the giat nhe tam thoi, la binh thuong%C0%
echo    %CR%%BOLD%  ▲ Khong rut cap, khong dong cua so, khong nhan Ctrl+C%C0%
echo    %CG2%%BOLD%  ▲ Sau khi ha canh se tu dong cai su, cuoi cung se xac minh su -c id%C0%
echo.
set "RUNLOG=!LOGDIR!\root404_!TS!_!R404_TAG!.log"
call :SAY "Bat dau lay quyen, du kien 3 den 12 phut, vui long khong rut cap"
rem ---- Chay detach tren thiet bi: Sau khi payload thanh cong se fork mot root shell tuong tac va chiem pty ----
rem   Neu chay adb shell truc tiep o tien canh, shell tuong tac do se cuop het dau vao/dau ra cua cua so nay (thay songyuan:/ #),
rem   sau do pause / phim bam / cac buoc tiep theo deu bi no nuot mat. Vi vay cach ly 3 lop:
rem     1) stdin cua adb cuc bo noi vao nul -> adb khong cap pty cho thiet bi
rem     2) setsid tren thiet bi tach khoi terminal -> shell tuong tac khong lay duoc tty, tu thoat
rem     3) Dau ra ghi vao file tren thiet bi, cuc bo chi truy van dinh ky lay ve, khong bao gio chan cua so chinh
rem   Chu ky truy van 15 giay, moi lan chi lay 8K cuoi: Lay quyen nhay cam ve thoi gian, goi adb shell qua day se tranh CPU cua may
set "RLOG=!BIN!/r_!R404_TAG!.log"
rem ============================================================
rem  Khoi dong buoc 6: Mot lenh duy nhat, khong phu thuoc setsid / dau nhay don / chay ngam & / chuyen huong
rem
rem  Cach viet cu nhet toan bo vao 1 dong:
rem     (setsid sh -c '...' </dev/null >/dev/null 2>&1 &) ; echo R404_STARTED
rem  No phu thuoc dong thoi 3 dieu, bat ky dieu nao khong thoa man thi payload khong chay, ma loi bi >/dev/null nuot mat,
rem  ket qua la phan hoi bao thanh cong nhung log tren thiet bi mai mai 0 byte:
rem     1) Tren thiet bi co setsid
rem     2) Dau nhay don truyen nguyen ven sang thiet bi (doan Windows -> adb -> thiet bi se boc mat dau nhay)
rem     3) Tien trinh chay ngam khong bi SIGHUP tat theo
rem
rem  Hien tai: Chay ngam / nohup / bien moi truong / chuyen huong deu viet trong bin\b.sh,
rem  cuc bo chi gui 1 lenh "sh b.sh <payload> <script> <log>", trong dong lenh khong co bat ky dau nhay va chuyen huong nao.
rem  Vi vay doi bat ky may tinh nao, bat ky cai dat vung nao, hanh vi deu nhu nhau.
rem ============================================================
set "BOOTDEV=!BIN!/b_!R404_TAG!.sh"
%ADB% !ADBFLAGS! -s !SER! push "%~dp0bin\b.sh" "!BOOTDEV!" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "chmod 755 !BOOTDEV! 2>/dev/null" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !RLOG! 2>/dev/null" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "sh !BOOTDEV! !R404_EXE! !R404_SH! !RLOG!" > "!RUNLOG!.start" 2>&1
findstr /c:"STARTED" "!RUNLOG!.start" >nul 2>&1
if errorlevel 1 (
    echo    %CR%[!BANG!] Lenh khoi dong chay khong thanh cong, phan hoi goc:%C0%
    type "!RUNLOG!.start"
    set "R404_WHY=Lenh khoi dong chay khong thanh cong (phia b.sh hoac adb)"
    set "R404_HARD=1"
    goto R404_FAIL
)
echo    %CG2%[OK] Da khoi dong, dang chay ngam tren thiet bi%C0%
rem ---- Ghi lai moc ID khoi dong: Phia sau dung no phan biet "dut cap" va "dien thoai khoi dong lai" ----
rem   boot_id chi thay doi khi khoi dong lai, rut cap cam lai khong doi, day la tieu chi dang tin cay duy nhat.
set "BOOT0="
for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell cat /proc/sys/kernel/random/boot_id 2^>nul') do set "BOOT0=%%b"
set "WAITN=0" & set "WSHOW=0" & set "STALLN=0" & set "LASTDSZ=" & set "OFFLN=0" & set "REBOOTED="
:R404_POLL
call :NAP !T_R404_POLL!
set /a WAITN+=15
rem Kich thuoc log thuc te tren thiet bi. Cuc bo chi keo 8K cuoi, nen file cuc bo den 8K la khong doi nua,
rem lay kich thuoc cuc bo lam tien do se dung mai o con so 8267 / 8289, khong biet co dang chay hay khong.
set "DSZ="
for /f "tokens=1" %%s in ('%ADB% !ADBFLAGS! -s !SER! shell "wc -c < !RLOG! 2>/dev/null" 2^>nul') do set "DSZ=%%s"
if defined DSZ set "DSZ=!DSZ: =!"
rem ---- Ba loai gian doan phai tach rieng de xem ----
rem   Dut cap           : adb khong thay thiet bi, nhung payload tren dien thoai van dang chay, cam lai log se tiep tuc tang
rem   May khoi dong lai : Sau khi thiet bi quay lai boot_id thay doi, log khong tang nua (tien trinh da chet)
rem   Da hoan thanh     : Trong log co CMD_SCRIPT_DONE, may dong duoi dang kiem tra
rem   Vi vay khong the dung "mat thiet bi" lam tieu chi khoi dong lai, phai so sanh boot_id.
set "DEVP="
for /f "tokens=1,2" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%b"=="device" set "DEVP=1"
if not defined DEVP (
    set /a OFFLN+=1
    if !WAITN! GEQ !T_R404_MAX! (
        echo    Mat ket noi cap qua !T_R404_MAX! giay, bo qua vong nay
        set "R404_WHY=Cap du lieu ngat ket noi qua lau, vong nay bi ngat (cam lai roi chay lai)"
        set "R404_HARD=1"
        goto R404_FAIL
    )
    goto R404_POLL_SHOW
)
if !OFFLN! GTR 0 (
    set "BOOTN="
    for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell cat /proc/sys/kernel/random/boot_id 2^>nul') do set "BOOTN=%%b"
    if defined BOOT0 if defined BOOTN if not "!BOOTN!"=="!BOOT0!" set "REBOOTED=1"
    if not defined REBOOTED echo    %CG2%[OK] Da cam lai cap, dien thoai khong khoi dong lai, payload van dang chay%C0%
    set "OFFLN=0"
)
if defined REBOOTED goto R404_REBOOTED
%ADB% !ADBFLAGS! -s !SER! shell "tail -c 8192 !RLOG! 2>/dev/null" > "!RUNLOG!.tmp" 2>nul
if exist "!RUNLOG!.tmp" move /y "!RUNLOG!.tmp" "!RUNLOG!" >nul 2>&1
findstr /c:"CMD_SCRIPT_DONE" "!RUNLOG!" >nul 2>&1
if not errorlevel 1 goto R404_RUN_END
findstr /c:"HOLD_BOUNDED" "!RUNLOG!" >nul 2>&1
if not errorlevel 1 goto R404_RUN_END
if !WAITN! GEQ !T_R404_MAX! goto R404_RUN_END
rem Phan dinh treo: Chay du 2 phut truoc roi xem, sau do log tren thiet bi lien tuc 6 lan [90 giay] khong tang 1 byte nao
rem moi tinh la payload da chet [moi lan thu thuong 10-20 giay co 1 dong xuat ra, 90 giay im re chac chan bat thuong]
if !WAITN! LSS 120 goto R404_POLL_SHOW
if not defined DSZ goto R404_POLL_SHOW
if "!DSZ!"=="!LASTDSZ!" (set /a STALLN+=1) else (set /a STALLN=0)
set "LASTDSZ=!DSZ!"
if !STALLN! GEQ !T_R404_STALL! goto R404_STALL
:R404_POLL_SHOW
set /a WSHOW+=1
if !WSHOW! LSS 1 goto R404_POLL
set "WSHOW=0"
set "KB=0"
for %%s in ("!RUNLOG!") do set "KB=%%~zs"
if defined DSZ (echo    ... Da chay !WAITN! giay, log tren may !DSZ! byte, duoi cuc bo !KB! byte) else (echo    ... Da chay !WAITN! giay, dien thoai ngoai tuyen ^(tuot cap / dang khoi dong lai^), cam lai se tu dong tiep tuc)
goto R404_POLL

rem ---- Nhan dien bi ket o cua nao tu log payload: Chi dien R404_WHY khi dang trong, khong ghi de ket luan phia tren ----
rem   Tai sao tach rieng 1 thu tuc: Phat hien treo (khi dang chay) va tong hop loi (khi chay xong) dung cung bo ten cua,
rem   truoc day 2 ben chep rieng 1 ban, them 1 cua phai sua 2 noi, thuong bi sot

:GATE_WHY404
if defined R404_WHY exit /b 0
if not exist "!RUNLOG!" exit /b 0
set "RLTXT=!RUNLOG!"
call :GATE_CHK404 "BOOTID_WRITE_MISS"        "Giai doan 1 thu 40 lan deu khong ghi vao duoc (hau het do vong truoc chua khoi dong lai, trang thai kernel ban)"
call :GATE_CHK404 "STAGE0_RESTORE_GATE_FAIL" "Trang thai ton dong cua kernel chua phuc hoi (vong truoc chua khoi dong lai)"
call :GATE_CHK404 "TARGET_PROFILE_GATE_FAIL" "Dong may/dau van tay kernel khong khop (hang so trong payload khong khop voi may nay)"
call :GATE_CHK404 "TARGET_CPU_GATE_FAIL"     "So luong CPU khong khop (TARGET_CPU_GATE_FAIL)"
call :GATE_CHK404 "MISC_BRIDGE_RW_FAIL"      "Kiem tra doc ghi cau noi khong dat (bo cuc bo nho vong nay khong dung)"
call :GATE_CHK404 "MISC_BRIDGE_MISS"         "Giai doan cau noi khong trung (da dung het 40 lan)"
call :GATE_CHK404 "PIPE_RECLAIM_FAIL"        "Vat mang pipe khong chiem duoc trang muc tieu"
call :GATE_CHK404 "PIPE_CACHE_GATE"          "Bo nho dem vat mang pipe khong khop"
call :GATE_CHK404 "PHYS_LAYOUT_FAIL"         "Bo cuc bo nho khong khop (PHYS_LAYOUT_FAIL)"
call :GATE_CHK404 "UHID_GATE_FAIL"           "UHID khong kha dung (UHID_GATE_FAIL)"
call :GATE_CHK404 "STAGE8_ENV_GATE_FAIL"     "Kiem tra moi truong khong dat (STAGE8_ENV_GATE_FAIL)"
call :GATE_CHK404 "STAGE8_"                  "Giai doan ket thuc (buoc cuoi lay quyen) khong dat"
if defined R404_WHY exit /b 0
findstr /c:"ENTRY_GATE" "!RLTXT!" >nul 2>&1
if errorlevel 1 set "R404_WHY=Payload hoan toan chua khoi dong (trong log ngay ca ENTRY_GATE cung khong co)"
if not defined R404_WHY set "R404_WHY=Payload thoat giua chung hoac bi he thong diet, khong phai khong chiem duoc (cung chua di den cua nao da biet, xem cuoi log)"
exit /b 0

:GATE_CHK404
rem   %1=chuoi cua trong log   %2=giai thich cho nguoi xem
if defined R404_WHY exit /b 0
findstr /c:"%~1" "!RLTXT!" >nul 2>&1
if not errorlevel 1 set "R404_WHY=%~2"
exit /b 0

:R404_REBOOTED
set "R404_HARD=1"
echo.
echo    %CR%[!BANG!] Dien thoai da khoi dong lai ^(ma boot da doi^): Payload lam sap kernel, khong phai ket thuc binh thuong%C0%
echo    %CGY%      Log tren thiet bi truoc khi ngat la !DSZ! byte, duoi day la 30 dong cuoi:%C0%
%ADB% !ADBFLAGS! -s !SER! shell "tail -n 30 !RLOG! 2>/dev/null"
%ADB% !ADBFLAGS! -s !SER! shell "cat !RLOG! 2>/dev/null" > "!RUNLOG!" 2>nul
set "R404_WHY="
call :GATE_WHY404
if not defined R404_WHY set "R404_WHY=Payload lam sap kernel (truoc khi khoi dong lai khong dung o cua da biet, xem may dong cuoi)"
echo    %CGY%  Phan dinh: !R404_WHY!%C0%
goto R404_FAIL

:R404_STALL
set "R404_HARD=1"
echo.
echo    %CR%[!BANG!] Dau ra payload bi ngung tre: Log tren thiet bi !STALLN! lan truy van lien tiep ^(khoang 90 giay^) khong tang, dung o !DSZ! byte%C0%
rem Log cuc bo chi co 8K duoi, tien do thuc su xem wc -c tren thiet bi; ngung tre tuc la tien trinh da mat, khong phai khong chiem duoc
set "R404_WHY="
call :GATE_WHY404
echo    %CGY%  Phan dinh: !R404_WHY!
%ADB% !ADBFLAGS! -s !SER! shell "pkill -9 -f x_!R404_TAG! 2>/dev/null" >nul 2>&1
goto R404_FAIL
:R404_RUN_END
rem ---- Truoc khi ket thuc keo toan bo log tren thiet bi ve 1 lan (truy van chi keo 64K cuoi, tranh moi 5 giay keo may tram K) ----
%ADB% !ADBFLAGS! -s !SER! shell "cat !RLOG! 2>/dev/null" > "!RUNLOG!.full" 2>nul
for %%s in ("!RUNLOG!.full") do if %%~zs GTR 0 move /y "!RUNLOG!.full" "!RUNLOG!" >nul 2>&1
if exist "!RUNLOG!.full" del /f /q "!RUNLOG!.full" >nul 2>&1
rem ---- Don dep: Diet root shell tuong tac do payload de lai, neu khong no se chiem mai terminal tren thiet bi ----
set "HTOK=" & set "HPID="
for /f "tokens=1,* delims==" %%a in ('findstr /c:"ROOT_CHILD_HOLD_PASS child=" "!RUNLOG!" 2^>nul') do set "HTOK=%%b"
if defined HTOK for /f "tokens=1" %%c in ("!HTOK!") do set "HPID=%%c"
if defined HPID %ADB% !ADBFLAGS! -s !SER! shell "kill -9 !HPID! 2>/dev/null" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "pkill -9 -f x_!R404_TAG! 2>/dev/null; rm -f !RLOG! 2>/dev/null" >nul 2>&1
echo --------------------------------------------------
echo.
echo %CC%== Xac minh su ...%C0%
call :NAP 3
set "SUID="
set "SUTRY=0"
:R404_SU_VERIFY
set "SUID="
for /f "delims=" %%i in ('%ADB% !ADBFLAGS! -s !SER! shell "!BIN!/su -c id" 2^>^&1') do set "SUID=%%i"
if defined SUID goto R404_SU_VERIFIED
set /a SUTRY+=1
if !SUTRY! GEQ 8 goto R404_SU_VERIFIED
call :NAP 2
goto R404_SU_VERIFY
:R404_SU_VERIFIED
echo    su -c id : !SUID!
echo(!SUID!|findstr /c:"uid=0" >nul 2>&1
if not errorlevel 1 goto R404_OK
rem That bai can phan biet ro 2 loai: Hoan toan chua ha canh / Da ha canh nhung su chua chay len
echo.
echo    %CGY%  Chan doan: Tien trinh daemon va socket%C0%
%ADB% !ADBFLAGS! -s !SER! shell "ps -A -o PID,NAME | grep -w su | head -3; ls -l /data/local/temp_su.sock 2>&1" 2>&1
set "LANDED="
if not exist "!RUNLOG!" goto R404_FAIL
set "RLTXT2=!RUNLOG!"
findstr /c:"ROOT_CHILD_HOLD_PASS" "!RLTXT2!" >nul 2>&1
if not errorlevel 1 set "LANDED=1"
if defined LANDED goto R404_SUFAIL
goto R404_FAIL

:R404_SUFAIL
rem That bai cung don sach file tam ten ngau nhien, khong de lai rac tren thiet bi
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !R404_EXE! !R404_SU! !R404_SH! !R404_CRLF!" >nul 2>&1
if exist "!CMDSSH!" del /f /q "!CMDSSH!" >nul 2>&1
echo.
echo    %CR%%BOLD%  ▲ Da ha canh, nhung su chua cai len duoc%C0%
echo    %CGY%  Ban than viec lay quyen da thanh cong (payload da chay len duoc),
echo    %CGY%  buoc bi that bai la tu dong cai su sau khi ha canh.
echo    %CGY%  Nhat ky: !RUNLOG!
echo    %CGY%  Co the chay lai 1 lan truoc; neu 2 lan lien tiep deu nhu vay vui long gui file log ra
call :SAY "Ha canh thanh cong, nhung su chua cai len duoc, vui long chay lai mot lan"
set "PMSG=Ha canh thanh cong nhung su chua cai xong"
pause
exit /b 1

:R404_NODEV
set "R404_HARD=1"
set "SCMSG=Sau khi khoi dong lai cho mai khong thay thiet bi"
call :SC_RED
set "R404_WHY=Sau khi khoi dong lai cho mai khong thay thiet bi (cap du lieu / driver / dien thoai chua bat)"
echo    %CGY%  Chan doan: Ca adb devices / fastboot devices deu khong co thiet bi -- doi cap / doi cong / xac nhan may da bat nguon%C0%
goto R404_RETRY

:R404_RETRY
rem Vong nay that bai nhung chua dat gioi han: Don rac -> Tu dong sang vong tiep, khong ve menu chinh
%ADB% !ADBFLAGS! -s !SER! shell "pkill -9 -f x_!R404_TAG! 2>/dev/null; rm -f !R404_EXE! !R404_SU! !R404_SH! !R404_CRLF! !RLOG! 2>/dev/null" >nul 2>&1
if exist "!CMDSSH!" del /f /q "!CMDSSH!" >nul 2>&1
if not defined R404_ROUND set "R404_ROUND=1"
if !R404_ROUND! GEQ !R404_MAX_ROUNDS! goto R404_GIVE_UP
set /a R404_ROUND+=1
echo.
echo    %CGY%  ** Tu dong vao vong thu !R404_ROUND!/!R404_MAX_ROUNDS! ^(khong ve menu chinh^)%C0%
call :LOG "Tu dong vao vong thu !R404_ROUND!"
call :NAP 6
set "R404_FRESHBOOT="
goto R404_ROUND_BODY

:R404_WAIT_BACK
rem Cho dien thoai khoi dong lai ve: !T_WAIT_BACK! giay khong du thi cho them vong nua, toi da !T_WAIT_BACK_TRY! lan
set "RBK=0"
:R404_WB_LOOP
set "ST="
call :WAIT_DEV_LONG !T_WAIT_BACK!
if "!ST!"=="device" exit /b 0
set /a RBK+=1
if !RBK! GEQ !T_WAIT_BACK_TRY! exit /b 1
echo    %CY%[Dang cho] Dien thoai van chua quay lai, cho them !T_WAIT_BACK! giay ^(lan !RBK!/!T_WAIT_BACK_TRY!^)%C0%
goto R404_WB_LOOP

:R404_FAIL
rem That bai cung don sach file tam ten ngau nhien, khong de lai rac tren thiet bi
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !R404_EXE! !R404_SU! !R404_SH! !R404_CRLF!" >nul 2>&1
if exist "!CMDSSH!" del /f /q "!CMDSSH!" >nul 2>&1
rem Tu trong log nhan dien bi ket o cua nao, dung chi bao that bai chung chung
rem Khi phia tren [phat hien treo / day file that bai] da dua ra nguyen nhan thi khong ghi de
if not exist "!RUNLOG!" if not defined R404_WHY set "R404_WHY=Khong tao duoc log, co the payload chua chay len"
call :GATE_WHY404
echo.
echo    %CR%%BOLD%  ▲ Vong nay chua thanh cong%C0%
echo    %CGY%  Ket tai: !R404_WHY!
if defined R404_HARD (echo    %CGY%  Day khong phai van de may rui race condition: Payload chua chay / chet giua chung, chay lai thang kha nang cao van vay%C0%) else (echo    %CGY%  Day la lo hong race condition, ty le thanh cong moi vong khoang 90% , chay lai lan nua la duoc)
echo    %CGY%  Hai vong lien tiep deu khong duoc: Hay khoi dong lai dien thoai 1 lan truoc khi chay ^(trang thai ton dong se keo chet vong sau^)
echo    %CGY%  Log lan nay: !RUNLOG!
call :LOG "Lay quyen that bai: !R404_WHY!"
if not defined R404_ROUND set "R404_ROUND=1"
if not defined R404_MAX_ROUNDS set "R404_MAX_ROUNDS=!T_R404_ROUNDS!"
if !R404_ROUND! GEQ !R404_MAX_ROUNDS! goto R404_GIVE_UP
set /a R404_ROUND+=1
echo.
echo    %CGY%  ** Tu dong vao vong !R404_ROUND!/!R404_MAX_ROUNDS! (khoi dong lai -> day lai -> chay tiep)%C0%
call :SAY "Vong nay chua thanh cong, tu dong thu lai"
call :LOG "Tu dong vao vong thu !R404_ROUND!"
set "R404_FRESHBOOT="
goto R404_ROUND_BODY
:R404_GIVE_UP
echo.
echo    %CR%%BOLD%  ▲ Chay lien tiep !R404_MAX_ROUNDS! vong deu khong thanh cong%C0%
echo    %CGY%  Day khong con la van de may man nua: Hay gui toan bo thu muc logs ra
call :LOG "Chay lien tiep !R404_MAX_ROUNDS! vong deu khong thanh cong"
call :OEM_HINT
call :CONFIRM_YN "Chay them !R404_MAX_ROUNDS! vong nua?"
if not errorlevel 1 (
    set "R404_ROUND=1"
    set "R404_WHY="
    goto R404_ROUND_BODY
)
set "PMSG=Lay quyen chua thanh cong"
pause
exit /b 1

:R404_OK
echo.
echo    %CG2%%BOLD%  ★★★  T H A N H   C O N G  ★★★%C0%
echo    %CG2%  Da lay duoc root, va tien trinh su daemon da khoi dong%C0%
echo.
echo    %CGY%  Danh tinh hien tai  !SUID!
echo    %CGY%  Duong dan su        !BIN!/su
echo    %CGY%  Cach dung           adb shell "!BIN!/su -c lenh"
echo    %CGY%  Mat hieu luc sau khi khoi dong lai, can chay lai muc nay
echo.
echo    %CY%[!BANG!] SELinux hien dang de o Permissive ^(tac dung phu do payload ghi bo nho kernel^)
echo    %CGY%      Khoi dong lai 1 lan se khoi phuc Enforcing ^(da xac minh^)
echo.
rem Don sach file tam ten ngau nhien cua lan nay [giu lai /data/local/tmp/su]
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !R404_EXE! !R404_SU! !R404_SH! !R404_CRLF!" >nul 2>&1
if exist "!CMDSSH!" del /f /q "!CMDSSH!" >nul 2>&1
rem Sau khi payload thoat kiem tra lai lan nua: su daemon van phai con [day moi la bang chung "sau khi ha canh su van con"]
set "SUID2="
for /f "delims=" %%i in ('%ADB% !ADBFLAGS! -s !SER! shell "!BIN!/su -c id 2^>nul" 2^>nul') do set "SUID2=%%i"
echo    %CGY%  Kiem tra lai sau khi payload thoat   !SUID2!
call :SAY "Lay quyen thanh cong, su da duoc cai xong"
call :LOG "Lay quyen thanh cong, su da khoi dong"
if defined ROOT_AUTO (
    echo    %CG2%  Lay quyen thanh cong, tiep tuc cac buoc tiep theo cua quy trinh hien tai ...%C0%
    exit /b 0
)
set "PMSG=Lay quyen thanh cong"
call :CONFIRM_YN "Vao che do lenh root ngay bay gio? [nhap lenh de chay truc tiep voi quyen root]"
if errorlevel 1 goto MENU

:R404_CONSOLE
echo.
set "RC="
set /p "RC=root# (Nhap lenh Linux, vi du ls / id / whoami; bam Enter thang de ve menu chinh) "
if not defined RC goto MENU
if /i "!RC!"=="exit" goto MENU
if /i "!RC!"=="q" goto MENU
rem ---- Mot chu cai don le khong phai lenh: Phan lon la phim y bi lot tu hop xac nhan truoc, dung gui cho dien thoai ----
rem   Xoa khoang trang dau cuoi va khoang trang full-width truoc, neu khong " y" co do dai la 2 se lot qua cua duoi day
set "RCL=!RC!"
call :NORM_ANS RCL
if "!RCL:~1!"=="" (
    echo    %CY%[Luu y] "!RC!" la 1 ky tu don le, khong phai lenh, chua gui cho dien thoai%C0%
    echo    %CGY%      O day nhap lenh Linux; muon thoat vui long nhan Enter thang%C0%
    goto R404_CONSOLE
)
%ADB% !ADBFLAGS! -s !SER! shell "!BIN!/su -c \"!RC!\""
goto R404_CONSOLE

rem ====================================================
rem  [12] Root 1 cham (Che do tu dong)
rem    Nhan phien ban -> adb khoi dong lai vao fastboot -> flash kernelsu_patched_{ver}
rem    -> Tu dong khoi dong lai ve he thong. Toan bo qua trinh khong can bam tren dien thoai, chi can xem thong bao
rem    Dieu kien: Da mo khoa BL (fastboot mau cam + Device critical unlocked: true)
rem ====================================================

:F12
set "ERR=" & set "FBERR="
cls
call :TTL "Root 1 cham [12]"
call :LOG "==== [12] Root 1 cham Tu dong ===="
call :SAY "Che do Root 1 cham tu dong da khoi dong, vui long dat dien thoai xuong khong cham vao"
echo ==================================================
echo    [12] Root 1 cham   (Hoan toan tu dong)
echo ==================================================
echo    Quy trinh: Nhan phien ban -^> adb khoi dong lai vao fastboot -^> flash init_boot
echo               -^> Tu dong khoi dong lai ve he thong
echo    Giua chung ban khong can bam dien thoai, dien thoai tu khoi dong lai 2 lan la binh thuong
echo --------------------------------------------------
echo    %CR%%BOLD%[!BANG!] Che do tu dong da chay: Khong cham dien thoai - Khong rut cap - Khong dong cua so%C0%
echo    %CY%[!BANG!] Sau khi dien thoai khoi dong lai khong nhan bat ky phim nao, de no tu chay%C0%
echo --------------------------------------------------
call :SAY "Che do tu dong da khoi dong, cam cham vao dien thoai"

call :DETECT
if not "!ST!"=="device" (
    echo    Dang cho dien thoai ket noi ^(adb^) ...
    call :WAIT_DEV_LONG !T_WAIT_ADB!
)
if not "!ST!"=="device" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong phat hien thiet bi adb: Vui long ket noi dien thoai va bam "Cho phep Go loi USB" tren may
    set "PMSG=Chua phat hien thiet bi" & goto PM
)
rem Dien thoai moi cam trong luc cho: luc DETECT o tren chua co may, DEV/VER van la "-", nhan dien lai 1 lan
if "!DEV!"=="-" call :DETECT
if not "!ST!"=="device" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thiet bi lai bi ngat ket noi, da dung ^(chua thao tac gi^)
    set "PMSG=Chua phat hien thiet bi" & goto PM
)
echo    %CG2%[OK]%C0% Thiet bi: !SER!   Dong may: !DEV! ^(!DEVDISP!^)   Phien ban: !VER!
call :GUARD_SYS
if errorlevel 1 goto MENU
set "F12IMG=%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img"
if not exist "!F12IMG!" goto F12_NOIMG
echo    %CG2%[OK]%C0% File anh: bin\!DEV!\!VER!\kernelsu_patched_!VER!.img
echo.
call :CONFIRM_YN "Bat dau Root 1 cham? Sau khi bat dau vui long khong cham vao dien thoai"
if errorlevel 1 goto MENU

echo.
echo %CC%== Buoc 1/4: Khoi dong lai vao fastboot ...%C0%
%ADB% !ADBFLAGS! -s !SER! reboot bootloader
call :WAITFB !T_WAIT_FB!
if not defined FBSER (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong cho duoc fastboot, da dung ^(chua flash bat ky phan vung nao^)
    set "PMSG=Chua vao fastboot" & goto PM
)
echo    %CG2%[OK]%C0% fastboot: !FBSER!

echo.
echo %CC%== Buoc 2/4: Xac nhan da mo khoa ...%C0%
call :REQUIRE_ORANGE UNL
if errorlevel 1 (
    echo.
    echo    Vui long mo khoa truoc roi quay lai chon [12]
    set "PMSG=Chua mo khoa" & goto PM
)

echo.
echo %CC%== Buoc 3/4: Flash init_boot ^(ca 2 slot^) ...%C0%
call :FBFLASH init_boot_a "!F12IMG!" init_boot_a
call :FBFLASH init_boot_b "!F12IMG!" init_boot_b
if defined FBERR (
    echo    %CR%[!BANG!] Flash that bai, da dung ^(chua khoi dong lai^)%C0%
    set "PMSG=Flash that bai" & goto PM
)

echo.
echo %CC%== Buoc 4/4: Tu dong khoi dong lai ve he thong ...%C0%
call :SAY "Flash hoan tat, dien thoai dang khoi dong lai, vui long khong cham vao"
%FB% reboot
echo    Da gui lenh khoi dong lai, dang cho dien thoai quay ve he thong ...
call :WAIT_DEV_LONG !T_WAIT_BOOT!
if not "!ST!"=="device" (
    echo    %CY%[!BANG!] Dien thoai chua quay ve he thong: Sau khi may bat len hay mo KernelSU xem da root chua%C0%
) else (
    echo    %CG2%[OK]%C0% Da quay lai he thong: !SER!
    call :INSTALL_KSU_APK
    if errorlevel 1 echo    %CY%[!BANG!] Trinh quan ly chua cai duoc, khong anh huong root: Khi may vao man hinh chinh hay keo apk KernelSU tha vao file cai APK%C0%
)
set "OKMSG=Root 1 cham hoan tat: init_boot da flash kernelsu_patched_!VER!" & call :OK
echo    Hay mo KernelSU xem thu, vao duoc tuc la da root
set "PMSG=Hoan thanh nhiem vu" & goto PM

:F12_NOIMG
echo.
echo    %CR%%BOLD%[!BANG!]%C0% Dong may !DEV! ^(!DEVDISP!^) phien ban !VER! khong co file anh root tuong ung
echo    Ho tro: K100 Pro 306/307/404/405/406/407    K100 Pro Max 306/308/310/404/405/407/408/409
echo    Can file: bin\!DEV!\!VER!\kernelsu_patched_!VER!.img
set "PMSG=Khong co file anh tuong ung" & goto PM

rem ====================================================
rem  [13] Go Root 1 cham (Che do tu dong, giu du lieu)
rem    Nguoc lai voi [12]: Flash lai init_boot goc -> Khoi dong lai -> Go cai dat trinh quan ly KernelSU
rem    Khong xoa userdata / metadata, giu nguyen toan bo du lieu
rem ====================================================

:F13
set "ERR=" & set "FBERR="
cls
call :TTL "Go Root 1 cham [13]"
call :LOG "==== [13] Go Root 1 cham Tu dong ===="
call :SAY "Che do go root 1 cham tu dong da khoi dong, du lieu duoc giu nguyen, vui long dat dien thoai xuong khong cham vao"
echo ==================================================
echo    [13] Go Root 1 cham   (Hoan toan tu dong - Giu du lieu)
echo ==================================================
echo    Quy trinh: Nhan phien ban -^> adb khoi dong lai vao fastboot -^> flash lai init_boot goc
echo               -^> Tu dong khoi dong lai ve he thong
echo    Giua chung ban khong can bam dien thoai, dien thoai tu khoi dong lai 2 lan la binh thuong
echo --------------------------------------------------
echo    %CR%%BOLD%[!BANG!] Che do tu dong da chay: Khong cham dien thoai - Khong rut cap - Khong dong cua so%C0%
echo    %CY%[!BANG!] Sau khi dien thoai khoi dong lai khong nhan bat ky phim nao, de no tu chay%C0%
echo --------------------------------------------------
call :SAY "Che do tu dong da khoi dong, cam cham vao dien thoai"
call :DETECT
if not "!ST!"=="device" (
    echo    Dang cho dien thoai ket noi ^(adb^) ...
    call :WAIT_DEV_LONG !T_WAIT_ADB!
)
if not "!ST!"=="device" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong phat hien thiet bi adb: Vui long ket noi dien thoai va bam "Cho phep Go loi USB" tren may
    set "PMSG=Chua phat hien thiet bi" & goto PM
)
rem Dien thoai moi cam trong luc cho: luc DETECT o tren chua co may, DEV/VER van la "-", nhan dien lai 1 lan
if "!DEV!"=="-" call :DETECT
if not "!ST!"=="device" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thiet bi lai bi ngat ket noi, da dung ^(chua thao tac gi^)
    set "PMSG=Chua phat hien thiet bi" & goto PM
)
echo    %CG2%[OK]%C0% Thiet bi: !SER!   Dong may: !DEV! ^(!DEVDISP!^)   Phien ban: !VER!
call :GUARD_SYS
if errorlevel 1 goto MENU
set "F13IMG=%~dp0bin\!DEV!\!VER!\init_boot!VER!.img"
if not exist "!F13IMG!" goto F13_NOIMG
echo    %CG2%[OK]%C0% File anh: bin\!DEV!\!VER!\init_boot!VER!.img
echo.
call :CONFIRM_YN "Bat dau go root 1 cham? Sau khi bat dau vui long khong cham vao dien thoai"
if errorlevel 1 goto MENU
echo.
echo %CC%== Buoc 1/4: Khoi dong lai vao fastboot ...%C0%
%ADB% !ADBFLAGS! -s !SER! reboot bootloader
call :WAITFB !T_WAIT_FB!
if not defined FBSER (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong cho duoc fastboot, da dung ^(chua flash bat ky phan vung nao^)
    set "PMSG=Chua vao fastboot" & goto PM
)
echo    %CG2%[OK]%C0% fastboot: !FBSER!
echo.
echo %CC%== Buoc 2/4: Xac nhan da mo khoa ...%C0%
call :REQUIRE_ORANGE UNL
if errorlevel 1 (
    echo.
    echo    Vui long mo khoa truoc roi quay lai chon [13]
    set "PMSG=Chua mo khoa" & goto PM
)
echo.
echo %CC%== Buoc 3/4: Flash lai init_boot goc ^(ca 2 slot^) ...%C0%
call :FBFLASH init_boot_a "!F13IMG!" init_boot_a
call :FBFLASH init_boot_b "!F13IMG!" init_boot_b
if defined FBERR (
    echo    %CR%[!BANG!] Flash that bai, da dung ^(chua khoi dong lai^)%C0%
    set "PMSG=Flash that bai" & goto PM
)
echo.
echo %CC%== Buoc 4/4: Tu dong khoi dong lai ve he thong ...%C0%
call :SAY "Flash hoan tat, dien thoai dang khoi dong lai, vui long khong cham vao"
%FB% reboot
echo    Da gui lenh khoi dong lai, dang cho dien thoai quay ve he thong ...
call :WAIT_DEV_LONG !T_WAIT_BOOT!
if not "!ST!"=="device" (
    echo    %CY%[!BANG!] Dien thoai chua quay ve he thong: Sau khi may bat len hay mo KernelSU xem da mat hieu luc chua%C0%
) else (
    echo    %CG2%[OK]%C0% Da quay lai he thong: !SER!
    echo    Dang go cai dat trinh quan ly KernelSU ...
    %ADB% !ADBFLAGS! -s !SER! uninstall me.weishu.kernelsu
)
set "OKMSG=Go Root 1 cham hoan tat: init_boot da khoi phuc ve ban goc !VER!" & call :OK
echo    Hay mo KernelSU xem thu, hien thi chua cai dat/chua cap quyen tuc la root da duoc go bo
set "PMSG=Hoan thanh nhiem vu" & goto PM

:F13_NOIMG
echo.
echo    %CR%%BOLD%[!BANG!]%C0% Dong may !DEV! ^(!DEVDISP!^) phien ban !VER! khong co file anh goc tuong ung
echo    Ho tro: K100 Pro 306/307/404/405/406/407    K100 Pro Max 306/308/310/404/405/407/408/409
echo    Can file: bin\!DEV!\!VER!\init_boot!VER!.img
set "PMSG=Khong co file anh tuong ung" & goto PM

rem ====================================================
rem  [1] Quy trinh mo khoa thuong: su -> [3] Gia khoa mo khoa -> [5] Khoi phuc abl chinh hang
rem     Xoa du lieu thuc hien o buoc cuoi cung

rem ====================================================

:F1
call :TTL "Mo khoa [1]"
call :DRV_GATE
if errorlevel 1 goto MENU

:F1_ASK
set "F1SEL="
echo ==================================================
echo    [1] Quy trinh mo khoa chuan + KernelSU
echo ==================================================
echo      %BOLD%%CC%[1]%C0% %CW%Che do tu dong%C0%      %CR%%BOLD%[Khong khuyen dung]%C0%  Chi qua fastboot chu cam, khong can bam phim dien thoai
echo      %BOLD%%CC%[2]%C0% %CW%Ban bam phim cung%C0%   %CG2%%BOLD%[Khuyen dung]%C0%        Khi man hinh dau tien hien chu trang thi bam Giam am luong vao superfastboot trang
echo      [0] Quay lai
echo ==================================================
set /p "F1SEL=  Vui long chon [0-2]: "
call :NORM_ANS F1SEL
if "!F1SEL!"=="0" goto MENU
if "!F1SEL!"=="1" goto F1_AUTO
if "!F1SEL!"=="2" goto F1_KEY
echo    %CR%%BOLD%[!BANG!]%C0% Chi nhan 0 / 1 / 2, vui long chon lai
goto F1_ASK

rem ====================================================
rem  [1-2] Ban bam phim goc: Lay quyen -> Gia khoa -> Mo khoa qua superfastboot trang
rem        -> Tra abl goc + Xoa efisp + Xoa du lieu
rem ====================================================

:F1_KEY
set "ERR=" & set "FBERR="
set "AUTOUNL=" & set "UODONE="
call :TTL "Dang mo khoa [1]"
call :LOG "==== [1] Quy trinh mo khoa thuong ===="
call :SAY "Bat dau quy trinh mo khoa thuong, se xoa toan bo du lieu"
echo ==================================================
echo    [1-2] Ban bam phim cung  Quy trinh mo khoa chuan  %CG2%%BOLD%[Khuyen dung]%C0%
echo ==================================================
echo    Cac buoc: Lay quyen su -^> Cai gia khoa -^> Mo khoa superfastboot
echo              -^> Khoi phuc abl goc + xoa efisp + xoa du lieu
echo    Ket qua: Da mo khoa BL / abl goc / KernelSU giu root / Xoa sach du lieu
echo --------------------------------------------------
if not "!ST!"=="device" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong phat hien thiet bi ^(adb^), vui long ket noi dien thoai va cap quyen Go loi USB
    set "PMSG=Da huy" & goto PM
)
call :ENSURE_ROOT
if errorlevel 1 goto MENU
call :GUARD_VER
if errorlevel 1 goto MENU
call :CONFIRM_YN "Xac nhan thuc hien quy trinh mo khoa day du? Se xoa sach du lieu"
if errorlevel 1 goto MENU
set "RBOK=1"
set "CDOK=1"
echo.
echo %CC%== Buoc 1/3: Cai dat gia khoa (luc nay chua xoa du lieu) ...%C0%
call :PUSH_FAKE
if errorlevel 1 (
    set "FMSG=Day/kiem tra file anh khong dat, chua ghi bat ky phan vung nao"
    set "FNEXT=Quay ve menu chinh chay lai [1]"
    call :FAIL
    set "PMSG=Day file that bai" & goto PM
)
call :DD_FAKE
if errorlevel 1 (
    set "FMSG=Ghi gia khoa that bai, dien thoai co the moi ghi duoc mot nua"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay lai [1] Ban bam phim (se ghi de lai toan bo)"
    call :FAIL
    set "PMSG=Ghi that bai" & goto PM
)
echo.
echo %CC%== Buoc 2/3: Khoi dong lai vao superfastboot trang va mo khoa%C0%
echo    Vui long nhin ky man hinh dien thoai:
echo      Khi man hinh dau tien hien 2 dong chu trang, nhan nhanh [Giam am luong]^, hien dong thu 3 la thanh cong
echo      Volume Down Key detected, entering Fastboot mode...
echo    %CY%%BOLD%[!BANG!] Ghi xong se khoi dong lai: Khi man hinh dau hien chu trang hay nhan giu Giam am luong%C0%
echo    %CY%[!BANG!] Neu khong bam kip ma may vao he thong, script se tu dong khoi dong lai de thu lai%C0%
call :REBOOT_GATE
if errorlevel 1 (echo    [Huy] Chua khoi dong lai & set "PMSG=Da huy" & goto PM)
call :GOTO_MODE white 0
if errorlevel 1 (
    set "FMSG=2/3 That bai: Khong vao duoc superfastboot trang (chua khoi phuc / chua mo khoa)"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay [5]"
    call :FAIL
    set "PMSG=Chua vao superfastboot trang" & goto PM
)
call :UNLOCK_ALL
if errorlevel 1 (
    set "FMSG=2/3 Mo khoa that bai (chua mo khoa)"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay [5]"
    call :FAIL
    set "PMSG=Mo khoa that bai" & goto PM
)
rem Mo khoa xong dien thoai tu khoi dong lai vao he thong: cho no roi khoi fastboot truoc, tranh phan ket nham "dang khoi dong lai" thanh con o chu cam
call :WAIT_LEAVE 30

:F1_RESTORE
echo.
echo %CC%== Buoc 3/3: Vao fastboot chu cam, roi tra abl goc + xoa efisp + xoa du lieu ...%C0%
rem Phan ket chi di 1 duong: :ENSURE_UNLOCKED dua dien thoai ve "chu cam + da mo khoa + phan vung quan trong da mo khoa"
rem   Ban tu dong mo khoa xong da dung san o chu cam  -^> qua luon
rem   Ban bam phim mo khoa xong se bat vao he thong   -^> dung bam gi ca, script dung adb reboot bootloader keo ve chu cam
rem   Lan truoc dut o chu cam nhung chua mo khoa      -^> tu dong bo sung fastboot oem unlock
rem Khuc nay dien thoai dang trong luc khoi dong lai nen tam bien mat, khong phai thieu driver: tat han popup cai driver
set "DRV_PROMPTED=1"
call :ENSURE_UNLOCKED
if errorlevel 1 (
    set "FMSG=3/3 That bai: Khong vao duoc fastboot chu cam, hoac mo khoa chua xong"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay [5]"
    call :FAIL
    set "PMSG=Chua vao fastboot chu cam" & goto PM
)
call :RESTORE_CORE
if errorlevel 1 (
    call :RFAILCN
    set "FMSG=3/3 That bai: Khoi phuc bi gian doan - !RFAILTXT!"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay [5]"
    call :FAIL
    set "PMSG=Khoi phuc bi gian doan" & goto PM
)
echo.
set "OKMSG=Quy trinh mo khoa thuong hoan tat: Da mo khoa + abl goc + giu root + da gui lenh xoa du lieu" & call :OK
echo    Sau khi khoi dong lai lan dau bat may se hoi cham, la binh thuong
call :FB_REBOOT
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [1-1] Mo khoa chuan che do tu dong: Chi di qua fastboot chu cam, khong can bam phim
rem        Cac buoc giong het [1-2], chi doi 2 file mo khoa nap qua adb
rem       bin\unlock\abl_unlock.img  -> abl_a / abl_b
rem       bin\unlock\efisp_unlock.efi -> efisp
rem        Lenh mo khoa doi thanh fastboot oem unlock, mo khoa xong roi thang vao :F1_RESTORE de khoi phuc
rem ====================================================

:F1_AUTO
call :SAFE_BANNER
set "ERR=" & set "FBERR="
set "AUTOUNL=" & set "UODONE="
call :TTL "Mo khoa tu dong [1-1]"
call :LOG "==== [1-1] Mo khoa chuan che do tu dong ===="
call :SAY "Bat dau mo khoa chuan che do tu dong, se xoa toan bo du lieu"
echo ==================================================
echo    [1-1] Che do tu dong  Chi di qua fastboot chu cam  %CR%%BOLD%[Khong khuyen dung]%C0%
echo ==================================================
echo    Cac buoc: Lay quyen -^> Ghi file mo khoa -^> Tu dong vao fastboot chu cam
echo              -^> fastboot oem unlock -^> Tu dong quay lai fastboot chu cam
echo              -^> Khoi phuc abl goc + xoa efisp + xoa du lieu
echo    Ca qua trinh khong can bam bat ky phim nao tren dien thoai
echo --------------------------------------------------

if not "!ST!"=="device" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong phat hien thiet bi ^(adb^), vui long ket noi dien thoai va cap quyen Go loi USB
    set "PMSG=Da huy" & goto PM
)

call :ENSURE_ROOT
if errorlevel 1 goto MENU

call :GUARD_VER
if errorlevel 1 goto MENU

call :CONFIRM_YN "Xac nhan thuc hien mo khoa chuan che do tu dong? Se xoa sach du lieu"
if errorlevel 1 goto MENU
set "RBOK=1"

set "CDOK=1"

echo.
echo %CC%== Buoc 1/3: Ghi file mo khoa (luc nay chua xoa du lieu) ...%C0%
call :PUSH_AUTO
if errorlevel 1 (
    set "FMSG=Day/kiem tra file khong dat, chua ghi bat ky phan vung nao"
    set "FNEXT=Quay ve menu chinh chay lai [1] Tu dong"
    call :FAIL
    set "PMSG=Day file that bai" & goto PM
)

call :DD_FAKE
if errorlevel 1 (
    set "FMSG=Ghi phan vung that bai, dien thoai co the moi ghi duoc mot nua"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay lai [1] Tu dong (se ghi de lai toan bo)"
    call :FAIL
    set "PMSG=Ghi that bai" & goto PM
)

echo.
echo %CC%== Buoc 2/3: Tu dong khoi dong lai vao fastboot chu cam va mo khoa ...%C0%
call :REBOOT_GATE
if errorlevel 1 (echo    [Huy] Chua khoi dong lai & set "PMSG=Da huy" & goto PM)

call :GOTO_MODE orange 0
if errorlevel 1 (
    set "FMSG=Khong vao duoc fastboot chu cam (phan vung da ghi, gio bat may = cham than do)"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay [5]"
    call :FAIL
    set "PMSG=Chua vao fastboot" & goto PM
)

call :UNLOCK_OEM
if errorlevel 1 (
    set "FMSG=Mo khoa chua hoan tat (phan vung da ghi, gio bat may = cham than do)"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay [5]"
    call :FAIL
    set "PMSG=Mo khoa chua xong" & goto PM
)

echo.
set "AUTOUNL=1"
set "UODONE=1"
goto F1_RESTORE

rem ====================================================
rem  [10] Chi mo khoa: Mo khoa tren superfastboot mau trang, khong sua phan vung / khong xoa du lieu
rem       reboot thuong -> superfastboot mau trang -> unlock + unlock_critical
rem       -> dien thoai tu dong khoi dong lai -> khong bam gi ca -> fastboot mau cam kiem tra lai

rem ====================================================

:F10
set "ERR=" & set "FBERR="
call :TTL "Chi mo khoa [10]"
call :LOG "==== [10] superfastboot chi mo khoa ===="
call :SAY "Bat dau che do superfastboot chi mo khoa"
echo ==================================================
echo    [10] superfastboot chi mo khoa
echo ==================================================
echo    Khong sua bat ky phan vung nao, khong xoa du lieu, chi gui unlock + unlock_critical
echo    Giao dien trang / cam do script tu dong phan dinh va chon lenh, chi can thao tac theo huong dan
echo --------------------------------------------------
call :STATE
if /i "!DEVSTATE!"=="none" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong phat hien thiet bi ^(ca adb / fastboot deu khong co^)
    echo    Vui long ket noi dien thoai va cap quyen Go loi USB, hoac thu cong vao fastboot truoc
    set "PMSG=Da huy" & goto PM
)
rem Khi adb doc duoc he thong moi kiem tra phien ban; o fastboot thuan khong doc duoc phien ban, ban than mo khoa khong phu thuoc phien ban, cho qua
if "!ST!"=="device" (
    call :GUARD_SYS
    if errorlevel 1 goto MENU
)
call :CONFIRM_YN "Sap khoi dong lai va mo khoa BL + phan vung quan trong (khong xoa du lieu), xac nhan thuc hien?"
if errorlevel 1 goto MENU
call :GOTO_MODE white 0
if errorlevel 1 (
    set "FMSG=Khong vao duoc superfastboot trang"
    set "FNEXT=Quay ve menu chinh chay lai [10]"
    call :FAIL
    set "PMSG=Chua vao superfastboot trang" & goto PM
)
call :UNLOCK_ALL F10
if defined UA_REPEAT (
    set "PMSG=Mo khoa trung lap" & goto PM
)
if errorlevel 1 (
    set "FMSG=Mo khoa that bai, chua flash bat ky gi"
    set "FNEXT=Quay ve menu chinh chay lai [10]"
    call :FAIL
    set "PMSG=Mo khoa that bai" & goto PM
)
echo.
set "OKMSG=Chi mo khoa hoan tat: Da mo khoa BL + Da mo khoa phan vung quan trong (du lieu khong xoa)" & call :OK
echo    %CY%[!BANG!] Dien thoai se tu dong khoi dong lai vao he thong, khong can dung den no%C0%
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [2] Chua mo khoa -> Cai dat gia khoa BL (giu du lieu)

rem ====================================================

:F2
set "ERR=" & set "FBERR="
call :TTL "Dang cai gia khoa [2]"
call :LOG "==== [2] Cai dat gia khoa (may chua mo khoa) ===="
call :SAY "Bat dau cai dat gia khoa, giu nguyen du lieu"
call :ENSURE_ROOT
if errorlevel 1 goto MENU
call :GUARD_VER
if errorlevel 1 goto MENU
call :CONFIRM_YN "Sap ghi gia khoa (phan vung abl), giu nguyen du lieu, xac nhan thuc hien?"
if errorlevel 1 goto MENU
set "RBOK=1"
call :PUSH_FAKE
if errorlevel 1 (
    set "FMSG=Day/kiem tra file gia khoa khong dat, chua ghi bat ky phan vung nao"
    set "FNEXT=Quay ve menu chinh chay lai [2]"
    call :FAIL
    set "PMSG=Day file that bai" & goto PM
)
call :DD_FAKE
if errorlevel 1 (
    set "FMSG=Ghi gia khoa that bai, dien thoai co the moi ghi duoc mot nua"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay lai [2]"
    call :FAIL
    set "PMSG=Ghi that bai" & goto PM
)
echo.
echo %CC%== Cai dat gia khoa hoan tat (Giu nguyen du lieu).%C0%
call :REBOOT_GATE
if errorlevel 1 (echo    [Huy] Chua khoi dong lai & set "PMSG=Da huy" & goto PM)
%ADB% !ADBFLAGS! -s !SER! reboot
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [3] Chua mo khoa -> Cai dat gia khoa + mo khoa superfastboot (giu du lieu)

rem ====================================================

:F3
set "ERR=" & set "FBERR="
call :TTL "Dang mo khoa [3]"
call :LOG "==== [3] Gia khoa + Mo khoa ===="
call :SAY "Bat dau gia khoa mo khoa, giu nguyen du lieu"
call :ENSURE_ROOT
if errorlevel 1 goto MENU
call :GUARD_VER
if errorlevel 1 goto MENU
call :CONFIRM_YN "Sap ghi gia khoa va vao superfastboot mo khoa, giu nguyen du lieu, xac nhan thuc hien?"
if errorlevel 1 goto MENU
set "RBOK=1"
call :PUSH_FAKE
if errorlevel 1 (
    set "FMSG=Day/kiem tra file gia khoa khong dat, chua ghi bat ky phan vung nao"
    set "FNEXT=Quay ve menu chinh chay lai [3]"
    call :FAIL
    set "PMSG=Day file that bai" & goto PM
)
call :DD_FAKE
if errorlevel 1 (
    set "FMSG=Ghi gia khoa that bai, dien thoai co the moi ghi duoc mot nua"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay lai [3]"
    call :FAIL
    set "PMSG=Ghi that bai" & goto PM
)
echo.
echo ==================================================
echo   Sap khoi dong lai vao superfastboot mau trang de mo khoa
echo   Vui long nhin ky man hinh dien thoai:
echo     Khi man hinh dau tien hien 2 dong chu trang, nhan nhanh [Giam am luong]^, hien dong thu 3 la thanh cong
echo     Hien dong Volume Down Key detected, entering Fastboot mode...
echo ==================================================
call :REBOOT_GATE
if errorlevel 1 (echo    [Huy] Chua khoi dong lai & set "PMSG=Da huy" & goto PM)
call :GOTO_MODE white 0
if errorlevel 1 (
    set "FMSG=Khong vao duoc superfastboot trang, chua mo khoa"
    set "FNEXT=Quay ve menu chinh chay [10] de mo khoa bo sung"
    call :FAIL
    set "PMSG=Chua vao superfastboot trang" & goto PM
)
call :UNLOCK_ALL
if errorlevel 1 (
    set "FMSG=Mo khoa that bai, chua lam cac buoc tiep theo"
    set "FNEXT=Quay ve menu chinh chay [10] de mo khoa bo sung"
    call :FAIL
    set "PMSG=Mo khoa that bai" & goto PM
)
echo %CC%== Quy trinh mo khoa hoan tat ^(cac muc da mo khoa tu dong bo qua, khong gui lai lenh^)%C0%
echo    %CY%[!BANG!] Mo khoa superfastboot khong xoa du lieu%C0%
echo    Luu y: Duoi gia khoa getprop se hien "Da khoa"; menu chinh nhan ra gia khoa se hien "Da gia khoa" ^(can root^)
echo    Xac minh da mo khoa/da root hay chua: Cai thu cong KernelSU de xem
echo    %CY%[!BANG!] Dien thoai se tu dong khoi dong lai vao he thong, khong can dung den no%C0%
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [4] Da mo khoa -> Cai dat gia khoa BL (xoa du lieu)

rem ====================================================

:F4
set "ERR=" & set "FBERR="
call :TTL "Dang cai gia khoa [4]"
call :LOG "==== [4] Cai dat gia khoa (da mo khoa) ===="
call :SAY "Bat dau cai dat gia khoa, se xoa du lieu"
call :GUARD_VER
if errorlevel 1 goto MENU
call :CONFIRM_YN "Sap flash abl va xoa toan bo du lieu, xac nhan thuc hien?"
if errorlevel 1 goto MENU
set "RBOK=1"
set "CDOK=1"
call :ENSURE_FB
if errorlevel 1 (
    set "FMSG=Khong vao duoc fastboot chu cam, da chan: chua ghi bat ky phan vung nao"
    set "FNEXT=Xu ly xong loi phia tren roi chay lai [4]"
    call :FAIL
    set "PMSG=Da huy" & goto PM
)
rem --- Truoc khi flash abl(phan vung quan trong) phai mo khoa critical, neu khong se bi "tren OKAY duoi FAILED" ---
call :REQUIRE_ORANGE
if errorlevel 1 (
    set "FMSG=Chua mo khoa phan vung quan trong, da chan: chua ghi bat ky phan vung nao"
    set "FNEXT=Vao [10] mo khoa bo sung truoc, mo khoa xong quay lai chay [4]"
    call :FAIL
    set "PMSG=Da huy" & goto PM
)
call :FBFLASH_FAKE
if errorlevel 1 (
    set "FMSG=Flash gia khoa that bai, dien thoai co the moi ghi duoc mot nua"
    set "FNEXT=Khong dung dien thoai / khong rut cap, quay ve menu chinh chay lai [4]"
    call :FAIL
    set "PMSG=Flash that bai" & goto PM
)
call :CLEAR_DATA_FB
if errorlevel 1 (
    echo    %CR%[!BANG!] Gia khoa da ghi, nhung xoa du lieu chua thanh cong, da dung ^(chua khoi dong lai^)%C0%
    set "PMSG=Xoa du lieu that bai"
    goto PM
)
set "OKMSG=Da cai xong gia khoa: Dien thoai se tu Chua khoa doi sang hien thi Da khoa (menu chinh nhan la Da gia khoa)" & call :OK
echo    Xac minh da mo khoa/da root hay chua: Cai thu cong KernelSU de xem
call :FB_REBOOT
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [5] Go gia khoa BL (khoi phuc abl + xoa efisp, giu nguyen init_boot/KSU)

rem ====================================================

:F5
set "ERR=" & set "FBERR="
set "AUTOUNL=" & set "UODONE="
call :TTL "Dang go gia khoa [5]"
call :LOG "==== [5] Go gia khoa ===="
call :SAY "Bat dau go gia khoa, se xoa du lieu"
call :GUARD_VER
if errorlevel 1 goto MENU
echo ==================================================
echo    [5] Go gia khoa BL / Tiep tuc sau khi bi gian doan
echo ==================================================
echo    Lam gi: Tra lai abl goc + xoa efisp + xoa sach du lieu
echo    Chay lai duoc: Lan truoc flash giua chung bi dut, cu chay lai them lan nua, lam lai tu buoc 1
echo    Tu dong chuyen: Chu trang se tu dong quay ve chu cam
echo    Chua mo khoa: Hoi lai lan truoc dung che do nao; che do tu dong se tu bo sung oem unlock / unlock_critical
echo --------------------------------------------------
call :CONFIRM_YN "Sap khoi phuc abl + xoa efisp va xoa toan bo du lieu, xac nhan thuc hien?"
if errorlevel 1 goto MENU
set "RBOK=1"
set "CDOK=1"
echo %CC%== Kiem tra giao dien va trang thai mo khoa ...%C0%
call :ENSURE_UNLOCKED
if errorlevel 1 (
    set "FMSG=Khong vao duoc fastboot chu cam, hoac mo khoa chua xong"
    set "FNEXT=Khong dung dien thoai / khong rut cap, chay lai [5] mot lan nua"
    call :FAIL
    set "PMSG=Mo khoa chua xong" & goto PM
)
call :RESTORE_CORE
if errorlevel 1 (
    call :RFAILCN
    set "FMSG=Khoi phuc bi gian doan (!RFAILTXT!)"
    set "FNEXT=Khong dung dien thoai / khong rut cap, chay lai [5] mot lan nua"
    call :FAIL
    set "PMSG=Khoi phuc bi gian doan" & goto PM
)
set "OKMSG=Da go gia khoa: Da khoi phuc abl goc + xoa efisp" & call :OK
call :FB_REBOOT
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [6] Sao luu phan vung

rem ====================================================

:F6
set "ERR=" & set "FBERR="
call :ENSURE_ROOT
if errorlevel 1 goto MENU
call :TTL "Dang sao luu [6]"
call :LOG "==== [6] Sao luu phan vung ===="
call :SAY "Dang sao luu"
call :BACKUP
if errorlevel 1 (
    set "FMSG=Sao luu that bai, co phan vung xuat khong thanh cong"
    set "FNEXT=Kiem tra ket noi dien thoai roi quay ve menu chinh chay lai [6]"
    call :FAIL
    set "PMSG=Sao luu that bai" & goto PM
)
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  [7] Tu kiem tra (khong pha huy) -- Khuyen nghi chay dau tien
rem   Chu do dung PowerShell Write-Host xuat ra: Lenh color cua cmd se ve lai toan man hinh,
rem   in xong goi color 07 ngay se bien chu do vua viet thanh mau trang, nen khong dung color duoc

rem ====================================================

:F7
set "ERR=" & set "FBERR="
call :DETECT
call :LOG "==== [7] Tu kiem tra ===="
call :SAY "Bat dau tu kiem tra"
set "SCERR=0"
set "SCLIST="
echo ================= Tu kiem tra =================
echo    Khuyen nghi chay muc nay dau tien khi moi su dung, chi doc kiem tra, khong thay doi thiet bi
echo.
echo [File cong cu]
set /a SCFOK=0
set /a SCFMISS=0
for %%f in (
"bin\adb.exe"
"bin\fastboot.exe"
"bin\AdbWinApi.dll"
"bin\AdbWinUsbApi.dll"
"bin\getroot.bat"
"bin\su"
"bin\tp"
"bin\images.manifest"
"bin\fake\abl_fake.img"
"bin\fake\efisp_fake.img"
"bin\fake\efisp_fake_athens.img"
"bin\unlock\abl_unlock.img"
"bin\unlock\efisp_unlock.efi"
"bin\unlock\efisp_unlock_athens.efi"
"bin\alarm.wav"
"bin\_say.vbs"
"bin\_alarm.vbs"
"bin\_kill.vbs"
"bin\k100pm_play.bat"
"bin\k100pm_diag.bat"
"bin\p98260\timer_songyuan"
"bin\p98260\timer_songyuan310"
"bin\p98260\timer_athens307"
"bin\p98260\timer_songyuan409"
"bin\p98260\b2.sh"
"手动命令.bat"
"KernelSU_v3.3.1_32680-release.apk"
"一键安装安卓驱动_V1.0.5\一键安装安卓驱动.exe"
) do call :VFILE "%%~f"
if !SCFMISS! GTR 0 (
    call :SC_ADD "File cong cu bi thieu !SCFMISS! file ^(xem danh sach phia tren^)"
    set /a SCERR+=1
) else (
    echo    --- Du !SCFOK! file
)
rem Kiem tra tung payload trong 3 file: 306 dung chung 2 may, 404/405 moi ban 1 file, hong bat ky file nao cung khong lay quyen duoc
set "PASV=!PAYLOAD!"
for %%p in (elf_306.bin elf_404.bin elf_405.bin) do (
    set "PAYLOAD=%~dp0bin\%%p"
    call :CHK_PAYLOAD
    if defined PAYERR (
        call :SC_ADD "Payload %%p khong day du: !PAYERR!"
        set /a SCERR+=1
    )
    if defined PAYWARN call :SC_ADD "!PAYWARN!"
)
set "PAYLOAD=!PASV!"
echo.
echo [Moi truong]
rem Doan nay moi muc deu tuong ung voi loi thuc te, khong phai viet cho co

rem 1) Thu muc log adb bat buoc phai ghi duoc: tu platform-tools 37 daemon ghi <TEMP>\adb.log,
rem    khong ghi duoc la daemon thoat loi ngay, bieu hien la "failed to start daemon"
set "SCEPROBE="
>"!ADBLOGDIR!\_sc.tmp" echo 1 2>nul
if exist "!ADBLOGDIR!\_sc.tmp" (set "SCEPROBE=1" & del /f /q "!ADBLOGDIR!\_sc.tmp" >nul 2>&1)
if defined SCEPROBE (
    echo    Thu muc log adb           OK  ^(!ADBLOGDIR!^)
) else (
    set "SCMSG=Thu muc log adb           Khong ghi duoc"
    call :SC_RED
    call :SC_ADD "Thu muc log adb khong ghi duoc: !ADBLOGDIR! ^(adb chac chan khong chay duoc^)"
    set /a SCERR+=1
)
echo    ANDROID_ADB_LOG_PATH      !ANDROID_ADB_LOG_PATH!

rem 2) TEMP goc cua he thong co on khong: khong on la nguyen nhan goc khien may nay khong bat duoc adb
set "SCTW="
if defined ORIG_TEMP (
    >"!ORIG_TEMP!\_k100pm.tmp" echo 1 2>nul
    if exist "!ORIG_TEMP!\_k100pm.tmp" (set "SCTW=1" & del /f /q "!ORIG_TEMP!\_k100pm.tmp" >nul 2>&1)
)
if defined SCTW (
    echo    TEMP goc he thong         !ORIG_TEMP!  ^(Ghi duoc^)
) else (
    echo    TEMP goc he thong         !ORIG_TEMP!  %CY%Khong ghi duoc%C0%
    echo    %CGY%                           Da tu dong cach ly vao _tmp, cong cu khong bi anh huong%C0%
    call :SC_ADD "%TEMP% he thong khong ghi duoc: adb khong ghi duoc adb.log nen khong chay ^(cong cu nay da tu cach ly, khong anh huong^)"
)

rem 3) Phan hoi cua adb server
set "SCSRV="
for /f "delims=" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%a"=="List of devices attached" set "SCSRV=1"
if defined SCSRV (
    echo    May chu adb               Phan hoi OK
) else (
    set "SCMSG=May chu adb               Khong phan hoi"
    call :SC_RED
    call :SC_ADD "May chu adb khong phan hoi: Chon [15] -> [7] Sua loi -> Sua adb daemon"
    set /a SCERR+=1
)

rem 4) Cong 5037 dang bi ai chiem
set "SCPORT=Trong"
set "ADBPID="
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr /r /c:"127.0.0.1:5037 .*LISTENING"') do set "ADBPID=%%p"
if defined ADBPID (
    set "SCPORT=Bi chiem boi PID !ADBPID!"
    set "SCEXE="
    for /f "delims=" %%e in ('%PWSH% -NoProfile -Command "(Get-Process -Id !ADBPID! -ErrorAction SilentlyContinue).Path" 2^>nul') do set "SCEXE=%%e"
    if defined SCEXE (
        echo(!SCEXE!|findstr /i /c:"%~dp0bin" >nul 2>&1 && (
            set "SCPORT=adb cua cong cu nay ^(PID !ADBPID!^)"
        )
        echo(!SCEXE!|findstr /i /c:"%~dp0bin" >nul 2>&1 || (
            set "SCPORT=!SCPORT! !SCEXE!"
            call :SC_ADD "Cong 5037 bi phan mem ngoai chiem: !SCEXE! ^(tat no di hoac de cong cu tu chuyen sang 5038^)"
        )
    )
)
echo    Cong 5037                 !SCPORT!

rem 5) Thiet bi dang online va thiet bi dang chon
echo    Thiet bi truc tuyen       !SERCNT! may, dang chon !SER!

rem 6) Thanh phan phan chieu man hinh
set "SCSCRCPY="
if exist "%~dp0bin\scrcpy\scrcpy.exe" if exist "%~dp0bin\scrcpy\scrcpy-server" set "SCSCRCPY=1"
if defined SCSCRCPY (
    echo    Phan chieu scrcpy         OK
) else (
    echo    Phan chieu scrcpy         %CY%Chua cai dat%C0%
    echo    %CGY%                           Chi can giai nen scrcpy-win64 vao bin\scrcpy\%C0%
)

rem 7) Phien ban adb / fastboot
set "SCADBV=" & set "SCFBV="
for /f "tokens=2" %%v in ('%ADB% !ADBFLAGS! version 2^>nul ^| findstr /b /i /c:"Version "') do if not defined SCADBV set "SCADBV=%%v"
if not defined SCADBV for /f "tokens=5" %%v in ('%ADB% !ADBFLAGS! version 2^>nul ^| findstr /i /c:"Android Debug Bridge version"') do if not defined SCADBV set "SCADBV=%%v"
if not defined SCADBV set "SCADBV=Khong doc duoc"
for /f "delims=" %%v in ('%FB% --version 2^>nul ^| findstr /i /c:"fastboot"') do if not defined SCFBV set "SCFBV=%%v"
echo    Phien ban adb             !SCADBV!
if defined SCFBV echo    Phien ban fastboot        !SCFBV!

rem 8) Dung luong o dia con trong: sao luu phan vung can cho trong, duoi 5GB nhac truoc
set "SCFREE="
for /f "delims=" %%a in ('%PWSH% -NoProfile -Command "[math]::Round((Get-Item '%~dp0.').PSDrive.Free/1GB,1)" 2^>nul') do set "SCFREE=%%a"
if defined SCFREE (
    echo    O dia con trong           !SCFREE! GB
    for /f "delims=" %%b in ('%PWSH% -NoProfile -Command "if ((Get-Item '%~dp0.').PSDrive.Free -lt 5GB) { 'LOW' }" 2^>nul') do (
        call :SC_ADD "O dia con trong duoi 5GB ^(!SCFREE! GB^), sao luu phan vung co the that bai"
    )
)
echo.
echo [Thiet bi]
set "UNAUTH="
for /f "tokens=2" %%b in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%b"=="unauthorized" set "UNAUTH=1"
if "!ST!"=="device" (
    echo    Ket noi adb                OK  ^(!SER!^)
) else (
    if defined UNAUTH (
        set "SCMSG=Ket noi adb                Chua cap quyen"
        call :SC_RED
        call :SC_ADD "Thiet bi chua cap quyen: Vui long bam Cho phep go loi USB tren dien thoai roi thu lai"
    ) else (
        set "SCMSG=Ket noi adb                Chua ket noi"
        call :SC_RED
        call :SC_ADD "Khong phat hien thiet bi adb: Vui long ket noi dien thoai va bam Cho phep go loi USB tren may"
    )
    set /a SCERR+=1
)
set "FBANY="
for /f "tokens=1" %%f in ('%FB% devices 2^>nul') do set "FBANY=%%f"
if defined FBANY (
    echo    Ket noi fastboot           OK  ^(!FBANY!^)
) else (
    echo    Ket noi fastboot           Chua ket noi ^(binh thuong, chi co khi o che do fastboot^)
)
if "!ST!"=="device" (
    set "SHOK="
    for /f "delims=" %%r in ('%ADB% !ADBFLAGS! -s !SER! shell echo SC_OK 2^>nul') do if "%%r"=="SC_OK" set "SHOK=1"
    if defined SHOK (
        echo    Phan hoi adb shell         OK
    ) else (
        set "SCMSG=Phan hoi adb shell         Khong phan hoi"
        call :SC_RED
        call :SC_ADD "adb liet ke duoc thiet bi nhung shell khong phan hoi, vui long rut ra cam lai USB"
        set /a SCERR+=1
    )
    set "PARTOUT="
    for /f "delims=" %%p in ('%ADB% !ADBFLAGS! -s !SER! shell "ls /dev/block/by-name/abl_a" 2^>nul') do set "PARTOUT=%%p"
    if "!PARTOUT!"=="!BLK!/abl_a" (
        echo    Node phan vung             OK
    ) else (
        echo    Node phan vung             Doc that bai ^(chi nhac nho^)
    )
)
echo.
echo [Trang thai he thong]
if "!ST!"=="device" (
    if not defined DEV (
        set "SCMSG=Dong may                   Khong ro"
        call :SC_RED
        call :SC_ADD "Khong doc duoc ma dong may: Tat ca menu flash/lay quyen se tu choi thuc thi"
        set /a SCERR+=1
    ) else (
        echo    Dong may                   !DEV!  ^(!DEVDISP!^)
    )
    if "!VER!"=="Khong ro" (
        set "SCMSG=Phien ban he thong         Khong ro"
        call :SC_RED
        call :SC_ADD "Khong nhan dien duoc phien ban: Cac menu flash se tu choi thuc thi"
        set /a SCERR+=1
    ) else (
        echo    Phien ban he thong         !VER!
        set "GSOK="
        if /i "!DEV!"=="athens" (
            for %%v in (306 307 404 405 406 407) do if "!VER!"=="%%v" set "GSOK=1"
        )
        if /i "!DEV!"=="songyuan" (
            for %%v in (306 308 310 404 405 407 408 409) do if "!VER!"=="%%v" set "GSOK=1"
        )
        if not defined GSOK (
            set "SCMSG=Phien ban he thong         Khong ho tro"
            call :SC_RED
            call :SC_ADD "Dong may !DEV! khong ho tro phien ban !VER!: Flash va lay quyen se bi tu choi"
            set /a SCERR+=1
        )
    )
    echo    Trang thai khoa            !LOCKED!
    if "!LOCKED!"=="Khong ro" (
        set "SCMSG=Trang thai khoa            Khong ro"
        call :SC_RED
        call :SC_ADD "Khong doc duoc trang thai khoa ro.boot.flash.locked"
        set /a SCERR+=1
    )
) else (
    echo    Dong may                   Chua doc ^(thiet bi chua ket noi^)
    echo    Phien ban he thong         Chua doc ^(thiet bi chua ket noi^)
    echo    Trang thai khoa            Chua doc ^(thiet bi chua ket noi^)
)
echo.
echo [File anh (image)]
rem abl_fake.img / efisp_fake.img da duoc kiem tra trong danh sach [File cong cu]
rem Phien ban ho tro cua 2 dong may khac nhau, liet ke rieng: athens khong co 308, songyuan khong co 307
set /a SCMISS=0
for %%v in (306 307 404 405 406 407) do call :SC_IMG athens %%v
for %%v in (306 308 310 404 405 407 408 409) do call :SC_IMG songyuan %%v
echo.
echo [Tinh toan ven file anh]
if not exist "%~dp0bin\images.manifest" (
    echo    Khong tim thay images.manifest, bo qua kiem tra hash
) else (
    set /a VOK=0
    set /a VBAD=0
    set /a VMISS=0
    for /f "usebackq tokens=1,2,3,*" %%a in ("%~dp0bin\images.manifest") do call :VONE "%%a" "%%b" "%%c" "%%d"
    echo    Dat !VOK! muc, Bat thuong !VBAD! muc, Thieu !VMISS! muc
    if !VBAD! GTR 0 (
        call :SC_ADD "Kiem tra tinh toan ven file anh that bai !VBAD! muc ^(kich thuoc/hash khong khop, co the tai chua xong^)"
        set /a SCERR+=1
    )
)
if !SCMISS! GTR 0 (
    call :SC_ADD "Co !SCMISS! file anh phien ban bi thieu, phien ban tuong ung khong duoc thuc hien flash"
    set /a SCERR+=1
)
echo.
echo [SHA256 tren may tinh]
call :FHASH "fake\abl_fake.img" & if defined H1 echo    !H1!  fake\abl_fake.img
call :FHASH "fake\efisp_fake.img" & if defined H1 echo    !H1!  fake\efisp_fake.img
call :FHASH "fake\efisp_fake_athens.img" & if defined H1 echo    !H1!  fake\efisp_fake_athens.img
call :FHASH "unlock\efisp_unlock.efi" & if defined H1 echo    !H1!  unlock\efisp_unlock.efi
call :FHASH "unlock\efisp_unlock_athens.efi" & if defined H1 echo    !H1!  unlock\efisp_unlock_athens.efi
echo [Thu muc sao luu]
if exist "%~dp0_backup" (
    echo    _backup ton tai
) else (
    echo    _backup khong ton tai, lan sao luu dau tien se tu dong tao
)
echo ========================================
if !SCERR! GTR 0 (
    echo [Ban ghi van de]
    call :SC_SHOW
) else (
    echo    %CG2%[OK]%C0% Tat ca kiem tra deu dat, co the bat dau thao tac
)
call :LOG "Ket thuc tu kiem tra: Van de !SCERR! muc"
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ====================================================
rem  Chuong trinh con

rem ====================================================
rem ---- Tim va cai dat Trinh quan ly KernelSU (dung chung cho [8] / [12] / [15-8]) ----

:INSTALL_KSU_APK
set "KSUAPK="
if exist "%~dp0KernelSU_v3.3.1_32680-release.apk" set "KSUAPK=%~dp0KernelSU_v3.3.1_32680-release.apk"
if not defined KSUAPK for %%f in ("%~dp0KernelSU*.apk") do if not defined KSUAPK set "KSUAPK=%%~ff"
if not defined KSUAPK (
    echo    %CGY%[Goi y] Trong thu muc khong co APK Trinh quan ly KernelSU, bo qua cai dat%C0%
    exit /b 0
)
if not defined SER exit /b 0
echo    Dang cai dat Trinh quan ly KernelSU ...
call :INSTALL_APK
exit /b %errorlevel%

rem ---- Cai dat APK: Duong dan di qua bien !KSUAPK!, khong qua phan tich tham so call ----
rem   -r cai de / -g cai xong cap du quyen / --user 0 cai cho nguoi dung chinh
rem   Khong them -d: tren may da co ban moi hon thi khong ha cap, de buoc 3 nhan dien roi bo qua
rem   Xung dot chu ky (UPDATE_INCOMPATIBLE) tu dong go va cai lai, khong chi thong bao roi thoat nua

rem ---- Cai dat APK: Duong dan di qua bien !KSUAPK!, khong qua phan tich tham so call ----
rem   Loi ban 1.24: vua flash xong init_boot khoi dong lai, adb ket noi duoc nhung PackageManager chua len,
rem   luc do adb install kieu streamed install chac chan bao "Error: device is still booting."
rem   Ban 1.25 doi giong file cai APK keo tha: cho boot_completed=1 truoc,
rem   roi push vao /data/local/tmp + pm install, that bai thu lai 10 lan cach nhau 10 giay.

:INSTALL_APK
set "APKLOG=!TMPINST!"
set "PKGNAME="
for /f "tokens=2 delims=:" %%p in ('%ADB% !ADBFLAGS! -s !SER! shell pm list packages ^| findstr /i "kernelsu" 2^>nul') do if not defined PKGNAME set "PKGNAME=%%p"
set "PKGNAME=!PKGNAME: =!"

rem --- Buoc 0: Cho he thong khoi dong xong han ---
call :WAIT_INSTALL_READY
if errorlevel 1 (
    echo    %CY%[!BANG!] Cho he thong khoi dong qua gio, tam bo qua cai trinh quan ly%C0%
    echo    %CGY%  Khi may vao he thong, keo file apk KernelSU tha vao file cai APK o thu muc goc la duoc%C0%
    set "OKMSG=Lay quyen hoan tat, trinh quan ly se cai thu cong sau khi may bat len"
    call :OK
    exit /b 0
)

rem --- Buoc 1: Logic cai thu cong push + pm install ---
rem   Khong dung streamed install cua adb install, mot so ROM tra thang USER_RESTRICTED
call :APK_RELAX_SETTINGS
set "DEVAPK=/data/local/tmp/k100_ksu.apk"
set "GOT="
set "STILLBOOT="
set /a PTRY=0
:APK_PUSH_LOOP
set /a PTRY+=1
if !PTRY! GTR 1 echo    %CY%[..] Thu lai lan !PTRY! push + pm install ...%C0%
%ADB% !ADBFLAGS! -s !SER! push "!KSUAPK!" "!DEVAPK!" > "!APKLOG!" 2>&1
if errorlevel 1 goto APK_PUSH_NEXT
%ADB% !ADBFLAGS! -s !SER! shell pm install -r -g --user 0 "!DEVAPK!" >> "!APKLOG!" 2>&1
findstr /i /c:"Success" "!APKLOG!" >nul 2>&1 && set "GOT=1"
findstr /i /c:"still booting" "!APKLOG!" >nul 2>&1 && set "STILLBOOT=1"
:APK_PUSH_NEXT
if defined GOT goto APK_PUSH_DONE
findstr /i /c:"INSTALL_FAILED_UPDATE_INCOMPATIBLE" /c:"INSTALL_FAILED_ALREADY_EXISTS" /c:"INSTALL_FAILED_VERSION_DOWNGRADE" /c:"INSTALL_FAILED_USER_RESTRICTED" /c:"INSTALL_FAILED_INSUFFICIENT_STORAGE" /c:"INSTALL_FAILED_NO_MATCHING_ABIS" /c:"INSTALL_FAILED_OLDER_SDK" "!APKLOG!" >nul 2>&1 && goto APK_PUSH_DONE
if !PTRY! GEQ 10 goto APK_PUSH_DONE
echo    %CGY%  He thong chua san sang, thu lai sau 10 giay ...%C0%
call :NAP 10
goto APK_PUSH_LOOP
:APK_PUSH_DONE
type "!APKLOG!"
call :LOGF "!APKLOG!" "push + pm install"
%ADB% !ADBFLAGS! -s !SER! shell rm -f "!DEVAPK!" >nul 2>&1
if defined GOT (
    call :APK_VERIFY
    if not errorlevel 1 exit /b 0
)

rem --- Buoc 2: Cai truc tiep du phong (streamed install) ---
%ADB% !ADBFLAGS! -s !SER! install -r -g --user 0 "!KSUAPK!" >> "!APKLOG!" 2>&1
type "!APKLOG!"
call :LOGF "!APKLOG!" "Cai truc tiep du phong"
findstr /i /c:"Success" "!APKLOG!" >nul 2>&1 && (
    call :APK_VERIFY
    if not errorlevel 1 exit /b 0
)

rem --- Buoc 3: Tren may da co ban Trinh quan ly moi hon: khong ha cap, bo qua luon ---
findstr /i /c:"INSTALL_FAILED_VERSION_DOWNGRADE" "!APKLOG!" >nul 2>&1
if not errorlevel 1 (
    set "VCUR="
    for /f "tokens=2 delims==" %%v in ('%ADB% !ADBFLAGS! -s !SER! shell "dumpsys package me.weishu.kernelsu ^| grep -m1 versionCode" 2^>nul') do if not defined VCUR set "VCUR=%%v"
    if defined VCUR for /f "tokens=1" %%c in ("!VCUR!") do set "VCUR=%%c"
    echo    %CG2%[OK] Tren thiet bi da co phien ban KernelSU moi hon, bo qua cai dat%C0%
    if defined VCUR echo    %CGY%  Tren may: !VCUR!%C0%
    echo    %CGY%  San trong cong cu: 32680 ^(cu hon^)%C0%
    echo    %CGY%  Phien ban trinh quan ly khong anh huong den lay quyen, khong can ha cap ban cu%C0%
    set "OKMSG=Trinh quan ly KernelSU da la ban moi hon, bo qua cai dat"
    call :OK
    exit /b 0
)

rem --- Buoc 4: Xung dot chu ky -> go ban cu roi cai lai ---
findstr /i /c:"INSTALL_FAILED_UPDATE_INCOMPATIBLE" /c:"signatures do not match" /c:"INSTALL_FAILED_ALREADY_EXISTS" "!APKLOG!" >nul 2>&1
if not errorlevel 1 (
    echo    %CY%[!BANG!] Tren may da cai ung dung cung ten nhung khac chu ky, tu dong go ban cu roi cai lai%C0%
    if defined PKGNAME (
        %ADB% !ADBFLAGS! -s !SER! uninstall --user 0 "!PKGNAME!" >> "!APKLOG!" 2>&1
    ) else (
        %ADB% !ADBFLAGS! -s !SER! uninstall --user 0 me.weishu.kernelsu >> "!APKLOG!" 2>&1
    )
    %ADB% !ADBFLAGS! -s !SER! push "!KSUAPK!" "!DEVAPK!" >> "!APKLOG!" 2>&1
    %ADB% !ADBFLAGS! -s !SER! shell pm install -r -g --user 0 "!DEVAPK!" >> "!APKLOG!" 2>&1
    %ADB% !ADBFLAGS! -s !SER! shell rm -f "!DEVAPK!" >nul 2>&1
    type "!APKLOG!"
    call :LOGF "!APKLOG!" "push + pm install sau khi go ban cu"
    findstr /i /c:"Success" "!APKLOG!" >nul 2>&1 && (
        call :APK_VERIFY
        if not errorlevel 1 exit /b 0
    )
)

rem --- That bai het: Dua huong dan thao tac cu the theo ma loi ---
echo    %CR%[!BANG!] Cai dat that bai%C0%
if defined STILLBOOT (
    echo    %CGY%  Nguyen nhan: Dien thoai dang khoi dong, he thong chua san sang cai ung dung%C0%
    echo    %CGY%  Doi may vao man hinh chinh roi keo file apk KernelSU tha vao file cai APK de cai lai%C0%
)
findstr /i /c:"INSTALL_FAILED_USER_RESTRICTED" "!APKLOG!" >nul 2>&1 && (
    echo    %CY%  Nguyen nhan: He thong chan cai dat ung dung qua USB%C0%
    echo    %CGY%  Cai dat -^> Tuy chon nha phat trien -^> Bat Cai dat qua USB%C0%
    echo    %CGY%  May Xiaomi can dang nhap tai khoan Mi va bat them Go loi USB ^(Cai dat bao mat^)%C0%
)
findstr /i /c:"INSTALL_FAILED_INSUFFICIENT_STORAGE" "!APKLOG!" >nul 2>&1 && (
    echo    %CGY%  Nguyen nhan: Dien thoai khong du bo nho luu tru%C0%
)
findstr /i /c:"INSTALL_FAILED_OLDER_SDK" "!APKLOG!" >nul 2>&1 && (
    echo    %CGY%  Nguyen nhan: Phien ban he thong thap hon yeu cau cua APK nay%C0%
)
findstr /i /c:"INSTALL_FAILED_NO_MATCHING_ABIS" "!APKLOG!" >nul 2>&1 && (
    echo    %CGY%  Nguyen nhan: Kien truc CPU cua APK khong khop voi dien thoai%C0%
)
echo    %CGY%  Dau ra day du: !APKLOG!
exit /b 1

rem ---- Cho he thong khoi dong xong moi cai: boot_completed=1 + cho them 5 giay ----
rem   Chi xem adb devices co device la chua du: adbd chay len truoc PackageManager

:WAIT_INSTALL_READY
set "WRN=0"
:WIR_L
set "WB="
for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell getprop sys.boot_completed 2^>nul') do set "WB=%%b"
if "!WB!"=="1" goto WIR_OK
set /a WRN+=1
if !WRN!==1 echo    %CY%[..] He thong van dang khoi dong, cho chay xong moi cai trinh quan ly ...%C0%
if !WRN! GEQ 60 exit /b 1
call :NAP 3
goto WIR_L
:WIR_OK
call :NAP 5
exit /b 0

rem ---- Mo chan kiem tra cai dat adb cua ROM (giong het file keo tha cai APK) ----

:APK_RELAX_SETTINGS
%ADB% !ADBFLAGS! -s !SER! shell settings put global verifier_verify_adb_installs 0 >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell settings put global package_verifier_enable 0 >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell settings put secure install_non_market_apps 1 >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell settings put global adb_install_need_confirm 0 >nul 2>&1
exit /b 0


rem ---- Cai xong phai kiem tra lai: khong chi xem Success ma phai co duong dan tu pm path ----

:APK_VERIFY
set "_pv="
for /f "delims=" %%p in ('%ADB% !ADBFLAGS! -s !SER! shell pm path me.weishu.kernelsu 2^>nul') do set "_pv=%%p"
if defined _pv (
    set "OKMSG=Cai dat APK thanh cong (!_pv!)"
    call :OK
    exit /b 0
)
findstr /i /c:"Success" "!APKLOG!" >nul 2>&1 && (
    set "OKMSG=Cai dat APK thanh cong"
    call :OK
    exit /b 0
)
exit /b 1

rem ---- Goi y khi lay quyen chay nhieu vong lien tiep that bai (Mo khoa OEM chi la mot trong cac nguyen nhan co the) ----

:OEM_HINT
echo.
echo   %CY%%BOLD%  Neu dien thoai vao duoc he thong, hay tien tay kiem tra 2 viec:%C0%
echo   %CGY%  1) [Mo khoa OEM] va [Go loi USB] trong Tuy chon nha phat trien da bat ca chua%C0%
echo   %CGY%     Khi chua bat Mo khoa OEM: Man hinh dau khong co chu trang, nhan giam am luong cung khong vao duoc fastboot%C0%
echo   %CGY%  2) Dien thoai da mo khoa BL chua (neu dang khoa thi nhieu buoc lay quyen se bi chan)%C0%
echo   %CGY%  Cai dat -^> Thiet bi cua toi -^> Tat ca thong so -^> Cham 7 lan vao Phien ban MIUI -^> Cai dat bo sung -^> Tuy chon nha phat trien%C0%
echo.
exit /b 0

rem ---- Dong thanh cong chu xanh: set "OKMSG=..." truoc, roi call :OK ----

:OK
echo    %CG2%[OK] !OKMSG!%C0%
exit /b 0

rem ---- Dong canh bao chu vang: set "WMSG=..." truoc, roi call :WARN ----

:WARN
echo    %CY%[!BANG!] !WMSG!%C0%
exit /b 0

rem ---- Dong bao loi chu do: set "FMSG=nguyen nhan" truoc, tuy chon set "FNEXT=buoc tiep", roi call :FAIL ----

:FAIL
echo    %CR%%BOLD%[!BANG!]%C0% !FMSG!
if defined FNEXT echo    %CGY%  !FNEXT!%C0%
set "FMSG=" & set "FNEXT="
exit /b 0

rem ---- Thong bao chu do: set "SCMSG=..." truoc, roi call :SC_RED ----

:SC_RED
echo    %CR%%BOLD%[!BANG!] !SCMSG!%C0%
exit /b 0

rem ---- In tong hop [Ban ghi van de] (khi khong co PowerShell thi in van ban thuong tung muc) ----

:SC_SHOW
goto SC_SHOW_PLAIN

:SC_SHOW_PLAIN
set "_SL=!SCLIST!"

:SC_SHOW_LOOP
if not defined _SL goto SC_SHOW_SUM
for /f "tokens=1* delims=|" %%a in ("!_SL!") do set "_SL=%%~b" & set "SCMSG=%%~a" & call :SC_RED
goto SC_SHOW_LOOP

:SC_SHOW_SUM
echo    Tong cong !SCERR! van de, khuyen nghi giai quyet truoc khi flash
exit /b 0

rem ---- Tu kiem tra: Su ton tai cua 1 file ----

:VFILE
if exist "%~dp0%~1" (
    echo    %CG2%[OK]%C0%   %~1
    set /a SCFOK+=1
) else (
    echo    [Thieu] %~1
    set /a SCFMISS+=1
)
exit /b 0

rem ---- Tu kiem tra: Kiem tra 3 file anh cua 1 dong may %1=dong may %2=phien ban ----

:SC_IMG
set "SCD=%~1" & set "SCV=%~2"
if exist "%~dp0bin\!SCD!\!SCV!\abl!SCV!.img" (echo    !SCD!\!SCV!  abl!SCV!.img  OK) else (echo    !SCD!\!SCV!  abl!SCV!.img  Thieu & set /a SCMISS+=1)
if exist "%~dp0bin\!SCD!\!SCV!\init_boot!SCV!.img" (echo    !SCD!\!SCV!  init_boot!SCV!.img  OK) else (echo    !SCD!\!SCV!  init_boot!SCV!.img  Thieu & set /a SCMISS+=1)
if exist "%~dp0bin\!SCD!\!SCV!\kernelsu_patched_!SCV!.img" (echo    !SCD!\!SCV!  kernelsu_patched_!SCV!.img  OK) else (echo    !SCD!\!SCV!  kernelsu_patched_!SCV!.img  Thieu & set /a SCMISS+=1)
exit /b 0

rem ---- Ghi 1 van de vao SCLIST de cuoi cung tong hop trong [Ban ghi van de] ----

:SC_ADD
set "SCLIST=!SCLIST!%~1|"
call :LOG "Van de tu kiem tra: %~1"
exit /b 0

rem ---- Tim su: tu dong tuong thich su da co san tren may, co la dung, khong day file su len may nua ----
rem   Thu tu /system/bin/su (KSU vinh vien) -> /data/local/tmp/su (root tam cua cong cu nay)
rem          -> /debug_ramdisk/su -> /sbin/su (duong dan pho bien cua Magisk)
rem   Khop 1 cai la dung, ghi vao SUPATH / SUFROM, tro SU vao do de ca quy trinh dung luon.
rem   Day la viec truoc day ksu_graft.bat lam, nay da gop vao day: khong can trich ksud tu APK,
rem   khong can late-load kernelsu.ko nua, KSU cai xong 1 lan la dung mai.

:FIND_SU
set "HASSU=" & set "SUPATH=" & set "SUFROM="
if not defined SER exit /b 0

call :SU_PROBE /system/bin/su
if not errorlevel 1 (
    rem /system/bin/su la su KSU vinh vien do cong cu nay ghep vao, luon hien la KernelSU
    rem (logic cu kiem tra thu muc /data/adb/ksu, khong co thu muc do thi nhan nham la Magisk)
    set "SUPATH=/system/bin/su"
    set "SUFROM=KernelSU"
    set "HASSU=1"
    exit /b 0
)

call :SU_PROBE /data/local/tmp/su
if not errorlevel 1 (
    set "SUPATH=/data/local/tmp/su"
    set "SUFROM=Tam thoi"
    set "HASSU=1"
    exit /b 0
)

call :SU_PROBE /debug_ramdisk/su
if not errorlevel 1 (
    set "SUPATH=/debug_ramdisk/su"
    set "SUFROM=Magisk"
    set "HASSU=1"
    exit /b 0
)

call :SU_PROBE /sbin/su
if not errorlevel 1 (
    set "SUPATH=/sbin/su"
    set "SUFROM=Magisk"
    set "HASSU=1"
    exit /b 0
)
exit /b 0

rem ---- Kiem tra 1 su co dung duoc that khong: %1 = duong dan; errorlevel 0 = lay duoc uid=0 ----
rem   Boc them lop timeout phia thiet bi: Magisk chua cap quyen se treo o hop thoai tren may, khong co timeout ca cong cu se do.
rem   May nao toybox khong co timeout thi chay thang 1 lan (may loai do su khong bat popup treo).

:SU_PROBE
set "_sp=!ADBLOGDIR!\_sp.txt"
if not defined SER exit /b 1
%ADB% !ADBFLAGS! -s !SER! shell "timeout 3 %~1 -c id 2>/dev/null" > "!_sp!" 2>&1
findstr /c:"uid=0" "!_sp!" >nul 2>&1 && exit /b 0
findstr /i /c:"not found" /c:"inaccessible" /c:"No such file" /c:"can't execute" "!_sp!" >nul 2>&1 && (
    %ADB% !ADBFLAGS! -s !SER! shell "%~1 -c id" > "!_sp!" 2>&1
    findstr /c:"uid=0" "!_sp!" >nul 2>&1 && exit /b 0
)
exit /b 1

rem ---- Dam bao co root: co san thi dung luon, chua co moi chay vong lay quyen (dung cho [2][3]) ----

:ENSURE_ROOT
call :FIND_SU
if defined HASSU (
    set "SU=!SUPATH!"
    echo    %CG2%[OK]%C0% root kha dung ^(!SUPATH!, Nguon !SUFROM!^)
    exit /b 0
)
echo    %CGY%[Goi y]%C0% Hien chua co root, tu dong thuc hien lay quyen truoc ^(chay den khi thanh cong^) ...
set "ROOT_AUTO=1"
call :ROOT_LOOP
set "RCAUTO=!errorlevel!"
set "ROOT_AUTO="
if not "!RCAUTO!"=="0" exit /b 1
call :DETECT
exit /b 0

rem Chi dung khi go cai dat khoi phuc: abl/init_boot goc bat buoc phai khop phien ban
rem   Dong may cung phai khop: abl / init_boot cua 2 dong may khac nhau tung byte (da test MD5 khac hoan toan),
rem   so phien ban 404 / 405 o 2 ben lai giong het nhau, chon sai dong may = flash sai anh = brick ngay.

:GUARD_SYS
rem Chot bao ve chung: Dong may Khong ro HOAC phien ban khong nam trong danh sach trang cua dong may do -> Tu choi, khong vao bat ky nhanh flash/lay quyen nao
rem Dien thoai moi cam sau DETECT: DEV/VER van la "-", nhan dien lai truoc
if "!ST!"=="device" if "!DEV!"=="-" call :DETECT
rem Khong dung ky tu giu cho lam dong may/phien ban, xoa trong de ly do tu choi bao dung
if "!DEV!"=="-" set "DEV="
if "!VER!"=="-" set "VER="
set "GS_OK="
if /i "!DEV!"=="athens" (
    for %%v in (306 307 404 405 406 407) do if "!VER!"=="%%v" set "GS_OK=1"
)
if /i "!DEV!"=="songyuan" (
    for %%v in (306 308 310 404 405 407 408 409) do if "!VER!"=="%%v" set "GS_OK=1"
)
if defined GS_OK exit /b 0
cls
echo.
echo   ==================================================
echo      [TU CHOI]   Phien ban he thong khong duoc ho tro
echo   ==================================================
echo.
echo     Dong may    !DEV!   (!DEVDISP!)
echo     Phien ban   !VER!
echo.
if not defined DEV (
    echo     Nguyen nhan Khong doc duoc ma dong may ^(ro.product.device / ro.product.model^)
    echo                 Cong cu nay luu file anh theo thu muc tung dong may, khong nhan ra dong may thi khong ghi bat ky phan vung nao.
    echo                 Vui long xac nhan dien thoai la K100 Pro hoac K100 Pro Max, va he thong chua bi sua thuoc tinh dong may.
) else (
    echo     Nguyen nhan Dong may nay khong ho tro phien ban he thong hien tai
    echo.
    echo     K100 Pro      athens      Ho tro  306 / 307 / 404 / 405 / 406 / 407
    echo     K100 Pro Max  songyuan    Ho tro  306 / 308 / 310 / 404 / 405 / 407 / 408 / 409
    echo     301 / 402 da ngung ho tro
    echo.
    echo     Xu ly       Nang cap len phien ban liet ke phia tren roi thu lai
)
echo.
echo     Da chan: Lay quyen - Flash - Mo khoa - Cai gia khoa
echo     Dien thoai chua bi thay doi bat ky noi dung nao
echo   ==================================================
pause
exit /b 1

:GUARD_VER
rem ---- Sua loi: khi khong co thiet bi adb thi DETECT gan DEV / VER thanh "-" (de hien thanh trang thai) ----
rem   Logic cu kiem tra if not defined DEV, "-" van tinh la da dinh nghia, ket qua o che do fastboot thuan:
rem     khong doc getvar product -> khong hoi chon dong may -> chi hoi phien ban -> GUARD_SYS chac chan tu choi.
rem   Nen xoa ky tu giu cho truoc, de phan dinh phia duoi tro ve gia tri rong that.
if "!DEV!"=="-" set "DEV="
if "!VER!"=="-" set "VER="

if "!SER!"=="(Chua ket noi)" (
    set "FBANY="
    for /f "tokens=1" %%f in ('%FB% devices 2^>nul') do set "FBANY=%%f"
    if not defined FBANY (
        echo    %CR%%BOLD%[!BANG!]%C0% Khong phat hien thiet bi, vui long ket noi dien thoai va cap quyen Go loi USB truoc
        pause & exit /b 1
    )
    rem   Trong fastboot adb khong thong, dong may doc tu getvar product; khong doc duoc moi hoi nguoi dung
    if not defined DEV (
        set "FBPROD="
        for /f "tokens=2 delims=:" %%p in ('%FB% getvar product 2^>^&1 ^| findstr /i /b "product:"') do set "FBPROD=%%p"
        set "FBPROD=!FBPROD: =!"
        if /i "!FBPROD!"=="athens"   (set "DEV=athens" & set "DEVDISP=PRO")
        if /i "!FBPROD!"=="songyuan" (set "DEV=songyuan" & set "DEVDISP=PRO MAX")
    )
)

rem   Khong doc duoc dong may la hoi nguoi dung (ke ca khi co adb), khong mang DEV rong vao GUARD_SYS bao sai phien ban
if not defined DEV call :ASK_DEV
if not defined DEV (
    call :GUARD_SYS
    exit /b 1
)

if "!SER!"=="(Chua ket noi)" (
    echo    %CGY%[Goi y]%C0% Dien thoai dang o che do fastboot, khong doc duoc phien ban he thong, can chi dinh thu cong
    echo    Phien ban phai khop voi he thong hien tai cua dien thoai, chon sai se flash nham anh goc
    echo    K100 Pro 306/307/404/405/406/407    K100 Pro Max 306/308/310/404/405/407/408/409
    set "VER="
    set /p "VER=Vui long nhap phien ban: "
    if not defined VER (
        echo    %CR%%BOLD%[!BANG!]%C0% Chua nhap phien ban, da dung
        pause
        exit /b 1
    )
    call :NORM_ANS VER
)
call :GUARD_SYS
if errorlevel 1 exit /b 1
if not exist "%~dp0bin\!DEV!\!VER!\abl!VER!.img" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thieu file anh goc "%~dp0bin\!DEV!\!VER!\abl!VER!.img"
    echo    %CGY%      Hay dat abl!VER!.img / init_boot!VER!.img vao %~dp0bin\!DEV!\!VER!\ roi thu lai%C0%
    pause & exit /b 1
)
echo    %CG2%[OK] Dong may !DEV! ^(!DEVDISP!^)  Phien ban !VER!%C0%
exit /b 0


:ASK_DEV
rem   Chon dong may thu cong: chi nhan 1 / 2; bam Enter thang = bo (DEV giu rong, GUARD_SYS se chan)
set "DEVSEL="
echo    %CGY%[Goi y]%C0% Khong doc duoc ma dong may, can chi dinh thu cong
echo           1 = K100 Pro      athens
echo           2 = K100 Pro Max  songyuan
set /p "DEVSEL=Vui long nhap dong may [1/2]: "
if not defined DEVSEL exit /b 0
call :NORM_ANS DEVSEL
if "!DEVSEL!"=="1" (set "DEV=athens"   & set "DEVDISP=PRO"     & exit /b 0)
if "!DEVSEL!"=="2" (set "DEV=songyuan" & set "DEVDISP=PRO MAX" & exit /b 0)
echo    %CR%%BOLD%[!BANG!]%C0% Chi duoc nhap 1 hoac 2
goto ASK_DEV

rem ---- Sao luu 5 phan vung ve may tinh ----
rem  Loi 1: root(context=kernel) bi SELinux tu choi ghi /data/local/tmp, khong the dd of= truc tiep xuong o dia
rem  Loi 2: Ban than su in ra stdout 85 byte trang o dau, khong the truc tiep exec-out dd ve may tinh
rem  Cach dung: shell tao file rong quyen 666 truoc -> su ghi vao file do -> shell pull keo ve (khong co byte rac dau, du lieu sach)

:BACKUP
rem Ten thu muc sao luu phai theo dinh dang co dinh, khong theo dinh dang ngay cua Windows
call :GETTS
rem Khi Go loi khong day so seri co dau hai cham (192.168.1.5:5555), khong dung lam ten thu muc duoc
set "BSER=!SER!"
set "BSER=!BSER::=_!"
set "BDIR=%~dp0_backup\dev_!BSER!_!VER!_!TS!"
mkdir "!BDIR!" 2>nul
if not exist "!BDIR!" (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong tao duoc thu muc sao luu: !BDIR!
    echo    Kiem tra dung luong o dia / quyen thu muc / duong dan co ky tu khong hop le khong
    set "ERR=1"
    exit /b 1
)
echo %CC%== Dang sao luu phan vung vao !BDIR! ...%C0%
call :DUMP abl_a       abl_a.img
call :DUMP abl_b       abl_b.img
call :DUMP init_boot_a init_boot_a.img
call :DUMP init_boot_b init_boot_b.img
call :DUMP efisp       efisp.img
echo %CC%== Sao luu hoan tat, kiem tra:%C0%
for %%f in (abl_a.img abl_b.img init_boot_a.img init_boot_b.img efisp.img) do (
    if exist "!BDIR!\%%f" (for %%s in ("!BDIR!\%%f") do echo    %CG2%[OK]%C0% %%f  %%~zs byte) else (echo    %CR%%BOLD%[!BANG!]%C0% %%f Thieu)
)
if defined ERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Co phan vung sao luu that bai, vui long kiem tra ket qua phia tren
    exit /b 1
)
set "OKMSG=Sao luu hoan tat: !BDIR!" & call :OK
exit /b 0

rem ---- Xuat 1 phan vung: %1=ten phan vung thiet bi %2=ten file tren may tinh ----

:DUMP
set "TMPF=!BIN!/o_%~1.img"
set "DLOG=!TMPDD!"
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !TMPF!; touch !TMPF!; chmod 666 !TMPF!" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "%SU% -c 'dd if=!BLK!/%~1 of=!TMPF! bs=4096 2>&1'" > "!DLOG!" 2>&1
type "!DLOG!"
call :LOG "dump %~1"
call :LOGF "!DLOG!" "Dau ra dump"
findstr /i /c:"records out" "!DLOG!" >nul 2>&1
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Sao luu %~1 chua xac nhan thanh cong ^(khong thay records out^)
    set "ERR=1"
    %ADB% !ADBFLAGS! -s !SER! shell "rm -f !TMPF!" >nul 2>&1
    exit /b 0
)
findstr /i /c:"error" /c:"denied" /c:"No space" /c:"No such" /c:"read-only" /c:"cannot" "!DLOG!" >nul 2>&1
if not errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Sao luu %~1 bao loi
    set "ERR=1"
    %ADB% !ADBFLAGS! -s !SER! shell "rm -f !TMPF!" >nul 2>&1
    exit /b 0
)
%ADB% !ADBFLAGS! -s !SER! pull !TMPF! "!BDIR!\%~2"
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Keo file sao luu %~1 ve that bai
    set "ERR=1"
    %ADB% !ADBFLAGS! -s !SER! shell "rm -f !TMPF!" >nul 2>&1
    exit /b 0
)
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !TMPF!" >nul 2>&1
set "EXP=8388608"
if /i "%~1"=="efisp" set "EXP=3145728"
for %%s in ("!BDIR!\%~2") do set "SZ=%%~zs"
if not "!SZ!"=="!EXP!" (
    echo    %CR%%BOLD%[!BANG!]%C0% Kich thuoc sao luu %~1 bat thuong: !SZ! byte, phai la !EXP!
    set "ERR=1"
)
exit /b 0

rem ---- Day file anh gia khoa va kiem tra (abl_fake dung chung, khong doi chieu phien ban) ----

rem ---- Chon efisp theo dong may: athens dung ban athens, con lai dung ban chung (abl khong chia dong may) ----

:PICK_EFISP
set "IMG_EFISP_UNLOCK=%~dp0bin\unlock\efisp_unlock.efi"
set "IMG_EFISP_FAKE=%~dp0bin\fake\efisp_fake.img"
if /i "!DEV!"=="athens" (
    if exist "%~dp0bin\unlock\efisp_unlock_athens.efi" set "IMG_EFISP_UNLOCK=%~dp0bin\unlock\efisp_unlock_athens.efi"
    if exist "%~dp0bin\fake\efisp_fake_athens.img" set "IMG_EFISP_FAKE=%~dp0bin\fake\efisp_fake_athens.img"
)
exit /b 0

:PUSH_FAKE
call :PICK_EFISP
echo %CC%== Dang day file anh ...%C0%
set "TAG=%RANDOM%%RANDOM%"
set "FA_ABL=!BIN!/a_!TAG!.img"
set "FA_EFISP=!BIN!/e_!TAG!.img"
set "FA_KSU=!BIN!/k_!TAG!.img"
%ADB% !ADBFLAGS! -s !SER! push "%~dp0bin\fake\abl_fake.img" "!FA_ABL!"
%ADB% !ADBFLAGS! -s !SER! push "!IMG_EFISP_FAKE!" "!FA_EFISP!"
%ADB% !ADBFLAGS! -s !SER! push "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" "!FA_KSU!"
call :VHASH "%~dp0bin\fake\abl_fake.img" "!FA_ABL!" abl_fake.img
call :VHASH "!IMG_EFISP_FAKE!" "!FA_EFISP!" efisp_fake.img
call :VHASH "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" "!FA_KSU!" ksu.img
if defined ERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Day/kiem tra file anh that bai, da huy ^(chua ghi bat ky phan vung nao^)
    exit /b 1
)
exit /b 0

rem ---- Day file mo khoa tu dong (bin\unlock\ firmware khong chinh hang): abl_unlock.img + efisp_unlock.efi ----
rem   Thieu file la huy ngay, khong ghi phan vung nao; day xong so sanh sha256 tung file

:PUSH_AUTO
call :PICK_EFISP
echo %CC%== Dang day file mo khoa ...%C0%
if not exist "%~dp0bin\unlock\abl_unlock.img" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thieu file anh: bin\unlock\abl_unlock.img
    set "ERR=1"
    exit /b 1
)
if not exist "!IMG_EFISP_UNLOCK!" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thieu file anh: !IMG_EFISP_UNLOCK!
    set "ERR=1"
    exit /b 1
)
if not exist "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thieu file anh: bin\!DEV!\!VER!\kernelsu_patched_!VER!.img
    set "ERR=1"
    exit /b 1
)
set "TAG=%RANDOM%%RANDOM%"
set "FA_ABL=!BIN!/a_!TAG!.img"
set "FA_EFISP=!BIN!/e_!TAG!.img"
set "FA_KSU=!BIN!/k_!TAG!.img"
%ADB% !ADBFLAGS! -s !SER! push "%~dp0bin\unlock\abl_unlock.img" "!FA_ABL!"
%ADB% !ADBFLAGS! -s !SER! push "!IMG_EFISP_UNLOCK!" "!FA_EFISP!"
%ADB% !ADBFLAGS! -s !SER! push "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" "!FA_KSU!"
call :VHASH "%~dp0bin\unlock\abl_unlock.img" "!FA_ABL!" abl_unlock.img
call :VHASH "!IMG_EFISP_UNLOCK!" "!FA_EFISP!" efisp_unlock.efi
call :VHASH "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" "!FA_KSU!" ksu.img
if defined ERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Day/kiem tra file anh that bai, da huy ^(chua ghi bat ky phan vung nao^)
    exit /b 1
)
exit /b 0

rem ---- su dd ghi phan vung (kem kiem tra loi: phai co records out va khong co error/denied) ----
rem   Quy tac tien quyet: Truoc khi abl ghi thanh cong, cac phan vung tiep theo khong ghi

:DD_FAKE
call :SAFE_BANNER
echo %CC%== Dang ghi phan vung (su dd) ...%C0%
echo    %CR%%BOLD%[!BANG!] Dang ghi phan vung: Khong rut cap, khong dong cua so, khong nhan Ctrl+C%C0%
call :SAY "Dang ghi phan vung. Bay gio khong rut cap, khong dong cua so, khong nhan bat ky phim nao"
call :DD_ONE "!FA_ABL!" "!BLK!/abl_a" "abl_a"
call :DD_ONE "!FA_ABL!" "!BLK!/abl_b" "abl_b"
if defined ERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Ghi abl that bai, da huy cac phan vung tiep theo
    exit /b 1
)
call :DD_ONE "!FA_EFISP!" "!BLK!/efisp" "efisp"
call :DD_ONE "!FA_KSU!" "!BLK!/init_boot_a" "init_boot_a"
call :DD_ONE "!FA_KSU!" "!BLK!/init_boot_b" "init_boot_b"
%ADB% !ADBFLAGS! -s !SER! shell "sync" >nul 2>&1
%ADB% !ADBFLAGS! -s !SER! shell "rm -f !FA_ABL! !FA_EFISP! !FA_KSU!" >nul 2>&1
if defined ERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Ghi dd co bao loi, da huy
    exit /b 1
)
if not exist "%~dp0logs" md "%~dp0logs" >nul 2>&1
>"%~dp0logs\.dd_done" echo 1
set "DD_DONE=1"
echo    %CG2%[OK] Ghi phan vung hoan tat%C0%
exit /b 0

rem ---- Ghi dd 1 phan vung: %1=nguon %2=phan vung dich %3=nhan; that bai dat ERR=1 ----

:DD_ONE
%ADB% !ADBFLAGS! -s !SER! shell "%SU% -c 'dd if=%~1 of=%~2 bs=4096 2>&1'" > "!TMPDD!" 2>&1
type "!TMPDD!"
call :LOG "dd %~1 to %~2"
call :LOGF "!TMPDD!" "Dau ra dd"
findstr /i /c:"records out" "!TMPDD!" >nul 2>&1
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Ghi dd %~3 chua xac nhan thanh cong ^(khong thay records out^)
    set "ERR=1"
    exit /b 0
)
findstr /i /c:"error" /c:"denied" /c:"No space" /c:"No such" /c:"read-only" /c:"cannot" /c:"fail" "!TMPDD!" >nul 2>&1
if not errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Ghi dd %~3 bao loi
    set "ERR=1"
    exit /b 0
)
echo    %CG2%[OK] dd %~3%C0%
exit /b 0

rem ---- Flash gia khoa bang fastboot (abl_fake dung chung, khong doi chieu phien ban) ----
rem   Bat ky buoc nao that bai deu dung ngay lap tuc, tra ve errorlevel 1

:FBFLASH_FAKE
call :PICK_EFISP
set "FBERR="
echo %CC%== Dang flash gia khoa bang fastboot ...%C0%
echo    %CR%%BOLD%[!BANG!] Dang flash phan vung: Khong rut cap, khong dong cua so, khong nhan Ctrl+C%C0%
call :SAY "Dang flash phan vung. Bay gio khong rut cap, khong dong cua so, khong nhan bat ky phim nao"
call :FBFLASH abl_a       "%~dp0bin\fake\abl_fake.img"                     abl_a
call :FBFLASH abl_b       "%~dp0bin\fake\abl_fake.img"                     abl_b
if defined FBERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Flash abl that bai, da huy cac buoc tiep theo
    exit /b 1
)
call :FBFLASH efisp       "!IMG_EFISP_FAKE!"                        efisp
call :FBFLASH init_boot_a "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" init_boot_a
call :FBFLASH init_boot_b "%~dp0bin\!DEV!\!VER!\kernelsu_patched_!VER!.img" init_boot_b
if defined FBERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Flash chua thanh cong toan bo, da huy cac buoc tiep theo
    exit /b 1
)
if not exist "%~dp0logs" md "%~dp0logs" >nul 2>&1
>"%~dp0logs\.dd_done" echo 1
set "DD_DONE=1"
echo    %CG2%[OK] Flash file anh gia khoa hoan tat%C0%
exit /b 0

rem ---- Kiem tra file anh truoc khi flash: Doi chieu md5 + kich thuoc trong bin\images.manifest ----
rem   Tra ve 0 = Dat / Trong danh sach khong co muc nay (cho qua), 1 = Khong khop (cam flash)
rem   Muc dich: Khi file anh bi sua hong / tai chua du / dat nham thu muc phien ban thi khong ghi vao dien thoai
rem   Cung 1 file anh flash lien tiep 2 khe a/b se dung cache, chi tinh 1 lan

:IMG_VERIFY
if "!FIMG!"=="!VLAST!" if defined VOK exit /b 0
set "VLAST=!FIMG!"
set "VOK="
set "VREL=!FIMG!"
set "VREL=!VREL:%~dp0bin\=!"
if "!VREL!"=="!FIMG!" exit /b 0
set "VMAN="
for /f "tokens=1,2,3,*" %%a in ('findstr /i /c:"!VREL!" "%~dp0bin\images.manifest" 2^>nul') do if /i "%%d"=="!VREL!" set "VMAN=%%b %%c"
if not defined VMAN (
    echo    %CGY%[Luu y] Trong danh sach khong co !VREL!, bo qua kiem tra file anh%C0%
    set "VOK=1"
    exit /b 0
)
for /f "tokens=1,2" %%m in ("!VMAN!") do (set "VMD5W=%%m" & set "VSZW=%%n")
for %%s in ("!FIMG!") do set "VREALSZ=%%~zs"
if not "!VREALSZ!"=="!VSZW!" (
    echo    %CR%[!BANG!] Kich thuoc file anh khong dung: !VREL! thuc te !VREALSZ! byte, danh sach !VSZW! byte%C0%
    exit /b 1
)
set "VHASH="
for /f "skip=1 delims=" %%h in ('certutil -hashfile "!FIMG!" MD5 2^>nul') do if not defined VHASH set "VHASH=%%h"
set "VHASH=!VHASH: =!"
rem Chi nhan 32 ky tu hex: Khi certutil bao loi dong nay se la "CertUtil: -hashfile FAILED", khong duoc dung lam ma bam
if "!VHASH:~31,1!"=="" set "VHASH="
if not "!VHASH:~32,1!"=="" set "VHASH="
if not defined VHASH (
    echo    %CGY%[Luu y] certutil khong kha dung, bo qua kiem tra md5%C0%
    set "VOK=1"
    exit /b 0
)
if /i not "!VHASH!"=="!VMD5W!" (
    echo    %CR%[!BANG!] MD5 file anh khong khop: !VREL!%C0%
    echo    %CGY%        Thuc te !VHASH!   Danh sach !VMD5W!
    echo    %CGY%        File nay da bi sua hoac tai chua day du, tu choi flash
    exit /b 1
)
echo    %CG2%[OK]%C0% Kiem tra file anh dat: !VREL!
set "VOK=1"
exit /b 0

rem ---- fastboot flash 1 phan vung: %1=phan vung %2=file anh %3=nhan ----
rem   That bai (ma thoat khac 0 / dau ra chua FAILED,error:,not allowed v.v. / khong co Finished va OKAY duoi 2 dong) thi dat FBERR=1, tu dong bo qua cac lan flash sau
rem   Luu y truong hop "tren OKAY duoi FAILED": Chi can co FAILED cung bi tinh la that bai

:FBFLASH
rem   Duong dan file anh thong nhat di qua bien !FIMG!, khong phan tich lai lam tham so call lan hai
rem   [Khi ten thu muc co dau ngoac dong hoac va, call :FB_TRY flash %~1 "%~2" se bi ngat, bao loi]
if not "%~2"=="" set "FIMG=%~2"
if defined FBERR exit /b 0
call :FB_ONLINE
if not defined FBOK (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai da roi khoi fastboot, huy flash
    set "FBERR=1"
    exit /b 0
)
if not exist "!FIMG!" (
    echo    %CR%%BOLD%[!BANG!]%C0% Thieu file anh: !FIMG!
    set "FBERR=1"
    exit /b 0
)
call :IMG_VERIFY
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Kiem tra file anh khong dat, da tu choi flash %~3
    set "FBERR=1"
    exit /b 0
)
call :FB_TRY_F %~1
if not defined FBERR call :FLASH_DONE
if defined FBERR (echo    %CR%[!BANG!] Flash %~3 that bai%C0%) else (echo    [OK] %~3)
exit /b 0

rem ---- Phan dinh flash hoan tat: Phai thay Finished ----
rem   Du phong: Mot so fastboot khong in Finished, luc nay yeu cau it nhat 2 dong OKAY (Sending + Writing)

:FLASH_DONE
set "FDONE=0"
for /f "delims=" %%L in ('findstr /i /c:"Finished" "!FBOUT!" 2^>nul') do set "FDONE=1"
if "!FDONE!"=="1" exit /b 0
set "NOKAY=0"
for /f "delims=" %%L in ('findstr /i /c:"OKAY" "!FBOUT!" 2^>nul') do set /a NOKAY+=1
if !NOKAY! GEQ 2 exit /b 0
echo    %CR%[!BANG!] Khong thay Finished ^(so dong thanh cong !NOKAY!^), coi nhu flash chua xong%C0%
set "FBERR=1"
exit /b 0

rem ---- Thuc thi lenh fastboot bat ky va phan dinh thanh bai: %*=tham so lenh ----
rem   Thanh cong dat FBERR rong, that bai dat FBERR=1
rem   Phan dinh: Ma thoat khac 0 / dau ra chua FAILED,error:,not allowed,not permitted,unknown partition,cannot,invalid,critical
rem   Truoc khi chay kiem tra thiet bi con o fastboot khong: Neu khong fastboot se treo o < waiting for xxx >

rem ---- Watchdog: flash / erase binh thuong 1-3 giay la tra ve, qua %1 giay khong tra ve la bi treo ----
rem   Lenh dat trong !FBCMD! (khong truyen tham so de tranh tach dau ngoac), ket qua van ghi vao !FBOUT!
rem   Khi treo se diet fastboot.exe, dat FBERR=1 tra ve 1 de ben goi dua huong dan khoi phuc

:FB_WATCH
set "FBDONE=!TMPD!\_fbdone_!RUNTAG!.flag"
set "FBRUN=!TMPD!\_fbrun_!RUNTAG!.bat"
if exist "!FBDONE!" del /f /q "!FBDONE!" >nul 2>&1
> "!FBRUN!" echo @echo off
>>"!FBRUN!" echo pushd "%~dp0bin" ^>nul 2^>^&1
>>"!FBRUN!" echo "%~dp0bin\%FB%" !FBCMD! ^> "!FBOUT!" 2^>^&1
>>"!FBRUN!" echo ^> "!FBDONE!" echo done
start "" /b "!FBRUN!"
set /a _fwt=0

:FB_WATCH_LOOP
if exist "!FBDONE!" goto FB_WATCH_OK
set /a _fwt+=1
if !_fwt! GEQ %~1 goto FB_WATCH_HANG
call :NAP 1
goto FB_WATCH_LOOP

:FB_WATCH_OK
del /f /q "!FBRUN!" >nul 2>&1
del /f /q "!FBDONE!" >nul 2>&1
exit /b 0

:FB_WATCH_HANG
echo.
echo    %CR%%BOLD%[!BANG!] Lenh fastboot sau %~1 giay khong phan hoi%C0%
echo    %CR%%BOLD%  Giu nguyen hien truong: Khong rut cap / Khong khoi dong lai PC / Khong dung dien thoai / Khong tat cua so%C0%
echo    Lenh bi treo: %FB% !FBCMD!
call :SAY "Lenh khong phan hoi, vui long giu nguyen hien truong, khong rut cap, khong khoi dong lai may tinh, khong dung dien thoai"
echo    %CGY%  Cho them 120 giay nua, mot so may / PC cu ghi cham se tu phuc hoi%C0%
call :NAP 120
if exist "!FBDONE!" (
    echo    %CG2%[OK] Lenh da phan hoi, tiep tuc ...%C0%
    call :FB_WATCH_OK
    exit /b 0
)
echo    %CR%%BOLD%  Van khong phan hoi: Dung thao tac, chay [5] de lam tiep, tuyet doi khong rut cap%C0%
echo    %CGY%  Khong tu y rut cap, khong khoi dong lai may tinh, khong bam lien tuc vao cua so%C0%
del /f /q "!FBRUN!" >nul 2>&1
del /f /q "!FBDONE!" >nul 2>&1
set "FBERR=1"
exit /b 1

:FB_TRY
set "FBOUT=!TMPFB!"
rem Ben goi dat set "FBTMO=so_giay" truoc khi goi se bat watchdog (nhom lenh mo khoa dung 180)
rem Khong dat = goi dong bo, hanh vi giong truoc day
set "_ftmo=!FBTMO!"
set "FBTMO="
call :FB_ONLINE
if not defined FBOK (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong con trong fastboot, lenh chua thuc thi: %*
    set "FBERR=1"
    exit /b 0
)
if defined _ftmo (
    set "FBCMD=%*"
    call :FB_WATCH !_ftmo!
    if errorlevel 1 exit /b 0
    set "FBEXIT=0"
) else (
    "%~dp0bin\%FB%" %* > "!FBOUT!" 2>&1
    set "FBEXIT=!errorlevel!"
)
type "!FBOUT!"
set "FBERR="
if not "!FBEXIT!"=="0" set "FBERR=1"
findstr /i /c:"FAILED" /c:"error:" /c:"not allowed" /c:"not permitted" /c:"unknown partition" /c:"cannot" /c:"invalid" "!FBOUT!" >nul 2>&1 && set "FBERR=1"
call :LOG "fastboot %*  exit=!FBEXIT! err=!FBERR!"
call :LOGF "!FBOUT!" "Dau ra fastboot"
exit /b 0

rem ---- Flash 1 phan vung: Ten phan vung qua %~1, file anh qua !FIMG! (duong dan khong dua vao phan tich tham so) ----

:FB_TRY_F
set "FBOUT=!TMPFB!"
call :FB_ONLINE
if not defined FBOK (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong con trong fastboot, lenh chua thuc thi: flash %~1
    set "FBERR=1"
    exit /b 0
)
set FBCMD=flash %~1 "!FIMG!"
call :FB_WATCH 15
if errorlevel 1 exit /b 0
type "!FBOUT!"
set "FBERR="
findstr /i /c:"FAILED" /c:"error:" /c:"not allowed" /c:"not permitted" /c:"unknown partition" /c:"cannot" /c:"invalid" "!FBOUT!" >nul 2>&1 && set "FBERR=1"
call :LOG "fastboot flash %~1 !FIMG! err=!FBERR!"
call :LOGF "!FBOUT!" "Dau ra fastboot"
exit /b 0

rem ---- Doc oem device-info, phan tich unlocked / critical unlocked: Da mo 1, chua mo 0 ----
rem   Day la tieu chi duy nhat cho "phan vung quan trong da mo khoa chua"; getvar unlocked chi phan anh BL

:DEVINFO
set "ISUNL=0"
set "ISCRIT=0"
set "CRITOUT="
set "FBUI=unknown"
call :FB_ONLINE
if not defined FBOK exit /b 1
for /f "delims=" %%u in ('%FB% oem device-info 2^>^&1') do set "CRITOUT=!CRITOUT! %%u"
if not defined CRITOUT for /f "delims=" %%u in ('%FB% oem device-info 2^>^&1') do set "CRITOUT=!CRITOUT! %%u"
if /i not "%~1"=="Q" echo    !CRITOUT!
echo(!CRITOUT!|findstr /i /r /c:"Device unlocked: *true" /c:"Device unlocked: *yes" >nul && set "ISUNL=1"
echo(!CRITOUT!|findstr /i /r /c:"critical unlocked: *true" /c:"critical unlocked: *yes" >nul && set "ISCRIT=1"
if "!ISCRIT!"=="1" set "ISUNL=1"
rem fastboot mau cam se bao Verity mode / Device critical unlocked / Charger screen
rem superfastboot mau trang chi co 1 dong Device unlocked, khong co truong critical
echo(!CRITOUT!|findstr /i /c:"critical unlocked" >nul && set "FBUI=orange"
if /i "!FBUI!"=="unknown" echo(!CRITOUT!|findstr /i /c:"Device unlocked" >nul && set "FBUI=white"
exit /b 0

rem ---- Flash / go gia khoa bat buoc phai o fastboot mau cam va da mo khoa phan vung quan trong: Thanh cong 0, nguoc lai 1 ----

:REQUIRE_ORANGE
rem   %1 = UNL : Chi yeu cau BL da mo khoa ([12] [13] chi ghi init_boot, khong dung phan vung quan trong)
rem   Khong tham so : Yeu cau phan vung quan trong da mo khoa ([4] cai gia khoa / [5] go gia khoa can ghi abl)
rem   Che do UNL that bai bao "Chua mo khoa, da dung"; che do mac dinh bao "Chua mo khoa phan vung quan trong, cam thao tac"
set "REQUNL=%~1"
if /i not "!REQUNL!"=="UNL" set "REQUNL="
call :DEVINFO
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong o fastboot, khong xac dinh duoc giao dien
    exit /b 1
)
if /i not "!FBUI!"=="orange" (
    if /i not "!FBUI!"=="white" (
        echo    %CR%%BOLD%[!BANG!]%C0% Khong nhan dien duoc giao dien fastboot hien tai ^(thieu truong device-info^)
        echo    Bat buoc phai o fastboot mau cam ^(thay duoc Verity mode / Device critical unlocked^)
        exit /b 1
    )
    echo    %CR%%BOLD%[!BANG!]%C0% Hien dang la superfastboot trang ^(device-info chi co Device unlocked^)
    echo    Tu trang ve cam khong can nhan nut nguon: Chay thang fastboot reboot bootloader la ve cam
    echo    Cong cu se gui lenh nay ngay bay gio ^(khong flash bat ky phan vung nao^) ...
    %FB% reboot bootloader > "!TMPFB!" 2>&1
    type "!TMPFB!"
    call :NAP 8
    call :WAITFB 0
    if not defined FBSER (
        echo    %CR%%BOLD%[!BANG!]%C0% Gui reboot bootloader xong khong cho duoc fastboot, da dung
        exit /b 1
    )
    call :DEVINFO
    if /i "!FBUI!"=="orange" (
        if defined REQUNL (
            if "!ISUNL!"=="1" (
                echo    %CG2%[OK] Da quay ve fastboot chu cam + Da mo khoa%C0%
                exit /b 0
            )
        ) else (
            if "!ISCRIT!"=="1" (
                echo    %CG2%[OK] Da quay ve fastboot chu cam + Phan vung quan trong da mo khoa%C0%
                exit /b 0
            )
        )
    )
    if defined REQUNL (
        if not defined QUIET_GATE echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa, da dung ^(chua thao tac gi^)
    ) else (
        if not defined QUIET_GATE echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa phan vung quan trong, cam thao tac ^(chua thao tac gi^)
    )
    exit /b 1
)
if defined REQUNL (
    if not "!ISUNL!"=="1" (
        echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa, da dung ^(chua thao tac gi^)
        exit /b 1
    )
    echo    %CG2%[OK] Fastboot chu cam + Da mo khoa%C0%
    exit /b 0
)
if not "!ISCRIT!"=="1" (
    if not defined QUIET_GATE echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa phan vung quan trong, cam thao tac ^(chua thao tac gi^)
    exit /b 1
)
echo    %CG2%[OK] fastboot mau cam + Da mo khoa phan vung quan trong%C0%
exit /b 0

rem ---- Ma loi noi bo RFAIL -> Chu hien thi: chi de hien giao dien, khong doi ma (log van ghi ma tieng Anh) ----

:RFAILCN
set "RFAILTXT=Khong ro nguyen nhan"
if /i "!RFAIL!"=="OFFLINE" set "RFAILTXT=Dien thoai khong con trong fastboot"
if /i "!RFAIL!"=="NOTCRIT" set "RFAILTXT=Phan vung quan trong chua mo khoa"
if /i "!RFAIL!"=="ABL"     set "RFAILTXT=Khoi phuc abl goc that bai"
if /i "!RFAIL!"=="EFISP"   set "RFAILTXT=Xoa efisp that bai"
if /i "!RFAIL!"=="DATA"    set "RFAILTXT=Xoa du lieu that bai"
exit /b 0


rem ---- [5] Phat hien dien thoai dang o chu cam nhung chua mo khoa: hoi lan truoc chay che do nao de chon cach lam tiep ----
rem   Tu dong -> bo sung fastboot oem unlock, roi tiep tuc khoi phuc
rem   Ban bam phim -> khong tu mo khoa ho, de nguoi dung chay [10] truoc

:ASK_PREVMODE
echo.
echo   ==================================================
if "!ISUNL!"=="1" (
    echo      Dien thoai dang o fastboot chu cam, nhung chua mo khoa phan vung quan trong
) else (
    echo      Dien thoai dang o fastboot chu cam, nhung chua mo khoa
)
echo   ==================================================
call :SAY "Dien thoai chua mo khoa, vui long chon che do da dung lan truoc"
echo      Cach lam tiep phu thuoc vao che do ban chay lan truoc:
echo      %CW%[1]%C0% Che do tu dong     Lan truoc chay [1] -^> [1] Tu dong
echo      %CW%[2]%C0% Che do bam phim    Lan truoc chay [1] -^> [2] Ban bam phim goc
echo      %CW%[0]%C0% Tam thoi khong lam
echo   --------------------------------------------------
set "PMSEL="
set /p "PMSEL=  Vui long chon [0-2]: "
call :NORM_ANS PMSEL
if "!PMSEL!"=="0" (
    echo    [Da huy] Da dung
    exit /b 1
)
if "!PMSEL!"=="1" (
    echo    %CG2%[OK] Che do tu dong: Hien gui bo sung lenh mo khoa de lam tiep%C0%
    echo    BL da mo khoa se tu bo qua, chi bo sung unlock_critical; khong bo sung duoc thi dung, khong tu doi che do
    exit /b 0
)
if "!PMSEL!"=="2" (
    echo.
    echo    %CR%%BOLD%[!BANG!]%C0% Che do bam phim khong tu dong mo khoa, vui long lam theo sau:
    echo      1. Chay [10] Chi mo khoa truoc ^(se khoi dong lai vao superfastboot trang, bam Giam am luong theo huong dan^)
    echo      2. Mo khoa xong quay lai chay [5], luc do co the khoi phuc thang
    echo    Dien thoai dang dung o chu cam, dung bam lung tung
    exit /b 1
)
echo    %CR%%BOLD%[!BANG!]%C0% Chi nhan 0 / 1 / 2, vui long chon lai
goto ASK_PREVMODE

rem ---- Dam bao "fastboot chu cam + BL da mo khoa + phan vung quan trong da mo khoa": Thanh cong 0 / That bai 1 ----
rem   Phan ket cua [5] va [1] deu di qua day de dam bao hanh vi 2 duong giong het nhau
rem   Superfastboot trang  -> reboot bootloader ve chu cam
rem   May van trong he thong -> adb reboot bootloader
rem   Chu cam nhung chua mo khoa -> bo sung fastboot oem unlock (+ unlock_critical)

:ENSURE_UNLOCKED
set "FBERR="
if defined AUTOUNL (
    rem Phan ket [1-1]: Buoc 2 da gui oem unlock roi, o day khong gui lan 2, chi keo may ve chu cam kiem tra lai
    if defined UODONE (
        call :GOTO_MODE orange 0
        if errorlevel 1 exit /b 1
    ) else (
        call :UNLOCK_OEM
        if errorlevel 1 exit /b 1
    )
) else (
    rem Ngu nghia ban goc 1.10: Cho khong gioi han de dua may ve chu cam, khong phan chet som vi "khong doc duoc giao dien"
    rem   Bat vao he thong -> adb reboot bootloader
    rem   Vao nham chu trang -> fastboot reboot bootloader
    rem   Cu lap va cho, dien thoai tu quay lai
    call :GOTO_MODE orange 0
    if errorlevel 1 exit /b 1
    set "QUIET_GATE=1"
    call :REQUIRE_ORANGE
    set "QGE=!errorlevel!"
    set "QUIET_GATE="
    if not "!QGE!"=="0" (
        rem Giao dien khong loi, chi la chua mo khoa -> hoi 1 cau lan truoc chay che do nao de quyet dinh cach lam tiep
        call :DEVINFO Q
        if /i "!FBUI!"=="orange" if not "!ISCRIT!"=="1" (
            call :ASK_PREVMODE
            if errorlevel 1 exit /b 1
            set "AUTOUNL=1"
            call :UNLOCK_OEM
            if errorlevel 1 exit /b 1
        ) else (
            exit /b 1
        )
    )
)
call :DEVINFO Q
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Sau khi mo khoa khong doc duoc device-info, dien thoai co the da roi khoi fastboot
    exit /b 1
)
if /i not "!FBUI!"=="orange" (
    echo    %CR%%BOLD%[!BANG!]%C0% Sau khi mo khoa khong o fastboot chu cam, khong the flash
    exit /b 1
)
rem Du di duong nao, truoc khi ghi phan vung phai kiem tra thay Device critical unlocked: true
if not "!ISCRIT!"=="1" (
    echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa phan vung quan trong ^(Device critical unlocked: false^), khong the flash
    exit /b 1
)
echo    %CG2%[OK] Fastboot chu cam + Phan vung quan trong da mo khoa, co the khoi phuc%C0%
exit /b 0

rem ---- Than khoi phuc: abl goc -^> xoa efisp -^> xoa du lieu: Thanh cong 0 / That bai 1 (RFAIL=nguyen nhan) ----
rem   Phai chay lai nhieu lan duoc: gian doan chay lai [5] se lam lai tu buoc 1, khong bi ket vi "da flash roi"

:RESTORE_CORE
call :SAFE_BANNER
set "RFAIL="
set "FBERR="
call :FB_ONLINE
if not defined FBOK (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong con trong fastboot, chua bat dau khoi phuc
    set "RFAIL=OFFLINE"
    exit /b 1
)
rem Chot cung: Du vao tu duong nao, phan vung quan trong chua mo khoa la khong ghi phan vung nao het
call :DEVINFO Q
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong doc duoc device-info, chua bat dau khoi phuc
    set "RFAIL=OFFLINE"
    exit /b 1
)
if not "!ISCRIT!"=="1" (
    echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa phan vung quan trong ^(Device critical unlocked: false^), chua ghi phan vung nao
    set "RFAIL=NOTCRIT"
    exit /b 1
)
echo %CC%== Khoi phuc abl goc (Phien ban !VER!, giu nguyen init_boot) ...%C0%
call :SAY "Sap khoi phuc phan vung abl, sau do xoa phan vung efisp"
call :FBFLASH abl_a "%~dp0bin\!DEV!\!VER!\abl!VER!.img" abl_a
call :FBFLASH abl_b "%~dp0bin\!DEV!\!VER!\abl!VER!.img" abl_b
if defined FBERR (
    echo.
    echo    %CR%%BOLD%[!BANG!]%C0% Khoi phuc abl goc that bai -- mot trong hai abl_a / abl_b chua ghi duoc
    echo    Nguyen nhan: Chua mo khoa phan vung quan trong / fastboot hien tai khong cho flash / dut cap du lieu
    set "RFAIL=ABL"
    exit /b 1
)
echo %CC%== Dang xoa efisp ...%C0%
call :FB_ERASE efisp
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Xoa efisp that bai -- file mo khoa van con nam trong efisp
    echo    Nguyen nhan: Chua mo khoa phan vung quan trong / fastboot tu choi lenh / dut cap du lieu
    set "RFAIL=EFISP"
    exit /b 1
)
call :CLEAR_DATA_FB
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Xoa du lieu chua thanh cong ^(userdata/metadata^)
    set "RFAIL=DATA"
    exit /b 1
)
if exist "%~dp0logs\.dd_done" del "%~dp0logs\.dd_done" >nul 2>&1
set "DD_DONE="
exit /b 0


rem ---- Mo khoa tu dong: Gui fastboot oem unlock o giao dien fastboot chu cam ----
rem   Chi gui o giao dien chu cam, khong bam phim dien thoai; thanh cong xong cho may ve chu cam, dung device-info kiem tra lai
rem   Bat ky buoc nao that bai deu tra ve 1, khong ghi phan vung nao

:UNLOCK_OEM
call :SAFE_BANNER
set "FBERR="
call :GOTO_MODE orange 0
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong o fastboot chu cam, khong the mo khoa
    set "FBERR=1"
    exit /b 1
)

echo %CC%== Dang tra cuu trang thai mo khoa ...%C0%
call :DEVINFO
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Khong doc duoc device-info, dien thoai co the da roi khoi fastboot
    set "FBERR=1"
    exit /b 1
)
if "!ISUNL!"=="1" (
    echo %CC%== BL: Da mo khoa, bo qua oem unlock%C0%
    goto UO_DONE
)
echo %CC%== BL: Chua mo khoa%C0%

echo %CC%== Dang gui: fastboot oem unlock%C0%
call :CONFIRM_YN "Sap gui oem unlock (dien thoai se khoi dong lai), xac nhan thuc hien?"
if errorlevel 1 (
    echo    [Da huy] Chua thuc hien oem unlock
    set "FBERR=1"
    exit /b 1
)

call :SAY "Xac nhan thanh cong. Hai giay nua thuc hien mo khoa. Sau khi gui lenh dien thoai se khoi dong lai, dung bam gi ca"
echo %CC%== Thuc hien oem unlock sau 2 giay ...%C0%
call :NAP 2
set "FBTMO=180"
call :FB_TRY oem unlock
if not defined FBERR goto UO_WAIT
findstr /i /r /c:"already.*unlocked" "!FBOUT!" >nul 2>&1
if not errorlevel 1 (
    set "FBERR="
    echo    %CGY%[Goi y]%C0% Tra ve already unlocked ^(da mo khoa^), dung device-info kiem tra lai ...
    goto UO_WAIT
)
rem Mot so may unlock xong khoi dong lai ngay, fastboot se bao status read failed; luc nay chua duoc ket luan that bai,
rem phai cho may quay lai dung device-info kiem tra, khong dat moi tinh that bai (khong ghi phan vung nao)
echo    %CGY%[Goi y]%C0% oem unlock tra ve bat thuong, dien thoai co the da khoi dong lai; cho may quay lai kiem tra
set "FBERR="

:UO_WAIT
echo %CC%== Dang cho dien thoai khoi dong lai ...%C0%
call :WAIT_LEAVE 20
call :WAIT_STATE 90
rem Mo khoa xong userdata bi xoa, quyen Go loi USB trong he thong mat hieu luc, adb co the khong ket noi duoc;
rem nen o day cho khong gioi han: bat vao he thong thi adb keo ve, chu trang thi reboot bootloader, cu lap lien tuc
call :GOTO_MODE orange 0
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Mo khoa xong khong tu dong quay ve duoc fastboot chu cam
    echo    Lenh mo khoa rat co the da co hieu luc, chi la dien thoai khoi dong vao he thong
    echo    Khong dung dien thoai, khong thoat fastboot: Quay ve menu chinh chay [5] de lam tiep, cam rut cap
    echo    Da dung ^(chua khoi phuc^)
    set "FBERR=1"
    exit /b 1
)

call :DEVINFO
if not "!ISUNL!"=="1" (
    echo    %CR%%BOLD%[!BANG!]%C0% Kiem tra lai that bai: Device unlocked van la false, mo khoa chua co hieu luc
    echo    Da dung ^(chua khoi phuc^)
    set "FBERR=1"
    exit /b 1
)
echo    %CG2%[OK] BL da mo khoa%C0%

:UO_DONE
if "!ISCRIT!"=="1" (
    echo    %CG2%[OK] Phan vung quan trong da mo khoa%C0%
    exit /b 0
)
rem Phan vung quan trong chua mo khoa: oem khong co lenh unlock_critical, dung lai de nguoi dung chay [5]

:UO_STOP
echo    %CR%%BOLD%[!BANG!]%C0% Chua mo khoa phan vung quan trong ^(Device critical unlocked: false^), da dung
echo    Chua khoi phuc; de nguyen dien thoai o fastboot chu cam khong dung vao
set "FBERR=1"
exit /b 1

rem ---- Khi lenh mo khoa bao already unlocked thi kiem tra lai: Chi khi device-info xac nhan moi tinh la thanh cong ----
rem   %1=unlock    -> Yeu cau Device unlocked: true
rem   %1=critical  -> Yeu cau Device critical unlocked: true
rem   Can cu: May that xuat ra "Device already : unlocked!" ngay sau do la "fastboot: error: Command failed",
rem           FB_TRY se tinh la that bai; luc nay thiet bi thuc ra da mo khoa, phai kiem tra lai chu khong cho qua thang
rem ---- Mo khoa day du (unlock + unlock_critical): Thanh cong 0, that bai 1 (va dat FBERR) ----
rem   Chi thuc thi o superfastboot mau trang: fastboot mau cam chi truy van, khong gui bat ky lenh mo khoa nao
rem   Quy trinh chuan:
rem     Trang flashing unlock  -> Dien thoai khoi dong lai -> Nhan lai Giam am luong de vao trang
rem     Trang unlock_critical  -> Dien thoai tu dong khoi dong lai vao he thong -> Khong bam gi ca -> Xong
rem   Ca 2 lenh mo khoa deu: Xac nhan xong doi 2 giay roi gui, truoc khi gui dung giong noi giai thich ro buoc tiep theo
rem
rem   Bo xu ly "da mo khoa thi bo qua" ben duoi chi ap dung cho [10] (truyen F10 khi goi):
rem     Giao dien chu trang khong doc duoc Device critical unlocked, chi dua vao thong bao tra ve cua unlock_critical:
rem       Lenh thanh cong -> Da mo khoa, thiet bi tu khoi dong lai
rem       Lenh bao bat ky loi gi -> Coi nhu da mo khoa (mo khoa trung lap), khong gui lan 2, cong cu gui reboot
rem   [1] -> [2] va [3] giu nguyen logic cu (bao already unlocked chi ghi log, ve chu cam kiem tra lai).
rem   Trang thai BL van kiem tra bang getvar unlocked + Device unlocked cua device-info.

:UNLOCK_ALL
set "FBERR="
set "UNL_ALREADY=" & set "CRIT_ALREADY="
set "UA_REPEAT="
set "UA_F10="
if /i "%~1"=="F10" set "UA_F10=1"
call :GOTO_MODE white 0
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong o superfastboot trang, khong the mo khoa
    set "FBERR=1"
    exit /b 1
)
echo %CC%== Dang tra cuu trang thai mo khoa ...%C0%
set "UNLOUT="
for /f "delims=" %%u in ('%FB% getvar unlocked 2^>^&1') do set "UNLOUT=!UNLOUT! %%u"
echo    !UNLOUT!
call :DEVINFO
echo(!UNLOUT!|findstr /i /r /c:"unlocked: *yes" >nul && set "ISUNL=1"
if "!ISUNL!"=="1" (echo == BL: Da mo khoa, bo qua flashing unlock) else (echo == BL: Chua mo khoa)
if "!ISUNL!"=="1" goto UA_CRIT
echo %CC%== Dang gui: fastboot flashing unlock%C0%
call :CONFIRM_YN "Sap gui lenh flashing unlock (superfastboot mau trang), xac nhan thuc hien?"
if errorlevel 1 (
    echo    [Huy] Chua thuc thi flashing unlock
    set "FBERR=1"
    exit /b 1
)
call :SAY "Xac nhan thanh cong. Sau 2 giay se thuc thi mo khoa. Sau khi gui lenh dien thoai se khoi dong lai, vui long tiep tuc nhin man hinh, khi man hinh dau hien chu trang hay nhan giu Giam am luong de vao lai superfastboot mau trang"
echo %CC%== Thuc hien flashing unlock sau 2 giay ^(dien thoai se khoi dong lai, chuan bi bam Giam am luong^) ...%C0%
call :NAP 2
set "FBTMO=180"
call :FB_TRY flashing unlock
if defined FBERR (
    findstr /i /r /c:"already.*unlocked" "!FBOUT!" >nul 2>&1 && (
        set "FBERR="
        echo    %CGY%[Goi y]%C0% Tra ve already unlocked ^(da mo khoa^), dung device-info kiem tra lai ...
        call :DEVINFO Q
        if not "!ISUNL!"=="1" (
            echo    %CR%%BOLD%[!BANG!]%C0% Kiem tra lai that bai: Trong device-info khong co Device unlocked: true
            set "FBERR=1"
        ) else (
            set "UNL_ALREADY=1"
        )
    )
)
if defined FBERR (
    echo    %CR%%BOLD%[!BANG!]%C0% flashing unlock that bai, da huy
    echo    Nguyen nhan co the: Chua bat Mo khoa OEM / fastboot nay khong cho phep mo khoa
    exit /b 1
)
if defined UNL_ALREADY if defined UA_F10 (
    echo %CC%== BL da o trang thai mo khoa, thiet bi khong khoi dong lai, chuyen thang sang mo khoa phan vung quan trong%C0%
    goto UA_CRIT
)
echo %CC%== Da gui flashing unlock%C0%
rem Xac nhan dien thoai thuc su da roi khoi fastboot truoc, tranh gui lenh tiep theo giua luc dang khoi dong lai
call :WAIT_LEAVE 60
echo    %CY%[Dang cho] Nhiem vu chua hoan tat -- Dien thoai se khoi dong lai, vui long tiep tuc nhan giu Giam am luong khi man hinh dau hien chu trang de vao lai giao dien trang%C0%
call :GOTO_MODE white 0
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Sau khi mo khoa khong quay lai duoc superfastboot trang, da dung
    echo    Vui long thu cong: Bam giu phim Nguon khoi dong lai -> Man hinh dau hien chu trang bam Giam am luong -> Chay lai 1 lan nua
    set "FBERR=1"
    exit /b 1
)

:UA_CRIT
echo %CC%== Mo khoa phan vung quan trong: fastboot flashing unlock_critical%C0%
echo    Sau khi gui dien thoai se tu dong khoi dong lai vao he thong, lan nay khong bam bat ky phim nao
call :CONFIRM_YN "Sap gui unlock_critical, lat nua may se tu dong khoi dong lai vao he thong, lan nay khong nhan bat ky phim nao, xac nhan thuc hien?"
if errorlevel 1 (
    echo    [Huy] Chua thuc thi unlock_critical
    set "FBERR=1"
    exit /b 1
)
call :SAY "Xac nhan thanh cong. Sau 2 giay se mo khoa phan vung quan trong. Lat nua dien thoai se khoi dong lai vao he thong, lan nay khong nhan bat ky phim nao, khong cham vao may, doi no tu bat len"
echo %CC%== Thuc hien unlock_critical sau 2 giay ^(sau do khong bam gi ca^) ...%C0%
call :NAP 2
set "FBTMO=180"
call :FB_TRY flashing unlock_critical
if defined FBERR (
    if defined UA_F10 (
        rem [10]: Chu trang khong kiem tra duoc critical, lenh bao loi deu coi nhu da mo khoa
        set "FBERR="
        set "CRIT_ALREADY=1"
        echo    %CGY%[Goi y]%C0% Lenh mo khoa phan vung quan trong bao loi, coi nhu da mo khoa ^(mo khoa trung lap^), khong gui lan 2
        call :LOG "unlock_critical bao loi, [10] xu ly nhu da mo khoa"
    ) else (
        findstr /i /r /c:"already.*unlocked" "!FBOUT!" >nul 2>&1 && (
            set "FBERR="
            echo    %CGY%[Goi y]%C0% Tra ve already unlocked ^(da mo khoa^): Chu trang khong doc duoc critical, se kiem tra lai o chu cam
            call :LOG "unlock_critical bao already unlocked, cho kiem tra o giao dien chu cam"
        )
    )
)
if defined FBERR (
    echo    %CR%%BOLD%[!BANG!]%C0% unlock_critical that bai, da huy
    echo    Vui long khoi dong lai vao superfastboot mau trang roi thu lai
    exit /b 1
)
if defined CRIT_ALREADY (
    echo.
    echo    %CR%%BOLD%[!BANG!] Mo khoa trung lap: Phan vung quan trong da mo khoa san, khong can thuc hien lai%C0%
    echo    %CR%%BOLD%  Dien thoai van dung o fastboot, cong cu khong gui reboot va khong dung vao phan vung nao%C0%
    echo    %CGY%  Xac nhan xong ban tu bam giu phim Nguon de bat may len la duoc%C0%
    set "UA_REPEAT=1"
    exit /b 0
)
echo %CC%== Da gui unlock_critical%C0%
echo    %CY%%BOLD%[!BANG!] Mo khoa hoan tat: Dien thoai se tu dong khoi dong lai vao he thong%C0%
echo    %CY%[!BANG!] Lan nay khong nhan bat ky phim nao, khong cham vao may, doi no tu bat len%C0%
call :SAY "Mo khoa hoan tat. Dien thoai se tu dong khoi dong lai vao he thong, lan nay khong nhan bat ky phim nao, khong cham vao may, doi no tu bat len"
echo    %CG2%[OK] Mo khoa hoan tat toan bo: Da mo khoa BL + Da mo khoa phan vung quan trong%C0%
exit /b 0

rem ---- Xoa du lieu (xoa that bai khong dat bao loi toan cuc, chi nhac nho; mot so phan vung co the von khong ton tai) ----

:CLEAR_DATA_FB
if defined CDOK goto CD_GO
call :CONFIRM_YN "Sap xoa toan bo du lieu dien thoai (khoi phuc cai dat goc), xac nhan thuc hien?"
if errorlevel 1 exit /b 1

:CD_GO
echo %CC%== Dang xoa du lieu (userdata/metadata/frp) ...%C0%
call :FB_ONLINE
if not defined FBOK (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong con trong fastboot, khong the xoa du lieu
    exit /b 1
)
call :SAY "Dang xoa toan bo du lieu dien thoai"
set "CDERR="
call :FB_ERASE userdata
if errorlevel 1 set "CDERR=1"
call :FB_ERASE metadata
if errorlevel 1 set "CDERR=1"
call :FB_ERASE frp
if errorlevel 1 echo    [Luu y] erase frp chua thanh cong ^(da so dong may von khong co phan vung nay, co the bo qua^)
if defined CDERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Xoa du lieu chua xac nhan thanh cong ^(userdata/metadata^)
    exit /b 1
)
exit /b 0

:FB_ERASE
call :FB_ONLINE
if not defined FBOK exit /b 1
set "FBOUT=!TMPFB!"
set FBCMD=erase %~1
call :FB_WATCH 15
if errorlevel 1 exit /b 1
type "!FBOUT!"
call :LOG "fastboot erase %~1"
call :LOGF "!FBOUT!" "Dau ra erase"
findstr /i /c:"FAILED" /c:"error:" "!FBOUT!" >nul 2>&1 && (
    echo    %CGY%[Goi y]%C0% erase %~1 khong thanh cong
    exit /b 1
)
exit /b 0

rem ---- Dam bao vao fastboot ----

:ENSURE_FB
call :STATE
if /i "!DEVSTATE!"=="orange" (
    echo    %CG2%[OK]%C0% Da o fastboot chu cam: !FBSER!
    exit /b 0
)
rem Khong nhan dien duoc / dang trong he thong / giao dien chu trang: giao het cho GOTO_MODE
rem   No se cho mai ^(lan dau khong co may cho yen 30 giay, chua co moi bat cai driver 1 lan^), cung se keo chu trang ve chu cam bang reboot bootloader
call :REBOOT_GATE
if errorlevel 1 (echo    [!] Da huy, xem nguyen nhan o thong bao loi phia tren & exit /b 1)
echo %CC%== Dang vao fastboot chu cam ...%C0%
call :GOTO_MODE orange 0
if errorlevel 1 (
    echo    %CR%%BOLD%[!BANG!]%C0% Chua vao duoc fastboot chu cam
    exit /b 1
)
echo    %CG2%[OK] fastboot mau cam: !FBSER!%C0%
exit /b 0

rem ---- Cong chan khoi dong lai: Chi can phia truoc co bao loi la cam khoi dong lai, neu khong thi hoi xac nhan ----

:REBOOT_GATE
if defined ERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Thao tac truoc do co bao loi, da cam khoi dong lai ^(vui long xu ly loi truoc^)
    exit /b 1
)
if defined FBERR (
    echo    %CR%%BOLD%[!BANG!]%C0% Thao tac fastboot co bao loi, da cam khoi dong lai ^(vui long xu ly loi truoc^)
    exit /b 1
)
rem Dau quy trinh nay da xac nhan roi (RBOK=1), khoi dong lai khong hoi lai nua; chan loi o tren khong thieu cai nao
if defined RBOK exit /b 0
call :CONFIRM_REBOOT
if errorlevel 1 exit /b 1
exit /b 0

rem ---- Truoc khi khoi dong lai phai xac nhan: Bam phim bat ky moi tiep tuc (tra ve 0), nguoc lai tra ve 1 ----

:CONFIRM_REBOOT
call :SAY "Chuan bi khoi dong lai thiet bi"
call :CONFIRM_YN "Sap khoi dong lai thiet bi, xac nhan thuc hien?"
if errorlevel 1 exit /b 1
exit /b 0

rem ---- Chuan hoa dau vao: Xoa khoang trang + Chuyen full-width sang half-width ----
rem   Tai sao can: Bo go tieng Trung/Nhat go ra 1 2 3 / Y full-width nhin giong 123 / Y half-width,
rem   nhung byte khong bang nhau, so sanh if truc tiep chac chan that bai. Moi dau vao set /p deu di qua day truoc.
rem   %1 = Ten bien (ghi de tai cho)

:NORM_ANS
set "_NV=!%~1!"
set "_NV=!_NV: =!"
set "_NV=!_NV:　=!"
set "_NV=!_NV:０=0!"
set "_NV=!_NV:１=1!"
set "_NV=!_NV:２=2!"
set "_NV=!_NV:３=3!"
set "_NV=!_NV:４=4!"
set "_NV=!_NV:５=5!"
set "_NV=!_NV:６=6!"
set "_NV=!_NV:７=7!"
set "_NV=!_NV:８=8!"
set "_NV=!_NV:９=9!"
set "_NV=!_NV:Ｙ=Y!"
set "_NV=!_NV:ｙ=y!"
set "_NV=!_NV:Ｎ=N!"
set "_NV=!_NV:ｎ=n!"
set "%~1=!_NV!"
exit /b 0

rem ---- Xac nhan chung: %1=noi dung nhac; Bam "Xac nhan tiep tuc" tra ve 0, bam "Huy" tra ve 1 ----
rem   Giao dien: bin\_confirm_ui.ps1 (WinForms the toi, luon tren cung, co gian theo DPI)
rem   3 cap du phong: PowerShell -> MsgBox he thong -> Bam phim xac nhan, khong cap nao bi treo
:CONFIRM_YN
if defined ANSI echo    %CR%%BOLD%[!BANG!] %~1%C0%
if not defined ANSI echo    [!BANG!] %~1
if not defined AKSEC set "AKSEC=300"
set "AKPS=%~dp0bin\_confirm_ui.ps1"
if not exist "!AKPS!" goto CONFIRM_MSGBOX
%PWSH% -NoProfile -ExecutionPolicy Bypass -File "!AKPS!" -Msg "%~1" -Title "Cong cu K100 Pro Max" -OkText "Xac nhan tiep tuc" -NoText "Huy" -HintFmt "Enter = Xac nhan tiep tuc     Esc = Huy     Tu dong huy sau {0} giay" -Secs !AKSEC!
if errorlevel 9 goto CONFIRM_MSGBOX
if errorlevel 7 goto CONFIRM_NO
if errorlevel 6 goto CONFIRM_YES
:CONFIRM_MSGBOX
set "AKVBS=%TEMP%\k100pm_confirm.vbs"
>"!AKVBS!" echo On Error Resume Next
>>"!AKVBS!" echo Dim r
>>"!AKVBS!" echo r = CreateObject("WScript.Shell").Popup(WScript.Arguments(0), !AKSEC!, "K100 Pro Max Tool", 4+48+256+4096)
>>"!AKVBS!" echo If Err.Number ^<^> 0 Then WScript.Quit 9
>>"!AKVBS!" echo If r = 6 Then WScript.Quit 6 Else WScript.Quit 7
cscript //nologo //B "!AKVBS!" "%~1" >nul 2>&1
if errorlevel 9 goto CONFIRM_KEY
if errorlevel 7 goto CONFIRM_NO
if errorlevel 6 goto CONFIRM_YES
:CONFIRM_KEY
echo    %CY%[Goi y] Hop thoai khong kha dung, quay ve xac nhan bang phim%C0%
echo    %CW%Bam phim bat ky de tiep tuc ...  (Bam Ctrl+C de huy)%C0%
pause >nul
:CONFIRM_YES
echo    [Xac nhan]
exit /b 0
:CONFIRM_NO
echo    [Da huy]
exit /b 1

rem ---- Sau khi khoi dong lai doi boot_completed=1, roi cho them 8 giay ----
rem   Khop hoan toan voi Reboot-Clean cua overnight.ps1 [boot_completed + 8s]
:WAIT_BOOT
set "WBN=0"
:WAIT_BOOT_L
set "WB="
for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell getprop sys.boot_completed 2^>nul') do set "WB=%%b"
if "!WB!"=="1" goto WAIT_BOOT_SETTLE
set /a WBN+=1
if !WBN! GEQ 120 exit /b 1
call :NAP 3
goto WAIT_BOOT_L
:WAIT_BOOT_SETTLE
set "BID="
for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell cat /proc/sys/kernel/random/boot_id 2^>nul') do set "BID=%%b"
echo    Ma boot !BID!
rem Tieu chi: boot_id phai la UUID v4, neu khong kernel van con giu trang thai gia mao cua vong truoc
echo(!BID!| findstr /r /c:"^[0-9a-f]*-[0-9a-f]*-4[0-9a-f]*-[89ab][0-9a-f]*-[0-9a-f]*$" >nul 2>nul
if not errorlevel 1 goto WAIT_BOOT_READY
echo    %CY%[!BANG!] Ma boot khong dung (kernel van giu trang thai vong truoc), khoi dong lai them 1 lan nua%C0%
%ADB% !ADBFLAGS! -s !SER! reboot >nul 2>&1
call :WAIT_DEV_LONG !T_WAIT_ADB!
if not "!ST!"=="device" exit /b 1
call :DETECT
set "WBN=0"
:WAIT_BOOT_L2
set "WB="
for /f "delims=" %%b in ('%ADB% !ADBFLAGS! -s !SER! shell getprop sys.boot_completed 2^>nul') do set "WB=%%b"
if "!WB!"=="1" goto WAIT_BOOT_READY
set /a WBN+=1
if !WBN! GEQ 120 exit /b 1
call :NAP 3
goto WAIT_BOOT_L2
:WAIT_BOOT_READY
call :NAP 8
exit /b 0


rem ---- Kiem tra fastboot co truc tuyen khong: co thiet bi thi dat FBOK=1 va cap nhat FBSER ----
rem   Cong dung: Sau khi mo khoa/flash dien thoai thuong tu khoi dong lai va thoat fastboot, luc nay chay lenh fastboot se
rem   treo o "< waiting for xxxx>". Tat ca lenh fastboot deu di qua chot bao ve nay truoc

:FB_ONLINE
rem   fastboot khong ho tro nhieu thiet bi: chi can danh sach co may la cho qua, dung may dau tien cap nhat FBSER
set "FBOK="
set "FBSER="
set /a _fbon=0
for /f "tokens=1" %%f in ('%FB% devices 2^>nul ^| findstr /r "fastboot"') do (
    set /a _fbon+=1
    if !_fbon! EQU 1 set "FBSER=%%f"
)
if !_fbon! GEQ 1 set "FBOK=1"
if !_fbon! GTR 1 if not defined FBMULTIWARN (
    set "FBMULTIWARN=1"
    echo    %CR%%BOLD%[!BANG!]%C0% Phat hien !_fbon! thiet bi fastboot: fastboot khong ho tro nhieu may, vui long chi cam 1 may%C0%
)
exit /b 0

rem ---- Khoi dong lai trong fastboot; Khi khong o fastboot hoac reboot khong hieu luc thi nhac khoi dong lai thu cong ----

:FB_REBOOT
call :FB_ONLINE
if not defined FBOK (
    echo    %CR%%BOLD%[!BANG!]%C0% Dien thoai khong con trong fastboot, vui long tu khoi dong lai thu cong
    exit /b 0
)
call :REBOOT_GATE
if errorlevel 1 exit /b 0
%FB% reboot
echo %CC%== Dang cho dien thoai khoi dong lai (toi da 10 giay) ...%C0%
call :NAP 5
call :FB_ONLINE
if defined FBOK echo    %CY%[!BANG!] Dien thoai van o fastboot, lenh reboot co the khong hieu luc, vui long nhan giu nut nguon khoi dong lai thu cong%C0%
exit /b 0

rem ---- Vong lap cho thiet bi fastboot, %1=so giay timeout; Chi phan dinh "co/khong", khong phan dinh trang/cam ----
rem   Trong luc cho lien tuc nhac "Nhiem vu chua hoan tat", tranh nguoi dung tuong script bi treo hoac da chay xong

:WAITFB
set "FBSER="
set /a _t=0
set /a _tnx=10
call :SAY "Nhiem vu van chua hoan tat, dang cho dien thoai ket noi lai, vui long khong rut cap"

:WF_LOOP
for /f "tokens=1" %%f in ('%FB% devices 2^>nul ^| findstr /r "fastboot"') do if not defined FBSER set "FBSER=%%f"
if defined FBSER exit /b 0
set /a _t+=2
rem   %~1=0 nghia la khong gioi han thoi gian: chi dung khi may quay lai, khong thoat theo so giay
if not "%~1"=="0" if !_t! GEQ %~1 exit /b 0
if !_t! GEQ !_tnx! (
    set /a _tnx+=10
    echo    %CY%[Dang cho] Nhiem vu chua hoan tat -- Dien thoai chua vao fastboot, vui long khong rut cap, khong dong cua so%C0%
)
call :NAP 2
goto WF_LOOP

rem ---- Tre (delay): %1=giay (thuc hien bang ping, khong phu thuoc lenh timeout) ----

:NAP
rem Tre: Uu tien timeout [do chinh xac cao, khong bi anh huong khi ICMP bi phan mem bao mat chan], khong co moi lui ve ping
if "%~1"=="" exit /b 0
timeout /t %~1 /nobreak >nul 2>&1
if not errorlevel 1 exit /b 0
set /a _nap=%~1+1
ping -n !_nap! 127.0.0.1 >nul 2>nul
exit /b 0

rem ---- May trang thai thiet bi: Dat DEVSTATE = adb | white | orange | unknown | none ----
rem   adb     He thong truc tuyen (adb reboot / adb reboot bootloader deu dung duoc)
rem   white   superfastboot mau trang (chi fastboot reboot duoc; muon vao phai nhan Giam am luong o man hinh dau)
rem   orange  fastboot mau cam chinh hang (co the fastboot reboot bootloader, co the flash)
rem   unknown fastboot co mat, nhung oem device-info khong doc ra giao dien
rem   none    Khong co gi ca

:STATE
set "ST=" & set "FBSER=" & set "FBUI=unknown" & set "DEVSTATE=none"
set "SER_OLD=!SER!"
rem Ban than adb devices se khoi dong server, khong goi rieng start-server nua, moi vong bot 1 tien trinh
rem Nhieu thiet bi thi :PICK_DEV cap SER; da chon thi dung tiep, khong hien lai menu chon moi vong
call :PICK_DEV
if defined SER (
    set "ST=device"
    set "DEVSTATE=adb"
    exit /b 0
)
rem Khong co may nao: tra SER ve gia tri hien thi truoc khi goi (thuong la "(Chua ket noi)"),
rem neu khong thanh trang thai se bi trong so seri
set "SER=!SER_OLD!"
set "FBALL=" & set /a _fbn=0
for /f "tokens=1" %%f in ('%FB% devices 2^>nul ^| findstr /r "fastboot"') do (
    set /a _fbn+=1
    set "FB_!_fbn!=%%f"
    set "FBALL=!FBALL! %%f"
)
if !_fbn! EQU 0 exit /b 0
set "FBSER=!FB_1!"
rem fastboot khong ho tro nhieu thiet bi: chi lay may dau tien hien thi, khong chon; nhieu may lenh fastboot se bao loi ngay
if !_fbn! GTR 1 echo    %CY%[!BANG!] Co !_fbn! thiet bi o fastboot, fastboot chi ho tro 1 may, vui long chi cam 1 may%C0%
call :DEVINFO Q
if /i "!FBUI!"=="white" set "DEVSTATE=white"
if /i "!FBUI!"=="orange" set "DEVSTATE=orange"
if /i "!DEVSTATE!"=="none" set "DEVSTATE=unknown"
exit /b 0

rem ---- Cho thiet bi xuat hien (trang thai bat ky), %1=giay; Trong luc do lien tuc nhac "Nhiem vu chua hoan tat" ----

:WAIT_STATE
set "FRESH="
set /a _ws=0
set /a _wsnx=10

:WS_LOOP
call :STATE
if not "!DEVSTATE!"=="none" goto WS_FOUND
set /a _ws+=2
if !_ws! GEQ %~1 goto WS_DONE
if !_ws! GEQ !_wsnx! (
    set /a _wsnx+=10
    echo    %CY%[Dang cho] Nhiem vu chua hoan tat -- Dien thoai chua ket noi, vui long khong rut cap, khong dong cua so%C0%
    for /f "tokens=2" %%b in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%b"=="unauthorized" echo    [Goi y] Dien thoai da cam nhung chua cap quyen, vui long bam Cho phep Go loi USB tren dien thoai
)
call :NAP 2
goto WS_LOOP

:WS_FOUND
set "FRESH=1"

:WS_DONE
set "WST=!_ws!"
exit /b 0

rem ---- Cho thiet bi roi khoi hoan toan (khong co ca adb / fastboot), %1=giay ----
rem   Cong dung: Sau khi gui lenh mo khoa/khoi dong lai, doi may thuc su ngat ket noi truoc roi moi cho ket noi lai, tranh loan thu tu thoi gian

:WAIT_LEAVE
set /a _wl=0

:WL_LOOP
call :STATE
if /i "!DEVSTATE!"=="none" exit /b 0
set /a _wl+=2
if !_wl! GEQ %~1 exit /b 0
call :NAP 2
goto WL_LOOP

rem ---- Dua dien thoai den giao dien muc tieu: %1=white|orange %2=tong so giay timeout ----
rem   Chuyen qua lai giua chu trang <-> chu cam, tu chon lenh theo trang thai hien tai:
rem     adb    -> white : adb reboot              (man hinh dau nhan Giam am luong)
rem     adb    -> orange: adb reboot bootloader   (lenh chinh thuc)
rem     white  -> orange: fastboot reboot bootloader  (chu trang ho tro, thuc te ve duoc chu cam, dung bam phim)
rem     orange -> white : fastboot reboot         (chu cam khong nhay vao chu trang duoc, phai khoi dong lai roi bam Giam am luong o man hinh dau)
rem     unknown-> Khong gui lenh (lenh khong thong, gui vo ich), chi nhac xu ly thu cong, qua UNKLIM giay thi dung
rem   Khong duoc nham muc tieu: 2/3 mo khoa chi nhan chu trang, 3/3 khoi phuc chi nhan chu cam
rem   Giao dien trang la muc tieu cung: Truyen 0 nghia la khong gioi han thoi gian, khoi dong lai lien tuc den khi vao duoc
rem   Chua ket noi thi tiep tuc cho, het gio moi bo cuoc; truoc moi lan gui lenh deu phat giong noi nhac ro co can bam phim khong

:GOTO_MODE
call :SAFE_BANNER
set "WANT=%~1"
set "GMLIM=%~2"
if not defined GMLIM set "GMLIM=900"
set /a _gmt=0
set /a _abs=0
set /a _nv=0
set "NDH300="
set "UNKHINT="
set "NDW="
set "OEM_HINTED="
set "FRESH="
set "ABSLIM=2400"
set "UNKLIM=300"
set /a _ukt=0
if /i "!WANT!"=="white" if "!GMLIM!"=="0" echo == Muc tieu: superfastboot mau trang, se khoi dong lai den khi vao duoc thi thoi, lien tuc !ABSLIM! giay khong co thiet bi moi dung, Ctrl+C de thoat

:GM_LOOP
rem Neu WAIT_STATE da kiem tra roi thi tai su dung, khong do lai
if not defined FRESH call :STATE
set "FRESH="
if /i "!DEVSTATE!"=="!WANT!" (
    set "WNAME=superfastboot mau trang"
    if /i "!WANT!"=="orange" set "WNAME=fastboot mau cam"
    echo    %CG2%[OK] Da vao giao dien muc tieu: !WNAME!  ^(!FBSER!^)%C0%
    exit /b 0
)
if !GMLIM! GTR 0 if !_gmt! GEQ !GMLIM! (
    echo    %CR%%BOLD%[!BANG!]%C0% Cho du !GMLIM! giay van chua vao duoc giao dien muc tieu, da dung
    exit /b 1
)
if /i "!DEVSTATE!"=="none" (set /a _abs+=60) else (set /a _abs=0)
  if !_abs! GEQ !ABSLIM! (
      call :GM_FAIL_NODEV
      exit /b 1
  )
rem   unknown (fastboot con, nhung khong doc duoc giao dien): khong gui duoc lenh nao, tinh gio rieng, qua gio thi dung, khong treo im lang
rem   Moi vong khoang 2 giay, cong don 2 giay; doc duoc giao dien thi reset ve 0, khong anh huong chuyen che do binh thuong
if /i "!DEVSTATE!"=="unknown" (set /a _ukt+=2) else (set /a _ukt=0)
if !_ukt! GEQ !UNKLIM! (
    call :GM_FAIL_UNK
    exit /b 1
)
set "AS=!ADBFLAGS!"
if defined SER set "AS=!ADBFLAGS! -s !SER!"
if /i "!DEVSTATE!"=="adb" goto GM_ADB
if /i "!DEVSTATE!"=="white" goto GM_WHITE
if /i "!DEVSTATE!"=="orange" goto GM_ORANGE
if /i "!DEVSTATE!"=="unknown" goto GM_UNK
goto GM_NONE

:GM_ADB
if /i "!WANT!"=="orange" (
    echo %CC%== Dien thoai dang trong he thong: adb reboot bootloader vao fastboot chu cam%C0%
    echo    %CY%[!BANG!] Lan nay khong nhan bat ky phim nao%C0%
    call :SAY "Dien thoai dang o trong he thong, dang khoi dong lai vao fastboot mau cam, lan nay khong nhan bat ky phim nao"
    %ADB% !AS! reboot bootloader
) else (
    rem Chi nhac 1 lan, khong ngat vong lap: thu 60 giay van bat vao he thong, hau het do chua bat Mo khoa OEM
    if !_gmt! GEQ 60 if not defined OEM_HINTED (
        set "OEM_HINTED=1"
        echo    %CGY%[Goi y] Da thu !_gmt! giay van khoi dong vao he thong: Hau het la chua bat [Mo khoa OEM] trong Tuy chon nha phat trien%C0%
        echo    %CGY%       Khi chua bat, man hinh dau khong hien chu trang, bam Giam am luong cung khong vao duoc superfastboot%C0%
        echo    %CGY%       Khong anh huong tiep tuc: script van tu khoi dong lai, chi la co the mai khong bam vao duoc%C0%
    )
    echo %CC%== Dien thoai dang trong he thong ^(da bat nguon^): reboot thuong vao superfastboot trang%C0%
    echo    %CY%%BOLD%[!BANG!] Dien thoai da bat len, bay gio khoi dong lai thu lan nua: Khi man hinh dau hien chu trang hay nhan giu Giam am luong%C0%
    call :SAY "Dien thoai da bat len. Bay gio khoi dong lai thu lan nua, vui long nhin man hinh, khi man hinh dau hien chu trang hay nhan giu Giam am luong"
    %ADB% !AS! reboot
)
call :NAP 8
set /a _gmt+=8
goto GM_WAIT

:GM_WHITE
echo %CC%== Vao nham superfastboot trang, muc tieu la fastboot chu cam%C0%
echo    %CY%%BOLD%[!BANG!] Gui lenh fastboot reboot bootloader, binh thuong chac chan se vao fastboot mau cam%C0%
echo    %CY%[!BANG!] Lan nay khong nhan bat ky phim nao, khong cham vao may%C0%
call :SAY "Phat hien vao nham giao dien trang. Bay gio gui lenh ve fastboot mau cam, lan nay khong nhan bat ky phim nao"
rem Lenh nay khong ghi phan vung nao, chi khoi dong lai, khong hoi xac nhan rieng nua
%FB% reboot bootloader > "!TMPFB!" 2>&1
type "!TMPFB!"
findstr /i /c:"FAILED" /c:"error:" /c:"not allowed" /c:"cannot" /c:"unknown" "!TMPFB!" >nul 2>&1
if not errorlevel 1 echo    %CR%[!BANG!] Lenh bi tu choi: Kiem tra xem co ai bam phim khong, hoac dien thoai khong con o giao dien trang%C0%
call :NAP 8
set /a _gmt+=8
goto GM_WAIT

:GM_ORANGE
echo %CC%== Hien dang la fastboot chu cam, muc tieu la superfastboot trang%C0%
echo    Tu giao dien cam khong vao thang trang duoc, phai khoi dong lai, khi man hinh dau hien chu trang hay nhan giu Giam am luong
call :SAY "Sap khoi dong lai. Vui long nhin ky man hinh dien thoai, khi man hinh dau hien chu trang hay nhan giu Giam am luong de vao superfastboot mau trang"
%FB% reboot >nul 2>&1
if !_gmt! GEQ 60 echo    Neu mai khong phan hoi: Nhan giu nut nguon khoang 10 giay de khoi dong lai cuong buc, man hinh dau hien chu trang thi nhan Giam am luong
call :NAP 8
set /a _gmt+=8
goto GM_WAIT

:GM_UNK
rem Khong doc duoc giao dien: o day khong gui lenh nao. Gui reboot co the dua may vao trang thai te hon, chi nhac xu ly thu cong
if not defined UNKHINT (
    set "UNKHINT=1"
    echo %CC%== fastboot da ket noi, nhung khong doc duoc giao dien ^(oem device-info khong tra ve truong unlocked^)%C0%
    echo    %CR%%BOLD%  Script khong gui bat ky lenh nao o day, cung khong khoi dong lai dien thoai%C0%
    echo    %CGY%  Vui long thu cong: Bam giu [Phim Nguon] 15 giay de tat nguon%C0%
    echo    %CGY%  Sau do bam giu [Giam am luong] + [Nguon] 10 giay de vao fastboot%C0%
    if /i "!WANT!"=="white" (
        echo    %CGY%  Muc tieu lan nay la chu trang: Khi man hinh dau hien chu trang thi bam giu Giam am luong%C0%
    ) else (
        echo    %CGY%  Muc tieu lan nay la chu cam: Vao chu trang xong dung bam gi, script se tu reboot bootloader sang chu cam%C0%
    )
    echo    %CGY%  Xu ly xong trong !UNKLIM! giay se tu tiep tuc; qua !UNKLIM! giay se dung, quay ve menu chinh chay [5]%C0%
    call :SAY "Khong doc duoc giao dien. Script khong gui lenh nao, vui long giu phim nguon muoi lam giay tat may, roi giu giam am luong va nguon vao fastboot"
)
rem   Nhanh nay khong gui lenh, khong do nhanh: moi vong ngu 2 giay de _ukt+=2 trong GM_LOOP dung bang 2 giay
call :NAP 2
set /a _gmt+=2
goto GM_WAIT

:GM_NONE
echo    %CR%%BOLD%[!BANG!] Khong phat hien dien thoai -- Cam rut cap / Cam dung dien thoai / Cam khoi dong lai PC%C0%
echo    %CGY%  Rut cap hoac giu Nguon luc nay: Dien thoai khoi dong voi phan vung da sua = Cham than do%C0%
rem   Lan dau vao cho yen 30 giay (dien thoai dang chuyen che do), 30 giay chua thay may moi bat cai driver 1 lan
if not defined NDW (
    set "NDW=1"
    call :NAP 30
    if not defined DRV_PROMPTED (
        set "DRV_PROMPTED=1"
        call :GM_NODEV_HELP
    )
)
rem   Khong co may cho du 300 giay: nhac truoc chay lai [5], khong ngat vong cho, cho tiep den tong thoi gian
if !_abs! GEQ 300 if not defined NDH300 (
    set "NDH300=1"
    echo    %CR%%BOLD%[!BANG!]%C0% Da 300 giay khong thay dien thoai
    echo    Khoan hay rut cap: Dien thoai khoi dong lai / chuyen che do mat ket noi vai chuc giay la binh thuong
    echo    Cho den het tong thoi gian se tu dung, luc do tat cua so chay lai [5], cam rut cap suot qua trinh
)
set /a _nv+=1
if !_nv! GEQ 2 (
    set /a _nv=0
    if /i "!WANT!"=="white" (
        call :SAY "Nhiem vu van chua hoan tat. Khong phat hien dien thoai, vui long nhan giu Giam am luong khi man hinh dau hien chu trang"
    ) else (
        call :SAY "Nhiem vu van chua hoan tat. Dang cho dien thoai ket noi, vui long khong rut cap"
    )
)

goto GM_WAIT
rem ---- Trong luc cho thiet bi khong thay may: tu mo trinh cai driver, cai xong cho tiep, khong ngat quy trinh ----

:GM_NODEV_HELP
echo.
echo   ==================================================
echo      %CY%[Dang cho] Phia may tinh khong nhin thay dien thoai%C0%
echo   ==================================================
echo      Hau het do chua cai driver fastboot, hien tu dong mo trinh cai dat driver
echo      Vui long mo [Device Manager] xac nhan thay Android Bootloader Interface
echo      %CR%%BOLD%  Trong luc cai driver: Khong rut cap, khong khoi dong lai PC, khong dung dien thoai%C0%
echo      Cai xong quay lai cua so nay la duoc, script van luon cho, khong can lam lai
echo   --------------------------------------------------
call :DRV_INSTALL auto
echo    %CG2%[OK] Tiep tuc cho dien thoai ket noi: Khong rut cap, dien thoai khong thoat fastboot%C0%
exit /b 0

:GM_WAIT
call :WAIT_STATE 60
set /a _gmt+=WST
goto GM_LOOP
rem ---- Ket thuc qua gio "khong doc duoc giao dien fastboot" trong GOTO_MODE ----
rem   Trang thai nay lenh fastboot khong thong, gui reboot cung khong phan hoi, nen khong gui lenh nao, het gio la dung

:GM_FAIL_UNK
echo    %CR%%BOLD%[!BANG!]%C0% Khong doc duoc giao dien fastboot da qua !UNKLIM! giay, da dung
echo    %CGY%  Trang thai nay script khong gui duoc lenh nao: reboot cung vo tac dung, nen khong thu nua%C0%
echo    %CGY%  Vui long thu cong: Bam giu [Phim Nguon] 15 giay de tat nguon%C0%
echo    %CGY%  Sau do bam giu [Giam am luong] + [Nguon] 10 giay de vao fastboot%C0%
echo    %CGY%  Vao duoc fastboot chu cam xong, quay ve menu chinh chay [5] de lam tiep%C0%
call :SAY "Khong doc duoc giao dien da qua gio. Vui long giu phim nguon muoi lam giay tat may, roi giu giam am luong va nguon muoi giay vao fastboot, sau do quay ve menu chinh chay nam"
exit /b 0

rem ---- Chan doan that bai khi "khong co thiet bi trong thoi gian dai" trong GOTO_MODE ----
rem   Chuyen xu ly truong hop "chi co driver adb, khong co driver fastboot":
rem   Dien thoai dang cam, da vao giao dien chu trang/chu cam, nhung fastboot khong nhan ra

:GM_FAIL_NODEV
if defined DD_DONE (
    echo   %CR%%BOLD%  Dien thoai co the hien cham than do / "The system has been destroyed"%C0%
    echo   %CG2%  Khong phai brick: Khong qua AVB, du lieu van con, vao duoc fastboot la cuu duoc%C0%
    echo   %CGY%   1^) Bam giu Nguon 15 giay tat may
    echo   %CGY%   2^) Bam giu [Giam am luong + Nguon] 10 giay vao fastboot
    echo   %CGY%   3^) Cam lai cap, chay [5] chon [Tu dong] de lam tiep
    echo   %CGY%   4^) Khong vao duoc: [16]
    exit /b 0
)
echo    %CR%%BOLD%[!BANG!]%C0% Lien tuc !ABSLIM! giay khong phat hien thiet bi, da dung
echo    Vui long kiem tra: Cap du lieu da cam chat chua / dien thoai co bi den man hinh khong / driver co binh thuong khong
echo    %CGY%[Chan doan] Ca adb devices / fastboot devices deu khong co thiet bi%C0%
echo    %CGY%            Doi cap du lieu truoc ^(mot so cap chi sac^), cam cong USB mat sau PC, xac nhan dien thoai da bat nguon
exit /b 0

rem ---- Kiem tra tung muc trong danh sach: %1=sha256 %2=md5 %3=size %4=duong dan tuong doi ----

:VONE
set "VF=%~4"
if not exist "%~dp0bin\!VF!" (
    set /a VMISS+=1
    exit /b 0
)
for %%s in ("%~dp0bin\!VF!") do set "FSZ=%%~zs"
if not "!FSZ!"=="%~3" (
    echo    %CR%%BOLD%[!BANG!]%C0% !VF!  Kich thuoc !FSZ! ^(phai la %~3^)
    set /a VBAD+=1
    exit /b 0
)
call :CHASH "%~dp0bin\!VF!"
if /i not "!H1!"=="%~1" (
    echo    %CR%%BOLD%[!BANG!]%C0% !VF!  sha256 khong khop
    set /a VBAD+=1
    exit /b 0
)
call :FMD5 "%~dp0bin\!VF!"
if /i not "!M1!"=="%~2" (
    echo    %CR%%BOLD%[!BANG!]%C0% !VF!  md5 khong khop
    set /a VBAD+=1
    exit /b 0
)
set /a VOK+=1
exit /b 0

rem ---- Tinh toan ven payload: Phat hien ngay khi bi phan mem diet virus cach ly / xoa trang / cat ngang ----
rem   Sai kich thuoc -> PAYERR (tinh la hong ngay); Sai hash -> PAYWARN (co the nguoi dung tu thay payload)
rem   Luu y: Khi certutil that bai se tra ve "CertUtil: -hashfile FAILED", khong duoc dung lam gia tri hash

rem ---- Day file va kiem tra: %1=file cuc bo %2=duong dan tren may (thanh cong errorlevel 0) ----
rem   Tai sao khong dua vao ma thoat cua adb: Thuc te co may khi push bao loi truoc
rem     adb: error: failed to copy ... remote couldn't create file: Permission denied
rem   ngay sau do lai in "1 file pushed", ma thoat la 1 nhung file thuc ra da nam tren dien thoai.
rem   Thong nhat lay so byte thuc te tren thiet bi lam chuan, neu khong se phan dinh nham la that bai va thu lai vo han.

rem ---- Chi dat lai errorlevel ve 1, dung cho nhanh "bo qua du phong" ----

:SETFAIL1
exit /b 1

:PUSH_V
set "PV_L=%~1" & set "PV_R=%~2"
set "PV_LSZ=" & set "PV_RSZ="
for %%s in ("!PV_L!") do set "PV_LSZ=%%~zs"
%ADB% !ADBFLAGS! -s !SER! push "!PV_L!" "!PV_R!" > "!TMPPUSH!" 2>&1
for /f "tokens=1" %%s in ('%ADB% !ADBFLAGS! -s !SER! shell "wc -c < !PV_R! 2>/dev/null" 2^>nul') do set "PV_RSZ=%%s"
if defined PV_RSZ set "PV_RSZ=!PV_RSZ: =!"
if not defined PV_RSZ exit /b 1
if not defined PV_LSZ exit /b 1
if "!PV_RSZ!"=="!PV_LSZ!" exit /b 0
exit /b 1

:CHK_PAYLOAD
set "PAYERR=" & set "PAYWARN=" & set "PSZ=" & set "H1="
if not exist "!PAYLOAD!" (set "PAYERR=File khong ton tai, da bi xoa hoac bi cach ly" & exit /b 0)
for %%s in ("!PAYLOAD!") do set "PSZ=%%~zs"
for %%p in ("!PAYLOAD!") do set "PAYNAME=%%~nxp"
rem Moi payload co 1 kich thuoc + hash mong doi: Chon theo ten file, sau nay them payload moi chi can them 1 dong o day
rem   elf_306.bin  2269272 byte   Dung chung 306/307/308: chi kiem tra kernel, athens/songyuan deu chay duoc
rem   elf_404.bin  182336  byte
rem   elf_405.bin  182336  byte
set "PAYHASH=2e83dfb876a47584fb342964bd9139ef37aa28383f12979858e285365089589d"
set "PAYSIZE=182336"
if /i "!PAYNAME!"=="elf_405.bin" set "PAYHASH=898c414f60f9ce0e652d3fdac7a4a817c9fc6f764de87998b70b77d52021b85f"
if /i "!PAYNAME!"=="timer_songyuan" (
    set "PAYHASH=b0a70e195d1037b4a41fea786184f203fc8611d7849f6ae73d771a9c773758f3"
    set "PAYSIZE=1450672"
)
if /i "!PAYNAME!"=="timer_songyuan310" (
    set "PAYHASH=8e424612606e582dd3959a8e46ac61531406d4b56f6e991611a2df0dcd9716ba"
    set "PAYSIZE=1450672"
)
if /i "!PAYNAME!"=="timer_athens307" (
    set "PAYHASH=d2d7e8005b1272b2772c50a523bfdc528a7b97ad1bd2d6b1d7464935fc71f868"
    set "PAYSIZE=1450656"
)
if /i "!PAYNAME!"=="timer_songyuan409" (
    set "PAYHASH=5d0dc6a8a89be445107c1941e232b85f446c4dedf28879fd8de5cfa6fac47f26"
    set "PAYSIZE=1450672"
)
if /i "!PAYNAME!"=="elf_306.bin" (
    set "PAYHASH=a845e1aab8eb32edcd124576147eb7a024c6ab05b372ac7284275e2c35bb39fe"
    set "PAYSIZE=2269272"
)
if not "!PSZ!"=="!PAYSIZE!" (
    set "PAYERR=!PAYNAME! kich thuoc !PSZ! byte, phai la !PAYSIZE! byte, da bi cat ngang hoac xoa trang"
    exit /b 0
)
call :CHASH "!PAYLOAD!"
if "!H1:~63,1!"=="" set "H1="
if not defined H1 (set "PAYWARN=certutil khong kha dung, bo qua kiem tra hash" & exit /b 0)
if /i not "!H1!"=="!PAYHASH!" set "PAYERR=!PAYNAME! sha256 khong khop (thuc te !H1!, phai la !PAYHASH!): Payload bi thay the hoac sai phien ban, tu choi chay"
exit /b 0

rem ---- certutil lay sha256: %1=file, ket qua luu vao H1 ----

:CHASH
set "H1="
for /f "skip=1 delims=" %%h in ('certutil -hashfile "%~1" SHA256 2^>nul') do if not defined H1 set "H1=%%h"
if defined H1 set "H1=!H1: =!"
exit /b 0

rem ---- certutil lay md5: %1=file, ket qua luu vao M1 ----

:FMD5
set "M1="
for /f "skip=1 delims=" %%h in ('certutil -hashfile "%~1" MD5 2^>nul') do if not defined M1 set "M1=%%h"
if defined M1 set "M1=!M1: =!"
exit /b 0
rem ---- sha256 file tren may tinh: %1=file, ket qua luu vao H1 (chi dung certutil, khong goi PowerShell) ----

:FHASH
set "H1="
if not defined H1 for /f "skip=1 delims=" %%h in ('certutil -hashfile "%~1" SHA256 2^>nul') do if not defined H1 set "H1=%%h"
if defined H1 set "H1=!H1: =!"
exit /b 0

rem ---- Kiem tra: %1=file may tinh %2=file thiet bi %3=nhan ----

:VHASH
set "H1=" & set "H2="
call :FHASH "%~1"
for /f "tokens=1" %%h in ('%ADB% !ADBFLAGS! -s !SER! shell "sha256sum %~2" 2^>nul') do set "H2=%%h"
rem   Ca 2 ben deu rong thi if "==" se coi nhu khop, phai kiem tra rong truoc, neu khong day that bai van tinh la dat
if not defined H1 (
    echo    %CR%%BOLD%[!BANG!]%C0% %~3  May tinh khong tinh duoc sha256 ^(certutil khong kha dung / file khong ton tai^)
    set "ERR=1"
    exit /b 0
)
if not defined H2 (
    echo    %CR%%BOLD%[!BANG!]%C0% %~3  Dien thoai khong tinh duoc sha256 ^(day file that bai / may khong co sha256sum^)
    set "ERR=1"
    exit /b 0
)
if /i "!H1!"=="!H2!" (
    echo    %CG2%[OK]%C0% %~3
) else (
    echo    %CR%%BOLD%[!BANG!]%C0% %~3  May tinh=!H1!  Dien thoai=!H2!
    set "ERR=1"
)
exit /b 0

rem ---- Giao dien: Mau ANSI TrueColor + Ve de tai cho (khong nhay man hinh, khong phu thuoc PowerShell) ----

:UIHDR
set "U_SER=!SER!" & set "U_VER=!VER!" & set "U_SU=!SUSTATE!" & set "U_LOCK=!LOCKED!"
set "U_DEV=!DEV!" & set "U_DEVD=!DEVDISP!"
set "CLKT=%TIME:~0,5%"
set "V1=%CGY%" & set "V2=%CGY%" & set "V3=%CGY%" & set "V4=%CGY%" & set "V5=%CGY%"
if "!U_SER!"=="(Chua ket noi)" set "V1=%CR%"
if not "!U_SER!"=="(Chua ket noi)" if defined U_SER set "V1=%CG2%"
if "!U_VER!"=="Khong ro" set "V2=%CY%"
if not "!U_VER!"=="Khong ro" if not "!U_VER!"=="-" if defined U_VER set "V2=%CG2%"
if "!U_SU!"=="Da co" set "V3=%CG2%"
if "!U_LOCK!"=="Chua khoa" set "V4=%CG2%"
if "!U_LOCK!"=="Da gia khoa" set "V4=%CY%"
if "!U_LOCK!"=="Da khoa" set "V4=%CR%"
rem Nhan dien dong may that bai dung mau do: Khi khong nhan ra dong may moi loi vao flash deu bi :GUARD_SYS chan cung
if not defined U_DEV set "V5=%CR%"
if /i "!U_DEV!"=="athens" set "V5=%CG2%"
if /i "!U_DEV!"=="songyuan" set "V5=%CG2%"
rem Bieu ngu 2 dong may: Dong may hien tai sang xanh + mui ten, dong may kia mau xam, nhin la biet dang cam may nao
set "P1=%CGY%" & set "P2=%CGY%" & set "PT1=" & set "PT2="
if /i "!U_DEV!"=="athens"   (set "P1=%L1%%BOLD%" & set "PT1= ← Hien tai")
if /i "!U_DEV!"=="songyuan" (set "P2=%L1%%BOLD%" & set "PT2= ← Hien tai")
if defined ANSI (<nul set /p "_x=%CURH%")
echo.%EL%
echo.%EL%
echo %CGY%                                          %L1%  ██╗  ██╗ ██╗ ██████╗  ██████╗%C0%%EL%
echo %CGY%                                          %L2%  ██║ ██╔╝███║██╔═████╗██╔═████╗%C0%%EL%
echo %CGY%                                          %L3%  █████╔╝ ╚██║██║██╔██║██║██╔██║%C0%%EL%
echo %CGY%                                          %L4%  ██╔═██╗  ██║████╔╝██║████╔╝██║%C0%%EL%
echo %CGY%                                          %L5%  ██║  ██╗ ██║╚██████╔╝╚██████╔╝%C0%%EL%
echo %CGY%                                          %L6%  ╚═╝  ╚═╝ ╚═╝ ╚═════╝  ╚═════╝%C0%%EL%
echo %CGY%                                         %P1%PRO · athens%PT1%%C0%  %CGY%┃%C0%  %P2%PRO MAX · songyuan%PT2%%C0%%EL%
echo %CG2%                                             Cong cu 2 dong may · Tac gia: CoolApk LZShuiJun · v!TOOLVER! · Mien phi%C0%%EL%
echo %CGY%         Thiet bi%C0% %V1%!U_SER!%C0%  %CGY%Dong may%C0% %V5%!U_DEVD!%C0%  %CGY%Phien ban%C0% %V2%!U_VER!%C0%  %CGY%su%C0% %V3%!U_SU!%C0%  %CGY%Khoa%C0% %V4%!U_LOCK!%C0%  %CGY%!CLKT!%C0%%EL%
echo.%EL%
echo %CGY%──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────%EL%
echo.%EL%
echo %BOLD%%CY%★ Chua mo khoa? Chi lam 4 muc nay ★%C0%                 %BOLD%%CY%● Da mo khoa? Chi dung cac muc duoi day ●%C0%      %BOLD%%CR%[ Danh cho tac gia ]%C0%%EL%
echo.%EL%
echo %BOLD%%CC%[1]%C0%%CW%Mo khoa thuong + KernelSU%C0%  %CC%Mo vinh vien%C0% %CR%Xoa DL%C0%       %BOLD%%CC%[4]%C0%%CW%Cai gia khoa + KernelSU%C0%  %CR%Xoa DL%C0%          %BOLD%%CC%[6]%C0%%CW%Sao luu phan vung%C0%%EL%
echo %BOLD%%CC%[2]%C0%%CW%Gia khoa + KernelSU%C0%  %CG2%Giu DL%C0%                        %BOLD%%CC%[5]%C0%%CW%Go gia khoa BL%C0%  %CR%Xoa DL%C0%                   %BOLD%%CC%[7]%C0%%CW%Tu kiem tra (Chi doc)%C0%%EL%
echo %BOLD%%CC%[3]%C0%%CW%Gia khoa + Mo khoa superfastboot%C0%  %CC%Mo vinh vien%C0% %CG2%Giu DL%C0% %BOLD%%CC%[12]%C0%%CW%Root 1 cham (Tu dong)%C0%  %CG2%Giu DL%C0%           %BOLD%%CC%[9]%C0%%CW%Xem nhat ky chay%C0%%EL%
echo %BOLD%%CC%[10]%C0%%CW%Chi mo khoa (superfastboot trang)%C0%  %CC%Mo vinh vien%C0% %CG2%Giu DL%C0% %BOLD%%CC%[13]%C0%%CW%Go Root 1 cham (Tu dong)%C0%  %CG2%Giu DL%C0%       %BOLD%%CC%[8]%C0%%CW%Lay quyen (su)%C0%  %CR%Tac gia%C0%%EL%
echo                                                                                             %BOLD%%CC%[14]%C0%%CW%Giai phong ^& Thoat%C0%%EL%
echo.%EL%
echo %CGY%──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────%EL%
echo.%EL%
echo                        %CR%%BOLD%[16]%C0%%CR%Cuu cham than do%C0%   %BOLD%%CC%[11]%C0%%CW%Ung ho tac gia%C0%  %CG2%Thay hay co the ung ho%C0%   %BOLD%%CC%[15]%C0%%CW%Them cong cu%C0%  %CGY%Phan chieu%C0%%EL%
echo                                             %BOLD%%CC%[17]%C0%%CW%Ho tro tu xa va ky thuat%C0%%EL%
echo.%EL%
echo %CG2%  Cong cu mien phi vinh vien · Khong thu phi · Cam ban lai · Tai nguyen tu mang, xoa trong 24 gio · %C0%%CR%Up ROM co rui ro, tu chiu trach nhiem%C0%%EL%
echo.%EL%
if defined ANSI (<nul set /p "_x=%ED%%CURS%")
exit /b 0

rem ---- Tieu de cua so: %1=trang thai (^| can escape, neu khong se bi coi la pipe) ----

rem ---- Phat giong noi: %1=van ban can doc; Tien trinh chay ngam doc hang doi, chi phat cau moi nhat ----
rem   NOVOICE=1 tat tieng; Khong co _say.vbs tu dong bo qua; Hang doi ghi file tam roi ghi de, tranh doc nua chung

:SAY
if defined NOVOICE exit /b 0
if not exist "!SAYVBS!" exit /b 0
>"!SAYQT!" echo !RANDOM!!RANDOM!
>>"!SAYQT!" echo %~1
call :SAY_UP
move /y "!SAYQT!" "!SAYQ!" >nul 2>&1
if exist "!SAYQT!" copy /y "!SAYQT!" "!SAYQ!" >nul 2>&1
if exist "!SAYQT!" del /f /q "!SAYQT!" >nul 2>&1
exit /b 0

rem ---- Giu trinh canh giong noi song: Sau khi ranh qua gio hoac bi tat, truoc lan phat tiep theo se tu dong bat lai ----

:SAY_UP
if not exist "!SAYVBS!" exit /b 0
if exist "!SAYALIVE!" exit /b 0
if exist "!SAYQ!" del /f /q "!SAYQ!" >nul 2>&1
start "" /b cscript //nologo //B "!SAYVBS!" "!TMPD!" >nul 2>&1
set /a SAYW=0
:SAY_UP_W
if exist "!SAYALIVE!" exit /b 0
call :NAP 1
set /a SAYW+=1
if !SAYW! LSS 3 goto :SAY_UP_W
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

rem ---- Loi chao khi vao menu lan dau (chi phat 1 lan) ----

:GREET
if defined GREETED exit /b 0
set "GREETED=1"
set "HH=!TIME:~0,2!" & set "MM=!TIME:~3,2!"
set "HH=!HH: =0!" & set "MM=!MM: =0!"
set /a HH=1!HH!-100
set /a MM=1!MM!-100
call :SAY "Bay gio la !HH! gio !MM! phut, xin chao !USERNAME!, ban muon lam gi"
exit /b 0

:TTL
title Cong cu K100 Pro / Pro Max ^| %~1
exit /b 0

rem ---- Tuyen bo khi khoi dong (moi lan chay chi hien 1 lan): Xoa sau 24 gio / Cam mua ban ----

:NOTICE
cls
title Tuyen bo su dung
echo.
echo   ==================================================
echo      T U Y E N   B O   S U   D U N G
echo   ==================================================
echo.
echo     1. Cong cu nay phat hanh mien phi vinh vien, khong co bat ky khoan thu phi nao.
echo     2. Nghiem cam moi hinh thuc thu loi: Cam mua ban lai, cam dong goi lai de ban.
echo     3. Chia se lai bat buoc giu nguyen tuyen bo nay va ten tac gia, khong duoc sua xoa.
echo     4. Flash may, mo khoa, xoa du lieu deu la thao tac khong the dao nguoc, tu chiu moi rui ro.
echo.
echo   ==================================================
echo      Tu dong vao menu chinh sau 3 giay
call :NAP 3
>"%~dp0logs\.notice" echo 1
exit /b 0

rem ---- Trang thai ket thuc: Doi tieu de + Tam dung + Ve menu; %1=trang thai ----

:PM
call :QUIET_UNDO
call :SAY "!PMSG!"
call :TTL "!PMSG!"
pause
goto MENU

rem ---- Tu phuc hoi adb: Cach ly moi truong -> Kiem tra server phan hoi -> Diet tien trinh bat lai -> Doi cong du phong -> Chan doan ----
rem   Loi dien hinh phia nguoi dung (platform-tools 37 + %TEMP% bi hong):
rem     * daemon not running; starting now at tcp:5037
rem     F adb : main.cpp:55 cannot open C:\Users\xxx\AppData\Local\Temp\adb.log: Permission denied
rem     could not read ok from ADB Server / failed to start daemon / cannot connect to daemon
rem   4 buoc du phong o day, chi can adb.exe khong bi diet virus chan chet la chac chan chay len duoc.

:ADB_HEAL
if defined ADBHEALED exit /b 0
set "ADBHEALED=1"
set "ADBLOGOK="

rem --- 1) Tim 1 thu muc thuc su ghi duoc de dat adb.log (uu tien _tmp\ cua cong cu) ---
if not exist "!ADBLOGDIR!" md "!ADBLOGDIR!" >nul 2>&1
>"!ADBLOGDIR!\_w.tmp" echo 1 2>nul
if exist "!ADBLOGDIR!\_w.tmp" (
    set "ADBLOGOK=1"
    del /f /q "!ADBLOGDIR!\_w.tmp" >nul 2>&1
)
if not defined ADBLOGOK (
    rem Thu muc cong cu khong ghi duoc (o chi doc/USB/dang bi chiem) -> lui ve thu muc user de adb it nhat van chay len duoc
    set "ADBLOGDIR=%LOCALAPPDATA%\k100pm"
    if not exist "!ADBLOGDIR!" md "!ADBLOGDIR!" >nul 2>&1
    >"!ADBLOGDIR!\_w.tmp" echo 1 2>nul
    if exist "!ADBLOGDIR!\_w.tmp" (
        set "ADBLOGOK=1"
        del /f /q "!ADBLOGDIR!\_w.tmp" >nul 2>&1
    )
)
if not defined ADBLOGOK (
    rem Ca 2 noi khong ghi duoc: giu mac dinh de adb tu bao loi, nhung hien ro nguyen nhan truoc
    set "ADBLOGDIR=%LOCALAPPDATA%\Temp"
)
set "ADBLOG=!ADBLOGDIR!\adb.log"
set "ANDROID_ADB_LOG_PATH=!ADBLOG!"
rem Tien trinh con (adb / fastboot / certutil / powershell) deu dung thu muc nay, khong dung %TEMP% he thong
set "TEMP=!ADBLOGDIR!"
set "TMP=!ADBLOGDIR!"
set "TMPDIR=!ADBLOGDIR!"

rem --- 2) Xoa adb.log ton dong tu lan truoc (go thuoc tinh chi doc truoc, neu khong adb khong mo duoc) ---
if exist "!ADBLOG!" (
    attrib -r -s -h "!ADBLOG!" >nul 2>&1
    del /f /q "!ADBLOG!" >nul 2>&1
)

rem --- 3) May chu hien tai phan hoi duoc thi dung luon, tiet kiem 1-2 giay ---
set "ADBALIVE="
for /f "delims=" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%a"=="List of devices attached" set "ADBALIVE=1"
if defined ADBALIVE exit /b 0

rem --- 4) Khong phan hoi: cho server tu thoat truoc, chi tat adb nam trong bin\ cua cong cu nay, roi khoi dong lai ---
rem   Khop theo duong dan file chay, khong dung vao adb cua Android Studio / tro ly dien thoai / gia lap
%ADB% !ADBFLAGS! kill-server >nul 2>&1
for /f "delims=" %%p in ('%PWSH% -NoProfile -Command "Get-Process adb -ErrorAction SilentlyContinue ^| Where-Object { $_.Path -like '%~dp0bin*' } ^| ForEach-Object { $_.Id }" 2^>nul') do taskkill /f /pid %%p >nul 2>&1
call :NAP 1
set "ADBSTART=!ADBLOGDIR!\_adb_start.txt"
%ADB% !ADBFLAGS! start-server > "!ADBSTART!" 2>&1
set "ADBALIVE="
for /f "delims=" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%a"=="List of devices attached" set "ADBALIVE=1"
if defined ADBALIVE exit /b 0

rem --- 5) Cong 5037 khong chay len duoc: doi sang cong 5038 du phong (rat huu ich khi chay chung phan mem ho tro dien thoai) ---
set "ADBPORT=5038"
set "ADBFLAGS=-P !ADBPORT!"
%ADB% !ADBFLAGS! start-server > "!ADBSTART!" 2>&1
set "ADBALIVE="
for /f "delims=" %%a in ('%ADB% !ADBFLAGS! devices 2^>nul') do if /i "%%a"=="List of devices attached" set "ADBALIVE=1"
if defined ADBALIVE (
    echo.
    echo    %CY%[!BANG!] Cong 5037 khong khoi dong duoc, da tu dong chuyen sang 5038%C0%
    echo    %CGY%  Trong cong cu nay moi thu binh thuong; nhung neu tu go adb devices phai them -P 5038 moi thay thiet bi%C0%
    call :LOG "adb da chuyen sang cong 5038"
    exit /b 0
)

rem --- 6) That bai het: In chan doan co the lam theo ngay ---
call :ADB_DIAG
exit /b 0

rem ---- Chan doan chinh xac khi adb khong len: chiem cong / tao duoc log khong / diet virus chan ----

:ADB_DIAG
echo.
echo    %CR%%BOLD%[!BANG!] May chu adb khong khoi dong duoc%C0%
echo    %CGY%  Da thu: Chuyen huong thu muc log -> Diet tien trinh bat lai -> Doi cong 5038, ca 3 buoc deu that bai%C0%
echo    %CGY%  Thu muc log: !ADBLOGDIR!%C0%
echo.
set "ADBPID="
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr /r /c:"127.0.0.1:5037 .*LISTENING"') do set "ADBPID=%%p"
if defined ADBPID (
    echo    %CGY%  Cong 5037 dang bi PID !ADBPID! chiem%C0%
    for /f "delims=" %%e in ('%PWSH% -NoProfile -Command "(Get-Process -Id !ADBPID! -ErrorAction SilentlyContinue).Path" 2^>nul') do echo             %%e
    echo    %CGY%  Tien trinh nay khong phai adb cua cong cu nay: tat phan mem tro ly dien thoai / gia lap roi mo lai cong cu%C0%
) else (
    echo    %CGY%  Khong co tien trinh nao dang lang nghe cong 5037%C0%
)
if exist "!ADBLOG!" (
    echo    %CGY%  adb.log da duoc tao -> tien trinh adb chay duoc, loi o cong hoac bat tay%C0%
) else (
    echo    %CY%  adb.log chua duoc tao -> adb.exe chua chay duoc: bi diet virus chan / bi chinh sach nhom cam / file bi hong%C0%
)
echo    %CGY%  Kiem tra theo thu tu sau:%C0%
echo    %CGY%    1^) Tat het cac phan mem tro ly dien thoai / gia lap / adb ban cu%C0%
echo    %CGY%    2^) Them bin\adb.exe vao danh sach trang cua phan mem diet virus%C0%
echo    %CGY%    3^) Quay ve menu chinh chon [15] -> [7] Sua loi -> Sua adb daemon roi thu lai%C0%
call :LOG "Tu phuc hoi adb that bai, da xuat chan doan"
exit /b 0

rem ---- Thu muc file tam: Khi khoi dong xoa sach, tien tay quet sach file ton dong cua ban cu trong bin\ ----
rem   Chi xoa cac ten file do cong cu tu sinh ra, file phat hanh (adb.exe / file anh / _alarm.vbs ...) giu nguyen.
rem   Tai sao goi o dau tien: _say.vbs dung cho giong noi cung dat file trong _tmp\, xoa xong moi tao de khong xoa nham file vua tao.

:TMP_CLEAN
if not exist "!TMPD!" md "!TMPD!" >nul 2>&1
rem Luu y: adb.log dang bi adb server giu nen khong xoa duoc; _adb_start.txt giu lai de chan doan
for %%f in ("!TMPD!\*.*") do (
    if /i not "%%~nxf"=="adb.log" if /i not "%%~nxf"=="_adb_start.txt" del /f /q "%%~f" >nul 2>&1
)
for %%f in (
"_fb.log" "_fb_*.log" "_dd.log" "_dd_*.log"
"_push.log" "_push_*.log" "_install.log" "_install_*.log"
"_efchk.bin" "_efchk_*.bin" "_r404_cmds.sh" "_r404_cmds_*.sh"
"_sayq.txt" "_sayq.tmp" "_sayalive.txt"
"_run_*.cmd"
"tpy4_out.txt" "pid_status.txt" "cmd_out.txt"
) do del /f /q "%~dp0bin\%%~f" >nul 2>&1
exit /b 0

rem ---- Don nhat ky cu: Moi loai chi giu lai T_LOG_KEEP file gan nhat ----
rem   Truoc day logs\ chi them khong xoa, chay lau co the len toi may tram MB; khi khoi dong tien tay don 1 lan la du

:LOG_CLEAN
if not exist "!LOGDIR!" exit /b 0
set /a LCN=0
for /f "delims=" %%f in ('dir /b /o-d "!LOGDIR!\k100pm_*.log" 2^>nul') do (
    set /a LCN+=1
    if !LCN! GTR !T_LOG_KEEP! del /f /q "!LOGDIR!\%%f" >nul 2>&1
)
set /a LCN=0
for /f "delims=" %%f in ('dir /b /o-d "!LOGDIR!\root404_*.log" 2^>nul') do (
    set /a LCN+=1
    if !LCN! GTR !T_LOG_KEEP! del /f /q "!LOGDIR!\%%f" >nul 2>&1
)
set /a LCN=0
for /f "delims=" %%f in ('dir /b /o-d "!LOGDIR!\p98260_*.log" 2^>nul') do (
    set /a LCN+=1
    if !LCN! GTR !T_LOG_KEEP! del /f /q "!LOGDIR!\%%f" >nul 2>&1
)
exit /b 0

rem ---- Ghi them 1 dong log: %1=van ban ----

:LOG
set "LT=%TIME:~0,8%"
set "LT=!LT: =0!"
>>"!LOG!" echo [!LT!] %~1
exit /b 0

rem ---- Ghi them dau ra lenh vao log: %1=file %2=tieu de ----

:LOGF
if exist "%~1" (
    >>"!LOG!" echo --- %~2 ---
    type "%~1" >>"!LOG!" 2>nul
)
exit /b 0

rem ====================================================
rem  Loi vao /selftest: chi xac minh moi truong adb + chon may + tim su, khong ghi gi ca
rem ====================================================

:SELFTEST
echo.
echo ================ Tu kiem tra cot loi (/selftest) ================
echo  Thu muc cong cu     %~dp0
echo  Thu muc log adb     !ADBLOGDIR!
echo  ANDROID_ADB_LOG_PATH !ANDROID_ADB_LOG_PATH!
echo  TEMP goc he thong   !ORIG_TEMP!
echo  Tham so adb         !ADBFLAGS!
echo  --------------------------------------------------
set "ST=" & set "SER="
call :PICK_DEV
echo  Thiet bi online     !SERCNT! may
if defined SER (
    echo  Dang chon           !SER!  ^(May thu !SERIDX!^)
    call :FIND_SU
    if defined HASSU (
        echo  su                  !SUPATH!  ^(Nguon !SUFROM!^)
    ) else (
        echo  su                  Khong tim thay su kha dung
    )
) else (
    echo  Dang chon           Khong
)
echo  --------------------------------------------------
%ADB% !ADBFLAGS! devices
echo =====================================================
endlocal & exit /b 0

rem ====================================================
rem  Loi vao module con ROOT / Voc may / Sua loi
rem   Phan cai dat nam rieng o bin\k100pm_root.bat / k100pm_play.bat / k100pm_diag.bat,
rem   truyen SER / SUPATH / ADBFLAGS / ADBLOGDIR qua bien moi truong, xong viec quay ve bin\.
rem ====================================================

:F_APK
cls
call :TTL "Cai dat/Cap nhat Trinh quan ly KSU"
call :LOG "==== [15-8] Cai dat/Cap nhat Trinh quan ly KSU ===="
call :DETECT
if not "!ST!"=="device" (
    echo    %CR%[!BANG!] Khong phat hien thiet bi da cap quyen, hay ket noi dien thoai va Cho phep Go loi USB truoc%C0%
    set "PMSG=Chua ket noi thiet bi" & goto PM
)
call :INSTALL_KSU_APK
set "PMSG=Hoan thanh nhiem vu" & goto PM

rem ---- Sua cap quyen shell KSU: Da cai KSU nhung su trong adb shell khong lay duoc root ----
rem   Day la thao tac duy nhat can giu lai tu ksu_graft.bat, gop thang vao day, khong tach script rieng

:F_ALLOWSHELL
cls
call :TTL "Sua cap quyen shell KSU"
call :LOG "==== [15-5] Sua cap quyen shell KSU ===="
call :DETECT
if not "!ST!"=="device" (
    echo    %CR%[!BANG!] Khong phat hien thiet bi da cap quyen%C0%
    set "PMSG=Chua ket noi thiet bi" & goto PM
)
if not defined HASSU (
    echo    %CR%[!BANG!] Tren thiet bi nay khong co su kha dung, hay chay [1] Root 1 cham truoc%C0%
    set "PMSG=Khong co root" & goto PM
)
echo ==================================================
echo    Sua cap quyen shell KSU
echo ==================================================
echo    Hien tuong: Da cai KernelSU nhung su trong adb shell khong lay duoc root
echo    Nguyen nhan: Tham so kernel allow_shell cua KSU chua bat
echo    su hien tai: !SUPATH! ^(Nguon !SUFROM!^)
echo --------------------------------------------------
echo    allow_shell hien tai:
%ADB% !ADBFLAGS! -s !SER! shell "cat /sys/module/kernelsu/parameters/allow_shell 2>/dev/null || echo Khong doc duoc"
echo.
%ADB% !ADBFLAGS! -s !SER! shell "!SUPATH! -c 'printf 1 | dd of=/sys/module/kernelsu/parameters/allow_shell'" >nul 2>&1
echo    Da ghi allow_shell=1, kiem tra lai lan nua:
%ADB% !ADBFLAGS! -s !SER! shell "!SUPATH! -c id"
echo.
echo    Van khong lay duoc root: Trinh quan ly KernelSU - Sieu nguoi dung - Loc - Hien ung dung he thong - Bat cho Shell
echo ==================================================
set "PMSG=Hoan thanh nhiem vu" & goto PM

:F_DRAGAPK
cls
call :TTL "Cai dat APK"
call :LOG "==== [15-9] Cai dat APK ===="
call :DETECT
if not "!ST!"=="device" (
    echo    %CR%[!BANG!] Khong phat hien thiet bi da cap quyen, hay ket noi dien thoai va Cho phep Go loi USB truoc%C0%
    set "PMSG=Chua ket noi thiet bi" & goto PM
)
if not exist "%~dp0bin\k100pm_apk.bat" (
    echo    %CR%[!BANG!] Thieu bin\k100pm_apk.bat, thu muc cong cu khong day du%C0%
    set "PMSG=Thieu module" & goto PM
)
rem Cai xong khong tam dung, quay thang ve menu chinh; SER / ADBFLAGS do script chinh truyen xuong, khong nhan dien lai thiet bi
set "K100_NOPAUSE=1"
call "%~dp0bin\k100pm_apk.bat"
set "K100_NOPAUSE="
cd /d "%~dp0bin" 2>nul
set "PMSG=Hoan thanh nhiem vu" & goto PM


rem ---- [15-10] Cai dat Module KSU: day hang loat vao /data/local/tmp + ksud module install ----

:F_DRAGMOD
cls
call :TTL "Cai dat Module KSU"
call :LOG "==== [15-10] Cai dat Module KSU ===="
call :DETECT
if not "!ST!"=="device" (
    echo    [x] Khong phat hien thiet bi da cap quyen, hay ket noi dien thoai va Cho phep Go loi USB truoc
    set "PMSG=Chua ket noi thiet bi" & goto PM
)
if not exist "%~dp0bin\k100pm_module.bat" (
    echo    [x] Thieu bin\k100pm_module.bat, thu muc cong cu khong day du
    set "PMSG=Thieu module" & goto PM
)
rem Cai xong khong tam dung, quay thang ve menu chinh; SER / ADBFLAGS do script chinh truyen xuong
set "K100_NOPAUSE=1"
call "%~dp0bin\k100pm_module.bat"
set "K100_NOPAUSE="
cd /d "%~dp0bin" 2>nul
set "PMSG=Hoan thanh nhiem vu" & goto PM

:P_SCREEN
set "PLAY_TASK=screen" & goto PLAY_SUB
:P_WIFI
set "PLAY_TASK=wifi" & goto PLAY_SUB
:P_SHOT
set "PLAY_TASK=shot" & goto PLAY_SUB
:P_OTA
set "PLAY_TASK=ota" & goto PLAY_SUB

:PLAY_SUB
cls
call :TTL "Voc may"
call :LOG "==== Voc may: !PLAY_TASK! ===="
call :DETECT
if not "!ST!"=="device" (
    echo    %CR%[!BANG!] Khong phat hien thiet bi da cap quyen, hay ket noi dien thoai va Cho phep Go loi USB truoc%C0%
    set "PMSG=Chua ket noi thiet bi" & goto PM
)
if not exist "%~dp0bin\k100pm_play.bat" (
    echo    %CR%[!BANG!] Thieu bin\k100pm_play.bat, thu muc cong cu khong day du%C0%
    set "PMSG=Thieu module" & goto PM
)
call "%~dp0bin\k100pm_play.bat" !PLAY_TASK! /nopause
cd /d "%~dp0bin" 2>nul
set "PMSG=Hoan thanh nhiem vu" & goto PM

:D_MENU
cls
call :TTL "Sua loi"
call :LOG "==== Sua loi: Mo menu sua loi ===="
if not exist "%~dp0bin\k100pm_diag.bat" (
    echo    %CR%[!BANG!] Thieu bin\k100pm_diag.bat, thu muc cong cu khong day du%C0%
    set "PMSG=Thieu module" & goto PM
)
call "%~dp0bin\k100pm_diag.bat"
cd /d "%~dp0bin" 2>nul
goto MENU_MORE

rem ---- [11] Ung ho tac gia: Mo hinh anh ma QR ung ho trong thu muc ----

:F14
cls
call :TTL "Giai phong va Thoat [14]"
call :LOG "==== [14] Giai phong va Thoat ===="
echo ==================================================
echo    [14] Giai phong va Thoat
echo ==================================================
echo    adb.exe / fastboot.exe trong thu muc nay se chay ngam,
echo    chi can chung van dang chay, toan bo thu muc se khong di chuyen hay xoa duoc.
echo    Dong cua so cung khong tac dung, adb server la tien trinh doc lap, khong thoat theo cua so.
echo --------------------------------------------------
echo.
echo    1) Cho adb tu thoat truoc ...
if exist "%~dp0bin\adb.exe" "%~dp0bin\adb.exe" kill-server >nul 2>&1
echo.
echo    2) Buoc ket thuc cac tien trinh con sot lai ...
set "F14N=0"
for /f "delims=" %%p in ('%PWSH% -NoProfile -Command "Get-Process adb,fastboot -ErrorAction SilentlyContinue ^| Where-Object { $_.Path -like '%~dp0bin*' } ^| ForEach-Object { $_.Id }" 2^>nul') do (
    taskkill /f /pid %%p >nul 2>&1
    set /a F14N+=1
)
if !F14N! GTR 0 (echo       [OK] Da ket thuc !F14N! tien trinh adb/fastboot cua thu muc nay) else (echo       Khong co tien trinh adb/fastboot nao cua thu muc nay dang chay)
cscript //nologo //B "!KILLVBS!" >nul 2>&1 && echo       [OK] Da don dep tien trinh giong noi ^(chi ket thuc cscript chay _say.vbs^)
echo.
echo    3) Kiem tra thu muc nay con bi chiem dung khong ...
call :NAP 2
set "F14LOCK="
if exist "%~dp0_tmp" (
    ren "%~dp0_tmp" "_tmp_free" >nul 2>&1
    if exist "%~dp0_tmp_free" (
        ren "%~dp0_tmp_free" "_tmp" >nul 2>&1
    ) else (
        set "F14LOCK=1"
    )
)
if not exist "%~dp0_tmp" if exist "%~dp0_tmp_free" ren "%~dp0_tmp_free" "_tmp" >nul 2>&1
echo.
if defined F14LOCK (
    echo    %CR%[!BANG!] Van dang bi chiem dung, chung to co tien trinh dang giu file ben trong%C0%
    echo    %CGY%      Nhan Ctrl+Shift+Esc mo Task Manager, ket thuc:%C0%
    echo    %CGY%        adb.exe / fastboot.exe / cscript.exe%C0%
    echo    %CGY%      Ngoai ra xac nhan khong co cua so cmd nao dang dung o thu muc nay%C0%
    echo    %CGY%      File Explorer cung khong duoc dang mo thu muc nay%C0%
) else (
    echo    %CG2%[OK] Thu muc nay da het bi chiem dung, co the di chuyen hoac xoa thu muc%C0%
)
echo.
echo    Sau khi dong cua so nay, ban co the di chuyen / xoa thu muc nay.
pause
goto END

:DONATE
cls
call :TTL "Ung ho tac gia"
call :LOG "==== [11] Ung ho tac gia ===="
echo ==================================================
echo    [11] Ung ho tac gia
echo ==================================================
echo    Cong cu nay hoan toan mien phi, khong co bat ky khoan thu phi nao.
echo    Neu cong cu giup ich cho ban, co the quet ma ung ho tac gia.
echo --------------------------------------------------
echo    %CY%Cuoc song khong de dang, hay can nhac khi ung ho%C0%
if not defined DONATESAID (
    set "DONATESAID=1"
    call :SAY "Cuoc song khong de dang, hay can nhac khi ung ho"
)
echo    Dang giai ma hinh anh tich hop tu file nay ...
call :QR_EXTRACT
if defined QROK (
    echo    Da giai ma: !QRTMP!
    start "" "!QRTMP!"
) else (
    if exist "!QRIMG!" (
        echo    Giai ma tich hop that bai, chuyen sang dung anh goc trong thu muc ...
        start "" "!QRIMG!"
    ) else (
        echo    %CY%[!BANG!] Giai ma that bai, cung khong tim thay anh goc%C0%
        echo    Duong dan mong doi: !QRIMG!
        start "" "%~dp0"
    )
)
echo.
echo    Viec ung ho la hoan toan tu nguyen, khong anh huong bat ky tinh nang nao.
echo ==================================================
pause
goto MENU

rem ---- Ma ung ho tich hop: Khoi phuc cac dong bat dau bang "##" o cuoi file nay thanh jpg ----

:QR_EXTRACT
set "QROK="
set "QRB64=!LOGDIR!\_qr.b64"
set "QRTMP=!LOGDIR!\_qr.jpg"
del /f /q "!QRB64!" "!QRTMP!" >nul 2>&1
for /f "usebackq delims=" %%a in (`findstr /b /c:"##" "%~f0"`) do (
    set "L=%%a"
    >>"!QRB64!" echo !L:##=!
)
if not exist "!QRB64!" exit /b 0
certutil -decode "!QRB64!" "!QRTMP!" >nul 2>&1
call :QRSIZE
del /f /q "!QRB64!" >nul 2>&1
exit /b 0

:QRSIZE
if not exist "!QRTMP!" exit /b 0
for %%s in ("!QRTMP!") do if %%~zs GTR 20000 set "QROK=1"
exit /b 0

rem ---- [9] Xem nhat ky chay lan nay ----

:FLOG
if not exist "!LOG!" (
    echo    %CR%%BOLD%[!BANG!]%C0% Chua co file nhat ky
    pause
    goto MENU
)
echo %CC%== Nhat ky: !LOG!%C0%
start "" notepad "!LOG!"
goto MENU

:END
call :QUIET_UNDO
call :LOG "==== Ket thuc phien lam viec ===="
if exist "!SAYVBS!" if not defined NOVOICE (
    >"!SAYQ!" echo QUIT
    >>"!SAYQ!" echo __QUIT__
)
echo.
rem Xoa cac file tam phat sinh trong lan chay nay (khong dung den log / ban sao luu)
for %%f in ("!TMPFB!" "!TMPDD!" "!TMPPUSH!" "!TMPINST!" "!TMPEF!" "!TMPCMD!") do if exist "%%~f" del /f /q "%%~f" >nul 2>&1
rem Hang doi giong noi phai doi VBS doc xong moi xoa duoc, o day chi thu xoa thu muc rong, khong xoa duoc thi de lan khoi dong sau
rd "!TMPD!" >nul 2>&1
echo   Nhat ky lan nay: !LOG!
endlocal
exit /b 0
##/9j/4QBkRXhpZgAATU0AKgAAAAgABQEAAAQAAAABAAAEvQEBAAQAAAABAAAEvYdpAAQAAAABAAAASgESAAMAAAABAAAAAAEyAAIA
##AAABAAAAAAAAAAAAAZIIAAQAAAABAAAAAAAAAAD/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQO
##DwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgo
##KCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wgARCAS9BL0DASIAAhEBAxEB/8QAHAABAAIDAQEBAAAAAAAAAAAA
##AAMFBAYHAggB/8QAGgEBAAMBAQEAAAAAAAAAAAAAAAECAwQFBv/aAAwDAQACEAMQAAAB6oAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABE1w2STWdkR6I0yIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiM
##SIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxI
##jEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEiMSIxIjEjz6GPBSo2f1Q3wCQI9d2byjXdjfoCQAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAMOj2jwinuwBIAjJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAEcgAAjkjJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5I
##yQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAACsLN87/Q5+goee71w8+lgKi30g0/s/wA8/QwAabo52oAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAKq14Wd0Y2SIZh8vfSUVoAVHzp9M/MR9SesXKHN+kUxyPuur7QAcl8dRkMgDDzOBnc8nnfRAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAACOSOQAARyRkgAAAAAAAAAAAAAAAAAAAAAAAAAACr5ydaABg53zP3M2UAADk/WK4zJfHsU1zws7Pm
##856MDWDZ2o7cAa7wLreAdIywGuGxuT9YAAAAAAAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAAAAAAAio9
##hB899oLwHMZukRkjx7Gm7lw87BYcu6iOBd94Sb7vPOOjjj3YRrOzA4b2/wCZTpnUdb2QAAAfPf0JRml9Q8+gAAAAAAAAAAAAAAAA
##AAAAAAAAAACOSOQAARyRkgAAAAAAAAAAAAAAAAAAAAAAAABrJc6ryPcDd9q4Zjmx6j37gJ9CSaTuw5p0sc86H5/T91baRo+8Vlkf
##vGuyxHOel+PYAB45P06ck9B58csgOvgfmL88n0ip6ovdX5JuJvO0cH9Hd3j2AAAAAAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAA
##AAAAAAAAAAAAAAAAAAAAA+d/of5pO63kvGjsvHd6rzA6LyPr5+fqpLZBOcqud7/QDiPXbHyegAQcp63qRt5AcL3zjn0QXWLlcuOY
##985P3sEBxjGru8Gd85fRXzed6tZuInbeK9M14/d/5N1kAAAAAAAAAAAAAAAAAAAAAAAAAjkjkAAEckZIAAAAAAAAAAAAAAAAAAAA
##AABR3lac/wCmcA2k658//QFMU+4/ONid84fSbIbTv/n0OWdTGt7IAwzL/fmz6KKjl/cPJ6hmpCg3r5g+nj9YOKXFNcj5y+jPz0Q/
##NfZ+YnVtreT00ndgB87/AERQGLtPzfaHeuEVW3G17r41I2nmnTtLN4AAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAA
##AAAAAAAAAAAAH54kAHilxLM/bQOfR79+GQ13YT9AB8/7pdcrPobk/WOSm17FzLqp8vfT/wAyfSpzyozPZ1jifY/mg+hbvBojavHH
##ezDl25fPpafRmvbEAAR0t8K2K3+fD9xNr62e5AAAAAAAAAAAAAAAAAAAAAAAAAjkjkAAEckZIAAAAAAAAAAAAAAAAAAAAABr+wci
##OsyVtkAAcu5j9P6aYm+/M21Hb2JlnGOvZIAAY+QEUojkDGyQi9ewxqjRJw63+cYiW7NPxD9i3WKLSpZp2Nx7azdhGw1M2xR3g8+g
##ANZNmoOQa+fSeXq+0AAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAAAAAAcZ6RYZh6NSNtV1iYHGO7fh81dq
##puSH1A5V1UAAAH4fsGpY2nNc0GqVUu42Xz70zPbP5NvfMZwzsbF/Ey/scyffpIy87Rre0TXrwp36Pxj6ViKPawAazs3PDddD2+7O
##Y9EygAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAAAAAA1I21zLeC1AA0DfxTXIHKbw3qluRzvon6Px+oHiJG
##QhmSp7jUr5aBm52q78NjBPS03hyPWJTbZtUmw4oPyNPfqP8AZrkZ911uHDLz1iTn2kV6zz6D5/7gcY6/ZygAAA5sdJQTgAAAAAAA
##AAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAAANW2kcP3HfxSaX0anNhwZ/mc+n3zr9En6CP16HKNK+iNGLfZqS7Dx+CG
##T1CPI8+hzvodDbPmnndZ+bs0ap3qn6OXUP3ctDtH5F5jiPUSOLe8jDzDofWeH9xTyyj2vVZz7ZyDsPNo15X9G4V6QzPw/VHak7S6
##o6Tg53g5N1zWdmHPugiKUAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAAAAQTiivQcR7dEUmwB+R6Pxk+o
##/wA0TfCL8mQi9ex4/JNGM/8ANbsc9rb1JhY73VLgZFqc4ydow+jl5t+efE1eRLMw8stPob5l+kE6NQX+Gp1N4+dV/oeb5n+lj1xf
##tER8z9y2j2YsWeAAAAAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAA1rm/WtDMLPrME3Gz5VAfQyCcOY5x0
##ABHys6xUaJnG+ZFPcAA/CP533vlET1/K0fuNNK/k+brl893v1ry9vLNeldnBiVXVarbzOfrapx9JlYuREw/R/wA498TU/ttXK71R
##3miLblk80rzrbi+Ad3fO+IfSUHzPjn0rY/LndTcMLNqjQq3zmmL2PQt9AAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAA
##AAAAAAAAAAAAAj/fYA8cr6uOLYPdxp+4AAocugw6Kye8vjHoNd1Dr8us6LW5vN6uxSZnPKtOuKTae3x8j9x49vOlryvRq/m9pcPT
##8dh5D02mm+6vuGoo3riHcS3D8/sI5VYdFGk520CmzM0ePYAAAAAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAA
##AAa9Vm6gfn787n0RW5XNTpc+qbWV+t7DqhvwOD693rya90KGYYU1VlriWH5QUtg0lbD6Pgflfk59OrrUUEHD6uZxPYtT357a1x6z
##q8iwh/PUz5hkgXRfviNJLGs8Vn6A0/Sdwptv/wA3fSlRn08Fzus1xou5R2xuINfv+K9hMoABg8ZO6ORddAAAAAAAAAAAAAAAAAAA
##AAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAqK/ZwA8ewAAQ6sbe5HqB3vU+LXx2fYNX2cq8b1icXbech65xPs8/xH+ZfZ5mHuWr7P
##x+tZ6lNqmPfjSY+f1eTPl4lntxZFVsldbjw467xn3eUHWsu3nef1jAz15rsu+TTjn856Nxaduh7J8zeT6ecL3A6IgnAAAI9C6COd
##9EAAAAAAAAAAAAAAAAAAAAACOSOQAARyRkgAAAAAAAAAAAAAAAAAAAAAABWFhrvB/wBOv77xXtJwak+kvZxfb95GDnNFN6/NO3Ir
##uf8AUedVaRr11+XzhvJsPXzcHziyc3tSVmTiXpJYQN+LKssK004pNU3DQs7QSbdvvL7X7sFdHltl2VPiK39VqHvTj6m88R017dr9
##3Ocu1fvI16p3emKjcKq1DX+fnYAAAAAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAA0Te6U4R0PYtmJvz9FL
##cegAUlkYPL9hozdLXKzyqtQfn6AHI+ucsnDQYvMC9n4yKzTGz9POmVpearOxjstN/Ob0euOc0fP6XRdd1j915eja9b4PR4EO46bu
##Do6jp+4MvT8+gobfiOsn02qrUA8YNiHn0Pm207TQG15Pj2AAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAAA
##AAaxfFJynbIzmPd73MBATtH3gAAAg4f0PjunNh+/H7Gm10t9VbcP7j5OPOmRieq7HXxFLLl0YbNxpeD8W3LJqth18LXtx0ndHX1Q
##ZekU9ebRQ3w8ewHJTrTWtlAAAAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAARS8DOhblwHu5oG724APPM
##Db+J1nUTUO/fnoAAH4cn5923Avhxj97L5rpz7C61HphySfpmRF+VVvbbnLTge+dNo668wr+pSa8nH6bvGDGvM9w2W1t5/Fd5vr90
##2op16pwr6grTV96ws0AV9gI5A1r3Q8hPp5pu5AAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAAAAMfIAAAHG
##9V75mFHsQAAHjih25U2xFq9/yo7HTXPHDo95yLrBpu6/Lf0sV83P4Trmm7f8xn1HX4+GR7Ry/qAABzLN3sS1lTT+f1WmFB64eiTK
##mr7xsVxz+w6cdxRyejyIJ0vPoAAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAAAFCWMPzv0k6kamXGqcs3
##U2jceK1J9CMfIBrhp2j1P0CXkqtLJh5g59v1eYVvkj5e+nI8k5lru4aId65j04VlmAABpWuHWNcvNG4ej8Hl9q3qL3fOealvuvn1
##F68+b2WW38+2/wBHksh6PKAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAAAAAAACvsBp24g+dPor5pO9WWVyA
##69yPd6wrul8g6+QfO+3a8bj1Hz6Hz337g5v+/wCPkHP9Ezbg6sUZeNI3cgrrgAAIJ9ONjzuYdPPMcwpNZvqHxu/1bw2VogsKDCmF
##pV5+Ol9rsmX0ZUd1S2XPrt49zzgAAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAAAAAcD75VGubx87yH0D
##wyk3I2TeMevOJ9vuAITHzvn76BAPnvr+yfo5h0/UznvbtK3UaVunJTrX759BrOgHZQRxapQHUwa/r24af5HdZ5GPkTFJc037zbbF
##rz8tWzmsNe6M8a0q9kxvej2/PAAAAAAAAAAAAAAAAAAAAAAAjkjkAAEckZIAAAAAAAAAAAAAAAAAAAAAAAAAD8qbcYOc0E0mw0n6
##NM0AAAAA8noCrtPnA+jv3WdmPyDI5SdWa3sgAA0vdMTn11LZdWi83r2xqa9dsamLapfvPrJu+DZ+pxB14gAAAAAAAAAAAAAAAAAA
##AAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAAAAAAABg/N/0hpBY7oArTLn+YfpgmAAA4H3z5pO1bZq+0D58+g+Gm773zTpY452PS
##DWuufO/0QAeHNaE7WDG1nb2GnPm8YfD06m2vKNW2bPdnOHTkAAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAA
##AAAAAAAAAAADknW/nMvO4a7sQBq2ZX5psAPPy/8AS/zIfR1xj5A472LlpB1ni3aRhZo+W/pjROgE4Kr5y+ouKnVrTnfRAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAACOSOQAARyRkgAAAAAAAAAAAAAAAAAAAAAAAAAAAAH5+gB59YJW7BxvsgBS/PHd+LH0j6BzvommHOe8/
##Ov0UAY9ZHpZ1MD8/QAAAAAAAAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAFXpvRgAwM
##8c06WAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABHJHIAAI5IyQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEckcgAAjkjJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAARyRyAACOSMkAAAAAAAAAAVetm8Oe9CI5NEuS2zNB2IvPGlZ5tIHnQLw2VyC7OiOdxnSAYeZyzqYaprp01z
##KE6mVZaOUZJ05yLPOnOXbGbcVhZtD2QuAAHjRjfGh7CWcvNehmUAcrOqPPMzpzmmKdVcr3wuPz94wdZzuI9ANqxuV4h2xoW2lhHJ
##RF7jaNlm5+qXSTqP7V2gY8ZmYbnB1L9qskzGHlHrFyuYHT3nDJcnlHRixYmWAMelp8u7b8vTZInbsbX8aY2jK0+c2k5Zrw9Tc728
##tQAAAAAAAAARyRyAACOSMkAAAAAAAAABz71v41SxuqA0fzsGSa9Hso0Gz2upN/0/bxpO3alcnM9xoLolo7fwdH0Hfq44xfXlcdFy
##vGCa1HW9MFFe0RUbpxe7Iep8H2s33TK2yOgch7CKHmfauPnWpoZgD8prnkhuVawjX7nZNbIsiy2MuNdytTNi1Ho/ODpvNOl80Nj9
##efRPrHQOYGBvOBhEVRsHstbzVrUk0HqWtFKw7owWdqZH2nX9jNXp+hc/POqbbqZsk0cx53bJkOe6X3bmBcY+waka7t2n3pse4cy6
##IZIOZ5WFg+d9bbYeH4r0ZtjRe0X2DXZFs+rc66M9H4/nPRgAAAAAAAAAAjkjkAAEckZIAAAAAAAAAAADQrGu2k17P1jbTXdjr7Av
##6e40M0frGkbIU72MbzixnUtbucU/dJhzSet6zWHItgsd/KvGvdfKvdOMXRD1Pg+1m+6ZWWZ0MHPbfB3kAAVNtWHFe88G7GXXHej8
##eO8+8fIIue9H0E2nRN35Ady5vPXG2+tF6GS6v0Pn5nVvgYm6alkmFt2r9JFPcctPxfVphraE3nK0PfBqm1jm++873MzuTWm6F9+h
##q3MenaqbbeV3PjqXM7PUTsmbzroh+g1DnfcuS8f0ddPXZ/J70kGRgzXxveq9e6PIkHd8uAAAAAAAAAABHJHIAAI5IyQAAAAAAAAA
##AAoDIxtFyipvt/5GdT1ygwDplvjZJy/p3MeoHJt/t9VJYNN6EX3565aYHnolmfkODpBc7/qe2DSt148b9sfn0cs6ny/eDI0yj283
##Dz6/DRt61LbQAByXpFMXuhdK5EOk+Lg5X1TWdcOk8n3auMba6XVjqPM4/wAOmz8tuDetH2zQDedJwtlKXeMfUifoHKuhllzbcdFO
##mcZvt7NN2C41An3XlXSTMaNq5v8Ax7oW+HK+r6/pB1lynpJm8wtqc6jy7qP4Vug52snZvf5+gDGyUTxfC7PyDg+t8+4euxebPPQ+
##QCagAAAAAAAAAARyRyAACOSMkAAAAAAAAAAAgnHn0AAAEcgAAAAAAIZgAAAAAAAA8ewAAAAAB5hyAAB58yD8/QAAAhmAACCX0AAA
##AAAFdYotUW4BNQAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAjkjkAAEckZIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACOSOQAARyR
##kgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAjkjkAAEckZIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACOSOQAARyRkgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAI5I5AABHJGSAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAjkjkANSnxXznoWMtS1pfT601rtcmoeta7c1WfWuxqGbStwrZtaZiCXSPQtAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAB4hpOSwYc7WilhytsDWYc7bVFq/5lbYoaNlazjwGV8iD8ZWCsgAAAAAASS4y8Z0tY0rcy0LSuxy6u0r
##tkmn/t429qkuldma7Let6ppNItVfJeuYx5LxI/P20BIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAeYekMdZymDHnayVMdJul
##BHS2xtXjzna49V/KW2aLXmdryKoZzYxYbO08XlnYKyAAAAAAAAAAAAAAAAAAAAAAAAB++vCYn94q0Z3uuXi19068XclAtGxe9aXj
##aPWqrRtvvT1o3BqPq0bY1b1aNna16tGxte9TF+ovVl2pf2YuVR+ytlV+zForP2Vkrv0sFeLBX/ss9gfhYK9CwVwsVb+Qs1X5LZUf
##kTcKb8hdKPzWb5r/AOROwtb81bM1fzE7U1LzWdu8amrO0+dYVnZI9fUm98Uqs2/irUmw8YSs5McSlvXkrIQAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAJ5NK4gzsLTStWtvzStUtcas4YxuLG9a57mTjM3CBZTF
##aucC8Yq6xpiue/GGhZ4mlMdl5UqomytCsfzates/cxUs3CyuFJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAyZcfN6sosj8seilL6nqubSfMr8wssHMr+rKTOrcmJrYTzt8qzrvPXlaRePzen7NS2mdqu9oLjO2XB4i6ssr8gkK3Ngg5NbP
##9/fzryfn7JLHqpYfP3uaq+revL8r7eu59LGot6gDm0AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAXOK
##68osvDlJayx/IYFlg31ohxWPeMjG/c2s044tszPwPPZlb0NnUwt/ypt7xU2lVY42yJKmz6c45Ka3pNV4OLe6/PEXo8+R6xPcK6xr
##/HHtceEnbjiySqzk6/d0echx7AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAZcUK9b2sxWtWVisbzTYa
##0XcVS2rbeqdAObTJsaVvS9oiFt+VS0LWq9UtbQVy9bSalSmnw/zK1zj1zSuZmU6JsK8zm1jrmtVnWM7XtEWgMbgAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
##AAAAAAAAAAAAAAAAAf/EADcQAAEEAQIFAgMIAgMAAgMAAAQBAgMFAAYSEBEUIDETUBUhcBYiIzAyNDVAM2AkJTZBoCZDgP/aAAgB
##AQABBQL/APjN0jGYx7X/AEPWaNFRUcnbK7ZGvzxqq1Wrzbm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2
##rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2
##rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2
##rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1c2rm1cROXAt+1mDP2
##ydsjd7HNVqxsV7kTkn0MKj3swWNXP7lRFxERPoerWr9IG+fog3z3N8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Qb57m+fog3z3N
##8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Qb57m+fog3z3N8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Qb57m+fog3z3N8/6JeG
##OCrqC7KkseNuUodfTXhbrH/RW+e5vn3+0kdFX1liRAenzThqVu6lq3bLHjrB22o063fc8dUmPErtJlTraf6A3z3N8+9y2IkU3GZi
##SRTRrDOAquC4W7N9ZAu2Zvzbw1s7/iaRZuuOOt1d6uiYOc/EkqEVo88REfvbfPc3z73YUp7rEVixjcZa8SWbiU3cN4eI7eNwta+O
##xHpqaKtXiSNCS2CCIdnHUx3WWGi4nsC97b57m+ffFLHbL+RPpaRxcTEji4WFkMBgZURkPffG9FXDxOJJEgaMN723z3N8+7WhKiAU
##l8VPYdh7ZIjtPnddX95Jowqse2RnDV71db6J/ZcLy1Ssiobj4n2awEnIi0nVyRzcbyyStFor0oix93b57m+fdpY2yxhU4Yc3Zqyr
##kmfo8ScdvG1voQCQC4zRuGqd3xrR8m+q4akqSpLLTwTga7hq+f1bTREP3PyNQkyEWmkK1Wp7u3z3N8+7r4JtTkOpz22AfF72sRjm
##vThrCBY7TRJH3OGrm8rnRLv+H2vXa0yX1ytOwdPU/kEVIRE7Wo1vu7fPc3z7oUXAKx+pgEUbUAE7mqjk1bV7Vo7F1eZG9sjOGs4Z
##5GaOhnjG4X1X8Sg09TPrn8NaQqh2iWOQfte3cxulZOqaiNbjnI1I5GSJx5pxLMHEa7U4CKLfAEORUVPdG+e5vn3O8tWVsCIVaFxa
##UIVp2nSxmUlxLXyp6ZQ91Wvry9I+r8K4q5Goi804TniwSIvNMkjZIjGtY3tJKgFSGVkzOGsjubtEo/qeBZDBRz7CcsqndI6sv7ZK
##6GKIqzKj0oQrbDT5YjKK6kBkY5Hs9zb57m+fc7wlxlpR17AA5JY48ReaavrmQSaLJV4z2NeiJyTjrRJ1fo9JkA4XVSa+0rYnQA9k
##8npQianIebw1QT1FrotHJW4VO0YcmVxJNAEgVdw1TZ9WRpqs64r5NbZzuOs6gCMASSWOPPKasrmikaOKWYH3Nvnub59yXxH8rFPG
##roCHWOmo5oqrWKp8J0R+64GWIoawysnixU59qORe1yI5sGngoSsnkSKGZ6yzU0HTVmazN5N0wF1djwIar4Iqc2QkAVgYsv8AjB+V
##nmqRyVtaFksdVrRU+HaH/wAnubfPc3z7fcn/AA4MHVW6SKVk0eajDUSz07asNGxVRE1RaNOn0eIsIXDU1SWUdp8OQKu48+F+ky1O
##lEI+K5NI2GILUg5JfZcsfJV1QUhR6fJJ5GwwnEKUXpoLo67uuxXA2dDaRnjY5yMbqSzQ8nSYajV2ESpDAHqh8pnuDfPc3z7fYhxn
##C2tORXu0Us3r5a18VgMaCVWERahsI2l2ppmUNC8h7URqdxivaIMcRAWNM2eDERE4Xbd1SIu0lPBhUIcNfYjHpwREThq31PhOngFN
##sMcqNa3UgTiey4rY7EckUusIj1DYsaXZGG5QUDpHqrWNXUQCTua2WMXTYo5fuDfPc3z7gqIqMY1icHsa9rqgBywV4kC5q4sgaDSB
##hBDO7UYXR2OjDd0WaptCoDtM2DzwzW7g2/J8C7oNbv8Aw9FIvxDLq7KWwpSXl1uL80YxrOGrbTklMC841E5J2SRska6nAcsAAo+W
##NhABFb3M9g6rrZ7CWJuyP3Fvnub590tLsevlrzxzo+E0Mc7IIIoGz3QMBCLzTs1SD1Vfp71vi2a2H/E0Q2T1ZU5xuY71gUcget93
##raJidvJcrB0Y+acGBBg9TTzj1mlCyX2eXZ3QAfiET0dc2vE/Iv2TrbU2nHTZDEyGP3Jvnub59tMuAxJo3tkZ26pqJpph55RZabUM
##RXYfp01540foj9scMUS5JGyRsbGxtzp4fUySNkqMY1jcaPE1+KiKkUMcXCzBjsBaihhAm/JVqL3GW4QjhSYiofbW+e5vn225oTJ7
##GtHUUHuuKKE7DRJgpqbUEomCkxFRf0beeUeOS8Ibi6hKz4/YZ8cs8S6ssS5sM+NH58ZOyltZCZuNneiguqbKKyh7re5grssb0wzB
##4JiZNOgyAAe2t89zfPuGpbEuO0op5CazsMEhMiuKGYHADpwZae7gPT8uSRGYTYOiSHU8KuENgLbl+/aGrI0VVTFcmb0zfiOXOa4n
##PNPN/wC14asMmFCghlKm09WLWjdlndDV8oRUZg+oaOc0yv0s1uDjxDt9ub57m+fcJwxyHNajW5a3kNfOAXGaLwX5pc6cZPksco02
##nr575PyFy2tumVskjorYlXxNG5hQzyROqrhJc1ZMqY7eubc24iYiJicEzT38nwIHiJjFDHFTtvqKU4umC+Hg+4t89zfPud5QuPKq
##Avh4XZZVo9hHXaaQYzOffZTJFBGLI8uzI9NpzEZAJ+KLg0vpPsZVlVV7ExMaLO5voSdLpr79n3ajmJS3p3SvrPdG+e5vn2u8uErM
##H1XGq19gOfH+RrOWdsukJJn16qiYnz7V4IvG0lRJBZfVQlfVkNd+LGqslKVkmSJtVJFRvZzzTECzWBDd0A6b9P6YdyteG5EXLucr
##4rXq9wLo2PX8gzU6QlwSJND7W3z3N8+13dQyzSfTJseaXq5wVuTFBr9P3pBZ2dWPv7Hsa9GojU1r63qAWpYS0Vp8Th4v8dl1Gs0d
##evJsI0jZDI3NjEYrYuTlxq82b/luxXrm9cRV5y+NFP8Ax1yub9zTf825eTbLU8r8dPPNLX+p0LomOd3HT9MJVaiKmsOBemYpy4o0
##ii9rb57m+fbiYIyYa+nEAkIRzoCIZYJa2yKGnT5p2SMbI0/TI07qmuirh83ZzzlnJOK+LVGrXDQxJC6FMnG3NfEs6yxMGC5/Ny81
##xeMn6NISbbbBm+nqCg+WoMJ0tHIUBVCBJwVURJ7YGFYJo549UnTBB6TsiS5MkY2RgdGEKR7e3z3N8+4ywxytjqAY5eGqpyW2tA+V
##9ViqiIyRj+C/PNubc25tzbi4ZYObNDNK6JF5cGxI6KyXp4DJpJ5ED2V/b/8AqoZPSt3uRrSl2akqk26o4JLGruGsJJ/iEAs866aD
##lCryR4iYxA4BG+5N89zfPur42P46wZO8BkkkS6SKIJG7tQWiRILXejHXWHUZ6b1wuVBYXXKPZs3wzVrfWsyIH13az9AjthX+WTUC
##/wDYxx+nrB/yYbYmTyAsnkKb+nJImSY1qNT3Vvnub59qvrFa0RuqTUxmrJcZqyLGaoCXB78CZ35M9aHPkEMY8fbK9scZxzprStsO
##tgEqkfazzMDiPOlKeAMmEbohnWhSpIqveQK6OHsi8eHVbt4WqWcgpE56lyapCmmhgihTt5omOmibjjxG41yObhhLBBpNWJzfqslc
##D1OSpPtbfPc3z7VYhRHjyaSZjtJz4/S5qZJp+xZjKWwdIOxY4M1nMRHmjpZ5BOEjkYyTVjvVZq1MbqsbKywhsYuxflmriXPgzTUB
##E5MbEjZqMjfY88q4uQjmtc2b7kw7PVmVE2k18EuEAzQ8Ycf+rTUnqVGpY99PB98nJtThxvdqyHH6tkx2qi1x+pLB2PurB2OsjHY6
##eV2fNcbG92aWgngrMtBEOC+ypXOPSb8C0yNBL7W3z3N8+5PY16NajE4Paj2EaUXe7SpaY/Tdg1NNVsleN2WE+SjoQg2nROQ48Q0d
##rbMGa97yChQtojVejSJmslPfvJr27Ykk54rvlvySGKZZ41ili/VJ+rSL/wDrLLlIBSO9UVybmkacNQhmmDlxulJ8ZpLGaUGTGaZA
##bjKCubjKsJmNEHbiManuTfPc3z78VPtxY1kWGJzcVUa2yspHrz+6LV+qCHO+RIGpE2/iIgkhZ6r0+eeFcuOeiK53yekbl5bZZc0Z
##Ltg9L8PTCfge+N89zfPt/NOeGHDB5DKyePDymBC1N/EeTwtLk15jjSXZo2WaQThPJtRUxjUijktZckMmlbK7JlV8rWNhiHgiibP+
##DDYGKYSHFtb4yKXe96qsq5z4J5k2vbVyMDkHnYRDRfh2b+eycspCG2Zrcbe2LcZqWwblFfvOK4T3IMJCLzT3Jvnub59qu7JK0Wgu
##lsn8bFxfxQfd0+qqwokvTQcoVflkI04Ol0/0JfAqnCJkbS17ciiZCzJX7EXIWblvS0aiuzdjl+/QQevbEObLNIX96/sepUeNqy+M
##mm35DHsbzT1POLnPExfDEVMDMnEWjf6p+T1oc7n6frnK7S4K4/SY+VFDFXzcD9PmvPFj9EbsOn6YRdSn7wdUTLN7W3z3N8+1WgEV
##iPT08VYvHY1V/IJNHGwnU4ceU1myzgyR258i8mxJyjuX77nhy/42nIvSYWRhpW1jnZDzV88m7B4kbm3Jm7ZWfNrkyZ2RSoqRMfLi
##Cy4o8qLp7mywVeSLqqFJxb0CfGuRyflSMbIybSwj1E0vDER7W3z3N8+6SyxxNJ1CBDhWq5Fwm3OIz70jhKU4nKCsWtGXw5dufuJJ
##HpGw+VnXNe1ca35WP3IxpeQ5c21j/mrl5ua3kyNNuQ/qYzDmo1VJ2L1XzRjpsoqVA0Ke1GwQo3PRR6Ngj9VU5ofpopkpAk46wkzQ
##KLqQ6HBtVDvyCZk8XurfPc3z7g5zWoVeADrDqcWSfNUeutsNXlk4NpYp+C6ZCiwcQcdOC/NJBWvy5Nnqpm2xMqPd6jxG83c/uzP9
##WbqnMSRzn5M/IGcsTltRirke2PFI+RcrnyLkMb5pKSraBDLLyyOJX5+HHiy4w3dZcHNRyE0oJGFaUbkunbBjqER4VdqW2lrk03aS
##WMHubfPc3z7fZzPgAIKnIcOLOQtfpsp8qfJHMa7t1PaygM0zYynjcNWhvnY2tNfGlYamBgzpHKx47efJ3y5vdzRjcTliYzImpj9u
##x3NzwaGabAwxAMdM5cTFkdyWeCBDrNZMqU5XTl2tfqQ3rIJPVh7LKuHsGV4EAEWXxEgtZpmzLmsvcG+e5vn2vU1tLX5PZmT5oyee
##TgqIqNqgWva1Gp2WNiOAw7U5Ej9N2EtgJZVo9gyuAgr4uHLs1In/AGsn6+eJCvTsbuzlkHpunjbukJa1oJROzKQiCNvVq7HExRtn
##vIW5NckyrVyOlSwT5M/TWfy2P06A6ZqI1uE24Q00M0c7Ox7GvYMCMM7HfpJMK6oW/PgUaX1x/a2+e5vn2uyrR7BsGn6+HIomRN7j
##LUMRw08ZMWqask2Wu0vK9QhIQ4fyNSqimKvNU8yTKTjd/qpn/wAtVyqsqMa9250MqxSz2TnY97nrieaNfxLFPuxf46f5n9l/VlQm
##ClziPq53FV/eVXClZ9mq/exqMb7W3z3N8+5WtwPXZYX5ZeQwykyacClBr/ypnpHHaE+vJnhERRouXJ/LnnNeaYQ/5L3Uq/8AIsW/
##MVecFH+87ZqcGaRjUY33Vvnub59wsLsUGcadhMOoqUkw2u0smDCwit4TSsgjbqYN0/fqcj0xCHfPPOOdvETFx67Ue1VZi5Ezniw4
##5it41S8prJPxBP8AFQfvOFnYQ10NbeCHP7dUWRcFhp0mUus9xb57m+fbZZGRMn1MFHKPKyeG8oJyz6kTogOy1th65tnZkWElLTzn
##SInJO7UkvqGFJ+NnPlgaq8aR2xz5W41OazfOPIBZiXB08I0FhOyeflkkLduVy8pLJPvjZp35m8NQ1rrEWaKUabSZ0xYvYUEOUscb
##YmZa3EFc6uuBDvb2+e5vn23U007rWupizsAHQQTsc5GtudScs/EImpdN7ca1GN7yqEcl32WCz7LBZ9lQsh06LDkumhJc+yoWM00I
##1G6eERfhou70G4bSwmYmnBUz7PC4unhVT7KhZFpsSNZqmCXGacEY4ICAPsMBHMQQWESPv1JTSnSTwTCy6Ulmlq/bW+e5vn22SCKR
##U+XdrAybraysIsJKqpHr2fkyvbFHX3wppGWljFXQ1dnBYsxdShIQ1Uc21tYK3KyxgsY5HtjZDqQOQjDi4goKu6HsJu3WU5EWaPnn
##mEycyOPJDZXYs0i4kr0xhkzchPY7E+fZLDHLjWo1PbW+e5vn3QoEYpYomQs7nuRjbHURUhVSQ4qvw6HqA63TpbDs1rPuL0REvryr
##yif831zdoGt2/i6Id/yiI0lglYsU1RP1NbfV62AWnaQkQ/tkjZK1rWRMLMV68ERXKgMvKSN0bsGJdCsb0kb7i3z3N8+4FFQisCPH
##NTgaeMEjtUhoo+pAZXRvbIzs1daZTAPsDIo2xR9l/RyHlUlclcISiqPHG55ETdkWt2/gaOfytct9OSEG1ovRBfkWM/NeNYnOcop8
##U57UkG4BT+lJ7i3z3N8+33Z/w8EwuYyXR4E8UmX9s2uhhhKtCo9JyK03TJUDKe1mrZx5mEQ8L2xSvD++RPR1za8PDThwmikxFRY9
##yMaKeMU7gg8KSZrONXVulOfxn8jVk08Ndo4kiQid/pxKvNeNUn3zl5k8twCtVOIEvqQe4N89zfPt54kRo4GngxZOFyQ420pgGABz
##kwj41yObrEBsTtFEq6DJ5WwxW577AzSVXtThqE3rbHRkLmV+ayI9MDSrXLc9k8TJ4gq0UJ3bNNHBGKXAWmOaj2xRRxJaO/DxrVcq
##V8nJtcvN74xInLucKZ6TYp4icLi9KbKt3KX3Bvnub59yXwz7tinjVYJUthpweYar1iqJVaI/c5qy09WSgrVsC2tRrcmar4Y6I5xQ
##8TYIc1iR6lloiD55cWDa4WivPiM35GqA5jANJ15I0/G1/Vld+5PnfE9S5lxVVVaiuV0TYWgfubX9eV37r3Bvnub59z1MGollpy3Y
##XBj3NY3Utoh5GkQ1HBeiqx1Qc4qqBYAJwaWO6bjfQTJb6eEUOszXDvwtGs52vBdSBoSnzTtke2NkBERCcLVOFd+5tP8ALg3ozMkW
##MNrnK51cnMi0X8bK1OZPuDfPc3z7nZAxHj2FYVXSxXlhE0k8w1aLTz3vIniFgAtBTncZkV0Q1Wd8QTjyTjqGqWyh07TureC/NHaX
##mUtqbW5qOWaGq0mWU+y4arGnJr9IBkwT8D494+V37m0/y8FVVVE54DD6MZD/AFJsq2cm+4N89zfPuioio+tDesAg8HDU9n1pWjRX
##uM/PIPFHkReaYqIqRQRQ/kFw+jKNJ6UqzDSZuEzcJm4TPXGjwoxZUyNiyPiYkbPcG+e5vn3fVVn00AIrzCghmCDflqqJ2XW74rpq
##RZabhqO4KGsKA9TwO4mFJo5GOjf3InNQhvRb7i3z3N8+7HEIKIVPIURpms6IbissaP8AyNTEumttLyyS1HDUrNlzo1+6q4a1g2l6
##Jn5TcXuaxrHte3hPCyZs4kkfbCPJLgwzYfc2+e5vn3Y0ZpYtbplg5PGxKaGH6kkxMPP0e+zf6ljplu2l4awbyt9EO/43DV8Hq1en
##yOmtuOtvU9HSJ3oGdkkEb8UCHOgixg0TPdW+e5vn3vWZu6TSQXUH8bq4ZWZUWTLKDg75NnXdPTt2VfDWzORmh3ficDoUnD+ccocv
##rCcLQRDQfvQT1hSGA+9t89zfPvdrDP8AFKEHoa/jeUyWeUtY2tH4GO2iJ83jt2wcNcN+7ot3Kx4m6YbOWPE2CHjqyvWEzRbJWh+9
##t89zfPvfJOx7kY0W4CJn43TtlUMm4hv6eGtWcwdJv23PGeZkEQNoKa/j599b57m+ffz4VIDqqEyKx46nfspahnqWfHVzN1PQP2W/
##G9DedXacpihT/wDQG+e5vn/RLMRDgqbTrgzeJ4zTBKvTbhTf9Fb57m+fog3z3N8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Qb57
##m+fog3z3N8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Qb57m+fog3z3N8/RBvnub5+iDfPc3z/Yc9rOEpMMUnBjmvbxa5Ht7uqg9
##f+zPPFA1jmvb+Z1cHU4r2o6YqCB/F72xswieIdkb2ysc5GtRUVOwgmAfEXmnYhMLpuE08MPfJPFFkZMMq8JZ4osjIil/tN89zfP9
##SzKQILTz3srtOyzHG5qkJ0sNEf14eqwt8FKZ1wGp7H0B9OhODB4aktNqUYTgQK4m3sF6a+zpr7KE0yW14V/42rMuTyg5Pjdlnxuy
##xmoi/Xy0meOBBa3BDOuvckurWObrr3HWF2xunT5j4cNOHCYupxeYFiMcnY92xn2nFz7Ti5V2Udi3V8qvmFiSAbiw4qrt2qjmlagJ
##klrwrR5bdSkuxdSFIlSU40FfkkVpG28dZxrfA3sBhVmfG7UFvaRmmfacbACmmC5cBNPE04fKkmrVT4ZSKnwq1KKsza4doYmSTRRr
##1Q+dUPmsJY5MGKH6fqh86ofGuRzcC/8AXOVGt6wbNXzRyvYYNsYTA93G2NWBIAYskDFVATXQy2BzvVhCHTJq8dUqjXOkzUk862uq
##p3jwVTHsrv6jfPc3z/U1a2eVtjHNHpzTMDoKy5IeJWw2NwTEM63FZIReSMgluYGdJadWTbWwuQOV8OoLZRMoanp8GLhLhoUPV+2/
##zbf5pvf8dyyMtYjKuY1pRFxbDoK9ZBcvLlBsoahYVy9/iNJfxeXf/pcsf2Gjf20jtrAQZreySnA2Wwq09jBJ6sPFU5owOvkW2EEg
##rdIM2V6QSXlt9mJcl04+KPRrHbsu69DxKGAgav0v/Kyfo0X+rVH8Ppj+Gvp2RA1B9aCG84ddR/GQZsqCa+ty8OGJO+O1uAmQGRah
##/hqqliMB+z4efZ8PPs+Hn2fDy8rGV2Qf4bSlZYEfZeHPsvDl7Vsrci0zE+L7Lw59l4cCgQUUku6aRBMcluCtgbn2YGy+rI65W6YH
##VAaGEQriQ/fbrNnr4Q71WDL6SeviT5K/kf8A/FWLKVdFiy2WoP6rfPc3z/XvoZJ6qtmSoqPtEDn2iBz7RA59ogcv45LQcdFaPJBF
##JJqg/wBOKkA6ECvFtwF9e/z17/KIEyK1yxk9EDR0fILWDt87G7GWTlZX6RGie3he/wARUSWrRfV1Bhrj1svV1BhEt70+jf23G/m+
##JWkEfpQ8VTmkiSUFrqgpq1Rki12m9NB9LX1a/wD5VqstYxqgTogLQ5teN9qIsFl9cfS/8rJ+jRf6tUfw+mP4aceIhNRwQdXqAEaC
##pr56sWt1G0KICSthg07p4EWaqpihpnHDIWKaG0HT1PTiGA/Z2vz7O1+X1cOBljVsso2JtYq8k+1EGfaiDL60ZZZDqaFkX2ogyN2+
##PgF/665NkBh+0JeW5hFkq6lnjz7QlYM9ZR+Fmiw2ivzdnPEXN2epg/4539hvnub5/sax/Y11YHIBaQ1tfEKBXkD6iAFHraD+Iy1O
##YALVvcReW05UEHxG7z4jd5Nb28McFxbTsDfJINqqX06qgh9GpJ/5uqyRLpxJQly0angsZY+ivcrGTxhXv8RpL+Ly7/8AS5Y/sNG/
##tuGpbJ7HUVU0CLttAmnCCxSTnPY17MpJkdqN7Gv4SRslbqyCKIOp/jNL/wArK5Ebov8AVqj+H0x/DXBM4olSF00lx0lhDEHVDRV0
##UUpRRIJAwlYTspq1K6HLNRnD/CanPhNTnwmpz4TU4NLFLHwu6yMkHS00E0XTQY4cZrUYlzdIiImFXoMGNLnlt6dpI4/UQ51EOawk
##Y+VhEOzjqIX1YEfjXYnBy5zzTgvy/sN89zfP9jWP7Gq/jNZTJlITBOFqr+IoP4jDqeY22lajNW2V4wEr7URZ9qIstL6MwGovWAhV
##hqHjXNcljALZl1D9JQrLPlp/GaN/Z8NQLyp6mC0eL019hsZzbLpr7CB7tB9G/tuEFTP8c7rIpoYaCkOEpzUOCuSukrooJhRx5mzw
##cNY/sq1yMqAT5RiqyvPcXpWRYYLS9U8SghdBU5rL9oFp4WcM2iAEGApK82AjTgkcGi/0cNY/uPs2Fh1RVgxj0FfPCdQCQBaO/Ycb
##0GQIqrsojx7u0cdJTV7a8XhDQgxyV7Ws1XbANsIA6kAyb7Lw5eVja57dMRK1qck4ORHJbgqHOi4xeaZIuVojjCI2JGz+w3z3N8/2
##LMCOwiJLHqQxIZbcvRn+OwDYcPcOWqp6iWSeuwj/ANgrUXDoDKc2tMgPg1I1EpdLtT4QicscqNbaEvurBji9PlhlRFwWn8Zo39nw
##1ZMjK3TsfpVGXf8A6XLH9ho39tjlRrQ9RRkG91uQ+3s2CxNDpBiK6wLmkvrKcGKWvpTnVhXDUpyGzUNvC8cQIcRJP0aM+athiZx1
##XDLMLWNVldqmyjWHT9qGMFLKwgLSUEsDOGq4JZSJZGQx3Rr7UoLUMEbCTIDa3SkUkIXGwtgxW+lIVLpswEXGuRzeIX/rsvK14U1Y
##Q4oLWf8AkZ+jsIhYREeI8OZq8sWT5CjyFTBCsFh/st89zfP9e3skrmPubI5QtOyyvjgjjgjgs6cj4xb5Oy1t3jRJAPhH/sMe1r2l
##o2lANtjLEaiHeLWZdTHHHVFbHXwljRFQTN+F1RFvYlQaaDkDB4HPfdXTGoxuXTXLqS3JkEAmvTS4dMByChYqc0FoRRy+2xhkIDoK
##voIl8GkG3BlWBHXj5d1TbCLT050Rd91Sgaequjjs6Mc1fhlwHnr37MaZdMzrb12U7rZ5hk6CjS6mc5dl1Z5V0UAbiqsMnJ9OPid8
##TtK1a4tDRbYxwIfxe1MxlIca4EGAGMgWAlC9NwOxZrepwOV04t1dSgT87i0wHTUTMijZEyxpxTcdV2lcsWoyoHBT9SLbXcoJtBGQ
##RcYqIqWlyYGfP190SnyTtMGYVCYNIJMPC8mWuCYHF/ab57m+f680MczWtRqd+xm785Io0l/oo1qL+Y5qObFDFCnY5qObGxsbFTn+
##Q6KNz+2WKOZrURrfzThGFw1wLAov7bfPc3z9EG+e5vn6IN89zfP0Qb57m+fog3z3N8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Q
##b57m+fog3z3N8/RBvnub5+iDfPc3z9EG+e5vn6IN89zfP0Qb54o9yYhEiYhb8aXyxDGYhEa4kjFzn9CdyJizRpilRpimNzq1xSpM
##WaRcVVX8jmuJK9MQmRMQx+IZiGMxCY1xJY1zmn+8q9qYs8aYpUeKY3FMXFLkxSJFxXuX+yj3JiTyJiFSYhj8Q3EMZiFRYk8a5vav
##+zc0TFkYmKREmKXHimNxTVxS34pMuLLIuK5V9q5riSPTEnkxCpMQx+IZiGNzq48QmPEmjze3Oaf6fuTPUYmevHnVR4pbMUxMUxcU
##t+KTLizSYr3L7/zze7PVfnUS51UmdW/OsdnW51jc6tmdVHnUxZ68eeqzNzfcuaZvbnqx568edTFnVx51jM6xM63OsdnVyZ1MmevJ
##nqPzcv8ArXNc3vz1ZM9eTOolzqpc6qTOrkzrH51js6xc63OtzrUzrEzrG51jM6xmdXHnVx51cedXHnVx51cedXHnVx51cedXHnVx
##51bM6xmdY3OsbnWJnW51udZnWLnWOzrH51cmdVJnUy51EuetJnqvze7Of/0l4ERZSmo2bj0qZ0fy6RM6RMIh9LsCYjnv5K8dm+Yv
##l63CODcO6D/jJC71PQ/5Ew7/AFXNVi4yJksECfjFNRJkhbHFkUayO6OTOkkxgiub0S5PB6Tf9xZA97ellyJisJPb94eFZVK9PfDG
##srujfnor03Rvzo34TCsuSxrG7BURZ1njidF6UqCokUXrwrielJC1NzpWyqjmy+hE2Rr4mT+pKydZJ2va4FEVGTrnqO5rI5cdMvIr
##l6CKrcFcqReo/Io2qPh3yZ/uLZXtQaSR8qu3HO2yrPPyTGoqu6ebJY39P082dPNh/ET9wT/nB/SzmS1yK1Rv2uC82tCVznuhciEu
##9OMhHqwmPZkcro8H3dJyKzkVkm/pHSucxE5q6JPQmHRkbf2LWO3HIqv/ANygT0YB/wDPM/0yy4uCLyUZ0kkhHrK/kTnInJkl5cBP
##3EssTZIHse1jlY4lGyRD/tEXkqO6p6RMZkSMjxYYlWTdDC9yvXPRaxNjM2MxIWvxycnBNTmcu6Nf2EZLmM6x+DTLKq+f9wFh9RSp
##fUcN/nN/zizbcIH2ZGxZHM2wqRNI2bqJc6iXCl5i8BP3BP8AnB/Twj+QOA/5p/8AMMzkOqcsm/ZcD/AcW55MTvUA/wAr/wBeFf4G
##cuj3jZvGwXb6n+4+u70omo+Rg7I3kuR82Nne2OKR0ajO/wCRLCx7+mjzpo8K2oPwGcjZnoO90awRpiQQq2eRjYcYK7OUEWPLeqoU
##js2RTJKxY3wQeqipC3JSVVGEyNxpEb8nhajMQpuyYhHx5GLvZyYPF9Blcq9qrz/+oN//xAAyEQACAQMCBAUCBQQDAAAAAAABAgAD
##ERMSIQQxUWAQIjJBYQVQM0JSgIEwQHGQkaCh/9oACAEDAQE/Af8AsxtXCtptBUv7TWJmWCspNuxa9fEJSqHTd4GlRSzc4KYEIhi+
##odiVX0LeLeq/n9oi3WcxAvXxCXmmxHYjpqi8Ktt41LT5RKiafACHwt2Iq25wMOsNI2uY6aRc+J7FsRGe4lE3N5VqljKz2G8o/UBy
##eK4cXWHsSjS/MZXqAw8Tf0zhVGnUYXW95xdS40zQIisvKI+oQdhUk1HecTW0rtNTtzM4dN4tIyrUsLQqarXmwO0EEBIGxgrgkDsF
##BZZX9MJ0859Op5F1ziXFJdKxuUqGwsspVfPaCi/OCmCLReEQi5jcOo5HsFqjW5xmJ3MqguZQbGvllR9W5jG8rN1nAICSQItMmLRt
##zjb8zHrqG0r2HWIAimwg1Ne8B6xuflnCKtKVOIQbJGqs0psRxRBg/EHYdRdbj48KdRjfVF6SnT95ygIPhU8vFQ/i/wA9hojA6jLQ
##ULMTDS22lMaRvDa0ZHJlMMB5pX4Wo9YOswkvq7Op0PdoEUTyNtH4f9PZHDpc38KvoMI0hT4cQn5ux6Hojs2rSsxs3rMcKdjFGipp
##Eq+g9j8ObrD+LGXUIi6ecXzVLysbJ2PSfQY1MPvMHzMA6xVCjaVqmo2HZCVSkHEL7w8QsesW/wBp1HhAUyVDYf8AsfgwVLUfb2MT
##hAFD1Ta//MqcKNBekb27JpUhUpofiLQCm8egGN4aApgt8Hsn6Nxgtgf+I62iC8+s8YFXAnM8+yQSDcT6b9RFddD85x/1BeFXSnqM
##Zi51N2UrFDqWO7VG1Nz/ANEmkGY1mFZg+ZgMwtNDdJb77YzG3SYWmAzBMKzGvSWA/o2Exr0mFZgEwfMwGYWmJpobpLH7TpMxt0mJ
##phaYDMHzMCzEs0L0lh/eaRMa9JiWYVmBZgEwfMwfMwGYGmFphaYmmJpjbpMbdJjbpMbdJobpNDdJjbpMbdJjbpMTdJiaYmmFphaY
##GmAzB8zB8zAJgWYVmJZoXpNI/Yrq3t4FgvOZVgdTt4MdIvL7XgNxeFtPOBwYKgPhq5zWLXnKZF6zIsBB5feW1DeFrEExbk6jGJ6x
##D8zcsN4Iy6msYRzHtGUAXEqdZa11MF73nqTabXm0QWFjEZbxTzlL0/eW8x0wi72inT5TKh9oqm3tN1I8Ct3iDciMNK2j8rxhtcmE
##Wt4D06iZ+XUDCLi0Gyj/ADNv0ymPMbfebdIqWNyYRfnCt5oI95oN9z4FLm8VdM0dTGBPKCmPeY+ksbQUx7w0wYotMaxgTyirb9pv
##/8QAOBEAAQMBBgMFBQYHAAAAAAAAAQACAxEEEhQhMUETUWAFEBVCUiIyUGFxM2KAgZCRICMwNECgsf/aAAgBAgEBPwH/AGY6Kioq
##KnQscd5OYK0CIQ6IaKlVujJE/wANehQaLjmqa+qa6vRJNVdKvUyTX106I1QbQpwyTWpg5J0XJEU6FlfsFEEI+alOdAg1Rtp3apza
##dByPoo2VKDQFIaBXqqNu6rdW2ffRFlOga1coRn3Wh1MlE2uaGqAzqVIMkHhF9M0bQQhMXa9AhgWmSaaJwvHNNFNEBRAKWu6LwEX1
##7mxnU9BtCotO6nNS+2hEd0GAIe4tug25DuoipH7Id7PcW3QZIpRVV/JB/NPzQBQIRTHUBCvZdHTWymTEZHu1K/mx5qG2HR6Br0Pb
##JbouDuswrIE1xkL2nusUvkPQ9rNZSoo2cO+9ceOP7MKMvBvBPdxYb51UBpIOh7Y2klUP7c/VRvuFSSX8honjhwXTurM29IOh7RDx
##W5aqOZ0Xs0WL+6FizsAnvdIalWWHhip16Ils7ZdU6xP2QsT91FZmx57/AKpzpM6BCTZyMmdGoSZ0d0S40JV5ByDq9E2iPzDvs8dT
##ePRU0N3MKKIvOaAp0URVAUyH6Egkc3QoWqUboW6QIdoHcIdoM3CFsiO6FojPmQcDofjpe0alG0xDzI22II9oN2CPaB2CNulKNplP
##mRcTqf6Ie4aFC0SjzIW2UboW9+4Q7Q5tQ7QbuELdEha4juhPGfMg9p0PwiqMjBujaIh5kbZEN0bdGj2g3YI9oHYI2+RG2SndG0SH
##zIuJ1P8Al1KEjxuhaJB5li5eaxsqx8i8QdyXiP3V4gPSvEGclj41joljYljIuaxcPNYqLmsTF6liYvUsRF6liIvUsRF6liIvUsTF
##6liYvUsVFzWLh5rGRc1jYljolj4+S8QbyXiA9K8QPpXiD+Sx8ixsvNYqXmjPIfMjI47qv4FOGbl/uZE6T3VhZeSdZ5GC8R3Rs4jr
##oQbV10J7bri1RxmQ0an2d7aJ1me0VRFEYSKfNCBxcW8kAXGgWHl9KFllOyewsNHfGYxC6jc6pkYdG6Mc1IWMbw25/NRNBHuEqZgq
##BcJyQDWxuqwjRGlclHIY4bzeaa6oa/zZqKVz3XXBWUjNqvVAkAKJF0tzy+aBEU1XIF90HP8AYKr6HX9gpn331ap45A0AbKVmTQBs
##rX9qfjMQ4TeKfyTHFsNRzUjBIOKz81ZWEm8TQKWRl81Ll7EjHUJy7mSFkFRzUzyWMd9VG/iSF3yVnJvXNionAvutbp9Ux4cHEChR
##NdUacXhNagRxOG5v/Uxwjfeoj7Ur/ohfAoJArQ4mNtTXX4zfJILs1JMHNuNFAmuLdE2QtI+SMzCali47bpDW0r3MmuNu0qpJeIAK
##UouPQUa2ijc1vvCqNodozJC0k5PFUHNDq0yTrQ7RuSbaJG7p7g41AojaZCKKNzWn2hVSy36ACgH4Tf/EAEoQAAEDAQQHAwcJBgUE
##AgMAAAEAAgMRBBIhMRATICIyQVFQYXEjM0JScIGRFDA0YpKhscHRBUBgcnOCJEOisuE1U4OToPAVgKP/2gAIAQEABj8C/wD0z3it
##0+w/iWB2idFQgdGa4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXE
##uJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEu
##JcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEuJcS4lxLiXEs9AA56B0O0QqFUCA9huGY0B3IbeIBWA9h+L
##R7ID7ETtu9iLtt3sRdtu9iLtt3sRdtu9iLtt3sRdtu9iLtt3sRdtu9iLtt3sRdtu9iLtt3sRdtu9iLtt3sRdtu9iLtt3sRdtu9iL
##tt3sRdtu/gWSZnHkEyG0yaxkmGPLYmnbxNGCjZaJL8chpSmX8DO23fwBaHx8bWGijkMryC7eqc9i09wr96szujxsEes8KzfzV2KR
##OuvkNKoRmRzmOaagn+AXbbu3NVJaI2ydK7D2HJwonsObXUUBfxXBXTaW/UKjPRwQ0wN6vTT6rSdizN9GhU855C6Ni9aJGsHer8D2
##vb1Hbjtt3bkt2Fz2vfUOUTHZtaAdjWyQRuk602JW9WleBUTq1q0adVKSKGoI5J7mvL3uwqdi7aI2vHerkLGsb0Gw4N83FuhSyO4X
##u3e3Hbbu3dUZ4xJ6t75lzmTN1JNe9NY3Joppb8ofQuyAFUJbO68z5iR4PlHbrUyNuLnuoo4WZMFO3Hbbu15p2ipaMEyG0UeyQ0yy
##2ZhJUPDymOPnGbrvmAJ5mMJ5FBzCHNORGlw9VoCnxwv6Wm5fkfkFI10dx7OmxC6BheGZgJ1ptMZZTBgdsXsDK7BoTIbRRzZOgy7Y
##dtu7XcyQXmOwIWthj3+pNabLbTZoy85PAU75mOY11KA7GpMbnu505Js0PCfu0zXu6nwV0ngeRpdNBE6Rj+nJNZLhITeOm4DhG2it
##E3XdHzM1/JhutHRfLZRicGfr2w7bd2y9+veCHcPJNkHHk4dDsVe4NHeqsII7tOs5SNqp7OeW8NL+9oU46P2i48lLIfScSoBTFwvH
##5nWywNL+vVANFAO2Hbbu1b1olawd6w1jv7Vd1hYfriiq01C+WQN3T5wD8UHf5TsHhNew1acQdMDomudGK1opjM1zWE7odpaGuuyM
##yqpJJnhz3ClBpjlpuuZSqtDjwl2G0WnmKLembqa+9BoyGiriAO9Vje1w7jt1tErWLDWH+1XRLcd9cUVRiO1Xbbu1MN6Z3C1elLK5
##eUmY09M0XspK0ermrr6ugObei5PikCc2hMRxa5eVrS9u16bG8QAsNOrmnja/oSqjLRSRocO8KjAAOg2gbRK2OvVB8Tw9p5jSyyRu
##y3nqc46u79+l80po1oTpXPcMcBXJWczecLcVdZjO/IdO9bt6WQ5lb88bT0ReKSsHqoRzEus55eqg5hq04g9qO23dqSu5A3GpoA8o
##4Ve5eUe1viVhkmWmFt1rzRwHVS2dx82ahb7QfFYbEF29qacuqfrr129u3tMz2ROkbI6ocFBFJxtbQ7L5D6IqmNkjZqnOpQZjTIK7
##se6FITwl+GiSV/CwVT5XcTzVRt9N287TqIT5GP7yr8g8hHie9dwUj87zrrU2Ng3/AEj1K8o9rfEruTZ4RRkmY6FOhecYjh4dqO23
##dplC9/3fz0B917oi3doo22iodyB5BY53xRWn+TSBaZQwnkhJE4OYciNGOzgQdkh2IKEzQ8kGoaThofIcmiqe85uNVZ4+d2p0MsjD
##id5yBePJxbx0yNbxFpAWq1Dwa4uIwTIYxg370/wUFf8Auj8dDnXHujNLlAoG2it+nNRjnfVq8B2o7bd2gZrt41oArtsiDW+s3kg+
##Jwc08xokpwSb7U2N5pOwUI66Kk0CbFCaxR8+pTpnihlOHhpE1nZrGltM8k2KbjrWnTan+T1v05dE27fuUN+uh8j+FoqU2HVuZeNA
##47NpbFxFiijuOpe3sMgqJ8jzRrRUqWZ3plNqPKSbztuQZNJvMKAJpO0bw0EuNAEGxeZjy71ffxym97tEkjsmCqZHJC0RvdTDMdou
##23doOhlyOR6LeF+Lk8KZuOou/foMcnF6Lui3g5tMntyVNcHfzBXZZnFvqtwTZrW0shHonNyAGAG3MY+MNNE2bWPvA41OaZKw1a4V
##0YDRah9QqI9HDQZbQ+6xO+TPrdzBFNOA0O1daXhep0TLwOqZvO0EuwAWq36Vpephs3XYSDhd0W8HscMnhU1od4tV2WVzh6oTZ7a2
##7HmGHmsaNaFq77s6XqYItOLXBCa89101DT2i7bd2jQioVGNDR3aaPaHDvVTZY1WKzxtPhohEDiwOOJCnbO9zw2lCdt9PNybzU+yO
##zZvN8NAhs8hjaG1w5o641ljNCeqnb1YUPFRnq0KzM7yVLQ4XMdEjbPKY44zQXeahmk4yMdGK3Ghvho+RwOx/zCPwTGM4Ri49AqbN
##2RocO9VNljVYYI2nwV6d2PJvMqnBDyYFSJu5zecgmt6CnaTtt3aoikDnPzo3kr1nfXqOY03ZmNe3oVdhY1je4LUyTb4wOGSqMtkv
##b5yLeCg1Fa1x8NEE4GYulWg0Orpn3pw7kWUN6tKKESYPuCqs2d2hVolLTdpQFSuaKkNJoroBL3OyUUI9FtE51mrUmhcOQVx0j3xl
##prXHQ+UcZ3W+K5ukefig3/Ndi8/Mz61rib274JstuqyPkzmUGRNDWjkO03bbuztVNLR/cMkHsNWnEHaNrs4v4bzUHwuLHhCK1Uil
##68jsSGMNdG91b1VHHWt1oG15ONrfAaKSNDh3qkbQ0dBov6pl/rTRSRjXDvCusaGjoNF9sTA7rTRQioXk42t8BoMMhI5gjktaXmWT
##lUZfNYgbV2WYXujcUJYHXmHs5227s6WWANcyQ1zyUMLjUsbQ7ZfH5OfqOaMc7C0/ihFaKyw/e1CSB4c0/uTHROuiuOC+kj7IWExP
##9gWDz9gLz4H9gX0n/Q39F9I/0N/Ref8A9AXn/wDSFqLRQuOThsXPOSeq3knPiBaW4EHbuuq+Uit0ItvaqP1Wq7Cxz3HotXNxudep
##07Odtu7RfHHK+NjaUAUMk/GRn12THOwOH4IyRVkg68wr8D6dRyKDT5Of1Tz8PnSWMDqdTRXZont/lxV6B9e7noueuaLBo0Z6Mist
##GahPj/tOlggN3WGhcEGRNc97k7WGsj8TTlsiOW855xo1NmhNWFa+zlpqKEEoOtr7x9RquwRtYO7s9227tEOmhY8jmQgGigGgROY5
##76Vw5Js8Vbp66cUZbFRknNvIoteHRyNUdlte9XBr/mtXC9rpO7kmmV2/TFFrOH8U2T060Qc12Kay0YOOTuqs7GGhxKxcVjX4rltR
##e/8AA6bk7A9vQr/DxNZ4bWvge0VFCHJsBdedmT2k7bd2pr4pQ00oQU2C9eIxJ2aTN3uThmEyaSe+GGoFPmTVNfJRreKiEbTvOUTR
##yClhHHxBYqhxbzChfiWNZS9tlwhkujGtELRTyRNKph6A/htygveAOHwVnM9dZdxr2q7bd2YxojvvcvL2ct72mqLrO6tMx0+ZhDXO
##EVOXVO1xcQHbtViaLD5oNUhGQOCe8cioul1B8RWtZgTxNTSMiE7HDabLSrI81I3q0q0t/wC3JVRjrX8NNCRXRNefICHbqgM3nCwV
##VXMaT3j5l8TILzGmhNUyRuThXsx227sxhv3JGZFeTuSDuKmfad0vFA2qknYKuGAQgtIaQ7IgZaLmvjv9L2zR7Q4d6o0UCgpe1NOX
##VeSlN31XYhOdq7jmZ/MufkAaAq0gHEJ+VHDmg59OG7gnzP8ASwasGkjqi34IjZCtDO4HR+1oPFQ/3f7SieiLLG3Vj1jmrxe90h71
##BrvOXRVXnMaT1I25pqVuNrRRxzhhjkNMBlpdKJnNa41LaJsbOFooOzHbbuz3RTNvMdmEZIGm+ebjVSBnEW4JzZmOa8dVHq5XFteE
##5IbN17Q5vQq9ATC7oMlq46knFzjz04LE7Mt0VuitEGxtu9dBvcCayJlOQCna5+7k3xR27vrsI0W+Pk9lVCP5vwOi/FKWRE1LaZLy
##UdXes7E6cTRUfaWV7sUJIXB7DzCZ8nN1z3UvdFLFaHXw0VBOhzHirTgQtdEw3xlU5doO23dpUlY1w7wtYyzsDtLm3ntYALtFA60V
##v056Kk0C3Htd4H5n5PZ9WZSMQ44hBloaL4wdTIrHd7tADkfk1A/r0RvuqGqS0Oyu4fht2V31qfFVKs8koo2RlFGBlef+B03RI0u6
##V0hhLhDdF3oqQxPf4BXJ8Hudep0WrnYHt6FEWeMMrnTtN227tbfY13iNLNTeLA7foqse5p7ipflDy+6d0nbdY4L3yp4wpyWsDnC2
##0xL/AME+N25MziCrStVrZWuudQEG2aN1483K67M5lVbwuXyGA+VrUg7cLujwh6rcVYn03Q+6mDkST/oKNM6Jwmmfnlko9ReMl7kh
##XPR5RjXeIVGgAd3aztt3ZYkY0Oe40FVi2I+5b9mZ7nLfszh4FC82VvuQaJbpPrCnzVZbPGT4IRwsDGDkNpz3mjW4kp9qb626quwe
##3NTWq8RH0HMoXjksT5OvCh96keziaMFg+ngEXOO8c0yX0XbJ0Mk9YVVnf6si/Z8nrRH/AGnRrZLO0vVIo2s8BtYlb0jB70K2mHH6
##yq0gjqND5peBq8nZjTvctyCIJonZG6NxpgMuzHbbuy9VOMMwRyXk7S73tW7aIz7lgYj70fIV8Cg35M8d5UbCalrQNEAjc5sRzp1U
##uuLnNDt0nS5zsgKrydmGr7zit+yn3OW9DKEXwVwNCDtMZG46uu936CIsIvTJQaOSu1wAVAmXuJOrw5J8fQoNVOiq3ybu7JVpeb1b
##pKKh7sFN9Wjl+xperHD/AE6HNDZHUNMFu2d5963LM33uRuxwhYPY3wajW0v9yxtMv2lvSvPvXNbrHHwCpaAW1dUA8hokgJu3sij5
##WKi37SPc1NkkkfKW40yHZjtt3adHtDh3qjQAO7SWuyOCJgtAu8g4LdkiKwY0+Dk/Xecea06bIjYc81qy29VAvYT71chY1je5FsNH
##y/cFfdxOUYbdDji40TYIs+qbADkKlSSNyJV88TsvBGmjNb4u/WCLDy04eg8gqdvrMK/Zp5xuc37iiOqcImhzK4OqsdW33renjHuW
##/avg1b00pQqJHeLl9Hr4lbtmj+C3YYx/asGgdpO23dv3WZrDiV0N3jxOVTkE9sbqN7lV2a+VSE6xx8mO5amOriOnJUY0ufzKfaHv
##ZdkNGgZoN5c1hgBgF46N7RWRpKwyQVqb0oUepGKkZ/25ifu7ddtu7Qz0D5TK1lckJInB7DzGh88vC1anVmN5y79MzWyujY1xaGtW
##9aJT/cpta5zmh26Tpo3PQXu8U7VUHit+R1DyVOqZEzicaKCL0Wj8kW2dgjYccOac++Q1uJRcSbg4QSr3M6HdAgPjs7zG+IV8F9ef
##QhB8Tqgr9oRfXqjTOieXTSB97qsLTL8V9IJ8QsXMd4tWonja1xyLdOpkmAfke5VGXabtt3ZYku33ONAE+OSMMe0Vw2Jb5k1t/BR6
##zjuiqZNZ2GRt2lByVy0YOLq06aHwONL3Na+WW+RwgDTflhF85kYLCzMQZE0NaOQ0d6qc1XkELO04nE+GnwTHuyj3lG31TUrDBq1E
##RpEM/rIV0XW5KpzKI5onZxdVEwupXkjOTvyjeHfoLpbOxzjmV5ingVgZW/3I3bRIPctdrDJJl4aZDG0OY91b1VFGTUtaBsyzUrcb
##WiLqx06XUxlpjYWk0q3Dsx227svVS1GNQRyT3Mc573YVOxW6K/M+XmYzxK8kHyn4Jz2tuOaaEaCimqfo3DTJK7wCL3ZuCNMFdad4
##6BRXGe9d6Gg6HfBb2a3Y3n3LzZWMbvgtW7A50PgqlOaYHasHBwKHlgw9H4KrSCO75tzHirXYEKsckjO7NCSSZzw01DaU7Mdtu7Vv
##Svawd5WEhkP1QiLNAG97sV5Sd1OjcFzcVuwlrer8E4Pdekeammm63hGar0Uz68bqrA6IYh0vFM/lRPVVKoFRufMqgVCggTzC3MVV
##1VRgLnOctbaKOnPL1UWNG+VjiVvKN9wXmZFEJ5s1JI64Y4qk0T2eIXkpXs8CvKFso+sFSeJ8feMU2SJwcx2R7Wdtu7Rq4gDvRDpg
##53RmKDCyRoJpeOiUS3rvo9KLyMD3d9F5eRkY+K8remPfgvIwsZ4DY4nK7BdIeMyE+8RQ5lVQb7yr3JOcgzE4qr1QKpzVKYripo3Q
##jU10NZGLzjkFV+9McT3Kjc1U5aMAooA8HOtPDTRwBHet6BoPVuCJs05Hc8KgjDx1BTIpeOtT3KJsAF9/MqTXNAew5jn2o7bd2hPL
##HxtbUKs0rn+JVIIXv8AmOtFImA49VRbzQfHZjZZ6B7/S6J+vxfGaXuumJ0TbxCpFZpCOtFjZZfsqTyLtccADgnRzNuu6aL2i873b
##GSNVgKlB1oOqb05ryTKv9Y5rpooXLflYwd5Vyz4M9bqoqeP+lE9EXgjV183RMk9YV2Q20A7uRC1dnbQHMnnollg4xz6IRSyukY4G
##teXaLtt3ZkcdnAvvxvFeUtD/AIqdsjnOjFKV66KHEK8LNHXwVGgAd2zetDqE5DmV/hGiJnfiSnGel9hpUc00WgHdyIRZZwaHEk7f
##cWgp2jXS4N9EdVU6I2PdSpoi2JvPNybEJQZb9d3kjGBVOpF5bqVjgr0jw0d68k0vVGHVt7lJrHFxu80UFYz1j/I6NZcdnW6DggBk
##NGqlnAeMx0V+F7Xt6g7Ja8AtOYKLoIWMJ5jQaZp5fNIH16oeV1jej1HLSl9tezHbbuzGi0NNW5ELzRefrFXYmBreg27s0wDugxQl
##geHMPNRS2YX6ChCvW12rb6ozWqs7brfmQ7uoiu5N9GNuDWo3NNS4lYokprxyVIhdHVVcSdNOoT03wVhPc4fjszT3C+Jzq3gr0Ejm
##FQTPFHObj8x5aBjj1V67J4XkGtFAOzHbbu07slXSEVDQi1p1UfRquxNdI89Fcn4ya06fNuecgET6Ol4jAuSDmrw9+ih+Oi6NtikT
##VZu5zv8AbtX32dt7uwQawUaMh2s7bd2jqpS4v53RkmyxGrHZLX2ejgRQglB1uk/sarsEbWDu0mSVwawcyhHSShNL1PmGxNzkP3Km
##mPw2M6aTVbqxGmPxTkfFRfzH/adIkmriaABXGksk9V3Pa1MMhjYGg4c0ySfF9SK9e0nbbuzi+Rwa0cyrrQ949YJksZqxwqE6eBzK
##PzryUUBN4tzOzvm9LyYFWZ25yYMgmvpdgBxcVTbA5NFEaGukACrq0VHYLNVR0FsLC4hMk/aMoYfUXkmBkbcBTQSBjob46JB3od2P
##3HSBEaSMNRXmiyRpZI1SNnN4xmgdsg2iJryOqDI2hrRkBoayUOc92NGqkb7snqOz7Pdtu7OmZKXXGndHcgWMux+u5RQA1uCldklx
##oAjF+z8+cn6L0pJHH3lCa34nlH+qDWigHL5i8+Wf3EfovO2j7Q/RedtH2h+i87aftD9FuS2jrxD9FvS2j7Q/RedtP2h+iprbR8R+
##iBvzGneP0TXapuHct2rfBN1s04u5BpH6LztoPvH6Lzk/xH6Lzk/xH6Lztp+0P0W7JaPiP0QvOk9xCcRJPj3j9EdUDU8zsUtEQd3r
##V2dgY35hs9nIvhtC081dmY6N46qs5Jo6jSenZztt3Z1ZI2OPeFhtfJrxEIANOqpC3d5vOQW4L0vN5+ac9+DWipWpbeY85XuegSTV
##NTQAJxhqHNzadGr36Vpf5IFuIKbrrxc7IBF0BNRm08k57zRrRUlCPfaCaXjloMs5o0fejFGHNfSu9z2oGxOc2M506qXXOc5rXbpO
##ig3ndyw3fBYvd8Vxu+K4q+KpJulYbHlGNd4hUaKDs5227tUG0QteR1QZE0NaOQ2y5xoAnfJX6uIZd6hmkFHOGOiaEGhe2ijfNRjG
##OrUHRFCPQbVWiXkBdTz3I+Ks7TyYFZndxCtDfqqSM5OFE5hzaaKCTq3FathpI01atfaKNDQRSue1dkaHDoQqNAa0dFdjwb166aDN
##clR4po6s6IOacO0nbbu0b9okaxvej8mkD6Z6a2iUN7uawZKfcqOLo/5gg6Nwc08xs/IoXf1P0TYxwDF56BNjjFGtFANkTwPaDShD
##lq63nk1cVKG8V00TY6bxdSiY3oKKzOp6RRHrMOh01me0NfiQ7kooAa3Rn8zqm+/Yr0CuilFf6Y6aHgPaTtt3aDpQKvyb4q/aHlxT
##7TICxjm0APPRdZjO/hHTvRu3pZDmTyXlLS1p6BtUXQubMB0wKpiYfSYmyxGrHCo0l3+a7BgXN0jz8SgzOV2LzoBtMgZXJayzvD2a
##C55o0Zkots8zHuHIadYImX/WpoY4ei9RU6GvzIMBLauo4hSse9z4rtceRTndFU7DynLD1ViCNOObcO0Xbbu0DDNwlXzeldyv6ZXZ
##711qYxo3yKuPUoa+VjK+sUC0gg8wmWqIUvmjqdVNZyeDeGh8kho1oqU6V3Dk0dAvlk7cT5uv46XkebZutT5HZSOw0MiacZHY+Ciu
##cga7Lo5WhzHZgous8Qa489ovmeGMHMomzytfTOmijgCOhVImNYO4Jrep0UGazC3n4Kjc+iJPNXXCrVdp7iiBloLeo7Rdtu7TKF7l
##L+ejWRxvkjLQBdFaJjLRUOrWh5IA5l4orT/INHySF243jpzK3vMsxcUGtwAw0PaMyKLVuhcBXF/JMiZwtFNAiBwjb96tE5/kGjWu
##F5xNGtTopIgx9Kihz+Za2zi85rq3eqllnYY2ltKHnsR6AgGHkuJVKoM15XF59FNTPDQ3tF227tR7gPJybwTYJXAWhgp/NoLnkBoz
##JQZD5mPLvKMsgo6XH3JwGdEY9Q+pdxUwTYmZ+kep06oTxmT1b2OxaLzHbzqtwzUbHij3bztFmb3kon1WHTqt/Ol6mG2XSODWjmVW
##CRrx9U6WHQE3w0at4o/qqMxkVXZrwTR3aPAdou23dqGKYeB6Krmm6MpGq6JyR34q7LK99fRCE1ubdYMmdUZJnBkbUW2eSrhy2Hhu
##ZGCYNRICH8VNtmrcGyM6qR8zg6R2GHLSSJmaq9XvQHTRK+z1Duo5BXDI98Zab1TpaLO0uo6paFNJNG+OMtpvc9JpmMdATfDTU5rB
##Fz8CU52hz+uHaLtt3atDiqus0VfBeRhYzwGjVRHyMf3lOtOUbBTxP7gI5p2Mf0JVRloocQjqo2sr0HzBHo8kHKri33r0F6C9BbtP
##crrcG6A1uZQaOXaLtt3bHyeI+Vkz7gmQx5uTIYhRrfnMSBsWq+am+VZycxu6TBZ3XGtA5ZoSSecabrtuhz5FXXZ7dBmqu4z2k7bd
##2vLO70BVOllNXuK1so8vJ9w2Lhe2/wBK/Myi8bse6AozLU0JAJ6abRhSpqi2vC86Yph6baKeA8xeGxV5DR1KqxwcOo00csBeb3bO
##6MOq6u69pu23dryQPyeKISzy60Nxa2lNiWZ3ojDxV+pMrnJl/ipj8xaXdXlWfvqfv0k+swK0N6OrpvjON1VA45E3T79izkV1dcV8
##nkd5OXLx2d5gXNeksGD39qu23duMsjTg3ectc7ghx9+wxpjMj3ckZGNLSDQtOkqQ9XFWUfUGmB3VitLe4HTNEfSaQu9pUUg9JoOm
##WE8xh4ro9jlFMPSGPj247bd25OJGOLy88s0xh847edsMcJNW9uGSLA6+5xqTpmd0YV71G3o0abK7xUjerNh0sc9xjjUtomRM4WCg
##2PlETTq5M+4qa+CGF27Xtx227+AC5xoBmVqYpd/l37FqP1Cox1cENMLuj1H9YEbDpJXBrG5lFlnkq4ctjHt1227+AJoWmhe2iifM
##0MZG6ta7E+NK0H3qzNpXfGw804XAqymtN6mxJDEd/MLX2gXGtBGef8Au23fwLJA40vZHohPPK11zhA2JIH5PCZNNK1zWGoAH8DO2
##3exF2272Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF22795F9wFTQV0MjklY1
##78A2uOkOYQ5p5jYDmEFp5jb1OuZrfUrj+9B00jWNJpVxQcwhzTzHzvyfWt13qc9AaXAOPKqayaVrHOyB57Bc9wa0czovzvDG5VKD
##4yHNORCLnGgGZKqMRst18rI72V4qoy2dUJYzL6l7HSNdLHHXK86m35SRrfErckaffp8pI1vvXk5Gu/enbbv3WSY5jh8VNbLXK916
##p3jyCtNrle+4MGsrhobaoib8OfggXedZg/8AVNtcfnIuKnRMkPGN1/ivk0R8rJn3BeVJ1km8W+rpNisprK7B5HLuV2Rx1jt4ivCn
##iC08Gd6n6L6Uz4/8L6Uz4/8ACks9qmvhgdh3g6Zn+oX/AKaIxZbPrQ4Y7pK+g/6HL6D/AKHJsb4I2kuoRQ6JpY+NoqFfhiD25VDF
##9GP/AK0IpGBshyaWL6Mf/Wi51no0Yk6tTOnu1a6goNFbRJdrkOZXmpqe5eQfvDNpwOy5x5Cq8zN9y8zN9ykMTXtuesrNZWYnip+C
##iiGTGgbD2W55kikOJ7uoQLTUFOhsdn3gaesUy2WuW7cxo/8ARbtmjPhVVNlYPimTvaGl1cB4rFS2yUPczENDfgF8uuP1fq8+GiZA
##yOQOdzNE2SQF8MBpQd3/ACrPLGxwEfXxXmZvuTJ2AhruR0GO/deMW4806wWoG/Hwnp3JuP8AmD81ZcfQTrBZ2GNjTvV5957kyESF
##93mTopJIxp73Lz8X2wvPxfbCsmre19L3Ca9FF5eLhHphefi+2F5+L7YVWkEdRom8XfgiXEADmV9Ih+2FZtVIx9A6t016If4iHL1w
##rrJo3O6Bw2BFD55+Xcr9qc6SQryYMbuoXye1GteB6+TWXj9J3RVmrK/vVYDqpBkQjZrR51uR66IoLPK9pugUa6mJKssUUj2uxxBU
##AlJL7tTeNf3V22791gihike3FxutqrPBDE8vcGhwa3LmUA9jmPc4khwoppoaX20pXxV6KISRnDgVyCxhje6NOY+zVa4UIuK5DZGs
##b0Ea+Uvs73y1vVcE35QwR3sqsUbjmWgr5PZwde4cVMl8rtvnswD6Pf4ovs8gePwUv/44tGAvVouOL7lxxfcp9d5yjr3jXRK2zQXo
##RkdXVSz2OMyykb27XNAzxCMHK8xQvfxOYCdBs9l3rScMPR/5Xyq2Y2g4gH0f+dFq/lR/qH8tFk/8f+7Raf6bvwVo/mCc6hNBWgUs
##ltvsa3FwOHuV35Myn3qN9mcbp3md3co5Bk9odsUOScGWezOLTQ0YMFaJG2aAODDQ3ApZD6T/AMFO6N11nrHkOS+lj7Kc99sAa0VO
##6rTKeHBuggeeZiw/kmx2o48h6o6K2eB/FO8Fa/7fzUvi38VD4u/FOY+bU63dDrtUI3SXpDi43CvlVf8AD16fVotXDKWyv3WnV5FT
##Nmm1kxdibhVmkgxYzi3ac1x/6Ci+zGrQaZUVp8B+K+USzmPEhfTvwX078F9O/BfTvwUNyQv1lc1H/KEJXyuYQ27QBfSJPgvpEnwU
##NyRz9ZXPuomONofUiuS+kSfBfSJPgo4QbwYKVUois9Yw43Tc5J0kbK2upq26p4P2jHq4nRkVDaLz8v3KHVvc6/XiQ8tL9yZOyWQu
##ZyOxK4+hgNNDnyWdXHM6bNK3OtNE1utEb2NadwPFPBC/G8WaLmRgf3Z22794njhbeeaUHvCj+XNewl5FKLOT7Kzk+ys5PsrOT7Ks
##ctijdI3e/JRg5hoTHvY1z2cJPJfI4fOScVOiuu88/F/6J5gs4386kfqvo7Pu/VfR2fd+qktFqhuB4NTUZk6LQ/owqaT1n0+CskLc
##8T8U1o5CitLmmjhG4g+5S2h7b0rXUBPLTav5URYG1ivdBmuD7mqI2kUtW7cwHuXB9zVLrmeTum9g3JWj+YbEdnsu/d3B3lRxjJjQ
##3YIKvNq6zSfeP1UYjdUTEU8P/tFBC0EPmbj3VxKDnDyku8fDkrV4vTLNHW9Nn4KOL0s3eKErmF4vXaBfRn/aUcoFA9odRWzwP4p3
##grX/AG/mpfFv4qHxd+KAnjbIB6wqrNZbJFGyQ53R1yT3RQRteLu8BjmrO+dsRnpXAVdWqrHDGJpqFpAx8UTJCzXiO8XUxqonywRv
##eScS3vVoissGp1bt6mR/+0UkDiWh/MK0QscXDOp8U2WeWRryTgHBfSJftt/RfSJftt/RQ/JpHvv1reIKg1kjmXByQb0FESvo8nxX
##0eT4qC5G5mrrn30TGmCSoFM19Hk+Ka71hXTN4u/BMfFFrS51KL6D+Kjv2YsuVyBQD7K0HvJX0L8VFI4ULmhxHTS+uTxt2do5Gp/e
##Xbbv3mH+p+RVme+zxlzo2kn3Jsklja4ONN0KOZtkYA8VoQnPhgYx94YhWb+X89Bkdi7JrepUEk+85z72Ka6xRCV96hFK4L6C37B/
##VfQW/YP6oyS2NjWDMlh/VX4bIx7OoYf1Ubp23ZSN4dCnN5yODfzVnHMi98UxnoxuA+GKlMU5EZcbvlOSlM05MQabw1nJSGwSFjK4
##79MV9IP/ALFG21uvTY3jWvNWr+VH+ofy0WT/AMf+7Raf6bvwVo/mGkWKy11juIj8FfkxtDsz07tp0TuLNp6FQWKY4Mku0PLqix7Q
##5p5HQ5/KRz6IX2h1McdFJGNeOjhVQmKJjDf9FtOSsn9Jv4K2eB/FEEipGCtf9v5qXxb+Kh8Xfii+zRax2Xh3r5d+1ZWtmfw6x1Ey
##MftGCMB1TvjFOMVos0s9N0zSClfBfK/2pbLOXjhj1gwUkLrZAA8U84E5lh/arDGPUdkni/fe81cdDoLVO2ISDm6i/wCoj7bV/wBR
##H22r/qI+21f9RH22ryEjZGjCrTXS7URMbMzebdGfcnWaaKPWsxFW5heYi+yEXOhiAGZuhUiYGWcdBTdQAyGjCTWu6MxT57C0iaQm
##6M08/tKUX3uqLzl56P7S89H9pWa49rqA5FN8tHl62wJmcTPw23Wh/PBv7y7bd+8w/wBT8irJ/Sb+Cs8IzxcVHHA69qmNa7DuTv5g
##rN/L+egSTyVsv4dyiawUaLoA/tRhdC5xArUFfRn/AGl9Gf8AaUkDYXNLqYk96bA6FziCcQVrmsLBWlCg2+WPbi3ojZrawvYOH/ju
##VotkmJ4a95xOi1/0nfgp/wCp+Wm0+H5q9YX3Yb3rc157/WFG20uJtRu3TX4Lz3+sKUyy1jum9vDJWj+YaXWyYxmO8SBXHu25Jnch
##gOpR/aNThJnz8fimyemMHjvUr67xF1virP8AtBuWsw93/wBKZLGateKjTD/U/JWd7smwgn4Kd9lZefLgMK818tt0lCAd12Zw+5ft
##CVrbxYwOp1zRgFnuVIxv1UDZBR2Jp79EH8/5KGV0k157A40I/ROnlktNxvQj9FrYZLVdrTep+ikeJJ6taTmP0Vr8W/npsvgVnN9p
##NfaHzgE0FCmSxunuOFRip5WGW8xhcKuU39T8hsD9oWLAVq6nIq+CGvbxt6IWKwVc0mhI9L/hXc5XYvdpL3MMhJrvHAKVrGhrReoB
##4JsckhYGuvVCkjgtjy5n1c/BfSJPgogyQvvg5hD/ABD/AIIDSQciqt807LZDRwDiKDWCgH7y7bd+8tjlc9oab26mMe+pY261vpFT
##2u0DyTQT+gVq8W/mjDKXBta7qiZZZHAhwaCc1BLOayOFToZ4j/asgjao3a2J5xJ/ArWRAV9JvRWjAej/ALgo8BmfxWCLnGgHNR2e
##ytqxvCfzV12/A74O/wCUJYXVafuVr/pO/BT/ANT8tOr5yOAUFczvfHRZP/H/ALtFp/pu/BWj+YaC45DFNhMJY15o11duOx2bzbTn
##+JQs13yV27RWkPFLI3ie7AdxTIYKizs593VGyUpHdoO5PsNt3WVwPqn9NLLJZm6y47Mcyo7LORHIwXRXJy/w8TW15807wVsr9X81
##uRsHgNMIhjfIQ/0RVWZrgQ4RtBB8F8khcHOJ3yOSZBM8sfU1JGCm1D2yVYeE1Vp10T46ltLzaddNmMUT30BrdbVF8rg1g5lBtmY9
##0UY3QB96ZDNA+K4LuGKtLbLKJHmM0aM8uilE0b2HWZOFOQ2HNkeJHf8Abbipn2KzvEfqtxoEWzjV2g/5jsv+FVpBHUbE3i78NHy6
##wboBq4D0f+FHNJGY3O5Ky+DkPDZMcgwKuu4eRWGgRxDxPRBjPef3p22794Y50Tn3sqZK5Y4ro+oKn4rW/tGQ45tBqT71qY2hsdKU
##Cf8AJ43OaeYbeDl9F/8A5OTGywua0dW3QFHE3JjQ3QzxH+3QWvALTmCi+xQtO/vVTrO2y4OzuglRRyij8SR00GwRROYzp63ee5UG
##9K7ienRTNq0p3yGIOLOR5p8LbHg8XTRjk7Xi697r1OmlsMddU3d8BzKDW4AYDRZCGmm5/uUk8Ia5zaYOT4WQM3xdN0ElOMzbrpHV
##oemihyQnaXm6atachtSRQSat7hmi6Wnyh+fcOmg2WOMxsacWdO9yuR4uPE7roq3dnbwu69y+Qzxksbne9BOFiz9KmdO5a6cf4h3+
##kIvb5Kb1hzX+Fnvt6Nf+RWLHO/sBWFkp4QrCBw/8S/x14Q0OYAT5nNc5rMSGq7ZbLU8rx/JUfWGI/wBg/VCSU66XvyC8pA2vVuBV
##/wDZ9pc13R2H3hXbbFrGdXfqmztY5gPJyM7Y9ZQ4itFSyWa6DzDa/eUH/tK0kDpWp/RXbOynU8yqTxMf4hXrLI6F3fiF5by0A5ne
##HxUcrmasvFbq1LIBWlQ9xXptjP8AY1B1sfrD6rcAgyJoY0cgi5zbkvrtV6xSl7Pqforlrs4J+yVHNcLL4rQowCBrxQEGqktssRY0
##1OWihxCkhjhjcwUu7pUV+C6BhUNIA2zHIPAoskHgeqEcQqSrreI5n97dtu/eAJmNeAa0cKqjQAO75i9dbe60+fMgY0SHAupif3Ik
##AAnPv+dLXCrTgQqRRsYPqimyWuAIPIoMYA1oyAWPzAe5jS4ZEjLapLG14+sKoBooB88WPz5HoqDF5zd++O23exF2272Iu23exF22
##72Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF2272Iu23exF2xg4hcSxoVi1YgriWDh7CswuILNYNKNGhZgL
##jKxPzGawcVmsQFi1ZFZriCz/AI5xIXENGDSsGrkuJYuP7zg4rjKzCxaFiz71iHLNcYXEPj/E2a4guJc1g0rBn3rJq4lxlYk9l4OK
##4is1kFi1cJXNZrjC4gs/4PzC4guJZrIrBqwaFyWa4ysSf4A4iuIriWa5LhC4FwlZFZriXGFxt+KzHaWa4guNvxXEFxLmsnLhK4Fk
##FyWa4yuIrM/w1muI/FcbviuMriWf3LkuSyauELhC4FwfeuD71wlcJWRWRXNekua5rmua5rmua9Jc1kVkVkVwlcC4PvXAuFcIXCFk
##1clmFxfcuJcZXG74riP/AMJhoOSIaKDY86F5z7l50LzoTca12HXhUAJ1Mk0IhoAppLqVdyQozfTWuFKoUZ5NOuM3VR2B0bnGE0OH
##NENCLpszy0UavRXooG9muP7kDer/ABlVowWX3pgdmmu9y+qqR8s1QLiatXUVXE1cTU2hGCunQ0HEItDPgnXYwKdydK5ea+5SObGB
##QdEAOaaIt0DvQAO+qybxphigXu3fFG47d8V5TNSVAKqyz/BfRljZlV1nwHVMcGgVWBonyOJPiuN3xT3nMaIx/GVGuoEAXGiHcaJ0
##buWK1cWA0UbmVl96YxufNZfesvvUelqepVcJDbqIOal0OkeTRPJqvOVf0CZGHb3NRXL2XJMxJJGNUbvNeT4lxBcQTtZxINOQVAhH
##eorwdVGnNDdKbQHL+M3SHM5Jviry1jOE6KhcRoM15Ot1ekvSQMtdLUQ6OpT7jLqDhmhKM1Kqq5wtRAnp1xRuzDFVM2PigWSkhVca
##6BWYt96+kH4r6QfiqCYu96IRe48KjPVDxQaAMFwtTqgYI/xjV3CFRvCExFXH8JV5mLFRqbEMynBrsFxrjUZOelqepdL9HuT/ABTi
##W4nJYpmmNXiN0IkM3e5O8E7x0Q+Cbf4arhXCpSzh/jLVoNJpVB1/JEjLQWLdTS4ou1oxXnQvOhMaHA00tLskXF+JTrr89AOs+9aq
##M10VvgeCqTfct3dCpKwFUjeR3K6UTepReUeXnxV2MXWrOvivKNoeoV9j6jQ0GOtFdDKaA6/n3J29Un2D4k7OP/xBv//EAC4QAQAC
##AQIFAgUFAQEBAQAAAAEAESExQRAgUWGhcYFQkbHB8DBw0eHxQGCggP/aAAgBAQABPyH/APGblCM0Rf2PqSLl4JO3NUeoRKVbWGUp
##J3IL4NmudxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7id
##xO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3
##E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4ncTuJ3E7idxO4nc
##TuI1rtwbAOFBXkpObuORANJAwyrNAr9jUBzglRAG9z+fggNAHb9j1LQ9yBWn7Pt939kW+7z+d+yPnc/nfsj53P537I+dz+d+yPnc
##/nfsj53P537I+dz+d+yPnc/nfsj53P537I+dz+d+yPnc/nfsj53P537I+dz+d+yPnc/nfsj53P537I+dz+d+yPnc/nfsj53P537I
##+dz+d/4G+Sh2lWmiy7ytAy5BQHUergj/AG5oaun/AIbzufzv/AJ3SC6QRbAqgdYqE0eNMKwfIJhi/u+TCOh+8cJWNTscl4FLGobx
##8XF1pv8A+B87n8745sSC+iCJZkeOu2V7wqkd8jDupP8AJxwcN63pO+ox6x2+ocas7I+JiAT0bbk1wzveKAxed3kKteBesFda2/jn
##nc/nfHHFgFcUsTO2ruHJ3ERgAAMBxsgsF4ntMKXya+uONvDuMoCTsKqOQ+F6B0hEb2a5LFeb6svkMV1rV+Oedz+d8d26hYX+gliO
##jARdWGh0mmtB7cT7W4AwaLYvo9/0CMAKe7LphvmmkBR8c87n874vkQ+HrH8qCqvJdGpe+QrrrrCU7H3N/wBDTLsmYQcLRY8ULod8
##rhbuxOmOJ2sM7R6zEKs5WJyL85r253qNkBUU93kpkyj+sfN5DCuvjHnc/nfFy6gsbkfLNivY5ahhqbezK5ai0tb1yVqMG6i0R56L
##qujxat6HtQ7IaC9jXiS5TrtVQqrIel7cbe4b36sUToj636JG2+3YRVTCl6b/ABh53P53xjBVLTv1bCnSpXmDkZ3PqqJ3TWrOOolb
##3GJchqC8PG6Xr/FRnbg+OYdOBWNq7zk0Ve8n9HeWbZPdCSCoDb4x53P53xX1AMy+0ViLqQUtemB84JAmiNy52gDRixa+wesAgWhu
##ccOmUrT3hMB0K9XjXW63oe0rSw6IcS15gGFQhC3WuYNKMpROp8GjpMboUcEpFqqidwBXciGqHGkw6Ll9ohKfUg1YtD6iElE3Pivn
##c/nfFMRGD957TBLz2P4IHejwxr/c/wAUButT+RFfPcIjCLoFanSaQEvkl26iWoFiE6nECld5AJBWROHbd10FFegUcxkLRfWaPals
##4+moH5EaLAB6ZcSg23r2liWwqB2Im6hU6w8AT+YjYDdpoevSAXpELBj1J1ntGYZSte4h7C0Nz4p53P53xQVN1XsYg7Em4XpKHL6V
##FwCUK3ICTYg7pew+RsogfQXAAABscikXZeVeqU2PyatuOvDohXfpF5sfqcpHLHr6ShF1RoXrDgwtq/vTVBPiXwasEqWiKYoTjv7u
##3HVKmUnvPfU7E2GAlklVnQ0CApsXvwVBd0qLhWClTZg90hbYpep+PxTzufzvifjRC9BlGhWkOBQIKDvBxuLqdiEBqfWS/Yp9eOZ7
##ZkviHLW1YeACgJ3gUUYOS7xnR5RSpUnWZsooB4I7S37TO0v5mHQ0B6jl4F0cN22IN2e5OxxSWlDvUs/HMA73D/AZerdmy6/pEI0l
##/A2xtiJVaQcgdGoLxAMcjXyZbsfFHzufzviA5RjrmEKE7vzEKb1iWcGYUlnrr5gJxkbepEvWMxBqssBN+6j/ADDHo41hkQC0Sr3M
##w3ltyUWhL4EOnd+Wa9pbKDqFVX88HLpzdiMnKkwvKaSsoNWHGoFNKNYABoYloYml3VqnY2IK/wAuDmclQ5j3GDBWhD79yVesKMa1
##dpveg+vdlKqwnTZw1Eq/aFzoVOR+I+dz+d8QwPZA1XWWVU0OPfpO/kb0LY4AnQzvOZJiu9b3hSpNxWB3BsUflFjBYFf0QSwFAbc9
##4dlXrUNDWbHqGUOjHDRQ9DhmpM2Ip+qvMdh7QyBY7r2jpZ3AOKigL0OAZFQAw1wVjG0ACjSKECtXaGBmrkMmOTq7p7v4lRZdTT6M
##904SzLs7dHyI+8dmfX2ljQOrgCZxNhIiSue4yofwfQ7fEfO5/O+IshJszsYQVxRMOwsj60ehU76QMuDr9b/G1xmzrPS9r53rfuWp
##Lc/UWvAFtlvTKTuwRszFA0afSK87QYOiPEYyKYEtg4uuThWHLdDdmy6l1Rq+AEAI7MHQJ6K4W2YyjaAypScqBsVyok3Y3EllrgqN
##dyjKPimz+hEzatTr69YdcBkKfbCt8S87n874qnjlthKXKauPUOPalDc7DaqiEgmBIu7CNbRYnLR7yhuQWTRt4674IYojfSAy6Toy
##nc5kMbSVM6wNKAHRqbR2bF3DEFG1Y7Q4Gq1MXZqGbWErQXu3gwEmqdaXbSFoO/CrN4DugYXu9TKWj7h6fo3YTYXsqZ5DIeTpNPPw
##fE/O5/O+Hdz5EfdANnobnNQkVC1K3IlX9p0S0/HUGzHFFwSq0LvHXsuetHKgiJYxwtuqRfDsK83OzpWjgp3Rjvh26ldCQjsUcOxQ
##ZvgyEmoy2zetRfAjyu5KKzDDoP0qQoTdOb57zT1qE70yfDvO5/O+HZ2jCSKryJ35zqfSMeuDCOjt3DOhkivyJvfmNvX/AItOaXR+
##sTfCv2n0sfxxX67+GWfiflFamTfXgPwP2h+b+0EUApKuuvJmNPVfJigI6Pzph0R9+Uld7PzYL6Xl/OXlLiDfo+Hedz+d8RLKdrV4
##1mW7MpsdeV6Z0d/Qz0qN5SAVZZfIREyjLfqAGa+dQSPq0RDvcEaietYHtwpO7+m8dVoTQCb4R68Dsk7J6sH3PYge6VWtOviMFe6A
##RIDbZ+cOTebLs5SWKsGhEvdTqdoFrHTqqdac0T3Z2eCa+H+dz+d8R0gXWmFkFQGhwz5oG1NtU1qHpxAgLHZlVNV9F6RE474Rl9Tf
##X30f0dGKndAw37mWpFZxd22Md02RgfsCALMDY7PWUdps3Ez8mVFupesV6RTvwADYgxcmzDW+mOi31Rl4qGrxNph7JFGgUGlvxLzu
##fzvihdGAvSCNaNGrXgta8XNczGFojrbtceCyXypN3Ghq9iCmhUfBEoYMvQgx3EiToIt928vBv/0luqS6nMujDgpZaC3tK7gtbQSq
##jwdt5iTV3yPvy2deDyvKihhtMwaep8V87n874Zjo6gtASlFQNhPoU/om/dudDGD5r6YbZDuxAtCduSiGjEuPeeDHY0UtsHSUPR1j
##3JxvY2noa6TLwNP4Zoz84dSF/J3M17FVcviesQasMAtq7pRB6YPE3vS+2dpR8n7cWkLoXgE6lgUo2qXxWF9bqHBLRs/Ry8btV9Jo
##x8+/wzzufzvhl5F4osTox7xw+YeQAC0LDWB0tgRFWiUZ4fT13BEsbOTt5QXBIA0AiKMXdnqgi5vzEFayA3Y+nIuAL0hHSFvKdRLw
##kAqt9IR0coWMwZy4rQlKMR7bxJYXUGCWK6Zigy7xPTOwj1ZSW8JX1PmQWJL+yYfOYhADOguJ7Da8WH5hstzeO+63UDCelhOfU1Y9
##UwBE623Gv8vW+TCkoHoHwzzufzvh4HBVCozK0g7RUqYLvUesmazDhAtaI7VVZfBQ14rVDULIkenOT5YqVfcFFqUl3RM2AMK24UUO
##kpGvgwCI1HeWbDNVNXKNsrqE7Y6sxkxoVcnYpAsIxRhMgyvf8Bn7cCZw/wCcIZGQRHRm8SJH0Q3WPGL0Q6rPR/19k0HMtiJGYFNE
##QWQVk7cAIFsbkBs5M89HxDzufzviTZq2ugEpbHo+nHAbRSGn8yzw1nUl48cHQg3WeHAeApUt1lod8pAQ0YIVJaongiZQYyWdLmUH
##XQpd7VPUgmHMYaXS8x0a9R0mrO73LT78Fi8XPsn4z6PvFT4JVBZD2TPiDoFTw1rWdtKDfHOqIGrrLG7vs1ehl09IhTYHn/cfE/O5
##/O+LPiwaZKgAUYODiLEOmsX2nrlYJWpGej57HIh45PWIDjdVi9RCo84txiFTEzN45qDTYlfwVoVLkixEEslJ0xHNMHCVWWXUXkzZ
##O7E8wTdAephm/I9ckrwoH7wSnMKpjm0VaHtAc1FN+st2DPAMATvTt5oV8W87n874XWJX6DvLvX92feCu16hFOCrZZqpNdVROrqLv
##KDZZp+gglOSOdysHxNOlAcwoyWNiU9WWt0MEdwE4TbIZuRn2mjTkjrUSW65AFmd1GBDZDMafSS8YtrrK9X4eXTS8nRnUKSqdTX3l
##KaM4N0WbXr6ynq9LmdIHqy0wmtkigM4GMLPeiWPBs0G2tWHz3VVPODbBkBRU+iGT4X53P53wtYzOwyupErSNgmEr3hED+W1mwE6b
##cvKfQD3lhpF6ocKBobOr7pgZIm/XjqtZQqsh76ZtTpFtdw0ZScxDk5UBWGaYQadHBST0MH8y4quqUR0erhkZFaja9TLMQaD7oO/R
##OiV2+kaaCbIW+p6ntL2j17isiCpd+l8phmtT2Z+cS8UBXQjC3MBTCOO7kiDDe4xqi7YWvMqsJ0ZhSvsJqW90Povu2KlqmI0j3GEm
##SavwLWoegkKpLY5zFOOV1oqoqIyfDPO5/O+J9v6C4dO9hRxMaztF2odxPeNYT1SWDs4SxJSRzylMFuH0npGjt3mIKbbWYWGNhMTQ
##6/Ni8ckdAhctfpGc+0dYEScWqakXR4mO2YbmOXLGlJqWOzUzqWw9TgGVdypdnP3gut0j5TATZ38+0tHQVH6/QzHeWt/WvHuM7JmA
##1fx3izX9qJllHuSxwt1WVWjxm8JobsJ4mj4l53P53x/UXe9JR+8MoH2ZNKihACM0G/VPMmYgBU6erzK1/LbvEzlILYqTslmd3omY
##pSo6EcsCEpSz0mspfSaOFWGkjghLYuHKhI6qmWKdVlLk6+YHC/jfnc/nfEEqIvpfAC66TqzTtylnC2R2DVZgXC3bKcccFAKBqHhQ
##dVNTIhv14vvXxMndmJ2i3pD7tuLlDRkbYjADVVMgg6R5UUs9oUidt0gYJ5HaWbRV5UyA/jggV0mDaWIVXFXDDTgWIL0WdphrXQqA
##gG1X2EDMLbads4Igu8qDe6vMpl/WuXLPTDCA7tEQeVvVjbiiKXQUXdhEgrInxPzufzvhe42movvKzxN8JyDqIdS+uKn+7Gsyjiz1
##FKKW2e6cHHHQNkmCp0oDO7xbvJaG3rUYv3Vs0qvBRw7itCWVS1qwlUK0hzUbw1S4LsuESu737SvI2M7BKxeh+ce5rzN38QhgTtqO
##v90aRak0SkJ1mMaazPMNoGmasR10IiyBny1GAVw230mWWL5iQvPdS32iPRVhmLFEKUcSWSmvAu8exCXrRy7vt3pThLTSIVPyzDvD
##J8L87n874XaejcyhwXtio5EFod6z+iHfbsnylgdsFPMYDYNvh2GYJZO0Ah0i0tA8YsFFYtxGx3lPK8KaOttXtNoTl6EI2udZyK9d
##3QUXPXLLDqzGdGdWMatMCVjQ6bz5hEUbjVir1gmtz7irQk0Atj/NDIPtKEMwH3rRV/pgyNY3I5Hr0CDp5qD1+Gedz+d8VVBO9UtA
##ntd5gvQJ/omNH6B4nef3ZQr7tYafoCO0VJgLMBDWLUbrQaRVBWRBXNU1TD0f7lmCtKLhKOViK7clVnjXUJyMQtG9RNUT4CBWwBaw
##7GxKqmAA1YcMDGo/tB5ODBpMhCE5V6TdhsWSxPvCc0SpdlrDARO+OrUKLB1SKB0PQ/MjQp9DC7JYfFvO5/O+I99NKoCFQ17TKKg2
##WRYEar2No7jvQPnKF6CMoSL73T5EEHeMnEWDvNdD3nq6IiFVQ7sRFptK8NX2CAdjVOm649IBdho6kZH02NpX1Z3J8TPGrhuV+hvR
##ERnSV0q7svTBpFFLroIcUzTbtJrz+Ma0Fv1hRWL8xHSPWZCvCdMuKdK2FyyvXdRT0MueSdkuOo/5kId20yF613QShKwjQH4p53P5
##3xAmbXBE6hbh+vDzKIW4FA0MSrxfRcACgo5A2BWxdDpDaolGKcW+IRqGN8cF/OffSlPUtdat3Me4KFumsox3qDduqrl5TR1h3t7H
##eKnV6xo6Q3rmbwfKXUTEuxkcBM+j6pEweqRhxp2ize8ckBVa1PLeLLRne3QBhhH5ky99lwGn8LCpVxVdfXltUtTpIzQi0Wrhh8qC
##m51ifjBnga/EfO5/O+GU3QUF0do3mnQoeJV29juuBmImEd+ALu3mhXKD2I8wrgDcQGdlYVCJTqdJBKksLXih1lcKi4bgiBu8SaZm
##8O11MLDzsdOGxQGk2lwrVLIG329CskE6ApbhyFGzJidbHaNe5iXI110JRT0NfzlyA3LlLdGZJ2h9TPi+0SxHSN2N2QhDoKDg10VA
##vuhFJ6rlJalAsZqImDPCx0DEaM7vMrMuShqV37yosBXpfwzzufzvhm7gDpI4NBvdC5Ns1zg/X2HymjYcQSIz2k7wOG3qr32gOi56
##q9X9EgVi9l6HFyujdmPKtGNp6Wc3pF1wxqjWRsZ6BdeIwVG1kzeYZ9JZd0NZb293hoTL6k4ZmkLsHhv78t4tjlq+s9IMOH2meE3q
##/QSVh0U/OYIoM7UCwOgNj4Z53P53xNg/sYcz1/r13YF2sC2YxC2W/wBMxtKYI2i/eA5LxMSqfBaLQraCbQdEaJagwRocwqJ68w1l
##funiYD1ngEy/F25UEpLJ9aePlD+FoNj4t53P53xHFoLFkUX/AGpjLegIkBlH8bZ6Vaa8c9tVIFMEaUGyzTnZBWR6I9PfCVYvSHW1
##rBSxYZoGVxModDiIoY0nXfOakQ4XjtlJ/mkeDopl2+IXEuoazoBrD7OY13XiYp3sGN/iXnc/nfDtVny0EpGzkcTKyIlWJFHVtIlS
##rB1eWs3Wrz79IgqBkLFrjdV0lWNArmZUzoEoAAVkhKiImSgN5V9pnaApLO4QAbZtwEhN+trYlgUXkU9u8sWGEVZ1gUyXH0gG3C89
##BNT1CYvQk4O58D78Tu0zo7I7LNHCRmgSNUevLoScRmFYOgUHA/CdkSkunZ9nX4f53P53w7ElDbiwVuye3WUko9zlDIK1XBDCr0IR
##/OMkBdaDoQULGAUHOlkr6tVyYLl4ySsjRyjGSuXd8Fjo5DvNlYl0wLEDPAafErG1muP8RqhaBEHV7iYiRYOThMZ5V6zYE6K/wSwJ
##dtzXvfT28h+l6bj3mVk2hu/oOqaKvZGHSQqDrG6i4fDvO5/O+HAyrRNgAAoOnMmiixi71mBQyBrLHXPp0/SU6wTtCnRixwB4W8LF
##x7hSLQrpGbK9BCpArE3gxGVHmusM47sgGCCNiU5oAoMmJo3QdV0IOrUGxzGE+qdXBSTDP9Tgq4LaF8wcEolZAzs9IqQ720QBVjuc
##gQV+lTA5D0Ao+Hedz+d8V0lGIzNKjwUc43h2rsRwtdEB9TB+W9OvB7gAsbgo76104WexZO7EWGr6lZ2sb4it9VG1gPxNd61JRsEv
##maiLfuTEIv5GGG5A9RhjMGQtF6QMJUFlPN64fRKg+0FBEzvzXEZG1oRd8XpczaOB49b+EspL4l53P53xHpcq2sadktE42lbprXtH
##Ab1oTPt74plyEJY8tF5WqIEFJELwYDY5a9O9s3lzmmulzW5F6qggb7yudoeO0AX7QnVwg+XBVu9Ubw91d1O/6OccH5OQUXYmmVq7
##gEGaDjnnq9u/xLzufzviGTeanS0SbV9D0JpCyY568MRDfyErzknYHdhx6tHlczJUQeCEEqab7dGAJug4hpH3Z1gVPK0mBXqC9OGw
##NLVYXaGrOvAbpbRgJk8qpnjQQ7W/nwuGo79xjNWz2xX6Io4dTCB6mpuAu7MesZsi5eRehqp6Tolqhaz5uDjUHVPiPnc/nfEBfXJZ
##qPWCiC9g9oFFHARKMPsYIFahu4dqKpLmTIwljBumjHzS5lb0R14B0tiXCBjPSYBocDgtirvoRvNzinsY4PWmidEbbUj01yjGStxM
##FpW1tc2sEhaIdb3OnBo96hYxWkbVSrvjgTO1oRgU3pNKvQTFLo3MXUSuN2tdpYalaEPWXJw6LfETzufzvifjRisDJcOwmlQL8qQB
##CHshrB2n95BIW7b7nDe95fIe0Lgr1F2hKAqBscHHpYfaC8V02dYBgDPALiEPqz/E9kvqPBfrYlWynR6oB+i0OwjZK+dOqr5PGeA+
##WymwNtITWPpHSq9WCBVbEseCx0esde9Bm4PAfiPnc/nfFFJW399yYnSDinU4C1S0YImjmt5ovl9BM00jA0kDEt54NbgPXW+KZYjV
##ByLEq6bDpU0zKHZf64aj1qTBblX004ODMbMqTiATR5tXJy0Eal2Fsrj584eO8aIhloN5R2/d2jJrUrXoWW9BwUD1H4j53P53xTuM
##D1fWW4W6T+oZGOkUFbBaD7EY/lPqu/aFgCrfpKPntZTXXkWumi7wtB5VgZ1uaC+KiKCnGzeVNqMolkG0cBYOjiX1HJThfSGDoK4K
##xgjqWZZYsQGQ6PFAnvqkrIAAq18fQ5cPHeNCjY0x0qrdiKgr2n8Z0TpwuODrHQ+I+dz+d8VZCB2YtSW9YraXUYtFuk1gvR5mZ9I3
##6n/AvKdxCJRWRODIRMIzvClRfOllMSkyypb5YaysUezkhNS8vZEg/XeBRXDQPFfEfO5/O+MbfrOZb22XobsowCvV6/qefh5E9Ca/
##pFBUWz2eN8Pi5Kcyry5Ru9eddi+QjoaHOxAq0JvF4PiXnc/nfFz4swurFcflE20tviOQSWt4v5fo550WsFa+YyCIi1Dxo+APnCZA
##KKumjxp9iz6kuRpB6ciop1SiAmHcs40hzsmpFV7hynTD1tIPfqr4n53P53xdrUzBtAYpoVX35GLNh12EdV5DebWEjsfdX6GYR1Z6
##w6l4ZPVxwy5PrtL7ejT242pYXt0ZYavbWHIbTlFdL2lpQ3Dg5epx67xGlfRgLu95r8euU0+Kedz+d8c7TV9diYZ+s2ciwA2BqiXe
##nJdcXb6EvHceZnG6+lxzDqFejNl54gEbPGT0XmjC0t4zjrV3PoNIZ325GMkXgm274553P53xxtMuywvFQjv1F29uRqteWQkTfhHX
##HBF2PEwu8drhj04+5DMba/hOTdoVNek0DD7XJeCy1MRRDq0a4zXxzzufzvjijaF9eQLQ7TYlLa8BK9nJq7pYlPl0vMFB0OOJTTv1
##JRc7N6chdmtJXp12Ka5EBQE7wKKPjnnc/nf+AtYKWXxKc1105N4HvY0CHF78mph9GzU0MHzY5AICSzRp0lSYIZKf/A+dz+d/4XDE
##tC7bMyLFRderyKJVC+jsy+vp2Xa//Dedz+d+yPnc/nfsj53P537I+dz+d+yPnc/nfsj53P537I+dz+d+yPnc/nfsj53P537I+dz+
##d+yPnc/nfsj53P537I+dz+d+yPnc/nfsj53P537I+dz+d/09anCrehwWgVrI+nBaLdIJELEseLjWFBSxLHnFRptYdt6f9VDJCgXM
##pEBLH9QRUEs1idnq3Rf04Ze8CyZrmLmeRmjUrQQyYgmz8mi4dk70CQsRrRQEJKIWJvy7qhoLrWEa2ix5WhxqBX24+ikK3zhnTngC
##uP8AQ4vLBD1IdB/6vO5/O/5azk6DutIRRVqodI9bm5TQ1Xt2DzwpLbAfnO5BVGld9vdEIpgWp6/Z+sFIaR2fzrNiPp/PMHZJYcdB
##XXrxsg3o0dndlvDcI7CEbsDga/0n+Sj/ACUIaBNCqB0411K18uG+pqsBvtx95R2jBS314Uv6sLNZmLepl8A1Ja1FvSuAWtBUaCNC
##hYLbgYItDn0CYEfqr+UUZ8g6fblIUoyrtP8AJ/lP8n+UCuIHDN+jOqih1cfdPsphOLo00zsmoHQW3pBCCsTcgmhFqWroH9xVGaxa
##m5TBctsB3JVkdUhzFB0MI+0QiqDVjrB2JuX2hY5A6ILz+1hYF69oUax3XL8dpUF+ytuqfnfylnfa1cKfaLWs3Hh6PVKmkbM0N32f
##6jipfW7Ropo3lEKmjApWDO67dDtwwm+6IZ+Wfefln3nUXNNJ/wARRPyz7z8s+8LPeiWPEgcjWpQT8I+82NAGnsnYs/K4CTNFl5Mr
##2LsdYvdo3oRL0Bgguq9z2Y0qX9Awa1mq4nTqBPpTj4O21sWZ09o+kWVigBn5xlvK2Lc6+/8Ay+dz+d/y2PlbstDT3jNNyLhk95cS
##Dg6ae0eIaUsyT7xfdiwUepPTqxn1d5aQxByMB9G2QY6HzRfSb8JhZqahKPWp3bwwL06sp7wfM0UeLmtfUbSw08mrX3n+L/Gf4v8A
##GV2Lz/p354LBWZ1iusWCIZWWvbTJEYRSUubWS3VOFgdacv79kpZ1pZbvB+T3n5/pwefwPx3VPy3SUY1qFr2JoQgiuxvSB25Vt+Ws
##Oe1JzTVdT+YGmAe5fIDAKKR3lVqSm3RlMlAJFwbd5onEy9Af3AcHmi6cYd/5n+i/mKes1sB7xdhiC7uvA8Qs7j+UMRVvf6h4E+Un
##gy/FdE/CdcS0sIvWY7S9aK+Z+UCHQZ+k9Z3HXsmBgNyZsxt9ZbyUt6ip3X5doym255a/efkOmFcimCiu7Oz+f852fz/nOz+f852f
##z/nMb/ZBVV/M/EdIVWFA6K/ef5Wf5WdQg1qv9JUVtUdyf5Wf5WKHoC3gFxW8tjfpEUr7OziW6nFxah9Ln5P8IT1++GKrp6xKc5+N
##JboyqKbE6d+TV7T0JTvFdYKNhldGXq6nAU707kFL1S9W1FLpq6EITcF4Jlrra16f83nc/nf9CJce700pDSCz1+3Lve9vdttKT8DD
##HoJOmIg8bFmK1FPuHT7zCGH3tvZL9YBa6f243XXah4Cg7PDru89axLYKxu4P7YmdVo9QH0haIIRLRYajab6Zc0Xfrx/J7xAVq23Q
##Xr7cPugFo7nRjXh9gIe2zPiflunJ3yIaK59j7QM4AexXIWmEpgf8KT0fmsPk+Ruc384rnEVf2Gai1N7Nsff3llHQ8worWg2Onuy5
##zT7/AF/j2jBgLFaj/E/zUF8KFtZwJ8pPBl+K6J+E641WLDAl357fUFq94vpQBNDeBm+Ec5Xp7wWmwErdv2e8zzVGFN69tJcnhMrl
##NgKgBMl4guZA6hm/tAe86jIgRUEUw9ziIEEdoNKqtA6xZsuqmbr+JTTdEdpC5/gp/gp1JDcz/hKDZqhsT/BQyygKevIRlthyxjXE
##/B/WJdFBYu6/iBUu2EHLLn46TvkfAl1xRRVgest34HuiHCUYUFf/AEp53P53/UolFoGqiUe0zJpfWGx6cguGWA0Z1nlvq4U7r+K2
##lnNuerUjazYOlHOE7ca1bQdakNos9jWLii7bTUMu1+Ae0svd/df3jps/JG3m444o4VbHiLMizLpnxBZQlaGnTgtqw5GTKs+lT8nv
##Pz/Tg8/gfjuqflunFQqIa3Oh7spEH9L0c1H59j2JLuWuvHxD51SVj7TQl8NUetsCASBS6TR4Z5jdAXGgSqhbLpPzHRwJCKZRcuJ4
##MvxXRPwnXMh/7va3hX7mgUXdvfttHq8UwK6XDCfIXtGHnVtdNNGq7R1R2mHvrLtOyM5ejiMnRhrTQ+vCt7qwVXtfK0001bssw5e3
##ER0AEer3fxEKLVC7s+48MgQVaYib4Q6Q7+r94TdBQdOFoKGz9WkxdQEdJ/E3N0ymNOm2hP8AMT/MTV2HU1knbg2zXioK9eoZ1Zfv
##Mjg0XKBs6ry/9Pnc/nf9Sn4PomZsKXg+8cmrgin/ABPw/WeW+rhRTywMI7fvDqNA0CT/AGKA1n+an+amN7oKFB+0SGpRzbczVDcv
##SXvipue8D7OC5Olt41bCnV/QfPh+T65+J2cRa9J8xLaWWKF7p38FOhh3fd6zv4PDBhrUz4n5bpxFX15PRs9Oel66vlBAtRk6ksKz
##0oPy4WLe8Wn8+06RWPxvQ9pVsTjfnd0vUxIXgg8d8VIu2hqwgzKiwUVWgmqoi1hepnCY9C9KI0ytVqWk8cPL/VDHxShaXCq9N3XL
##X1Sh1dkLiFPgN1YOQALPr9Yn+e/iYgPoc/KIwWhJj5THBgFWHpPK8gYVFce96O8quLK/P6d53g1P6H3QxjgDd6HY4oJJT2ij7x00
##ANBGKg6dk+8Yb24K9eon+VhKJmhVf7FhvS9M7GFcRLsKSJSXOunaVZhQdJlxDCrN2YfwdB/0+dz+d/00+ill3VbneLMJt6JR/sy5
##EdLDD+fXh4lXiyBx6yns8zTK3ioNC7Aq8teK49ZJR61GG4y2PZ+jCwJwoW4khPZBLLPTgBQA7QcArU0BLwSRDXq+hKe2brb6nSPI
##ui6M/J9c/E7OJO2nOxn7EUehfnKeK4efwPx3VPy3Tg6tBZ7S7pX3b2s250Ruv0L9E/NYKbH1xKJUR2hkOv8AcuqTC23P7TQinptG
##dTNunU9UGyzTgkbIRvDVEKk+7QGPn2jy31Ete88pAAAiXGXLV6icb3IEdGO0CWsFI0xF5EOYAbr1uGU6ZFb1O1RIJCaxp6Q51qK/
##u4l4rBKZOk15urRFIos1erPlD54DTA66MKBvquXqj1GkWk7nIyYlOS9nY94Z3stvZXv6RhlFalOkFnvIljzECruvG6n2QdAZW/c7
##M/NdSeC5bzBfKLzV++RVcK4S5AvoCA39x/6vO5/O/wCi3j0SAJssRrbGneq08Sjlq9xX+pl7Q9CaJu4aNHGk/D/NEvXi3vs6zKsQ
##etHJ0L1aBYku5ApdUb37YlSBzLGm/tPnztDdcBIJ9jrfj3mPOytex2gJvnx6neacBalboK1vKFC0c09IMeqaKAvjQQWmND8PlAup
##gdA4OAhuhiEQjgKUtbesrNnSsOMZjeqzrFMXwJgtFJGZdglnNhkwV8e8p8sDM9pFSQXsbzNm6Yw3IM3k5l/xwDMD7Hc7RUTbWodn
##cgLLf3uDMtOj8r16yyptRx6iF0QdKB9CGP6/9FLS7qg/md7wC1rUMu2mYM4KAupeAuq5+T+Y90YP0NUpAOiK9Mlln9rzEQEWiW/D
##tKdV9Ua+h+8s5Geh9oEukJiHfTrUOwCf9hNcgNK+yPMxq59RnrwuY95hVch/qmnn8gMnvHXi3N1cYro4g+x/M0f0o+/mMo/nLq+J
##osaOiZErsr69Yz1Gy+r/ALlEW1wzpkVDXqZBYNFv+7gqKZUFuxevBmIhSO8yDLGxEHZlMTDBNcqsFAbc2v49hmNJ7AjWfA7zU573
##/wBfnc/nf9FGXgAvrApFoCj9Ba/5w+fPRd0X1/QNcNDA9f8AizvzQZ9XJRd1nr+iXotjRJ2w0P0cuLGyFjB9nQKAgCgJ35kspyQw
##UTEr8RfQ83bm4wIQVAbH6wQ/UpjntDX/ALPO5/O/ZHzufzv2R87n879kfO5/O/ZHzufzv2R87n879kfO5/O/ZHzufzv2R87n879k
##fO5/O/ZHzufzv2R87n879kfO5/O/ZHzufzv2R87n879kfO5PEwzSm+uYfR7UvLbfRjdDOnPWfdFAOiP7EuqL3moS3I+hDaj3lasz
##rH6egJrnss1Af0AtF8+DLq31IDUT+lYjUJ0b6k0T58G0D/7izrNAXvPsVB6K+03QmyfdiNKe03Kek1Ye8VdV/wCca0mjH3mhQHue
##pN0fSf0EJ0URvPUmhQNM8COj/wCldYD3mrfPmwflA9foTdn1mwPeF6B7RHR6E1T5s1Jer8KA0WaI/eD+9B6h9oDV4uz7M3Qe8Nyn
##tE9PrF6QH0+ZLtnz/wDHWdYjr86Os+dE9sR3PtNkk3T8+DS9ARX8SK/lmoL3lvX48I0WAafNgekgN8B2PtDfH7Q3m94dXlDeidN9
##odce0E/rBf5YLpANp86COj8RQ1ET1+bEoE5Jf0Y917R2GjtyVsPnHZkp0+0X6faK6wW1+fFdfnS//MhaL5wLSYKQGAX9YdD8kOv8
##kOl8sIRvR/2pb/XAdxH+9yYa9r5Z2vkn5yfjJ+Mn4yfjJ+Mn4yfmJ2vln+bxVv8AYnffOU6o/C5fp+fJ2s/4Y/1kf8iKb4v/ACxX
##WBTX5sU6r/8AEubtp0mJAGOQY+x/cplWuv8Aqf4P9z/B/uerbauRmDQEjQIWxU6QDbHUAKaN+J2tdrHpDr6wr+3xEnr69Iz0BUrt
##2OGyOve8F6UIwHAYwTThMDbg2qsLzO580SFv5pQeUHSdhCsCzWn/ALKrR9U7GCzq1ztlIvLg6sqAU4U0ihwQvM/IZ587a3PyGfkM
##OrM9Zc0WrxwFES8PpG+Fa0MxYsO4m8Tp6RcrZeyZEA2dI+olUwhaFd+25Xy1HSgLhuIcaNhAu1su7uLVZWp6yhpuv+IFYY9a/qKW
##q9U/qZ5dTZ4hapY4O0ctl2agW40tekX/AJEF3Wpvt/7Qd3HQieQyzENID0NQegmFPtwIdAJ3XyxJNmtU7r5Z3XyxIUU1+0VdXh9b
##9J508Q+8eKRgN4JdDWeG/SDTZhmN5MW6xw0Vv1mtiuGiqlMoY3XbvklG+uhpACjqxA8lWx85+QT8ggFu/wC0Zc28RiyLgmAB3esV
##630hcRVbescLlekLEVsP/Z+hnfSO3dYXpqB9IHWytfXgxJSaMLXr0YUkGzrPxM/EzRg0LeP1v0hyQ1aJohDONY5OEZ8NCdZ9V9JU
##0GtmLaxl0TU86KE1e+pIyCrekNhjRoy2Jd+GNE6GHFrbPqYynYBqU2V+LlB90/E7x0M6p+Qw8J2Tzv8A2OFvvT22+88yeEQd31to
##1/4CHC/qa7czHSA0K7TvPkTvPkRHFpF+XH636Tzp4h9+G0zHW+Gv655OLbFiKzpEVBHvPo+Pgv2mtLqbswX7KT8nvPOS60n5HaMr
##lq/OfiGfiGOiVhX/ALJrig0s6SsU3Rg9bOI4t6L4ARw6O5FS9TM7lG19IvQ6MT8on5RHYJBh7cUaoXn2iUvUmy034NCtl1SFe6PA
##+Xexa+rJpGG2sIpvUmZL1v2ipBe0xJKpxK+laGU9lC1nQ/plNUGlk2XRzwJgwGWJ9d68COrTSAPUX7DhAgOryorSvV/+Qb//2gAM
##AwEAAgADAAAAEPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPJt/MMMMMMM
##MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMPP/APzy+fzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzw9fzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzzzzzzzzzzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzz
##zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzy
##jzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz
##xTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzhzyTyxTzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzz
##zzzzzzzzzzxTxjyBTjTzjyxTzzzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzDzjTzzwxShzzTyjz
##zTzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzxjjxzzhTzzzyhzzzyxzzzzzzzzzzzzzzzzzzzzzzz
##zzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzgjTTzzTzzjTzzBzTyDygTTzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzz
##zzzzzzzzzyTziTzzjwjzyzwSzziCiyzzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzyjCiwjyzzjRyjTyxw
##zTzwyRhwTzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzxzwRyDDzxzxxASDDzjzzxwixzzzzzzzzzzzzzzzz
##zzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzTzxwDRzTxzxxwy2FbnnzzTzzjBzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzz
##zzzzzzzzzzzzxTzyzjTzzzjMn9BCwq3xhzSiQzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzDzzzxSRxpP7B6
##K6PY0ZfzRwTzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzywTRjjyxjyAtG9Aq/N527RTjDzhTxzzzzzzzzz
##zzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzyxzjQSR676589Mb35j+hThyzzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzz
##zzzzzzzzzzzzzzBRhTTzxhzzhR7psLjT6ivDzDhSjjiTzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzzzzzzyzzy
##UoOT+VVpjCOixwxxzzzzzzzzzzzzzzzzzzzzzzzzxTzyjzzzzzzzzzzzzzzzzzzzzzzyzDzDwTzbpf8Agljc6GLd40Q8c8844888
##888888888888888888U88o888888888888888888888c8s88w80QLNZEsGlQ9GPykQ4088888888888888888888888888U88o88
##8888888888888888888884oEQsc0f68PKPM0EvpZwcssc4888888888888888888888888U88o888888888888888888888sMsM8
##w08csMDmXu1+POksc8A88M8kc888888888888888888888U88o8888888888888888888888888408w8886PV1oJ7EoM84M84888
##8888888888888888888888U88o8888888888888888888888s0c84Ak88sCX8X5gz0Gt84U8scw88888888888888888888888U8
##8o8888888888888888888888sc88M888484sIw0wc08804Rww3888888888888888888888888U88o8888888888888888888888
##84o48s84oY88ckAs88803CEjKx888888888888888888888888U88o88888888888888888888888sM0g08w0Ycs488888cMBxzx
##1F888888888888888888888888U88o8888888888888888888888888s0s0c8Y8UocY048M8JpS3IT8888888888888888888888
##88U88o88888888888888888888888888coo888888840I088MyCSGV888888888888888888888888U88o888888888888888888
##888888888cc808884c484c8M8tOIN8888888888888888888888888U88o88888888888888888888888888888oc8A8A8s8sA8M
##U88888888888888888888888888888U88o8888888888888888888888888888888oU808o88k88c88888888888888888888888
##888888U88o888888888888888888888888888888888888s88888888888888888888888888888888888U88o88888888888888
##8888888888888888888888888888888888888888888888888888888888U88o88888888888888888888888888888888888888
##8888888888888888888888888888888888U88o88888888888888888888888888888888888888888888888888888888888888
##8888888888U88o888888888888888888888888888888888888888888888888888888888888888888888888U88o8888888888
##88888888888888888888888888888888888888888888888888888888888888U88o8888888888888888888888888888888888
##88888888888888888888888888888888888888U88o8888888888888888888888888888888888888888888888888888888888
##88888888888888U88o8888888888w844U8o0488408ww08088wwU804w0w440w0Ec40Ywo8888gbt04w8888888888U88o888888
##8888csQgQ4EkYs40soYY0cIU8gIoA8UA8AoccQEIMgAgcYQoc830hU8c8888888888U88o888888888888EYIsQ8YIUo0IYQ8888
##8sgwc4QowIY0cs44U8Ikc0cgw8i/BC888888888888U88o888888888884UUg8E4U4MAc4UYw8888440AkoIQoso804oU4w04k4E
##88+n7+888888888888U88o8888888888888888c88s888s8888888888s8888c88c888M8888888888+d8888888888888U88o88
##8888888888888888888888888888888888888888888888888888888888888888888888U88o88888888888888888888888888
##8888888888888888888888888888888888888888888888U88o88888888888888888888888888888888888888888888888888
##8888888888888888888888U88o888888888888888888888888888888888888888888888888888888888888888888888888U8
##8o888888888888888888888888888888888888888888888888888888888888888888888888U88o8888888888888888888888
##88888888888888888888888888888888888888888888888888U88o8888888888888888888888888888888888888888888888
##88888888888888888888888888U8wjiQ4+x88888888888888888888888888888888888888888888888888888888888842w+9
##DjiRCCCCCCCSAwBBu478zy288888888888888888888888888888888888888z9+z47AABxRCCCCCCCCCCCCCCCCCCCCCCCCCCRT
##TQiAQi2y9/w9w19y+4064/18x24/54QgSwDhQwCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCNCHLDCHMAFAHAPKHMPACCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCtCqwb0LTL1+T
##JxLhG9MiCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCBdvxKVCQachnjg4nMEeTCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCDBShAACgBTEjmDTCjhBBCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC
##CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC/8QAKxEB
##AAIBAgUDBAIDAQAAAAAAAQARITFBQFBRYGEQcbEwkaHB0fBwgIHh/9oACAEDAQE/EOzhvse4N+qQK7HS4Ff4YOzDsw7MOzDsw7MO
##zDsw7MOzDsw7MOzDsw7MOzDlOYC+D/2DuHvX8xKIdZrpx5yYgotYvqmWNMx2hNYbgE8SL7hx5yO/R2BbMoISl95ZUxLuKiXKVsqo
##6nzx5yOvTF8S20XUf5ksAsDECDJAxHI485L7pBmYWsd6QbmBCD0rPHnJFOcSnNyL7/EoEs1YIvDXmXQsmiEdePOR2dMiuDSZIIO5
##SS1Rg+Y/VOvtBnBGbdTHupFZHXjzkWU0S2NkSZoKCo4xDXoiRaQE7QldIELmgSNDVxx5yILnQl11vNol4t7r20m6ZlSjvOn0XDvH
##OEsaWsSLl1iP2ePORABoJ+LohawNRDMSpYttjtZeV+EoiVNumogWqogQ7tq+POSER1XEWmULafjx/MIZvgLuIlmHWA0QhLiCa1MC
##8/vjzkgRFvWdcLSZ6Ia56Sg2zRH0x3qfuCj7Pnjzkjhcsz1lyaLKurMZAflHCRgQYRRe8TVph+3HnL7T8MBwEHGphVf2xEaeJOXW
##z0PR1AScMG9JTj/3iTlwoSvlf2OhAKrmWMJBYcScuwvSaPtMQNMEWrd2K86BLTzxJy7XdGNhftKdcs1UoWBOlBxJy/FGkUYJBaDM
##XocUdmHZh2YdmHZh2YdmHZh2YdmHPBTk0AtefB5YqC6kKa6lYfO8ckNAFo69A6XrFphqEpDr0T4+qc8EulIQGpESI1jGT2p+qc8F
##Y/raELJcl/vgHT/vx9U54aSkmyP+fP8AMe5dDx5Y9S11+qc9OpSRw9r6x2YdmHZh2YdmHZh2YejqCL7RbSJ2h2WI7RLWFGpz0bQg
##sCw3mB3YHrA4NAfRW1IrCu0dlY9MO0xOI7RLdEtSVyemCaEEgfaDdIbzA7wBqsD2gWggGhxdDFdQikK7R6MeozzRMXjzzyHpeGeO
##eH6eyEgWXjnjnhntTyEOtB7wHeDrsPJAdoDtAtkA0JQf6KU/P6a4nl+YrRz6Ci2jSyVHVCFwct6Rar2uCOSBTwiA6ooLfRJ4uG3o
##5yrglRuiswaYNj+YR0kWlqWxQArmBDMDZK/cobdlw0jtvClDbaFiD7dYEMM40iNX9ZiXGCuqyihh9lizEJdVxM7XeaPOXi6b/wAQ
##LHSKvtvWGFC34lXRBmAz09Cqen7gm2x8SktuQgt5HN4rpHQWxfEAMEs/rIifoI2dVzQ/6zG7aoBQrTnIQTC4mSMHAQA+YCo/EhQb
##K9MQUlpbu4NRRqYBVLF5vmIMuopS8wDauZKqfEQUtwBsIBlUz1bX/U3/xAAtEQEAAgECBAUEAgIDAAAAAAABABExIUFRYGGREIGh
##0eFQcbHxwfCAkDBAoP/aAAgBAgEBPxDk0LiVyOETxGot8jjUX/zAli/BaWi88io9dCE4GU4iAl+BHHIVwmnRFG6a1k3j46JenIN+
##B4JwJSthXSLrLhyHUqVNttG7QgURg+I8DkMQaS84QCkE1YNwuZRUkPA5CSt+OCTiIrAyVLVktI0KZZ8DkGjRmV17zFEtmEFu0oIW
##iOsaYlcRgu3IKmmS7Q1x4Y7tiBYLiJkwRTEUbFNCHINnEoFJRhQUqghU4EQ0XjAMaEbr8hosSsKppE00hYhIzGaqYIgEp1m7kPWv
##GGmIGipoLlBCuU+GpHWHId1E04gTq8Fd2TAgCohxAU3lNHJuJce/7R3UYhXsgnZ4wBZjkdxyOft4UPrFGs1qImjFb8rkdOgqXV7r
##WkoOd3Yyeqyy6HQxlnHkdG4vDNQSzciuihgiBkVxqW2vI/STEFWE4Mt8Erwn7Swtsfd3pyRrWh4wTrGPdQTj7i/2nUU7ZW4L3JrA
##uu0agVfJKm6xSVFCoqDqcktfeg3HSNsRjklBKYj2JesCAKOSgFMA7H+iTNR5zH9+sz1PlPncZkJw55TFiYcfruFDzmRH5mMV8oXK
##zbveYijy95mV+PxM+P8Aw5cPOYRTJW8iDwPf3i/J8ROWIzZ5T4azDDvMMPnBHH0dBlmQPcmUE+CsHi3ygss+UxGAP795wZ5EyS7z
##LD5/9sLDMI+7MEoD8SB7naA5Ds+8N0+sFv6viG96viG4/SG8Pp7wbj2g+72h+swb4vtB/wB50k6CdJOg7zoO86SdBOmif7x/VfaP
##6zE93tEuPb5jtL0947Ljter4jter4jsD1iuA7fMV2dov+syy7zJLuxTn/BQRX0GvC6rddQ/Mr+Z7xjojqe/g45mOWpbU1oumos2C
##4iEW62d9vvFlLprQe+MRFSUxI7Vp2/pvAFi1u2kMBazrINZ6z3lPqfrLqFlG1XHl4C+IfEzJb/wJqdPEX2iUVAaL2xG8DYrrr9to
##0k0TSRejHSHVFigAC3XoR2LDscIxW9co1Qa8I2+V1Nuiart1hR2aLut0rG0rQ0ebqfM1aVg6IFyxbFC60aQelHeYbDbru6u9ynKg
##vnLdDT8H1mzyun3cfKIW1D+I7H7ODx+zDqBTzdiZarcJXlEQ069Urw0k/eXtMf3g03h0NN76tZii3ULOMVgNWt6PXeVW4uxb/MRW
##rYxRON3gPGMNEWv6WXlatvxMw5/iRmojr8RtuXq4019ZdKIrTobTKWXm4urq403YrCPgW9WIBaKy+GuyLvXtHoAtVdYlTJKXeo0v
##Sa1K1AemfNzNCR66PcjVX4L/AJihELwy/dzNN1HB1nlZIjbolYMRI1vun4gcIA/xN//EAC4QAQABAwIEBgICAwEBAQAAAAERACEx
##QWFRcYHwECBQkaHRscFw8TBA4WCggP/aAAgBAQABPxD/APGe0Crr7FBLE5Cz7P8AB/RHhfko456qfMvBw5rB+aUsiVaV8qaMsgP3
##E+CEhCzHD5ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ru
##X7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ru
##X7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ru
##X7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ru
##X7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ru
##X7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7ruX7q8CfHTwSJSRTgZ/J4FtQucx5jRYtDvkpuOiacIy3dA40WA
##Icj+DQ4lqHEc/qkSIiZGlIC3OqYDzigIcJrbCwg/g/dawrQAAAYD+H0GqhZLjP8ACKDVQslxnz9xu/wj3G75+43f4R7jd8/cbv8A
##CPcbvn7jd/hHuN3z9xu/wj3G75+43f4R7jd8/cbv8I9xu+fuN3+Ee43fP3G7/CPcbvn7jd/hHuN3z9xu/wAI9xu+fuN3+Ee43fP3
##G7/CPcbvn7jd/hHuN3z9xu/wj3G75+43f4R7jd8/cbv8I9xu+fuN3+Ee43fP3G7/AOBAqCKeQFbpyColNrtJqSMJjURAtJEeQGLA
##YTEnVmh1vNJWDAtDHlEcI8v/AAPcbvn7jd/8AswBsqM9M0puIwUSF3mhRSAjt4uwDc+CKFdBUDm2i54iolBZxC/pShCZ7Ef15Ii3
##Nxko4WI60jaUJESXaz+f/A9xu+fuN31y42BXSdHQedE1ASJhPEHJFtglMOQiQih+qawEHMxnxitrwwkSfikMUZDIgVGMwq/Lxjxv
##GMWefemm4RdgE9/I5QCF0Zg/EU6WMwtJL8B7+R+f2BLgGWnxlixDweD653G75+43fXCRIuXIFZtE1uiegIvueQwcIw1UwvHrRMgI
##AwHiDwlhllUy0TqGkNAYCH8Qv4lAYi7CMOSHFBwcgCWYA38itdmRlxHJTlykCJ4vF8VglxSznJC2Q/M25BRkjpOBAdbdPXO43fP3
##G766YVGwJ8InNF/ORiQhpaGYzEzZhotIG40EH48b6bKwjLBgpoothEMgbj/gkHAmcU9CXpUIAFiWVdfzQORvFGXqy+udxu+fuN31
##c+UMSikCY0vTVpQTIUSMltfIVJQpZqWq4G6SB3slAZSJEqEHUX9/8F28MWjjHDeopJiA4ieKtsQzOZPzQ0pQNFBl6z8eJKmCAAyn
##2qygFFWtJNxnyANjSCyILpalWzkqui3LW9/JPestZdVsVAB4AhIkaW19Y7jd8/cbvq6z44dNKiaFIkubsc/Lm8WJDR14e1T1gSRK
##ZLhfyWFPoBcF8sXp7gUcQs7h4lEwIziKP3T1vSRIAe74tgNlCEITQtRzxnRnhIzAHiNk6hsP7A6UK6bmRd+T/CSPgAsrG7frTgmh
##rit1MHX1juN3z9xu+sJQJQkKcRHBgoGnFopYj4bcM24OTyOwrJ/eaFp2Dp1PGyKLLiCR8HvWrWNwfoPHIKz8P6KZIQR1ufrzKZD1
##sE0ty9Eqj4oV5bxVZv0g/wAJB7QUgYQMPWgjYHgBgD1juN3z9xu+qptIfjMnpQ5gxbjylGhY0gOnyPdocvSME2SlFCCAaBDfDvTN
##gsyy3DczRIboyISPigDhNDEINpvTcNmEwWB0x4z8TKknKi/C9AwuC3UrLlt4qthMTCqz0Sot1ogRcnueb4toEiitYlUnObMTpNGB
##BlwAg8LyMhA5rS4AYQE9nyOg44FifHg76VyhdpsiMWonElmlkphYr8PmhAhIkic/Ve43fP3G76oQQpkY+aHy02DPFcO7gKZNi8Q6
##0cB+VA1Z3ek1PhwKt9+GnCg6aZQNSReZSF1PExUIEDGjhidJmPFBISSopRoh80We8JI+MPxoGCcTw60VtRCRHCPhqd2IfmsYfiDo
##eZ49RavIZaxUqVOp4otATVly9L9SkqupW5Z1ifFfSHLdaDirahliL0jYCsz6IXBd4ikjdmbHEH4Nal1uezxTYU6Qlwo86ufdnpcX
##OOU1LPcUouppxKP7FGRMJ6p3G75+43fU1glxTsGQ3h4RzZetKeMhcE9BijWS49mpaCokiSJSMJHQIqbJB6lWZABbmc5T+aFEbIMH
##vRZ2gCAPIcHFCjPg1jE1M0ZEI2Ju0nxdmmNkYFwYvwqWzfmbDE7Y8qvH4ZYLHxSRcASACSu34UpB4+DmgCm0hK919qWJtx2BHXwY
##OhLEwWOawU8sPG7dsfgpaRAgvFPsIPBQFWAy0ckXMQsvIwdaiXIJS2Xk6u1RZC2BYAKyoBMwMLvWhoxx8K8vAwFYJIleSWlOQmS4
##lFuWhIDmOAl+c1Gt1VvmDo+qO43fP3G76nO1mUU3gEW2jXTF1KBKCXTtmFsM09oT/NbEccY3pKiHEwrCedpoyDibeMsJSxBxgMG9
##X9/hB4JuBQkoCADAEeKgSoBT4asYmPbyndSdgJCVmGJW0jESxpL4EKVjwC/qkEVfdR/dCzmEfvHwvGQHAJm639qdwbDYG91v0oII
##MeGjW0ISB96CuM1hzd4pyzRoAxkOqbrRUsrPupJYYUxFtGKOMMMwBEYZm29Lqus85IZ1CKKlNGbsSUZHBY1l9U7jd8/cbvqEX6js
##Czl4QNQI7DrqMnKiQuHIdPBMaoCxKR0lTsOkiCxxtJ3oMA8yhWHKIA4rSVsIwYUbBYoyhEEN4Hqy+KJQtEoYUs5pPwo0JJJeQUSG
##Qb+HAASU4MV9VRckqBeRM62R4bfOwCWgkcGFGBDE+ULnGnLocyaC0YwETJcWIo1YABwCh0Kg4Aml5RUs6HQAKh2AIlyT4CPd8wEV
##xIashYSypIdmTpTEBLhYRvD8UjAPOlK0XgBqtO0s66ujw0K1J6C4EF+Xr4BGoeZQLHxSGUNrALNnJNHqHcbvn7jd9QMdh4J4FTNK
##yzyDVzoV/BOVqs3ifA0M0pzJxNEqAdKThDrtUHQQe50XpnCUidFl1ocdHyTRG5u1oCZDoAWA8+N9YlioihGnNQJsFvN6LYsx4mOZ
##im5ep6/3YCfA3c0ZWv8AqoT4NOLGtxg0qQSSKjAC60pGFOCcMOm/jlw4gL4Iakcq3uY0mJqSgR9wUk92Ok0TEAQBoUuUD0AMrQjA
##yRJWBzMTrSAVI3HyO3iol+A8VrSiSyK3xs8qNKMQe+kXp+dthO8i/WaSJNwUYTk1RrTO/ogFvgKxf5WpZiZ1N4pJRS0ND7jR1m1I
##ZmSEsMR6j3G75+43fUbKCEJHpTmWJhj48c2aDp0aZraVX4DUF/ZCo5LLRbFYw9+ULcDK9KZSQMiU8TE+ZBESRs1OOOuEBL4GekVB
##/embqWdFnr4M0VoEg3eBVilqIUJQ45OlRY0TAs6wAiWNmpAYhPBFGe6d7KAY61BMbumLwTNSMuUKOZZ2ogScIgQ9yJ8ByNCEjTVw
##lDC9PCzuZgixPfLTvIUbAy9XBQY4A6eXIAYoejUlDZSfAaMjVw6OrelqkuZfQODfFLFd+QPV8UAl0SAm99XYoWQNWsEepdxu+fuN
##31UiaxC5hVdeFSqo174fsx4qGNmGZ43pC2MpivFiuVNahAIP1Q7SkJEcJ5QcmWIl+uv0qfFeRI/Cj5jwtrsRqMy6LUQRki4WA8Ym
##pflxWbjUWOaXdYEcasXyuIDJQV4ET8hxinKh4Ikyhx0o+9SyBIBRO90CuE60YhKtEwu95rKLEtTIjGhOk0YYwsAkk4Zt18HmXCsX
##IXYBelREYwEi+2rHixbvA2Me/wDhG0gWR09scKCEANQWmxtmh+vEcHqfcbvn7jd9OsXkZ1YkFqNRtWRCRPM/jQijEGttM1nYwSPJ
##NTZqRCQlwuy5bNAChG4niBY1sobG8k1MKt4wE/HlNsCESRKzjfF5oPC+NJimeTQwrZA+0eEgLO7e8ZifAQRshCPWsPChh0PBsjqo
##k3eJ8BfDApE4JSbbzddQeAggYA4b55UaUERMyhx3/wAWAqQFPKoCrAa0CXWQfwDrU2XQSQmRG47endxu+fuN304m4S9SXEdCNKB6
##cOHJja/nJswsQbgf2UtZ5ylpgJWdoJIW7U2aEj0y3XAZHZ8l6f8ALKv04UJaYMYoQVhi4fFZqNaUKcCOIaumHNatfEqavXLonTTa
##XFcqDqLQlAWwLYPIqWLQnwB2zRdjw0tJLmR8/AHSQuCtC3OlcC85PdaXO0QkN1gN2sGANJgEuNvTu43fP3G76jbbLFkFXG9J0rDQ
##QgQ3DygCxEL3HINIHEzHIbWm5Ue3CqR4UcDriLVWvLP+NYqYvlSvmpo1KghqrNNxXaJoxZrb5w847lDJUfRBGgzFRUfsNrT+aBTk
##BFEmBzaGxfyK/Uiklj0FWqDmNJX+Ep00qLPF4i6q2wBMDpNYy5QqVytDitCFuMAIA6638pFAkGZsqpwxUzAYhCDCjRKOHSZXZI6k
##U06SJOjkekUVLgIMubl9P7jd8/cbvqIUygEDhNAHwPAGAPBsjDgCYldaixTooEwrxEIKEJEpFbymzfk+Ku0ykgNR/ZSU/AhcXhP+
##Fo1S3xU3Auqmgik7Q0kEpjF26cjHStQ9OrY9JH2qLoJhG9jE9GlQYQzCbTmuE+NrxaHsmpZYZXbYIDrUqTk/lUh2dwo0C3hfzQ5L
##oBUTE82irB4opPm8RK9cgDxODX2fiQt/FQAF4vjM1RohsEQdKMQnkJLhtY9S7jd8/cbvqipvoo4CJtWGaBCpYOGngAlAbtCJIyeA
##BAJZvz1Nms3DpQ1J02pwUDWhtahxKk4+LRGXTI8AAyrbhrpWeaVpCSdU9qQVJBnD80NJJfXIz7z70auKL1iMe3zTyBBY5t96un4k
##4aDgnGhDJIZAVfe5RpeNJm7SozUDRGpMAlaauesgErKVPlgQS8MZ0rAYgOv/AAPKkggXRfAZ2R4ghhxvUoxRmFdhd4j1XuN3z9xu
##+mYm+Vq0rz0oYzZGDow0wuQXOcSP5/wybuCSN5TWIplWCarAkFyTW4ZCChqFhUnjBTwCjnpMw0SCkoxWFGnZqWtmo1AicsFlz/VH
##gLKXwH4fNKa7dMkK/irihFcJyFKArQrj5A1IOrnYZO+NDgIdEk8Kv0WleFX5VvoHYObR4itcTQjmz0pBBHvKKQiRw4Ei+Jp+MX4w
##cRMAF6eCkaDwXEaRFcPSD1E71iNKCOSlAAAAGh/gl4NJAMKIqf28OYE+mdxu+fuN30xWnA5BofVOFCx+GhRdaYMBlWLUuFQqhIFj
##QqNtu2FjGSB8EGjDDkuETmjQkwjI+S46JhietDk6BgOhVzBJkX+DWIiaHwbPQCG50ikVGJJJM6vIIjVovTIBQgpwqJNwpEM9Iowg
##LNYEPlp9ME5KGxdGaDCJLOG69J96kMBKyBX4B1q6oCy2NXShvIupqUn6UHtVuPnWnBTdZyqdK341kb1ITjTlD90DlxIasvEcAIw/
##VOR4qidVQ44BNHPNUA/IwfNExtZRlaI/Vf2ssTvWKTY8gpWMeaNHxGAWHaaL+MzDYIzfr4pF4FgrLwJ3qLQadAg9M7jd8/cbvp8o
##IQtyR0aZAYUpsnBWiXjoSD5p0cYqK8Z150bz+q0gkOOlOrICOEnhkAc3xBdsBJ0aDHJBNxhXHkxWBOguQ0DhQCXFO/UF9xrICaIy
##PWnwqko5AENGbzoiQGT2moU6IUtmq5aQQZO5SFgvHSNThwpUgDjeeBYmhXJIL0FjizLPCiZJyUwlTYd5pBPgKlCNciQ1LSxe6P1V
##OKibCZYLh/LV/rSPb66NsQhHUpu1yBIZh8OeKzqU3l4y46R4pjW6IDq1C1lDPnO6KIuUzSpLsRwoEwThaAT0yVYUmTwQGcCyEI0i
##GEEa6j79Q7jd8/cbvqQpOhAPmrX0+U4gmDxYDMZIiUjLdSc7zfTfZ4XuUIgOrRCnGbb7PhOyirWFb5XEocZoNC6i7VMGSspIwIxe
##6U8K0EGEuI+ajSK3bzuzwipBlI40fDCSjjx51wHtViRzTNMznghy40IoRQmk/YoatVN49pwrgwhcgukDgr/VTM8S6QuaaYqKsi1r
##wASgOLT8UsqDpM+JwUQkVmXBZtRZr4B1Yiob6gUgBzWnrS+mlGQeJwaTfcoX51v6n3G75+43fVsumRrkkokIBABAeDDyzq3JA0NR
##1Nyz8UrFzEsZE66ec29OdKHck+9T1cGfJVaaSNqJ1puCokeC+1KOwkVw8V9qhEdYBWCetMEQgAPGCZoEdZbN8vPSkNoIVhYfIVGx
##sUFaTzKUk4eCvitskqZWBPoWhZuYaKSexen3Yl6pEoCsRhaHfmaOaQDiwxQkYw25bQimL5ZhGF1MHFaJFyB1RfwwQAAj70GDMAHx
##6t3G75+43fS5cJYZoVUZsYq0LZFgOFqKQGLfuBogZobp1CowxqEexvUfEAIvwoAQUSJr4KBKwUMknlRAJZEkaToDKZ3WFaYgGD7f
##M/SqMAXWnFhREhbY5B70St4DIHEXRJttUx0CyQt/EL78qNBbo3a0onaVOsEzMcaIiaHGmgU8EBMilWASzbJTzJi5XGjzB41e/PPl
##U7ihRMz+zV7pKnoH6qO8InUv4owdwPFP0p4I7GjQfEDDRI90H8PMRIXECrvMzZhvLSUAgnl96HYsgA2TwjnABKLABxVpYSpyyaWB
##oKL3l2/cpIoYCLEqWc60oEw39L7jd8/cbvpa4sMALqdWkKH3AnmJXOSWz80NXZiEs43KARKxPNgTU/cSSBTllFbSYzAX48JXPXgS
##QI20oXOSpYsF0x4r1CjsEv4o2aBKgaNiD5pBIOCfeSkwKlxafenqK0x9J2fK5EAStIjiWhImXEE8CtKIE6APwqd0UCru7TIuBWZc
##nu9atojGCbuJq3mwLWGChVJ5rKIfaaJxbJ0Wk3eeAzTSjSIkg/5Uta3BlN9HSjIY1IhvqdaRGEh8OhJqAnGjAspeiP1Vm/xBn4Wu
##PVBpZkAlXQpXugVGxIrioTCM3j5qIzvJkdAqeNESf+yhR1FOczVrA5QQ8oLU+MERg/DV3wTBk+9NlLVVWtu4qfBRtz+RAZHEosb+
##DiQGGZ0impJTwI4n2RahGvgqnqlGZCEQMihdNpo9L7jd8/cbvqaNJvHHs1ipYQOh4yeBHiJDRyaFaCcIz7VAYNl/QpZE2Lk73ihs
##6iwIQC6vkWKXnSdpDRcY3uA8TpUFzgFtjhXChsp3XL1p6noUkPFGXYpYGENuygZim8OBSRBV0xsw1rqhJB3W86Tvlq25DnNhrPJ2
##Rga9X8VmFXoL05cEImmWtxQ0ZZxcS6mEpVRWHGgmyU4jxKilxClUJAebRTkql2UVLrdFqFlI9WMZPKhLES03Ip7nFgSbQbjRVnYy
##vYo/Z2WJ+KWaKVy1G00YHRYMfw0VqFsnOAfFBA5FXK9LoaIIWdaAlDIZftSSoOonqXcbvn7jd9aUMpQzjxWClKBfS/dEEmUjTntU
##CQLBhs/VTYEK2AKXKwlRDhUwRqyaUMI8bZfMNyW0FFID2MiuVpFHhgVQl3XHKorjFEtY2go2iJsaDNLAS4EwUhgbo1So0zewa0PD
##LAvFCKANBerO/B+eWoWkxFyxpNdKUsoheKRPqpGhOGDI2OGatNt7hPhYTEk+t9xu+fuN31AAS8IS9PBQyA13ALxvRwymePAiiTjp
##gDmtTaosyXJbDF/BxTNAiihc5ViaLEKQs/mhQNiWRYLpjxtgTzwcaVS3SVcrUV8lXQE0fGDUltgvT2NMuJ5UxNn0ZfiiGYCbsBQO
##cIgDC/LS6EqIZ1nMU9VNjAZqZviSDjDq5oGhAUZgASrSW79hmmAE6HDhREACl3Jq0lXIMEhrBxsTJ7W+KOKYEMiZHszxrMpdktRN
##GpDNrB3lmiFkod4YpCAJmSNom1GjXEt/NF4IRA34qDlsopdrJSHjrCRKhXQbz4gxGAwaAQUFtRCRHU9T7jd8/cbvpZAvXyIKq4AV
##Jr/Kzwc3EU8kZJLJhPHpERFNrIz+1+U0sGoJCXR0ZobxnMgAd7T4H7QTSukY505IukCIZNptv4y7YHHxkvUiNiP+xonTwcHTwOWM
##LjP1U0SJSgblI5tWlbpklY6v4o1AkprDA1ogXqagIJFxC3zZ6VfQge+jm2vUWEg3HGspwNcdOT80Vds31oTIBUgVTCmvhS5LoJwO
##FCxgyA6maJkSoDgDFBbURca4DOJpZQCyaUQnQqjFDE07xxoL6PAZEG5fwzcCY7ilTTPEQdziajMwmB0Xompsti3dgmgqHSzOUOMW
##z4OKTJwgJCxvJNbnKxAT5SfcG4gWPel2mUN+aZ60fgjWWxYqOcWpAJhuel9xu+fuN30uArLEkSb5stqCqEEgswBv5MVKGUdf8M1D
##EhxcsmjyLhnev0rCBsRNxHUSnFTgZf2s/M0KrAUMkCK7qXaXs39D+5pEb3q4xImpA8eObAdCWkjzEnQ496nL82yGO/OhlTKlv91S
##DJTAf9pNZQroFXOLgwbUHRHfg5UFIsrV04iIlFkrv7N6zUdsEQGi5+KvmighLyFPqUZlA60eCPFi/tQLFwW9AqsjIUGw9HpSOQ5O
##AUijRVEtMse9YdnCnPCW3zQYakQPU/xuVCJIhCVOYRBAcCSfmgVNYhDJKWb8IoII9L7jd8/cbvqpMolOflrH0koLzQVoQ9Nc4QfN
##SvEsqffpv3TTcYLHG93oUQzyjGQDjzragmr8hL7uX90/MG484UiIWErsaVfbNaLAMbSUihFLGlSMIYxQQDBHSnpTtEFsIqDfCE5p
##nCtzT6iRbVpUYXS2KAgl1cq0yxElchypAtBrUxVCrwYpWKsM4SkiR7cCOaTm4+VMFYauKG6HHdQL9sOJ6rpUZHoWsUQI5oQXrUOB
##ulJfcVZ28uSRUpWowyzCNlOdJbSFJ0MQ0seJAj2mKMwYGweh8zTIiXQl+GpN5DkT1buN3z9xu+oowy6EHVrMF0lTwkt80A1ACCsC
##gyFACSJI1KZSVOBHBz3oyJdbHqgpxCZk+O3zRkLl7U3ahwREE92ax4HgQhq9ReAH1UnrElchEqXDAgpHQVtU1ELDalsR0An9UtUQ
##S2vUtMwdoID2KC7DOcocpoeC4YqBNrspUDAFp08edMOGBxwvIms8ayLoIPmp4IdS0/QJqb+YC2OVXqFLcmVWoAlQ5SP7WiKRWWl4
##jJUXowBJMF6LsBxc05Mz2iDgvM08TjFCQPRoJ8Yqbja1SoW8ANrH4qf7NvzSEpe4ygJJg00aCrDIgOLUkxgAEjGjZ9U7jd8/cbvp
##qhloZLX8AdShJh4xtmnA1WHQlmxgrikBQHNwUUgKqgzAFid2jxwByKU4EQw96NCDAEB5GjCr4IsxLOtTGQAuiRTj4NDvs8wyfuoQ
##2m3rayafgyWsn4onHY9FsNJpYXBxRHAxrSDpAvZRLSY2Cpkp3aM1B/acqMwZG4M1ZAGbSzVtfzMFQhCcYPzQHcFvhKkmmAlb8KID
##vpEhy060bSZCk/XTkUCi4eXvTglOV70lEyRYOelEjaF7EytG4uYg24HzUJg8dpmgAKKw1gmoHWwDGxE5neaJZIy0hMfPlcxRbz8k
##8GueKlhF8LdguiADDasxpIBEDpe3XxkmJJ9O7jd8/cbvpmKBZaYgYnnTlXa72oUmxU7KWwu2nga00CQOiU6ETMsyeTag5BgAOh5b
##lkw7DMHDep1Osbnpscj3pRyxKCSMcaSPC3n5J4VeHLH93xiYDFySiFBUKZfTpZJ+qChaf5oNS7Jmloni8DLyKGjqsuDwqEWANiie
##nNlkxQzGAmMDmCD81NS1GywRLTamDLSTenopACdq4qciXpjQNTrAvIy0KMLTPzXqYjuGVzV/aKKFwiyGkultqHFA/FFG1DmVREBR
##COtKw5AjZnETG00a8w2ACA8FXIEguCCzWCQoj8eVETogOCUVkog0cJ4eCZMhI4sWopw4uJgE2o3nxAxcNR70agJLwJj0zuN3z9xu
##+mKCyZn5J1KzFpLPsQVh4YEex50pTMnMEo61PwSTaTI8HalMii7iYTmg0K5w/wAPlRrESl4kmr/gWKglRcYl380MnJX61c3Ilfk4
##UOCHTyavFq3ySyVJwDxCajEAhDCNmlEvVlCTsVFUgxmaYaVlqZGbA11FHC4sj/RTB51mobRTjmVMh/tKhHUZ9mlvAqXM+3/ieVEA
##5bGpglyKCmbKdIcGjDBEEFyKc4nr/gyTnvvRemCpuL7YmOtC2LjgID0zuN3z9xu+ppnFCvGisBangbURH7l6RTMzyGeK/toFbegL
##EE8bf4xYJK4sVYWOC5Tl96mjBs0JgmJ96edMk8DdpRKysfsoJW3BNKLnqWOT7oxBhilGmbofirCnLPDxCR2pQGjkNn5FUiS9v5qQ
##OQfk0uPQ+/lmQkIRJGpGMpWQ5iA0NGBMAYD1buN3z9xu+olTcWIOJZ4UVuJtuiaJRYcRxprpSrhIz2dvp96t30GMeZy+Jwcs4KKu
##A0E1iYmYoiSUSPn0Aq2+T8xQJdklSimYwaUFYZXkR+qvjDQhESVEolgOLSFuMo2aCjE1K6wU6r0aN2hxi1azbwaUiPyUEFI39w/u
##oG6ap7/+/wBfjCHxJOdaakUWlXMmF28xqYODMVX46UuIUIhZb9OnqXcbvn7jd9OKUsmg5tKoLAznJZahX3xw/um/pl0AcFy1CjQQ
##QLKxtfyuAgkCfB4G9IxYUwGltXdqPNoURVw6tooMEQ5HmwavKRzeWX3n2oyVQpaYue9GM0sGWn+ZPlSyAdaWUNVAiQ4aXLw6gqBb
##EhLG9Cy0hOU1jVqGDQcRWxQa7OIg1OVyp2fEvcZc6YAB0amCQmjw30HzVxx74j9U+DpSgEzGx+4PFlELRIQp0auJrgoMI/hKwi02
##aYWqRny2cMz4OE8KtRuGGx4QcawJliVXZpMO0EG/Do9P7jd8/cbvpxqQEqGBCGGeNSzNcGPiM9FIdTURPV958rB8Q4DVWg0TNnGw
##1d2jF5yYaGQhGLm7XkUYGoUDgB55glJIkrNWwGOur41YpVmK0vUjDr5ICKsFxEJFczPh5QLTGFWS8ArjDMJmU1HSJkYunBFqip+k
##E0Z0ZQIuW6fmpu3k74qHFDgmAjTa5LlBknfg0cIiMCQ4y6eCgELpWQKcTKcMAHI8iSPOI5QvU1e1DxFyv+CZraLAqK43iKUKcgi5
##jrzKvNg8jNTkGSfTu43fP3G76dntGidUoSgoAQHmQyMmgErxRipiXkFA56uxSOQoGU12Nv8AEYdZNAS0IUgEhTQRz4RD9yKRLnSK
##cLBCA3DuUTCASvCmKJMGDMTmYmjmiekDcShEMyaDKW0UtAQDE2J2eNYz7GAStWupbEzAt5BpAKESRKmb4AJRgNWlgmKCDMQ6eZ0i
##rojYU20psRAquWFyFvfwZPAUsO7Tjg8F/dpKUvMVBDeb7ol0zP8A2kEUtfP/ADQlBSJInkBG4I3lJRG5gYDYPTu43fP3G76qLY4t
##g4SaURxoODoedmDXoAutSUnehHU48KBQcRAhRTZievgPJucClqD04SWkAcaCAKlBWaKW3wVB5ixiQ+I+aJIkiuSqCrSPdaTQWiYx
##qLaCcEZ+aaGLv5R/dARIZsh+6CRUJyKH6pljJXcSUfojuASK5i0QThRCNMHmap7MD2mhLHMA2ti1EJdkMfQeLDWwBdaNOUTK6nSd
##GcJt4MVUbrg1eBo6h7Jps+pdxu+fuN31GVpMKJXAMvSk00Yxk4Ubx4lQ1M3Qi9BxjYgfdoS3UHzKLFGN2Hg2TywIaxfTJL5elKjM
##g2BxPFwVjImYBAeVxRkIG6Ag6OKBtQJCVgNgCvn7QKKKpexdUIijMIIKZiAP1UwJSMcTKPiiSoIwoq/QfC+7jwrkQXHNTYMUcSKo
##2lf8LrxdNXyD9FR2NCjRoC7O9CmSRs58WJkkHi0oIglx9R7jd8/cbvqEBgfHhC7ALS1O2LA8MAVEHujIDZwI+fAWKURseBw4GrRH
##xBgMpYKbsC4w6h+KOoUnh1hLPRqZkM217vAUVvCUyOnMx4n2Jy96OBmiw6lQ+2nRABDotjHgeCSIMHMBenwYl4GRMj4NwxEAZVoo
##wYWOMam/iqRGUFPjZPgTSQiWAEvWPeoD0BPE394/wu90ZILBJiWKL/ZLmQCFxJNq21lxVj5pLFcjq+RkC0y3mjeMnwCgN1sDKxSM
##Obh4zSVZHU0fb8eo9xu+fuN31B3dgWBYDxqQEpIeGwIXnQAABYDSlAVwU5QvJhoDnnrScDjLgl6GArLTwUeSWiDlCAcRM0uMEcGC
##nOwzS5gYLk2e/wCfBebGsQFKgtd2DHVy1aLBF01Ib4PBCIAEq6VMuVEZFL9TL7UvqMVwJPVH28Fm5ghRlOSxS8B2G18v1TywASFI
##KMKElXEwLg82J5Oh/wBpjLxcq3Mngc54ABuNNkqURXeKUxS85H9+CG2wGtKjxlLFMEGVy80ruJYZTi02MsTUnIaW+ypLm5Oi2rAg
##csdPBuLrqP8A31HuN3z9xu+phQMyirL4OKIvmgeSgialM/0UCLKDF71NZSV2kXDjG9PUQ4W6gmOlRrMQbWnf4IsuY6x8ep+XKlOL
##I2Gh3fxNFzGNABAHhsIdhUDTanYEZ3DrahJqIRYI8IXDIbFx8NJQsCI7NPCJiALne7oAUKYtXISS9xJ/whA2pDAluKTijt4s0AzH
##AjyNiliaOp4Azkwh7UX+cDK808TDwBSIXlJaQqkAStWVWibb/pTx9QfFBxqj58EkDn8HqPcbvn7jd9UGYWcsK83EZ96IkAqQ7HEY
##iTwYwqIAarSrChNSydosUcQsGFr3XepWwwYFLNMVoFOYrbjWaK8AjXfLy0NvFQaJMSMkTnyHgnBJ74takwTs8iw8oeEIMy44An5o
##nWhhhKL+74IRUAStNUSJF0xOZidaUMQETUfMe8ZNButJZ+AlcGMeNrvbPh2LhXe7+ArFh8P/AHSQgbXXc8KTS2VaePsp+KInf6vh
##3kFv36j3G75+43fVOLd5JRTydEbPgyZc6sF4H3wk0feQWSfNUFLbXpk6bMtAhxgBoA1dirwoJ3kQHJ5NowmIQpvpjgRN04oISlAl
##8caMFJTxC4UkwlxTGClCLCcFnLlXwPDhXWhIXTwL0btM1ePCeQR4DrDm4gHDnvVh7zCkyOGbdfEcTrxDSQ1h0ooIGNqZB4E338Wi
##pULln4nw7Fwrvd/A2oGRNKyMUSVou9WAS0hIBKOlxqF1YnIY8Iy0xXUM/P49R7jd8/cbvqtkCSEj0pYiSwp9qSJuRH3iaBkAEq4K
##CTKINsPIMFOEC+wWORf2/wBCMicEBOJ4daCyohIjhHwF6MBInBKz5k+/UHnBAkSEqSaXhk4dKuOKAcGgCUWyFbntrd9lbvsoaXYv
##0iVs39zwd0iDY1awmYb7+o9xu+fuN31hI+WY3TLzccppiMHBbMmwUM8eWust1v8A5IS6MERNFyTxtsNw0GzoRSgIySs4fEeJkwwA
##DKdMFY0IOAISGkieeAIbwZUo/wBqnE2860lgCVaBzB328PUu43fP3G76vMoYdAHVSp9rnWOA2MUBgCy5W/Nwv/PJh4sU/dP+EfqR
##EKCQcbr1jPvMIvtc6eMaQKOMperNSlIQwEAPd8bCktDVt8J7Vhp30UPwnkxx6MOrWKNQ06njgXcFyKWFeQpQ3PKsImnH/VHSTkCx
##y4Hqfcbvn7jd9XkQNZlkTkhQ/gSIDZmsxwosQeINA8jE1g60fiSVLtIebTYKTbrBPz51gWmQkowIMPgoXAXdz8HjHhEq4RNnsVIp
##YLWTCfjxu+Y1rf2D0o7jK7H7I0eNvBM4Eu+adsBBtHHvj28sqpNBHuKRkbf21PFDg/8ANMTzAPmgAAAGh6p3G75+43fXEDkCRljJ
##yL9as2QIpI9h0u9DyNqsXIWlYdajo6glEiJkfGEdVvyphgKAbqiNgXMRmX78bjnEsS/dIYbJXsp+/EFnUlUfMUcZ1I/4KbaeoUT8
##+MAg2Dxi9ykQTJHH7Yp5QojFYe5653G75+43fXEQSGRRc4iIoAoUsXzexB08k/JgpUzCSOakeq8axABoHjwKLmJh0UhZIvu1iTTV
##rDxZkEEXXA1kxKmceI0pLC65msop13qUi4GYEeSHa55wWcYkh5zRynFAWSWmPXO43fP3G764JaOEXPIoVrEAXVoolVGGaJz5L5iA
##OQpB+acMRI6yCoZIgI6eKkpeLILj2olUkLqb7+3kl3gOxQcFm9uInJ5HCBkElAAAGA9c7jd8/cbv/gAktXgUtNGcIYwqwC9/Jbth
##uYSew1O6To4En8UWPEZEUJzD81PsBTsGHWfIETmcLJJ3o+GggBGmmv8A4HuN3z9xu/8AhbelOEWYOZVzTg6URI8BbeRLltyWaegg
##1eJ4gLKWIz0/8N3G75+43f4R7jd8/cbv8I9xu+fuN3+Ee43fP3G7/CPcbvn7jd/hHuN3z9xu/wAI9xu+fuN3+Ee43fP3G7/CPcbv
##n7jd/hHuN3z9xu/wj3G75+43f4R7jd8/cbv8I9xu+fuN3+Ee43fP3G7/AAj3G75+43f4R7jd8/cbv+zfChHy8SZXgeA9yi5ViMrt
##px4AiACVWAKgSyeDiJZ8UBUAXV0o7mhwXUSyee+wxClgvltfl/tGmwUZihLbA+1AniHm4iWfOoIKS438q0GANznRYZISyMNvd4FA
##uGB8QmWosIWe5FuN7eQ1yw0m62KQChG4mtIhhEwQoTxs+1TnTdPFDSObEAiVVwUL0ycgcI6nl20hcaycxJ70MwoGEbj5WvmjWAlm
##ckcvFQsTRb8TEiYk96QBQjcTzOA1wAfatodifZ8Rb9wKfarVtmHPt/tdxu+fuN3/AFejIGseU3dhoN9SQrKjAuE4FTSleWmkosjH
##FnwPAkP6pi0S8mk8CrB9m1hg4C/MTSkHgWhDaReWnknSlDrc0Il6E6tqJsbp3Wz1wNp2p4ABDBFjAhdcWNPFYQO8LC1xoeAxls+l
##e5KSxYE1TLsFCBwKsyiIXF469cMXbd0BAuviRVgjyMvnwAbYHdAJdrca2/fvW3796i7wyMMOV/BXjLbxAua5pwINW4iSZzc96/sH
##3SOBKpOiCby2I1r+wfdOUSCBEq3wBVkuSOGTPhi3RHli8b43obGXTqcY+9W9VYA4yybinlNQZZIFt7eK9eWVPIUFIk4VcWVyy8XO
##3vqPFGvGAXq38SpSBZiYoecFdZjFAwjgl0KDJp+RCRHUigpl3IiSIC/GkhDhN8gWBEmkZhrc2sL2aXAuRQ6rS/mRUQETeghBKjAH
##Gk98hJQCBBEVjilERGcwgesZvnFW8f5DKzCcLSou4WrMSChnxuULv8uFJAhTAV/S1ur4wIyswpla0AVAGrQckbmRDASyONpkqIXA
##SrFXgW0NJoVlUYC9QSRQ8KhJFVMDlLGCBMyN1An7BdJV2E5MDHOWi+KHpEDscYXFnxwYF+dmCyYWJh9qASKCjwO/jgwDueSAbJZ8
##YnDkEAMqtg8EwyvEXywmTEw+zTFFG5s0tnptiTYGWx5I1GwUD3LlXuBUeVhbY9KktfY/cpwDXZV+6y0jPE6wTVwPjQTuUm5GukP7
##8Ijcf0AkXBqgPgtUSGWWV+FP745dWKVtZ0/1e43fP3G7/qhrrI4AlQxZqZzj3YAJLQZ40qsbgshlAljV6gJlDk5KpkQumLJQXVwm
##PijK3VoQ8AwNCN9RoIIvC14sN3doU4CCnC2FrQYIOFDMLBGKYvpJ705YsIQSC1LwGVGCGefSLDxbVInKHzBFVdRLfHPARwgqGhsl
##1zKCS8kwSbMW+zrp4+vQKITCIbna2rFvCFV5ggqwb3mmIQNgLUgJs9aWeICoyEtRwWhQRVg0uvgSNaFFNoj2NGvBNOauzVyzlT05
##4rsNnjC7FxeRd6h4knMFg1WIKCxwAkViiyBvFg4s0KK5Aua+7eaANkkyKEcjmQeKVcAHAIfnyNfUBIHIlTjRaI5sFmGgkrHTSDgi
##IoXZexBmvd9lSJYKhYZxQGLatL1fY7E7QVekqXhPjVUHIieZ4GFpe06k8IBsw6UtOjLbckQsywYmJ4d84a7dwa7hx8ZJGDeHQrMF
##xMidJp6CKyPoLKAAOrrTX0qzzAVjPs3oUWwFdmDCmpSwAHcHQuG8yb6mYpUpJlKMRhbdL8/C4wJ7sCJCENB4XRW6ARygVPK0aNGj
##UaEumOIzP412DgovgUQkhL2jxLLd4dTokRxn7UcoGQxBYvjxLLhX3sESsoc6uikYjY5ymFT3fiUKocAGGdC7NzC3rYIKt5Lp4SDW
##0cYxiBSQrBYOCjf0XGxIDjyJvtgJwGL7vvTWTba1NYrAQaLkMNGkKkt3aazhfelEGiQAYiYUmL9FqJLiJYvTazLVFoAwI84pVll3
##YEkaE0TpQQQWP9XuN3z9xu/7GAhszJM7C9KPANJMyJBxCr++fdf3z7r++fdf3z7oi1PACoJFtL7VILc7KCJSNyCVXKNOcujcpgt1
##do4TxKiy3EZEZOAtzV1oybAsyiLIyr+sp/rKWDByiiAImvhGLHXnPklJPok4D+6nqsSeX5U6+MKAI/VKNjGBMI6IlAtmDsIQHVOc
##/M+HYbKCW35ki/HJW/qtFqBZMZczz1tW/qeiBWOfTfVi/l9hKXU5kDHgBLucUkcgOIQ/HkEJXAKWbZKliWYWb11usjrJxU1jaLEm
##Oy9XaNOgylcEIjdjFTGuCkMF3o2aKolIRtuIfqmCJLaYlkZYCOA8aAKDMNbvNFuQVGHmFCiZe012L+qX+FEoJhetd84a7dwa7hx8
##ZJHBJt8LEg60LEydyAg2XJGsWWKYGwm5mkeuUNkS5ViJEW2o22ThBOL4uakdRj4R1TL2RQAUYpiJU4BRghEnZAalNQaUBUAhgNk2
##osoZEJIi1ENKihAsrjfxevXtVjYjWkyzOKisGnLM5nhH3oUgELrBFEwSNDjFdy/uu5f3SHFTmkiOE/ekqmx5IDG1dy/unbE6yAGP
##nyRbONAScDw+a7xRCNwXxlMmygmAwMpiYTFmjwkJEmJTL++bGrr2WPGJw3ebVMsv0UyvrTOqKYypSg1etayTzpC1oRYC9/b5oIIM
##f7Hcbvn7jd/2fjqr9sDbhXdWonc6QZSZFrVZNCYBJMMUVRLHA3HjgugnLhgscmV0N0plARmQKBwII0gKI28dyDBGQZ18Z8+KB1zB
##BLxqHWiqoBVJmHOgPEuwhchVOq0IjD4zAy6RHrUCkuUvLH4B0orlyS5DG+1RBo6JLTGmFqTsrBBaY1ytQ1TEPzBEXjhwt/UKzuHK
##km5cK7DZ4wuxcXmXe6VBiTSeITshrR3i6o3aursHmtbKSTAPQ0dlob52SMoPFnbjzqHJTYuCrUAAAB8VFLK6Db+8UCELOSkJwjcf
##AAawhHFCJN33qd5skMKgt4YO+cNQABUIUsGsFdw4+MkjXrCSTC2Eb3wQcZbU6a89EuiC2wMPYDAWKeRDCKMIuL0/ZzwjJAROy70W
##VTKyMiAMh5uoz5orpGHEN6fbuvLl0abDro1DVcMcBAJWCVLxfCJpwrgK6twrsP8AVdh/quw/1XYf6oXC8MACyqJhHr4IIiCNkavo
##AVQMgEwxuUdpy/bIKkqPZODXeX6pjXyQAlVjEUpaAQwm6ALrbUhwo0JhsAIClAVQC6tDlRaGeuPnUeifJSNkiQLOCOFHSAUQpFuG
##oRM12P8Auux/3QI+k3VDMNph9mkMQ/A86EAiI3E8UMrgi6vp/NDSiRUnLlSyVME0JhSDepyHTWnYdIaZ/B/s9xu+fuN3/Z+O8Lkh
##JbjXC3u/jWmgk1Wpe6x5JsBOyX45x0S3eGdYoONAwIABwioIqqiCcJXYv6rsX9VxP90DwOTrQAopgNAlspR9khFTC8nOhtkJkEQc
##xbJc3xTAEklZZYUTGmkRFXqhK1QnMPFK/BeIiED14D8000YrgCBvoHSu8f1U2RKvGMBYiWYvLXeP6qdia6FxgN3k9dNQ0JGUSSHF
##ZNfOqCmLVt72dhaU6sW12UvCQc+VSfsE012OCQNnar9wlqmiOV+RUazBxk0IrwX/AEKkxKNkw7mE4j5DX9DEiArAXbGCmIEdBcnC
##MfmhV6mJgGomNsFQyWNM3EMTHBoDJvqZANUhrSV4QoBJHDIt4qB1ZTgaCUxLxas6S7FTAjUa0WcSkshNhWvQob2aUQYwtXaeHjJn
##A3wq9+McVguDGCizydCsMNtNOHqJFJI2k8spvWsE8x1nQcV0bRBJta4vdl6e640cBvMze2y4McCVcW/oh1gOa6+JDcsiRWEQhMZU
##fh8p9AFihoYhHERnBCelQxJIFYm9YbT+kWi26sIk2GjefwqMfKiOU51ArIUuMHiBBhGEafWyMs9XUwDbWgFy1EuqRC1peCTTHAbt
##BEIA0P8AZ7jd8/cbv+zGXCApIMloVR+gWRJEIgteAfilMGW5p5Msu2b0ZBNxI6UakKnFSXCfFSSduC44YdOFJjIFIZkFjwO58NKK
##xqC1MK+fJcCw6BBwjFQ012U7xHR15yBwhYgGtdUnUK3VsQoQU4v0aC6q4KM9Dqs4mZECDgcWBgifCQHsR+pkhonVmjbUFondvAr8
##F4mNoG7m+4daOeF3L5Q8HYuLyrvZST8ECV+KAKQijYs8mCywpz82KkB8TcuTYkON4woukhWqQruys8WavdmrQXTKG8WJSyFCywgW
##kt+LgOxaWjBFaCV4fFEHe/GlwRY24dXJZ0mdWgBBRImE8FNTPnMhmQFl47F7WDikQhbELKzpwMkyXAXicsbTFdu4NGEKBImhoiX3
##F3weLJ6j8mSgYKWcgYYFDcR0aQ48FmkzMAvCL5pjFUllSJILFwvNRfBmmEBdedM0knQLVJRAmJPfxAU8FcchijBpJod8Kg4yo6kQ
##KDAJwBhWpQ7EAgEGCxwaX1GbMgA8+lQvVoopADEjfbyNSwSSC+ibLo1Bwq4UuuBu1bMU4LTvkrF+c2Uu4AFhwgHESz5YkkhxTDES
##M7i4phwJ4NpUFTwI62oT/wBaY904eUBUdi60TekejMdvuoUnSogIdWlIOleYVotshMF9Z/2u43fP3G7/ALEXrk0BkXFMQOGnXZJT
##2C5o5qLvETT8HkOktygJSRwCEeazlu1JK03smQkq7mElq3GdScs1ObZbco5vAvdqVIMgCesT4dz4fByTCiWRHJRP6cbArGboE4J1
##vQkpSh5AcLjStVgHLLC3hJ38Cxib7S2DY1BiczAFaCE0FfAeGuXYkbctEmg41bpZIWyYsFekYtVrpiTkS6Bh4NJUUlSxDdZY3PBs
##S0I79VCqXNFi07M0JsccAgPbwlTNqiFMtLlEUAqyG12aJgiSyVkBhdGoJfSgwINFZY4R4BeaRhGyVLtB1onEsaS858xdJaytrIuQ
##tJcmgFkkYA2T5XVjhSMKCkE7CbU6Gw1E0choY4S3TitYJ+iNDTmq0sbohYz+k6LzFNJ2UHhuisAeyA1j8qRxMDq8dYmL0hBblM2n
##dq6cZY64hr8bYu4jxmsA12k6I6TRKc7ZN6hjTkpPtQkTWoT8Kn/yWMQWmpelSiciOQKChBMt8DWFwUWeTeh0mxk3FjnJWeY50cbs
##u6uwUKy3m8OLDPWami8shsRPv1UDwICWdGvU0omQglVCiN5CTbGKBGrxORdKcEWzmrMiYU3k/GgINs74AfDPKiAuM+WdkEBwqMuw
##BeVkdGpdASzKYhWPOXlSpIkTons28NmlVBJs3F4MkONaeswtNksQ2ROSixa3B7qyaGlEN0Hg/gUPbcEl0KZR0GK24677lD6DIjXe
##WLypZDeCMcURPgq9Q7BCWGS1y5slSOFEALyA6BT4kju2Z0Cb7XyeCrbDyByI5KmxuW3CIllTGlOxLLNFSyxGt4sUeBADp5jAMJgv
##pJSILpPqBprhXQsdVtQkQgsXf1/t9xu+fuN3/YAKQmDIQSJu+9WkZCByD/AJSMMxt0T5728kWXjh/gJWMQAZByfI3z/mQzINECBW
##sBF/IEyJgMLoYPl9/wDCyWIMqIRNRKtvSIZ8DyggaEA4I2aIWaOFgCkrFkEnmBgEIRJEoAAAEAaUBg0STdEJMGPMoZLRD2Ro9iz4
##AIAOAf5g7kJivxKaZQaDwBt/udxu+fuN3+Ee43fP3G7/AAj3G75+43f4R7jd8/cbv8I9xu+fuN3+Ee43fP3G7/CPcbvn7jd/hHuN
##3z9xu/wj3G75+43f4R7jd8/cbv8ACPcbvn7jd/hHuN3z9xu/wj3G75+43f4R7jd8/cbv8I9xu+fuN3+Ee43fJ8mSV8O0/Kvkwh+K
##calnBFfACDX6ZNZs+yvi8Z/gn56AVjdyZ/FY6mfJaCocU5uWK+Dh/dSfSQfilJQ4rP8AgwZ5KsWetaV6ivqn8PPxXzWteYKzueFD
##5K2aEcI/+3QyDrXzaCs4/NNZl9nRfclCn4u9Gmfqr6pPDSZQc3/XRSkdq+AR1+fEP5rN9l0on5Iftotc3k/VZwNgf3WR5t/VfkDJ
##+a+KoUBIJs/+l+aoFYR9LWUZ2T+qwL2urQPlAfdIwup+q/LSf3WFHK1+MEPxXyAD6SKYaUkXJr4IFWHb3Vgi3NftIPBAR+MNOw95
##Wr+RFftTWdvRRhLyFCOEf/GpZBzaww6Kx1pr/wAq/Hqg/wAVFftun7YWvgjJrQZyCsuHKFfJIqWynr69glyawY5OsW+ta7cwr88q
##H/OD90b4hFbVyn+q0+5Q/un55ofdNzzTrFA5o/VYAOcKza6Kyr5GsIPJ9QmsKObWDXM1lukGss3K9a8eX1UTDyqn/AH3WunNCv3Z
##/wA07D5q1jjsb1pXkp9eCv3YFZYc1SnKvP8A8wMYrDPkqwp5KsN1U1huqzWETzD+qDluf0ULKczQst23oeW6P3X6an7o1+gqNQdK
##g1fblRqd7lRrl0/VGoPUo1A9qNT2CjW9t90avsfutj2/uu6fuu5/3XY/7rsf913T91te391sez91/Wvuv61906HtFOm/tTot0U6S
##99qdHucqeDt6U6dR0/cadHrz90tgOj90vAKJwHI0nScvorKdMCsp0oVkn1fdZIc3WSXN/wDiXJpEq1ocgIDGPIMY5Jxp9Sz3p/Ta
##f02iXj0VEbvHyQhKQklbZ5NOULiIAm1TQT0mX/51qDIEETkvzHTxmUlhBaY1txpMP0tiyXX2pYBqJhlttTlYF6lMOi8qQLxLwGDe
##mKwBU+EznfFXXDk6UbhLC+EomjIBBgp/2wZdbcX4pzalaLHOCJD91/b/AKpiRhOf1QvNG6ZJ41/bvusQZhDT/wBkZcFBSYr+tUPC
##BAZtDTAtQ5ip+X2q6FvN2KiXBJqGnPi1P7zZxEhpzr+1+lBsSGW74Vf2v0r+1+lBkSDfeY4G1IQ0SnF/C4rAEjdTDVRFFnOlZQJ4
##icRyoWUjZrB05v6qaupVlWmosooMyZIo3JICYobLGkBXhbSmBATHkvr7VIkwGfE542q72FKRh050jdkijFuFcyugMfqoAzRE/Kmy
##ErcfaSho1ZBB96u3fMhqS1iILDrZT9YAREpiYp6/ESyjpRc0Yrg0nisVKS85/up+agmEQItzfBwOg/AH/shRYyCp2hHbB/2KFyEA
##6F/malevKGGE/s60/DHqOn28JtpoBiWu0P3ToNETAzeeNdofuu0P3U+JE4aISi8V8O/318T+Cu48KC7iB54LcD907BMBq1aaEiFx
##GErFqpZ3PwBTcXklJM0eIMHZhy01Dc5Ouu6/FElq83JCY61MphCSRGNpWi7AhKWJ+6QAS5scE52mu++td99aLT4xGIRimsIAkGxB
##8UFksDitGeUFgwu68b02cAABDLxmjm5IBK2n4Kh6hGXxoxajKOX/AJSQw5/9kRuAucNHVvypniqSurenIlAJqi9TCOJohfwfz4JS
##VIZGhp16nTQ6045UCBLVz0rf9v7rf9v7oxLLKTC/149/vpDjQrSxvUW0a0Fwxjk+9QYlk32oMSBDDs5n4q1+KfjU1FQwyOzRxVM3
##5SM+9TBtQCJNG/OkkkbrUeOaWnkqVfmoaUCgQzhqzaYnQeCULZQB4xX9b+6/rf3WOakTZuUBTI0uTUH0bC3LXRyoQCEiOkg12W+p
##O5QyllXjvXYfajgIEvvPNpynFfn/ANi1mPLOvhy40YJciGFx+q7XauzcKDYbIbiejs08JS9rv/O9S8lyuBxad5+rrhZfaxSGXLC1
##jwrtD9V2h+qlnFOKvx7/AH18T+Cu48PBLAlgvFHdP6Hh2DiV2ni1A+twIwjm0nGsghrsdnyBJHBuEmCKn4lCMkBmDFCBcy/CuwcW
##hSkkkMOSvgvwoNILMTJPxUpMGSOIiz9f+yQQe4oXgpmCkhpZijxsoCBQnrAGsHhPHKEw6hQ7S0EkeDzKkudRe7LSeOFiogjjtXZf
##auy+1MGLYKgiYPEpN8WlxU4ESwg/FCszEyXExpv4NeZJGimMVBAqQMgTOdVfCPMplVjnap9Rs3c+lveg7pKAnnP6oTwFP0/dRwBh
##KHV+qMHgZejQMwAMnnmpNllROhjq1ZqiBshtGOlRBaaP5Z+aQQWhV/JD+afFIJJK8E/fgUS/QcETcqEJQkCC84jwCoZFShxxojt0
##FhWILcP4HAikAiB5BREYTUpu95SVqWIm3lliJt/8gH//2Q==
