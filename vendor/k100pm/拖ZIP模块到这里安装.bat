@echo off
rem ============================================================
rem   Keo file zip module tha vao bieu tuong file nay la cai hang loat len dien thoai
rem   Dung push + ksud module install, giong het cai module trong Trinh quan ly KSU
rem   Ho tro .zip, cung co the keo thang thu muc vao
rem ============================================================
chcp 936 >nul
if "%~1"=="" (
    echo.
    echo    Keo file zip module KSU tha vao bieu tuong file nay la cai hang loat len dien thoai
    echo    Nhap dup chuot de chay = Mo hop thoai chon file thu cong ^(chon duoc nhieu file^)
    echo.
)
call "%~dp0bin\k100pm_module.bat" %*
