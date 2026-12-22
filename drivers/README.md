# Bundled USB Drivers (`drivers/`)

Place signed Windows USB driver packages in this directory so users can install them with 1 click (after UAC Administrator elevation) directly from **Xiaomi Recovery-to-Fastboot Studio**:

## Supported Package Layouts
1. **INF Driver Packages (Recommended)** — extracted `.inf` / `.cat` / `.sys` folders (installed recursively via `pnputil /add-driver "*.inf" /subdirs /install`):
   - `drivers/qualcomm/` — Qualcomm HS-USB QDLoader 9008 (`qcusbser.inf` / `qcser.inf`)
   - `drivers/mediatek/` — MediaTek USB VCOM / Preloader (`usb2ser.inf` / `mtk_*.inf`)
   - `drivers/google_usb/` — Optional Google / Android Fastboot USB (`android_winusb.inf`)
2. **Vendor Installers (Fallback)** — official `.exe` or `.msi` driver installers placed in `drivers/` if raw `.inf` packages are not present.

## Reference & Update Source
Maintainers and end users can check for updated Qualcomm & MediaTek USB driver packages at:

- https://www.gsmofficial.com/oppo-qcom-mtk-driver/

> **Security Note**: The application never scrapes web pages or silently downloads/executes unverified binaries. Clicking **Download / Check Updates** in the UI opens the link above in the user's default browser, and local installation always requires explicit user confirmation + Windows UAC Administrator elevation.
