"""ADB Xiaomi / HyperOS / MIUI app scanner, safe auto-debloater, and 1-click package restorer.

Uses non-destructive per-user package operations over ADB:
- Uninstall: `adb -s <serial> shell pm uninstall --user 0 <pkg>` (does not modify /system)
- Restore:   `adb -s <serial> shell cmd package install-existing <pkg>`

Safety invariant:
- Core Android / MIUI / HyperOS system packages (SystemUI, Settings, SecurityCenter,
  FindDevice, MiAccount, Home/Launcher, PackageInstaller, Telephony, PowerKeeper, GMS, etc.)
  are tagged `CRITICAL` and are NEVER selected by Auto-Debloat.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import QThread, Signal

from core.log_sanitizer import decode_subprocess_bytes, process_log_line
from core.models import get_subprocess_creation_flags


PACKAGE_NAME_RE = re.compile(r"^[a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+$")


class AppCategory(str, Enum):
    SAFE_BLOAT = "safe_bloat"      # Recommended safe Xiaomi/partner bloat & ads (Auto-Debloat target)
    OPTIONAL_MIUI = "optional"     # Optional Xiaomi/Google utility (manual choice only)
    USER_APP = "user"              # User-installed / 3rd-party app (-3)
    SYSTEM_OTHER = "system"        # Other system package (-s)
    CRITICAL = "critical"          # Core OS/MIUI/HyperOS package (bootloop risk, NEVER auto-selected)


@dataclass
class InstalledAppInfo:
    package_name: str
    label_vi: str
    label_en: str
    category: AppCategory
    is_system: bool
    is_uninstalled: bool = False

    def display_label(self, lang: str) -> str:
        return self.label_vi if lang == "vi" else self.label_en


# ================= CURATED XIAOMI / HYPEROS / MIUI PACKAGE DATABASE =================
# Format: package_name -> (vi_description, en_description, AppCategory)
KNOWN_PACKAGES: Dict[str, Tuple[str, str, AppCategory]] = {
    # --- Ads, Telemetry & Daemon (SAFE AUTO-DEBLOAT) ---
    "com.miui.msa.global": ("Quảng cáo hệ thống MIUI (MSA)", "MIUI System Ads (MSA)", AppCategory.SAFE_BLOAT),
    "com.miui.systemAdSolution": ("Giải pháp quảng cáo MIUI/HyperOS", "MIUI/HyperOS System Ad Solution", AppCategory.SAFE_BLOAT),
    "com.miui.analytics": ("Thu thập dữ liệu Xiaomi Analytics", "Xiaomi Analytics Telemetry", AppCategory.SAFE_BLOAT),
    "com.miui.daemon": ("Dịch vụ nền thu thập dữ liệu MIUI Daemon", "MIUI Daemon Telemetry Service", AppCategory.SAFE_BLOAT),
    "com.miui.bugreport": ("Báo cáo lỗi (Feedback / Bug Report)", "MIUI Feedback & Bug Report", AppCategory.SAFE_BLOAT),
    "com.miui.miservice": ("Dịch vụ & Phản hồi (Services & Feedback)", "Xiaomi Services & Feedback", AppCategory.SAFE_BLOAT),
    "com.miui.hybrid": ("Ứng dụng nhanh (Quick Apps)", "Xiaomi Quick Apps (Hybrid)", AppCategory.SAFE_BLOAT),
    "com.miui.hybrid.accessory": ("Phụ trợ Ứng dụng nhanh (Hybrid Accessory)", "Quick Apps Accessory", AppCategory.SAFE_BLOAT),
    "com.miui.yellowpage": ("Trang vàng (Yellow Pages)", "Xiaomi Yellow Pages", AppCategory.SAFE_BLOAT),
    "com.miui.android.fashiongallery": ("Băng chuyền hình nền (Wallpaper Carousel)", "Wallpaper Carousel (Glance)", AppCategory.SAFE_BLOAT),
    "com.mfashiongallery.emag": ("Băng chuyền hình nền CN (Fashion Gallery)", "CN Wallpaper Carousel", AppCategory.SAFE_BLOAT),
    "com.mi.android.globalminusscreen": ("Kho ứng dụng trượt trái (App Vault)", "App Vault (Minus Screen)", AppCategory.SAFE_BLOAT),
    "com.miui.personalassistant": ("Trợ lý màn hình trái (App Vault CN)", "CN App Vault Assistant", AppCategory.SAFE_BLOAT),
    "com.miui.thirdappassistant": ("Trợ lý gợi ý ứng dụng bên thứ 3", "Third-party App Assistant", AppCategory.SAFE_BLOAT),
    "com.miui.phrase": ("Cụm từ thường dùng (Frequent Phrases)", "Frequent Phrases", AppCategory.SAFE_BLOAT),
    "com.miui.voiceassist": ("Trợ lý giọng nói XiaoAI (CN)", "XiaoAI Voice Assistant (CN)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.aiasst.service": ("Dịch vụ cuộc gọi AI XiaoAI (CN)", "XiaoAI Call Assistant Service (CN)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.aiasst.vision": ("XiaoAI Vision / Quét thông minh (CN)", "XiaoAI Vision (CN)", AppCategory.SAFE_BLOAT),
    "com.miui.translation.kingsoft": ("Dịch thuật Kingsoft (CN)", "Kingsoft Translation Engine", AppCategory.SAFE_BLOAT),
    "com.miui.translation.youdao": ("Dịch thuật Youdao (CN)", "Youdao Translation Engine", AppCategory.SAFE_BLOAT),
    "com.miui.translation.xmcloud": ("Dịch thuật Xiaomi Cloud", "Xiaomi Cloud Translation", AppCategory.SAFE_BLOAT),
    "com.miui.translationservice": ("Dịch vụ dịch thuật MIUI", "MIUI Translation Service", AppCategory.SAFE_BLOAT),
    "com.miui.newhome": ("Nội dung đề xuất màn hình chính (CN)", "CN Home Content Feed", AppCategory.SAFE_BLOAT),
    "com.mi.globalTrendNews": ("Tin tức đề xuất (Global Trend News)", "Global Trend News", AppCategory.SAFE_BLOAT),
    "com.miui.virtualsim": ("SIM ảo Xiaomi (Virtual SIM)", "Xiaomi Virtual SIM / Roaming", AppCategory.SAFE_BLOAT),
    "com.miui.vsimcore": ("Lõi SIM ảo (VSim Core)", "Xiaomi Virtual SIM Core", AppCategory.SAFE_BLOAT),
    "com.xiaomi.ab": ("Khung thử nghiệm A/B Xiaomi", "Xiaomi A/B Experiment Telemetry", AppCategory.SAFE_BLOAT),
    # --- Preinstalled Xiaomi Stores, Media, Browser & Finance Bloat (SAFE AUTO-DEBLOAT) ---
    "com.mi.globalbrowser": ("Trình duyệt Mi Browser (Global)", "Mi Browser (Global)", AppCategory.SAFE_BLOAT),
    "com.android.browser": ("Trình duyệt mặc định Mi Browser", "Default Mi Browser", AppCategory.SAFE_BLOAT),
    "com.miui.videoplayer": ("Mi Video (Global)", "Mi Video Player", AppCategory.SAFE_BLOAT),
    "com.miui.video": ("Mi Video (CN)", "Mi Video (CN)", AppCategory.SAFE_BLOAT),
    "com.miui.player": ("Nhạc mặc định (Mi Music)", "Mi Music Player", AppCategory.SAFE_BLOAT),
    "com.xiaomi.mipicks": ("Kho ứng dụng GetApps", "Xiaomi GetApps Store", AppCategory.SAFE_BLOAT),
    "com.xiaomi.market": ("Kho ứng dụng Mi App Store (CN)", "Mi App Store (CN)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.glgm": ("Trung tâm trò chơi (Game Center Global)", "Xiaomi Games (Global)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.gamecenter": ("Trung tâm trò chơi (Game Center CN)", "Xiaomi Game Center (CN)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.gamecenter.sdk.service": ("Dịch vụ SDK Game Center", "Game Center SDK Service", AppCategory.SAFE_BLOAT),
    "com.xiaomi.payment": ("Thanh toán Xiaomi (Mi Coin / Payment)", "Xiaomi Payment Service", AppCategory.SAFE_BLOAT),
    "com.mipay.wallet": ("Ví Mi Pay (CN)", "Mi Pay Wallet (CN)", AppCategory.SAFE_BLOAT),
    "com.mipay.wallet.in": ("Ví Mi Pay (India)", "Mi Pay Wallet (IN)", AppCategory.SAFE_BLOAT),
    "com.mipay.wallet.id": ("Ví Mi Pay (Indonesia)", "Mi Pay Wallet (ID)", AppCategory.SAFE_BLOAT),
    "com.micredit.in": ("Tín dụng Mi Credit", "Mi Credit", AppCategory.SAFE_BLOAT),
    "com.xiaomi.jr": ("Tài chính Xiaomi Finance (CN)", "Xiaomi Finance (CN)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.shop": ("Cửa hàng Mi Store (CN)", "Xiaomi Mall / Mi Store (CN)", AppCategory.SAFE_BLOAT),
    "com.xiaomi.youpin": ("Sàn TMĐT Xiaomi Youpin (CN)", "Xiaomi Youpin Store (CN)", AppCategory.SAFE_BLOAT),
    "com.duokan.reader": ("Đọc sách Mi Reader / Duokan (CN)", "Mi Reader / Duokan (CN)", AppCategory.SAFE_BLOAT),
    "com.miui.newmidrive": ("Ổ đĩa Mi Drive", "Mi Drive", AppCategory.SAFE_BLOAT),
    "com.mi.global.shop": ("Cửa hàng Mi Store Global", "Mi Store Global", AppCategory.SAFE_BLOAT),
    "com.mi.global.bbs": ("Cộng đồng Xiaomi Community", "Xiaomi Community", AppCategory.SAFE_BLOAT),
    # --- Preinstalled Partner & Chinese Bloatware (SAFE AUTO-DEBLOAT) ---
    "com.facebook.services": ("Dịch vụ nền Facebook (Preinstalled)", "Facebook Background Services", AppCategory.SAFE_BLOAT),
    "com.facebook.system": ("Trình cài đặt nền Facebook System", "Facebook App Installer", AppCategory.SAFE_BLOAT),
    "com.facebook.appmanager": ("Trình quản lý nền Facebook AppManager", "Facebook App Manager", AppCategory.SAFE_BLOAT),
    "com.netflix.partner.activation": ("Kích hoạt đối tác Netflix", "Netflix Partner Activation", AppCategory.SAFE_BLOAT),
    "com.amazon.mShop.android.shopping": ("Amazon Shopping (Cài sẵn)", "Amazon Shopping (Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.amazon.appmanager": ("Amazon AppManager (Cài sẵn)", "Amazon AppManager", AppCategory.SAFE_BLOAT),
    "com.booking": ("Booking.com (Cài sẵn)", "Booking.com (Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.ebay.mobile": ("eBay (Cài sẵn)", "eBay (Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.linkedin.android": ("LinkedIn (Cài sẵn)", "LinkedIn (Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.opera.browser": ("Opera Browser (Cài sẵn)", "Opera Browser (Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.opera.preinstall": ("Opera Preinstall Helper", "Opera Preinstall Helper", AppCategory.SAFE_BLOAT),
    "cn.wps.xiaomi.abroad.lite": ("WPS Office Lite Xiaomi (Cài sẵn)", "WPS Office Lite for Xiaomi", AppCategory.SAFE_BLOAT),
    "com.baidu.input_mi": ("Bàn phím Baidu IME (CN)", "Baidu Keyboard for Xiaomi (CN)", AppCategory.SAFE_BLOAT),
    "com.sohu.inputmethod.sogou.xiaomi": ("Bàn phím Sogou IME (CN)", "Sogou Keyboard for Xiaomi (CN)", AppCategory.SAFE_BLOAT),
    "com.iflytek.inputmethod.miui": ("Bàn phím iFlytek IME (CN)", "iFlytek Keyboard for Xiaomi (CN)", AppCategory.SAFE_BLOAT),
    "com.sina.weibo": ("Weibo (Cài sẵn CN)", "Weibo (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.taobao.taobao": ("Taobao (Cài sẵn CN)", "Taobao (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.jingdong.app.mall": ("JD.com (Cài sẵn CN)", "JD Mall (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.xunmeng.pinduoduo": ("Pinduoduo (Cài sẵn CN)", "Pinduoduo (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.sankuai.meituan": ("Meituan (Cài sẵn CN)", "Meituan (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.ss.android.ugc.aweme": ("Douyin (Cài sẵn CN)", "Douyin (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.zhiliaoapp.musically": ("TikTok (Cài sẵn)", "TikTok (Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.qiyi.video": ("iQIYI Video (Cài sẵn CN)", "iQIYI Video (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.youku.phone": ("Youku Video (Cài sẵn CN)", "Youku Video (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.tencent.qqlive": ("Tencent Video (Cài sẵn CN)", "Tencent Video (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.autonavi.minimap": ("Bản đồ Amap / Gaode (CN)", "Amap / Gaode Maps (CN)", AppCategory.SAFE_BLOAT),
    "com.UCMobile": ("UC Browser (Cài sẵn CN)", "UC Browser (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.baidu.searchbox": ("Baidu App (Cài sẵn CN)", "Baidu Search App (CN)", AppCategory.SAFE_BLOAT),
    "com.dragon.read": ("Tomato Novel (Cài sẵn CN)", "Tomato Novel (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    "com.kuaishou.nebula": ("Kuaishou (Cài sẵn CN)", "Kuaishou (CN Preinstalled)", AppCategory.SAFE_BLOAT),
    # --- Optional Xiaomi / Google Utilities (Manual selection ONLY) ---
    "com.miui.compass": ("La bàn (Mi Compass)", "Mi Compass", AppCategory.OPTIONAL_MIUI),
    "com.miui.notes": ("Ghi chú (Mi Notes)", "Mi Notes", AppCategory.OPTIONAL_MIUI),
    "com.miui.calculator": ("Máy tính (Mi Calculator)", "Mi Calculator", AppCategory.OPTIONAL_MIUI),
    "com.miui.weather2": ("Thời tiết (Mi Weather)", "Mi Weather", AppCategory.OPTIONAL_MIUI),
    "com.miui.screenrecorder": ("Quay màn hình (Screen Recorder)", "MIUI Screen Recorder", AppCategory.OPTIONAL_MIUI),
    "com.miui.fm": ("Đài FM Radio", "MIUI FM Radio", AppCategory.OPTIONAL_MIUI),
    "com.miui.touchassistant": ("Phím ảo (Quick Ball)", "Quick Ball", AppCategory.OPTIONAL_MIUI),
    "com.xiaomi.scanner": ("Máy quét (Mi Scanner)", "Xiaomi Scanner", AppCategory.OPTIONAL_MIUI),
    "com.xiaomi.midrop": ("Chia sẻ tệp ShareMe (Mi Drop)", "ShareMe (Mi Drop)", AppCategory.OPTIONAL_MIUI),
    "com.duokan.phone.remotecontroller": ("Điều khiển hồng ngoại (Mi Remote)", "Mi Remote Controller", AppCategory.OPTIONAL_MIUI),
    "com.miui.cloudservice": ("Xiaomi Cloud (Cẩn thận nếu dùng đồng bộ)", "Xiaomi Cloud Service", AppCategory.OPTIONAL_MIUI),
    "com.miui.cloudbackup": ("Sao lưu Xiaomi Cloud", "Xiaomi Cloud Backup", AppCategory.OPTIONAL_MIUI),
    "com.miui.micloudsync": ("Đồng bộ Xiaomi Cloud", "Xiaomi Cloud Sync", AppCategory.OPTIONAL_MIUI),
    "com.xiaomi.joyose": ("Joyose (Quản lý hiệu năng & nhiệt độ game)", "Joyose (Thermal & Game Tuning)", AppCategory.OPTIONAL_MIUI),
    "com.miui.huanji": ("Chuyển dữ liệu Mi Mover", "Mi Mover", AppCategory.OPTIONAL_MIUI),
    "com.mi.health": ("Sức khỏe (Mi Fitness / Health)", "Mi Health", AppCategory.OPTIONAL_MIUI),
    "com.xiaomi.smarthome": ("Nhà thông minh (Mi Home)", "Mi Home", AppCategory.OPTIONAL_MIUI),
    "com.google.android.apps.wellbeing": ("Tiện ích số (Digital Wellbeing)", "Digital Wellbeing", AppCategory.OPTIONAL_MIUI),
    "com.google.android.videos": ("Google TV / Play Movies", "Google TV", AppCategory.OPTIONAL_MIUI),
    "com.google.android.apps.youtube.music": ("YouTube Music", "YouTube Music", AppCategory.OPTIONAL_MIUI),
    "com.google.android.apps.tachyon": ("Google Meet", "Google Meet", AppCategory.OPTIONAL_MIUI),
    "com.google.android.apps.subscriptions.red": ("Google One", "Google One", AppCategory.OPTIONAL_MIUI),
    "com.google.android.marvin.talkback": ("Android Accessibility Suite (TalkBack)", "Android Accessibility Suite", AppCategory.OPTIONAL_MIUI),
    # --- CRITICAL CORE SYSTEM PACKAGES (NEVER AUTO-SELECTED — BOOTLOOP PROTECTION) ---
    "android": ("Lõi hệ điều hành Android (CẤM XOÁ)", "Android OS Framework (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.systemui": ("Giao diện hệ thống SystemUI (CẤM XOÁ)", "Android System UI (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.settings": ("Cài đặt hệ thống (CẤM XOÁ)", "System Settings (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.phone": ("Dịch vụ Điện thoại / SIM (CẤM XOÁ)", "Phone & SIM Services (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.providers.settings": ("Cơ sở dữ liệu Cài đặt (CẤM XOÁ)", "Settings Storage (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.providers.telephony": ("Dữ liệu SIM / SMS (CẤM XOÁ)", "Telephony Storage (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.providers.contacts": ("Dữ liệu Danh bạ (CẤM XOÁ)", "Contacts Storage (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.providers.media": ("Dữ liệu Đa phương tiện (CẤM XOÁ)", "Media Storage (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.packageinstaller": ("Trình cài đặt ứng dụng (CẤM XOÁ)", "Package Installer (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.google.android.packageinstaller": ("Trình cài đặt gói Google (CẤM XOÁ)", "Google Package Installer (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.packageinstaller": ("Trình cài đặt gói MIUI/HyperOS (CẤM XOÁ)", "MIUI Package Installer (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.home": ("Màn hình chính HyperOS/MIUI Launcher (CẤM XOÁ)", "MIUI/HyperOS System Launcher (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.mi.android.globallauncher": ("POCO Launcher (CẤM XOÁ)", "POCO System Launcher (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.securitycenter": ("Trung tâm Bảo mật MIUI (XOÁ GÂY BOOTLOOP!)", "MIUI Security Center (BOOTLOOP RISK!)", AppCategory.CRITICAL),
    "com.miui.securitycore": ("Lõi Bảo mật MIUI (XOÁ GÂY BOOTLOOP!)", "MIUI Security Core (BOOTLOOP RISK!)", AppCategory.CRITICAL),
    "com.miui.securityadd": ("Tiện ích Bảo mật MIUI (CẤM XOÁ)", "MIUI Security Add-on (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.lbe.security.miui": ("Quản lý Quyền ứng dụng MIUI (CẤM XOÁ)", "MIUI Permission Manager (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.xiaomi.finddevice": ("Tìm thiết bị Xiaomi (XOÁ GÂY BOOTLOOP!)", "Xiaomi Find Device (BOOTLOOP RISK!)", AppCategory.CRITICAL),
    "com.xiaomi.account": ("Tài khoản Xiaomi (XOÁ GÂY BOOTLOOP!)", "Xiaomi Account (BOOTLOOP RISK!)", AppCategory.CRITICAL),
    "com.miui.powerkeeper": ("Quản lý pin & tiến trình nền (CẤM XOÁ)", "MIUI Battery & Performance (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.rom": ("Lõi ROM MIUI/HyperOS (CẤM XOÁ)", "MIUI/HyperOS ROM Core (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.core": ("Khung MIUI/HyperOS Core (CẤM XOÁ)", "MIUI/HyperOS Core Framework (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.system": ("Lõi hệ thống MIUI/HyperOS (CẤM XOÁ)", "MIUI/HyperOS System Core (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.guardprovider": ("Bảo vệ ứng dụng MIUI (CẤM XOÁ)", "MIUI Guard Provider (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.miui.notification": ("Hệ thống Thông báo HyperOS (CẤM XOÁ)", "HyperOS Notification Service (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.xiaomi.xmsf": ("Khung dịch vụ Xiaomi XMSF (CẤM XOÁ)", "Xiaomi Service Framework (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.bluetooth": ("Dịch vụ Bluetooth (CẤM XOÁ)", "Bluetooth Service (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.externalstorage": ("Bộ nhớ trong (CẤM XOÁ)", "External Storage Provider (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.android.documentsui": ("Trình chọn tệp hệ thống (CẤM XOÁ)", "System Files Picker (DO NOT REMOVE)", AppCategory.CRITICAL),
    "com.google.android.gms": ("Dịch vụ Google Play (GMS)", "Google Play Services (GMS)", AppCategory.CRITICAL),
    "com.google.android.gsf": ("Khung dịch vụ Google (GSF)", "Google Services Framework (GSF)", AppCategory.CRITICAL),
    "com.android.vending": ("Cửa hàng Google Play Store", "Google Play Store", AppCategory.CRITICAL),
}


class DebloatError(RuntimeError):
    """Raised when ADB package scanning or debloating fails."""


def parse_pm_list_packages(output: str) -> List[str]:
    """Parse `adb shell pm list packages ...` stdout into a sorted deduplicated package list."""
    packages: List[str] = []
    seen: set[str] = set()
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("package:"):
            pkg = line[len("package:") :].strip()
            # Handle optional `package:/path/base.apk=com.foo.bar` format if `-f` ever passed
            if "=" in pkg:
                pkg = pkg.rsplit("=", 1)[-1].strip()
            if pkg and pkg not in seen:
                seen.add(pkg)
                packages.append(pkg)
    return sorted(packages)


def _infer_label_from_package(package_name: str) -> str:
    """Create a clean human-readable fallback name from a Java-style package name."""
    parts = [p for p in package_name.split(".") if p]
    if not parts:
        return package_name
    tail = parts[-1]
    if tail.lower() in ("android", "app", "mobile", "global", "client", "phone") and len(parts) >= 2:
        tail = f"{parts[-2]}.{tail}"
    return tail.replace("_", " ").strip()


def classify_package(
    package_name: str,
    is_system: bool,
    is_uninstalled: bool = False,
) -> InstalledAppInfo:
    """Classify a package using KNOWN_PACKAGES first, then system vs user fallback."""
    known = KNOWN_PACKAGES.get(package_name)
    if known:
        label_vi, label_en, cat = known
        return InstalledAppInfo(
            package_name=package_name,
            label_vi=label_vi,
            label_en=label_en,
            category=cat,
            is_system=is_system,
            is_uninstalled=is_uninstalled,
        )

    fallback = _infer_label_from_package(package_name)
    cat = AppCategory.SYSTEM_OTHER if is_system else AppCategory.USER_APP
    return InstalledAppInfo(
        package_name=package_name,
        label_vi=fallback,
        label_en=fallback,
        category=cat,
        is_system=is_system,
        is_uninstalled=is_uninstalled,
    )


def build_app_inventory(
    system_installed: Sequence[str],
    user_installed: Sequence[str],
    all_including_uninstalled: Sequence[str] = (),
) -> List[InstalledAppInfo]:
    """Build a deterministically sorted list of installed + restorable uninstalled apps.

    Sort order puts Safe Xiaomi Bloat first, then Optional Xiaomi, then User apps,
    then System apps, then Critical apps, then Uninstalled (restorable) packages.
    """
    sys_set = set(system_installed)
    user_set = set(user_installed)
    active_set = sys_set | user_set

    items: List[InstalledAppInfo] = []
    for pkg in sorted(active_set):
        is_sys = pkg in sys_set and pkg not in user_set
        items.append(classify_package(pkg, is_system=is_sys, is_uninstalled=False))

    # Packages present in `-u` but NOT in active installed set -> previously uninstalled for user 0!
    for pkg in sorted(set(all_including_uninstalled) - active_set):
        items.append(classify_package(pkg, is_system=True, is_uninstalled=True))

    cat_rank = {
        AppCategory.SAFE_BLOAT: 0,
        AppCategory.OPTIONAL_MIUI: 1,
        AppCategory.USER_APP: 2,
        AppCategory.SYSTEM_OTHER: 3,
        AppCategory.CRITICAL: 4,
    }
    items.sort(
        key=lambda a: (
            1 if a.is_uninstalled else 0,
            cat_rank.get(a.category, 9),
            a.package_name.lower(),
        )
    )
    return items


ADB_SCAN_TIMEOUT_SEC = 30.0
ADB_PKG_OP_TIMEOUT_SEC = 45.0

_ADB_DISCONNECT_MARKERS = (
    "not found",
    "device offline",
    "no devices/emulators found",
    "device unauthorized",
    "cannot connect to daemon",
    "protocol fault",
)


def _is_adb_disconnect_error(detail: str) -> bool:
    low = (detail or "").lower()
    return any(marker in low for marker in _ADB_DISCONNECT_MARKERS)


def _run_adb(
    adb_exe: Path,
    serial: str,
    args: Sequence[str],
    timeout: float = ADB_SCAN_TIMEOUT_SEC,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[int, str]:
    """Run an adb subprocess with safe timeout, cancellation, and no unhandled TimeoutExpired."""
    cmd = [str(adb_exe)]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=get_subprocess_creation_flags(),
        )
    except OSError as exc:
        return -3, f"Failed to launch adb: {exc}"

    chunks: List[bytes] = []

    def _drain_stdout() -> None:
        if proc.stdout is None:
            return
        try:
            chunks.append(proc.stdout.read())
        except OSError:
            pass
        finally:
            try:
                proc.stdout.close()
            except OSError:
                pass

    reader = threading.Thread(target=_drain_stdout, daemon=True)
    reader.start()

    deadline = time.monotonic() + max(0.5, float(timeout))
    timed_out = False
    cancelled = False

    while True:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            timed_out = True
            break
        try:
            proc.wait(timeout=min(0.2, remaining))
            break
        except subprocess.TimeoutExpired:
            continue

    if timed_out or cancelled:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass

    reader.join(timeout=1.5)
    out = decode_subprocess_bytes(b"".join(chunks))

    if cancelled:
        return -2, "Cancelled by user"
    if timed_out:
        snippet = out.strip()[:160]
        msg = f"Timed out after {timeout:.0f}s (device/PackageManager busy or ADB hung)"
        return -1, f"{msg}: {snippet}" if snippet else msg

    return int(proc.returncode if proc.returncode is not None else 0), out


def scan_device_packages(
    adb_exe: Path,
    serial: str,
    cancel_event: Optional[threading.Event] = None,
) -> List[InstalledAppInfo]:
    """Query all installed system, user, and previously uninstalled packages on the ADB device."""
    if not adb_exe or not adb_exe.is_file():
        raise DebloatError("adb.exe not found. Download Android Platform-Tools in Tools tab.")

    def _query(args: Sequence[str]) -> Tuple[int, str]:
        kwargs: Dict[str, object] = {"timeout": ADB_SCAN_TIMEOUT_SEC}
        if cancel_event is not None:
            kwargs["cancel_event"] = cancel_event
        return _run_adb(adb_exe, serial, args, **kwargs)  # type: ignore[arg-type]

    rc_sys, out_sys = _query(["shell", "pm", "list", "packages", "-s", "--user", "0"])
    if rc_sys != 0:
        raise DebloatError(f"Failed to list system packages via ADB: {out_sys.strip()[:240]}")

    rc_usr, out_usr = _query(["shell", "pm", "list", "packages", "-3", "--user", "0"])
    if rc_usr != 0:
        raise DebloatError(f"Failed to list user packages via ADB: {out_usr.strip()[:240]}")

    # Uninstalled system packages still on /system (can be restored via install-existing)
    rc_all, out_all = _query(["shell", "pm", "list", "packages", "-s", "-u"])
    all_sys_u = parse_pm_list_packages(out_all) if rc_all == 0 else []

    sys_pkgs = parse_pm_list_packages(out_sys)
    usr_pkgs = parse_pm_list_packages(out_usr)
    return build_app_inventory(sys_pkgs, usr_pkgs, all_sys_u)


def uninstall_package_for_user0(
    adb_exe: Path,
    serial: str,
    package_name: str,
    timeout: float = ADB_PKG_OP_TIMEOUT_SEC,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """Uninstall a package for user 0 via `adb shell pm uninstall --user 0 <pkg>`."""
    pkg = package_name.strip()
    if not pkg or not PACKAGE_NAME_RE.match(pkg):
        return False, f"Invalid package name: {pkg}"
    try:
        kwargs: Dict[str, object] = {"timeout": timeout}
        if cancel_event is not None:
            kwargs["cancel_event"] = cancel_event
        rc, out = _run_adb(
            adb_exe,
            serial,
            ["shell", "pm", "uninstall", "--user", "0", pkg],
            **kwargs,  # type: ignore[arg-type]
        )
    except subprocess.TimeoutExpired:
        return False, f"Timed out after {timeout:.0f}s (device/PackageManager busy or ADB hung)"
    except OSError as exc:
        return False, f"ADB execution error: {exc}"

    clean_out = " | ".join(
        ln for raw in out.splitlines() if (ln := process_log_line(raw)) is not None
    )
    ok = rc == 0 and "success" in out.lower()
    return ok, clean_out or ("Success" if ok else f"Exit code {rc}")


def restore_package_existing(
    adb_exe: Path,
    serial: str,
    package_name: str,
    timeout: float = ADB_PKG_OP_TIMEOUT_SEC,
    cancel_event: Optional[threading.Event] = None,
) -> Tuple[bool, str]:
    """Restore a previously uninstalled system package via `cmd package install-existing`."""
    pkg = package_name.strip()
    if not pkg or not PACKAGE_NAME_RE.match(pkg):
        return False, f"Invalid package name: {pkg}"
    try:
        kwargs: Dict[str, object] = {"timeout": timeout}
        if cancel_event is not None:
            kwargs["cancel_event"] = cancel_event
        rc, out = _run_adb(
            adb_exe,
            serial,
            ["shell", "cmd", "package", "install-existing", "--user", "0", pkg],
            **kwargs,  # type: ignore[arg-type]
        )
    except subprocess.TimeoutExpired:
        return False, f"Timed out after {timeout:.0f}s (device/PackageManager busy or ADB hung)"
    except OSError as exc:
        return False, f"ADB execution error: {exc}"

    clean_out = " | ".join(
        ln for raw in out.splitlines() if (ln := process_log_line(raw)) is not None
    )
    low = out.lower()
    ok = rc == 0 and ("installed for user" in low or "success" in low)
    return ok, clean_out or ("Restored" if ok else f"Exit code {rc}")


class AdbPackageScanWorker(QThread):
    """Non-blocking Qt worker scanning all apps installed on a connected ADB device."""

    finished_ok = Signal(list)  # List[InstalledAppInfo]
    failed = Signal(str)
    log_message = Signal(str, str)

    def __init__(self, adb_exe: Optional[Path], serial: str, parent=None) -> None:
        super().__init__(parent)
        self.adb_exe = adb_exe
        self.serial = serial
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        if not self.adb_exe or not self.adb_exe.is_file():
            msg = "adb.exe not found. Download Android Platform-Tools in Tools tab."
            self.log_message.emit("ERROR", msg)
            self.failed.emit(msg)
            return
        self.log_message.emit("INFO", f"Scanning installed packages on ADB device {self.serial}...")
        try:
            apps = scan_device_packages(self.adb_exe, self.serial, cancel_event=self._cancel_event)
            active = [a for a in apps if not a.is_uninstalled]
            bloat_cnt = sum(1 for a in active if a.category == AppCategory.SAFE_BLOAT)
            uninst_cnt = len(apps) - len(active)
            self.log_message.emit(
                "OK",
                f"Detected {len(active)} installed apps ({bloat_cnt} safe Xiaomi bloatware, "
                f"{uninst_cnt} previously uninstalled & restorable).",
            )
            self.finished_ok.emit(apps)
        except Exception as exc:
            self.log_message.emit("ERROR", str(exc))
            self.failed.emit(str(exc))


class AdbDebloatWorker(QThread):
    """Non-blocking Qt worker executing batch ADB uninstall (`--user 0`) or restore."""

    progress_changed = Signal(int, int, str)  # done, total, current_pkg
    log_message = Signal(str, str)
    finished_summary = Signal(int, int, str)  # ok_count, fail_count, action ("uninstall" | "restore")

    def __init__(
        self,
        adb_exe: Path,
        serial: str,
        packages: Sequence[str],
        action: str = "uninstall",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.adb_exe = adb_exe
        self.serial = serial
        self.packages = list(packages)
        self.action = action
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        total = len(self.packages)
        ok_count = 0
        fail_count = 0
        verb = "Uninstalling" if self.action == "uninstall" else "Restoring"
        self.log_message.emit("INFO", f"{verb} {total} package(s) on {self.serial}...")

        try:
            for idx, pkg in enumerate(self.packages, start=1):
                if self._cancel_event.is_set():
                    self.log_message.emit("WARN", f"Operation cancelled after {idx - 1}/{total} packages.")
                    break

                self.progress_changed.emit(idx - 1, total, pkg)
                try:
                    if self.action == "uninstall":
                        self.log_message.emit(
                            "CMD", f"adb -s {self.serial} shell pm uninstall --user 0 {pkg}"
                        )
                        ok, detail = uninstall_package_for_user0(
                            self.adb_exe, self.serial, pkg, cancel_event=self._cancel_event
                        )
                    else:
                        self.log_message.emit(
                            "CMD", f"adb -s {self.serial} shell cmd package install-existing --user 0 {pkg}"
                        )
                        ok, detail = restore_package_existing(
                            self.adb_exe, self.serial, pkg, cancel_event=self._cancel_event
                        )
                except Exception as exc:
                    ok, detail = False, f"Unexpected error: {exc}"

                if self._cancel_event.is_set():
                    self.log_message.emit("WARN", f"Operation cancelled during {pkg} ({idx - 1}/{total} done).")
                    break

                if ok:
                    ok_count += 1
                    self.log_message.emit("OK", f"[{idx}/{total}] {pkg}: {detail}")
                else:
                    fail_count += 1
                    self.log_message.emit("ERROR", f"[{idx}/{total}] {pkg}: {detail}")
                    if _is_adb_disconnect_error(detail):
                        self.log_message.emit(
                            "ERROR",
                            "ADB connection lost — stopping remaining packages. Reconnect USB and rescan.",
                        )
                        self.progress_changed.emit(idx, total, pkg)
                        break

                self.progress_changed.emit(idx, total, pkg)
        except Exception as exc:
            self.log_message.emit("ERROR", f"Debloat worker aborted unexpectedly: {exc}")
        finally:
            self.finished_summary.emit(ok_count, fail_count, self.action)
