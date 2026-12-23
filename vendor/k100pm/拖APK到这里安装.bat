@echo off
rem ============================================================
rem   Keo file apk tha vao bieu tuong file nay la cai duoc len dien thoai
rem   Dung push + pm install, vuot qua gioi han cai dat qua USB cua ROM
rem   Ho tro .apk .apks .xapk .apkm, cung co the keo thang thu muc vao
rem ============================================================
chcp 936 >nul
if "%~1"=="" (
    echo.
    echo    Keo file apk tha vao bieu tuong file nay la cai duoc len dien thoai
    echo    Nhap dup chuot de chay = Mo hop thoai chon file thu cong ^(chon duoc nhieu file^)
    echo.
)
call "%~dp0bin\k100pm_apk.bat" %*
