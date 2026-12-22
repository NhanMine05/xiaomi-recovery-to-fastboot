#!/usr/bin/env bash
# Build a Debian/Ubuntu .deb package from the compiled PyInstaller Linux binary.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
BIN_SRC="${1:-$REPO_ROOT/dist/XiaomiRecoveryToFastbootStudio}"
OUT_DIR="${2:-$REPO_ROOT/dist}"

if [ ! -x "$BIN_SRC" ]; then
    echo "[ERROR] Compiled Linux binary not found or not executable: $BIN_SRC" >&2
    exit 1
fi

APP_VERSION="$(python3 -c "import re, pathlib; m = re.search(r'APP_VERSION\s*=\s*\"([^\"]+)\"', pathlib.Path('$REPO_ROOT/core/models.py').read_text(encoding='utf-8')); print(m.group(1) if m else '1.2.0')")"
PKG_NAME="xiaomi-recovery-to-fastboot-studio"
ARCH="amd64"
DEB_PATH="$OUT_DIR/${PKG_NAME}_${APP_VERSION}_${ARCH}.deb"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT
PKG_ROOT="$WORK_DIR/pkg"

install -dm755 \
    "$PKG_ROOT/DEBIAN" \
    "$PKG_ROOT/opt/xiaomi-recovery-to-fastboot" \
    "$PKG_ROOT/usr/bin" \
    "$PKG_ROOT/usr/share/applications" \
    "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps"

# Standalone ELF binary
install -Dm755 "$BIN_SRC" "$PKG_ROOT/opt/xiaomi-recovery-to-fastboot/XiaomiRecoveryToFastbootStudio"

# CLI launcher in /usr/bin
cat > "$PKG_ROOT/usr/bin/xiaomi-recovery-to-fastboot" <<'EOF'
#!/usr/bin/env bash
exec /opt/xiaomi-recovery-to-fastboot/XiaomiRecoveryToFastbootStudio "$@"
EOF
chmod 755 "$PKG_ROOT/usr/bin/xiaomi-recovery-to-fastboot"

# Desktop entry & scalable icon
install -Dm644 "$SCRIPT_DIR/xiaomi-recovery-to-fastboot.desktop" \
    "$PKG_ROOT/usr/share/applications/xiaomi-recovery-to-fastboot.desktop"
install -Dm644 "$SCRIPT_DIR/xiaomi-recovery-to-fastboot.svg" \
    "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/xiaomi-recovery-to-fastboot.svg"
sed -i 's/\r$//' "$PKG_ROOT/usr/share/applications/xiaomi-recovery-to-fastboot.desktop"

INSTALLED_SIZE="$(du -sk "$PKG_ROOT/opt" "$PKG_ROOT/usr" | awk '{sum += $1} END {print sum}')"

cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${APP_VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Maintainer: NhanMine05 <https://github.com/NhanMine05/xiaomi-recovery-to-fastboot>
Homepage: https://github.com/NhanMine05/xiaomi-recovery-to-fastboot
Depends: libxcb-cursor0, libxkbcommon-x11-0, libegl1, libgl1, libdbus-1-3, libfontconfig1, libglib2.0-0
Recommends: android-sdk-platform-tools-common
Suggests: adb, fastboot, scrcpy
Description: Xiaomi / Redmi / POCO Recovery-to-Fastboot Studio
 Desktop workstation for converting Xiaomi / Redmi / POCO Recovery ROMs
 (payload.bin) into Fastboot ROMs (Hybrid fastbootd and MiFlash super.img),
 Direct Fastboot Flasher, Quick .img Flash & Multi-Mode Reboot, ADB Xiaomi
 Debloater, Scrcpy mirroring, and Vendor Boot No-AVB patching.
EOF

cat > "$PKG_ROOT/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
EOF
chmod 755 "$PKG_ROOT/DEBIAN/postinst"

cat > "$PKG_ROOT/DEBIAN/postrm" <<'EOF'
#!/usr/bin/env bash
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
EOF
chmod 755 "$PKG_ROOT/DEBIAN/postrm"

mkdir -p "$OUT_DIR"
dpkg-deb --build --root-owner-group "$PKG_ROOT" "$DEB_PATH"
echo "[OK] Built Debian package: $DEB_PATH"
ls -lh "$DEB_PATH"
