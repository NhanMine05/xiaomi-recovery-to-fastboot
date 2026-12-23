## Xiaomi Recovery-to-Fastboot Studio v1.3.0

### Tiếng Việt — Thay đổi chính

#### Tính năng mới
- **Tab `K100 Pro / Max Tool` (tích hợp trọn bộ `K100ProMax_Tool_1.31_VI`):**
  - Nhúng sẵn toàn bộ dữ liệu `vendor/k100pm/` (105 file) để build `.exe` / binary Linux chạy độc lập không cần thư mục ngoài. Dữ liệu ghi (`logs/`, `_tmp/`, `_out/`, `_backup/`, `.rootmode`) lưu bền vững tại `k100_data/` cạnh file chạy.
  - Quét thiết bị tự động (`ADB`, `su`, phát hiện giả khóa `SFB1` trên `efisp`, `Fastboot`), dropdown chọn máy (`athens` / `songyuan`) và phiên bản OS (`306`–`409`).
  - Đầy đủ chức năng `[1]`–`[17]` và `[15-1]`–`[15-10]`: mở khóa chuẩn (Phím cứng / Tự động), Giả khóa BL, Gỡ giả khóa, Chỉ mở khóa Superfastboot, hướng dẫn tự cứu Chấm than đỏ `[16]`.
  - **Root tạm thời 1 chạm `[8]`** hỗ trợ cả **CVE-2026-98260** và **CVE-2026-64560** (tự chọn payload, kiểm tra SHA-256 cả 7 payload, kiểm tra kernel sạch, preflight chỉ đọc, vòng lặp kèm kiểm tra `boot_id` & stall check, giải mã lỗi `GATE_WHY`).
  - Root/Gỡ Root 1 chạm (`[12]`/`[13]`), sao lưu 5 phân vùng (`[6]`), sửa quyền shell KSU (`[15-5]`), đổi mode `98260 ↔ 64560` (`[15-6]`).
  - Cài KernelSU APK (`[15-8]`), cài APK/XAPK/APKS/APKM bypass chặn USB (`[15-9]`), cài hàng loạt Module `.zip` (`[15-10]`), Scrcpy preset (`[15-1]`), ADB WiFi (`[15-2]`), chụp/quay màn hình (`[15-3]`), tắt/bật OTA (`[15-4]`).
  - Tự kiểm tra toàn diện (`[7]`), chẩn đoán logcat/crash/sửa ADB daemon (`[15-7]`), giải phóng tiến trình (`[14]`), mở bộ cài driver đi kèm, bảng lệnh thủ công có xác nhận kép cho lệnh nguy hiểm.
- **Tab `CMD / Terminal` tích hợp:**
  - Shell tương tác (`cmd.exe` UTF-8 trên Windows, `bash`/`sh` trên Linux) nạp sẵn `PATH` cho `adb`, `fastboot`, `scrcpy`, `./bin/`.
  - Hỗ trợ **kéo-thả file / thư mục** trực tiếp vào cửa sổ CMD hoặc ô nhập lệnh (tự bọc ngoặc kép khi có dấu cách/ký tự đặc biệt).
  - Lịch sử lệnh (mũi tên Lên/Xuống), `Ctrl+L` xóa màn hình, nút lệnh nhanh, đổi thư mục làm việc và mở CMD ngoài.

#### Sửa lỗi & Cải tiến
- **Flash cả 2 slot (`_ab` và `_a` + `_b`) & chuẩn hóa file `.bat` / `.sh` theo Xiaomi gốc:**
  - Cập nhật `core/script_generator.py` và `core/flasher.py` để flash phân vùng vật lý A/B với hậu tố **`_ab`** (`abl_ab`, `boot_ab`, `vendor_boot_ab`, `init_boot_ab`, `dtbo_ab`, `vbmeta_ab`, ...), giữ nguyên phân vùng đơn (`super`, `rescue`, `misc`, `metadata`, `userdata`, ...).
  - Chế độ Hybrid (`fastbootd`) flash logical partitions vào cả `_a` và `_b`.
  - Bổ sung kiểm tra `getvar product`, `anti_version.txt`, `platform_security_patch.txt` *(chỉ bản giữ dữ liệu khi có file)*, `crc` (`crclist`/`sparsecrclist`), `erase boot_ab`, `erase imagefv_ab`, đúng thứ tự Xiaomi gốc. Vẫn giữ cơ chế chống brick: **không bao giờ** tạo `flash_all_lock.bat` hay lệnh khóa bootloader.
