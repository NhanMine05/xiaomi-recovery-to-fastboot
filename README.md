# Xiaomi Recovery-to-Fastboot Studio

[![Test & Build Windows EXE](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/actions/workflows/build-windows.yml/badge.svg)](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/actions/workflows/build-windows.yml)
[![Latest Release](https://img.shields.io/github/v/release/NhanMine05/xiaomi-recovery-to-fastboot)](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/releases/latest)

Chọn ngôn ngữ / Choose language:

- [Tiếng Việt](#tieng-viet)
  - [Yêu cầu](#vi-yeu-cau)
  - [Phần 1: Cài đặt công cụ & Chuyển đổi ROM](#vi-phan-1)
  - [Phần 2: Flash ROM trực tiếp](#vi-phan-2)
  - [Tính năng bổ sung (ADB, Flash `.img` & Vendor Boot No-AVB)](#vi-bo-sung)
  - [Lưu ý quan trọng](#vi-luu-y)
- [English](#english)
  - [Requirements](#en-requirements)
  - [Part 1: Setup Tools & Convert ROM](#en-part-1)
  - [Part 2: Direct Fastboot Flash](#en-part-2)
  - [Additional Features (ADB, Quick `.img` & Vendor Boot No-AVB)](#en-extras)
  - [Important Notes](#en-notes)
- [Build from Source / Developer Guide](#dev-guide)

---

<a id="tieng-viet"></a>
# Tiếng Việt

Ứng dụng Windows (Python / PySide6) giúp chuyển đổi **Xiaomi / Redmi / POCO Recovery ROM** (`.zip` chứa `payload.bin`, MIUI 13–14+ / HyperOS A/B & Virtual A/B) thành **Fastboot ROM** sẵn sàng flash, đi kèm trình **Flash trực tiếp**, **nhận diện ADB / Reboot mọi chế độ**, **Flash nhanh tệp `.img`** và **Vendor Boot No-AVB Studio**.

> [!WARNING]
> Flash ROM có thể xóa sạch dữ liệu hoặc làm máy không khởi động được nếu thao tác sai. Hãy sao lưu dữ liệu quan trọng trước khi thực hiện và tự chịu trách nhiệm với thiết bị của mình.

> [!NOTE]
> **Chính sách chống Brick:** Ứng dụng **không bao giờ** tạo `flash_all_lock.bat` hay bất kỳ lệnh khóa bootloader (`oem lock` / `flashing lock`) nào, đồng thời luôn nhúng kiểm tra mã máy (`fastboot getvar product`) trước khi flash.

<a id="vi-yeu-cau"></a>
## Yêu cầu

- Máy tính **Windows 10/11 (64-bit)** (tải bản `.exe` độc lập tại [GitHub Releases](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/releases/latest))
- Điện thoại **đã mở khóa bootloader** (`unlocked: yes`)
- Tệp Recovery `ROM.zip` (chứa `payload.bin`) đúng mã máy (**codename**)
- Cáp USB truyền dữ liệu ổn định và pin điện thoại trên **60%**
- Đã sao lưu toàn bộ dữ liệu quan trọng

<a id="vi-phan-1"></a>
## Phần 1: Cài đặt công cụ & Chuyển đổi ROM

### Bước 1: Cài binary & Driver USB

1. Tải tệp Recovery `ROM.zip` về máy tính.
2. Mở ứng dụng, chọn tab **Công cụ & Binary**.
3. Bấm **Tải tất cả công cụ thiếu** để tải tự động `payload-dumper-go.exe`, `Android Platform-Tools` (`fastboot.exe`, `adb.exe`, DLL) và `lpmake.exe`.
4. Nếu máy tính chưa có driver USB **Qualcomm 9008 / MediaTek VCOM**, bấm **Cài đặt Driver Qcom & MTK** (từ thư mục `./drivers/` với quyền Quản trị UAC) hoặc bấm **Tải / Kiểm tra cập nhật** để mở trang tải driver.

### Bước 2: Chuyển đổi Recovery ROM sang Fastboot ROM

1. Chuyển sang tab **Chuyển đổi ROM**.
2. **Kéo thả** tệp `ROM.zip` vào khung thả tệp (hoặc bấm **Chọn tệp ROM (.zip)**).
3. Kiểm tra mã máy, phiên bản ROM và chọn/bỏ chọn các phân vùng trong **Danh sách phân vùng** (có nút **Chọn tất cả / Bỏ chọn tất cả** và checkbox tổng trên tiêu đề bảng).
4. Chọn chế độ xuất Fastboot ROM:
   - **Hybrid Fastboot (`fastbootd`)** *(Khuyên dùng)*: Nhanh, ít tốn ổ cứng, không cần biết kích thước `super`.
   - **MiFlash `super.img` (`lpmake`)** *(Nâng cao)*:
     1. Đưa điện thoại vào chế độ **Fastboot** (hoặc đang ở ADB thì dùng tab **Flash .img & Reboot** để khởi động sang Fastboot) và cắm cáp USB.
     2. Bấm **Điền từ thiết bị** để tự điền kích thước phân vùng `super` (hoặc nhập thủ công dạng `bytes` / mã hex `0x...`).
5. Tại mục **Đóng gói nén bổ sung**, chọn **Chỉ tạo thư mục sẵn sàng flash** (hoặc kèm `.zip` / `.tgz` chuẩn MiFlash).
6. Bấm **Bắt đầu chuyển đổi** và chờ hoàn tất.

Thư mục Fastboot ROM sau khi xuất có cấu trúc:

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

1. Bấm **Mở trong tab Flash** sau khi chuyển đổi xong, hoặc chuyển sang tab **Flash trực tiếp** rồi **kéo thả thư mục ROM** vào khung **Thư mục Fastboot ROM nguồn** (hoặc bấm **Chọn thư mục ROM**).
2. Kiểm tra điện thoại đang ở chế độ **Fastboot** (nếu máy đang kết nối qua ADB, bấm nút **Khởi động sang Fastboot** ngay trong khung thiết bị).
3. Thông tin thiết bị đã đọc trước đó sẽ được tự động giữ nguyên; bạn cũng có thể bấm **Đọc từ thiết bị đang kết nối** để làm mới.
4. Chọn chế độ flash:
   - **Cập nhật (Giữ dữ liệu)** — giữ lại ứng dụng và dữ liệu cá nhân.
   - **Flash sạch (Xóa toàn bộ dữ liệu)** — xóa `metadata` và `userdata` (khôi phục cài đặt gốc).
5. Tùy chọn thêm nếu cần: **Bỏ qua `abl`**, **Bỏ qua `init_boot`**, **Bỏ qua `modem / modemfirmware`**, **Bỏ qua `boot.img`**, và bật/tắt **Tự động khởi động lại sau khi flash**.
6. Đảm bảo cả 3 mục **Kiểm tra an toàn trước khi Flash** đều **Đạt** (kết nối Fastboot, Bootloader đã mở khóa, khớp mã máy). **Nếu sai mã máy, dừng lại ngay.**
7. Bấm **Bắt đầu Flash ROM**, hoàn tất hộp thoại xác nhận kép và chờ chạy xong. Không rút cáp USB trong khi flash.

<a id="vi-bo-sung"></a>
## Tính năng bổ sung

- **Tab `Flash .img & Reboot`**:
  - Tự động nhận diện cả **ADB** (`Hệ thống / Recovery / Sideload`) và **Fastboot / Fastbootd**.
  - **Reboot nhanh 1 chạm** vào mọi chế độ: **Hệ thống (System)**, **Bootloader (Fastboot)**, **Fastbootd**, **Recovery**, **EDL (9008)**.
  - **Flash nhanh tệp `.img`**: Kéo thả tệp `boot.img`, `init_boot.img`, `vendor_boot.img`, `recovery.img`, `dtbo.img`, `super.img`..., tự nhận diện phân vùng đích và chọn Slot (`Mặc định`, `_a`, `_b`, hoặc cả hai Slot A & B).
- **Tab `Vendor Boot No-AVB`**:
  - Phân tích cấu trúc `vendor_boot.img` (VNDRBOOT v3/v4, `vermagic`, DTB, bootconfig, `fstab*`, `AVB0`).
  - Vá tắt AVB / dm-verity trong `fstab*` (giữ nguyên mã hóa dữ liệu FBE, nén lại LZ4 Legacy HC-12, cập nhật `AVB0` SHA-256 hash footer) và tự động xác minh sau khi vá.
  - So sánh 2 ảnh (`Diff`) kèm cảnh báo lệch `vermagic` (tránh flash chéo ảnh CN / Global không tương thích kernel).

<a id="vi-luu-y"></a>
## Lưu ý quan trọng

- **Anti-Rollback (ARB):** Không flash ROM có chỉ số chống hạ cấp thấp hơn chỉ số hiện tại của máy.
- **Máy đã nạp bản vá ABL / efisp:** Nên bật tùy chọn **Bỏ qua `abl`** trong tab Flash trực tiếp hoặc kiểm tra xem có cần nạp lại bản vá trước khi khởi động hay không.
- **Vendor Boot No-AVB:** Chỉ vá từ tệp `vendor_boot.img` đúng phiên bản ROM đang dùng — không flash chéo khi `vermagic` kernel khác nhau.
- **Khi flash phân vùng báo lỗi:** Hộp thoại sẽ hỏi **Thử lại / Bỏ qua & Tiếp tục / Dừng Flash**. Không khởi động lại máy vội khi phân vùng hệ thống/khởi động bị lỗi; hãy giữ máy ở Fastboot, sao chép nhật ký (log) và kiểm tra nguyên nhân trước.

[⬆️ Quay lại đầu trang](#tieng-viet)

---

<a id="english"></a>
# English

A Windows desktop utility (Python / PySide6) that converts **Xiaomi / Redmi / POCO Recovery ROMs** (`.zip` containing `payload.bin`, MIUI 13–14+ / HyperOS on A/B & Virtual A/B devices) into ready-to-flash **Fastboot ROMs**, complete with a **Direct Fastboot Flasher**, **ADB / Multi-Mode Quick Reboot**, **Quick `.img` Flasher**, and **Vendor Boot No-AVB Studio**.

> [!WARNING]
> Flashing a ROM can wipe all user data or brick your device if done incorrectly. Back up your important data first and proceed at your own risk.

> [!NOTE]
> **Anti-Brick Policy:** This application **never** generates `flash_all_lock.bat` or any bootloader relock command (`oem lock` / `flashing lock`), and always embeds a `fastboot getvar product` codename check before flashing.

<a id="en-requirements"></a>
## Requirements

- **Windows 10/11 (64-bit)** PC (download the standalone `.exe` from [GitHub Releases](https://github.com/NhanMine05/xiaomi-recovery-to-fastboot/releases/latest))
- A device with an **unlocked bootloader** (`unlocked: yes`)
- A Recovery `ROM.zip` (containing `payload.bin`) matching your exact device **codename**
- A reliable data-transfer USB cable and battery above **60%**
- Important personal data backed up

<a id="en-part-1"></a>
## Part 1: Setup Tools & Convert ROM

### Step 1: Install Binaries & USB Drivers

1. Download the Recovery `ROM.zip` file to your PC.
2. Launch the app and open **Tools & Binaries**.
3. Click **Download All Missing** to install `payload-dumper-go.exe`, `Android Platform-Tools` (`fastboot.exe`, `adb.exe`, DLLs), and `lpmake.exe`.
4. If **Qualcomm 9008 / MediaTek VCOM** USB drivers are missing, click **Install Qcom & MTK Driver** (installs local packages from `./drivers/` with Administrator UAC confirmation) or click **Download / Check Updates** to open the driver download page.

### Step 2: Convert Recovery ROM to Fastboot ROM

1. Switch to **Convert ROM**.
2. **Drag and drop** your `ROM.zip` into the drop zone (or click **Select ROM (.zip)**).
3. Review the detected codename, version, and partition table (use the header master checkbox or **Select All / Deselect All** to customize partitions).
4. Choose the Fastboot output mode:
   - **Hybrid Fastboot (`fastbootd`)** *(Recommended)*: Fast, lower disk overhead, does not require exact `super` sizing.
   - **MiFlash `super.img` (`lpmake`)** *(Advanced)*:
     1. Boot your phone into **Fastboot** mode and connect via USB.
     2. Click **Fill from Device** to auto-fill the `super` partition size (or enter a valid decimal byte count or `0x` hex value manually).
5. Under **Optional archive export**, select **Ready-to-flash folder only** (or add `.zip` / `.tgz` export).
6. Click **Start Conversion** and wait for completion.

The generated Fastboot ROM folder structure:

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
## Part 2: Direct Fastboot Flash

1. Click **Open in Flash Tab** after conversion, or open **Direct Flash** and **drag and drop the ROM folder** into **Fastboot ROM Folder** (or click **Browse ROM Folder**).
2. Ensure the device is in **Fastboot** mode (if detected via ADB, click **Reboot to Fastboot** right inside the device panel).
3. Previously read device info persists automatically across tabs; click **Read from Connected Device** anytime to refresh.
4. Select the flash mode:
   - **Update (Keep Data)** — preserves apps and personal data.
   - **Clean Flash (Format Data)** — erases `metadata` and `userdata` (factory reset).
5. Configure optional toggles if needed: **Skip `abl`**, **Skip `init_boot`**, **Skip `modem / modemfirmware`**, **Skip `boot.img`**, and **Auto-reboot after flashing**.
6. Verify all 3 **Automated Pre-Flight Safety Checks** show **Passed** (Fastboot connected, Bootloader unlocked, Codename match). **If the codename does not match, stop immediately.**
7. Click **Start Direct Flash**, complete the double confirmation dialog, and wait until finished. Do not disconnect the USB cable during flashing.

<a id="en-extras"></a>
## Additional Features

- **`Quick Flash & Reboot` Tab**:
  - Auto-detects both **ADB** (`System / Recovery / Sideload`) and **Fastboot / Fastbootd**.
  - **1-Click Quick Reboot** into all modes: **System**, **Bootloader (Fastboot)**, **Fastbootd**, **Recovery**, and **EDL (9008)**.
  - **Quick `.img` Flasher**: Drag and drop single images (`boot.img`, `init_boot.img`, `vendor_boot.img`, `recovery.img`, `dtbo.img`, `super.img`, etc.) with automatic partition detection and target slot selection (`Default`, `_a`, `_b`, or `Both A & B`).
- **`Vendor Boot No-AVB` Studio**:
  - Inspects `vendor_boot.img` (VNDRBOOT v3/v4, kernel `vermagic`, DTB, bootconfig, `fstab*`, `AVB0` hash validity).
  - Strips AVB / dm-verity flags from `fstab*` while preserving FBE encryption, repacks with LZ4 Legacy HC-12, recalculates the unsigned `AVB0` SHA-256 hash footer, and auto-verifies the output.
  - Compares two images (**Diff**) with prominent `vermagic` mismatch warnings to prevent incompatible CN/Global cross-flashing.

<a id="en-notes"></a>
## Important Notes

- **Anti-Rollback (ARB):** Never flash a ROM with a lower anti-rollback index than your device's current index.
- **Devices with ABL / efisp patches:** Enable **Skip `abl`** in Direct Flash or verify whether patches need to be re-flashed before booting.
- **Vendor Boot No-AVB:** Always patch the `vendor_boot.img` matching your installed ROM build — never cross-flash images with mismatched kernel `vermagic`.
- **If a partition fails to flash:** Use the interactive **Retry / Skip & Continue / Stop Flashing** prompt. Do not immediately reboot if a critical boot/system partition fails; keep the phone in Fastboot, copy the log, and diagnose first.

[⬆️ Back to top](#english)

---

<a id="dev-guide"></a>
## Build from Source / Developer Guide

Requires **Windows 10/11** and **Python 3.11+**:

```powershell
git clone https://github.com/NhanMine05/xiaomi-recovery-to-fastboot.git
cd xiaomi-recovery-to-fastboot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Run tests and build standalone `.exe`:

```powershell
pytest -v
pyinstaller --clean --noconfirm build.spec
```
