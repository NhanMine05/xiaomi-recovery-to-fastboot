<a id="top"></a>

# Xiaomi Recovery-to-Fastboot Studio

[![Test & Build Windows EXE](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/actions/workflows/build-windows.yml/badge.svg)](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/actions/workflows/build-windows.yml)
[![Latest Release](https://img.shields.io/github/v/release/NhanMine05/xiaomi-recovery-to-fastboot?label=Download%20EXE)](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/releases/latest)

**Hướng dẫn chuyển đổi và flash ROM Xiaomi / Redmi / POCO trên Windows**  
**Windows Guide to Converting & Flashing Xiaomi / Redmi / POCO ROMs**

Chọn ngôn ngữ / Choose language:

- [Tiếng Việt](#tieng-viet)
  - [Tải về & Yêu cầu](#vi-yeu-cau)
  - [Phần 1: Cài đặt công cụ & Chuyển đổi ROM](#vi-phan-1)
  - [Phần 2: Flash ROM trực tiếp](#vi-phan-2)
  - [Các tiện ích bổ sung (v1.1.0)](#vi-tien-ich)
  - [Lưu ý an toàn quan trọng](#vi-luu-y)
- [English](#english)
  - [Download & Requirements](#en-requirements)
  - [Part 1: Setup Tools & Convert ROM](#en-part-1)
  - [Part 2: Direct Flash ROM](#en-part-2)
  - [Extra Tools (v1.1.0)](#en-extras)
  - [Important Safety Notes](#en-notes)
- [Chạy từ mã nguồn / Build from Source](#build-from-source)

---

<a id="tieng-viet"></a>
# Tiếng Việt

Công cụ Windows giúp chuyển đổi **Recovery ROM (`.zip` chứa `payload.bin`, MIUI 13–14+ / HyperOS A/B & Virtual A/B)** sang **Fastboot ROM** sẵn sàng flash (hỗ trợ cả **Hybrid Fastboot `fastbootd`** và **MiFlash `super.img`**), kèm trình Flash trực tiếp, nhận diện ADB/Fastboot, Reboot nhanh mọi chế độ, flash lẻ `.img` và vá **Vendor Boot No-AVB**.

> [!WARNING]
> Flash ROM có thể xóa toàn bộ dữ liệu hoặc gây treo máy nếu chọn sai bản ROM/mã máy. Hãy sao lưu dữ liệu quan trọng trước khi thực hiện và tự chịu trách nhiệm với thiết bị của mình.
>
> **Chính sách chống Brick:** Công cụ **không bao giờ** tạo `flash_all_lock.bat` hay chạy lệnh khóa bootloader (`fastboot oem lock`).

<a id="vi-yeu-cau"></a>
## Tải về & Yêu cầu

- **Tải ứng dụng:** Tải tệp `XiaomiRecoveryToFastbootStudio.exe` tại trang [GitHub Releases](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/releases/latest) (Windows 10/11 64-bit).
- Điện thoại Xiaomi / Redmi / POCO **đã mở khóa Bootloader**.
- Tệp Recovery `ROM.zip` (chứa `payload.bin`) **đúng mã máy (codename)**.
- Cáp USB truyền dữ liệu ổn định và pin điện thoại trên **60%**.
- Đã sao lưu toàn bộ dữ liệu quan trọng.

<a id="vi-phan-1"></a>
## Phần 1: Cài đặt công cụ & Chuyển đổi ROM

### Bước 1: Tải công cụ cần thiết & kiểm tra Driver USB

1. Tải tệp `ROM.zip` về máy tính.
2. Mở ứng dụng, chọn tab **Công cụ & Binary** (`Tools & Binaries`).
3. Bấm **Tải tất cả công cụ thiếu** (`Download All Missing`) để tự động tải `payload-dumper-go.exe`, `Android Platform-Tools` (`fastboot.exe`, `adb.exe`, DLLs) và `lpmake.exe`.
4. Kiểm tra mục **Driver USB Qualcomm & MediaTek**: nếu máy chưa có driver, bấm **Cài đặt Driver Qcom & MTK** (từ thư mục `./drivers/`) hoặc bấm **Tải / Kiểm tra cập nhật** để mở trang tải driver.

### Bước 2: Chuyển đổi Recovery ROM sang Fastboot ROM

1. Chuyển sang tab **Chuyển đổi ROM** (`Convert ROM`).
2. Kéo thả hoặc bấm **Chọn tệp ROM (.zip)** để nạp tệp `ROM.zip` vừa tải.
3. Kiểm tra bảng **Danh sách phân vùng** (có thể dùng checkbox tổng **Chọn tất cả / Bỏ chọn tất cả** hoặc bỏ tích các phân vùng không muốn trích xuất).
4. Chọn chế độ xuất Fastboot ROM:
   - **Hybrid Fastboot (`fastbootd`)** *(Khuyên dùng)*: Nhanh, ít tốn dung lượng ổ đĩa, không cần biết kích thước `super` chính xác.
   - **MiFlash `super.img` (`lpmake`)** *(Nâng cao)*: Đóng gói thành `images/super.img` dạng sparse để flash trực tiếp ở Bootloader hoặc dùng với MiFlash.
     - Nếu chọn chế độ này: đưa điện thoại vào **Fastboot** (giữ **Nguồn + Giảm âm lượng**), cắm cáp USB rồi bấm **Điền từ thiết bị** (`Fill from Device`) để tự động điền kích thước `super` (`bytes` hoặc `0x` hex).
5. Tại mục **Đóng gói nén bổ sung**, chọn **Chỉ tạo thư mục sẵn sàng flash** (hoặc chọn thêm `.zip` / `.tgz` nếu muốn nén lại).
6. Bấm **Bắt đầu chuyển đổi** (`Start Conversion`) và chờ hoàn tất.

Thư mục Fastboot ROM đầu ra có cấu trúc:

```text
output/
└── <codename>_<version>_fastboot/
    ├── images/
    ├── platform-tools/
    ├── flash_all.bat
    ├── flash_all_except_data.bat
    └── rom_manifest.json
```

<a id="vi-phan-2"></a>
## Phần 2: Flash ROM trực tiếp

1. Sau khi chuyển đổi xong, bấm **Mở trong tab Flash** (hoặc mở tab **Flash trực tiếp** rồi **kéo thả thư mục ROM** vào khung *Thư mục Fastboot ROM nguồn*).
2. Đảm bảo điện thoại đang ở chế độ **Fastboot** và kết nối USB.
   - *Mẹo:* Nếu điện thoại đang bật Android có **Gỡ lỗi USB (ADB)**, app sẽ tự nhận ADB và hiện nút **Khởi động sang Fastboot** để chuyển nhanh 1 chạm.
3. Nếu thông tin máy chưa hiển thị, bấm **Đọc từ thiết bị đang kết nối** (`Read from Connected Device`). Trạng thái thiết bị sẽ được giữ nguyên khi bạn chuyển tab.
4. Kiểm tra 3 lớp an toàn đều báo **Đạt**: đã kết nối Fastboot, Bootloader đã mở khóa, và **mã máy khớp chính xác với ROM**. **Nếu không khớp thì dừng lại ngay.**
5. Chọn chế độ Flash:
   - **Cập nhật (Giữ dữ liệu):** Giữ lại ảnh, ứng dụng, dữ liệu cá nhân.
   - **Flash sạch (Xóa toàn bộ dữ liệu):** Xóa `metadata` và `userdata` (bắt buộc khi chuyển vùng ROM hoặc cài mới).
6. *(Tùy chọn)* Tích bỏ qua phân vùng như `abl`, `init_boot`, `modem / modemfirmware`, `boot.img` và bật/tắt **Tự động khởi động lại sau khi flash**.
7. Bấm **Bắt đầu Flash ROM**, hoàn tất hộp thoại **xác nhận kép** (gõ đúng mã máy) và chờ chạy xong. **Không rút cáp USB trong lúc flash.**

<a id="vi-tien-ich"></a>
## Các tiện ích bổ sung (v1.1.0)

- **Flash .img & Reboot (`Quick Flash & Reboot`):**
  - Tự động nhận diện cả **ADB** và **Fastboot / Fastbootd**.
  - Reboot 1 chạm vào tất cả chế độ: **Hệ thống (System)**, **Bootloader (Fastboot)**, **Fastbootd**, **Recovery**, **EDL (9008)**.
  - Kéo thả flash nhanh từng tệp `.img` (`boot`, `init_boot`, `vendor_boot`, `recovery`, `dtbo`, `vbmeta`, `super`...), tự nhận diện tên phân vùng và chọn Slot (`Mặc định`, `_a`, `_b`, hoặc cả 2 Slot).
- **Vendor Boot No-AVB:**
  - Phân tích ảnh `vendor_boot.img` (VNDRBOOT v3/v4, kernel `vermagic`, DTB, `fstab*`, `AVB0`).
  - Vá tắt AVB/dm-verity trong `fstab*` chuẩn **LZ4 Legacy HC-12** + cập nhật `AVB0` SHA-256 hash footer và tự động xác minh.
  - So sánh 2 ảnh (`Diff`) để kiểm tra khớp `vermagic` trước khi flash (tránh flash chéo ROM CN/Global lệch kernel).

<a id="vi-luu-y"></a>
## Lưu ý an toàn quan trọng

- **Anti-Rollback (ARB):** Không flash ROM có chỉ số `anti` thấp hơn chỉ số hiện tại của thiết bị.
- **Thiết bị đã nạp bản vá `abl` / `efisp`:** Kiểm tra xem ROM có ghi đè `abl` hoặc `efisp` hay không — bạn có thể tích **Bỏ qua abl** ở tab **Flash trực tiếp** hoặc bỏ chọn trực tiếp trong bảng phân vùng trước khi chuyển đổi.
- **Khi flash báo lỗi:** Không khởi động lại máy ngay. Nếu app hỏi **Thử lại / Bỏ qua / Dừng**, hãy đọc kỹ log lỗi trước khi quyết định; giữ máy ở Fastboot và sao chép nhật ký để kiểm tra nguyên nhân.

[⬆️ Quay lại đầu trang](#top)

---

<a id="english"></a>
# English

A Windows desktop workstation for converting **Xiaomi / Redmi / POCO Recovery ROMs (`.zip` containing `payload.bin`, MIUI 13–14+ / HyperOS A/B & Virtual A/B)** into ready-to-flash **Fastboot ROMs** (supporting both **Hybrid Fastboot `fastbootd`** and **MiFlash `super.img`**), complete with a Direct Flasher, ADB/Fastboot detection, Multi-Mode Quick Reboot, Quick `.img` Flasher, and **Vendor Boot No-AVB** Studio.

> [!WARNING]
> Flashing a ROM can erase all user data or brick your device if done with the wrong package. Always back up important data first and proceed at your own risk.
>
> **Anti-Brick Policy:** This tool **never** generates `flash_all_lock.bat` or executes any bootloader relock command (`fastboot oem lock`).

<a id="en-requirements"></a>
## Download & Requirements

- **Download:** Grab `XiaomiRecoveryToFastbootStudio.exe` from [GitHub Releases](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/releases/latest) (Windows 10/11 64-bit).
- A Xiaomi / Redmi / POCO device with an **unlocked bootloader**.
- A `payload.bin`-based Recovery `ROM.zip` matching your exact **device codename**.
- A reliable data-transfer USB cable and battery level above **60%**.
- Full backup of important data.

<a id="en-part-1"></a>
## Part 1: Setup Tools & Convert ROM

### Step 1: Download CLI Binaries & Check USB Drivers

1. Download the `ROM.zip` file to your PC.
2. Open the app and go to **Tools & Binaries**.
3. Click **Download All Missing** to automatically install `payload-dumper-go.exe`, `Android Platform-Tools` (`fastboot.exe`, `adb.exe`, DLLs), and `lpmake.exe`.
4. Under **Qualcomm & MediaTek USB Drivers (Windows)**, click **Install Qcom & MTK Driver** (if bundled in `./drivers/`) or **Download / Check Updates** to open the driver download page.

### Step 2: Convert Recovery ROM to Fastboot ROM

1. Go to **Convert ROM**.
2. Drag and drop (or click **Select ROM (.zip)**) to load your `ROM.zip`.
3. Review the **Partitions** table (use the master **Select All / Deselect All** controls or toggle individual partitions as needed).
4. Choose the Fastboot output mode:
   - **Hybrid Fastboot (`fastbootd`)** *(Recommended)*: Faster, lower disk usage, works across A/B devices without requiring exact `super` sizing.
   - **MiFlash `super.img` (`lpmake`)** *(Advanced)*: Repacks logical partitions into a sparse `images/super.img` for bootloader / MiFlash flashing.
     - Boot your phone into **Fastboot** (**Power + Vol Down**), connect USB, and click **Fill from Device** to auto-fill a valid `super` size (decimal bytes or `0x` hex).
5. Under **Optional archive export**, select **Ready-to-flash folder only** (or choose `.zip` / `.tgz` if desired).
6. Click **Start Conversion** and wait for extraction and packaging to finish.

Output structure:

```text
output/
└── <codename>_<version>_fastboot/
    ├── images/
    ├── platform-tools/
    ├── flash_all.bat
    ├── flash_all_except_data.bat
    └── rom_manifest.json
```

<a id="en-part-2"></a>
## Part 2: Direct Flash ROM

1. After conversion, click **Open in Flash Tab** (or open **Direct Flash** and **drag & drop** your Fastboot ROM folder into *Fastboot ROM Folder*).
2. Ensure the device is connected in **Fastboot** mode.
   - *Tip:* If connected via **ADB** (USB Debugging enabled), the app detects it automatically and provides a 1-click **Reboot to Fastboot** button.
3. Click **Read from Connected Device** if device details are not already cached (device state persists automatically across tabs).
4. Verify all 3 safety checks show **Passed** (Fastboot connected, Bootloader unlocked, **Codename matches ROM**). **If codenames do not match, stop immediately.**
5. Choose Flash Mode:
   - **Update (Keep Data):** Preserves photos, apps, and user data.
   - **Clean Flash (Format Data):** Erases `metadata` and `userdata` (required when switching ROM branches or clean installing).
6. *(Optional)* Configure skip options (`abl`, `init_boot`, `modem / modemfirmware`, `boot.img`) and the **Auto-reboot** toggle.
7. Click **Start Direct Flash**, complete the **double confirmation** dialog, and wait until finished. **Do not unplug USB during flashing.**

<a id="en-extras"></a>
## Extra Tools (v1.1.0)

- **Quick Flash & Reboot (`Flash .img & Reboot`):**
  - Detects both **ADB** and **Fastboot / Fastbootd** devices.
  - 1-click reboot into **System**, **Bootloader (Fastboot)**, **Fastbootd**, **Recovery**, or **EDL (9008)**.
  - Drag-and-drop single `.img` flashing (`boot`, `init_boot`, `vendor_boot`, `recovery`, `dtbo`, `vbmeta`, `super`, etc.) with automatic partition detection and slot targeting (`Default`, `_a`, `_b`, or `Both`).
- **Vendor Boot No-AVB Studio:**
  - Inspect `vendor_boot.img` (VNDRBOOT v3/v4, kernel `vermagic`, DTB, `fstab*`, `AVB0` hash validity).
  - Patch AVB/dm-verity flags out of `fstab*` with **LZ4 Legacy HC-12** + updated `AVB0` SHA-256 hash footer and automatic verification.
  - Compare two images (**Diff**) to verify matching kernel `vermagic` before flashing.

<a id="en-notes"></a>
## Important Safety Notes

- **Anti-Rollback (ARB):** Never flash a ROM with a lower anti-rollback index than your device's current index.
- **Devices with `abl` / `efisp` patches:** Check whether the ROM overwrites `abl` or `efisp` — use **Skip `abl`** in **Direct Flash** (or deselect in the Partition Table) if needed.
- **If flashing fails:** Do not reboot immediately. Review the log output before choosing **Retry / Skip / Stop**, and keep the device in Fastboot mode while diagnosing.

[⬆️ Back to top](#top)

---

<a id="build-from-source"></a>
## Chạy từ mã nguồn / Build from Source (Developers)

Requires **Windows 10/11** and **Python 3.11+**:

```powershell
git clone https://github.com/NhanMine05/xiaomi-recovery-to-fastboot.git
cd xiaomi-recovery-to-fastboot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Run tests & build standalone `.exe`:

```powershell
pytest -v
pyinstaller --clean --noconfirm build.spec
```