- **Sửa hiển thị `Slot ?` ở tab `Flash trực tiếp`:** Tự động đọc ngầm lại thông tin khi chuyển tab nếu Fastboot thiếu `current_slot`, hiển thị gọn dạng `A / 2` (hoặc `— / —`).
- **Sửa lỗi log chỉ hiện `…` khi giải nén `payload.bin`:** Thêm lọc ký tự `…` / dấu chấm trong `log_sanitizer.py` và tự động dùng cờ `-m` (`-machine-readable`) cho `payload-dumper-go` để hiển thị rõ từng phân vùng và thanh tiến trình % chính xác.
- **Chặn lăn chuột đổi nhầm giá trị (`BlockWheelOnInputsFilter`):** Vô hiệu hóa đổi giá trị bằng con lăn chuột trên `QSpinBox` / `QComboBox` đang đóng và chuyển tiếp sự kiện cuộn mượt lên `QScrollArea`.
- **Sửa menu trái & icon tab:** Hợp nhất `NAV_DEFS` để không bao giờ lệch tên tab / mất nhãn `Cài đặt`, thêm icon SVG `key`.

#### Tệp tải về
- **Windows 10/11 (x64):** `XiaomiRecoveryToFastbootStudio.exe` *(đã nhúng sẵn K100 Tool)*
- **Linux CachyOS / Arch (x64):** `XiaomiRecoveryToFastbootStudio-linux-x64.tar.gz`
- **Linux Ubuntu / Debian / Mint (amd64):** `xiaomi-recovery-to-fastboot-studio_1.3.0_amd64.deb`

---

### English — Highlights

#### New Features
- **Integrated `K100 Pro / Max Tool` tab (`K100ProMax_Tool_1.31_VI`):** Bundles all 105 runtime files under `vendor/k100pm/` (writable outputs stored beside the binary in `k100_data/`), covering full `[1]`–`[17]` and `[15-1]`–`[15-10]` workflows, CVE-2026-98260 & CVE-2026-64560 temporary root, Fake-Relock / Unlock / Restore, 5-partition backup, APK/split-APK & root module batch install, Scrcpy presets, wireless ADB, screenshot/record, OTA toggle, self-test with SHA-256 verification for all 7 payloads, diagnostics, process cleanup, and manual command console.
- **Integrated `CMD / Terminal` tab:** Interactive `cmd.exe` / `bash` shell with pre-configured `PATH` (`adb`, `fastboot`, `scrcpy`, `./bin/`), **drag-and-drop file/folder path insertion**, Up/Down command history, `Ctrl+L` clear, quick buttons, and external terminal launch.

#### Fixes & Improvements
- **Dual-slot flashing (`_ab` & `_a`/`_b`) and official Xiaomi `.bat`/`.sh` script parity:** Flashes A/B physical partitions with `_ab`, Hybrid `fastbootd` logical partitions to both `_a` and `_b`, adds `anti_version.txt`, `platform_security_patch.txt` (keep-data), `crc`, `erase boot_ab`, and `erase imagefv_ab` while preserving the strict anti-brick policy (never emits bootloader relock commands).
- **Fixed `Slot ?` in Direct Flash tab:** Automatically refreshes silently when `current_slot` is missing on Fastboot and renders clean `A / 2` / `— / —`.
- **Fixed `payload.bin` extraction ellipsis (`…`) log spam:** Added ellipsis filtering to `log_sanitizer.py` and auto-enabled `payload-dumper-go -m` (`-machine-readable`) for clean per-partition logs and accurate progress percentages.
- **Blocked accidental mouse-wheel edits** on `QSpinBox` and closed `QComboBox` widgets via global `BlockWheelOnInputsFilter`, forwarding scroll cleanly to `QScrollArea`.
- **Fixed sidebar navigation labels & key icon** via single-source `NAV_DEFS` and new SVG `key` icon.

#### Release Assets
- **Windows 10/11 (x64):** `XiaomiRecoveryToFastbootStudio.exe`
- **Linux CachyOS / Arch (x64):** `XiaomiRecoveryToFastbootStudio-linux-x64.tar.gz`
- **Linux Ubuntu / Debian / Mint (amd64):** `xiaomi-recovery-to-fastboot-studio_1.3.0_amd64.deb`
