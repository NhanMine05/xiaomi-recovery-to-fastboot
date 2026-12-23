## Xiaomi Recovery-to-Fastboot Studio v1.3.1

### Tiếng Việt — Các lỗi đã sửa
- **Chuẩn hóa định dạng `flash_all.bat` & `flash_all_except_data.bat` giống y hệt file Xiaomi MiFlash gốc:**
  - Gỡ bỏ toàn bộ phần wrapper rườm rà (`@echo off`, `setlocal`, banner, `:step_N`, `:ask_on_error`).
  - Xuất đúng cú pháp gọn chuẩn gốc: `fastboot %* getvar product ... || echo Missmatching image and device`, `::check anti_version`, `::check security patch level` *(bản giữ dữ liệu khi có file)*, `getvar crc` (`crclist`/`sparsecrclist`), `erase boot_ab`, `erase imagefv_ab`, `fastboot %* flash <part>_ab %~dp0images/<part>.img || @echo "Flash <part> error" && exit 1`, `set_active a`, `reboot`.
  - Vẫn giữ nguyên chính sách chống brick: **không bao giờ** tạo `flash_all_lock.bat` hay lệnh khóa bootloader.
- **Sửa icon file `.exe` trên Windows:** Nhúng icon `ui/assets/app_icon.ico` (7 kích thước `16×16` → `256×256`, logo Xiaomi Studio màu cam trên nền tối bo góc) vào `XiaomiRecoveryToFastbootStudio.exe`.
- **Sửa lỗi Release không đính kèm file build trên GitHub Actions:** Chuyển bước checkout release notes lên trước 3 bước `download-artifact` trong `.github/workflows/build-windows.yml`.

### Tệp tải về
- **Windows 10/11 (x64):** `XiaomiRecoveryToFastbootStudio.exe`
- **Linux CachyOS / Arch (x64):** `XiaomiRecoveryToFastbootStudio-linux-x64.tar.gz`
- **Linux Ubuntu / Debian / Mint (amd64):** `xiaomi-recovery-to-fastboot-studio_1.3.1_amd64.deb`

---

### English — Fixes
- **Official Xiaomi MiFlash format for `flash_all.bat` & `flash_all_except_data.bat`:** Removed verbose wrapper boilerplate (`@echo off`, `setlocal`, banner, `:step_N`, `:ask_on_error`) and switched to exact concise Xiaomi MiFlash syntax (`fastboot %* flash <part>_ab %~dp0images/<part>.img || @echo "Flash <part> error" && exit 1`, `getvar product`, `anti_version`, optional `platform_security_patch` in keep-data, `crc`, `erase boot_ab`, `erase imagefv_ab`, `set_active a`, `reboot`). Still never emits `flash_all_lock.bat` or bootloader lock commands.
- **Windows EXE icon:** Embedded multi-size `ui/assets/app_icon.ico` (`16×16` to `256×256`).
- **GitHub Actions Release assets fix:** Reordered checkout before artifact downloads so all 3 release files attach properly.

### Release Assets
- **Windows 10/11 (x64):** `XiaomiRecoveryToFastbootStudio.exe`
- **Linux CachyOS / Arch (x64):** `XiaomiRecoveryToFastbootStudio-linux-x64.tar.gz`
- **Linux Ubuntu / Debian / Mint (amd64):** `xiaomi-recovery-to-fastboot-studio_1.3.1_amd64.deb`
