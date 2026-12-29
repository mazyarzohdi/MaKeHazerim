#!/usr/bin/env python3
"""
ما که حاضریم — Minimal 3-Column Glassmorphism Desktop App (PySide6)

Implements the unified frosted dark/light glassmorphism RTL layout:
- Frameless rounded glass window shell with minimal top-left window controls
- Right frosted navigation sidebar (Chat / Connection & Timer / Bot & Settings),
  live network bypass card with online user & message counts, Connect/Disconnect pill,
  dual theme toggle, and tray minimize button
- Center workspace with live room header, countdown pill, filter pills & search,
  custom-painted rounded frosted chat bubbles (QListView + QStyledItemDelegate),
  right-click copy actions, emoji picker, and live manual compose bar
- Left Smart Control Drawer with synced live controls:
  Auto-Repeat Bot, Auto-Connect Timer, One-Time Greeting, and VPN Bypass selector
"""

from __future__ import annotations

import base64
import faulthandler
import html
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QBuffer,
    QEasingCurve,
    QEvent,
    QIODevice,
    QModelIndex,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Property,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QCloseEvent,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QShortcut,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QStyledItemDelegate,
    QSystemTrayIcon,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from ac_audio_player import LiveClassAudioMixer, LiveClassMicPublisher
from chat_history_store import ChatHistoryStore
from chat_watcher import (
    AdobeConnectChatWatcher,
    DirectNetworkConfig,
    detect_physical_interface,
    format_countdown,
    list_active_interfaces,
    make_session_hash,
    parse_room_url,
)
from automation_ui import AutomationTabWidget
from gemini_live import (
    DEFAULT_SYSTEM_INSTRUCTION,
    DEFAULT_THINKING_LEVEL,
    GEMINI_MODELS,
    GEMINI_THINKING_LEVELS,
    GEMINI_VOICES,
    probe_vpn_route,
)
from gemini_live_ui import GeminiLiveTabWidget
from quiz_ui import QuizzesTabWidget
from reports_ui import ReportsTabWidget
from share_viewer_ui import ChatSharePreviewBar, ShareViewerTabWidget, pixmap_from_item
from vadana_automation import (
    evaluate_schedule,
    format_jalali_full,
    format_jalali_numeric,
    protect_secret,
    unprotect_secret,
)

APP_NAME = "ما که حاضریم"
APP_VERSION = "0.1.3"
SITE_URL = "https://maziyar.tech"
SITE_DISPLAY = "maziyar.tech"


def _resolve_app_dirs() -> tuple[Path, Path]:
    """Return (resource_dir, writable_data_dir) for source, installed exe, and portable exe."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        res_dir = Path(getattr(sys, "_MEIPASS", exe_dir))
        if (exe_dir / "portable.flag").exists():
            data_dir = exe_dir / "data"
            try:
                data_dir.mkdir(parents=True, exist_ok=True)
                return res_dir, data_dir
            except Exception:
                pass
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        data_dir = (Path(base) / "MaKeHazerim") if base else exe_dir
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            data_dir = exe_dir
        return res_dir, data_dir
    src_dir = Path(__file__).resolve().parent
    return src_dir, src_dir


RESOURCE_DIR, APP_DIR = _resolve_app_dirs()
APP_LOGO_PATH = RESOURCE_DIR / "assets" / "app_logo.png"
APP_ICON_PATH = RESOURCE_DIR / "assets" / "app_icon.ico"
SETTINGS_PATH = APP_DIR / "settings.json"
CHAT_HISTORY_PATH = APP_DIR / "chat_history.json"
DEFAULT_LOG_PATH = APP_DIR / "chats.txt"
URL_RE = re.compile(r"(https?://[^\s<>]+)", re.IGNORECASE)
RESIZE_MARGIN = 6
_LEGACY_GEMINI_SYS = (
    "تو یک دستیار صوتی هوشمند و دقیق هستی. به صورت کوتاه، روان و کاملاً طبیعی به همان زبانی که کاربر صحبت می‌کند (به‌ویژه فارسی) پاسخ بده."
)

QUICK_EMOJIS = ["👋", "🙏", "✅", "❌", "👍", "❤️", "😊", "✋", "📌", "👏", "🎯", "🔥"]
ACCOUNT_COLORS = (
    "#10B981",  # Emerald
    "#38BDF8",  # Sky
    "#A855F7",  # Violet
    "#F59E0B",  # Amber
    "#EC4899",  # Pink
    "#14B8A6",  # Teal
    "#6366F1",  # Indigo
    "#F97316",  # Orange
)


# ---------------------------------------------------------------------- Themes
THEMES: Dict[str, Dict[str, Any]] = {
    "dark": {
        "shell_top": (18, 18, 18, 212),
        "shell_mid": (18, 18, 18, 212),
        "shell_bottom": (18, 18, 18, 216),
        "orb_teal": (20, 184, 166, 30),
        "orb_emerald": (16, 185, 129, 22),
        "orb_indigo": (59, 130, 246, 16),
        "shell_border_top": (255, 255, 255, 58),
        "shell_border": (255, 255, 255, 24),
        "divider": (255, 255, 255, 20),
        "panel_fill": (255, 255, 255, 7),
        "card_fill": (255, 255, 255, 12),
        "card_border_top": (255, 255, 255, 38),
        "card_border": (255, 255, 255, 20),
        "input_bg": "rgba(10, 10, 10, 125)",
        "input_focus": "rgba(14, 14, 14, 170)",
        "input_border": "rgba(255, 255, 255, 28)",
        "btn_bg": "rgba(255, 255, 255, 14)",
        "btn_hover": "rgba(255, 255, 255, 26)",
        "btn_border": "rgba(255, 255, 255, 28)",
        "nav_active_a": "#10B981",
        "nav_active_b": "#0F766E",
        "text": "#ECF2F6",
        "text_sec": "#99AAB5",
        "text_muted": "#6E808E",
        "accent": "#10B981",
        "accent_soft": "#34D399",
        "accent_bg": "rgba(16, 185, 129, 44)",
        "accent_border": "rgba(52, 211, 153, 98)",
        "danger": "#EF4444",
        "danger_soft": "#F87171",
        "danger_bg": "rgba(239, 68, 68, 34)",
        "danger_border": "rgba(248, 113, 113, 92)",
        "warn": "#FBBF24",
        "warn_bg": "rgba(245, 158, 11, 34)",
        "warn_border": "rgba(251, 191, 36, 95)",
        "toggle_off": "#333333",
        "toggle_on": "#10B981",
        "scroll": "rgba(255, 255, 255, 38)",
        "scroll_hover": "rgba(255, 255, 255, 70)",
        "popup_bg": "#181818",
        "chip_bg": "rgba(255, 255, 255, 16)",
        # Chat bubble colors matching mockup
        "b_pub_fill": (255, 255, 255, 17),
        "b_pub_border": (255, 255, 255, 24),
        "b_pub_accent": (148, 163, 184, 150),
        "b_new_fill": (16, 185, 129, 26),
        "b_new_border": (52, 211, 153, 68),
        "b_new_accent": (52, 211, 153, 220),
        "b_me_fill": (28, 86, 118, 92),
        "b_me_border": (56, 189, 248, 74),
        "b_me_accent": (56, 189, 248, 220),
        "b_priv_fill": (120, 82, 16, 110),
        "b_priv_border": (251, 191, 36, 98),
        "b_priv_accent": (251, 191, 36, 235),
        "b_sender": "#B7C6D1",
        "b_sender_me": "#7DD3FC",
        "b_sender_priv": "#FCD34D",
        "b_time": "#7D91A0",
        "b_text": "#F1F5F9",
    },
    "light": {
        "shell_top": (239, 245, 250, 228),
        "shell_mid": (230, 239, 247, 228),
        "shell_bottom": (222, 236, 244, 232),
        "orb_teal": (20, 184, 166, 56),
        "orb_emerald": (16, 185, 129, 44),
        "orb_indigo": (99, 102, 241, 38),
        "shell_border_top": (255, 255, 255, 255),
        "shell_border": (15, 23, 42, 24),
        "divider": (15, 23, 42, 18),
        "panel_fill": (255, 255, 255, 92),
        "card_fill": (255, 255, 255, 152),
        "card_border_top": (255, 255, 255, 255),
        "card_border": (15, 23, 42, 20),
        "input_bg": "rgba(255, 255, 255, 190)",
        "input_focus": "rgba(255, 255, 255, 245)",
        "input_border": "rgba(15, 23, 42, 28)",
        "btn_bg": "rgba(255, 255, 255, 175)",
        "btn_hover": "rgba(255, 255, 255, 245)",
        "btn_border": "rgba(15, 23, 42, 24)",
        "nav_active_a": "#059669",
        "nav_active_b": "#0D9488",
        "text": "#0F172A",
        "text_sec": "#475569",
        "text_muted": "#64748B",
        "accent": "#059669",
        "accent_soft": "#059669",
        "accent_bg": "rgba(16, 185, 129, 36)",
        "accent_border": "rgba(5, 150, 105, 88)",
        "danger": "#DC2626",
        "danger_soft": "#DC2626",
        "danger_bg": "rgba(239, 68, 68, 24)",
        "danger_border": "rgba(220, 38, 38, 82)",
        "warn": "#B45309",
        "warn_bg": "rgba(245, 158, 11, 30)",
        "warn_border": "rgba(217, 119, 6, 86)",
        "toggle_off": "#CBD5E1",
        "toggle_on": "#059669",
        "scroll": "rgba(15, 23, 42, 42)",
        "scroll_hover": "rgba(15, 23, 42, 74)",
        "popup_bg": "#FFFFFF",
        "chip_bg": "rgba(15, 23, 42, 12)",
        "b_pub_fill": (255, 255, 255, 198),
        "b_pub_border": (15, 23, 42, 20),
        "b_pub_accent": (100, 116, 139, 130),
        "b_new_fill": (209, 250, 229, 182),
        "b_new_border": (16, 185, 129, 88),
        "b_new_accent": (5, 150, 105, 225),
        "b_me_fill": (224, 242, 254, 210),
        "b_me_border": (14, 165, 233, 88),
        "b_me_accent": (2, 132, 199, 220),
        "b_priv_fill": (254, 243, 199, 220),
        "b_priv_border": (217, 119, 6, 100),
        "b_priv_accent": (217, 119, 6, 235),
        "b_sender": "#475569",
        "b_sender_me": "#0369A1",
        "b_sender_priv": "#92400E",
        "b_time": "#64748B",
        "b_text": "#0F172A",
    },
}

# Accent overrides: replace emerald green with rich golden yellow across the whole app
ACCENT_OVERRIDES: Dict[str, Dict[str, Dict[str, Any]]] = {
    "green": {
        "dark": {
            "nav_active_border": "rgba(52, 211, 153, 130)",
            "nav_active_fg": "#FFFFFF",
            "accent_hover": "rgba(16, 185, 129, 85)",
            "accent_hover_fg": "#FFFFFF",
            "power_idle_icon": "#6EE7B7",
            "power_conn_icon": "#FCA5A5",
            "log_info": "#34D399",
        },
        "light": {
            "nav_active_border": "rgba(5, 150, 105, 100)",
            "nav_active_fg": "#FFFFFF",
            "accent_hover": "rgba(16, 185, 129, 85)",
            "accent_hover_fg": "#FFFFFF",
            "power_idle_icon": "#047857",
            "power_conn_icon": "#B91C1C",
            "log_info": "#047857",
        },
    },
    "yellow": {
        "dark": {
            "shell_top": (18, 18, 18, 212),
            "shell_mid": (18, 18, 18, 212),
            "shell_bottom": (18, 18, 18, 216),
            "orb_teal": (234, 179, 8, 16),
            "orb_emerald": (245, 158, 11, 14),
            "orb_indigo": (250, 204, 21, 9),
            "nav_active_a": "#FACC15",
            "nav_active_b": "#EAB308",
            "nav_active_border": "rgba(254, 240, 138, 150)",
            "nav_active_fg": "#111827",
            "accent": "#EAB308",
            "accent_soft": "#FACC15",
            "accent_bg": "rgba(234, 179, 8, 40)",
            "accent_border": "rgba(250, 204, 21, 110)",
            "accent_hover": "rgba(234, 179, 8, 95)",
            "accent_hover_fg": "#111827",
            "toggle_on": "#EAB308",
            "power_idle_icon": "#FDE047",
            "power_conn_icon": "#FCA5A5",
            "warn": "#38BDF8",
            "warn_bg": "rgba(14, 165, 233, 34)",
            "warn_border": "rgba(56, 189, 248, 98)",
            "b_new_fill": (234, 179, 8, 30),
            "b_new_border": (250, 204, 21, 80),
            "b_new_accent": (250, 204, 21, 230),
            "b_priv_fill": (109, 40, 217, 74),
            "b_priv_border": (196, 181, 253, 96),
            "b_priv_accent": (192, 132, 252, 235),
            "b_sender_priv": "#DDD6FE",
            "log_info": "#FACC15",
        },
        "light": {
            "shell_top": (250, 247, 238, 228),
            "shell_mid": (245, 240, 226, 228),
            "shell_bottom": (241, 234, 216, 232),
            "orb_teal": (234, 179, 8, 22),
            "orb_emerald": (245, 158, 11, 16),
            "orb_indigo": (251, 191, 36, 12),
            "nav_active_a": "#FACC15",
            "nav_active_b": "#EAB308",
            "nav_active_border": "rgba(180, 83, 9, 95)",
            "nav_active_fg": "#111827",
            "accent": "#CA8A04",
            "accent_soft": "#A16207",
            "accent_bg": "rgba(234, 179, 8, 42)",
            "accent_border": "rgba(202, 138, 4, 108)",
            "accent_hover": "rgba(234, 179, 8, 110)",
            "accent_hover_fg": "#111827",
            "toggle_on": "#CA8A04",
            "power_idle_icon": "#854D0E",
            "power_conn_icon": "#B91C1C",
            "warn": "#0369A1",
            "warn_bg": "rgba(14, 165, 233, 28)",
            "warn_border": "rgba(2, 132, 199, 90)",
            "b_new_fill": (254, 249, 195, 200),
            "b_new_border": (202, 138, 4, 96),
            "b_new_accent": (202, 138, 4, 235),
            "b_priv_fill": (237, 233, 254, 224),
            "b_priv_border": (124, 58, 237, 94),
            "b_priv_accent": (124, 58, 237, 225),
            "b_sender_priv": "#6D28D9",
            "log_info": "#A16207",
        },
    },
}


# Minimalism UI style overrides (Obsidian & Warm Gold / Clean Daylight — flat matte surfaces, hairline borders, zero muddy blur)
THEMES_MINIMAL: Dict[str, Dict[str, Any]] = {
    "dark": {
        "minimal": True,
        "bg_base": "#0C0E13",
        "shell_top": (12, 14, 19, 255),
        "shell_mid": (12, 14, 19, 255),
        "shell_bottom": (12, 14, 19, 255),
        "orb_teal": (0, 0, 0, 0),
        "orb_emerald": (0, 0, 0, 0),
        "orb_indigo": (0, 0, 0, 0),
        "shell_border_top": (35, 41, 56, 255),
        "shell_border": (30, 35, 48, 255),
        "divider": (30, 35, 48, 255),
        "panel_fill": (17, 20, 27, 255),
        "card_fill": (22, 26, 35, 255),
        "card_border_top": (35, 41, 56, 255),
        "card_border": (35, 41, 56, 255),
        "input_bg": "#0E1118",
        "input_focus": "#131722",
        "input_border": "#252C3D",
        "btn_bg": "#181D27",
        "btn_hover": "#212836",
        "btn_border": "#272F40",
        "text": "#F3F5F8",
        "text_sec": "#94A3B8",
        "text_muted": "#64748B",
        "toggle_off": "#2A3142",
        "popup_bg": "#131720",
        "chip_bg": "#161B26",
        "b_pub_fill": (23, 28, 38, 255),
        "b_pub_border": (36, 43, 59, 255),
        "b_pub_accent": (100, 116, 139, 170),
        "b_me_fill": (27, 42, 65, 255),
        "b_me_border": (48, 74, 112, 255),
        "b_me_accent": (96, 165, 250, 220),
        "b_sender": "#CBD5E1",
        "b_time": "#64748B",
        "b_text": "#F3F5F8",
    },
    "light": {
        "minimal": True,
        "bg_base": "#F7F8FA",
        "shell_top": (247, 248, 250, 255),
        "shell_mid": (247, 248, 250, 255),
        "shell_bottom": (247, 248, 250, 255),
        "orb_teal": (0, 0, 0, 0),
        "orb_emerald": (0, 0, 0, 0),
        "orb_indigo": (0, 0, 0, 0),
        "shell_border_top": (226, 232, 240, 255),
        "shell_border": (226, 232, 240, 255),
        "divider": (226, 232, 240, 255),
        "panel_fill": (255, 255, 255, 255),
        "card_fill": (255, 255, 255, 255),
        "card_border_top": (226, 232, 240, 255),
        "card_border": (226, 232, 240, 255),
        "input_bg": "#F8FAFC",
        "input_focus": "#FFFFFF",
        "input_border": "#CBD5E1",
        "btn_bg": "#FFFFFF",
        "btn_hover": "#F1F5F9",
        "btn_border": "#CBD5E1",
        "text": "#0F172A",
        "text_sec": "#475569",
        "text_muted": "#64748B",
        "toggle_off": "#CBD5E1",
        "popup_bg": "#FFFFFF",
        "chip_bg": "#F1F5F9",
        "b_pub_fill": (255, 255, 255, 255),
        "b_pub_border": (226, 232, 240, 255),
        "b_pub_accent": (148, 163, 184, 160),
        "b_me_fill": (239, 246, 255, 255),
        "b_me_border": (191, 219, 254, 255),
        "b_me_accent": (37, 99, 235, 210),
        "b_sender": "#334155",
        "b_time": "#64748B",
        "b_text": "#0F172A",
    },
}


def enable_windows_blur(hwnd: int, is_dark: bool = True, *, blur_behind: bool = True) -> bool:
    """Apply subtle Windows 10/11 backdrop blur (modern) or crisp matte rounded shell (minimal)."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class ACCENT_POLICY(ctypes.Structure):
            _fields_ = [
                ("AccentState", ctypes.c_int),
                ("AccentFlags", ctypes.c_int),
                ("GradientColor", wintypes.DWORD),
                ("AnimationId", ctypes.c_int),
            ]

        class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
            _fields_ = [
                ("Attribute", ctypes.c_int),
                ("Data", ctypes.c_void_p),
                ("SizeOfData", ctypes.c_size_t),
            ]

        # ACCENT_ENABLE_BLURBEHIND = 3 (modern glass), ACCENT_DISABLED = 0 (crisp solid minimalism)
        tint = (0x3A121212 if is_dark else 0x3AF0F4F8) if blur_behind else 0
        accent = ACCENT_POLICY(3 if blur_behind else 0, 0, tint, 0)
        data = WINDOWCOMPOSITIONATTRIBDATA(
            19,  # WCA_ACCENT_POLICY
            ctypes.addressof(accent),
            ctypes.sizeof(accent),
        )
        ok = bool(ctypes.windll.user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data)))

        # Windows 11 rounded corners so the OS blur clips cleanly to the shell radius
        if sys.getwindowsversion().build >= 22000:
            pref = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd), 33, ctypes.byref(pref), ctypes.sizeof(pref)
            )
            dark_flag = ctypes.c_int(1 if is_dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd), 20, ctypes.byref(dark_flag), ctypes.sizeof(dark_flag)
            )
        return ok
    except Exception:
        return False


# ---------------------------------------------------------------------- Vector Icons
_CACHED_LOGO_PIXMAP: Optional[QPixmap] = None


def _get_logo_pixmap() -> QPixmap:
    global _CACHED_LOGO_PIXMAP
    if _CACHED_LOGO_PIXMAP is None:
        pix = QPixmap(str(APP_LOGO_PATH)) if APP_LOGO_PATH.exists() else QPixmap()
        _CACHED_LOGO_PIXMAP = pix
    return _CACHED_LOGO_PIXMAP


def make_brand_pixmap(size: int = 34) -> QPixmap:
    """Return high-DPI scaled brand logo pixmap for the sidebar header."""
    src = _get_logo_pixmap()
    if not src.isNull():
        dpr = 2
        scaled = src.scaled(
            size * dpr,
            size * dpr,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        return scaled
    return make_line_icon("logo_outline", "#FACC15", size, 1.7).pixmap(size, size)


def make_app_icon(color_hex: str = "#F59E0B", badge_count: int = 0) -> QIcon:
    """Build multi-resolution app/tray icon from the custom brand logo (with optional unread badge)."""
    src = _get_logo_pixmap()
    if not src.isNull():
        icon = QIcon()
        for sz in (16, 24, 32, 48, 64, 128, 256):
            pix = QPixmap(sz, sz)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            scaled = src.scaled(
                sz,
                sz,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap((sz - scaled.width()) // 2, (sz - scaled.height()) // 2, scaled)
            if badge_count > 0 and sz >= 24:
                bsz = max(12, int(round(sz * 0.40)))
                bx = sz - bsz - max(1, sz // 32)
                by = max(1, sz // 32)
                p.setBrush(QColor("#EF4444"))
                p.setPen(QPen(QColor("#FFFFFF"), max(1.2, sz / 32.0)))
                p.drawEllipse(bx, by, bsz, bsz)
                p.setPen(QColor("#FFFFFF"))
                f = QFont("Segoe UI")
                f.setBold(True)
                f.setPixelSize(max(9, int(round(bsz * 0.56))))
                p.setFont(f)
                p.drawText(
                    QRectF(bx, by, bsz, bsz),
                    Qt.AlignmentFlag.AlignCenter,
                    "9+" if badge_count > 9 else str(badge_count),
                )
            p.end()
            icon.addPixmap(pix)
        return icon

    size = 64
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, size, size)
    c1 = QColor(color_hex)
    c2 = c1.darker(122)
    grad.setColorAt(0.0, c1.lighter(115))
    grad.setColorAt(1.0, c2)
    p.setBrush(grad)
    p.setPen(QPen(QColor(255, 255, 255, 95), 2))
    p.drawRoundedRect(4, 4, size - 8, size - 8, 18, 18)

    p.setBrush(QColor(255, 255, 255, 240))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(14, 16, 36, 25, 9, 9)
    p.drawPolygon(QPolygonF([QPointF(22, 40), QPointF(16, 49), QPointF(30, 40)]))
    p.setBrush(c2)
    for cx in (24, 32, 40):
        p.drawEllipse(QPointF(cx, 28.5), 2.5, 2.5)

    if badge_count > 0:
        p.setBrush(QColor("#EF4444"))
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.drawEllipse(39, 2, 23, 23)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(QRectF(39, 2, 23, 23), Qt.AlignmentFlag.AlignCenter, "9+" if badge_count > 9 else str(badge_count))

    p.end()
    return QIcon(pix)


def make_line_icon(name: str, color_hex: str, size: int = 18, stroke: float = 1.6) -> QIcon:
    scale = 2
    pix = QPixmap(size * scale, size * scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    c = QColor(color_hex)
    pen = QPen(c, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    s = size / 20.0
    p.scale(s, s)

    if name == "logo_outline":
        p.drawRoundedRect(QRectF(3, 3.5, 14, 10.5), 3.6, 3.6)
        p.drawLine(QPointF(7, 14), QPointF(5, 17))
        p.drawLine(QPointF(5, 17), QPointF(10, 14))
    elif name == "chat_solid":
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(3, 3.8, 14, 10.2), 3.5, 3.5)
        p.drawPolygon(QPolygonF([QPointF(7, 13.5), QPointF(5, 17.0), QPointF(10.5, 13.5)]))
    elif name == "chat":
        p.drawRoundedRect(QRectF(3, 4, 14, 10), 3.2, 3.2)
        p.drawLine(QPointF(7, 14), QPointF(5, 17))
        p.drawLine(QPointF(5, 17), QPointF(10, 14))
    elif name == "clock":
        p.drawEllipse(QPointF(10, 10), 6.8, 6.8)
        p.drawLine(QPointF(10, 6.2), QPointF(10, 10.2))
        p.drawLine(QPointF(10, 10.2), QPointF(13.0, 12.0))
    elif name == "automation":
        p.drawRoundedRect(QRectF(3.2, 4.4, 13.6, 12.4), 2.8, 2.8)
        p.drawLine(QPointF(3.4, 8.0), QPointF(16.6, 8.0))
        p.drawLine(QPointF(6.8, 2.8), QPointF(6.8, 5.4))
        p.drawLine(QPointF(13.2, 2.8), QPointF(13.2, 5.4))
        p.drawLine(QPointF(10.8, 10.2), QPointF(9.0, 12.6))
        p.drawLine(QPointF(9.0, 12.6), QPointF(11.1, 12.6))
        p.drawLine(QPointF(11.1, 12.6), QPointF(9.4, 15.0))
    elif name == "report":
        p.drawRoundedRect(QRectF(4.0, 3.0, 12.0, 14.0), 2.4, 2.4)
        p.drawLine(QPointF(7.0, 7.0), QPointF(13.0, 7.0))
        p.drawLine(QPointF(7.0, 10.2), QPointF(13.0, 10.2))
        p.drawLine(QPointF(7.0, 13.4), QPointF(10.6, 13.4))
    elif name == "quiz":
        p.drawRoundedRect(QRectF(3.8, 3.2, 12.4, 13.6), 2.6, 2.6)
        p.drawLine(QPointF(6.8, 10.2), QPointF(9.1, 12.5))
        p.drawLine(QPointF(9.1, 12.5), QPointF(13.4, 7.6))
    elif name == "gemini":
        path = QPainterPath()
        path.moveTo(10.0, 2.2)
        path.quadTo(10.5, 9.5, 17.8, 10.0)
        path.quadTo(10.5, 10.5, 10.0, 17.8)
        path.quadTo(9.5, 10.5, 2.2, 10.0)
        path.quadTo(9.5, 9.5, 10.0, 2.2)
        p.drawPath(path)
    elif name == "camera":
        p.drawRoundedRect(QRectF(2.8, 5.8, 14.4, 10.6), 2.4, 2.4)
        p.drawLine(QPointF(6.8, 5.8), QPointF(8.0, 3.8))
        p.drawLine(QPointF(8.0, 3.8), QPointF(12.0, 3.8))
        p.drawLine(QPointF(12.0, 3.8), QPointF(13.2, 5.8))
        p.drawEllipse(QPointF(10.0, 11.1), 2.7, 2.7)
    elif name == "image":
        p.drawRoundedRect(QRectF(2.8, 3.8, 14.4, 12.4), 2.4, 2.4)
        p.drawEllipse(QPointF(7.0, 7.6), 1.4, 1.4)
        path = QPainterPath()
        path.moveTo(4.0, 14.4)
        path.lineTo(8.4, 10.4)
        path.lineTo(11.0, 12.8)
        path.lineTo(13.6, 9.6)
        path.lineTo(16.0, 14.4)
        p.drawPath(path)
    elif name == "screen":
        p.drawRoundedRect(QRectF(2.8, 3.6, 14.4, 9.8), 2.0, 2.0)
        p.drawLine(QPointF(10.0, 13.4), QPointF(10.0, 16.4))
        p.drawLine(QPointF(6.6, 16.4), QPointF(13.4, 16.4))
    elif name == "whiteboard":
        p.drawRoundedRect(QRectF(3.0, 3.6, 14.0, 10.0), 2.0, 2.0)
        p.drawLine(QPointF(6.4, 10.4), QPointF(10.0, 7.2))
        p.drawLine(QPointF(10.0, 7.2), QPointF(13.6, 10.0))
        p.drawLine(QPointF(7.0, 13.6), QPointF(5.4, 16.8))
        p.drawLine(QPointF(13.0, 13.6), QPointF(14.6, 16.8))
    elif name == "volume_on":
        path = QPainterPath()
        path.moveTo(3.2, 7.8)
        path.lineTo(6.4, 7.8)
        path.lineTo(10.2, 4.4)
        path.lineTo(10.2, 15.6)
        path.lineTo(6.4, 12.2)
        path.lineTo(3.2, 12.2)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(10.0, 6.8, 4.4, 6.4), -50 * 16, 100 * 16)
        p.drawArc(QRectF(11.6, 4.8, 5.8, 10.4), -52 * 16, 104 * 16)
    elif name == "volume_off":
        path = QPainterPath()
        path.moveTo(3.2, 7.8)
        path.lineTo(6.4, 7.8)
        path.lineTo(10.2, 4.4)
        path.lineTo(10.2, 15.6)
        path.lineTo(6.4, 12.2)
        path.lineTo(3.2, 12.2)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12.8, 7.4), QPointF(17.2, 12.6))
        p.drawLine(QPointF(17.2, 7.4), QPointF(12.8, 12.6))
    elif name == "mic":
        p.drawRoundedRect(QRectF(7.4, 3.2, 5.2, 8.2), 2.6, 2.6)
        p.drawArc(QRectF(5.2, 6.8, 9.6, 7.6), 190 * 16, 160 * 16)
        p.drawLine(QPointF(10.0, 14.4), QPointF(10.0, 17.0))
        p.drawLine(QPointF(7.4, 17.0), QPointF(12.6, 17.0))
    elif name == "mic_off":
        p.drawRoundedRect(QRectF(7.4, 3.2, 5.2, 8.2), 2.6, 2.6)
        p.drawArc(QRectF(5.2, 6.8, 9.6, 7.6), 190 * 16, 160 * 16)
        p.drawLine(QPointF(10.0, 14.4), QPointF(10.0, 17.0))
        p.drawLine(QPointF(7.4, 17.0), QPointF(12.6, 17.0))
        p.drawLine(QPointF(3.5, 3.5), QPointF(16.5, 16.5))
    elif name == "chevron_down":
        p.drawLine(QPointF(5.4, 8.0), QPointF(10.0, 12.6))
        p.drawLine(QPointF(10.0, 12.6), QPointF(14.6, 8.0))
    elif name == "copy":
        p.drawRoundedRect(QRectF(6.8, 6.2, 9.2, 10.2), 2.0, 2.0)
        p.drawLine(QPointF(13.0, 6.2), QPointF(13.0, 4.4))
        p.drawLine(QPointF(13.0, 4.4), QPointF(4.6, 4.4))
        p.drawLine(QPointF(4.6, 4.4), QPointF(4.6, 13.4))
        p.drawLine(QPointF(4.6, 13.4), QPointF(6.8, 13.4))
    elif name == "refresh":
        p.drawArc(QRectF(4.0, 4.0, 12.0, 12.0), 35 * 16, 290 * 16)
        p.drawLine(QPointF(14.5, 3.6), QPointF(15.6, 7.2))
        p.drawLine(QPointF(15.6, 7.2), QPointF(12.0, 6.8))
    elif name == "gear":
        p.drawEllipse(QPointF(10, 10), 2.7, 2.7)
        p.drawEllipse(QPointF(10, 10), 5.6, 5.6)
        for i in range(8):
            ang = i * math.pi / 4
            p.drawLine(
                QPointF(10 + math.cos(ang) * 5.8, 10 + math.sin(ang) * 5.8),
                QPointF(10 + math.cos(ang) * 7.6, 10 + math.sin(ang) * 7.6),
            )
    elif name == "power":
        p.drawArc(QRectF(4, 4.5, 12, 12), 125 * 16, 290 * 16)
        p.drawLine(QPointF(10, 2.8), QPointF(10, 8.8))
    elif name == "sun":
        p.drawEllipse(QPointF(10, 10), 3.4, 3.4)
        for i in range(8):
            ang = i * math.pi / 4
            p.drawLine(
                QPointF(10 + math.cos(ang) * 5.6, 10 + math.sin(ang) * 5.6),
                QPointF(10 + math.cos(ang) * 7.5, 10 + math.sin(ang) * 7.5),
            )
    elif name == "moon":
        path = QPainterPath()
        path.moveTo(13.5, 12.5)
        path.cubicTo(10.0, 14.5, 5.8, 12.0, 6.2, 7.8)
        path.cubicTo(6.4, 5.7, 7.8, 4.1, 9.6, 3.5)
        path.cubicTo(6.2, 3.3, 3.5, 6.1, 3.5, 9.8)
        path.cubicTo(3.5, 13.6, 6.6, 16.5, 10.4, 16.5)
        path.cubicTo(13.1, 16.5, 15.4, 15.0, 16.3, 12.7)
        path.cubicTo(15.3, 12.9, 14.3, 12.8, 13.5, 12.5)
        p.drawPath(path)
    elif name == "check_circle":
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(10, 10), 7.2, 7.2)
        p.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawLine(QPointF(6.8, 10.2), QPointF(9.1, 12.6))
        p.drawLine(QPointF(9.1, 12.6), QPointF(13.5, 7.6))
    elif name == "search":
        p.drawEllipse(QPointF(8.8, 8.8), 5.0, 5.0)
        p.drawLine(QPointF(12.5, 12.5), QPointF(16.6, 16.6))
    elif name == "trash":
        p.drawLine(QPointF(4.2, 5.8), QPointF(15.8, 5.8))
        p.drawLine(QPointF(7.8, 3.8), QPointF(12.2, 3.8))
        p.drawRoundedRect(QRectF(5.6, 5.8, 8.8, 10.6), 1.6, 1.6)
        p.drawLine(QPointF(8.6, 8.8), QPointF(8.6, 13.6))
        p.drawLine(QPointF(11.4, 8.8), QPointF(11.4, 13.6))
    elif name == "export":
        p.drawRoundedRect(QRectF(3.8, 5.5, 11.5, 11.0), 2.2, 2.2)
        p.drawLine(QPointF(9.8, 10.2), QPointF(16.2, 3.8))
        p.drawLine(QPointF(12.6, 3.8), QPointF(16.2, 3.8))
        p.drawLine(QPointF(16.2, 3.8), QPointF(16.2, 7.4))
    elif name == "send":
        path = QPainterPath()
        path.moveTo(3.2, 10.0)
        path.lineTo(16.6, 3.6)
        path.lineTo(13.6, 16.4)
        path.lineTo(9.2, 11.4)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(9.2, 11.4), QPointF(16.4, 3.8))
    elif name == "smile":
        p.drawEllipse(QPointF(10, 10), 6.8, 6.8)
        p.drawPoint(QPointF(7.6, 8.4))
        p.drawPoint(QPointF(12.4, 8.4))
        p.drawArc(QRectF(6.5, 7.6, 7.0, 6.0), 205 * 16, 130 * 16)
    elif name == "users":
        p.drawEllipse(QPointF(8, 7.2), 2.7, 2.7)
        p.drawArc(QRectF(3.4, 11.2, 9.2, 6.5), 10 * 16, 160 * 16)
        p.drawEllipse(QPointF(13.8, 8.0), 2.0, 2.0)
        p.drawArc(QRectF(11.4, 11.6, 5.6, 5.2), 10 * 16, 115 * 16)
    elif name == "tray":
        p.drawRoundedRect(QRectF(3.5, 4, 13, 12), 2.4, 2.4)
        p.drawLine(QPointF(10, 7.2), QPointF(10, 12.2))
        p.drawLine(QPointF(7.6, 10.0), QPointF(10, 12.4))
        p.drawLine(QPointF(12.4, 10.0), QPointF(10, 12.4))
    elif name == "eye":
        path = QPainterPath()
        path.moveTo(2.8, 10)
        path.quadTo(10, 4.0, 17.2, 10)
        path.quadTo(10, 16.0, 2.8, 10)
        p.drawPath(path)
        p.drawEllipse(QPointF(10, 10), 2.2, 2.2)
    elif name == "refresh":
        p.drawArc(QRectF(4, 4, 12, 12), 40 * 16, 285 * 16)
        p.drawLine(QPointF(13.0, 4.0), QPointF(15.6, 6.6))
        p.drawLine(QPointF(15.6, 6.6), QPointF(12.4, 7.4))
    elif name == "win_close":
        p.drawLine(QPointF(5.5, 5.5), QPointF(14.5, 14.5))
        p.drawLine(QPointF(14.5, 5.5), QPointF(5.5, 14.5))
    elif name == "win_max":
        p.drawRoundedRect(QRectF(5.5, 5.5, 9, 9), 1.6, 1.6)
    elif name == "win_min":
        p.drawLine(QPointF(5.5, 10.5), QPointF(14.5, 10.5))

    p.end()
    pix.setDevicePixelRatio(scale)
    return QIcon(pix)


def ensure_arrow_icons() -> Dict[str, str]:
    res_icon_dir = RESOURCE_DIR / "assets"
    write_icon_dir = APP_DIR / "assets"
    specs = {
        "down_dark": ("#99AAB5", "M4 6 L8 10 L12 6"),
        "up_dark": ("#99AAB5", "M4 10 L8 6 L12 10"),
        "down_light": ("#475569", "M4 6 L8 10 L12 6"),
        "up_light": ("#475569", "M4 10 L8 6 L12 10"),
    }
    paths: Dict[str, str] = {}
    for key, (color, d) in specs.items():
        res_path = res_icon_dir / f"chev_{key}.svg"
        if res_path.exists():
            paths[key] = res_path.as_posix()
            continue
        write_icon_dir.mkdir(parents=True, exist_ok=True)
        fpath = write_icon_dir / f"chev_{key}.svg"
        if not fpath.exists():
            fpath.write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
                f'<path fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
                f'stroke-linejoin="round" d="{d}"/></svg>',
                encoding="utf-8",
            )
        paths[key] = fpath.as_posix()
    return paths


# ---------------------------------------------------------------------- Custom Glass Widgets
class GlassShell(QWidget):
    """Unified rounded frosted glass window shell with subtle ambient mesh glows."""

    def __init__(self, theme_getter, is_maximized_getter) -> None:
        super().__init__()
        self._get_theme = theme_getter
        self._is_max = is_maximized_getter

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self._get_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        radius = 0.0 if self._is_max() else 16.0
        rect = QRectF(self.rect())
        if not self._is_max():
            rect = rect.adjusted(0.6, 0.6, -0.6, -0.6)

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)

        base = QLinearGradient(0, 0, self.width(), self.height())
        base.setColorAt(0.0, QColor(*t["shell_top"]))
        base.setColorAt(0.5, QColor(*t["shell_mid"]))
        base.setColorAt(1.0, QColor(*t["shell_bottom"]))
        p.fillRect(self.rect(), base)

        if not t.get("minimal"):
            w, h = self.width(), self.height()
            for cx, cy, rad, rgba in (
                (w * 0.14, h * 0.86, max(w, h) * 0.44, t["orb_teal"]),
                (w * 0.88, h * 0.18, max(w, h) * 0.36, t["orb_emerald"]),
                (w * 0.50, h * 0.08, max(w, h) * 0.38, t["orb_indigo"]),
            ):
                rg = QRadialGradient(cx, cy, rad)
                rg.setColorAt(0.0, QColor(*rgba))
                rg.setColorAt(0.55, QColor(rgba[0], rgba[1], rgba[2], int(rgba[3] * 0.3)))
                rg.setColorAt(1.0, QColor(rgba[0], rgba[1], rgba[2], 0))
                p.fillRect(self.rect(), rg)

        p.setClipping(False)
        if not self._is_max():
            b_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            b_grad.setColorAt(0.0, QColor(*t["shell_border_top"]))
            b_grad.setColorAt(0.3, QColor(*t["shell_border"]))
            b_grad.setColorAt(1.0, QColor(*t["shell_border"]))
            p.setPen(QPen(b_grad, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, radius, radius)
        p.end()


class GlassCard(QFrame):
    """Translucent frosted card with subtle 1px specular border."""

    def __init__(self, theme_getter, radius: int = 14, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._get_theme = theme_getter
        self._radius = radius

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self._get_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rad = min(self._radius, 11) if t.get("minimal") else self._radius
        rect = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        p.setBrush(QColor(*t["card_fill"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(rect, rad, rad)

        if t.get("minimal"):
            p.setPen(QPen(QColor(*t["card_border"]), 1.0))
        else:
            b_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            b_grad.setColorAt(0.0, QColor(*t["card_border_top"]))
            b_grad.setColorAt(0.45, QColor(*t["card_border"]))
            b_grad.setColorAt(1.0, QColor(t["card_border"][0], t["card_border"][1], t["card_border"][2], int(t["card_border"][3] * 0.6)))
            p.setPen(QPen(b_grad, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, rad, rad)
        p.end()


class ColumnPane(QFrame):
    """Subtle frosted side column panel with clean edge divider."""

    def __init__(self, theme_getter, border_side: str = "left", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._get_theme = theme_getter
        self._side = border_side

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self._get_theme()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(*t["panel_fill"]))
        p.setPen(QPen(QColor(*t["divider"]), 1.0))
        if self._side == "left":
            p.drawLine(0, 0, 0, self.height())
        elif self._side == "right":
            p.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        p.end()


class GlassToggle(QAbstractButton):
    """Smooth animated pill toggle switch matching the mockup."""

    def __init__(self, theme_getter, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._get_theme = theme_getter
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(38, 20)
        self._offset = 0.0
        self._anim = QPropertyAnimation(self, b"thumb_offset", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    thumb_offset = Property(float, _get_offset, _set_offset)

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        self._offset = 1.0 if checked else 0.0
        self.update()

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(38, 20)

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self._get_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.42)

        track = QRectF(0.8, 0.8, self.width() - 1.6, self.height() - 1.6)
        c_off = QColor(t["toggle_off"])
        c_on = QColor(t["toggle_on"])
        r = int(c_off.red() + (c_on.red() - c_off.red()) * self._offset)
        g = int(c_off.green() + (c_on.green() - c_off.green()) * self._offset)
        b = int(c_off.blue() + (c_on.blue() - c_off.blue()) * self._offset)
        p.setBrush(QColor(r, g, b))
        p.setPen(QPen(QColor(255, 255, 255, 42 if self._offset > 0.5 else 24), 1.0))
        p.drawRoundedRect(track, 9.5, 9.5)

        margin = 2.6
        diam = self.height() - margin * 2
        travel = self.width() - diam - margin * 2
        x = margin + travel * self._offset
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor(0, 0, 0, 26), 0.5))
        p.drawEllipse(QRectF(x, margin, diam, diam))
        p.end()


class FloatingToastBanner(QFrame):
    """Sleek non-blocking bottom-center toast banner for instant action feedback."""

    def __init__(self, parent: QWidget, theme_getter: Callable[[], Dict[str, Any]]) -> None:
        super().__init__(parent)
        self._get_theme = theme_getter
        self._kind: str = "success"
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(9)

        self._badge = QLabel("✓")
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setFixedSize(20, 20)
        self._text = QLabel("")
        self._text.setWordWrap(False)
        lay.addWidget(self._badge, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self._text, 0, Qt.AlignmentFlag.AlignVCenter)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self.hide()
        self.apply_theme()

    def apply_theme(self) -> None:
        t = self._get_theme()
        is_dark = t.get("bg_base", "#0B0D12").lower().startswith("#0") or t.get("bg_base", "#0B0D12").lower().startswith("#1")
        if self._kind == "success":
            bg = "rgba(15, 36, 28, 242)" if is_dark else "rgba(236, 253, 245, 248)"
            border = "rgba(52, 211, 153, 0.58)" if is_dark else "rgba(16, 185, 129, 0.55)"
            fg = "#ECFDF5" if is_dark else "#065F46"
            badge_bg = "#10B981"
            badge_fg = "#FFFFFF"
            self._badge.setText("✓")
        elif self._kind == "warn":
            bg = "rgba(42, 31, 14, 242)" if is_dark else "rgba(255, 251, 235, 248)"
            border = "rgba(251, 191, 36, 0.58)" if is_dark else "rgba(245, 158, 11, 0.55)"
            fg = "#FEF3C7" if is_dark else "#92400E"
            badge_bg = "#F59E0B"
            badge_fg = "#111827"
            self._badge.setText("!")
        else:
            bg = "rgba(22, 25, 34, 242)" if is_dark else "rgba(248, 250, 252, 248)"
            border = "rgba(148, 163, 184, 0.36)" if is_dark else "rgba(100, 116, 139, 0.35)"
            fg = t.get("text", "#F3F4F6")
            badge_bg = "rgba(148, 163, 184, 0.28)" if is_dark else "rgba(100, 116, 139, 0.20)"
            badge_fg = fg
            self._badge.setText("•")

        self.setStyleSheet(
            f"FloatingToastBanner {{"
            f"  background-color: {bg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 12px;"
            f"}}"
        )
        self._badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_fg};"
            f"border-radius: 10px; font-weight: 800; font-size: 11px;"
        )
        self._text.setStyleSheet(
            f"color: {fg}; font-family: 'Vazirmatn', 'Segoe UI', sans-serif;"
            f"font-size: 12.5px; font-weight: 700; background: transparent;"
        )

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        max_w = max(220, parent.width() - 80)
        w = min(max_w, self.sizeHint().width() + 8)
        h = max(40, self.sizeHint().height())
        self.resize(w, h)
        x = max(20, (parent.width() - w) // 2)
        y = max(60, parent.height() - h - 26)
        self.move(x, y)

    def show_message(self, message: str, kind: str = "success", duration_ms: int = 2300) -> None:
        text = str(message or "").strip()
        if not text:
            return
        self._kind = kind if kind in ("success", "warn", "info") else "success"
        self._text.setText(text)
        self.apply_theme()
        self.reposition()
        self.show()
        self.raise_()
        self._hide_timer.start(max(1200, int(duration_ms)))


class _StylePreviewCanvas(QWidget):
    """Mini crisp architectural wireframe preview inside the first-launch style chooser."""

    def __init__(self, style_key: str, accent_hex: str = "#F5C542", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._style_key = style_key
        self._accent = QColor(accent_hex)
        self.setFixedHeight(112)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        r = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        is_min = self._style_key == "minimal"

        # Base frame
        p.setBrush(QColor("#0C0E13") if is_min else QColor("#1D1B18"))
        p.setPen(QPen(QColor("#232938") if is_min else QColor(255, 255, 255, 36), 1.0))
        p.drawRoundedRect(r, 9, 9)

        # Right RTL sidebar
        sb_w = w * 0.24
        sb_rect = QRectF(w - sb_w - 1, 1, sb_w, h - 2)
        p.setBrush(QColor("#11141B") if is_min else QColor(255, 255, 255, 10))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(sb_rect, 8, 8)
        p.setPen(QPen(QColor("#1E2330") if is_min else QColor(255, 255, 255, 24), 1.0))
        p.drawLine(QPointF(w - sb_w, 2), QPointF(w - sb_w, h - 2))

        # Sidebar nav lines + active gold indicator
        for idx in range(5):
            ny = 20 + idx * 14
            if idx == 0:
                if is_min:
                    p.setBrush(QColor(self._accent.red(), self._accent.green(), self._accent.blue(), 36))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawRoundedRect(QRectF(w - sb_w + 6, ny - 2, sb_w - 12, 11), 3, 3)
                    p.setBrush(self._accent)
                    p.drawRoundedRect(QRectF(w - 6, ny - 2, 2.5, 11), 1.2, 1.2)
                else:
                    p.setBrush(self._accent)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawRoundedRect(QRectF(w - sb_w + 6, ny - 2, sb_w - 12, 11), 5, 5)
            else:
                p.setBrush(QColor("#2A3244") if is_min else QColor(255, 255, 255, 24))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(QRectF(w - sb_w + 10, ny, sb_w - 20, 6), 3, 3)

        if is_min:
            # Spacious 2-column Minimalism canvas: header + clean bubbles + 1-row quick bot bar
            main_w = w - sb_w - 14
            p.setPen(QPen(QColor("#1E2330"), 1.0))
            p.drawLine(QPointF(6, 20), QPointF(w - sb_w - 6, 20))
            p.setBrush(QColor("#171C26"))
            p.setPen(QPen(QColor("#232938"), 0.8))
            p.drawRoundedRect(QRectF(main_w * 0.34, 28, main_w * 0.62, 18), 6, 6)
            p.setBrush(QColor("#1B2A41"))
            p.drawRoundedRect(QRectF(10, 52, main_w * 0.48, 16), 6, 6)
            p.setBrush(QColor("#171C26"))
            p.drawRoundedRect(QRectF(main_w * 0.44, 73, main_w * 0.52, 13), 6, 6)
            # Sleek 1-row bottom quick bot strip
            p.setBrush(QColor("#141822"))
            p.setPen(QPen(QColor("#252D3F"), 0.8))
            p.drawRoundedRect(QRectF(10, h - 19, main_w, 12), 5, 5)
            p.setBrush(self._accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(w - sb_w - 28, h - 16, 14, 6), 3, 3)
        else:
            # Classic 3-column Modern layout: left smart drawer cards + middle chat
            ld_w = w * 0.25
            p.setBrush(QColor(255, 255, 255, 9))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(1, 1, ld_w, h - 2), 8, 8)
            for idx in range(3):
                p.setBrush(QColor(255, 255, 255, 16))
                p.setPen(QPen(QColor(255, 255, 255, 28), 0.8))
                p.drawRoundedRect(QRectF(7, 10 + idx * 32, ld_w - 14, 26), 6, 6)
            cx = ld_w + 8
            cw = w - sb_w - ld_w - 16
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(QRectF(cx + cw * 0.25, 26, cw * 0.72, 18), 6, 6)
            p.setBrush(QColor(28, 86, 118, 130))
            p.drawRoundedRect(QRectF(cx, 50, cw * 0.62, 16), 6, 6)
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(QRectF(cx, h - 22, cw, 14), 6, 6)
        p.end()


class StyleChooserDialog(QDialog):
    """First-launch interactive UI style chooser (Windows only): Minimalism vs Modern."""

    def __init__(self, initial_style: str = "minimal", accent_hex: str = "#F5C542", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.selected_style: str = initial_style if initial_style in ("minimal", "modern") else "minimal"
        self._accent_hex = accent_hex
        self.setWindowTitle(f"انتخاب سبک طراحی — {APP_NAME}")
        self.setModal(True)
        self.setFixedSize(680, 445)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setStyleSheet(
            "QDialog { background-color: #0C0E13; color: #F3F5F8; "
            "font-family: 'Vazirmatn', 'Segoe UI', sans-serif; }"
            "QLabel { background: transparent; color: #F3F5F8; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(make_brand_pixmap(34))
        ico.setFixedSize(36, 36)
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        title = QLabel("سبک طراحی دلخواه خود را انتخاب کنید")
        title.setStyleSheet("font-size: 17px; font-weight: 800; color: #F3F5F8;")
        sub = QLabel("این انتخاب به‌عنوان پیش‌فرض ذخیره می‌شود و هر زمان از نوار بالا یا تنظیمات قابل تغییر است.")
        sub.setStyleSheet("font-size: 12px; color: #94A3B8;")
        t_col.addWidget(title)
        t_col.addWidget(sub)
        hdr.addWidget(ico)
        hdr.addLayout(t_col, 1)
        root.addLayout(hdr)

        # Two selectable preview cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        self._cards: Dict[str, QFrame] = {}
        specs = (
            (
                "minimal",
                "مینیمالیسم",
                "پیشنهادی",
                "خلوت، تمام‌عرض و بدون ستون اضافی؛ هدر شفاف، نوار سریع ربات و تنظیمات دسته‌بندی‌شده.",
            ),
            (
                "modern",
                "مدرن",
                "کلاسیک",
                "شیشه‌ای و سه‌ستونه؛ همراه با پنل سریع ثابت کنار صفحه و چیدمان آشنای قبلی.",
            ),
        )
        for key, name, badge_txt, desc in specs:
            card = QFrame()
            card.setObjectName("StyleCard")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.mousePressEvent = lambda _ev, k=key: self._select(k)  # type: ignore
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 14, 14, 14)
            cl.setSpacing(10)

            cl.addWidget(_StylePreviewCanvas(key, accent_hex=self._accent_hex))

            nr = QHBoxLayout()
            nlbl = QLabel(name)
            nlbl.setStyleSheet("font-size: 15px; font-weight: 800; color: #F3F5F8;")
            blbl = QLabel(badge_txt)
            if key == "minimal":
                blbl.setStyleSheet(
                    f"background: rgba(245, 197, 66, 0.16); color: {self._accent_hex}; "
                    f"border: 1px solid rgba(245, 197, 66, 0.45); border-radius: 9px; "
                    f"padding: 2px 8px; font-size: 10.5px; font-weight: 700;"
                )
            else:
                blbl.setStyleSheet(
                    "background: rgba(148, 163, 184, 0.14); color: #94A3B8; "
                    "border: 1px solid rgba(148, 163, 184, 0.28); border-radius: 9px; "
                    "padding: 2px 8px; font-size: 10.5px; font-weight: 600;"
                )
            nr.addWidget(nlbl)
            nr.addStretch(1)
            nr.addWidget(blbl)
            cl.addLayout(nr)

            dlbl = QLabel(desc)
            dlbl.setWordWrap(True)
            dlbl.setStyleSheet("font-size: 11.5px; color: #94A3B8; line-height: 1.5;")
            cl.addWidget(dlbl, 1)

            self._cards[key] = card
            cards_row.addWidget(card, 1)
        root.addLayout(cards_row, 1)

        # Bottom action row + maziyar.tech link
        foot = QHBoxLayout()
        foot.setSpacing(10)
        site_btn = QPushButton(SITE_DISPLAY)
        site_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        site_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #64748B; "
            "font-size: 11.5px; font-weight: 600; padding: 4px 6px; }"
            f"QPushButton:hover {{ color: {self._accent_hex}; }}"
        )
        site_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(SITE_URL)))
        foot.addWidget(site_btn)
        foot.addStretch(1)

        self._confirm_btn = QPushButton("ادامه با سبک «مینیمالیسم»")
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.setFixedHeight(38)
        self._confirm_btn.setStyleSheet(
            f"QPushButton {{ background-color: {self._accent_hex}; color: #11141B; border: none; "
            "border-radius: 10px; padding: 0 22px; font-size: 13px; font-weight: 800; }"
            "QPushButton:hover { background-color: #FDE047; }"
        )
        self._confirm_btn.clicked.connect(self.accept)
        foot.addWidget(self._confirm_btn)
        root.addLayout(foot)

        self._select(self.selected_style)

    def _select(self, key: str) -> None:
        self.selected_style = key
        for k, card in self._cards.items():
            if k == key:
                card.setStyleSheet(
                    f"QFrame#StyleCard {{ background-color: #161B26; border: 2px solid {self._accent_hex}; border-radius: 14px; }}"
                )
            else:
                card.setStyleSheet(
                    "QFrame#StyleCard { background-color: #121620; border: 1px solid #232938; border-radius: 14px; }"
                )
        label = "مینیمالیسم" if key == "minimal" else "مدرن"
        self._confirm_btn.setText(f"ادامه با سبک «{label}»")


# ---------------------------------------------------------------------- Rounded Chat Bubbles (QListView)
class ChatMessageModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self._items: List[Dict[str, Any]] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:  # noqa: N802
        if not index.isValid() or not (0 <= index.row() < len(self._items)):
            return None
        if role == Qt.ItemDataRole.UserRole:
            return self._items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._items[index.row()].get("text", "")
        return None

    def set_items(self, items: List[Dict[str, Any]]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def append_item(self, item: Dict[str, Any]) -> None:
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append(item)
        self.endInsertRows()

    def item_at(self, row: int) -> Optional[Dict[str, Any]]:
        if 0 <= row < len(self._items):
            return self._items[row]
        return None


class ChatBubbleDelegate(QStyledItemDelegate):
    """Paints true rounded frosted glass chat bubbles sized naturally to text content."""

    def __init__(self, theme_getter, font_size_getter, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._get_theme = theme_getter
        self._get_fsize = font_size_getter

    def _measure(self, msg: Dict[str, Any], view_width: int) -> Dict[str, Any]:
        fsize = self._get_fsize()
        sender_font = QFont("Vazirmatn", max(8, fsize - 2), QFont.Weight.DemiBold)
        body_font = QFont("Vazirmatn", fsize)

        mtype = int(msg.get("type", 0))
        is_me = bool(msg.get("is_me"))
        sender_raw = "شما" if is_me else str(msg.get("sender") or "ناشناس")
        if mtype == 2:
            rec = str(msg.get("recipient") or "").strip()
            if rec and not is_me:
                sender_raw = f"{sender_raw} (خصوصی)"
            elif rec:
                sender_raw = f"شما ← {rec} (خصوصی)"
        elif mtype == 1:
            sender_raw = f"{sender_raw} (ارائه‌دهنده)"
        elif mtype == 5:
            sender_raw = f"{sender_raw} (میزبان)"
        when_str = str(msg.get("when_str") or "")
        header_text = f"{sender_raw}  •  {when_str}"

        body_text = str(msg.get("text") or "")

        pad_x, pad_y = 14, 9
        outer_x = 12
        max_bubble_w = max(210, int((view_width - outer_x * 2) * 0.80))
        max_text_w = max_bubble_w - pad_x * 2 - 4

        fm_h = QFontMetrics(sender_font)
        header_w = fm_h.horizontalAdvance(header_text)
        header_h = fm_h.height()

        fm_b = QFontMetrics(body_font)
        b_rect = fm_b.boundingRect(0, 0, max_text_w, 10000, Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignRight, body_text)
        body_w = min(max_text_w, b_rect.width() + 4)
        body_h = max(fm_b.height(), b_rect.height() + 2)

        bubble_w = min(max_bubble_w, max(header_w, body_w) + pad_x * 2 + 6)
        bubble_h = pad_y * 2 + header_h + 4 + body_h
        return {
            "header_text": header_text,
            "header_h": header_h,
            "sender_font": sender_font,
            "body_text": body_text,
            "body_font": body_font,
            "body_h": body_h,
            "bubble_w": bubble_w,
            "bubble_h": bubble_h,
            "pad_x": pad_x,
            "pad_y": pad_y,
            "outer_x": outer_x,
        }

    def sizeHint(self, option, index: QModelIndex) -> QSize:  # noqa: N802
        msg = index.data(Qt.ItemDataRole.UserRole)
        if not msg:
            return QSize(100, 32)
        view_w = option.widget.viewport().width() if option.widget and hasattr(option.widget, "viewport") else max(380, option.rect.width())
        if msg.get("is_session_divider") or msg.get("is_auto_bot"):
            return QSize(view_w, 36)
        m = self._measure(msg, view_w)
        return QSize(view_w, m["bubble_h"] + 9)

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        msg = index.data(Qt.ItemDataRole.UserRole)
        if not msg:
            return
        t = self._get_theme()
        view_w = option.rect.width()
        m = self._measure(msg, view_w)

        mtype = int(msg.get("type", 0))
        is_me = bool(msg.get("is_me"))
        is_history = bool(msg.get("is_history"))
        is_divider = bool(msg.get("is_session_divider"))
        is_bot = bool(msg.get("is_auto_bot"))

        if is_divider or is_bot:
            # Compact centered status pill for session history dividers & auto-bot confirmations
            pill_txt = str(msg.get("text") or "").strip()
            if not is_divider:
                lbl_prefix = str(msg.get("label") or "ربات").strip()
                when_s = str(msg.get("when_str") or "").strip()
                pill_txt = f"🤖 {lbl_prefix}: {pill_txt}" + (f"  •  {when_s}" if when_s else "")
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pfont = QFont("Vazirmatn", max(8, self._get_font_size() - 1), QFont.Weight.DemiBold)
            painter.setFont(pfont)
            fm = QFontMetrics(pfont)
            tw = min(view_w - 48, fm.horizontalAdvance(pill_txt) + 28)
            th = max(24, fm.height() + 10)
            px = option.rect.left() + (view_w - tw) / 2.0
            py = option.rect.top() + max(4, (option.rect.height() - th) / 2.0)
            prect = QRectF(px, py, tw, th)
            painter.setBrush(QColor(t["accent_bg"]) if is_bot and not is_divider else QColor(t["input_bg"]))
            painter.setPen(QPen(QColor(t["accent_border"]) if is_bot and not is_divider else QColor(t["input_border"]), 1.0))
            painter.drawRoundedRect(prect, th / 2.0, th / 2.0)
            painter.setPen(QColor(t["accent_soft"] if is_bot and not is_divider else t["text_sec"]))
            painter.drawText(prect.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignCenter, fm.elidedText(pill_txt, Qt.TextElideMode.ElideRight, int(tw - 20)))
            painter.restore()
            return

        if mtype == 2:
            fill, border, accent = t["b_priv_fill"], t["b_priv_border"], t["b_priv_accent"]
            sender_col = t["b_sender_priv"]
        elif is_me:
            fill, border, accent = t["b_me_fill"], t["b_me_border"], t["b_me_accent"]
            sender_col = t["b_sender_me"]
        elif not is_history:
            fill, border, accent = t["b_new_fill"], t["b_new_border"], t["b_new_accent"]
            sender_col = t["b_sender"]
        else:
            fill, border, accent = t["b_pub_fill"], t["b_pub_border"], t["b_pub_accent"]
            sender_col = t["b_sender"]

        # Right-aligned rounded bubble inside RTL chat feed
        bx = option.rect.right() - m["outer_x"] - m["bubble_w"]
        by = option.rect.top() + 4
        brect = QRectF(bx, by, m["bubble_w"], m["bubble_h"])

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        bubble_path = QPainterPath()
        bubble_path.addRoundedRect(brect, 13, 13)
        painter.setBrush(QColor(*fill))
        painter.setPen(QPen(QColor(*border), 1.0))
        painter.drawPath(bubble_path)

        # Crisp thin right accent stripe clipped inside the rounded bubble
        painter.setClipPath(bubble_path)
        accent_rect = QRectF(brect.right() - 3.2, brect.top(), 3.2, brect.height())
        painter.fillRect(accent_rect, QColor(*accent))
        painter.setClipping(False)

        # Header text (sender + timestamp)
        inner_left = brect.left() + m["pad_x"]
        inner_w = brect.width() - m["pad_x"] * 2 - 4
        painter.setFont(m["sender_font"])
        painter.setPen(QColor(sender_col))
        hrect = QRectF(inner_left, brect.top() + m["pad_y"], inner_w, m["header_h"])
        painter.drawText(hrect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, m["header_text"])

        # Message body (pixel-aligned identically with header right edge)
        body_y = brect.top() + m["pad_y"] + m["header_h"] + 4
        body_rect = QRectF(inner_left, body_y, inner_w, m["body_h"] + 2)
        painter.setFont(m["body_font"])
        painter.setPen(QColor(t["b_text"]))
        opt = QTextOption()
        opt.setTextDirection(Qt.LayoutDirection.RightToLeft)
        opt.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        painter.drawText(body_rect, m["body_text"], opt)

        painter.restore()


# ---------------------------------------------------------------------- Settings Helpers & Multi-Account Model
_LEGACY_ACCOUNT_KEYS = (
    "url",
    "session_override",
    "auto_repeat",
    "repeat_count",
    "repeat_window",
    "repeat_cooldown",
    "repeat_distinct_users",
    "greeting_enabled",
    "greeting_text",
    "greeted_session_hashes",
    "timer_hours",
    "timer_mins",
    "timer_secs",
    "auto_unit_name",
    "auto_selected_unit_id",
    "auto_selected_term_url",
    "auto_selected_term_title",
    "auto_student_id",
    "auto_password_enc",
    "auto_remember_password",
    "auto_enabled",
    "auto_pre_join_mins",
    "auto_retry_secs",
    "auto_disconnect_on_end",
    "auto_switch_to_chat",
    "auto_login_on_startup",
    "auto_cached_courses",
    "auto_cached_student_name",
)


def make_default_account_dict(
    account_id: str = "acc_1",
    label: str = "اکانت ۱",
    color: str = ACCOUNT_COLORS[0],
) -> Dict[str, Any]:
    return {
        "id": account_id,
        "label": label,
        "color": color,
        "url": "",
        "session_override": "",
        "auto_repeat": True,
        "repeat_count": 3,
        "repeat_window": 60,
        "repeat_cooldown": 120,
        "repeat_distinct_users": True,
        "greeting_enabled": False,
        "greeting_text": "سلام خسته نباشید",
        "greeted_session_hashes": [],
        "timer_hours": 1,
        "timer_mins": 0,
        "timer_secs": 0,
        "auto_unit_name": "",
        "auto_selected_unit_id": "",
        "auto_selected_term_url": "",
        "auto_selected_term_title": "",
        "auto_student_id": "",
        "auto_password_enc": "",
        "auto_remember_password": True,
        "auto_enabled": False,
        "auto_pre_join_mins": 2,
        "auto_retry_secs": 25,
        "auto_disconnect_on_end": True,
        "auto_switch_to_chat": True,
        "auto_login_on_startup": False,
        "auto_cached_courses": [],
        "auto_cached_student_name": "",
    }


@dataclass
class AccountRuntime:
    """Strictly isolated runtime state & config for one active account."""

    account_id: str
    label: str
    color: str
    url: str = ""
    session_override: str = ""
    auto_repeat: bool = True
    repeat_count: int = 3
    repeat_window: int = 60
    repeat_cooldown: int = 120
    repeat_distinct_users: bool = True
    greeting_enabled: bool = False
    greeting_text: str = "سلام خسته نباشید"
    greeted_hashes: List[str] = field(default_factory=list)
    timer_hours: int = 1
    timer_mins: int = 0
    timer_secs: int = 0

    # Isolated live connection & chat state (never shared across accounts)
    messages: List[Dict[str, Any]] = field(default_factory=list)
    unread_count: int = 0
    total_new_count: int = 0
    auto_sent_count: int = 0
    online_users_count: int = 0
    found_pods: List[str] = field(default_factory=list)
    found_share_pods: List[str] = field(default_factory=list)
    shared_images: List[Dict[str, Any]] = field(default_factory=list)
    active_shared_id: str = ""
    share_status: Dict[str, Any] = field(default_factory=dict)
    unread_shared_count: int = 0
    voice_speakers: List[Dict[str, Any]] = field(default_factory=list)
    voice_live_activity: List[Dict[str, Any]] = field(default_factory=list)
    mic_state: Dict[str, Any] = field(default_factory=dict)
    my_mic_level: float = 0.0
    room_title: str = ""
    is_connected: bool = False
    is_connecting: bool = False
    current_state: str = "disconnected"
    net_title: str = "Wi-Fi • مستقیم"
    net_ip: str = "آماده اتصال"
    thread: Optional[QThread] = None
    worker: Optional["WatcherWorker"] = None
    run_id: str = ""
    pending_auto_connect_url: str = ""
    pending_auto_course_title: str = ""
    pending_leave_reason: str = ""
    last_reported_status: str = ""
    connect_deadline: Optional[float] = None
    entry_mode: str = "manual"
    history_session_id: str = ""
    shared_seq: int = 0
    repeat_live_status: Dict[str, Any] = field(default_factory=dict)
    auto_live_status: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any], fallback_idx: int = 0) -> "AccountRuntime":
        aid = str(data.get("id") or f"acc_{fallback_idx + 1}")
        lbl = str(data.get("label") or f"اکانت {fallback_idx + 1}").strip() or f"اکانت {fallback_idx + 1}"
        col = str(data.get("color") or ACCOUNT_COLORS[fallback_idx % len(ACCOUNT_COLORS)])
        return cls(
            account_id=aid,
            label=lbl,
            color=col,
            url=str(data.get("url") or ""),
            session_override=str(data.get("session_override") or ""),
            auto_repeat=bool(data.get("auto_repeat", True)),
            repeat_count=max(2, min(20, int(data.get("repeat_count", 3)))),
            repeat_window=max(5, min(600, int(data.get("repeat_window", 60)))),
            repeat_cooldown=max(0, min(600, int(data.get("repeat_cooldown", 120)))),
            repeat_distinct_users=bool(data.get("repeat_distinct_users", True)),
            greeting_enabled=bool(data.get("greeting_enabled", False)),
            greeting_text=str(data.get("greeting_text", "سلام خسته نباشید")),
            greeted_hashes=[str(h) for h in (data.get("greeted_session_hashes") or []) if h][-50:],
            timer_hours=max(0, min(23, int(data.get("timer_hours", 1)))),
            timer_mins=max(0, min(59, int(data.get("timer_mins", 0)))),
            timer_secs=max(0, min(59, int(data.get("timer_secs", 0)))),
        )

    def to_config_dict(self) -> Dict[str, Any]:
        return {
            "id": self.account_id,
            "label": self.label,
            "color": self.color,
            "url": self.url.strip(),
            "session_override": self.session_override.strip(),
            "auto_repeat": self.auto_repeat,
            "repeat_count": int(self.repeat_count),
            "repeat_window": int(self.repeat_window),
            "repeat_cooldown": int(self.repeat_cooldown),
            "repeat_distinct_users": self.repeat_distinct_users,
            "greeting_enabled": self.greeting_enabled,
            "greeting_text": self.greeting_text.strip(),
            "greeted_session_hashes": self.greeted_hashes[-50:],
            "timer_hours": int(self.timer_hours),
            "timer_mins": int(self.timer_mins),
            "timer_secs": int(self.timer_secs),
        }

    def is_thread_running(self) -> bool:
        return self.thread is not None and self.thread.isRunning()


def load_settings() -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "accounts_version": 2,
        "settings_schema_v": 4,
        "interface": "__auto__",
        "history_count": 200,
        "desktop_notify": True,
        "sound_alert": True,
        "always_on_top": False,
        "auto_reconnect": True,
        "save_log": False,
        "log_path": str(DEFAULT_LOG_PATH),
        "auto_scroll": True,
        "theme": "dark",
        "accent_theme": "yellow",
        "show_debug_log": False,
        "mute_my_notify": True,
        "font_size": 10,
        "debug_protocol": False,
        "receive_screen_share": True,
        "voice_enabled": True,
        "voice_muted": False,
        "voice_volume": 100,
        "voice_active_account_only": True,
        "active_account_id": "acc_1",
        "accounts": [make_default_account_dict("acc_1", "اکانت ۱", ACCOUNT_COLORS[0])],
    }
    saved: Dict[str, Any] = {}
    if SETTINGS_PATH.exists():
        try:
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                saved = raw
                defaults.update(raw)
                # Upgrade legacy v0.1.1 default history_count (5) to 200 so old chats show up automatically
                prev_schema = int(saved.get("settings_schema_v", 1))
                if prev_schema < 3 and int(saved.get("history_count", 5)) == 5:
                    defaults["history_count"] = 200
                defaults["settings_schema_v"] = 4
        except Exception:
            pass

    prev_schema_ver = int(saved.get("settings_schema_v", 1)) if saved else 4
    raw_accounts = saved.get("accounts")
    if isinstance(raw_accounts, list) and len(raw_accounts) > 0:
        norm_accounts: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(raw_accounts):
            if not isinstance(item, dict):
                continue
            aid = str(item.get("id") or f"acc_{idx + 1}")
            if aid in seen_ids:
                aid = f"acc_{uuid.uuid4().hex[:6]}"
            seen_ids.add(aid)
            base = make_default_account_dict(
                aid,
                str(item.get("label") or f"اکانت {idx + 1}"),
                str(item.get("color") or ACCOUNT_COLORS[idx % len(ACCOUNT_COLORS)]),
            )
            base.update(item)
            # Auto-repair accounts corrupted by the earlier startup-wipe bug (min spinbox values 2/5/0 + auto_repeat=False)
            if (
                prev_schema_ver < 4
                and base.get("auto_repeat") is False
                and int(base.get("repeat_count", 3)) == 2
                and int(base.get("repeat_window", 60)) == 5
                and int(base.get("repeat_cooldown", 120)) == 0
            ):
                base["auto_repeat"] = True
                base["repeat_count"] = 3
                base["repeat_window"] = 60
                base["repeat_cooldown"] = 120
                base["repeat_distinct_users"] = True
                if not str(base.get("greeting_text") or "").strip():
                    base["greeting_text"] = "سلام خسته نباشید"
            base["id"] = aid
            norm_accounts.append(base)
        defaults["accounts"] = norm_accounts or [make_default_account_dict("acc_1", "اکانت ۱", ACCOUNT_COLORS[0])]
    else:
        # Seamless migration from legacy single-account settings.json
        migrated_label = str(saved.get("auto_cached_student_name") or "").strip() or "اکانت ۱"
        acc1 = make_default_account_dict("acc_1", migrated_label, ACCOUNT_COLORS[0])
        for k in _LEGACY_ACCOUNT_KEYS:
            if k in saved:
                acc1[k] = saved[k]
        defaults["accounts"] = [acc1]
        defaults["active_account_id"] = "acc_1"

    valid_ids = {a["id"] for a in defaults["accounts"]}
    if defaults.get("active_account_id") not in valid_ids:
        defaults["active_account_id"] = defaults["accounts"][0]["id"]
    defaults["accounts_version"] = 2
    return defaults


def save_settings(data: Dict[str, Any]) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def make_setting_row(title: str, subtitle: str, control: QWidget) -> QWidget:
    row = QWidget()
    row.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 4, 0, 4)
    lay.setSpacing(12)
    col = QVBoxLayout()
    col.setSpacing(2)
    tl = QLabel(title)
    tl.setProperty("class", "SettingTitle")
    col.addWidget(tl)
    if subtitle:
        sl = QLabel(subtitle)
        sl.setProperty("class", "SettingDesc")
        sl.setWordWrap(True)
        col.addWidget(sl)
    lay.addLayout(col, 1)
    lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


class AdapterRefreshWorker(QThread):
    """Non-blocking background worker to enumerate active network adapters."""

    loaded = Signal(list, str)  # (adapters, error_msg)

    def __init__(self, force_refresh: bool = False) -> None:
        super().__init__()
        self._force_refresh = bool(force_refresh)

    def run(self) -> None:
        try:
            adapters = list_active_interfaces(force_refresh=self._force_refresh)
            self.loaded.emit(adapters, "")
        except Exception as exc:
            self.loaded.emit([], str(exc))


# ---------------------------------------------------------------------- Worker (Strictly Account-Scoped)
class WatcherWorker(QObject):
    event_received = Signal(str, str, str, dict)  # account_id, run_id, event_type, payload
    finished = Signal(str, str)                   # account_id, run_id

    def __init__(
        self,
        account_id: str,
        run_id: str,
        raw_url: str,
        session_override: str,
        interface_choice: str,
        history_count: int,
        beep: bool,
        log_path: Optional[Path],
        auto_reconnect: bool,
        debug: bool,
        auto_repeat: bool = True,
        repeat_count: int = 3,
        repeat_window: float = 60.0,
        repeat_cooldown: float = 120.0,
        repeat_distinct_users: bool = True,
        greeting_enabled: bool = False,
        greeting_text: str = "",
        greeting_already_sent: bool = False,
        receive_screen_share: bool = True,
        receive_voice: bool = True,
        on_audio_pcm: Optional[Any] = None,
    ) -> None:
        super().__init__()
        self.account_id = account_id
        self.run_id = run_id
        self.raw_url = raw_url
        self.session_override = session_override
        self.interface_choice = interface_choice
        self.history_count = history_count
        self.beep = beep
        self.log_path = log_path
        self.auto_reconnect = auto_reconnect
        self.debug = debug
        self.auto_repeat = auto_repeat
        self.repeat_count = repeat_count
        self.repeat_window = repeat_window
        self.repeat_cooldown = repeat_cooldown
        self.repeat_distinct_users = repeat_distinct_users
        self.greeting_enabled = greeting_enabled
        self.greeting_text = greeting_text
        self.greeting_already_sent = greeting_already_sent
        self.receive_screen_share = bool(receive_screen_share)
        self.receive_voice = bool(receive_voice)
        self.on_audio_pcm = on_audio_pcm
        self._watcher: Optional[AdobeConnectChatWatcher] = None
        self._stop_requested = False

    def request_stop(self) -> None:
        self._stop_requested = True
        if self._watcher is not None:
            self._watcher.stop()

    def set_beep(self, enabled: bool) -> None:
        self.beep = enabled
        if self._watcher is not None:
            self._watcher.beep = enabled

    def set_log_path(self, path: Optional[Path]) -> None:
        self.log_path = path
        if self._watcher is not None:
            self._watcher.log_path = path

    def set_auto_repeat(self, enabled: bool, threshold: int, window_seconds: float, cooldown_seconds: float, distinct_users: bool) -> None:
        self.auto_repeat = enabled
        self.repeat_count = threshold
        self.repeat_window = window_seconds
        self.repeat_cooldown = cooldown_seconds
        self.repeat_distinct_users = distinct_users
        if self._watcher is not None:
            self._watcher.configure_auto_repeat(enabled, threshold, window_seconds, cooldown_seconds, distinct_users)

    def set_greeting(self, enabled: bool, text: str) -> None:
        self.greeting_enabled = enabled
        self.greeting_text = text
        if self._watcher is not None:
            self._watcher.configure_greeting(enabled, text)

    def send_manual(self, text: str) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.send_manual_message(text)

    def set_receive_screen_share(self, enabled: bool) -> None:
        self.receive_screen_share = bool(enabled)
        if self._watcher is not None:
            self._watcher.set_receive_screen_share(self.receive_screen_share)

    def set_receive_voice(self, enabled: bool) -> None:
        self.receive_voice = bool(enabled)
        if self._watcher is not None:
            self._watcher.set_receive_voice(self.receive_voice)

    def request_pdf_page(self, ct_id: str, page_1based: int) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.request_pdf_page(ct_id, page_1based)

    def refresh_shared_content(self) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.refresh_shared_content()

    def set_hand_raised(self, raised: bool) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.set_hand_raised(raised)

    def connect_my_mic(self) -> Optional[str]:
        if self._watcher is None:
            return "ابتدا باید به کلاس متصل باشید."
        return self._watcher.connect_my_mic()

    def set_my_mic_muted(self, muted: bool) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.set_my_mic_muted(muted)

    def disconnect_my_mic(self) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.disconnect_my_mic()

    def send_mic_audio_flv_payload(self, flv_payload: bytes, rms: float = 0.0) -> bool:
        if self._watcher is None:
            return False
        return self._watcher.send_mic_audio_flv_payload(flv_payload, rms)

    def _on_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        self.event_received.emit(self.account_id, self.run_id, event_type, payload)

    def _on_audio_pcm(self, speaker_key: str, speaker_name: str, pcm_bytes: bytes, rms: float) -> None:
        if self._stop_requested or self.on_audio_pcm is None:
            return
        try:
            self.on_audio_pcm(self.account_id, speaker_key, speaker_name, pcm_bytes, rms)
        except Exception:
            pass

    def run(self) -> None:
        try:
            host, path, session = parse_room_url(self.raw_url, override_session=self.session_override or None)
        except Exception as exc:
            self.event_received.emit(self.account_id, self.run_id, "log", {"level": "error", "text": f"لینک نامعتبر: {exc}"})
            self.event_received.emit(self.account_id, self.run_id, "status", {"state": "error", "text": str(exc)})
            self.finished.emit(self.account_id, self.run_id)
            return

        try:
            if self.interface_choice == "__none__":
                net = DirectNetworkConfig(enabled=False)
                self.event_received.emit(self.account_id, self.run_id, "bypass_info", {"enabled": False, "alias": "پیش‌فرض", "ip": "سیستم"})
            elif self.interface_choice == "__auto__":
                net = detect_physical_interface()
                self.event_received.emit(self.account_id, self.run_id, "bypass_info", {"enabled": True, "alias": net.alias, "ip": net.source_ip})
                self.event_received.emit(self.account_id, self.run_id, "log", {"level": "info", "text": f"بایپس فعال: {net.alias} ({net.source_ip})"})
            else:
                net = detect_physical_interface(preferred_name=self.interface_choice)
                self.event_received.emit(self.account_id, self.run_id, "bypass_info", {"enabled": True, "alias": net.alias, "ip": net.source_ip})
                self.event_received.emit(self.account_id, self.run_id, "log", {"level": "info", "text": f"بایپس دستی: {net.alias} ({net.source_ip})"})
        except Exception as exc:
            self.event_received.emit(self.account_id, self.run_id, "log", {"level": "error", "text": f"خطای شبکه: {exc}"})
            self.event_received.emit(self.account_id, self.run_id, "status", {"state": "error", "text": f"خطای شبکه: {exc}"})
            self.finished.emit(self.account_id, self.run_id)
            return

        if self._stop_requested:
            self.finished.emit(self.account_id, self.run_id)
            return

        self._watcher = AdobeConnectChatWatcher(
            net=net,
            host=host,
            path=path,
            session=session,
            history_count=self.history_count,
            beep=self.beep,
            log_path=self.log_path,
            rtl_fix=False,
            debug=self.debug,
            auto_reconnect=self.auto_reconnect,
            on_event=self._on_event,
            auto_repeat=self.auto_repeat,
            repeat_count=self.repeat_count,
            repeat_window=self.repeat_window,
            repeat_cooldown=self.repeat_cooldown,
            repeat_distinct_users=self.repeat_distinct_users,
            greeting_enabled=self.greeting_enabled,
            greeting_text=self.greeting_text,
            greeting_already_sent=self.greeting_already_sent,
            receive_shared_media=True,
            receive_screen_share=self.receive_screen_share,
            receive_voice=self.receive_voice,
            on_audio_pcm=self._on_audio_pcm,
        )
        try:
            self._watcher.run_forever()
        except Exception as exc:
            self.event_received.emit(self.account_id, self.run_id, "log", {"level": "error", "text": f"خطای نشست: {exc}"})
            self.event_received.emit(self.account_id, self.run_id, "status", {"state": "error", "text": str(exc)})
        finally:
            self.finished.emit(self.account_id, self.run_id)


# ---------------------------------------------------------------------- Main Window
class ChatWatcherWindow(QMainWindow):
    _gemini_tool_dispatch = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.settings = load_settings()
        self.theme_name = self.settings.get("theme", "dark")
        if self.theme_name not in THEMES:
            self.theme_name = "dark"
        self.accent_name = self.settings.get("accent_theme", "yellow")
        if self.accent_name not in ACCENT_OVERRIDES:
            self.accent_name = "yellow"
        raw_style = str(self.settings.get("ui_style", "") or "").strip().lower()
        self.ui_style_chosen: bool = bool(self.settings.get("ui_style_chosen", False))
        if raw_style in ("minimal", "modern"):
            self.ui_style: str = raw_style
        else:
            self.ui_style = "minimal"
        self._settings_cat: str = "bot"

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_app_icon(self._t()["accent"]))
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(1120, 680)
        self.setMinimumSize(900, 560)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # Window drag / resize state
        self._drag_pos: Optional[QPoint] = None
        self._resize_edge: str = ""
        self._resize_start_pos: Optional[QPoint] = None
        self._resize_start_geo = None

        # Multi-account runtime registry (each account has 100% isolated messages, worker, thread, bot, timer)
        self.chat_history = ChatHistoryStore(CHAT_HISTORY_PATH)
        self._accounts: Dict[str, AccountRuntime] = {}
        self._account_order: List[str] = []
        for idx, raw_acc in enumerate(self.settings.get("accounts") or []):
            if isinstance(raw_acc, dict):
                rt = AccountRuntime.from_dict(raw_acc, fallback_idx=idx)
                rt.messages = self.chat_history.get_recent_messages_for_startup(rt.account_id)
                self._accounts[rt.account_id] = rt
                self._account_order.append(rt.account_id)
        if not self._accounts:
            rt = AccountRuntime(account_id="acc_1", label="اکانت ۱", color=ACCOUNT_COLORS[0])
            rt.messages = self.chat_history.get_recent_messages_for_startup(rt.account_id)
            self._accounts[rt.account_id] = rt
            self._account_order.append(rt.account_id)

        saved_active = str(self.settings.get("active_account_id") or "")
        self.active_account_id: str = saved_active if saved_active in self._accounts else self._account_order[0]

        self.active_filter: int = -1
        self._syncing: bool = False
        self._ui_ready: bool = False
        self._force_quit = False
        self._chat_pinned_to_bottom: bool = True
        self._chat_scroll_pending: bool = False
        self._connect_timer = QTimer(self)
        self._connect_timer.setInterval(1000)
        self._connect_timer.timeout.connect(self._on_connect_timer_tick)
        self._gemini_drawer_open: bool = False
        self._gemini_tab_location: str = "page"
        self._last_non_gemini_page: int = 0
        self._gemini_live_state: str = "disconnected"
        self._adapter_worker: Optional[AdapterRefreshWorker] = None
        self._retiring_adapter_workers: List[QThread] = []
        self._gemini_tool_dispatch.connect(self._on_gemini_tool_dispatch, Qt.ConnectionType.QueuedConnection)

        # Multi-speaker live VoIP audio mixer (24 kHz Mono Int16 via QtMultimedia)
        self.audio_mixer = LiveClassAudioMixer(self) if LiveClassAudioMixer is not None else None
        if self.audio_mixer is not None:
            self.audio_mixer.set_muted(bool(self.settings.get("voice_muted", False)))
            self.audio_mixer.set_volume(max(0, min(150, int(self.settings.get("voice_volume", 100)))) / 100.0)
            self.audio_mixer.set_active_account(self.active_account_id)
            self.audio_mixer.set_active_account_only(bool(self.settings.get("voice_active_account_only", True)))
            self.audio_mixer.speakers_changed.connect(self._on_mixer_speakers_changed)

        # Outbound live VoIP microphone capturer & Nellymoser encoder (22050 Hz Mono)
        self.mic_publisher = LiveClassMicPublisher(self) if LiveClassMicPublisher is not None else None
        if self.mic_publisher is not None:
            self.mic_publisher.encoded_packet.connect(self._on_mic_encoded_packet)
            self.mic_publisher.level_changed.connect(self._on_mic_level_changed)
            self.mic_publisher.error_occurred.connect(self._on_mic_capture_error)

        self._build_ui()
        self._toast = FloatingToastBanner(self, self._t)
        self._build_tray()
        self._load_values_to_ui()
        self._refresh_adapters(force_refresh=False)
        self._setup_shortcuts()
        self._apply_theme(self.theme_name)
        self._apply_always_on_top(bool(self.settings.get("always_on_top", False)))
        self._sync_active_account_chrome()
        if hasattr(self, "quizzes_tab"):
            self.quizzes_tab.set_active_account(self._cur_acc.account_id, self._cur_acc.label)

        # Open on Live Chat if URL or saved old chats exist; otherwise Connection page
        self._switch_page(0 if (self.url_edit.text().strip() or self._cur_acc.messages) else 1)
        self._apply_ui_style_layout()
        self._ui_ready = True

    def show_toast(self, message: str, kind: str = "success", duration_ms: int = 2300) -> None:
        """Show a sleek confirmation toast for interactive user actions."""
        if not getattr(self, "_ui_ready", False) or self._syncing:
            return
        if hasattr(self, "_toast") and self._toast is not None:
            self._toast.show_message(message, kind=kind, duration_ms=duration_ms)

    @property
    def _cur_acc(self) -> AccountRuntime:
        acc = self._accounts.get(self.active_account_id)
        if acc is None:
            self.active_account_id = self._account_order[0]
            acc = self._accounts[self.active_account_id]
        return acc

    @property
    def messages(self) -> List[Dict[str, Any]]:
        return self._cur_acc.messages

    @property
    def is_connected(self) -> bool:
        return self._cur_acc.is_connected

    @property
    def is_connecting(self) -> bool:
        return self._cur_acc.is_connecting

    @property
    def current_state(self) -> str:
        return self._cur_acc.current_state

    @property
    def online_users_count(self) -> int:
        return self._cur_acc.online_users_count

    @property
    def found_pods(self) -> List[str]:
        return self._cur_acc.found_pods

    @property
    def unread_count(self) -> int:
        return sum(a.unread_count for a in self._accounts.values())

    def _any_account_connected(self) -> bool:
        return any(a.is_connected for a in self._accounts.values())

    def _any_account_running(self) -> bool:
        return any(a.is_thread_running() for a in self._accounts.values())

    def _is_account_chat_active(self, account_id: str) -> bool:
        acc = self._accounts.get(account_id)
        if acc is None:
            return False
        return acc.is_connected or acc.is_connecting or acc.is_thread_running()

    def _get_account_live_info(self, account_id: str) -> Dict[str, Any]:
        acc = self._accounts.get(account_id)
        if acc is None:
            return {}
        return {
            "account_id": acc.account_id,
            "label": acc.label,
            "color": acc.color,
            "is_connected": acc.is_connected,
            "is_connecting": acc.is_connecting,
            "current_state": acc.current_state,
            "room_title": acc.room_title,
            "messages_count": len(acc.messages),
            "unread_count": acc.unread_count,
            "online_users": acc.online_users_count,
            "timer_active": acc.connect_deadline is not None,
        }

    def _apply_window_blur(self) -> None:
        if sys.platform == "win32" and self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            enable_windows_blur(
                int(self.winId()),
                is_dark=(self.theme_name == "dark"),
                blur_behind=(self.ui_style != "minimal"),
            )

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_window_blur()

    def _open_developer_site(self) -> None:
        QDesktopServices.openUrl(QUrl(SITE_URL))

    def maybe_show_first_launch_style_picker(self) -> None:
        """Ask new Windows users to pick Minimalism vs Modern on first launch, then remember it."""
        if self.ui_style_chosen:
            return
        t = self._t()
        dlg = StyleChooserDialog(
            initial_style=self.ui_style,
            accent_hex=str(t.get("accent_soft") or "#F5C542"),
            parent=self,
        )
        dlg.exec()
        chosen = dlg.selected_style if dlg.selected_style in ("minimal", "modern") else "minimal"
        self.ui_style_chosen = True
        self._set_ui_style(chosen, persist=True, show_feedback=True)

    def _t(self) -> Dict[str, Any]:
        resolved = dict(THEMES[self.theme_name])
        resolved.update(ACCENT_OVERRIDES[self.accent_name][self.theme_name])
        if self.ui_style == "minimal":
            resolved.update(THEMES_MINIMAL[self.theme_name])
            if self.accent_name == "yellow" and self.theme_name == "dark":
                resolved["accent"] = "#F5C542"
                resolved["accent_soft"] = "#F5C542"
                resolved["nav_active_a"] = "#F5C542"
                resolved["nav_active_b"] = "#EAB308"
                resolved["toggle_on"] = "#F5C542"
        else:
            resolved["minimal"] = False
        return resolved

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        self.shell = GlassShell(self._t, self.isMaximized)
        self.setCentralWidget(self.shell)

        shell_root = QVBoxLayout(self.shell)
        shell_root.setContentsMargins(0, 0, 0, 0)
        shell_root.setSpacing(0)

        # ---- Top Minimal Frameless Titlebar (standard Windows controls on top-right) ----
        self.titlebar = QFrame()
        self.titlebar.setFixedHeight(32)
        self.titlebar.setObjectName("TitleBar")
        self.titlebar.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        tb_lay = QHBoxLayout(self.titlebar)
        tb_lay.setContentsMargins(12, 4, 12, 0)
        tb_lay.setSpacing(2)

        tb_lay.addStretch(1)
        self.btn_min = QPushButton()
        self.btn_max = QPushButton()
        self.btn_close = QPushButton()
        for b, slot, tip, obj in (
            (self.btn_min, self.showMinimized, "کوچک کردن", "WinBtn"),
            (self.btn_max, self._toggle_maximize, "بزرگ‌نمایی", "WinBtn"),
            (self.btn_close, self.close, "بستن", "WinCloseBtn"),
        ):
            b.setObjectName(obj)
            b.setFixedSize(28, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            tb_lay.addWidget(b)
        shell_root.addWidget(self.titlebar)

        # ---- Main 3-Column RTL Body (Right Sidebar | Center Workspace | Left Smart Drawer) ----
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        body.addWidget(self._build_right_sidebar())
        body.addWidget(self._build_center_workspace(), 1)
        self._smart_drawer = self._build_left_drawer()
        self._gemini_drawer = self._build_gemini_drawer()
        self._gemini_drawer.setVisible(False)
        body.addWidget(self._smart_drawer)
        body.addWidget(self._gemini_drawer)

        shell_root.addLayout(body, 1)

    def _build_right_sidebar(self) -> QWidget:
        sidebar = ColumnPane(self._t, border_side="left")
        sidebar.setFixedWidth(220)
        self._right_sidebar = sidebar
        lay = QVBoxLayout(sidebar)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(6)

        # Brand Header ("ما که حاضریم" + custom brand logo — pinned at top)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        self.brand_icon_lbl = QLabel()
        self.brand_icon_lbl.setFixedSize(34, 34)
        self.brand_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_lbl = QLabel(APP_NAME)
        brand_lbl.setObjectName("BrandTitle")
        brand.addWidget(self.brand_icon_lbl)
        brand.addWidget(brand_lbl, 1)
        lay.addLayout(brand)
        lay.addSpacing(2)

        # Scrollable middle section so sidebar never clips vertically on short/non-fullscreen windows
        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sb_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sb_scroll.viewport().setAutoFillBackground(False)

        sb_inner = QWidget()
        sb_inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sb_lay = QVBoxLayout(sb_inner)
        sb_lay.setContentsMargins(0, 2, 0, 2)
        sb_lay.setSpacing(5)

        # Compact Multi-Account Switcher Card (Modern mode) + Sleek 1-row Dropdown Pill (Minimal mode)
        self._sb_min_acc_btn = QPushButton("● اکانت ۱  ▾")
        self._sb_min_acc_btn.setObjectName("GlassBtn")
        self._sb_min_acc_btn.setFixedHeight(34)
        self._sb_min_acc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sb_min_acc_btn.setToolTip("جابه‌جایی، افزودن یا مدیریت اکانت‌ها")
        self._sb_min_acc_btn.clicked.connect(self._show_header_account_menu)
        sb_lay.addWidget(self._sb_min_acc_btn)

        acc_card = GlassCard(self._t, radius=13)
        self._sb_acc_card = acc_card
        ac_lay = QVBoxLayout(acc_card)
        ac_lay.setContentsMargins(9, 8, 9, 8)
        ac_lay.setSpacing(6)

        ac_hdr = QHBoxLayout()
        ac_hdr.setSpacing(4)
        self.sb_accounts_title = QLabel("اکانت‌ها")
        self.sb_accounts_title.setObjectName("FieldLabel")
        self.sb_accounts_live_lbl = QLabel("")
        self.sb_accounts_live_lbl.setObjectName("MiniMeta")

        self.sb_manage_acc_btn = QPushButton()
        self.sb_manage_acc_btn.setObjectName("GhostIconBtn")
        self.sb_manage_acc_btn.setFixedSize(22, 22)
        self.sb_manage_acc_btn.setToolTip("مدیریت همزمان همه اکانت‌ها")
        self.sb_manage_acc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sb_manage_acc_btn.clicked.connect(self._open_all_accounts_manager)

        self.sb_add_acc_btn = QPushButton("+")
        self.sb_add_acc_btn.setObjectName("MiniIconBtn")
        self.sb_add_acc_btn.setFixedSize(22, 22)
        self.sb_add_acc_btn.setToolTip("افزودن اکانت جدید برای مدیریت همزمان")
        self.sb_add_acc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sb_add_acc_btn.clicked.connect(self._add_account_dialog)

        ac_hdr.addWidget(self.sb_accounts_title)
        ac_hdr.addWidget(self.sb_accounts_live_lbl, 1)
        ac_hdr.addWidget(self.sb_manage_acc_btn)
        ac_hdr.addWidget(self.sb_add_acc_btn)
        ac_lay.addLayout(ac_hdr)

        self._sb_acc_scroll = QScrollArea()
        self._sb_acc_scroll.setWidgetResizable(True)
        self._sb_acc_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._sb_acc_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._sb_acc_scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._sb_acc_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._sb_acc_scroll.viewport().setAutoFillBackground(False)
        self._sb_acc_scroll.setMaximumHeight(96)

        self._sb_acc_inner = QWidget()
        self._sb_acc_inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._sb_acc_lay = QVBoxLayout(self._sb_acc_inner)
        self._sb_acc_lay.setContentsMargins(0, 0, 0, 0)
        self._sb_acc_lay.setSpacing(4)
        self._sb_acc_scroll.setWidget(self._sb_acc_inner)
        ac_lay.addWidget(self._sb_acc_scroll)
        sb_lay.addWidget(acc_card)
        sb_lay.addSpacing(3)

        # Nav Pills (internal RTL QHBoxLayout guarantees pixel-accurate right alignment under Fusion)
        # Visual sidebar order places "تصاویر کلاس" (page 7) directly under "چت زنده" (page 0)
        # while preserving all existing QStackedWidget page indices (0..6).
        self.nav_buttons: List[QPushButton] = []
        self._nav_icon_labels: List[QLabel] = []
        self._nav_text_labels: List[QLabel] = []
        self._nav_page_ids: List[int] = [0, 7, 1, 2, 3, 4, 5, 6]
        self._nav_icon_names = ["chat_solid", "image", "clock", "automation", "quiz", "report", "gemini", "gear"]
        self._nav_share_badge: Optional[QLabel] = None
        nav_specs = (
            (0, "چت زنده"),
            (7, "تصاویر کلاس"),
            (1, "اتصال و تایمر"),
            (2, "اتوماسیون"),
            (3, "آزمون‌ها"),
            (4, "گزارشات ربات"),
            (5, "Gemini Live"),
            (6, "ربات و تنظیمات"),
        )
        for page_id, label in nav_specs:
            btn = QPushButton()
            btn.setObjectName("NavBtn")
            btn.setCheckable(True)
            btn.setMinimumHeight(33)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

            bl = QHBoxLayout(btn)
            bl.setContentsMargins(12, 0, 12, 0)
            bl.setSpacing(10)

            ico_lbl = QLabel()
            ico_lbl.setFixedSize(18, 18)
            ico_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ico_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

            txt_lbl = QLabel(label)
            txt_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            txt_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

            bl.addWidget(ico_lbl)
            bl.addWidget(txt_lbl)
            bl.addStretch(1)

            if page_id == 7:
                badge = QLabel("")
                badge.setFixedHeight(17)
                badge.setMinimumWidth(17)
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                badge.setVisible(False)
                bl.addWidget(badge)
                self._nav_share_badge = badge

            btn.clicked.connect(lambda _=False, pid=page_id: self._switch_page(pid))
            self.nav_buttons.append(btn)
            self._nav_icon_labels.append(ico_lbl)
            self._nav_text_labels.append(txt_lbl)
            sb_lay.addWidget(btn)

        sb_lay.addStretch(1)

        # Network Status Glass Card (Modern) + Compact 1-line Status Pill (Minimal)
        self._sb_min_net_pill = QLabel("● Wi-Fi • مستقیم")
        self._sb_min_net_pill.setObjectName("IpChip")
        self._sb_min_net_pill.setFixedHeight(28)
        self._sb_min_net_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_lay.addWidget(self._sb_min_net_pill)

        net_card = GlassCard(self._t, radius=14)
        self._sb_net_card = net_card
        nl = QVBoxLayout(net_card)
        nl.setContentsMargins(12, 10, 12, 10)
        nl.setSpacing(5)

        top_net = QHBoxLayout()
        top_net.setSpacing(6)
        self.net_check_lbl = QLabel()
        self.net_check_lbl.setFixedSize(16, 16)
        self.net_title_lbl = QLabel("Wi-Fi • مستقیم")
        self.net_title_lbl.setObjectName("NetTitle")
        top_net.addWidget(self.net_check_lbl)
        top_net.addWidget(self.net_title_lbl, 1)
        nl.addLayout(top_net)

        self.net_ip_lbl = QLabel("آماده اتصال")
        self.net_ip_lbl.setObjectName("IpChip")
        self.net_ip_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.net_ip_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nl.addWidget(self.net_ip_lbl)

        mini_stats = QHBoxLayout()
        mini_stats.setSpacing(8)
        self.sb_msg_icon = QLabel()
        self.sb_msg_lbl = QLabel("0 پیام")
        self.sb_msg_lbl.setObjectName("MiniMeta")
        self.sb_usr_icon = QLabel()
        self.sb_usr_lbl = QLabel("0 کاربر")
        self.sb_usr_lbl.setObjectName("MiniMeta")
        mini_stats.addWidget(self.sb_msg_icon)
        mini_stats.addWidget(self.sb_msg_lbl)
        mini_stats.addStretch(1)
        mini_stats.addWidget(self.sb_usr_icon)
        mini_stats.addWidget(self.sb_usr_lbl)
        nl.addLayout(mini_stats)

        sb_lay.addWidget(net_card)
        sb_scroll.setWidget(sb_inner)
        lay.addWidget(sb_scroll, 1)

        # Full-width primary Connect / Disconnect action (pinned at bottom)
        self.connect_btn = QPushButton(" اتصال به کلاس")
        self.connect_btn.setObjectName("PowerBtn")
        self.connect_btn.setMinimumHeight(36)
        self.connect_btn.setIconSize(QSize(16, 16))
        self.connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_btn.clicked.connect(self._toggle_connection)
        lay.addWidget(self.connect_btn)

        # Bottom utility row: Theme Capsule + Hide button
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        # Theme capsule (sun | moon)
        theme_cap = QFrame()
        theme_cap.setObjectName("ThemeCapsule")
        tc_lay = QHBoxLayout(theme_cap)
        tc_lay.setContentsMargins(3, 3, 3, 3)
        tc_lay.setSpacing(2)
        self.sun_btn = QPushButton()
        self.sun_btn.setObjectName("CapsuleBtn")
        self.sun_btn.setFixedSize(28, 26)
        self.sun_btn.setCheckable(True)
        self.sun_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sun_btn.setToolTip("تم روشن")
        self.sun_btn.clicked.connect(lambda: self._set_theme("light"))

        self.moon_btn = QPushButton()
        self.moon_btn.setObjectName("CapsuleBtn")
        self.moon_btn.setFixedSize(28, 26)
        self.moon_btn.setCheckable(True)
        self.moon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.moon_btn.setToolTip("تم تیره")
        self.moon_btn.clicked.connect(lambda: self._set_theme("dark"))

        tc_lay.addWidget(self.sun_btn)
        tc_lay.addWidget(self.moon_btn)
        bottom_row.addWidget(theme_cap)

        self.tray_btn = QPushButton(" مخفی کردن")
        self.tray_btn.setObjectName("MiniIconBtn")
        self.tray_btn.setFixedHeight(32)
        self.tray_btn.setToolTip("مخفی کردن پنجره در کنار ساعت ویندوز")
        self.tray_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tray_btn.clicked.connect(self._minimize_to_tray)
        bottom_row.addWidget(self.tray_btn, 1)

        lay.addLayout(bottom_row)

        # Subtle clickable developer website link (visible across all Windows pages)
        self.sb_site_btn = QPushButton(SITE_DISPLAY)
        self.sb_site_btn.setObjectName("SiteLinkBtn")
        self.sb_site_btn.setFixedHeight(22)
        self.sb_site_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sb_site_btn.setToolTip(f"وب‌سایت توسعه‌دهنده — {SITE_URL}")
        self.sb_site_btn.clicked.connect(self._open_developer_site)
        lay.addWidget(self.sb_site_btn, 0, Qt.AlignmentFlag.AlignCenter)
        return sidebar

    def _build_center_workspace(self) -> QWidget:
        center = QWidget()
        center.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(center)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ---- Center Header ----
        self.center_header = QFrame()
        self.center_header.setObjectName("HeaderStrip")
        self.center_header.setFixedHeight(56)
        hl = QHBoxLayout(self.center_header)
        hl.setContentsMargins(18, 0, 18, 0)
        hl.setSpacing(10)

        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("StatusDot")
        hl.addWidget(self.status_dot)

        self.header_account_pill = QPushButton("● اکانت ۱")
        self.header_account_pill.setObjectName("GlassBtn")
        self.header_account_pill.setFixedHeight(25)
        self.header_account_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_account_pill.setToolTip("اکانت فعال فعلی — کلیک برای جابه‌جایی یا مدیریت اکانت‌ها")
        self.header_account_pill.clicked.connect(self._show_header_account_menu)
        hl.addWidget(self.header_account_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(0)
        self.title_lbl = QLabel("چت زنده")
        self.title_lbl.setObjectName("HeaderTitle")
        self.title_lbl.setMinimumWidth(0)
        self.header_sub_lbl = QLabel("")
        self.header_sub_lbl.setObjectName("MiniMeta")
        self.header_sub_lbl.setVisible(False)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.header_sub_lbl)
        hl.addLayout(title_col)

        self.state_pill = QLabel("قطع")
        self.state_pill.setObjectName("StatePill")
        self.state_pill.setFixedHeight(24)
        self.state_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(self.state_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        hl.addStretch(1)

        # Top-of-window Quick Design Style Switcher ("مینیمالیسم" | "مدرن")
        self.style_capsule = QFrame()
        self.style_capsule.setObjectName("ThemeCapsule")
        self.style_capsule.setFixedHeight(28)
        sc_lay = QHBoxLayout(self.style_capsule)
        sc_lay.setContentsMargins(2, 2, 2, 2)
        sc_lay.setSpacing(2)
        self.top_style_minimal_btn = QPushButton("مینیمالیسم")
        self.top_style_minimal_btn.setObjectName("StyleSegBtn")
        self.top_style_minimal_btn.setCheckable(True)
        self.top_style_minimal_btn.setFixedHeight(22)
        self.top_style_minimal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.top_style_minimal_btn.setToolTip("نمای خلوت و تمام‌عرض (مینیمالیسم)")
        self.top_style_minimal_btn.clicked.connect(lambda: self._set_ui_style("minimal"))

        self.top_style_modern_btn = QPushButton("مدرن")
        self.top_style_modern_btn.setObjectName("StyleSegBtn")
        self.top_style_modern_btn.setCheckable(True)
        self.top_style_modern_btn.setFixedHeight(22)
        self.top_style_modern_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.top_style_modern_btn.setToolTip("نمای کلاسیک شیشه‌ای با پنل کناری (مدرن)")
        self.top_style_modern_btn.clicked.connect(lambda: self._set_ui_style("modern"))
        sc_lay.addWidget(self.top_style_minimal_btn)
        sc_lay.addWidget(self.top_style_modern_btn)
        hl.addWidget(self.style_capsule, 0, Qt.AlignmentFlag.AlignVCenter)

        self.header_timer_pill = QPushButton("01:00:00")
        self.header_timer_pill.setObjectName("TimerPill")
        self.header_timer_pill.setFixedHeight(26)
        self.header_timer_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_timer_pill.setToolTip("مشاهده یا لغو تایمر اتصال خودکار")
        self.header_timer_pill.clicked.connect(lambda: self._switch_page(1))
        self.header_timer_pill.setVisible(False)
        hl.addWidget(self.header_timer_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        # Compact Live Class Voice Control Pill + Audio Settings Popover
        voice_group = QHBoxLayout()
        voice_group.setContentsMargins(0, 0, 0, 0)
        voice_group.setSpacing(3)

        self.header_voice_btn = QPushButton(" صدای کلاس")
        self.header_voice_btn.setObjectName("GeminiHeaderBtn")
        self.header_voice_btn.setFixedHeight(28)
        self.header_voice_btn.setIconSize(QSize(14, 14))
        self.header_voice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_voice_btn.setToolTip("کلیک برای بی‌صدا/پخش صدای جلسه (Ctrl+Shift+M) • راست‌کلیک برای تنظیمات ولوم")
        self.header_voice_btn.clicked.connect(self._toggle_voice_mute)
        self.header_voice_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header_voice_btn.customContextMenuRequested.connect(lambda _p: self._show_voice_popover())

        self.header_voice_menu_btn = QPushButton()
        self.header_voice_menu_btn.setObjectName("MiniIconBtn")
        self.header_voice_menu_btn.setFixedSize(24, 28)
        self.header_voice_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_voice_menu_btn.setToolTip("تنظیم ولوم، دریافت صدا و لیست سخنران‌ها")
        self.header_voice_menu_btn.clicked.connect(self._show_voice_popover)

        voice_group.addWidget(self.header_voice_btn)
        voice_group.addWidget(self.header_voice_menu_btn)
        hl.addLayout(voice_group)

        # Raise Hand (Request Speaking Permission) & Live Mic Controls (shown when connected)
        mic_group = QHBoxLayout()
        mic_group.setContentsMargins(0, 0, 0, 0)
        mic_group.setSpacing(3)

        self.header_hand_btn = QPushButton("✋ اجازه صحبت")
        self.header_hand_btn.setObjectName("GeminiHeaderBtn")
        self.header_hand_btn.setFixedHeight(28)
        self.header_hand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_hand_btn.setToolTip("درخواست اجازه صحبت از میزبان (بالا بردن / پایین آوردن دست)")
        self.header_hand_btn.clicked.connect(self._toggle_raise_hand)

        self.header_mic_btn = QPushButton(" میکروفون")
        self.header_mic_btn.setObjectName("GeminiHeaderBtn")
        self.header_mic_btn.setFixedHeight(28)
        self.header_mic_btn.setIconSize(QSize(14, 14))
        self.header_mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_mic_btn.setToolTip("اتصال میکروفون / قطع و وصل صدا پس از گرفتن دسترسی از میزبان")
        self.header_mic_btn.clicked.connect(self._on_header_mic_clicked)

        self.header_mic_disc_btn = QPushButton("✕")
        self.header_mic_disc_btn.setObjectName("MiniIconBtn")
        self.header_mic_disc_btn.setFixedSize(24, 28)
        self.header_mic_disc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_mic_disc_btn.setToolTip("قطع کامل اتصال میکروفون")
        self.header_mic_disc_btn.clicked.connect(self._disconnect_my_mic)
        self.header_mic_disc_btn.setVisible(False)

        mic_group.addWidget(self.header_hand_btn)
        mic_group.addWidget(self.header_mic_btn)
        mic_group.addWidget(self.header_mic_disc_btn)
        hl.addLayout(mic_group)

        self.header_gemini_btn = QPushButton(" دستیار جمنای")
        self.header_gemini_btn.setObjectName("GeminiHeaderBtn")
        self.header_gemini_btn.setCheckable(True)
        self.header_gemini_btn.setFixedHeight(28)
        self.header_gemini_btn.setIconSize(QSize(14, 14))
        self.header_gemini_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_gemini_btn.setToolTip("باز/بسته کردن پنل کناری دستیار جمنای (Ctrl+Shift+G)")
        self.header_gemini_btn.clicked.connect(self._toggle_gemini_drawer)
        hl.addWidget(self.header_gemini_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        lay.addWidget(self.center_header)

        # ---- Pages Stack ----
        self.pages = QStackedWidget()
        self.pages.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.pages.addWidget(self._build_chat_page())
        self.pages.addWidget(self._build_connection_page())
        self.automation_tab = AutomationTabWidget(
            accounts_data=list(self.settings.get("accounts") or []),
            active_account_id=self.active_account_id,
            app_dir=APP_DIR,
            theme_getter=self._t,
            is_dark_getter=lambda: self.theme_name == "dark",
            icon_factory=make_line_icon,
            card_factory=GlassCard,
            toggle_factory=GlassToggle,
            setting_row_factory=make_setting_row,
            iface_getter=lambda: self.iface_combo.currentData() or "__auto__",
            is_chat_active_getter=self._is_account_chat_active,
            account_live_info_getter=self._get_account_live_info,
        )
        self.automation_tab.join_class_requested.connect(self._on_auto_join_class)
        self.automation_tab.leave_class_requested.connect(self._on_auto_leave_class)
        self.automation_tab.status_badge_changed.connect(self._on_auto_status_changed)
        self.automation_tab.account_state_changed.connect(self._on_automation_account_state_changed)
        self.automation_tab.add_account_requested.connect(self._add_account_dialog)
        self.automation_tab.select_account_requested.connect(self._on_select_account_from_overview)
        self.automation_tab.connect_account_requested.connect(lambda aid: self._connect_account(aid, switch_to_chat=False))
        self.automation_tab.disconnect_account_requested.connect(lambda aid: self._disconnect_account(aid, manual=True))
        self.automation_tab.rename_account_requested.connect(self._rename_account_dialog)
        self.automation_tab.delete_account_requested.connect(self._delete_account_dialog)
        self.automation_tab.settings_dirty.connect(self._persist_settings)
        self.automation_tab.notify_requested.connect(self._on_auto_notify)
        self.automation_tab.auto_live_status_changed.connect(self._on_auto_live_status_changed)
        self.automation_tab.toast_requested.connect(self.show_toast)
        self.pages.addWidget(self.automation_tab)
        self.quizzes_tab = QuizzesTabWidget(
            app_dir=APP_DIR,
            theme_getter=self._t,
            icon_factory=make_line_icon,
            card_factory=GlassCard,
            creds_getter=self.automation_tab.get_quiz_credentials_context,
            iface_getter=lambda: self.iface_combo.currentData() or "__auto__",
            iran_now_getter=self.automation_tab.current_iran_now,
        )
        self.quizzes_tab.open_automation_requested.connect(lambda: self._switch_page(2))
        self.quizzes_tab.analyze_with_gemini_requested.connect(self._analyze_quiz_in_gemini)
        self.quizzes_tab.ask_gemini_vision_requested.connect(self._ask_gemini_vision_on_exam)
        self.quizzes_tab.exam_visual_changed.connect(self._on_exam_visual_changed)
        self.quizzes_tab.gemini_action_resolved.connect(self._on_quiz_gemini_action_resolved)
        self.pages.addWidget(self.quizzes_tab)
        self.reports_tab = ReportsTabWidget(
            app_dir=APP_DIR,
            theme_getter=self._t,
            icon_factory=make_line_icon,
            card_factory=GlassCard,
            iran_now_getter=self.automation_tab.current_iran_now,
        )
        self.pages.addWidget(self.reports_tab)
        self.gemini_tab = GeminiLiveTabWidget(
            settings=self.settings,
            theme_getter=self._t,
            icon_factory=make_line_icon,
            card_factory=GlassCard,
            config_getter=self._get_gemini_config,
            study_tool_executor=self._execute_gemini_study_tool,
            exam_image_getter=lambda: self._capture_exam_or_screen_snapshot("auto"),
            exam_text_getter=self._build_in_app_exam_text_dispatch,
            exam_status_notice_getter=self.quizzes_tab.get_gemini_control_status_notice,
        )
        self.gemini_tab.open_settings_requested.connect(self._open_gemini_settings)
        self.gemini_tab.settings_dirty.connect(self._persist_settings)
        self.gemini_tab.state_changed.connect(self._on_gemini_state_changed)
        self._gemini_page_host = QWidget()
        self._gemini_page_host.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._gemini_page_lay = QVBoxLayout(self._gemini_page_host)
        self._gemini_page_lay.setContentsMargins(0, 0, 0, 0)
        self._gemini_page_lay.setSpacing(0)
        self._gemini_page_lay.addWidget(self.gemini_tab)
        self.pages.addWidget(self._gemini_page_host)
        self.pages.addWidget(self._build_settings_page())
        # Page 7: Shared Images / PDF Slides / Whiteboard / Live Screen Viewer
        self.share_tab = ShareViewerTabWidget(
            app_dir=APP_DIR,
            theme_getter=self._t,
            icon_factory=make_line_icon,
            card_factory=GlassCard,
            toggle_factory=GlassToggle,
        )
        self.share_tab.set_screen_share_checked(bool(self.settings.get("receive_screen_share", True)))
        self.share_tab.ask_gemini_requested.connect(self._ask_gemini_on_shared_image)
        self.share_tab.pdf_page_requested.connect(self._on_share_pdf_page_requested)
        self.share_tab.screen_share_toggled.connect(self._on_share_screen_toggled)
        self.share_tab.snapshot_requested.connect(self._on_share_snapshot_requested)
        self.share_tab.refresh_requested.connect(self._on_share_refresh_requested)
        self.share_tab.clear_history_requested.connect(self._clear_shared_images)
        self.share_tab.toast_requested.connect(self.show_toast)
        self.pages.addWidget(self.share_tab)
        lay.addWidget(self.pages, 1)
        return center

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Active Accounts Switcher Strip inside Live Chat (visible when 2+ accounts exist)
        self.chat_accounts_strip = QFrame()
        self.chat_accounts_strip.setObjectName("SubStrip")
        self._chat_acc_strip_lay = QHBoxLayout(self.chat_accounts_strip)
        self._chat_acc_strip_lay.setContentsMargins(16, 7, 16, 7)
        self._chat_acc_strip_lay.setSpacing(6)
        self.chat_accounts_strip.setVisible(False)
        lay.addWidget(self.chat_accounts_strip)

        # Toolbar: Filter pills + Search + Trash + Export
        tb_frame = QFrame()
        tb_frame.setObjectName("SubStrip")
        tb = QHBoxLayout(tb_frame)
        tb.setContentsMargins(16, 10, 16, 10)
        tb.setSpacing(6)

        self.filter_buttons: Dict[int, QPushButton] = {}
        for fid, label in [
            (-1, "همه"),
            (0, "همگانی"),
            (2, "خصوصی"),
            (1, "ارائه‌دهندگان"),
            (5, "میزبان‌ها"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("FilterPill")
            btn.setCheckable(True)
            btn.setChecked(fid == -1)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, f=fid: self._set_filter(f))
            self.filter_buttons[fid] = btn
            tb.addWidget(btn)

        tb.addSpacing(4)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("SearchInput")
        self.search_edit.setPlaceholderText("جستجو...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _: self._rerender_messages())
        tb.addWidget(self.search_edit, 1)

        self.old_chats_btn = QPushButton("چت‌های قدیمی")
        self.old_chats_btn.setObjectName("GlassBtn")
        self.old_chats_btn.setFixedHeight(28)
        self.old_chats_btn.setToolTip("مشاهده و جستجوی تاریخچه چت‌های جلسات قبلی این اکانت")
        self.old_chats_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.old_chats_btn.clicked.connect(self._open_old_chats_dialog)

        self.chat_bot_chip = QPushButton("🤖 پیام خودکار: خاموش")
        self.chat_bot_chip.setObjectName("GlassBtn")
        self.chat_bot_chip.setFixedHeight(28)
        self.chat_bot_chip.setToolTip("وضعیت زنده ربات تکرار و پیام ورود — برای تغییر تنظیمات کلیک کنید")
        self.chat_bot_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chat_bot_chip.clicked.connect(lambda: self._switch_page(1))

        self.clear_chat_btn = QPushButton()
        self.clear_chat_btn.setObjectName("MiniIconBtn")
        self.clear_chat_btn.setFixedSize(30, 30)
        self.clear_chat_btn.setToolTip("پاک کردن صفحه فعلی (تاریخچه ذخیره‌شده حفظ می‌شود)")
        self.clear_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_chat_btn.clicked.connect(self._clear_messages)

        self.export_btn = QPushButton()
        self.export_btn.setObjectName("MiniIconBtn")
        self.export_btn.setFixedSize(30, 30)
        self.export_btn.setToolTip("خروجی گرفتن UTF-8 (Ctrl+S)")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self._export_chats)

        tb.addWidget(self.old_chats_btn)
        tb.addWidget(self.chat_bot_chip)
        tb.addWidget(self.clear_chat_btn)
        tb.addWidget(self.export_btn)
        lay.addWidget(tb_frame)

        # Live Auto-Join Status Alert Strip right inside Live Chat (visible on attempts / wait / errors)
        self.chat_auto_strip = QFrame()
        self.chat_auto_strip.setObjectName("SubStrip")
        self.chat_auto_strip.setVisible(False)
        cas_lay = QHBoxLayout(self.chat_auto_strip)
        cas_lay.setContentsMargins(14, 6, 14, 6)
        cas_lay.setSpacing(8)
        self.chat_auto_lbl = QLabel("")
        self.chat_auto_lbl.setWordWrap(True)
        self.chat_auto_retry_btn = QPushButton("تلاش مجدد")
        self.chat_auto_retry_btn.setObjectName("GlassBtn")
        self.chat_auto_retry_btn.setFixedHeight(25)
        self.chat_auto_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chat_auto_retry_btn.clicked.connect(
            lambda: self.automation_tab._retry_active_class_now(self.active_account_id)
            if hasattr(self, "automation_tab")
            else None
        )
        self.chat_auto_open_btn = QPushButton("مدیریت اتوماسیون")
        self.chat_auto_open_btn.setObjectName("GlassBtn")
        self.chat_auto_open_btn.setFixedHeight(25)
        self.chat_auto_open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chat_auto_open_btn.clicked.connect(lambda: self._switch_page(2))
        cas_lay.addWidget(self.chat_auto_lbl, 1)
        cas_lay.addWidget(self.chat_auto_retry_btn)
        cas_lay.addWidget(self.chat_auto_open_btn)
        lay.addWidget(self.chat_auto_strip)

        # Live Voice Speakers Strip inside Live Chat (auto-shown when anyone has mic / speaks)
        self.voice_speakers_bar = QFrame()
        self.voice_speakers_bar.setObjectName("SubStrip")
        self.voice_speakers_bar.setVisible(False)
        vb_lay = QHBoxLayout(self.voice_speakers_bar)
        vb_lay.setContentsMargins(14, 6, 14, 6)
        vb_lay.setSpacing(6)

        self._voice_bar_ico = QLabel()
        self._voice_bar_ico.setFixedSize(16, 16)
        vb_lay.addWidget(self._voice_bar_ico)

        self._voice_chips_wrap = QWidget()
        self._voice_chips_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._voice_chips_lay = QHBoxLayout(self._voice_chips_wrap)
        self._voice_chips_lay.setContentsMargins(0, 0, 0, 0)
        self._voice_chips_lay.setSpacing(6)
        vb_lay.addWidget(self._voice_chips_wrap, 1)

        self._voice_bar_vol = QSlider(Qt.Orientation.Horizontal)
        self._voice_bar_vol.setObjectName("VoiceSlider")
        self._voice_bar_vol.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._voice_bar_vol.setRange(0, 150)
        self._voice_bar_vol.setValue(max(0, min(150, int(self.settings.get("voice_volume", 100)))))
        self._voice_bar_vol.setFixedWidth(84)
        self._voice_bar_vol.setToolTip("میزان صدای جلسه (تا ۱۵۰٪ تقویت)")
        self._voice_bar_vol.valueChanged.connect(self._on_voice_volume_changed)
        vb_lay.addWidget(self._voice_bar_vol)

        self._voice_bar_mute_btn = QPushButton()
        self._voice_bar_mute_btn.setObjectName("MiniIconBtn")
        self._voice_bar_mute_btn.setFixedSize(26, 26)
        self._voice_bar_mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._voice_bar_mute_btn.setToolTip("بی‌صدا / پخش صدای جلسه")
        self._voice_bar_mute_btn.clicked.connect(self._toggle_voice_mute)
        vb_lay.addWidget(self._voice_bar_mute_btn)

        lay.addWidget(self.voice_speakers_bar)

        # Collapsible Shared Image / Screen Preview Strip right inside Live Chat
        self.chat_share_bar = ChatSharePreviewBar(
            theme_getter=self._t,
            icon_factory=make_line_icon,
            card_factory=GlassCard,
        )
        self.chat_share_bar.open_full_requested.connect(lambda: self._switch_page(7))
        self.chat_share_bar.copy_requested.connect(lambda: self.share_tab.copy_current_image() if hasattr(self, "share_tab") else None)
        self.chat_share_bar.save_requested.connect(lambda: self.share_tab.save_current_image() if hasattr(self, "share_tab") else None)
        self.chat_share_bar.ask_gemini_requested.connect(lambda: self.share_tab.ask_gemini_current_image() if hasattr(self, "share_tab") else None)
        lay.addWidget(self.chat_share_bar)

        # Bubble Feed (QListView + custom frosted bubble delegate)
        feed_stack = QWidget()
        feed_stack.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        fs_lay = QVBoxLayout(feed_stack)
        fs_lay.setContentsMargins(0, 6, 0, 6)

        self.empty_lbl = QLabel("هنوز پیامی دریافت نشده است.\nاز بخش «اتصال و تایمر» لینک کلاس را وارد کرده و متصل شوید.")
        self.empty_lbl.setObjectName("EmptyState")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fs_lay.addWidget(self.empty_lbl, 1)

        self.chat_model = ChatMessageModel()
        self.chat_delegate = ChatBubbleDelegate(self._t, lambda: int(self.settings.get("font_size", 10)))
        self.chat_list = QListView()
        self.chat_list.setObjectName("ChatList")
        self.chat_list.setModel(self.chat_model)
        self.chat_list.setItemDelegate(self.chat_delegate)
        self.chat_list.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_list.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.chat_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_list.setSelectionMode(QListView.SelectionMode.NoSelection)
        self.chat_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.chat_list.setSpacing(2)
        self.chat_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.chat_list.customContextMenuRequested.connect(self._show_chat_context_menu)
        self.chat_list.doubleClicked.connect(self._copy_bubble_text_only)
        self.chat_list.viewport().setAutoFillBackground(False)
        self.chat_list.setVisible(False)
        self.chat_list.verticalScrollBar().valueChanged.connect(self._on_chat_scroll_changed)
        fs_lay.addWidget(self.chat_list, 1)

        # Jump-to-bottom bar when user scrolls up to read older messages
        jump_row = QHBoxLayout()
        jump_row.setContentsMargins(16, 0, 16, 2)
        jump_row.addStretch(1)
        self.scroll_bottom_btn = QPushButton("↓ رفتن به آخرین پیام‌ها")
        self.scroll_bottom_btn.setObjectName("CardActionBtn")
        self.scroll_bottom_btn.setFixedHeight(27)
        self.scroll_bottom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scroll_bottom_btn.setVisible(False)
        self.scroll_bottom_btn.clicked.connect(lambda: self._scroll_chat_to_bottom(force=True))
        jump_row.addWidget(self.scroll_bottom_btn)
        jump_row.addStretch(1)
        fs_lay.addLayout(jump_row)

        lay.addWidget(feed_stack, 1)

        # Minimal Mode 1-row Quick Bot Control Strip right above Compose Bar (replaces 240px left drawer)
        self._min_bot_strip = QFrame()
        self._min_bot_strip.setObjectName("SubStrip")
        mbs_lay = QHBoxLayout(self._min_bot_strip)
        mbs_lay.setContentsMargins(16, 6, 16, 6)
        mbs_lay.setSpacing(10)

        self.min_repeat_chk = GlassToggle(self._t)
        self.min_repeat_chk.toggled.connect(self._on_min_bot_repeat_toggled)
        self.min_repeat_lbl = QLabel("پیام خودکار")
        self.min_repeat_lbl.setObjectName("FieldLabel")
        self.min_repeat_meta = QLabel("")
        self.min_repeat_meta.setObjectName("MiniMeta")

        sep_lbl = QLabel("|")
        sep_lbl.setObjectName("MiniMeta")

        self.min_greet_chk = GlassToggle(self._t)
        self.min_greet_chk.toggled.connect(self._on_min_bot_greet_toggled)
        self.min_greet_lbl = QLabel("پیام ورود")
        self.min_greet_lbl.setObjectName("FieldLabel")

        self.min_bot_gear_btn = QPushButton("تنظیم ربات")
        self.min_bot_gear_btn.setObjectName("GlassBtn")
        self.min_bot_gear_btn.setFixedHeight(24)
        self.min_bot_gear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.min_bot_gear_btn.clicked.connect(lambda: (self._set_settings_category("bot"), self._switch_page(6)))

        mbs_lay.addWidget(self.min_repeat_chk)
        mbs_lay.addWidget(self.min_repeat_lbl)
        mbs_lay.addWidget(self.min_repeat_meta)
        mbs_lay.addWidget(sep_lbl)
        mbs_lay.addWidget(self.min_greet_chk)
        mbs_lay.addWidget(self.min_greet_lbl)
        mbs_lay.addStretch(1)
        mbs_lay.addWidget(self.min_bot_gear_btn)
        self._min_bot_strip.setVisible(False)
        lay.addWidget(self._min_bot_strip)

        # Bottom Compose Bar (matching mockup!)
        comp_wrap = QFrame()
        comp_wrap.setObjectName("ComposeWrap")
        cw_lay = QHBoxLayout(comp_wrap)
        cw_lay.setContentsMargins(16, 10, 16, 12)

        self.compose_box = GlassCard(self._t, radius=13)
        cb_lay = QHBoxLayout(self.compose_box)
        cb_lay.setContentsMargins(10, 4, 10, 4)
        cb_lay.setSpacing(6)

        self.emoji_btn = QPushButton()
        self.emoji_btn.setObjectName("GhostIconBtn")
        self.emoji_btn.setFixedSize(30, 30)
        self.emoji_btn.setToolTip("درج ایموجی")
        self.emoji_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.emoji_btn.clicked.connect(self._show_emoji_menu)

        self.compose_edit = QLineEdit()
        self.compose_edit.setObjectName("ComposeInput")
        self.compose_edit.setPlaceholderText("پیام خود را بنویسید...")
        self.compose_edit.returnPressed.connect(self._send_manual_message)

        self.send_btn = QPushButton()
        self.send_btn.setObjectName("GhostIconBtn")
        self.send_btn.setFixedSize(32, 30)
        self.send_btn.setToolTip("ارسال در چت همگانی (Enter)")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self._send_manual_message)

        cb_lay.addWidget(self.emoji_btn)
        cb_lay.addWidget(self.compose_edit, 1)
        cb_lay.addWidget(self.send_btn)
        cw_lay.addWidget(self.compose_box)

        lay.addWidget(comp_wrap)
        return page

    def _build_gemini_drawer(self) -> QWidget:
        """Collapsible frosted side drawer hosting the live Gemini assistant beside exams and other tabs."""
        drawer = ColumnPane(self._t, border_side="right")
        drawer.setFixedWidth(336)
        lay = QVBoxLayout(drawer)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        hdr = QFrame()
        hdr.setObjectName("HeaderStrip")
        hdr.setFixedHeight(56)
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(12, 0, 12, 0)
        hl.setSpacing(7)

        self._gemini_drawer_icon_lbl = QLabel()
        self._gemini_drawer_icon_lbl.setFixedSize(18, 18)
        self._gemini_drawer_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(self._gemini_drawer_icon_lbl)

        title = QLabel("دستیار Gemini Live")
        title.setObjectName("SectionTitle")
        hl.addWidget(title)
        hl.addStretch(1)

        self._gemini_drawer_expand_btn = QPushButton()
        self._gemini_drawer_expand_btn.setObjectName("MiniIconBtn")
        self._gemini_drawer_expand_btn.setFixedSize(28, 28)
        self._gemini_drawer_expand_btn.setToolTip("باز کردن در تب کامل Gemini Live")
        self._gemini_drawer_expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_drawer_expand_btn.clicked.connect(lambda: self._switch_page(5))
        hl.addWidget(self._gemini_drawer_expand_btn)

        self._gemini_drawer_close_btn = QPushButton()
        self._gemini_drawer_close_btn.setObjectName("MiniIconBtn")
        self._gemini_drawer_close_btn.setFixedSize(28, 28)
        self._gemini_drawer_close_btn.setToolTip("بستن پنل کناری (Ctrl+Shift+G)")
        self._gemini_drawer_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_drawer_close_btn.clicked.connect(lambda: self._set_gemini_drawer_open(False))
        hl.addWidget(self._gemini_drawer_close_btn)

        lay.addWidget(hdr)

        self._gemini_drawer_host = QWidget()
        self._gemini_drawer_host.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._gemini_drawer_lay = QVBoxLayout(self._gemini_drawer_host)
        self._gemini_drawer_lay.setContentsMargins(0, 0, 0, 0)
        self._gemini_drawer_lay.setSpacing(0)
        lay.addWidget(self._gemini_drawer_host, 1)
        return drawer

    def _build_left_drawer(self) -> QWidget:
        """Persistent frosted Smart Control Drawer with vertical scroll support for small windows."""
        drawer = ColumnPane(self._t, border_side="right")
        drawer.setFixedWidth(250)
        outer_lay = QVBoxLayout(drawer)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        outer_lay.setSpacing(0)

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAutoFillBackground(False)

        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)
        sc.setWidget(inner)
        outer_lay.addWidget(sc, 1)

        # 1. Auto-Repeat Bot Card
        c_bot = GlassCard(self._t, radius=14)
        bl = QVBoxLayout(c_bot)
        bl.setContentsMargins(13, 12, 13, 12)
        bl.setSpacing(10)

        b_head = QHBoxLayout()
        b_title = QLabel("ربات تکرار خودکار")
        b_title.setObjectName("CardTitle")
        self.q_repeat_chk = GlassToggle(self._t)
        self.q_repeat_chk.toggled.connect(self._on_quick_repeat_changed)
        b_head.addWidget(b_title, 1)
        b_head.addWidget(self.q_repeat_chk)
        bl.addLayout(b_head)

        chips = QHBoxLayout()
        chips.setSpacing(6)

        def _chip_spin(lo: int, hi: int, suffix: str, tip: str) -> QSpinBox:
            sp = QSpinBox()
            sp.setObjectName("ChipSpin")
            sp.setRange(lo, hi)
            sp.setSuffix(suffix)
            sp.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            sp.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sp.setFixedHeight(28)
            sp.setToolTip(tip)
            sp.valueChanged.connect(self._on_quick_repeat_changed)
            chips.addWidget(sp, 1)
            return sp

        self.q_rep_count = _chip_spin(2, 20, " بار", "تعداد تکرار لازم")
        self.q_rep_win = _chip_spin(5, 600, " ث", "بازه شمارش (ثانیه)")
        self.q_rep_cd = _chip_spin(0, 600, " ث", "مکث سراسری پس از هر ارسال خودکار (ثانیه) — در این مدت هیچ پیام دیگری هم ارسال نمی‌شود")
        bl.addLayout(chips)

        dist_row = QHBoxLayout()
        dist_lbl = QLabel("فقط کاربران مختلف")
        dist_lbl.setObjectName("MiniMeta")
        self.q_rep_dist = GlassToggle(self._t)
        self.q_rep_dist.toggled.connect(self._on_quick_repeat_changed)
        dist_row.addWidget(dist_lbl, 1)
        dist_row.addWidget(self.q_rep_dist)
        bl.addLayout(dist_row)
        lay.addWidget(c_bot)

        # 2. Scheduled Auto-Connect Timer Card
        c_timer = GlassCard(self._t, radius=14)
        tl = QVBoxLayout(c_timer)
        tl.setContentsMargins(13, 12, 13, 12)
        tl.setSpacing(8)

        t_title = QLabel("تایمر اتصال خودکار")
        t_title.setObjectName("CardTitle")
        t_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tl.addWidget(t_title)

        self.q_timer_display = QLabel("01:00:00")
        self.q_timer_display.setObjectName("TimerBig")
        self.q_timer_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.q_timer_display.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        tl.addWidget(self.q_timer_display)

        self.q_timer_btn = QPushButton("تنظیم و شروع")
        self.q_timer_btn.setObjectName("CardActionBtn")
        self.q_timer_btn.setFixedHeight(30)
        self.q_timer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.q_timer_btn.clicked.connect(self._on_quick_timer_clicked)
        tl.addWidget(self.q_timer_btn, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(c_timer)

        # 3. One-Time Greeting Card
        c_greet = GlassCard(self._t, radius=14)
        gl = QVBoxLayout(c_greet)
        gl.setContentsMargins(13, 12, 13, 12)
        gl.setSpacing(8)

        g_head = QHBoxLayout()
        g_title = QLabel("پیام ورود یک‌بار")
        g_title.setObjectName("CardTitle")
        self.q_greet_chk = GlassToggle(self._t)
        self.q_greet_chk.toggled.connect(self._on_quick_greet_changed)
        g_head.addWidget(g_title, 1)
        g_head.addWidget(self.q_greet_chk)
        gl.addLayout(g_head)

        self.q_greet_edit = QLineEdit()
        self.q_greet_edit.setObjectName("DrawerInput")
        self.q_greet_edit.setPlaceholderText("سلام خسته نباشید")
        self.q_greet_edit.textChanged.connect(self._on_quick_greet_changed)
        gl.addWidget(self.q_greet_edit)

        self.q_greet_sub = QLabel("ارسال خودکار پس از ورود")
        self.q_greet_sub.setObjectName("MiniMeta")
        gl.addWidget(self.q_greet_sub)
        lay.addWidget(c_greet)

        # 4. VPN Bypass Card
        c_vpn = GlassCard(self._t, radius=14)
        vl = QVBoxLayout(c_vpn)
        vl.setContentsMargins(13, 12, 13, 12)
        vl.setSpacing(8)

        v_title = QLabel("بایپس VPN")
        v_title.setObjectName("CardTitle")
        vl.addWidget(v_title)

        self.q_iface_combo = QComboBox()
        self.q_iface_combo.setObjectName("GlassCombo")
        self.q_iface_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.q_iface_combo.setMinimumContentsLength(6)
        self.q_iface_combo.setMinimumWidth(0)
        self.q_iface_combo.currentIndexChanged.connect(self._on_quick_iface_changed)
        vl.addWidget(self.q_iface_combo)
        lay.addWidget(c_vpn)

        lay.addStretch(1)
        return drawer

    def _wrap_scroll(self, inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAutoFillBackground(False)
        sc.setWidget(inner)
        return sc

    def _build_connection_page(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)

        # Room URL & Session Card
        c1 = GlassCard(self._t, radius=14)
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(18, 16, 18, 16)
        l1.setSpacing(10)
        sec1 = QLabel("لینک اتاق و نشست")
        sec1.setObjectName("SectionTitle")
        l1.addWidget(sec1)

        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        self.url_edit = QLineEdit()
        self.url_edit.setObjectName("GlassInput")
        self.url_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.url_edit.setPlaceholderText("https://vadavcXX.ec.iau.ir/.../?session=...&proto=true")
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.url_edit.returnPressed.connect(self._toggle_connection)
        paste_btn = QPushButton("جای‌گذاری")
        paste_btn.setObjectName("GlassBtn")
        paste_btn.clicked.connect(self._paste_url)
        clear_url_btn = QPushButton("پاک")
        clear_url_btn.setObjectName("GlassBtn")
        clear_url_btn.clicked.connect(self.url_edit.clear)
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(paste_btn)
        url_row.addWidget(clear_url_btn)
        l1.addLayout(url_row)

        self.session_hint = QLabel("")
        self.session_hint.setObjectName("MiniMeta")
        l1.addWidget(self.session_hint)

        sess_lbl = QLabel("توکن Session (اختیاری)")
        sess_lbl.setObjectName("FieldLabel")
        l1.addWidget(sess_lbl)
        sess_row = QHBoxLayout()
        sess_row.setSpacing(8)
        self.session_edit = QLineEdit()
        self.session_edit.setObjectName("GlassInput")
        self.session_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.session_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.session_edit.setPlaceholderText("خودکار از داخل لینک خوانده می‌شود")
        self.session_edit.textChanged.connect(lambda _: self._sync_greeting_ui())
        self.show_sess_btn = QPushButton()
        self.show_sess_btn.setObjectName("MiniIconBtn")
        self.show_sess_btn.setCheckable(True)
        self.show_sess_btn.setFixedSize(34, 34)
        self.show_sess_btn.toggled.connect(
            lambda c: self.session_edit.setEchoMode(QLineEdit.EchoMode.Normal if c else QLineEdit.EchoMode.Password)
        )
        sess_row.addWidget(self.session_edit, 1)
        sess_row.addWidget(self.show_sess_btn)
        l1.addLayout(sess_row)

        if_lbl = QLabel("کارت شبکه فیزیکی (بایپس VPN)")
        if_lbl.setObjectName("FieldLabel")
        l1.addWidget(if_lbl)
        if_row = QHBoxLayout()
        if_row.setSpacing(8)
        self.iface_combo = QComboBox()
        self.iface_combo.setObjectName("GlassCombo")
        self.iface_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.iface_combo.setMinimumContentsLength(6)
        self.iface_combo.setMinimumWidth(0)
        self.iface_combo.currentIndexChanged.connect(self._on_main_iface_changed)
        self.refresh_iface_btn = QPushButton()
        self.refresh_iface_btn.setObjectName("MiniIconBtn")
        self.refresh_iface_btn.setFixedSize(34, 34)
        self.refresh_iface_btn.setToolTip("تازه‌سازی کارت‌های شبکه")
        self.refresh_iface_btn.clicked.connect(self._refresh_adapters)
        if_row.addWidget(self.iface_combo, 1)
        if_row.addWidget(self.refresh_iface_btn)
        l1.addLayout(if_row)
        lay.addWidget(c1)

        # Scheduled Timer Card
        c2 = GlassCard(self._t, radius=14)
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(18, 16, 18, 16)
        l2.setSpacing(10)
        sec2 = QLabel("تنظیم دقیق تایمر اتصال خودکار")
        sec2.setObjectName("SectionTitle")
        l2.addWidget(sec2)

        t_row = QHBoxLayout()
        t_row.setSpacing(10)
        self.timer_hours_spin = QSpinBox()
        self.timer_hours_spin.setObjectName("GlassSpin")
        self.timer_hours_spin.setRange(0, 23)
        self.timer_hours_spin.setSuffix(" ساعت")
        self.timer_hours_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer_hours_spin.valueChanged.connect(self._sync_timer_preview)

        self.timer_mins_spin = QSpinBox()
        self.timer_mins_spin.setObjectName("GlassSpin")
        self.timer_mins_spin.setRange(0, 59)
        self.timer_mins_spin.setSuffix(" دقیقه")
        self.timer_mins_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer_mins_spin.valueChanged.connect(self._sync_timer_preview)

        self.timer_secs_spin = QSpinBox()
        self.timer_secs_spin.setObjectName("GlassSpin")
        self.timer_secs_spin.setRange(0, 59)
        self.timer_secs_spin.setSuffix(" ثانیه")
        self.timer_secs_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer_secs_spin.valueChanged.connect(self._sync_timer_preview)

        self.timer_btn = QPushButton("شروع تایمر")
        self.timer_btn.setObjectName("CardActionBtn")
        self.timer_btn.setMinimumSize(112, 34)
        self.timer_btn.clicked.connect(self._toggle_connect_timer)

        t_row.addWidget(self.timer_hours_spin, 1)
        t_row.addWidget(self.timer_mins_spin, 1)
        t_row.addWidget(self.timer_secs_spin, 1)
        l2.addLayout(t_row)

        t_act_row = QHBoxLayout()
        t_act_row.addStretch(1)
        t_act_row.addWidget(self.timer_btn)
        l2.addLayout(t_act_row)
        lay.addWidget(c2)

        # One-time Greeting Card
        c3 = GlassCard(self._t, radius=14)
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(18, 16, 18, 16)
        l3.setSpacing(10)
        sec3 = QLabel("پیام ورود (فقط یک‌بار برای هر سشن)")
        sec3.setObjectName("SectionTitle")
        l3.addWidget(sec3)

        self.greeting_chk = GlassToggle(self._t)
        self.greeting_chk.toggled.connect(self._on_main_greet_changed)
        l3.addWidget(
            make_setting_row(
                "ارسال خودکار در اولین ورود",
                "پس از قطع و وصل مجدد همان سشن دوباره ارسال نمی‌شود.",
                self.greeting_chk,
            )
        )
        g_row = QHBoxLayout()
        g_row.setSpacing(8)
        self.greeting_edit = QLineEdit()
        self.greeting_edit.setObjectName("GlassInput")
        self.greeting_edit.setPlaceholderText("مثلاً: سلام خسته نباشید")
        self.greeting_edit.textChanged.connect(self._on_main_greet_changed)
        self.reset_greeting_btn = QPushButton("بازنشانی")
        self.reset_greeting_btn.setObjectName("GlassBtn")
        self.reset_greeting_btn.clicked.connect(self._reset_greeting_for_current_session)
        g_row.addWidget(self.greeting_edit, 1)
        g_row.addWidget(self.reset_greeting_btn)
        l3.addLayout(g_row)

        self.greeting_status_lbl = QLabel("")
        self.greeting_status_lbl.setObjectName("MiniMeta")
        l3.addWidget(self.greeting_status_lbl)
        lay.addWidget(c3)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_settings_page(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)

        # Minimal Mode Categorized Settings Bar (eliminates endless vertical scroll wall)
        self._settings_cat_bar = QFrame()
        self._settings_cat_bar.setObjectName("SubStrip")
        scb_lay = QHBoxLayout(self._settings_cat_bar)
        scb_lay.setContentsMargins(0, 0, 0, 10)
        scb_lay.setSpacing(6)
        self._settings_cat_btns: Dict[str, QPushButton] = {}
        for ckey, clabel in (
            ("bot", "پیام خودکار و ربات"),
            ("pref", "ظاهر، سبک و اعلان‌ها"),
            ("gemini", "دستیار جمنای"),
            ("log", "گزارش و پیشرفته"),
            ("all", "نمایش همه"),
        ):
            cb_btn = QPushButton(clabel)
            cb_btn.setObjectName("FilterPill")
            cb_btn.setCheckable(True)
            cb_btn.setChecked(ckey == self._settings_cat)
            cb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cb_btn.clicked.connect(lambda _=False, k=ckey: self._set_settings_category(k))
            self._settings_cat_btns[ckey] = cb_btn
            scb_lay.addWidget(cb_btn)
        scb_lay.addStretch(1)
        lay.addWidget(self._settings_cat_bar)

        # Auto-Repeat Detailed Settings
        c_bot = GlassCard(self._t, radius=14)
        self._set_card_bot = c_bot
        lb = QVBoxLayout(c_bot)
        lb.setContentsMargins(18, 16, 18, 16)
        lb.setSpacing(10)
        sb_t = QLabel("تنظیمات ربات تکرار خودکار")
        sb_t.setObjectName("SectionTitle")
        lb.addWidget(sb_t)

        self.repeat_chk = GlassToggle(self._t)
        self.repeat_chk.toggled.connect(self._on_main_repeat_changed)
        lb.addWidget(make_setting_row("فعال‌سازی ربات", "فقط متن خالص پیام (بدون نام فرستنده) در چت همگانی ارسال می‌شود.", self.repeat_chk))

        pr = QHBoxLayout()
        pr.setSpacing(10)
        self.repeat_count_spin = QSpinBox()
        self.repeat_count_spin.setObjectName("GlassSpin")
        self.repeat_count_spin.setRange(2, 20)
        self.repeat_count_spin.setSuffix(" بار")
        self.repeat_count_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.repeat_count_spin.valueChanged.connect(self._on_main_repeat_changed)

        self.repeat_window_spin = QSpinBox()
        self.repeat_window_spin.setObjectName("GlassSpin")
        self.repeat_window_spin.setRange(5, 600)
        self.repeat_window_spin.setSuffix(" ثانیه بازه")
        self.repeat_window_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.repeat_window_spin.valueChanged.connect(self._on_main_repeat_changed)

        self.repeat_cooldown_spin = QSpinBox()
        self.repeat_cooldown_spin.setObjectName("GlassSpin")
        self.repeat_cooldown_spin.setRange(0, 600)
        self.repeat_cooldown_spin.setSuffix(" ثانیه مکث")
        self.repeat_cooldown_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.repeat_cooldown_spin.valueChanged.connect(self._on_main_repeat_changed)
        pr.addWidget(self.repeat_count_spin, 1)
        pr.addWidget(self.repeat_window_spin, 1)
        pr.addWidget(self.repeat_cooldown_spin, 1)
        lb.addLayout(pr)

        self.repeat_distinct_chk = GlassToggle(self._t)
        self.repeat_distinct_chk.toggled.connect(self._on_main_repeat_changed)
        lb.addWidget(make_setting_row("فقط کاربران مختلف", "پیام‌های تکراری یک نفر فقط یک بار شمرده می‌شوند.", self.repeat_distinct_chk))
        lay.addWidget(c_bot)

        # Preferences
        c_pref = GlassCard(self._t, radius=14)
        self._set_card_pref = c_pref
        lp = QVBoxLayout(c_pref)
        lp.setContentsMargins(18, 16, 18, 16)
        lp.setSpacing(8)
        sp_t = QLabel("ظاهر، سبک طراحی و اعلان‌ها")
        sp_t.setObjectName("SectionTitle")
        lp.addWidget(sp_t)

        # Design Style Row ("مینیمالیسم" | "مدرن")
        style_ctrl = QWidget()
        style_ctrl.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        stl = QHBoxLayout(style_ctrl)
        stl.setContentsMargins(0, 0, 0, 0)
        stl.setSpacing(6)
        self.set_style_minimal_btn = QPushButton("مینیمالیسم")
        self.set_style_minimal_btn.setObjectName("FilterPill")
        self.set_style_minimal_btn.setCheckable(True)
        self.set_style_minimal_btn.setMinimumWidth(88)
        self.set_style_minimal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_style_minimal_btn.clicked.connect(lambda: self._set_ui_style("minimal"))

        self.set_style_modern_btn = QPushButton("مدرن")
        self.set_style_modern_btn.setObjectName("FilterPill")
        self.set_style_modern_btn.setCheckable(True)
        self.set_style_modern_btn.setMinimumWidth(78)
        self.set_style_modern_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_style_modern_btn.clicked.connect(lambda: self._set_ui_style("modern"))
        stl.addWidget(self.set_style_minimal_btn)
        stl.addWidget(self.set_style_modern_btn)
        lp.addWidget(make_setting_row("سبک طراحی رابط کاربری", "جابه‌جایی بین نمای خلوت «مینیمالیسم» و نمای شیشه‌ای «مدرن».", style_ctrl))

        accent_ctrl = QWidget()
        accent_ctrl.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        al = QHBoxLayout(accent_ctrl)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(6)
        self.accent_yellow_btn = QPushButton("● زرد")
        self.accent_yellow_btn.setObjectName("FilterPill")
        self.accent_yellow_btn.setCheckable(True)
        self.accent_yellow_btn.setMinimumWidth(78)
        self.accent_yellow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accent_yellow_btn.clicked.connect(lambda: self._set_accent_theme("yellow"))

        self.accent_green_btn = QPushButton("● سبز")
        self.accent_green_btn.setObjectName("FilterPill")
        self.accent_green_btn.setCheckable(True)
        self.accent_green_btn.setMinimumWidth(78)
        self.accent_green_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accent_green_btn.clicked.connect(lambda: self._set_accent_theme("green"))
        al.addWidget(self.accent_yellow_btn)
        al.addWidget(self.accent_green_btn)
        lp.addWidget(make_setting_row("رنگ تم اپلیکیشن", "انتخاب رنگ اصلی رابط کاربری (پیش‌فرض: زرد).", accent_ctrl))

        self.history_spin = QSpinBox()
        self.history_spin.setObjectName("GlassSpin")
        self.history_spin.setRange(0, 500)
        self.history_spin.setSuffix(" پیام")
        self.history_spin.setFixedWidth(106)
        self.history_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.history_spin.editingFinished.connect(
            lambda: (self._persist_settings(), self.show_toast(f"تعداد تاریخچه چت روی {self.history_spin.value()} پیام ذخیره شد", "success")) if (self._ui_ready and not self._syncing) else None
        )
        lp.addWidget(make_setting_row("تعداد تاریخچه هنگام اتصال", "تعداد پیام‌های قبلی دریافت‌شده از سرور کلاس هنگام اتصال (0 = فقط پیام‌های جدید).", self.history_spin))

        self.notify_chk = GlassToggle(self._t)
        self.notify_chk.toggled.connect(
            lambda on: (self._persist_settings(), self.show_toast("اعلان دسکتاپ ویندوز فعال و ذخیره شد" if on else "اعلان دسکتاپ ویندوز غیرفعال شد", "success" if on else "info")) if (self._ui_ready and not self._syncing) else None
        )
        lp.addWidget(make_setting_row("اعلان دسکتاپ ویندوز", "نمایش پیام جدید در پس‌زمینه.", self.notify_chk))
        self.sound_chk = GlassToggle(self._t)
        self.sound_chk.toggled.connect(self._on_sound_toggled)
        lp.addWidget(make_setting_row("صدای هشدار", "پخش بوق ملایم با پیام جدید.", self.sound_chk))
        self.mute_me_chk = GlassToggle(self._t)
        self.mute_me_chk.toggled.connect(
            lambda on: (self._persist_settings(), self.show_toast("بدون اعلان برای پیام خودم فعال شد" if on else "اعلان پیام خودم فعال شد", "success" if on else "info")) if (self._ui_ready and not self._syncing) else None
        )
        lp.addWidget(make_setting_row("بدون اعلان پیام خودم", "اعلان ندادن برای پیام‌های ارسالی خودتان/ربات.", self.mute_me_chk))
        self.ontop_chk = GlassToggle(self._t)
        self.ontop_chk.toggled.connect(self._apply_always_on_top)
        lp.addWidget(make_setting_row("همیشه روی همه پنجره‌ها", "نگه داشتن پنجره بالای سایر برنامه‌ها.", self.ontop_chk))
        self.reconnect_chk = GlassToggle(self._t)
        self.reconnect_chk.toggled.connect(
            lambda on: (self._persist_settings(), self.show_toast("اتصال مجدد خودکار فعال و ذخیره شد" if on else "اتصال مجدد خودکار غیرفعال شد", "success" if on else "info")) if (self._ui_ready and not self._syncing) else None
        )
        lp.addWidget(make_setting_row("اتصال مجدد خودکار", "بازیابی اتصال در صورت قطع موقت.", self.reconnect_chk))
        self.autoscroll_chk = GlassToggle(self._t)
        self.autoscroll_chk.toggled.connect(
            lambda on: (self._persist_settings(), self.show_toast("اسکرول خودکار چت فعال و ذخیره شد" if on else "اسکرول خودکار چت غیرفعال شد", "success" if on else "info")) if (self._ui_ready and not self._syncing) else None
        )
        lp.addWidget(make_setting_row("اسکرول خودکار", "حرکت خودکار به آخرین پیام جدید.", self.autoscroll_chk))

        f_ctrl = QWidget()
        f_ctrl.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        fl = QHBoxLayout(f_ctrl)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(6)
        fd = QPushButton("A−")
        fd.setObjectName("GlassBtn")
        fd.setFixedWidth(40)
        fd.clicked.connect(lambda: self._change_font_size(-1))
        self.font_size_lbl = QLabel("10")
        self.font_size_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.font_size_lbl.setFixedWidth(24)
        fu = QPushButton("A+")
        fu.setObjectName("GlassBtn")
        fu.setFixedWidth(40)
        fu.clicked.connect(lambda: self._change_font_size(1))
        fl.addWidget(fd)
        fl.addWidget(self.font_size_lbl)
        fl.addWidget(fu)
        lp.addWidget(make_setting_row("اندازه فونت پیام‌ها", "تنظیم خوانایی حباب‌های چت.", f_ctrl))
        lay.addWidget(c_pref)

        # Gemini Live Settings Card (API key stored securely with DPAPI, ALWAYS routed via VPN)
        c_gem = GlassCard(self._t, radius=14)
        self._set_card_gemini = c_gem
        lgm = QVBoxLayout(c_gem)
        lgm.setContentsMargins(18, 16, 18, 16)
        lgm.setSpacing(10)
        gm_hdr = QHBoxLayout()
        gm_t = QLabel("تنظیمات Gemini Live")
        gm_t.setObjectName("SectionTitle")
        gm_hdr.addWidget(gm_t, 1)
        self.gemini_vpn_badge = QLabel("همیشه از VPN")
        self.gemini_vpn_badge.setObjectName("MiniMeta")
        gm_hdr.addWidget(self.gemini_vpn_badge)
        lgm.addLayout(gm_hdr)

        key_lbl = QLabel("کلید API جمنای (ذخیره امن روی ویندوز)")
        key_lbl.setObjectName("FieldLabel")
        lgm.addWidget(key_lbl)
        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self.gemini_key_edit = QLineEdit()
        self.gemini_key_edit.setObjectName("GlassInput")
        self.gemini_key_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.gemini_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.gemini_key_edit.setPlaceholderText("AIza...")
        self.gemini_key_edit.textChanged.connect(self._on_gemini_key_changed)
        self.show_gemini_key_btn = QPushButton()
        self.show_gemini_key_btn.setObjectName("MiniIconBtn")
        self.show_gemini_key_btn.setCheckable(True)
        self.show_gemini_key_btn.setFixedSize(34, 34)
        self.show_gemini_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_gemini_key_btn.toggled.connect(
            lambda c: self.gemini_key_edit.setEchoMode(QLineEdit.EchoMode.Normal if c else QLineEdit.EchoMode.Password)
        )
        self.gemini_save_key_btn = QPushButton("ذخیره کلید")
        self.gemini_save_key_btn.setObjectName("GlassBtn")
        self.gemini_save_key_btn.setFixedHeight(34)
        self.gemini_save_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gemini_save_key_btn.clicked.connect(self._save_gemini_settings_explicit)
        key_row.addWidget(self.gemini_key_edit, 1)
        key_row.addWidget(self.show_gemini_key_btn)
        key_row.addWidget(self.gemini_save_key_btn)
        lgm.addLayout(key_row)

        self.gemini_key_status_lbl = QLabel("")
        self.gemini_key_status_lbl.setObjectName("MiniMeta")
        lgm.addWidget(self.gemini_key_status_lbl)

        gm_grid = QGridLayout()
        gm_grid.setHorizontalSpacing(10)
        gm_grid.setVerticalSpacing(6)
        m_lbl = QLabel("مدل")
        m_lbl.setObjectName("FieldLabel")
        v_lbl = QLabel("صدا")
        v_lbl.setObjectName("FieldLabel")
        th_lbl = QLabel("سطح تفکر")
        th_lbl.setObjectName("FieldLabel")
        self.gemini_model_combo = QComboBox()
        self.gemini_model_combo.setObjectName("GlassCombo")
        self.gemini_model_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.gemini_model_combo.setMinimumContentsLength(6)
        self.gemini_model_combo.setMinimumWidth(0)
        for mid, mlabel in GEMINI_MODELS:
            self.gemini_model_combo.addItem(mlabel, mid)
        self.gemini_voice_combo = QComboBox()
        self.gemini_voice_combo.setObjectName("GlassCombo")
        self.gemini_voice_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.gemini_voice_combo.setMinimumContentsLength(6)
        self.gemini_voice_combo.setMinimumWidth(0)
        for vname in GEMINI_VOICES:
            self.gemini_voice_combo.addItem(vname, vname)
        self.gemini_thinking_combo = QComboBox()
        self.gemini_thinking_combo.setObjectName("GlassCombo")
        self.gemini_thinking_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.gemini_thinking_combo.setMinimumContentsLength(6)
        self.gemini_thinking_combo.setMinimumWidth(0)
        for tl_code, tl_label in GEMINI_THINKING_LEVELS:
            self.gemini_thinking_combo.addItem(tl_label, tl_code)
        gm_grid.addWidget(m_lbl, 0, 0, 1, 2)
        gm_grid.addWidget(self.gemini_model_combo, 1, 0, 1, 2)
        gm_grid.addWidget(v_lbl, 2, 0)
        gm_grid.addWidget(th_lbl, 2, 1)
        gm_grid.addWidget(self.gemini_voice_combo, 3, 0)
        gm_grid.addWidget(self.gemini_thinking_combo, 3, 1)
        gm_grid.setColumnStretch(0, 1)
        gm_grid.setColumnStretch(1, 2)
        lgm.addLayout(gm_grid)

        self.gemini_model_combo.currentIndexChanged.connect(lambda _i: self._persist_settings())
        self.gemini_voice_combo.currentIndexChanged.connect(lambda _i: self._persist_settings())
        self.gemini_thinking_combo.currentIndexChanged.connect(lambda _i: self._persist_settings())

        sys_lbl = QLabel("دستورالعمل سیستم (System Instruction)")
        sys_lbl.setObjectName("FieldLabel")
        lgm.addWidget(sys_lbl)
        self.gemini_sys_edit = QLineEdit()
        self.gemini_sys_edit.setObjectName("GlassInput")
        self.gemini_sys_edit.setPlaceholderText(DEFAULT_SYSTEM_INSTRUCTION)
        self.gemini_sys_edit.editingFinished.connect(self._persist_settings)
        lgm.addWidget(self.gemini_sys_edit)

        self.gemini_require_vpn_chk = GlassToggle(self._t)
        self.gemini_require_vpn_chk.toggled.connect(
            lambda on: (self._persist_settings(), self.show_toast("الزام عبور از VPN برای جمنای فعال شد" if on else "الزام عبور از VPN برای جمنای غیرفعال شد", "success" if on else "info")) if (self._ui_ready and not self._syncing) else None
        )
        lgm.addWidget(
            make_setting_row(
                "الزام عبور از VPN برای Gemini Live",
                "اگر روشن باشد، در صورت خاموش بودن VPN اتصال برقرار نمی‌شود تا ترافیک جمنای هیچ‌گاه مستقیم عبور نکند.",
                self.gemini_require_vpn_chk,
            )
        )
        lay.addWidget(c_gem)

        # Log Card
        c_log = GlassCard(self._t, radius=14)
        self._set_card_log = c_log
        ll = QVBoxLayout(c_log)
        ll.setContentsMargins(18, 16, 18, 16)
        ll.setSpacing(10)
        sl_t = QLabel("ذخیره لاگ و گزارش اتصال")
        sl_t.setObjectName("SectionTitle")
        ll.addWidget(sl_t)

        self.log_chk = GlassToggle(self._t)
        self.log_chk.toggled.connect(self._on_log_toggled)
        ll.addWidget(make_setting_row("ذخیره خودکار چت‌ها در فایل متنی", "ثبت خودکار پیام‌های دریافتی در یک فایل متنی.", self.log_chk))
        p_row = QHBoxLayout()
        p_row.setSpacing(8)
        self.log_path_edit = QLineEdit()
        self.log_path_edit.setObjectName("GlassInput")
        self.log_path_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        br = QPushButton("انتخاب...")
        br.setObjectName("GlassBtn")
        br.clicked.connect(self._choose_log_file)
        op = QPushButton("باز کردن")
        op.setObjectName("GlassBtn")
        op.clicked.connect(self._open_log_file)
        p_row.addWidget(self.log_path_edit, 1)
        p_row.addWidget(br)
        p_row.addWidget(op)
        ll.addLayout(p_row)

        self.debug_chk = GlassToggle(self._t)
        self.debug_chk.toggled.connect(
            lambda on: (self._persist_settings(), self.show_toast("گزارش فنی اتصال فعال شد" if on else "گزارش فنی اتصال غیرفعال شد", "success" if on else "info")) if (self._ui_ready and not self._syncing) else None
        )
        ll.addWidget(make_setting_row("ثبت گزارش فنی اتصال", "نمایش جزئیات فنی ارتباط با سرور برای عیب‌یابی.", self.debug_chk))

        self.sys_log = QTextBrowser()
        self.sys_log.setObjectName("SysLog")
        self.sys_log.setFixedHeight(130)
        ll.addWidget(self.sys_log)
        cl_row = QHBoxLayout()
        cl_row.addStretch(1)
        cb = QPushButton("پاک کردن گزارش")
        cb.setObjectName("GlassBtn")
        cb.clicked.connect(self.sys_log.clear)
        cl_row.addWidget(cb)
        ll.addLayout(cl_row)
        lay.addWidget(c_log)

        # About & Developer Website Footer Card (maziyar.tech)
        c_about = GlassCard(self._t, radius=12)
        ab_lay = QHBoxLayout(c_about)
        ab_lay.setContentsMargins(16, 11, 16, 11)
        ab_lay.setSpacing(10)
        ab_lbl = QLabel(f"{APP_NAME}  •  نسخه {APP_VERSION}")
        ab_lbl.setObjectName("MiniMeta")
        ab_site = QPushButton(SITE_DISPLAY)
        ab_site.setObjectName("SiteLinkBtn")
        ab_site.setCursor(Qt.CursorShape.PointingHandCursor)
        ab_site.setToolTip(f"مشاهده وب‌سایت — {SITE_URL}")
        ab_site.clicked.connect(self._open_developer_site)
        ab_lay.addWidget(ab_lbl)
        ab_lay.addStretch(1)
        ab_lay.addWidget(ab_site)
        lay.addWidget(c_about)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    # ------------------------------------------------------------------ Window Drag / Resize
    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self.shell.update()

    def _hit_test_edge(self, pos: QPoint) -> str:
        if self.isMaximized():
            return ""
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        left = x <= RESIZE_MARGIN
        right = x >= w - RESIZE_MARGIN
        top = y <= RESIZE_MARGIN
        bottom = y >= h - RESIZE_MARGIN
        edge = ""
        if top:
            edge += "T"
        elif bottom:
            edge += "B"
        if left:
            edge += "L"
        elif right:
            edge += "R"
        return edge

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            edge = self._hit_test_edge(pos)
            if edge:
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geo = self.geometry()
                return
            if pos.y() <= self.titlebar.height() + self.center_header.height() and not self.isMaximized():
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._resize_edge and self._resize_start_pos and self._resize_start_geo:
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            geo = self._resize_start_geo
            x, y, w, h = geo.x(), geo.y(), geo.width(), geo.height()
            min_w, min_h = self.minimumWidth(), self.minimumHeight()
            if "L" in self._resize_edge:
                nw = max(min_w, w - delta.x())
                x += w - nw
                w = nw
            elif "R" in self._resize_edge:
                w = max(min_w, w + delta.x())
            if "T" in self._resize_edge:
                nh = max(min_h, h - delta.y())
                y += h - nh
                h = nh
            elif "B" in self._resize_edge:
                h = max(min_h, h + delta.y())
            self.setGeometry(x, y, w, h)
            return
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            return
        edge = self._hit_test_edge(event.position().toPoint())
        cursor_map = {
            "L": Qt.CursorShape.SizeHorCursor,
            "R": Qt.CursorShape.SizeHorCursor,
            "T": Qt.CursorShape.SizeVerCursor,
            "B": Qt.CursorShape.SizeVerCursor,
            "TL": Qt.CursorShape.SizeFDiagCursor,
            "BR": Qt.CursorShape.SizeFDiagCursor,
            "TR": Qt.CursorShape.SizeBDiagCursor,
            "BL": Qt.CursorShape.SizeBDiagCursor,
        }
        self.setCursor(cursor_map.get(edge, Qt.CursorShape.ArrowCursor))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_pos = None
        self._resize_edge = ""
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_responsive_layout()
        if hasattr(self, "_toast") and self._toast.isVisible():
            self._toast.reposition()

    def _apply_responsive_layout(self) -> None:
        """Adapt sidebars and drawers gracefully on non-fullscreen / narrow windows."""
        w = self.width()
        if hasattr(self, "_right_sidebar"):
            sb_w = 196 if w < 980 else 220
            if self._right_sidebar.width() != sb_w:
                self._right_sidebar.setFixedWidth(sb_w)
        if hasattr(self, "_gemini_drawer") and self._gemini_drawer_open:
            gd_w = min(336, max(268, int(w * 0.34)))
            if self._gemini_drawer.width() != gd_w:
                self._gemini_drawer.setFixedWidth(gd_w)
        if hasattr(self, "_smart_drawer"):
            want_smart = (self.ui_style == "modern") and (not self._gemini_drawer_open) and (w >= 1040)
            if self._smart_drawer.isVisible() != want_smart:
                self._smart_drawer.setVisible(want_smart)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.position().y() <= self.titlebar.height():
            self._toggle_maximize()
            return
        super().mouseDoubleClickEvent(event)

    # ------------------------------------------------------------------ Tray & Shortcuts
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        act_show = QAction("نمایش پنجره", self)
        act_show.triggered.connect(self._restore_from_tray)
        self.act_tray_conn = QAction("اتصال / قطع اتصال", self)
        self.act_tray_conn.triggered.connect(self._toggle_connection)
        self.act_tray_mute = QAction("اعلان دسکتاپ فعال", self)
        self.act_tray_mute.setCheckable(True)
        self.act_tray_mute.setChecked(bool(self.settings.get("desktop_notify", True)))
        self.act_tray_mute.toggled.connect(lambda c: self.notify_chk.setChecked(c))
        self.notify_chk.toggled.connect(lambda c: self.act_tray_mute.setChecked(c))
        act_quit = QAction("خروج کامل", self)
        act_quit.triggered.connect(self._quit_app)

        menu.addAction(act_show)
        menu.addAction(self.act_tray_conn)
        menu.addAction(self.act_tray_mute)
        menu.addSeparator()
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self._switch_page(0), self.search_edit.setFocus()))
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._clear_messages)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._export_chats)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self._switch_page(0))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self._switch_page(1))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self._switch_page(2))
        QShortcut(QKeySequence("Ctrl+4"), self, activated=lambda: self._switch_page(3))
        QShortcut(QKeySequence("Ctrl+5"), self, activated=lambda: self._switch_page(4))
        QShortcut(QKeySequence("Ctrl+6"), self, activated=lambda: self._switch_page(5))
        QShortcut(QKeySequence("Ctrl+7"), self, activated=lambda: self._switch_page(6))
        QShortcut(QKeySequence("Ctrl+8"), self, activated=lambda: self._switch_page(7))
        QShortcut(QKeySequence("Ctrl+Shift+G"), self, activated=self._toggle_gemini_drawer)
        QShortcut(QKeySequence("Ctrl+Shift+M"), self, activated=self._toggle_voice_mute)
        QShortcut(QKeySequence("Ctrl+Tab"), self, activated=self._cycle_next_account)

    # ------------------------------------------------------------------ Styling
    def _refresh_icons(self) -> None:
        t = self._t()
        self.brand_icon_lbl.setPixmap(make_brand_pixmap(34))
        for i, btn in enumerate(self.nav_buttons):
            active = btn.isChecked()
            if self.ui_style == "minimal":
                col = t["accent_soft"] if active else t["text_sec"]
            else:
                col = t["nav_active_fg"] if active else t["text_sec"]
            weight = 700 if active else 500
            self._nav_icon_labels[i].setPixmap(make_line_icon(self._nav_icon_names[i], col, 18).pixmap(18, 18))
            self._nav_text_labels[i].setStyleSheet(
                f"color: {col}; font-size: 13px; font-weight: {weight}; background: transparent;"
            )

        self.net_check_lbl.setPixmap(make_line_icon("check_circle", t["accent"], 16).pixmap(16, 16))
        self.sb_msg_icon.setPixmap(make_line_icon("chat", t["text_muted"], 14).pixmap(14, 14))
        self.sb_usr_icon.setPixmap(make_line_icon("users", t["text_muted"], 14).pixmap(14, 14))

        is_red = self.connect_btn.property("connected") == "true"
        pcol = t["power_conn_icon"] if is_red else t["power_idle_icon"]
        self.connect_btn.setIcon(make_line_icon("power", pcol, 16, 2.0))

        self.sun_btn.setIcon(make_line_icon("sun", t["text"] if self.theme_name == "light" else t["text_muted"], 15))
        self.moon_btn.setIcon(make_line_icon("moon", t["text"] if self.theme_name == "dark" else t["text_muted"], 15))
        self.sun_btn.setChecked(self.theme_name == "light")
        self.moon_btn.setChecked(self.theme_name == "dark")

        self.accent_green_btn.setChecked(self.accent_name == "green")
        self.accent_yellow_btn.setChecked(self.accent_name == "yellow")
        is_min = self.ui_style == "minimal"
        if hasattr(self, "top_style_minimal_btn"):
            self.top_style_minimal_btn.setChecked(is_min)
            self.top_style_modern_btn.setChecked(not is_min)
        if hasattr(self, "set_style_minimal_btn"):
            self.set_style_minimal_btn.setChecked(is_min)
            self.set_style_modern_btn.setChecked(not is_min)

        self.tray_btn.setIcon(make_line_icon("tray", t["text_sec"], 16))
        if hasattr(self, "sb_manage_acc_btn"):
            self.sb_manage_acc_btn.setIcon(make_line_icon("users", t["text_sec"], 13))
        self.clear_chat_btn.setIcon(make_line_icon("trash", t["text_sec"], 16))
        self.export_btn.setIcon(make_line_icon("export", t["text_sec"], 16))
        self.emoji_btn.setIcon(make_line_icon("smile", t["text_sec"], 18))
        self.send_btn.setIcon(make_line_icon("send", t["accent_soft"] if self.is_connected else t["text_muted"], 18))
        self.show_sess_btn.setIcon(make_line_icon("eye", t["text_sec"], 16))
        self.show_gemini_key_btn.setIcon(make_line_icon("eye", t["text_sec"], 16))
        self.refresh_iface_btn.setIcon(make_line_icon("refresh", t["text_sec"], 16))

        self.btn_min.setIcon(make_line_icon("win_min", t["text_sec"], 14))
        self.btn_max.setIcon(make_line_icon("win_max", t["text_sec"], 13))
        self.btn_close.setIcon(make_line_icon("win_close", t["text_sec"], 13))

        if hasattr(self, "header_gemini_btn"):
            if self.header_gemini_btn.isChecked():
                gcol = t["nav_active_fg"]
            elif self._gemini_live_state == "connected":
                gcol = t["accent_soft"]
            elif self._gemini_live_state == "connecting":
                gcol = t["warn"]
            elif self._gemini_live_state == "error":
                gcol = t["danger_soft"]
            else:
                gcol = t["text_sec"]
            self.header_gemini_btn.setIcon(make_line_icon("gemini", gcol, 14))
        if hasattr(self, "_gemini_drawer_icon_lbl"):
            dcol = t["accent_soft"] if self._gemini_live_state == "connected" else t["text_sec"]
            self._gemini_drawer_icon_lbl.setPixmap(make_line_icon("gemini", dcol, 17).pixmap(17, 17))
        if hasattr(self, "_gemini_drawer_expand_btn"):
            self._gemini_drawer_expand_btn.setIcon(make_line_icon("export", t["text_sec"], 14))
        if hasattr(self, "_gemini_drawer_close_btn"):
            self._gemini_drawer_close_btn.setIcon(make_line_icon("win_close", t["text_sec"], 13))

    def _set_theme(self, name: str) -> None:
        if name != self.theme_name:
            self._apply_theme(name)
            self._persist_settings()
            self.show_toast("حالت تیره فعال و ذخیره شد" if name == "dark" else "حالت روشن فعال و ذخیره شد", "success")

    def _set_accent_theme(self, accent: str) -> None:
        if accent in ACCENT_OVERRIDES and accent != self.accent_name:
            self.accent_name = accent
            self._apply_theme(self.theme_name)
            self._persist_settings()
            self.show_toast("رنگ تم سبز زمردی فعال شد" if accent == "green" else "رنگ تم طلایی فعال شد", "success")

    def _set_ui_style(self, style: str, *, persist: bool = True, show_feedback: bool = True) -> None:
        norm = "minimal" if str(style).strip().lower() == "minimal" else "modern"
        changed = (norm != self.ui_style) or (not self.ui_style_chosen)
        self.ui_style = norm
        self.ui_style_chosen = True
        self._apply_theme(self.theme_name)
        self._apply_window_blur()
        self._apply_ui_style_layout()
        if persist:
            self._persist_settings()
        if show_feedback and changed:
            lbl = "مینیمالیسم" if norm == "minimal" else "مدرن"
            self.show_toast(f"سبک طراحی «{lbl}» فعال و ذخیره شد", "success")

    def _set_settings_category(self, cat: str) -> None:
        self._settings_cat = cat if cat in ("bot", "pref", "gemini", "log", "all") else "all"
        if hasattr(self, "_settings_cat_btns"):
            for k, btn in self._settings_cat_btns.items():
                btn.setChecked(k == self._settings_cat)
        self._sync_settings_card_visibility()

    def _sync_settings_card_visibility(self) -> None:
        if not hasattr(self, "_set_card_bot"):
            return
        is_min = self.ui_style == "minimal"
        if hasattr(self, "_settings_cat_bar"):
            self._settings_cat_bar.setVisible(is_min)
        cat = self._settings_cat if is_min else "all"
        self._set_card_bot.setVisible(cat in ("bot", "all"))
        self._set_card_pref.setVisible(cat in ("pref", "all"))
        self._set_card_gemini.setVisible(cat in ("gemini", "all"))
        self._set_card_log.setVisible(cat in ("log", "all"))

    def _update_page_header(self, idx: Optional[int] = None) -> None:
        if not hasattr(self, "title_lbl") or not hasattr(self, "pages"):
            return
        cur = self.pages.currentIndex() if idx is None else int(idx)
        acc = self._cur_acc
        is_min = self.ui_style == "minimal"
        meta_map = {
            0: (acc.room_title or "چت زنده", "مشاهده پیام‌های کلاس و ارسال خودکار"),
            7: ("تصاویر و اسلاید", "نمایش اسلایدها، PDF و صفحه زنده استاد"),
            1: ("اتصال و تایمر", "لینک مستقیم اتاق کلاس، کارت شبکه و تایمر"),
            2: ("کلاس‌ها و ورود خودکار", "برنامه هفتگی و ورود سر ساعت با ساعت ایران"),
            3: ("آزمون‌ها", "بررسی و شرکت سریع در آزمون‌های وادانا"),
            4: ("گزارش‌ها", "تاریخچه حضور در کلاس‌ها و پیام‌های ربات"),
            5: ("دستیار جمنای", "گفتگوی صوتی و تحلیلی زنده"),
            6: ("تنظیمات و ربات", "کنترل پیام خودکار، سبک طراحی و اعلان‌ها"),
        }
        title, sub = meta_map.get(cur, (acc.room_title or "چت زنده", ""))
        self.title_lbl.setText(title)
        if hasattr(self, "header_sub_lbl"):
            self.header_sub_lbl.setText(sub)
            self.header_sub_lbl.setVisible(is_min and bool(sub))

    def _apply_ui_style_layout(self) -> None:
        """Apply structural layout differences between Minimalism and Modern modes cleanly."""
        is_min = self.ui_style == "minimal"

        # 1. Sidebar sleek single-pill vs classic full cards
        if hasattr(self, "_sb_acc_card"):
            self._sb_acc_card.setVisible(not is_min)
        if hasattr(self, "_sb_min_acc_btn"):
            self._sb_min_acc_btn.setVisible(is_min)
        if hasattr(self, "_sb_net_card"):
            self._sb_net_card.setVisible(not is_min)
        if hasattr(self, "_sb_min_net_pill"):
            self._sb_min_net_pill.setVisible(is_min)

        # Refine sidebar nav labels cleanly between styles
        min_labels = {
            0: "چت زنده",
            7: "تصاویر و اسلاید",
            1: "اتصال و تایمر",
            2: "کلاس‌ها و ورود خودکار",
            3: "آزمون‌ها",
            4: "گزارش‌ها",
            5: "دستیار جمنای",
            6: "تنظیمات و ربات",
        }
        mod_labels = {
            0: "چت زنده",
            7: "تصاویر کلاس",
            1: "اتصال و تایمر",
            2: "اتوماسیون",
            3: "آزمون‌ها",
            4: "گزارشات ربات",
            5: "Gemini Live",
            6: "ربات و تنظیمات",
        }
        lbl_map = min_labels if is_min else mod_labels
        for i, pid in enumerate(self._nav_page_ids):
            if i < len(self._nav_text_labels) and pid in lbl_map:
                self._nav_text_labels[i].setText(lbl_map[pid])

        # 2. Live Chat: free up Search box & show sleek 1-row Quick Bot strip in Minimal mode
        if hasattr(self, "_min_bot_strip"):
            self._min_bot_strip.setVisible(is_min)
        if hasattr(self, "chat_bot_chip"):
            self.chat_bot_chip.setVisible(not is_min)
        if hasattr(self, "header_account_pill"):
            self.header_account_pill.setVisible(not is_min)
        if hasattr(self, "search_edit"):
            self.search_edit.setPlaceholderText("جستجو در پیام‌ها..." if is_min else "جستجو...")

        # 3. Settings category tabs
        self._sync_settings_card_visibility()

        # 4. Forward style to child tabs
        for tab_attr in ("automation_tab", "share_tab", "reports_tab", "quizzes_tab", "gemini_tab"):
            tab = getattr(self, tab_attr, None)
            if tab is not None and hasattr(tab, "set_ui_style"):
                try:
                    tab.set_ui_style(self.ui_style)
                except Exception:
                    pass

        # 5. Update header, responsive smart drawer, and account strip
        self._update_page_header()
        self._apply_responsive_layout()
        self._rebuild_account_switchers()
        self._update_chat_bot_chip()
        self._refresh_icons()

    def _on_min_bot_repeat_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self.repeat_chk.setChecked(bool(checked))

    def _on_min_bot_greet_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self.greeting_chk.setChecked(bool(checked))

    def _apply_theme(self, name: str) -> None:
        self.theme_name = name
        t = self._t()
        arrows = ensure_arrow_icons()
        cd = arrows["down_dark" if name == "dark" else "down_light"]
        cu = arrows["up_dark" if name == "dark" else "up_light"]
        div_rgba = f"rgba({t['divider'][0]}, {t['divider'][1]}, {t['divider'][2]}, {t['divider'][3]})"

        is_min = self.ui_style == "minimal"
        if is_min:
            nav_checked_qss = f"""
        QPushButton#NavBtn:checked {{
            background-color: {t['accent_bg']};
            border: none;
            border-right: 3px solid {t['accent_soft']};
            border-radius: 9px;
            color: {t['accent_soft']};
            font-weight: 700;
        }}"""
        else:
            nav_checked_qss = f"""
        QPushButton#NavBtn:checked {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']});
            border: 1px solid {t['nav_active_border']};
            color: {t['nav_active_fg']};
            font-weight: 700;
        }}"""

        qss = f"""
        QMainWindow, QWidget {{
            color: {t['text']};
            font-family: "Vazirmatn", "Segoe UI", "Tahoma", sans-serif;
            font-size: 12.5px;
            background: transparent;
        }}
        QLabel {{ background: transparent; }}
        QFrame#TitleBar {{
            background: transparent;
            border-bottom: 1px solid {div_rgba};
        }}
        QFrame#HeaderStrip {{
            background: transparent;
            border-bottom: 1px solid {div_rgba};
        }}
        QFrame#SubStrip {{
            background: transparent;
            border-bottom: 1px solid {div_rgba};
        }}
        QFrame#ComposeWrap {{
            background: transparent;
            border-top: 1px solid {div_rgba};
        }}
        QPushButton#WinBtn, QPushButton#WinCloseBtn {{
            background: transparent;
            border: none;
            border-radius: 6px;
        }}
        QPushButton#WinBtn:hover {{ background-color: {t['btn_hover']}; }}
        QPushButton#WinCloseBtn:hover {{ background-color: rgba(239, 68, 68, 190); }}
        QLabel#BrandTitle {{
            font-size: 16px;
            font-weight: 700;
            color: {t['text']};
        }}
        QLabel#HeaderTitle {{
            font-size: 16px;
            font-weight: 700;
            color: {t['text']};
        }}
        QLabel#SectionTitle {{
            font-size: 13.5px;
            font-weight: 700;
            color: {t['text']};
        }}
        QLabel#CardTitle {{
            font-size: 12.5px;
            font-weight: 700;
            color: {t['text']};
        }}
        QLabel#NetTitle {{
            font-size: 12px;
            font-weight: 700;
            color: {t['text']};
        }}
        QLabel#IpChip {{
            background-color: {t['input_bg']};
            border: 1px solid {t['input_border']};
            border-radius: 7px;
            padding: 3px 6px;
            font-family: "Cascadia Code", "Consolas", monospace;
            font-size: 11px;
            color: {t['text_sec']};
        }}
        QLabel#TimerBig {{
            font-family: "Cascadia Code", "Segoe UI", monospace;
            font-size: 24px;
            font-weight: 700;
            color: {t['text']};
            letter-spacing: 1px;
        }}
        QLabel#FieldLabel {{
            font-size: 11px;
            font-weight: 600;
            color: {t['text_sec']};
        }}
        QLabel[class="SettingTitle"] {{
            font-size: 12.5px;
            font-weight: 600;
            color: {t['text']};
        }}
        QLabel[class="SettingDesc"], QLabel#MiniMeta {{
            font-size: 11px;
            color: {t['text_muted']};
        }}
        QLabel#EmptyState {{
            font-size: 12.5px;
            color: {t['text_muted']};
        }}
        QLabel#StatusDot {{ font-size: 14px; }}
        QPushButton#NavBtn {{
            background: transparent;
            border: 1px solid transparent;
            border-radius: 12px;
            padding: 8px 13px;
            text-align: right;
            font-size: 13px;
            font-weight: 500;
            color: {t['text_sec']};
        }}
        QPushButton#NavBtn:hover {{
            background-color: {t['btn_bg']};
            color: {t['text']};
        }}
        {nav_checked_qss}
        QPushButton#StyleSegBtn {{
            background: transparent;
            border: none;
            border-radius: 7px;
            padding: 0 9px;
            font-size: 11px;
            font-weight: 600;
            color: {t['text_sec']};
        }}
        QPushButton#StyleSegBtn:hover {{
            color: {t['text']};
        }}
        QPushButton#StyleSegBtn:checked {{
            background-color: {t['accent_bg']};
            border: 1px solid {t['accent_border']};
            color: {t['accent_soft']};
            font-weight: 700;
        }}
        QPushButton#SiteLinkBtn {{
            background: transparent;
            border: none;
            padding: 1px 6px;
            font-family: "Cascadia Code", "Segoe UI", sans-serif;
            font-size: 11px;
            font-weight: 600;
            color: {t['text_muted']};
        }}
        QPushButton#SiteLinkBtn:hover {{
            color: {t['accent_soft']};
        }}
        QPushButton#PowerBtn {{
            background-color: {t['accent_bg']};
            border: 1px solid {t['accent_border']};
            border-radius: 11px;
            color: {t['accent_soft']};
            font-size: 12.5px;
            font-weight: 700;
            padding: 6px 14px;
        }}
        QPushButton#PowerBtn:hover {{
            background-color: {t['accent_hover']};
            color: {t['accent_hover_fg']};
        }}
        QPushButton#PowerBtn[connected="true"] {{
            background-color: {t['danger_bg']};
            border: 1px solid {t['danger_border']};
            color: {t['danger_soft']};
        }}
        QPushButton#PowerBtn[connected="true"]:hover {{
            background-color: rgba(239, 68, 68, 88);
            color: #FFFFFF;
        }}
        QFrame#ThemeCapsule {{
            background-color: {t['input_bg']};
            border: 1px solid {t['input_border']};
            border-radius: 10px;
        }}
        QPushButton#CapsuleBtn {{
            background: transparent;
            border: none;
            border-radius: 7px;
        }}
        QPushButton#CapsuleBtn:checked {{
            background-color: {t['btn_hover']};
        }}
        QPushButton#GlassBtn, QPushButton#MiniIconBtn, QPushButton#CardActionBtn {{
            background-color: {t['btn_bg']};
            border: 1px solid {t['btn_border']};
            border-radius: 9px;
            color: {t['text']};
            font-size: 12px;
            padding: 4px 12px;
        }}
        QPushButton#MiniIconBtn {{ padding: 0; }}
        QPushButton#CardActionBtn {{
            border-radius: 10px;
            padding: 4px 18px;
            font-weight: 600;
        }}
        QPushButton#GlassBtn:hover, QPushButton#MiniIconBtn:hover, QPushButton#CardActionBtn:hover {{
            background-color: {t['btn_hover']};
            border-color: {t['accent_soft']};
        }}
        QPushButton#GhostIconBtn {{
            background: transparent;
            border: none;
            border-radius: 8px;
        }}
        QPushButton#GhostIconBtn:hover {{ background-color: {t['btn_bg']}; }}
        QPushButton#FilterPill {{
            background: transparent;
            border: 1px solid transparent;
            border-radius: 12px;
            padding: 3px 12px;
            font-size: 11.5px;
            color: {t['text_sec']};
        }}
        QPushButton#FilterPill:hover {{
            background-color: {t['btn_bg']};
            color: {t['text']};
        }}
        QPushButton#FilterPill:checked {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']});
            color: {t['nav_active_fg']};
            font-weight: 700;
        }}
        QPushButton#TimerPill {{
            background-color: {t['warn_bg']};
            border: 1px solid {t['warn_border']};
            border-radius: 12px;
            padding: 3px 12px;
            font-family: "Cascadia Code", "Segoe UI", monospace;
            font-size: 11.5px;
            font-weight: 700;
            color: {t['warn']};
        }}
        QPushButton#GeminiHeaderBtn {{
            background-color: {t['btn_bg']};
            border: 1px solid {t['btn_border']};
            border-radius: 12px;
            padding: 3px 11px;
            font-size: 11.5px;
            font-weight: 600;
            color: {t['text_sec']};
        }}
        QPushButton#GeminiHeaderBtn:hover {{
            background-color: {t['btn_hover']};
            border-color: {t['accent_soft']};
            color: {t['text']};
        }}
        QPushButton#GeminiHeaderBtn[live="connected"] {{
            background-color: {t['accent_bg']};
            border: 1px solid {t['accent_border']};
            color: {t['accent_soft']};
        }}
        QPushButton#GeminiHeaderBtn[live="connecting"] {{
            background-color: {t['warn_bg']};
            border: 1px solid {t['warn_border']};
            color: {t['warn']};
        }}
        QPushButton#GeminiHeaderBtn[live="error"] {{
            background-color: {t['danger_bg']};
            border: 1px solid {t['danger_border']};
            color: {t['danger_soft']};
        }}
        QPushButton#GeminiHeaderBtn:checked {{
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']});
            border: 1px solid {t['nav_active_border']};
            color: {t['nav_active_fg']};
            font-weight: 700;
        }}
        QLineEdit#GlassInput, QLineEdit#DrawerInput, QLineEdit#SearchInput,
        QComboBox#GlassCombo, QSpinBox#GlassSpin, QSpinBox#ChipSpin {{
            background-color: {t['input_bg']};
            border: 1px solid {t['input_border']};
            border-radius: 9px;
            padding: 5px 10px;
            color: {t['text']};
            selection-background-color: {t['accent']};
        }}
        QLineEdit#SearchInput {{
            border-radius: 10px;
            padding: 4px 10px;
            font-size: 12px;
        }}
        QLineEdit#DrawerInput {{
            padding: 5px 9px;
            font-size: 11.5px;
        }}
        QSpinBox#ChipSpin {{
            background-color: {t['chip_bg']};
            border-radius: 9px;
            padding: 2px 4px;
            font-size: 11px;
            font-weight: 600;
        }}
        QLineEdit#ComposeInput {{
            background: transparent;
            border: none;
            color: {t['text']};
            font-size: 12.5px;
            padding: 4px 6px;
        }}
        QLineEdit#GlassInput:focus, QLineEdit#DrawerInput:focus, QLineEdit#SearchInput:focus,
        QComboBox#GlassCombo:focus, QSpinBox#GlassSpin:focus, QSpinBox#ChipSpin:focus {{
            background-color: {t['input_focus']};
            border: 1px solid {t['accent_soft']};
        }}
        QComboBox#GlassCombo::drop-down {{
            border: none;
            width: 24px;
            background: transparent;
        }}
        QComboBox#GlassCombo::down-arrow {{
            image: url("{cd}");
            width: 12px;
            height: 12px;
        }}
        QSpinBox#GlassSpin::up-button {{
            subcontrol-origin: border;
            subcontrol-position: top left;
            width: 20px;
            border: none;
            background: transparent;
            margin-top: 2px;
            margin-left: 2px;
        }}
        QSpinBox#GlassSpin::down-button {{
            subcontrol-origin: border;
            subcontrol-position: bottom left;
            width: 20px;
            border: none;
            background: transparent;
            margin-bottom: 2px;
            margin-left: 2px;
        }}
        QSpinBox#GlassSpin::up-arrow {{ image: url("{cu}"); width: 10px; height: 10px; }}
        QSpinBox#GlassSpin::down-arrow {{ image: url("{cd}"); width: 10px; height: 10px; }}
        QComboBox QAbstractItemView {{
            background-color: {t['popup_bg']};
            border: 1px solid {t['btn_border']};
            border-radius: 8px;
            color: {t['text']};
            padding: 4px;
            selection-background-color: {t['accent']};
            selection-color: {t['nav_active_fg']};
        }}
        QListView#ChatList {{
            background: transparent;
            border: none;
            outline: none;
        }}
        QTextBrowser#SysLog {{
            background-color: {t['input_bg']};
            border: 1px solid {t['input_border']};
            border-radius: 10px;
            padding: 8px;
            font-family: "Cascadia Code", "Consolas", "Vazirmatn", monospace;
            font-size: 11px;
            color: {t['text_sec']};
        }}
        QScrollArea {{ background: transparent; border: none; }}
        QScrollBar:vertical {{
            background: transparent;
            width: 6px;
            margin: 4px 1px;
        }}
        QScrollBar::handle:vertical {{
            background: {t['scroll']};
            border-radius: 3px;
            min-height: 28px;
        }}
        QScrollBar::handle:vertical:hover {{ background: {t['scroll_hover']}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QSlider#VoiceSlider::groove:horizontal {{
            height: 4px;
            border-radius: 2px;
            background: {t['input_border']};
        }}
        QSlider#VoiceSlider::sub-page:horizontal {{
            height: 4px;
            border-radius: 2px;
            background: {t['accent_soft']};
        }}
        QSlider#VoiceSlider::handle:horizontal {{
            background: {t['accent_soft']};
            border: 1px solid {t['nav_active_border']};
            width: 12px;
            height: 12px;
            margin: -4px 0;
            border-radius: 6px;
        }}
        """
        self.setStyleSheet(qss)
        self._refresh_icons()
        self._update_status_visuals(self.current_state)
        self._update_tray_badge()
        self._apply_window_blur()
        if hasattr(self, "automation_tab"):
            self.automation_tab.apply_theme()
        if hasattr(self, "quizzes_tab"):
            self.quizzes_tab.apply_theme()
        if hasattr(self, "reports_tab"):
            self.reports_tab.apply_theme()
        if hasattr(self, "gemini_tab"):
            self.gemini_tab.apply_theme()
        if hasattr(self, "share_tab"):
            self.share_tab.apply_theme()
        if hasattr(self, "chat_share_bar"):
            self.chat_share_bar.apply_theme()
        self._update_voice_ui()
        self._update_share_nav_badge()
        self._rebuild_account_switchers()
        self._sync_header_account_pill()
        self.chat_list.viewport().update()
        self.shell.update()

    # ------------------------------------------------------------------ Navigation & Settings Sync
    def _dock_gemini_tab(self, target: str) -> None:
        if not hasattr(self, "gemini_tab") or target == self._gemini_tab_location:
            return
        if target == "drawer":
            self._gemini_page_lay.removeWidget(self.gemini_tab)
            self.gemini_tab.set_compact_mode(True)
            self._gemini_drawer_lay.addWidget(self.gemini_tab)
            self.gemini_tab.show()
            self._gemini_tab_location = "drawer"
        else:
            self._gemini_drawer_lay.removeWidget(self.gemini_tab)
            self.gemini_tab.set_compact_mode(False)
            self._gemini_page_lay.addWidget(self.gemini_tab)
            self.gemini_tab.show()
            self._gemini_tab_location = "page"

    def _set_gemini_drawer_open(self, open_flag: bool, focus_input: bool = False) -> None:
        flag = bool(open_flag)
        if flag and self.pages.currentIndex() == 5:
            fallback = self._last_non_gemini_page if self._last_non_gemini_page != 5 else 3
            self._gemini_drawer_open = True
            self._switch_page(fallback)
            if focus_input:
                self.gemini_tab.focus_input()
            return

        self._gemini_drawer_open = flag
        if hasattr(self, "header_gemini_btn"):
            self.header_gemini_btn.setChecked(flag)
            self.header_gemini_btn.setVisible(self.pages.currentIndex() != 5)
        if flag:
            self._dock_gemini_tab("drawer")
            self._smart_drawer.setVisible(False)
            self._gemini_drawer.setVisible(True)
            self._apply_responsive_layout()
            if focus_input:
                self.gemini_tab.focus_input()
        else:
            self._gemini_drawer.setVisible(False)
            self._dock_gemini_tab("page")
            self._apply_responsive_layout()
        self._refresh_icons()

    def _toggle_gemini_drawer(self) -> None:
        if self.pages.currentIndex() == 5:
            self._set_gemini_drawer_open(True, focus_input=True)
        else:
            want_open = not self._gemini_drawer_open
            self._set_gemini_drawer_open(want_open, focus_input=want_open)

    def _on_gemini_state_changed(self, state: str, connected: bool) -> None:
        self._gemini_live_state = state or ("connected" if connected else "disconnected")
        if hasattr(self, "header_gemini_btn"):
            self.header_gemini_btn.setProperty("live", self._gemini_live_state)
            if self._gemini_live_state == "connected":
                self.header_gemini_btn.setText(" ● جمنای متصل")
            elif self._gemini_live_state == "connecting":
                self.header_gemini_btn.setText(" در حال اتصال...")
            elif self._gemini_live_state == "error":
                self.header_gemini_btn.setText(" دستیار جمنای (!)")
            else:
                self.header_gemini_btn.setText(" دستیار جمنای")
            self.header_gemini_btn.style().unpolish(self.header_gemini_btn)
            self.header_gemini_btn.style().polish(self.header_gemini_btn)
            self.header_gemini_btn.update()
        self._refresh_icons()

    def _switch_page(self, idx: int) -> None:
        if idx == 5:
            self._gemini_drawer_open = False
            if hasattr(self, "_gemini_drawer"):
                self._gemini_drawer.setVisible(False)
            self._dock_gemini_tab("page")
            if hasattr(self, "header_gemini_btn"):
                self.header_gemini_btn.setChecked(False)
                self.header_gemini_btn.setVisible(False)
        else:
            self._last_non_gemini_page = idx
            if hasattr(self, "header_gemini_btn"):
                self.header_gemini_btn.setVisible(True)
                self.header_gemini_btn.setChecked(self._gemini_drawer_open)
            if hasattr(self, "_gemini_drawer"):
                if self._gemini_drawer_open:
                    self._dock_gemini_tab("drawer")
                    self._gemini_drawer.setVisible(True)
                else:
                    self._gemini_drawer.setVisible(False)
                    self._dock_gemini_tab("page")
        self._apply_responsive_layout()
        self.pages.setCurrentIndex(idx)
        self._update_page_header(idx)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(self._nav_page_ids[i] == idx)
        if idx == 0:
            if self._cur_acc.unread_count > 0:
                self._cur_acc.unread_count = 0
                self._rebuild_account_switchers()
                self._update_tray_badge()
            # Always anchor chat feed at the newest messages at the bottom when returning to Live Chat
            if self.autoscroll_chk.isChecked():
                self._scroll_chat_to_bottom(force=True)
        elif idx == 7:
            if self._cur_acc.unread_shared_count > 0:
                self._cur_acc.unread_shared_count = 0
                self._update_share_nav_badge()
            if hasattr(self, "share_tab"):
                acc = self._cur_acc
                self.share_tab.sync_account_state(acc.label, acc.shared_images, acc.active_shared_id, acc.share_status)
        elif idx == 2 and hasattr(self, "automation_tab"):
            self.automation_tab.refresh_all_accounts_overview()
        elif idx == 4 and hasattr(self, "reports_tab"):
            self.reports_tab.on_tab_shown()
        self._refresh_icons()

    # ------------------------------------------------------------------ Multi-Account Switcher & Management
    def _flush_ui_to_active_account(self) -> None:
        acc = self._cur_acc
        acc.url = self.url_edit.text().strip()
        acc.session_override = self.session_edit.text().strip()
        acc.auto_repeat = self.repeat_chk.isChecked()
        acc.repeat_count = self.repeat_count_spin.value()
        acc.repeat_window = self.repeat_window_spin.value()
        acc.repeat_cooldown = self.repeat_cooldown_spin.value()
        acc.repeat_distinct_users = self.repeat_distinct_chk.isChecked()
        acc.greeting_enabled = self.greeting_chk.isChecked()
        acc.greeting_text = self.greeting_edit.text().strip()
        acc.timer_hours = self.timer_hours_spin.value()
        acc.timer_mins = self.timer_mins_spin.value()
        acc.timer_secs = self.timer_secs_spin.value()

    def _load_active_account_to_ui(self) -> None:
        acc = self._cur_acc
        self._syncing = True
        try:
            self.url_edit.setText(acc.url)
            self.url_edit.setCursorPosition(0)
            self.session_edit.setText(acc.session_override)
            for chk in (self.repeat_chk, self.q_repeat_chk):
                chk.setChecked(acc.auto_repeat)
            if hasattr(self, "min_repeat_chk"):
                self.min_repeat_chk.setChecked(acc.auto_repeat)
            if hasattr(self, "min_greet_chk"):
                self.min_greet_chk.setChecked(acc.greeting_enabled)
            for sp, val in (
                (self.repeat_count_spin, acc.repeat_count), (self.q_rep_count, acc.repeat_count),
                (self.repeat_window_spin, acc.repeat_window), (self.q_rep_win, acc.repeat_window),
                (self.repeat_cooldown_spin, acc.repeat_cooldown), (self.q_rep_cd, acc.repeat_cooldown),
            ):
                sp.setValue(val)
            for chk in (self.repeat_distinct_chk, self.q_rep_dist):
                chk.setChecked(acc.repeat_distinct_users)

            self.greeting_chk.setChecked(acc.greeting_enabled)
            self.q_greet_chk.setChecked(acc.greeting_enabled)
            self.greeting_edit.setText(acc.greeting_text)
            self.q_greet_edit.setText(acc.greeting_text)

            self.timer_hours_spin.setValue(acc.timer_hours)
            self.timer_mins_spin.setValue(acc.timer_mins)
            self.timer_secs_spin.setValue(acc.timer_secs)
        finally:
            self._syncing = False

        self._sync_repeat_enabled()
        self._sync_greeting_ui()
        self._sync_active_account_chrome()
        self._on_url_changed(self.url_edit.text())

    def _sync_header_account_pill(self) -> None:
        if not hasattr(self, "header_account_pill"):
            return
        acc = self._cur_acc
        t = self._t()
        self.header_account_pill.setText(f"● {acc.label}")
        self.header_account_pill.setStyleSheet(
            f"QPushButton {{ background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; "
            f"border-radius: 11px; padding: 2px 10px; font-size: 11px; font-weight: 700; color: {acc.color}; }}"
            f"QPushButton:hover {{ border-color: {acc.color}; background-color: {t['btn_hover']}; }}"
        )

    def _sync_active_account_chrome(self) -> None:
        """Synchronize all visible widgets (header, sidebar, chat, timer) to self._cur_acc."""
        acc = self._cur_acc
        self._sync_header_account_pill()

        # Header room title & window title
        self._update_page_header()
        if acc.room_title:
            self.setWindowTitle(f"{acc.room_title} ({acc.label}) — {APP_NAME}")
        elif len(self._account_order) > 1:
            self.setWindowTitle(f"{acc.label} — {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)

        # Network card & counts
        self.net_title_lbl.setText(acc.net_title)
        self.net_ip_lbl.setText(acc.net_ip)
        if hasattr(self, "_sb_min_net_pill"):
            self._sb_min_net_pill.setText(f"● {acc.net_title}")
        if hasattr(self, "_sb_min_acc_btn"):
            self._sb_min_acc_btn.setText(f"● {acc.label}  ▾")
        self._update_counts()

        # Connect / Disconnect button
        running = acc.is_thread_running() or acc.is_connected or acc.is_connecting
        self.connect_btn.setEnabled(True)
        self.connect_btn.setText(" قطع اتصال" if running else " اتصال به کلاس")
        self.connect_btn.setProperty("connected", "true" if running else "false")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)

        # Compose bar placeholder clearly indicates which account will send the message
        if len(self._account_order) > 1:
            self.compose_edit.setPlaceholderText(f"ارسال پیام با حساب «{acc.label}»...")
        else:
            self.compose_edit.setPlaceholderText("پیام خود را بنویسید...")

        # Per-account timer display
        timer_on = acc.connect_deadline is not None
        for sp in (self.timer_hours_spin, self.timer_mins_spin, self.timer_secs_spin):
            sp.setEnabled(not timer_on)
        self.timer_btn.setText("لغو تایمر" if timer_on else "شروع تایمر")
        self.q_timer_btn.setText("لغو تایمر" if timer_on else "تنظیم و شروع")
        self.header_timer_pill.setVisible(timer_on)
        if timer_on and acc.connect_deadline is not None:
            cd = format_countdown(max(0.0, acc.connect_deadline - time.monotonic()))
            self.q_timer_display.setText(cd)
            self.header_timer_pill.setText(cd)
        else:
            self._sync_timer_preview()

        self._update_status_visuals(acc.current_state)
        self._rerender_messages()
        self._sync_active_account_shared_ui()
        self._update_chat_bot_chip()
        self._sync_chat_auto_strip()
        if self.audio_mixer is not None:
            self.audio_mixer.set_active_account(acc.account_id)
        self._update_voice_ui()
        self._rebuild_account_switchers()
        self._refresh_icons()
        self._update_tray_badge()

    def _clear_layout_items(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout_items(item.layout())

    def _rebuild_account_switchers(self) -> None:
        if not hasattr(self, "_sb_acc_lay"):
            return
        t = self._t()
        self._clear_layout_items(self._sb_acc_lay)

        conn_count = sum(1 for a in self._accounts.values() if a.is_connected)
        if conn_count > 0:
            self.sb_accounts_live_lbl.setText(f"({conn_count} متصل)")
        else:
            self.sb_accounts_live_lbl.setText(f"({len(self._account_order)})")

        for aid in self._account_order:
            acc = self._accounts.get(aid)
            if acc is None:
                continue
            is_sel = aid == self.active_account_id
            auto_on = (
                self.automation_tab.get_account_state(aid).auto_enabled
                if hasattr(self, "automation_tab")
                else False
            )

            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda pos, x=aid, b=btn: self._show_account_context_menu(x, b.mapToGlobal(pos))
            )
            btn.clicked.connect(lambda _=False, x=aid: self._switch_account(x))

            if is_sel:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 9px; }}"
                    f"QPushButton:hover {{ background-color: {t['btn_hover']}; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 9px; }}"
                    f"QPushButton:hover {{ background-color: {t['btn_bg']}; border-color: {t['btn_border']}; }}"
                )

            bl = QHBoxLayout(btn)
            bl.setContentsMargins(7, 0, 7, 0)
            bl.setSpacing(6)

            if acc.is_connected:
                dot_col = t["accent_soft"]
            elif acc.is_connecting or acc.connect_deadline is not None:
                dot_col = t["warn"]
            elif acc.current_state == "error":
                dot_col = t["danger_soft"]
            else:
                dot_col = t["text_muted"]

            dot = QLabel("●")
            dot.setFixedWidth(10)
            dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            dot.setStyleSheet(f"color: {dot_col}; font-size: 9.5px; border: none; background: transparent;")
            bl.addWidget(dot)

            col_bar = QLabel()
            col_bar.setFixedSize(3, 13)
            col_bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            col_bar.setStyleSheet(f"background-color: {acc.color}; border-radius: 1px; border: none;")
            bl.addWidget(col_bar)

            lbl_w = QLabel(acc.label)
            lbl_w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lbl_w.setStyleSheet(
                f"color: {t['text'] if is_sel else t['text_sec']}; font-size: 11.5px; "
                f"font-weight: {'700' if is_sel else '500'}; border: none; background: transparent;"
            )
            bl.addWidget(lbl_w, 1)

            if auto_on:
                auto_tag = QLabel("⚡")
                auto_tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                auto_tag.setStyleSheet(f"color: {t['accent_soft']}; font-size: 10px; border: none; background: transparent;")
                bl.addWidget(auto_tag)

            if acc.unread_count > 0:
                ub = QLabel("9+" if acc.unread_count > 9 else str(acc.unread_count))
                ub.setFixedHeight(16)
                ub.setMinimumWidth(16)
                ub.setAlignment(Qt.AlignmentFlag.AlignCenter)
                ub.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                ub.setStyleSheet(
                    f"background-color: {t['danger']}; color: #FFFFFF; border-radius: 8px; "
                    f"padding: 0 4px; font-size: 9.5px; font-weight: 700; border: none;"
                )
                bl.addWidget(ub)

            tip_parts = [acc.label]
            if acc.is_connected and acc.room_title:
                tip_parts.append(f"متصل: {acc.room_title}")
            elif acc.is_connected:
                tip_parts.append("متصل به کلاس")
            elif acc.is_connecting:
                tip_parts.append("در حال اتصال")
            else:
                tip_parts.append("قطع")
            if auto_on:
                tip_parts.append("ورود خودکار فعال")
            tip_parts.append("راست‌کلیک برای گزینه‌ها")
            btn.setToolTip(" • ".join(tip_parts))
            self._sb_acc_lay.addWidget(btn)

        # Dynamically fit height of sidebar account list (1..3 visible cleanly, scrolls for 4+)
        row_h = min(108, max(32, len(self._account_order) * 34))
        self._sb_acc_scroll.setFixedHeight(row_h)

        # Also rebuild Live Chat horizontal multi-account tab strip (shown in Modern mode when 2+ accounts exist)
        if hasattr(self, "chat_accounts_strip"):
            self._clear_layout_items(self._chat_acc_strip_lay)
            show_strip = (len(self._account_order) > 1) and (self.ui_style != "minimal")
            self.chat_accounts_strip.setVisible(show_strip)
            if show_strip:
                for aid in self._account_order:
                    acc = self._accounts.get(aid)
                    if acc is None:
                        continue
                    is_sel = aid == self.active_account_id
                    if acc.is_connected:
                        dot_char = "●"
                    elif acc.is_connecting:
                        dot_char = "◐"
                    else:
                        dot_char = "○"
                    short_room = ""
                    if acc.is_connected and acc.room_title:
                        rt = acc.room_title.strip()
                        short_room = f" • {rt[:16]}…" if len(rt) > 16 else f" • {rt}"
                    unread_str = f" ({acc.unread_count})" if acc.unread_count > 0 else ""
                    chip = QPushButton(f"{dot_char} {acc.label}{short_room}{unread_str}")
                    chip.setCursor(Qt.CursorShape.PointingHandCursor)
                    chip.setFixedHeight(26)
                    chip.clicked.connect(lambda _=False, x=aid: self._switch_account(x))
                    if is_sel:
                        chip.setStyleSheet(
                            f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                            f"stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']}); "
                            f"border: 1px solid {t['nav_active_border']}; border-radius: 12px; "
                            f"padding: 2px 11px; font-size: 11px; font-weight: 700; color: {t['nav_active_fg']}; }}"
                        )
                    else:
                        bd_col = acc.color if acc.is_connected else t["input_border"]
                        chip.setStyleSheet(
                            f"QPushButton {{ background-color: {t['input_bg']}; border: 1px solid {bd_col}; "
                            f"border-radius: 12px; padding: 2px 11px; font-size: 11px; font-weight: 600; "
                            f"color: {t['text'] if acc.is_connected else t['text_sec']}; }}"
                            f"QPushButton:hover {{ background-color: {t['btn_hover']}; }}"
                        )
                    self._chat_acc_strip_lay.addWidget(chip)
                self._chat_acc_strip_lay.addStretch(1)

                add_chip = QPushButton("+ اکانت")
                add_chip.setObjectName("GlassBtn")
                add_chip.setFixedHeight(24)
                add_chip.setCursor(Qt.CursorShape.PointingHandCursor)
                add_chip.clicked.connect(self._add_account_dialog)
                self._chat_acc_strip_lay.addWidget(add_chip)

    def _switch_account(self, account_id: str) -> None:
        if account_id not in self._accounts:
            return
        if account_id == self.active_account_id:
            if self.pages.currentIndex() == 0 and self._cur_acc.unread_count > 0:
                self._cur_acc.unread_count = 0
                self._rebuild_account_switchers()
                self._update_tray_badge()
            return
        self._flush_ui_to_active_account()
        self.active_account_id = account_id
        if self.pages.currentIndex() == 0:
            self._cur_acc.unread_count = 0
        elif self.pages.currentIndex() == 7:
            self._cur_acc.unread_shared_count = 0
        self._load_active_account_to_ui()
        if hasattr(self, "automation_tab"):
            self.automation_tab.set_active_account(account_id)
        if hasattr(self, "quizzes_tab"):
            self.quizzes_tab.set_active_account(account_id, self._cur_acc.label)
        self._persist_settings()

    def _cycle_next_account(self) -> None:
        if len(self._account_order) <= 1:
            return
        try:
            idx = self._account_order.index(self.active_account_id)
        except ValueError:
            idx = 0
        nxt = self._account_order[(idx + 1) % len(self._account_order)]
        self._switch_account(nxt)

    def _open_all_accounts_manager(self) -> None:
        self._switch_page(2)
        if hasattr(self, "automation_tab"):
            self.automation_tab.open_all_accounts_subtab()

    def _on_select_account_from_overview(self, account_id: str, go_to_chat: bool) -> None:
        self._switch_account(account_id)
        if go_to_chat:
            self._switch_page(0)

    def _on_automation_account_state_changed(self, account_id: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is not None and hasattr(self, "automation_tab"):
            st = self.automation_tab.get_account_state(account_id)
            if st.student_name and re.fullmatch(r"اکانت\s*[\d۰-۹]+", acc.label.strip()):
                acc.label = st.student_name
                self.automation_tab.update_account_meta(account_id, label=acc.label)
                if account_id == self.active_account_id:
                    self._sync_header_account_pill()
        self._rebuild_account_switchers()

    def _add_account(self, label: str, switch: bool = True) -> AccountRuntime:
        used_colors = {a.color for a in self._accounts.values()}
        chosen_color = next((c for c in ACCOUNT_COLORS if c not in used_colors), ACCOUNT_COLORS[len(self._accounts) % len(ACCOUNT_COLORS)])
        aid = f"acc_{uuid.uuid4().hex[:8]}"
        clean_label = (label or "").strip() or f"اکانت {len(self._account_order) + 1}"
        raw = make_default_account_dict(aid, clean_label, chosen_color)
        rt = AccountRuntime.from_dict(raw, fallback_idx=len(self._account_order))
        self._accounts[aid] = rt
        self._account_order.append(aid)
        if hasattr(self, "automation_tab"):
            self.automation_tab.add_account(raw, switch=False)
        if switch:
            self._switch_account(aid)
        else:
            self._rebuild_account_switchers()
        self._persist_settings()
        self._append_log("info", f"اکانت جدید «{rt.label}» اضافه شد (فعال همزمان).")
        return rt

    def _add_account_dialog(self) -> None:
        default_name = f"اکانت {len(self._account_order) + 1}"
        name, ok = QInputDialog.getText(
            self,
            "افزودن اکانت جدید",
            "نام یا برچسب اکانت جدید را وارد کنید (مثلاً نام دانشجو یا اکانت ۲):",
            text=default_name,
        )
        if not ok:
            return
        self._add_account(name.strip() or default_name, switch=True)
        self._switch_page(2)
        if hasattr(self, "automation_tab"):
            self.automation_tab._switch_sub(0)

    def _rename_account_dialog(self, account_id: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        name, ok = QInputDialog.getText(
            self,
            "تغییر نام اکانت",
            "نام جدید این اکانت را وارد کنید:",
            text=acc.label,
        )
        if not ok or not name.strip():
            return
        acc.label = name.strip()
        if hasattr(self, "automation_tab"):
            self.automation_tab.update_account_meta(account_id, label=acc.label)
        if account_id == self.active_account_id and hasattr(self, "quizzes_tab"):
            self.quizzes_tab.set_active_account(account_id, acc.label)
        self._sync_active_account_chrome()
        self._persist_settings()

    def _delete_account_dialog(self, account_id: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        is_last = len(self._account_order) <= 1
        extra = "\n(این اکانت هم‌اکنون به کلاس متصل است و ابتدا قطع خواهد شد.)" if acc.is_thread_running() else ""
        msg = (
            f"آیا از حذف و پاک‌سازی اکانت «{acc.label}» مطمئن هستید؟\n"
            f"تمام اطلاعات ورود وادانا، دروس و تاریخچه چت این اکانت پاک شده و یک اکانت خالی جایگزین می‌شود.{extra}"
            if is_last
            else f"آیا از حذف کامل اکانت «{acc.label}» و تمام تنظیمات و تاریخچه آن مطمئن هستید؟{extra}"
        )
        ans = QMessageBox.question(
            self,
            "حذف و پاک‌سازی اکانت" if is_last else "حذف اکانت",
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        deleted_label = acc.label
        if acc.is_thread_running():
            self._disconnect_account(account_id, manual=True, reason="حذف اکانت")
            if acc.thread is not None and acc.thread.isRunning():
                acc.thread.wait(2500)
        try:
            self.chat_history.clear_account_history(account_id)
            self.chat_history.save(force=True)
        except Exception:
            pass
        if is_last:
            # Create a brand-new clean default account before removing the old one
            fresh_id = f"acc_{uuid.uuid4().hex[:8]}"
            fresh_raw = make_default_account_dict(fresh_id, "اکانت ۱", ACCOUNT_COLORS[0])
            fresh_rt = AccountRuntime.from_dict(fresh_raw, fallback_idx=0)
            self._accounts[fresh_id] = fresh_rt
            self._account_order.append(fresh_id)
            if hasattr(self, "automation_tab"):
                self.automation_tab.add_account(fresh_raw, switch=False)
        if hasattr(self, "automation_tab"):
            self.automation_tab.remove_account(account_id)
        if hasattr(self, "quizzes_tab"):
            self.quizzes_tab.remove_account(account_id)
        self._accounts.pop(account_id, None)
        if account_id in self._account_order:
            self._account_order.remove(account_id)
        if self.active_account_id == account_id or self.active_account_id not in self._accounts:
            self.active_account_id = self._account_order[0]
            self._load_active_account_to_ui()
            if hasattr(self, "automation_tab"):
                self.automation_tab.set_active_account(self.active_account_id)
            if hasattr(self, "quizzes_tab"):
                self.quizzes_tab.set_active_account(self.active_account_id, self._cur_acc.label)
        else:
            self._sync_active_account_chrome()
        self._persist_settings()
        toast_msg = (
            f"اکانت «{deleted_label}» حذف و بازنشانی شد"
            if is_last
            else f"اکانت «{deleted_label}» با موفقیت حذف شد"
        )
        self._append_log("warn", toast_msg)
        self.show_toast(toast_msg, kind="success")

    def _show_account_context_menu(self, account_id: str, global_pos: QPoint) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        a_sel = menu.addAction(f"انتخاب «{acc.label}»")
        a_conn = menu.addAction("قطع اتصال این اکانت" if acc.is_thread_running() else "اتصال این اکانت به کلاس")
        auto_on = self.automation_tab.get_account_state(account_id).auto_enabled if hasattr(self, "automation_tab") else False
        a_auto = menu.addAction("توقف ورود خودکار" if auto_on else "فعال‌سازی ورود خودکار")
        menu.addSeparator()
        a_ren = menu.addAction("تغییر نام اکانت")
        a_del = menu.addAction("حذف و پاک‌سازی اکانت" if len(self._account_order) <= 1 else "حذف اکانت")

        chosen = menu.exec(global_pos)
        if chosen == a_sel:
            self._switch_account(account_id)
        elif chosen == a_conn:
            if acc.is_thread_running():
                self._disconnect_account(account_id, manual=True)
            else:
                self._connect_account(account_id, switch_to_chat=(account_id == self.active_account_id))
        elif chosen == a_auto and hasattr(self, "automation_tab"):
            self.automation_tab.set_account_auto_enabled(account_id, not auto_on)
        elif chosen == a_ren:
            self._rename_account_dialog(account_id)
        elif chosen == a_del:
            self._delete_account_dialog(account_id)

    def _show_header_account_menu(self) -> None:
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        actions: Dict[QAction, str] = {}
        for aid in self._account_order:
            acc = self._accounts.get(aid)
            if acc is None:
                continue
            status = "متصل" if acc.is_connected else ("در حال اتصال" if acc.is_connecting else "قطع")
            mark = "✓ " if aid == self.active_account_id else ""
            act = menu.addAction(f"{mark}{acc.label} ({status})")
            actions[act] = aid
        menu.addSeparator()
        a_add = menu.addAction("+ افزودن اکانت جدید")
        cur_lbl = self._cur_acc.label
        a_del = menu.addAction(f"🗑 حذف اکانت «{cur_lbl}»")
        a_mgr = menu.addAction("مدیریت همزمان همه اکانت‌ها")
        chosen = menu.exec(self.header_account_pill.mapToGlobal(QPoint(0, self.header_account_pill.height() + 4)))
        if chosen in actions:
            self._switch_account(actions[chosen])
        elif chosen == a_add:
            self._add_account_dialog()
        elif chosen == a_del:
            self._delete_account_dialog(self.active_account_id)
        elif chosen == a_mgr:
            self._open_all_accounts_manager()

    def _resolve_account_arg(self, raw: Any) -> Optional[AccountRuntime]:
        q = str(raw or "").strip()
        if not q:
            return self._cur_acc
        if q in self._accounts:
            return self._accounts[q]
        ql = q.lower()
        for aid in self._account_order:
            acc = self._accounts[aid]
            st_name = self.automation_tab.get_account_state(aid).student_name if hasattr(self, "automation_tab") else ""
            if acc.label.lower() == ql or (st_name and st_name.lower() == ql):
                return acc
        for aid in self._account_order:
            acc = self._accounts[aid]
            st_name = self.automation_tab.get_account_state(aid).student_name if hasattr(self, "automation_tab") else ""
            if ql in acc.label.lower() or (st_name and ql in st_name.lower()):
                return acc
        return None

    def _log_path_for_account(self, acc: AccountRuntime) -> Optional[Path]:
        if not self.log_chk.isChecked():
            return None
        base = Path(self.log_path_edit.text().strip() or str(DEFAULT_LOG_PATH))
        if len(self._account_order) <= 1:
            return base
        safe = re.sub(r'[<>:"/\\|?*\s]+', "_", acc.label.strip()).strip("_") or acc.account_id
        suffix = base.suffix or ".txt"
        return base.with_name(f"{base.stem}_{safe}{suffix}")

    def _load_values_to_ui(self) -> None:
        s = self.settings
        self._syncing = True
        try:
            self.history_spin.setValue(int(s.get("history_count", 200)))
            self.notify_chk.setChecked(bool(s.get("desktop_notify", True)))
            self.sound_chk.setChecked(bool(s.get("sound_alert", True)))
            self.ontop_chk.setChecked(bool(s.get("always_on_top", False)))
            self.reconnect_chk.setChecked(bool(s.get("auto_reconnect", True)))
            self.mute_me_chk.setChecked(bool(s.get("mute_my_notify", True)))
            self.log_chk.setChecked(bool(s.get("save_log", False)))
            self.log_path_edit.setText(str(s.get("log_path", str(DEFAULT_LOG_PATH))))
            self.log_path_edit.setEnabled(self.log_chk.isChecked())
            self.autoscroll_chk.setChecked(bool(s.get("auto_scroll", True)))
            self.debug_chk.setChecked(bool(s.get("debug_protocol", False)))
            self.font_size_lbl.setText(str(int(s.get("font_size", 10))))

            g_key_enc = str(s.get("gemini_api_key_enc", ""))
            self.gemini_key_edit.setText(unprotect_secret(g_key_enc) if g_key_enc else "")
            mi = self.gemini_model_combo.findData(str(s.get("gemini_model", "gemini-live-1")))
            if mi >= 0:
                self.gemini_model_combo.setCurrentIndex(mi)
            vi = self.gemini_voice_combo.findData(str(s.get("gemini_voice", "Fola")))
            if vi >= 0:
                self.gemini_voice_combo.setCurrentIndex(vi)
            ti = self.gemini_thinking_combo.findData(str(s.get("gemini_thinking_level", DEFAULT_THINKING_LEVEL)).upper())
            if ti >= 0:
                self.gemini_thinking_combo.setCurrentIndex(ti)
            saved_sys = str(s.get("gemini_system_instruction", DEFAULT_SYSTEM_INSTRUCTION) or "").strip()
            if not saved_sys or saved_sys == _LEGACY_GEMINI_SYS:
                saved_sys = DEFAULT_SYSTEM_INSTRUCTION
            self.gemini_sys_edit.setText(saved_sys)
            self.gemini_require_vpn_chk.setChecked(bool(s.get("gemini_require_vpn", True)))
            self._on_gemini_key_changed(self.gemini_key_edit.text())
        finally:
            self._syncing = False

        self._load_active_account_to_ui()

    def _collect_settings(self) -> Dict[str, Any]:
        self._flush_ui_to_active_account()
        accounts_list: List[Dict[str, Any]] = []
        for aid in self._account_order:
            acc = self._accounts.get(aid)
            if acc is None:
                continue
            item = acc.to_config_dict()
            if hasattr(self, "automation_tab"):
                item.update(self.automation_tab.collect_account_settings(aid))
            accounts_list.append(item)

        data: Dict[str, Any] = {
            "accounts_version": 2,
            "settings_schema_v": 4,
            "active_account_id": self.active_account_id,
            "accounts": accounts_list,
            "interface": self.iface_combo.currentData() or "__auto__",
            "history_count": self.history_spin.value(),
            "desktop_notify": self.notify_chk.isChecked(),
            "sound_alert": self.sound_chk.isChecked(),
            "always_on_top": self.ontop_chk.isChecked(),
            "auto_reconnect": self.reconnect_chk.isChecked(),
            "mute_my_notify": self.mute_me_chk.isChecked(),
            "save_log": self.log_chk.isChecked(),
            "log_path": self.log_path_edit.text().strip() or str(DEFAULT_LOG_PATH),
            "auto_scroll": self.autoscroll_chk.isChecked(),
            "theme": self.theme_name,
            "accent_theme": self.accent_name,
            "ui_style": self.ui_style,
            "ui_style_chosen": self.ui_style_chosen,
            "font_size": int(self.settings.get("font_size", 10)),
            "debug_protocol": self.debug_chk.isChecked(),
            "receive_screen_share": bool(self.settings.get("receive_screen_share", True)),
            "voice_enabled": bool(self.settings.get("voice_enabled", True)),
            "voice_muted": bool(self.settings.get("voice_muted", False)),
            "voice_volume": int(self.settings.get("voice_volume", 100)),
            "voice_active_account_only": bool(self.settings.get("voice_active_account_only", True)),
        }
        if hasattr(self, "gemini_tab"):
            data.update(self.gemini_tab.collect_settings())
        if hasattr(self, "gemini_key_edit"):
            raw_key = self.gemini_key_edit.text().strip()
            data.update({
                "gemini_api_key_enc": protect_secret(raw_key) if raw_key else "",
                "gemini_model": str(self.gemini_model_combo.currentData() or "gemini-live-1"),
                "gemini_voice": str(self.gemini_voice_combo.currentData() or "Fola"),
                "gemini_thinking_level": str(self.gemini_thinking_combo.currentData() or DEFAULT_THINKING_LEVEL),
                "gemini_system_instruction": self.gemini_sys_edit.text().strip() or DEFAULT_SYSTEM_INSTRUCTION,
                "gemini_require_vpn": self.gemini_require_vpn_chk.isChecked(),
            })
        return data

    def _on_gemini_key_changed(self, text: str) -> None:
        if not hasattr(self, "gemini_key_status_lbl"):
            return
        k = (text or "").strip()
        if k:
            masked = k[:5] + "••••" + k[-4:] if len(k) > 12 else "••••"
            self.gemini_key_status_lbl.setText(f"● آماده ذخیره امن (DPAPI): {masked}")
        else:
            self.gemini_key_status_lbl.setText("⚠ کلید API وارد نشده است.")

    def _save_gemini_settings_explicit(self) -> None:
        self._persist_settings()
        k = self.gemini_key_edit.text().strip()
        if k:
            self.gemini_key_status_lbl.setText("✓ کلید API به صورت رمزگذاری‌شده (DPAPI) ذخیره شد.")
        else:
            self.gemini_key_status_lbl.setText("کلید API پاک شد.")

    def _open_gemini_settings(self) -> None:
        self._switch_page(6)
        if hasattr(self, "gemini_key_edit"):
            self.gemini_key_edit.setFocus()

    def _analyze_quiz_in_gemini(self, prompt_text: str) -> None:
        self._switch_page(5)
        if hasattr(self, "gemini_tab"):
            self.gemini_tab.trigger_prompt(prompt_text)

    def _capture_screen_jpeg(self) -> Dict[str, Any]:
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return {"ok": False, "error": "هیچ صفحه نمایشی برای تصویربرداری در دسترس نیست."}
        pix = screen.grabWindow(0)
        if pix.isNull():
            return {"ok": False, "error": "تصویربرداری از صفحه نمایش با شکست مواجه شد."}
        img = pix.toImage().convertToFormat(QImage.Format.Format_RGB32)
        if img.width() > 1600:
            img = img.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        ok = img.save(buf, "JPEG", 82)
        jpeg_bytes = bytes(buf.data()) if ok else b""
        buf.close()
        if not jpeg_bytes:
            return {"ok": False, "error": "خطا در رمزگذاری تصویر صفحه نمایش."}
        return {
            "ok": True,
            "capture_source": "screen",
            "width": img.width(),
            "height": img.height(),
            "jpeg_bytes": jpeg_bytes,
            "jpeg_b64": base64.b64encode(jpeg_bytes).decode("ascii"),
        }

    def _capture_exam_or_screen_snapshot(self, target: str = "auto") -> Dict[str, Any]:
        clean_target = (target or "auto").strip().lower()
        if clean_target != "screen" and hasattr(self, "quizzes_tab"):
            if self.quizzes_tab.has_active_attempt() or clean_target == "exam_question":
                snap = self.quizzes_tab.capture_exam_widget_jpeg()
                if snap.get("ok"):
                    q_ctx = self.quizzes_tab.format_current_question_context()
                    if q_ctx:
                        snap["question_context_text"] = q_ctx
                    return snap
                if clean_target == "exam_question":
                    return snap
        if clean_target != "screen" and self.pages.currentIndex() == 7 and hasattr(self, "share_tab"):
            raw_shared = self.share_tab.get_current_image_bytes()
            if raw_shared:
                img = QImage()
                if img.loadFromData(raw_shared):
                    if img.width() > 1600:
                        img = img.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
                    buf = QBuffer()
                    buf.open(QIODevice.OpenModeFlag.WriteOnly)
                    ok = img.save(buf, "JPEG", 84)
                    jb = bytes(buf.data()) if ok else b""
                    buf.close()
                    if jb:
                        return {
                            "ok": True,
                            "capture_source": "shared_class_image",
                            "width": img.width(),
                            "height": img.height(),
                            "jpeg_bytes": jb,
                            "jpeg_b64": base64.b64encode(jb).decode("ascii"),
                        }
        return self._capture_screen_jpeg()

    def _build_in_app_exam_text_dispatch(self) -> Dict[str, Any]:
        """Extract exact question text, numbered options, and active control toggles for Gemini."""
        if not hasattr(self, "quizzes_tab") or not self.quizzes_tab.has_active_attempt():
            return {"ok": False}
        prompt = self.quizzes_tab.build_current_question_prompt(include_instruction=True)
        if not prompt:
            return {"ok": False}
        payload = self.quizzes_tab.get_current_question_payload() or {}
        q_num = payload.get("question_number") or ""
        badges: List[str] = []
        if self.quizzes_tab.is_gemini_answer_control_enabled():
            badges.append("اجازه انتخاب روشن")
        if self.quizzes_tab.is_gemini_auto_approve_enabled():
            badges.append("⚡ Auto Approve روشن")
        suffix = f" ({' • '.join(badges)})" if badges else ""
        label = (
            f"📝 ارسال متن سؤال {q_num} و گزینه‌ها{suffix}"
            if q_num
            else f"📝 ارسال متن سؤال آزمون و گزینه‌ها{suffix}"
        )
        emb = self.quizzes_tab.get_embedded_question_image_bytes()
        return {
            "ok": True,
            "mode": "text",
            "prompt": prompt,
            "label": label,
            "embedded_image_bytes": emb,
        }

    def _ask_gemini_vision_on_exam(self) -> None:
        if not hasattr(self, "gemini_tab") or not hasattr(self, "quizzes_tab"):
            return
        if self.pages.currentIndex() != 5:
            self._set_gemini_drawer_open(True, focus_input=False)
        t_res = self._build_in_app_exam_text_dispatch()
        if t_res.get("ok") and t_res.get("prompt"):
            emb = t_res.get("embedded_image_bytes")
            if isinstance(emb, (bytes, bytearray)) and emb:
                self.gemini_tab.trigger_image_prompt(bytes(emb), str(t_res["prompt"]), user_label=str(t_res["label"]))
            else:
                self.gemini_tab.trigger_prompt(str(t_res["prompt"]), user_label=str(t_res["label"]))
            return
        snap = self._capture_exam_or_screen_snapshot("screen")
        if not snap.get("ok") or not snap.get("jpeg_bytes"):
            QMessageBox.warning(self, "دستیار آزمون", str(snap.get("error") or "هیچ سؤال فعالی برای ارسال وجود ندارد."))
            return
        prompt = (
            "تصویر صفحه نمایش را برایت ارسال کردم. "
            "ابتدا در ذهن خود (بی‌صدا) متن سؤال و تک‌تک گزینه‌ها را با دقت کامل بررسی و بازبینی کن تا ۱۰۰٪ مطمئن شوی، "
            "سپس خیلی کوتاه فقط شماره و متن گزینه صحیح را بگو (بدون توضیح اضافه)."
        )
        self.gemini_tab.trigger_image_prompt(bytes(snap["jpeg_bytes"]), prompt, user_label="🖼 ارسال تصویر صفحه برای بررسی سؤال")

    def _on_exam_visual_changed(self) -> None:
        # In-app exam questions use direct text extraction instead of streaming screenshots.
        return

    def _on_quiz_gemini_action_resolved(self, summary: str) -> None:
        if hasattr(self, "gemini_tab") and summary:
            self.gemini_tab.add_system_note(summary)
        self._append_log("info", summary)

    def _push_active_exam_frame_if_live(self) -> None:
        return

    @staticmethod
    def _sanitize_text_for_ai(text: str) -> str:
        """Mask any Adobe Connect session token in URLs or logs before sharing with AI."""
        return re.sub(r"(session=)([^&\s'\"]+)", r"\1***", str(text or ""), flags=re.IGNORECASE)

    def _on_gemini_tool_dispatch(self, packet: object) -> None:
        name, args, box, done_ev = packet  # type: ignore[misc]
        try:
            box["result"] = self._execute_gemini_tool_on_ui(name, args)
        except Exception as exc:
            box["result"] = {"ok": False, "error": str(exc)}
        finally:
            done_ev.set()

    def _execute_gemini_study_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Thread-safe bridge allowing Gemini Live tools to read & control all safe app sections."""
        if QThread.currentThread() == self.thread():
            return self._execute_gemini_tool_on_ui(name, args)
        box: Dict[str, Any] = {}
        done_ev = threading.Event()
        self._gemini_tool_dispatch.emit((name, dict(args or {}), box, done_ev))
        if not done_ev.wait(timeout=12.0):
            return {"ok": False, "error": "UI thread did not respond in time."}
        return box.get("result") or {"ok": False, "error": "Empty tool result."}

    def _execute_gemini_tool_on_ui(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        page_names = {
            0: "chat",
            1: "connection",
            2: "automation",
            3: "quizzes",
            4: "reports",
            5: "gemini",
            6: "settings",
            7: "shared_images",
        }
        page_aliases = {
            "chat": 0, "live_chat": 0,
            "connection": 1, "timer": 1,
            "automation": 2, "vadana": 2, "schedule": 2,
            "quizzes": 3, "quiz": 3, "exams": 3, "exam": 3,
            "reports": 4, "report": 4,
            "gemini": 5, "assistant": 5,
            "settings": 6, "bot": 6, "logs": 6,
            "shared": 7, "shared_images": 7, "images": 7, "slides": 7, "screen": 7, "share": 7,
        }

        if name == "get_app_overview":
            cur_idx = self.pages.currentIndex()
            cur_acc = self._cur_acc
            timer_rem = 0
            if cur_acc.connect_deadline is not None:
                timer_rem = max(0, int(round(cur_acc.connect_deadline - time.monotonic())))
            vpn_info = (
                self.gemini_tab.get_cached_vpn_info()
                if hasattr(self, "gemini_tab")
                else probe_vpn_route()
            )
            auto_st = self.automation_tab.get_account_state(cur_acc.account_id) if hasattr(self, "automation_tab") else None
            accounts_summary = []
            for aid in self._account_order:
                a = self._accounts[aid]
                ast = self.automation_tab.get_account_state(aid) if hasattr(self, "automation_tab") else None
                accounts_summary.append({
                    "id": a.account_id,
                    "label": a.label,
                    "is_active_view": aid == self.active_account_id,
                    "room_connected": a.is_connected,
                    "room_connection_state": a.current_state,
                    "room_title": a.room_title,
                    "messages_count": len(a.messages),
                    "unread_count": a.unread_count,
                    "automation_enabled": bool(ast.auto_enabled) if ast else False,
                    "automation_active_class": ast.active_auto_title if ast else "",
                })
            return {
                "active_account_id": cur_acc.account_id,
                "active_account_label": cur_acc.label,
                "total_accounts": len(accounts_summary),
                "accounts": accounts_summary,
                "active_tab": page_names.get(cur_idx, str(cur_idx)),
                "active_tab_index": cur_idx,
                "gemini_drawer_open": self._gemini_drawer_open,
                "theme": self.theme_name,
                "accent": self.accent_name,
                "always_on_top": self.ontop_chk.isChecked(),
                "room_connection_state": cur_acc.current_state,
                "room_connected": cur_acc.is_connected,
                "online_users_count": cur_acc.online_users_count,
                "total_messages_count": len(cur_acc.messages),
                "auto_connect_timer_active": cur_acc.connect_deadline is not None,
                "auto_connect_timer_remaining_seconds": timer_rem,
                "automation_enabled": bool(auto_st.auto_enabled) if auto_st else False,
                "automation_active_class": auto_st.active_auto_title if auto_st else "",
                "active_exam_in_progress": self.quizzes_tab.has_active_attempt() if hasattr(self, "quizzes_tab") else False,
                "vpn_active": vpn_info.via_vpn,
                "vpn_detail": vpn_info.detail,
            }

        if name == "list_accounts":
            out = []
            for aid in self._account_order:
                a = self._accounts[aid]
                auto_sum = self.automation_tab.get_account_auto_summary(aid) if hasattr(self, "automation_tab") else {}
                out.append({
                    "id": a.account_id,
                    "label": a.label,
                    "is_active_view": aid == self.active_account_id,
                    "connected": a.is_connected,
                    "state": a.current_state,
                    "room_title": a.room_title,
                    "online_users_count": a.online_users_count,
                    "messages_count": len(a.messages),
                    "unread_count": a.unread_count,
                    "auto_enabled": auto_sum.get("auto_enabled", False),
                    "student_name": auto_sum.get("student_name", ""),
                    "active_auto_class": auto_sum.get("active_auto_class", ""),
                    "next_class": auto_sum.get("next_class"),
                })
            return {"active_account_id": self.active_account_id, "accounts": out}

        if name == "switch_account":
            target = self._resolve_account_arg(args.get("account"))
            if target is None:
                return {"ok": False, "error": f"Account '{args.get('account')}' not found."}
            self._switch_account(target.account_id)
            return {
                "ok": True,
                "active_account_id": target.account_id,
                "active_account_label": target.label,
                "connected": target.is_connected,
                "room_title": target.room_title,
            }

        if name == "navigate_app":
            raw_page = str(args.get("page") or "").strip().lower()
            if raw_page:
                if raw_page not in page_aliases:
                    return {"ok": False, "error": f"Unknown page '{raw_page}'. Use one of: chat, connection, automation, quizzes, reports, gemini, settings."}
                self._switch_page(page_aliases[raw_page])
            if "open_gemini_drawer" in args and args.get("open_gemini_drawer") is not None:
                self._set_gemini_drawer_open(bool(args.get("open_gemini_drawer")))
            return {
                "ok": True,
                "active_tab": page_names.get(self.pages.currentIndex(), ""),
                "gemini_drawer_open": self._gemini_drawer_open,
            }

        if name == "update_app_ui_preferences":
            changed = []
            need_theme_apply = False
            new_theme = args.get("theme")
            new_accent = args.get("accent")
            if new_theme in THEMES and new_theme != self.theme_name:
                self.theme_name = str(new_theme)
                changed.append("theme")
                need_theme_apply = True
            if new_accent in ACCENT_OVERRIDES and new_accent != self.accent_name:
                self.accent_name = str(new_accent)
                changed.append("accent")
                need_theme_apply = True
            if need_theme_apply:
                self._apply_theme(self.theme_name)
            if "always_on_top" in args and args.get("always_on_top") is not None:
                self.ontop_chk.setChecked(bool(args["always_on_top"]))
                changed.append("always_on_top")
            if "desktop_notify" in args and args.get("desktop_notify") is not None:
                self.notify_chk.setChecked(bool(args["desktop_notify"]))
                changed.append("desktop_notify")
            if "sound_alert" in args and args.get("sound_alert") is not None:
                self.sound_chk.setChecked(bool(args["sound_alert"]))
                changed.append("sound_alert")
            if changed:
                self._persist_settings()
            return {"ok": True, "updated": changed, "theme": self.theme_name, "accent": self.accent_name}

        if name == "get_live_chat_messages":
            acc = self._resolve_account_arg(args.get("account"))
            if acc is None:
                return {"ok": False, "error": f"Account '{args.get('account')}' not found."}
            try:
                limit = max(1, min(80, int(args.get("limit") or 25)))
            except Exception:
                limit = 25
            ftype = str(args.get("filter_type") or "all").strip().lower()
            type_map = {"public": 0, "presenters": 1, "private": 2, "hosts": 5}
            target_type = type_map.get(ftype, -1)
            q = str(args.get("search_query") or "").strip().lower()
            filtered = []
            for m in acc.messages:
                if target_type != -1 and int(m.get("type", 0)) != target_type:
                    continue
                if q and q not in f"{m.get('sender', '')} {m.get('text', '')} {m.get('recipient', '')}".lower():
                    continue
                filtered.append({
                    "sender": m.get("sender", ""),
                    "recipient": m.get("recipient", ""),
                    "text": m.get("text", ""),
                    "time": m.get("when_str", ""),
                    "label": m.get("label", ""),
                    "is_history": bool(m.get("is_history")),
                    "is_me": bool(m.get("is_me")),
                })
            return {
                "account_id": acc.account_id,
                "account_label": acc.label,
                "connected": acc.is_connected,
                "room_title": acc.room_title,
                "online_users_count": acc.online_users_count,
                "chat_pods": list(acc.found_pods),
                "total_matching": len(filtered),
                "messages": filtered[-limit:],
            }

        if name == "send_chat_message":
            acc = self._resolve_account_arg(args.get("account"))
            if acc is None:
                return {"ok": False, "error": f"Account '{args.get('account')}' not found."}
            text = str(args.get("text") or "").strip()
            if not text:
                return {"ok": False, "error": "Message text is empty."}
            if acc.worker is None or not acc.is_connected:
                return {"ok": False, "error": f"Account '{acc.label}' is not connected to an Adobe Connect room."}
            sent = acc.worker.send_manual(text)
            if not sent:
                return {"ok": False, "error": "Chat pod is not ready yet or connection dropped."}
            self._append_log("info", f"[{acc.label}] ارسال از طریق دستیار جمنای: «{text}»")
            if hasattr(self, "reports_tab"):
                self.reports_tab.record_message(
                    "manual",
                    text,
                    pod_name=acc.found_pods[0] if acc.found_pods else "",
                    account_id=acc.account_id,
                )
            return {"ok": True, "account_label": acc.label, "sent_text": text}

        if name == "clear_live_chat":
            self._clear_messages()
            return {"ok": True, "message": "Live chat feed cleared."}

        if name == "control_room_connection":
            acc = self._resolve_account_arg(args.get("account"))
            if acc is None:
                return {"ok": False, "error": f"Account '{args.get('account')}' not found."}
            action = str(args.get("action") or "").strip().lower()
            is_active_view = acc.account_id == self.active_account_id
            if "url" in args and str(args.get("url") or "").strip():
                new_url = str(args["url"]).strip()
                acc.url = new_url
                acc.session_override = ""
                if is_active_view:
                    self.url_edit.setText(new_url)
                    self.session_edit.clear()

            if action in ("set_timer", "start_timer"):
                if "hours" in args and args.get("hours") is not None:
                    acc.timer_hours = max(0, min(23, int(args["hours"])))
                if "minutes" in args and args.get("minutes") is not None:
                    acc.timer_mins = max(0, min(59, int(args["minutes"])))
                if "seconds" in args and args.get("seconds") is not None:
                    acc.timer_secs = max(0, min(59, int(args["seconds"])))
                if is_active_view:
                    self.timer_hours_spin.setValue(acc.timer_hours)
                    self.timer_mins_spin.setValue(acc.timer_mins)
                    self.timer_secs_spin.setValue(acc.timer_secs)
                    self._sync_timer_preview()
                if action == "set_timer":
                    self._persist_settings()
                    total = acc.timer_hours * 3600 + acc.timer_mins * 60 + acc.timer_secs
                    return {"ok": True, "account_label": acc.label, "timer_seconds": total, "formatted": format_countdown(total)}

            if action == "cancel_timer":
                was = acc.connect_deadline is not None
                self._cancel_connect_timer(log=True, account_id=acc.account_id)
                return {"ok": True, "account_label": acc.label, "was_active": was}

            if action == "disconnect":
                if not acc.is_thread_running():
                    return {"ok": False, "error": f"Account '{acc.label}' is not currently connected."}
                self._disconnect_account(acc.account_id, manual=True, reason="قطع اتصال با دستور دستیار جمنای")
                return {"ok": True, "account_label": acc.label, "state": "disconnecting"}

            if action in ("connect", "start_timer"):
                if acc.is_thread_running():
                    return {"ok": False, "error": f"Account '{acc.label}' is already connected to a room."}
                if is_active_view:
                    self._flush_ui_to_active_account()
                raw_url = acc.url.strip()
                if not raw_url:
                    return {"ok": False, "error": f"No Adobe Connect room URL is set for '{acc.label}'."}
                try:
                    parse_room_url(raw_url, override_session=acc.session_override.strip() or None)
                except ValueError as exc:
                    return {"ok": False, "error": str(exc)}
                if action == "connect":
                    self._connect_account(acc.account_id, switch_to_chat=False)
                    return {"ok": True, "account_label": acc.label, "state": "connecting"}
                total = acc.timer_hours * 3600 + acc.timer_mins * 60 + acc.timer_secs
                if total <= 0:
                    return {"ok": False, "error": "Timer duration must be greater than 0 seconds."}
                self._start_connect_timer_for(acc.account_id)
                return {"ok": True, "account_label": acc.label, "timer_active": acc.connect_deadline is not None, "timer_seconds": total}

            return {"ok": False, "error": f"Unknown action '{action}'."}

        if name == "get_bot_and_room_settings":
            return {
                "room_url_sanitized": self._sanitize_text_for_ai(self.url_edit.text().strip()),
                "has_session_override": bool(self.session_edit.text().strip()),
                "interface_choice": self.iface_combo.currentText(),
                "history_count": self.history_spin.value(),
                "auto_repeat": {
                    "enabled": self.repeat_chk.isChecked(),
                    "repeat_count": self.repeat_count_spin.value(),
                    "repeat_window_seconds": self.repeat_window_spin.value(),
                    "repeat_cooldown_seconds": self.repeat_cooldown_spin.value(),
                    "distinct_users": self.repeat_distinct_chk.isChecked(),
                },
                "greeting": {
                    "enabled": self.greeting_chk.isChecked(),
                    "text": self.greeting_edit.text().strip(),
                },
                "auto_reconnect": self.reconnect_chk.isChecked(),
                "auto_scroll": self.autoscroll_chk.isChecked(),
                "save_log": self.log_chk.isChecked(),
            }

        if name == "configure_chat_bot":
            updated = []
            if "auto_repeat" in args and args.get("auto_repeat") is not None:
                self.repeat_chk.setChecked(bool(args["auto_repeat"]))
                updated.append("auto_repeat")
            if "repeat_count" in args and args.get("repeat_count") is not None:
                self.repeat_count_spin.setValue(max(2, min(20, int(args["repeat_count"]))))
                updated.append("repeat_count")
            if "repeat_window" in args and args.get("repeat_window") is not None:
                self.repeat_window_spin.setValue(max(5, min(600, int(args["repeat_window"]))))
                updated.append("repeat_window")
            if "repeat_cooldown" in args and args.get("repeat_cooldown") is not None:
                self.repeat_cooldown_spin.setValue(max(0, min(600, int(args["repeat_cooldown"]))))
                updated.append("repeat_cooldown")
            if "repeat_distinct_users" in args and args.get("repeat_distinct_users") is not None:
                self.repeat_distinct_chk.setChecked(bool(args["repeat_distinct_users"]))
                updated.append("repeat_distinct_users")
            if "greeting_enabled" in args and args.get("greeting_enabled") is not None:
                self.greeting_chk.setChecked(bool(args["greeting_enabled"]))
                updated.append("greeting_enabled")
            if "greeting_text" in args and args.get("greeting_text") is not None:
                self.greeting_edit.setText(str(args["greeting_text"]).strip())
                updated.append("greeting_text")
            if updated:
                self._persist_settings()
            return {"ok": True, "updated": updated}

        if name == "list_courses_and_schedule":
            acc = self._resolve_account_arg(args.get("account")) or self._cur_acc
            st = self.automation_tab.get_account_state(acc.account_id) if hasattr(self, "automation_tab") else None
            courses = st.courses if st is not None else []
            now = self.automation_tab.current_iran_now() if hasattr(self, "automation_tab") else datetime.now()
            offset = st.pre_join_mins if st is not None else 2
            active_occs, next_occ = evaluate_schedule(courses, now, offset)
            return {
                "account_id": acc.account_id,
                "account_label": acc.label,
                "student_name": st.student_name if st is not None else "",
                "iran_time": now.strftime("%H:%M:%S"),
                "iran_date_jalali": format_jalali_full(now),
                "active_classes": [
                    {
                        "course_title": o.course.title,
                        "slot": o.slot.display_fa,
                        "ends_at": o.end_dt.strftime("%H:%M"),
                    }
                    for o in active_occs
                ],
                "next_class": (
                    {
                        "course_title": next_occ.course.title,
                        "slot": next_occ.slot.display_fa,
                        "starts_at": next_occ.start_dt.strftime("%H:%M"),
                        "minutes_until_start": max(0, int(round(next_occ.seconds_until_start / 60.0))),
                    }
                    if next_occ is not None
                    else None
                ),
                "courses": [
                    {
                        "course_id": c.course_id,
                        "title": c.title,
                        "schedule": [s.display_fa for s in c.slots],
                    }
                    for c in courses
                ],
            }

        if name == "get_automation_status":
            if not hasattr(self, "automation_tab"):
                return {"ok": False, "error": "Automation tab is unavailable."}
            acc = self._resolve_account_arg(args.get("account")) or self._cur_acc
            at = self.automation_tab
            st = at.get_account_state(acc.account_id)
            now = at.current_iran_now()
            offset = st.pre_join_mins
            active_occs, next_occ = evaluate_schedule(st.courses, now, offset)
            log_lines = [ln for ln in at.auto_log.toPlainText().splitlines() if ln.strip()][-25:] if acc.account_id == self.active_account_id else []
            return {
                "account_id": acc.account_id,
                "account_label": acc.label,
                "auto_enabled": st.auto_enabled,
                "student_name": st.student_name,
                "logged_in_vadana": bool(st.vadana_client and st.vadana_client.logged_in),
                "join_offset_minutes": offset,
                "retry_seconds": st.retry_secs,
                "disconnect_on_end": st.disconnect_on_end,
                "switch_to_chat": st.switch_to_chat,
                "login_on_startup": st.login_on_startup,
                "active_auto_class": st.active_auto_title,
                "status_banner": at.next_class_banner.text() if acc.account_id == self.active_account_id else "",
                "active_schedule_count": len(active_occs),
                "next_class": (
                    {"course_title": next_occ.course.title, "slot": next_occ.slot.display_fa}
                    if next_occ is not None
                    else None
                ),
                "recent_logs": log_lines,
            }

        if name == "configure_automation":
            if not hasattr(self, "automation_tab"):
                return {"ok": False, "error": "Automation tab is unavailable."}
            at = self.automation_tab
            updated = []
            if "enabled" in args and args.get("enabled") is not None:
                at.auto_enabled_chk.setChecked(bool(args["enabled"]))
                updated.append("enabled")
            if "pre_join_mins" in args and args.get("pre_join_mins") is not None:
                mins = max(-30, min(30, int(args["pre_join_mins"])))
                idx_mode = at.join_offset_mode.findData("late" if mins < 0 else "early")
                if idx_mode >= 0:
                    at.join_offset_mode.setCurrentIndex(idx_mode)
                at.pre_join_spin.setValue(abs(mins))
                updated.append("pre_join_mins")
            if "disconnect_on_end" in args and args.get("disconnect_on_end") is not None:
                at.disconnect_on_end_chk.setChecked(bool(args["disconnect_on_end"]))
                updated.append("disconnect_on_end")
            if "switch_to_chat" in args and args.get("switch_to_chat") is not None:
                at.switch_to_chat_chk.setChecked(bool(args["switch_to_chat"]))
                updated.append("switch_to_chat")
            refresh_started = False
            if args.get("refresh_courses"):
                if at._vadana_client and at._vadana_client.logged_in:
                    at._refresh_courses()
                    refresh_started = True
                    updated.append("refresh_courses")
                else:
                    return {"ok": False, "error": "Not logged into Vadana yet; please log in on the Automation tab first.", "updated": updated}
            if updated:
                self._persist_settings()
            return {"ok": True, "updated": updated, "refresh_started": refresh_started}

        if name == "list_available_quizzes":
            quizzes = self.quizzes_tab.get_quizzes_snapshot() if hasattr(self, "quizzes_tab") else []
            return {
                "quizzes": quizzes,
                "active_exam_in_progress": self.quizzes_tab.has_active_attempt() if hasattr(self, "quizzes_tab") else False,
            }

        if name == "get_active_exam_status":
            if not hasattr(self, "quizzes_tab"):
                return {"ok": False, "error": "Quizzes tab is unavailable."}
            status = self.quizzes_tab.get_observer_status()
            in_app = bool(status.get("active_exam_in_progress"))
            has_embedded_img = bool(status.get("current_question_has_image"))
            raw_inc = args.get("include_image")
            # Text-first for in-app exams: do NOT send screenshots unless explicitly requested or question has an embedded figure.
            if raw_inc is None:
                want_img = (not in_app) or has_embedded_img
            else:
                want_img = bool(raw_inc)
            if want_img:
                target = str(args.get("target") or "auto")
                if in_app and has_embedded_img and target != "screen":
                    emb = self.quizzes_tab.get_embedded_question_image_bytes()
                    if emb:
                        status["image_captured"] = True
                        status["capture_source"] = "embedded_question_image"
                        status["__realtime_video_jpeg_b64__"] = base64.b64encode(emb).decode("ascii")
                        status["__realtime_video_mime__"] = "image/jpeg"
                    else:
                        snap = self._capture_exam_or_screen_snapshot(target=target)
                        if snap.get("ok") and snap.get("jpeg_b64"):
                            status["image_captured"] = True
                            status["capture_source"] = snap.get("capture_source")
                            status["__realtime_video_jpeg_b64__"] = snap["jpeg_b64"]
                            status["__realtime_video_mime__"] = "image/jpeg"
                else:
                    snap = self._capture_exam_or_screen_snapshot(target=target)
                    if snap.get("ok") and snap.get("jpeg_b64"):
                        status["image_captured"] = True
                        status["capture_source"] = snap.get("capture_source")
                        status["image_size"] = f"{snap.get('width')}x{snap.get('height')}"
                        status["__realtime_video_jpeg_b64__"] = snap["jpeg_b64"]
                        status["__realtime_video_mime__"] = "image/jpeg"
                    else:
                        status["image_captured"] = False
                        status["image_error"] = snap.get("error", "Capture failed")
            else:
                status["image_captured"] = False
                status["input_mode"] = "extracted_text"
            return status

        if name == "capture_exam_question_image":
            target = str(args.get("target") or "auto")
            snap = self._capture_exam_or_screen_snapshot(target=target)
            if not snap.get("ok") or not snap.get("jpeg_b64"):
                return {"ok": False, "error": str(snap.get("error") or "Failed to capture exam image.")}
            res: Dict[str, Any] = {
                "ok": True,
                "image_captured": True,
                "capture_source": snap.get("capture_source"),
                "image_size": f"{snap.get('width')}x{snap.get('height')}",
                "__realtime_video_jpeg_b64__": snap["jpeg_b64"],
                "__realtime_video_mime__": "image/jpeg",
            }
            if hasattr(self, "quizzes_tab") and self.quizzes_tab.has_active_attempt():
                obs = self.quizzes_tab.get_observer_status()
                res["exam_title"] = obs.get("exam_title", "")
                res["current_question_number"] = obs.get("current_question_number", 0)
                res["total_questions"] = obs.get("total_questions", 0)
                res["remaining_time_formatted"] = obs.get("remaining_time_formatted", "")
                res["gemini_answer_control_enabled"] = obs.get("gemini_answer_control_enabled", False)
                res["gemini_auto_approve_enabled"] = obs.get("gemini_auto_approve_enabled", False)
                if "current_question_title" in obs:
                    res["current_question_title"] = obs["current_question_title"]
                    res["current_question_has_image"] = obs.get("current_question_has_image", False)
                if "current_question_options" in obs:
                    res["current_question_options"] = obs["current_question_options"]
                if "current_question_prompt" in obs:
                    res["current_question_prompt"] = obs["current_question_prompt"]
                if "control_status_notice" in obs:
                    res["control_status_notice"] = obs["control_status_notice"]
            return res

        if name == "select_exam_option":
            if not hasattr(self, "quizzes_tab"):
                return {"ok": False, "error": "Quizzes tab is unavailable."}
            raw_qnum = args.get("question_number")
            q_num_arg: Optional[int] = None
            if raw_qnum is not None and str(raw_qnum).strip() != "":
                try:
                    q_num_arg = int(raw_qnum)
                except Exception:
                    q_num_arg = None
            raw_num = args.get("option_number")
            opt_num: Optional[int] = None
            if raw_num is not None and str(raw_num).strip() != "":
                try:
                    opt_num = int(raw_num)
                except Exception:
                    opt_num = None
            raw_go_next = args.get("go_next")
            go_next_arg: Optional[bool] = None if raw_go_next is None else bool(raw_go_next)
            res_sel = self.quizzes_tab.request_gemini_exam_option(
                question_number=q_num_arg,
                option_number=opt_num,
                option_id=str(args.get("option_id") or ""),
                option_text=str(args.get("option_text") or ""),
                save_option=bool(args.get("save_option", True)),
                go_next=go_next_arg,
                clear_selection=bool(args.get("clear_selection", False)),
                reason=str(args.get("reason") or ""),
            )
            # Text-first: only attach an image if the next question genuinely has an embedded figure image.
            if (
                res_sel.get("ok")
                and res_sel.get("moved_to_next")
                and res_sel.get("current_view") == "in_exam"
                and res_sel.get("next_question_has_image")
            ):
                emb = self.quizzes_tab.get_embedded_question_image_bytes()
                if emb:
                    res_sel["next_image_captured"] = True
                    res_sel["__realtime_video_jpeg_b64__"] = base64.b64encode(emb).decode("ascii")
                    res_sel["__realtime_video_mime__"] = "image/jpeg"
                else:
                    snap = self._capture_exam_or_screen_snapshot(target="exam_question")
                    if snap.get("ok") and snap.get("jpeg_b64"):
                        res_sel["next_image_captured"] = True
                        res_sel["__realtime_video_jpeg_b64__"] = snap["jpeg_b64"]
                        res_sel["__realtime_video_mime__"] = "image/jpeg"
            return res_sel

        if name == "navigate_exam_question":
            if not hasattr(self, "quizzes_tab"):
                return {"ok": False, "error": "Quizzes tab is unavailable."}
            raw_qnum = args.get("question_number")
            q_num_arg = None
            if raw_qnum is not None and str(raw_qnum).strip() != "":
                try:
                    q_num_arg = int(raw_qnum)
                except Exception:
                    q_num_arg = None
            res_nav = self.quizzes_tab.request_gemini_exam_navigation(
                direction=str(args.get("direction") or ""),
                reason=str(args.get("reason") or ""),
                question_number=q_num_arg,
                allow_skip_unanswered=bool(args.get("allow_skip_unanswered", False)),
            )
            if (
                res_nav.get("ok")
                and res_nav.get("status") == "executed"
                and res_nav.get("current_view") == "in_exam"
                and res_nav.get("current_question_has_image")
            ):
                emb = self.quizzes_tab.get_embedded_question_image_bytes()
                if emb:
                    res_nav["image_captured"] = True
                    res_nav["__realtime_video_jpeg_b64__"] = base64.b64encode(emb).decode("ascii")
                    res_nav["__realtime_video_mime__"] = "image/jpeg"
            return res_nav

        if name == "confirm_exam_action":
            if not hasattr(self, "quizzes_tab"):
                return {"ok": False, "error": "Quizzes tab is unavailable."}
            res_cf = self.quizzes_tab.resolve_pending_gemini_action(
                approve=bool(args.get("approve", False)),
                request_id=str(args.get("request_id") or ""),
                source="gemini",
            )
            if res_cf.get("ok") and res_cf.get("status") == "executed":
                self._append_log("info", f"دستیار جمنای با تأیید کاربر اقدام آزمون ({res_cf.get('action')}) را اجرا کرد.")
                if (
                    (res_cf.get("moved_to_next") or res_cf.get("action") == "navigate")
                    and res_cf.get("current_view") == "in_exam"
                    and (res_cf.get("next_question_has_image") or res_cf.get("current_question_has_image"))
                ):
                    emb = self.quizzes_tab.get_embedded_question_image_bytes()
                    if emb:
                        res_cf["next_image_captured"] = True
                        res_cf["__realtime_video_jpeg_b64__"] = base64.b64encode(emb).decode("ascii")
                        res_cf["__realtime_video_mime__"] = "image/jpeg"
            return res_cf

        if name == "scan_available_quizzes":
            if not hasattr(self, "quizzes_tab"):
                return {"ok": False, "error": "Quizzes tab is unavailable."}
            if self.quizzes_tab.has_active_attempt():
                return {"ok": False, "error": "An active exam attempt is currently in progress."}
            ctx = self.automation_tab.get_quiz_credentials_context() if hasattr(self, "automation_tab") else {}
            if not ctx.get("courses") and not (ctx.get("term_url") and ctx.get("student_id") and ctx.get("password")):
                return {"ok": False, "error": "Please log in to Vadana on the Automation tab first."}
            self.quizzes_tab.scan_quizzes()
            return {"ok": True, "message": "Quiz list scan started."}

        if name == "get_quiz_history_and_answers":
            query = str(args.get("query") or "")
            try:
                limit = max(1, min(10, int(args.get("limit") or 5)))
            except Exception:
                limit = 5
            attempts = self.quizzes_tab.history.search_attempts(query=query, limit=limit) if hasattr(self, "quizzes_tab") else []
            result: Dict[str, Any] = {
                "completed_attempts": attempts,
                "note": (
                    "Only completed/submitted quiz attempts are included; active unsubmitted exams are excluded."
                    if (hasattr(self, "quizzes_tab") and self.quizzes_tab.has_active_attempt())
                    else "Contains completed/submitted quiz attempts with student answers for review."
                ),
            }
            if not attempts:
                result["hint"] = "No completed quiz attempts have been submitted in the app yet."
            return result

        if name == "get_bot_reports":
            if not hasattr(self, "reports_tab"):
                return {"ok": False, "error": "Reports tab is unavailable."}
            try:
                limit = max(1, min(30, int(args.get("limit") or 10)))
            except Exception:
                limit = 10
            query = str(args.get("query") or "").strip().lower()
            now_ep = self.automation_tab.current_iran_now().timestamp() if hasattr(self, "automation_tab") else time.time()
            self.reports_tab.store.load()
            stats = self.reports_tab.store.compute_stats(now_epoch=now_ep)
            sessions_out = []
            for s in self.reports_tab.store.sessions:
                if query:
                    hay = f"{s.get('display_title', '')} {s.get('room_title', '')} {s.get('jalali_full', '')} {s.get('jalali_num', '')}".lower()
                    if query not in hay:
                        continue
                dur_s = (
                    max(0.0, now_ep - float(s.get("join_epoch") or now_ep))
                    if s.get("status") == "active"
                    else float(s.get("duration_secs") or 0.0)
                )
                sessions_out.append({
                    "account_label": s.get("account_label") or "",
                    "title": s.get("display_title") or s.get("room_title") or "",
                    "entry_mode": s.get("entry_mode"),
                    "status": s.get("status"),
                    "date_jalali": s.get("jalali_full"),
                    "join_time": s.get("join_time"),
                    "leave_time": s.get("leave_time"),
                    "duration_seconds": int(round(dur_s)),
                    "leave_reason": s.get("leave_reason", ""),
                    "received_count": s.get("received_count", 0),
                    "peak_users": s.get("peak_users", 0),
                    "sent_messages": s.get("sent_messages") or [],
                })
                if len(sessions_out) >= limit:
                    break
            return {"stats": stats, "sessions": sessions_out}

        if name == "get_progress_overview":
            quiz_summary = (
                self.quizzes_tab.history.summarize_progress()
                if hasattr(self, "quizzes_tab")
                else {"total_completed_quizzes": 0, "courses": []}
            )
            attendance_by_course: Dict[str, Dict[str, Any]] = {}
            if hasattr(self, "reports_tab"):
                for s in self.reports_tab.store.sessions:
                    cname = str(s.get("display_title") or s.get("room_title") or "سایر").strip()
                    ent = attendance_by_course.setdefault(cname, {"sessions": 0, "total_duration_seconds": 0.0, "bot_messages": 0})
                    ent["sessions"] += 1
                    ent["total_duration_seconds"] += float(s.get("duration_secs") or 0.0)
                    ent["bot_messages"] += sum(1 for m in (s.get("sent_messages") or []) if m.get("kind") in ("auto_repeat", "greeting"))
            return {
                "quiz_progress": quiz_summary,
                "class_attendance": attendance_by_course,
            }

        if name == "get_system_logs":
            try:
                limit = max(1, min(100, int(args.get("limit") or 30)))
            except Exception:
                limit = 30
            raw_lines = [self._sanitize_text_for_ai(ln) for ln in self.sys_log.toPlainText().splitlines() if ln.strip()]
            return {"logs": raw_lines[-limit:], "total_lines": len(raw_lines)}

        return {"error": f"Unknown tool: {name}"}

    def _get_gemini_config(self) -> Dict[str, Any]:
        return {
            "api_key": self.gemini_key_edit.text().strip() if hasattr(self, "gemini_key_edit") else "",
            "model": str(self.gemini_model_combo.currentData() or "gemini-live-1"),
            "voice": str(self.gemini_voice_combo.currentData() or "Fola"),
            "thinking_level": str(self.gemini_thinking_combo.currentData() or DEFAULT_THINKING_LEVEL),
            "system_instruction": self.gemini_sys_edit.text().strip() or DEFAULT_SYSTEM_INSTRUCTION,
            "require_vpn": self.gemini_require_vpn_chk.isChecked(),
        }

    def _persist_settings(self, *, force: bool = False) -> None:
        if not force and (not getattr(self, "_ui_ready", False) or getattr(self, "_syncing", False)):
            return
        self.settings = self._collect_settings()
        save_settings(self.settings)

    # ------------------------------------------------------------------ Synced Controls
    def _sync_repeat_enabled(self) -> None:
        on = self.repeat_chk.isChecked()
        for w in (
            self.repeat_count_spin, self.repeat_window_spin, self.repeat_cooldown_spin, self.repeat_distinct_chk,
            self.q_rep_count, self.q_rep_win, self.q_rep_cd, self.q_rep_dist,
        ):
            w.setEnabled(on)

    def _push_repeat_to_worker(self) -> None:
        self._sync_repeat_enabled()
        acc = self._cur_acc
        acc.auto_repeat = self.repeat_chk.isChecked()
        acc.repeat_count = self.repeat_count_spin.value()
        acc.repeat_window = self.repeat_window_spin.value()
        acc.repeat_cooldown = self.repeat_cooldown_spin.value()
        acc.repeat_distinct_users = self.repeat_distinct_chk.isChecked()
        if acc.worker is not None:
            acc.worker.set_auto_repeat(
                enabled=acc.auto_repeat,
                threshold=acc.repeat_count,
                window_seconds=float(acc.repeat_window),
                cooldown_seconds=float(acc.repeat_cooldown),
                distinct_users=acc.repeat_distinct_users,
            )
        self._persist_settings()
        self._update_chat_bot_chip()

    def _on_quick_repeat_changed(self, *_: Any) -> None:
        if self._syncing:
            return
        sender = self.sender()
        self._syncing = True
        try:
            self.repeat_chk.setChecked(self.q_repeat_chk.isChecked())
            self.repeat_count_spin.setValue(self.q_rep_count.value())
            self.repeat_window_spin.setValue(self.q_rep_win.value())
            self.repeat_cooldown_spin.setValue(self.q_rep_cd.value())
            self.repeat_distinct_chk.setChecked(self.q_rep_dist.isChecked())
        finally:
            self._syncing = False
        self._push_repeat_to_worker()
        if sender is self.q_repeat_chk:
            on = self.q_repeat_chk.isChecked()
            self.show_toast("ربات پیام خودکار روشن و ذخیره شد" if on else "ربات پیام خودکار خاموش شد", "success" if on else "info")
        elif sender is self.q_rep_dist:
            on = self.q_rep_dist.isChecked()
            self.show_toast("فیلتر فقط کاربران مختلف فعال شد" if on else "فیلتر فقط کاربران مختلف غیرفعال شد", "success" if on else "info")

    def _on_main_repeat_changed(self, *_: Any) -> None:
        if self._syncing:
            return
        sender = self.sender()
        self._syncing = True
        try:
            self.q_repeat_chk.setChecked(self.repeat_chk.isChecked())
            self.q_rep_count.setValue(self.repeat_count_spin.value())
            self.q_rep_win.setValue(self.repeat_window_spin.value())
            self.q_rep_cd.setValue(self.repeat_cooldown_spin.value())
            self.q_rep_dist.setChecked(self.repeat_distinct_chk.isChecked())
        finally:
            self._syncing = False
        self._push_repeat_to_worker()
        if sender is self.repeat_chk:
            on = self.repeat_chk.isChecked()
            self.show_toast("ربات پیام خودکار روشن و ذخیره شد" if on else "ربات پیام خودکار خاموش شد", "success" if on else "info")
        elif sender is self.repeat_distinct_chk:
            on = self.repeat_distinct_chk.isChecked()
            self.show_toast("فیلتر فقط کاربران مختلف فعال شد" if on else "فیلتر فقط کاربران مختلف غیرفعال شد", "success" if on else "info")

    def _current_session_hash(self) -> Optional[str]:
        raw_url = self.url_edit.text().strip()
        if not raw_url:
            return None
        try:
            host, path, session = parse_room_url(raw_url, override_session=self.session_edit.text().strip() or None)
            return make_session_hash(host, path, session)
        except Exception:
            return None

    def _sync_greeting_ui(self) -> None:
        acc = self._cur_acc
        on = self.greeting_chk.isChecked()
        self.greeting_edit.setEnabled(on)
        self.q_greet_edit.setEnabled(on)
        sh = self._current_session_hash()
        already = bool(sh and sh in acc.greeted_hashes)
        self.reset_greeting_btn.setVisible(already)
        if not on:
            short, full = "غیرفعال", "وضعیت: غیرفعال"
        elif already:
            short, full = "ارسال‌شده برای این سشن", "✓ پیام ورود قبلاً برای این سشن ارسال شده است"
        else:
            short, full = "ارسال خودکار پس از ورود", "● آماده ارسال در اولین ورود به این سشن"
        self.q_greet_sub.setText(short)
        self.greeting_status_lbl.setText(full)

    def _on_quick_greet_changed(self, *_: Any) -> None:
        if self._syncing:
            return
        sender = self.sender()
        self._syncing = True
        try:
            self.greeting_chk.setChecked(self.q_greet_chk.isChecked())
            self.greeting_edit.setText(self.q_greet_edit.text())
        finally:
            self._syncing = False
        acc = self._cur_acc
        acc.greeting_enabled = self.greeting_chk.isChecked()
        acc.greeting_text = self.greeting_edit.text().strip()
        self._sync_greeting_ui()
        if acc.worker is not None:
            acc.worker.set_greeting(acc.greeting_enabled, acc.greeting_text)
        self._persist_settings()
        self._update_chat_bot_chip()
        if sender is self.q_greet_chk:
            on = acc.greeting_enabled
            self.show_toast("پیام ورود خودکار روشن و ذخیره شد" if on else "پیام ورود خودکار خاموش شد", "success" if on else "info")

    def _on_main_greet_changed(self, *_: Any) -> None:
        if self._syncing:
            return
        sender = self.sender()
        self._syncing = True
        try:
            self.q_greet_chk.setChecked(self.greeting_chk.isChecked())
            self.q_greet_edit.setText(self.greeting_edit.text())
        finally:
            self._syncing = False
        acc = self._cur_acc
        acc.greeting_enabled = self.greeting_chk.isChecked()
        acc.greeting_text = self.greeting_edit.text().strip()
        self._sync_greeting_ui()
        if acc.worker is not None:
            acc.worker.set_greeting(acc.greeting_enabled, acc.greeting_text)
        self._persist_settings()
        self._update_chat_bot_chip()
        if sender is self.greeting_chk:
            on = acc.greeting_enabled
            self.show_toast("پیام ورود خودکار روشن و ذخیره شد" if on else "پیام ورود خودکار خاموش شد", "success" if on else "info")

    def _reset_greeting_for_current_session(self) -> None:
        acc = self._cur_acc
        sh = self._current_session_hash()
        if sh and sh in acc.greeted_hashes:
            acc.greeted_hashes = [h for h in acc.greeted_hashes if h != sh]
            self._persist_settings()
        if acc.worker is not None and acc.worker._watcher is not None:
            if sh is None or acc.worker._watcher.session_hash == sh:
                acc.worker._watcher.reset_greeting_sent()
        self._sync_greeting_ui()
        self._append_log("info", f"[{acc.label}] سابقه ارسال پیام ورود بازنشانی شد.")
        self.show_toast("سابقه پیام ورود برای این جلسه بازنشانی شد", "success")

    def _on_quick_iface_changed(self, idx: int) -> None:
        if self._syncing or idx < 0:
            return
        self._syncing = True
        try:
            self.iface_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def _on_main_iface_changed(self, idx: int) -> None:
        if self._syncing or idx < 0:
            return
        self._syncing = True
        try:
            self.q_iface_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def _refresh_adapters(self, _checked: bool = False, *, force_refresh: bool = True) -> None:
        """Populate default adapter choices immediately and probe real interfaces off the UI thread."""
        current = self.iface_combo.currentData() or self.settings.get("interface", "__auto__")
        if self.iface_combo.count() == 0:
            self._apply_adapters_list([], desired_selection=str(current or "__auto__"))
        if self._adapter_worker is not None and self._adapter_worker.isRunning():
            return
        w = AdapterRefreshWorker(force_refresh=bool(force_refresh))
        self._adapter_worker = w
        w.loaded.connect(lambda adapters, err, worker=w: self._on_adapters_loaded(worker, adapters, err))
        w.finished.connect(lambda worker=w: self._on_adapter_worker_finished(worker))
        w.start()

    def _apply_adapters_list(self, adapters: List[Dict[str, Any]], desired_selection: str) -> None:
        self._syncing = True
        try:
            for cb in (self.iface_combo, self.q_iface_combo):
                cb.clear()
                cb.addItem("خودکار (مستقیم)", "__auto__")
            for a in adapters:
                short = f"{a['Name']} (مستقیم)" if not a.get("isVirtual") else f"{a['Name']} (مجازی)"
                full = f"{a['Name']} · {a['IPAddress']}" + (" [VPN]" if a.get("isVirtual") else "")
                self.iface_combo.addItem(full, a["Name"])
                self.q_iface_combo.addItem(short, a["Name"])
            self.iface_combo.addItem("بدون بایپس (مسیر پیش‌فرض)", "__none__")
            self.q_iface_combo.addItem("بدون بایپس", "__none__")
            idx = self.iface_combo.findData(desired_selection)
            if idx >= 0:
                self.iface_combo.setCurrentIndex(idx)
                self.q_iface_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def _on_adapters_loaded(self, worker: AdapterRefreshWorker, adapters: List[Dict[str, Any]], err: str) -> None:
        if self._force_quit or worker is not self._adapter_worker:
            return
        if err:
            self._append_log("warn", f"خطا در دریافت کارت‌های شبکه: {err}")
        current = self.iface_combo.currentData() or self.settings.get("interface", "__auto__")
        self._apply_adapters_list(adapters, desired_selection=str(current or "__auto__"))

    def _on_adapter_worker_finished(self, worker: AdapterRefreshWorker) -> None:
        if self._adapter_worker is worker:
            self._adapter_worker = None
        try:
            if worker in self._retiring_adapter_workers:
                self._retiring_adapter_workers.remove(worker)
        except Exception:
            pass
        worker.deleteLater()

    def _shutdown_adapter_workers(self) -> None:
        workers: List[QThread] = []
        if self._adapter_worker is not None:
            workers.append(self._adapter_worker)
        workers.extend(list(self._retiring_adapter_workers))
        for w in workers:
            try:
                if w.isRunning():
                    w.wait(2500)
            except Exception:
                pass

    # ------------------------------------------------------------------ Timer (Per-Account Concurrent)
    def _sync_timer_preview(self) -> None:
        acc = self._cur_acc
        if not self._syncing:
            acc.timer_hours = self.timer_hours_spin.value()
            acc.timer_mins = self.timer_mins_spin.value()
            acc.timer_secs = self.timer_secs_spin.value()
        if acc.connect_deadline is not None:
            return
        total = acc.timer_hours * 3600 + acc.timer_mins * 60 + acc.timer_secs
        self.q_timer_display.setText(format_countdown(total))

    def _on_quick_timer_clicked(self) -> None:
        acc = self._cur_acc
        if acc.connect_deadline is not None:
            self._cancel_connect_timer(log=True, account_id=acc.account_id)
            return
        if not self.url_edit.text().strip():
            self._switch_page(1)
            self.url_edit.setFocus()
            return
        self._toggle_connect_timer()

    def _toggle_connect_timer(self) -> None:
        acc = self._cur_acc
        if acc.connect_deadline is not None:
            self._cancel_connect_timer(log=True, account_id=acc.account_id)
            return
        if acc.is_thread_running():
            QMessageBox.information(self, "متصل هستید", f"حساب «{acc.label}» هم‌اکنون متصل است.")
            return
        self._flush_ui_to_active_account()
        raw_url = acc.url.strip()
        if not raw_url:
            self._switch_page(1)
            QMessageBox.warning(self, "لینک وارد نشده", "لطفاً لینک اتاق Adobe Connect را وارد کنید.")
            self.url_edit.setFocus()
            return
        try:
            parse_room_url(raw_url, override_session=acc.session_override.strip() or None)
        except ValueError as exc:
            self._switch_page(1)
            QMessageBox.warning(self, "ورودی نامعتبر", str(exc))
            return
        if acc.greeting_enabled and not acc.greeting_text.strip():
            QMessageBox.warning(self, "پیام ورود خالی", "پیام ورود فعال است اما متنی وارد نشده است.")
            self.greeting_edit.setFocus()
            return
        total = acc.timer_hours * 3600 + acc.timer_mins * 60 + acc.timer_secs
        if total <= 0:
            self._switch_page(1)
            QMessageBox.warning(self, "زمان نامعتبر", "لطفاً زمانی بیشتر از صفر برای تایمر انتخاب کنید.")
            return
        self._start_connect_timer_for(acc.account_id)

    def _start_connect_timer_for(self, account_id: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        total = acc.timer_hours * 3600 + acc.timer_mins * 60 + acc.timer_secs
        if total <= 0:
            return
        self._persist_settings()
        acc.connect_deadline = time.monotonic() + total
        acc.current_state = "connecting"
        if account_id == self.active_account_id:
            for sp in (self.timer_hours_spin, self.timer_mins_spin, self.timer_secs_spin):
                sp.setEnabled(False)
            self.timer_btn.setText("لغو تایمر")
            self.q_timer_btn.setText("لغو تایمر")
            self.header_timer_pill.setVisible(True)
            self._update_status_visuals("connecting")
        if not self._connect_timer.isActive():
            self._connect_timer.start()
        self._on_connect_timer_tick()
        self._rebuild_account_switchers()
        self._append_log("info", f"[{acc.label}] تایمر اتصال خودکار تنظیم شد: {format_countdown(total)}")

    def _cancel_connect_timer(self, log: bool = False, account_id: Optional[str] = None) -> None:
        target_ids = [account_id] if account_id else list(self._account_order)
        for aid in target_ids:
            acc = self._accounts.get(aid)
            if acc is None:
                continue
            was_active = acc.connect_deadline is not None
            acc.connect_deadline = None
            if aid == self.active_account_id:
                for sp in (self.timer_hours_spin, self.timer_mins_spin, self.timer_secs_spin):
                    sp.setEnabled(True)
                self.timer_btn.setText("شروع تایمر")
                self.q_timer_btn.setText("تنظیم و شروع")
                self.header_timer_pill.setVisible(False)
                self._sync_timer_preview()
            if was_active and not acc.is_thread_running():
                acc.current_state = "disconnected"
                if aid == self.active_account_id:
                    self._update_status_visuals("disconnected")
            if log and was_active:
                self._append_log("warn", f"[{acc.label}] تایمر اتصال خودکار لغو شد.")
        if not any(a.connect_deadline is not None for a in self._accounts.values()):
            self._connect_timer.stop()
        self._rebuild_account_switchers()
        self._update_tray_badge()

    def _on_connect_timer_tick(self) -> None:
        now_m = time.monotonic()
        any_pending = False
        for aid in list(self._account_order):
            acc = self._accounts.get(aid)
            if acc is None or acc.connect_deadline is None:
                continue
            rem = acc.connect_deadline - now_m
            if rem <= 0:
                self._cancel_connect_timer(log=False, account_id=aid)
                self._append_log("info", f"[{acc.label}] زمان تایمر به پایان رسید؛ در حال اتصال خودکار...")
                if (
                    self.notify_chk.isChecked()
                    and QSystemTrayIcon.isSystemTrayAvailable()
                    and (not self.isActiveWindow() or not self.isVisible() or self.isMinimized())
                ):
                    self.tray.showMessage(
                        f"اتصال خودکار ({acc.label})",
                        "زمان تایمر به پایان رسید.",
                        QSystemTrayIcon.MessageIcon.Information,
                        3500,
                    )
                self._connect_account(aid, switch_to_chat=(aid == self.active_account_id))
                continue
            any_pending = True
            if aid == self.active_account_id:
                cd = format_countdown(rem)
                self.q_timer_display.setText(cd)
                self.header_timer_pill.setText(cd)
                self.tray.setToolTip(f"{APP_NAME} ({acc.label}) — اتصال تا {cd} دیگر")
        if not any_pending:
            self._connect_timer.stop()

    # ------------------------------------------------------------------ Actions
    def _paste_url(self) -> None:
        txt = QApplication.clipboard().text().strip()
        if txt:
            self.url_edit.setText(txt)

    def _on_url_changed(self, text: str) -> None:
        raw = text.strip()
        if not self._syncing:
            self._cur_acc.url = raw
        if not raw:
            self.session_hint.setText("")
            self._sync_greeting_ui()
            return
        try:
            url = raw if raw.startswith(("http://", "https://")) else "https://" + raw
            parsed = urllib.parse.urlparse(url)
            sess = (urllib.parse.parse_qs(parsed.query).get("session") or [None])[0]
            if sess:
                masked = sess[:6] + "••••" + sess[-4:] if len(sess) > 12 else "••••"
                self.session_hint.setText(f"✓ سرور: {parsed.netloc}  •  Session: {masked}")
            else:
                self.session_hint.setText(f"⚠ سرور: {parsed.netloc}  •  پارامتر session= پیدا نشد")
        except Exception:
            self.session_hint.setText("")
        self._sync_greeting_ui()

    def _apply_always_on_top(self, enabled: bool) -> None:
        was_vis = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        if was_vis:
            self.show()
            self._apply_window_blur()
        if self._ui_ready and not self._syncing:
            self._persist_settings()
            self.show_toast("پنجره همیشه روی سایر پنجره‌ها فعال شد" if enabled else "حالت همیشه در رو غیرفعال شد", "success" if enabled else "info")

    def _on_sound_toggled(self, enabled: bool) -> None:
        for acc in self._accounts.values():
            if acc.worker is not None:
                acc.worker.set_beep(enabled)
        if self._ui_ready and not self._syncing:
            self._persist_settings()
            self.show_toast("صدای هشدار پیام جدید فعال و ذخیره شد" if enabled else "صدای هشدار پیام جدید غیرفعال شد", "success" if enabled else "info")

    def _on_log_toggled(self, enabled: bool) -> None:
        self.log_path_edit.setEnabled(enabled)
        for acc in self._accounts.values():
            if acc.worker is not None:
                acc.worker.set_log_path(self._log_path_for_account(acc) if enabled else None)
        if self._ui_ready and not self._syncing:
            self._persist_settings()
            self.show_toast("ذخیره خودکار چت‌ها در فایل فعال شد" if enabled else "ذخیره خودکار چت‌ها در فایل غیرفعال شد", "success" if enabled else "info")

    def _choose_log_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "انتخاب فایل ذخیره چت‌ها", self.log_path_edit.text().strip() or str(DEFAULT_LOG_PATH), "Text Files (*.txt)")
        if path:
            self.log_path_edit.setText(path)
            self.log_chk.setChecked(True)
            self._on_log_toggled(True)
            self._persist_settings()

    def _open_log_file(self) -> None:
        p = Path(self.log_path_edit.text().strip() or str(DEFAULT_LOG_PATH))
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            QMessageBox.information(self, "فایل یافت نشد", f"هنوز فایلی در این مسیر ساخته نشده است:\n{p}")

    def _change_font_size(self, delta: int) -> None:
        new_sz = max(8, min(18, int(self.settings.get("font_size", 10)) + delta))
        self.settings["font_size"] = new_sz
        self.font_size_lbl.setText(str(new_sz))
        self.chat_list.doItemsLayout()
        self.chat_list.viewport().update()
        self._persist_settings()

    def _set_filter(self, fid: int) -> None:
        self.active_filter = fid
        for k, btn in self.filter_buttons.items():
            btn.setChecked(k == fid)
        self._rerender_messages()

    def _clear_messages(self) -> None:
        acc = self._cur_acc
        acc.messages.clear()
        acc.total_new_count = 0
        acc.auto_sent_count = 0
        acc.unread_count = 0
        self._rebuild_account_switchers()
        self._update_tray_badge()
        self._update_counts()
        self._rerender_messages()

    def _export_chats(self) -> None:
        visible = self._filtered_messages()
        if not visible:
            QMessageBox.information(self, "خروجی", "پیامی برای ذخیره وجود ندارد.")
            return
        default_name = f"chats_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "ذخیره پیام‌ها (UTF-8)", str(APP_DIR / default_name), "Text Files (*.txt)")
        if not path:
            return
        try:
            lines = [
                f"[{'تاریخچه' if m['is_history'] else 'جدید'}] [{m['when_str']}] [{m['label']}] {m['sender']}: {m['text']}"
                for m in visible
            ]
            Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
            QMessageBox.information(self, "ذخیره شد", f"{len(visible)} پیام ذخیره شد:\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "خطا", str(exc))

    def _send_manual_message(self) -> None:
        text = self.compose_edit.text().strip()
        if not text:
            return
        acc = self._cur_acc
        if acc.worker is None or not acc.is_connected:
            QMessageBox.information(self, "متصل نیستید", f"برای ارسال پیام با «{acc.label}»، ابتدا این اکانت را به اتاق متصل کنید.")
            return
        if acc.worker.send_manual(text):
            self.compose_edit.clear()
            self._append_log("info", f"[{acc.label}] ارسال دستی: «{text}»")
            if hasattr(self, "reports_tab"):
                self.reports_tab.record_message(
                    "manual",
                    text,
                    pod_name=acc.found_pods[0] if acc.found_pods else "",
                    account_id=acc.account_id,
                )
        else:
            QMessageBox.warning(self, "خطای ارسال", "هنوز پاد چتی آماده نیست یا ارتباط قطع شده است.")

    def _show_emoji_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background: {self._t()['popup_bg']}; border: 1px solid {self._t()['btn_border']}; border-radius: 10px; padding: 6px; }}"
            f"QMenu::item {{ padding: 4px 10px; border-radius: 6px; font-size: 15px; }}"
            f"QMenu::item:selected {{ background: {self._t()['btn_hover']}; }}"
        )
        for em in QUICK_EMOJIS:
            act = menu.addAction(em)
            act.triggered.connect(lambda _=False, e=em: self.compose_edit.insert(e))
        menu.exec(self.emoji_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def _copy_bubble_text_only(self, index: QModelIndex) -> None:
        msg = index.data(Qt.ItemDataRole.UserRole)
        if msg:
            QApplication.clipboard().setText(str(msg.get("text") or ""))

    def _show_chat_context_menu(self, pos: QPoint) -> None:
        idx = self.chat_list.indexAt(pos)
        if not idx.isValid():
            return
        msg = idx.data(Qt.ItemDataRole.UserRole)
        if not msg:
            return
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        a_text = menu.addAction("کپی متن پیام")
        a_full = menu.addAction("کپی با نام فرستنده")
        text_val = str(msg.get("text") or "")
        urls = URL_RE.findall(text_val)
        a_url = menu.addAction("باز کردن لینک") if urls else None
        chosen = menu.exec(self.chat_list.viewport().mapToGlobal(pos))
        if chosen == a_text:
            QApplication.clipboard().setText(text_val)
        elif chosen == a_full:
            QApplication.clipboard().setText(f"{msg.get('sender', '')}: {text_val}")
        elif a_url is not None and chosen == a_url:
            QDesktopServices.openUrl(QUrl(urls[0]))

    # ------------------------------------------------------------------ Connection (Simultaneous Multi-Account)
    def _toggle_connection(self) -> None:
        acc = self._cur_acc
        if acc.is_thread_running():
            self._disconnect_account(acc.account_id, manual=True)
        else:
            self._connect_account(acc.account_id, switch_to_chat=True)

    def _connect(
        self,
        switch_to_chat: bool = True,
        entry_mode: str = "manual",
        course_title: str = "",
    ) -> None:
        self._connect_account(
            self.active_account_id,
            switch_to_chat=switch_to_chat,
            entry_mode=entry_mode,
            course_title=course_title,
        )

    def _connect_account(
        self,
        account_id: str,
        switch_to_chat: bool = True,
        entry_mode: str = "manual",
        course_title: str = "",
    ) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        is_active_view = account_id == self.active_account_id
        if is_active_view:
            self._flush_ui_to_active_account()
        raw_url = acc.url.strip()
        if not raw_url:
            if is_active_view and entry_mode == "manual":
                self._switch_page(1)
                QMessageBox.warning(self, "لینک وارد نشده", f"لطفاً لینک اتاق Adobe Connect برای «{acc.label}» را وارد کنید.")
                self.url_edit.setFocus()
            else:
                self._append_log("warn", f"[{acc.label}] لینک اتاق وارد نشده است.")
            return
        sess_override = acc.session_override.strip()
        try:
            host, path, session = parse_room_url(raw_url, override_session=sess_override or None)
        except ValueError as exc:
            if is_active_view and entry_mode == "manual":
                self._switch_page(1)
                QMessageBox.warning(self, "ورودی نامعتبر", str(exc))
            else:
                self._append_log("error", f"[{acc.label}] لینک نامعتبر: {exc}")
            return

        if acc.connect_deadline is not None:
            self._cancel_connect_timer(log=False, account_id=account_id)

        self._persist_settings()
        acc.found_pods.clear()
        acc.found_share_pods.clear()
        acc.share_status = {}
        acc.voice_speakers.clear()
        acc.voice_live_activity.clear()
        acc.online_users_count = 0
        if course_title:
            acc.room_title = course_title
        if is_active_view:
            self._update_counts()

        log_path = self._log_path_for_account(acc)
        greeting_already_sent = make_session_hash(host, path, session) in acc.greeted_hashes
        run_id = uuid.uuid4().hex[:10]
        acc.run_id = run_id

        th = QThread(self)
        wk = WatcherWorker(
            account_id=account_id,
            run_id=run_id,
            raw_url=raw_url,
            session_override=sess_override,
            interface_choice=self.iface_combo.currentData() or "__auto__",
            history_count=self.history_spin.value(),
            beep=self.sound_chk.isChecked(),
            log_path=log_path,
            auto_reconnect=self.reconnect_chk.isChecked(),
            debug=self.debug_chk.isChecked(),
            auto_repeat=acc.auto_repeat,
            repeat_count=acc.repeat_count,
            repeat_window=float(acc.repeat_window),
            repeat_cooldown=float(acc.repeat_cooldown),
            repeat_distinct_users=acc.repeat_distinct_users,
            greeting_enabled=acc.greeting_enabled,
            greeting_text=acc.greeting_text.strip(),
            greeting_already_sent=greeting_already_sent,
            receive_screen_share=bool(self.settings.get("receive_screen_share", True)),
            receive_voice=bool(self.settings.get("voice_enabled", True)),
            on_audio_pcm=(self.audio_mixer.push_pcm if self.audio_mixer is not None else None),
        )
        acc.thread = th
        acc.worker = wk
        wk.moveToThread(th)
        th.started.connect(wk.run)
        wk.event_received.connect(self._handle_worker_event)
        wk.finished.connect(self._on_worker_finished)
        wk.finished.connect(th.quit)
        th.finished.connect(lambda aid=account_id, rid=run_id, t_obj=th, w_obj=wk: self._cleanup_thread(aid, rid, t_obj, w_obj))

        acc.pending_leave_reason = ""
        acc.last_reported_status = ""
        acc.entry_mode = entry_mode
        acc.repeat_live_status = {}
        now_iran = self.automation_tab.current_iran_now() if hasattr(self, "automation_tab") else datetime.now()
        acc.history_session_id = self.chat_history.start_or_resume_session(
            account_id,
            room_title=acc.room_title,
            course_title=course_title,
            host=host,
            jalali_date=format_jalali_numeric(now_iran),
            time_str=now_iran.strftime("%H:%M:%S"),
        )
        if hasattr(self, "reports_tab"):
            self.reports_tab.start_session(
                entry_mode=entry_mode,
                course_title=course_title,
                host=host,
                account_id=account_id,
                account_label=acc.label,
            )

        acc.is_connecting = True
        acc.current_state = "connecting"
        if is_active_view:
            self._sync_active_account_chrome()
            if switch_to_chat:
                self._switch_page(0)
        else:
            self._rebuild_account_switchers()
            self._update_tray_badge()
        if hasattr(self, "automation_tab") and self.automation_tab._sub_pages.currentIndex() == 3:
            self.automation_tab.refresh_all_accounts_overview()
        th.start()

    def _disconnect(self, manual: bool = True, reason: str = "") -> None:
        self._disconnect_account(self.active_account_id, manual=manual, reason=reason)

    def _disconnect_account(self, account_id: str, manual: bool = True, reason: str = "") -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        if manual:
            acc.pending_auto_connect_url = ""
            acc.pending_auto_course_title = ""
            acc.pending_leave_reason = reason or "قطع دستی کاربر"
            if hasattr(self, "automation_tab"):
                self.automation_tab.notify_manual_disconnect(account_id)
        elif reason:
            acc.pending_leave_reason = reason
        if acc.worker is not None:
            acc.worker.request_stop()
        if account_id == self.active_account_id:
            self.connect_btn.setEnabled(False)

    def _on_auto_join_class(self, account_id: str, adobe_url: str, course_title: str, _occ_key: str, _end_dt: Any) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        self._append_log("info", f"[{acc.label}] اتوماسیون: اتصال خودکار به «{course_title}»")
        if acc.connect_deadline is not None:
            self._cancel_connect_timer(log=False, account_id=account_id)
        is_active_view = account_id == self.active_account_id
        switch = (
            is_active_view
            and (self.automation_tab.should_switch_to_chat(account_id) if hasattr(self, "automation_tab") else True)
        )
        # Only restart THIS account's connection if it was in a previous class; NEVER touch other accounts!
        if acc.is_thread_running():
            acc.pending_auto_connect_url = adobe_url
            acc.pending_auto_course_title = course_title
            self._disconnect_account(account_id, manual=False, reason="جابه‌جایی به کلاس بعدی")
            return
        acc.url = adobe_url
        acc.session_override = ""
        if is_active_view:
            self._syncing = True
            try:
                self.url_edit.setText(adobe_url)
                self.session_edit.clear()
            finally:
                self._syncing = False
            self._on_url_changed(adobe_url)
        self._connect_account(account_id, switch_to_chat=switch, entry_mode="auto", course_title=course_title)

    def _on_auto_leave_class(self, account_id: str, course_title: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        self._append_log("info", f"[{acc.label}] اتوماسیون: پایان کلاس «{course_title}» و قطع اتصال خودکار")
        acc.pending_auto_connect_url = ""
        acc.pending_auto_course_title = ""
        if acc.is_thread_running():
            self._disconnect_account(account_id, manual=False, reason="پایان زمان کلاس")

    def _on_auto_status_changed(self, _state: str, tooltip: str) -> None:
        if 2 in self._nav_page_ids:
            idx = self._nav_page_ids.index(2)
            if idx < len(self.nav_buttons):
                self.nav_buttons[idx].setToolTip(tooltip)

    def _on_auto_notify(self, title: str, body: str) -> None:
        if self.notify_chk.isChecked() and QSystemTrayIcon.isSystemTrayAvailable():
            icon_kind = (
                QSystemTrayIcon.MessageIcon.Warning
                if ("ناموفق" in title or "خطا" in title)
                else QSystemTrayIcon.MessageIcon.Information
            )
            self.tray.showMessage(title, body, icon_kind, 5500)

    def _on_auto_live_status_changed(self, account_id: str, payload: Dict[str, Any]) -> None:
        acc = self._accounts.get(account_id)
        if acc is not None:
            acc.auto_live_status = dict(payload or {})
        if account_id == self.active_account_id:
            self._sync_chat_auto_strip()

    def _sync_chat_auto_strip(self) -> None:
        if not hasattr(self, "chat_auto_strip"):
            return
        acc = self._cur_acc
        st = acc.auto_live_status or {}
        phase = str(st.get("phase") or "off")
        enabled = bool(st.get("enabled"))
        if not enabled or phase in ("off", "waiting", "connected"):
            self.chat_auto_strip.setVisible(False)
            return
        t = self._t()
        text = str(st.get("text") or st.get("error") or "").strip()
        retry_s = int(st.get("retry_secs") or 0)
        if phase == "failed":
            fg, bg, brd = t["danger_soft"], t["danger_bg"], t["danger_border"]
            prefix = "✗ ورود خودکار ناموفق:"
        elif phase == "not_open":
            fg, bg, brd = t["warn"], t["warn_bg"], t["warn_border"]
            prefix = "⏳ ورود خودکار:"
        else:
            fg, bg, brd = t["accent_soft"], t["accent_bg"], t["accent_border"]
            prefix = "⚡ ورود خودکار:"
        extra = f" (تلاش بعدی تا {retry_s}ث)" if retry_s > 0 and phase in ("failed", "not_open") else ""
        self.chat_auto_lbl.setText(f"{prefix} {text}{extra}")
        self.chat_auto_lbl.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {brd}; border-radius: 8px; "
            f"padding: 4px 10px; font-size: 11.5px; font-weight: 600; color: {fg};"
        )
        self.chat_auto_strip.setVisible(True)

    def _update_chat_bot_chip(self) -> None:
        if not hasattr(self, "chat_bot_chip"):
            return
        acc = self._cur_acc
        t = self._t()
        rep_on = acc.auto_repeat
        gr_on = acc.greeting_enabled and bool(acc.greeting_text.strip())
        rs = acc.repeat_live_status or {}
        rstate = str(rs.get("state") or "")
        # Sync sleek minimal 1-row Quick Bot strip inside Live Chat
        if hasattr(self, "min_repeat_chk"):
            self._syncing = True
            try:
                self.min_repeat_chk.setChecked(rep_on)
                self.min_greet_chk.setChecked(acc.greeting_enabled)
            finally:
                self._syncing = False
            if rep_on:
                if rstate == "counting":
                    cnt = int(rs.get("count") or 0)
                    thr = int(rs.get("threshold") or acc.repeat_count)
                    txt = str(rs.get("text") or "")[:12]
                    self.min_repeat_meta.setText(f"(«{txt}» {cnt}/{thr})")
                elif rstate == "cooldown" and int(rs.get("cooldown_remaining") or 0) > 0:
                    self.min_repeat_meta.setText(f"(مکث {int(rs['cooldown_remaining'])}ث)")
                else:
                    self.min_repeat_meta.setText(f"({acc.repeat_count} تکرار در {acc.repeat_window}ث)")
            else:
                self.min_repeat_meta.setText("(خاموش)")

        if not rep_on and not gr_on:
            self.chat_bot_chip.setText("🤖 پیام خودکار: خاموش")
            self.chat_bot_chip.setStyleSheet("")
            return
        if rep_on and rstate == "counting":
            cnt = int(rs.get("count") or 0)
            thr = int(rs.get("threshold") or acc.repeat_count)
            txt = str(rs.get("text") or "")[:14]
            label = f"🤖 تکرار «{txt}»: {cnt}/{thr}"
        elif rep_on and rstate == "cooldown" and int(rs.get("cooldown_remaining") or 0) > 0:
            label = f"⏳ مکث ربات: {int(rs['cooldown_remaining'])}ث"
        elif rep_on and gr_on:
            label = f"🤖 تکرار ({acc.repeat_count}×) + ورود"
        elif rep_on:
            label = f"🤖 تکرار خودکار ({acc.repeat_count}×)"
        else:
            label = "👋 پیام ورود: فعال"
        self.chat_bot_chip.setText(label)
        self.chat_bot_chip.setStyleSheet(
            f"QPushButton {{ background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
            f"border-radius: 9px; padding: 2px 10px; font-size: 11px; font-weight: 700; color: {t['accent_soft']}; }}"
        )

    def _on_chat_scroll_changed(self, value: int) -> None:
        sb = self.chat_list.verticalScrollBar()
        at_bottom = sb.maximum() <= 0 or value >= sb.maximum() - 45
        self._chat_pinned_to_bottom = at_bottom
        if hasattr(self, "scroll_bottom_btn"):
            self.scroll_bottom_btn.setVisible((not at_bottom) and self.chat_model.rowCount() > 0)

    def _scroll_chat_to_bottom(self, *, force: bool = False) -> None:
        if not force and not self._chat_pinned_to_bottom:
            return
        if self.chat_model.rowCount() <= 0:
            if hasattr(self, "scroll_bottom_btn"):
                self.scroll_bottom_btn.setVisible(False)
            return
        self._chat_pinned_to_bottom = True
        if hasattr(self, "scroll_bottom_btn"):
            self.scroll_bottom_btn.setVisible(False)

        def _do_scroll() -> None:
            if not self.chat_list.isVisible() or self.chat_model.rowCount() <= 0:
                return
            self.chat_list.doItemsLayout()
            self.chat_list.scrollToBottom()
            sb = self.chat_list.verticalScrollBar()
            sb.setValue(sb.maximum())

        _do_scroll()
        QTimer.singleShot(0, _do_scroll)
        QTimer.singleShot(50, _do_scroll)

    def _open_old_chats_dialog(self) -> None:
        acc = self._cur_acc
        sessions = self.chat_history.get_sessions(acc.account_id)
        t = self._t()
        dlg = QDialog(self)
        dlg.setWindowTitle(f"چت‌های قدیمی — {acc.label}")
        dlg.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        dlg.resize(740, 520)
        bg = "#121212" if self.theme_name == "dark" else "#F8FAFC"
        dlg.setStyleSheet(
            f"QDialog {{ background-color: {bg}; color: {t['text']}; }}"
            f"QListWidget, QTextBrowser {{ background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; border-radius: 10px; color: {t['text']}; padding: 6px; }}"
            f"QPushButton {{ background-color: {t['btn_bg']}; border: 1px solid {t['btn_border']}; border-radius: 8px; padding: 5px 12px; color: {t['text']}; }}"
        )
        root = QVBoxLayout(dlg)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        hl = QLabel(f"تاریخچه جلسات چت ذخیره‌شده ({len(sessions)} جلسه)")
        hl.setStyleSheet("font-size: 14px; font-weight: 700;")
        load_btn = QPushButton("نمایش این جلسه در چت اصلی")
        clr_btn = QPushButton("پاک کردن کل تاریخچه")
        hdr.addWidget(hl, 1)
        hdr.addWidget(load_btn)
        hdr.addWidget(clr_btn)
        root.addLayout(hdr)

        body = QHBoxLayout()
        body.setSpacing(10)
        sess_list = QListWidget()
        sess_list.setFixedWidth(250)
        preview = QTextBrowser()
        body.addWidget(sess_list)
        body.addWidget(preview, 1)
        root.addLayout(body, 1)

        if not sessions:
            preview.setPlainText("هنوز تاریخچه چتی برای این اکانت ذخیره نشده است. با ورود به کلاس، پیام‌ها خودکار ذخیره می‌شوند.")
            load_btn.setEnabled(False)
            clr_btn.setEnabled(False)
        else:
            for s in sessions:
                item_lbl = f"{s['title']}\n{s['jalali_date']} • {s['started_at']} ({s['message_count']} پیام)"
                li = QListWidgetItem(item_lbl)
                li.setData(Qt.ItemDataRole.UserRole, s["id"])
                sess_list.addItem(li)

            def _render_selected(row: int) -> None:
                if row < 0 or row >= sess_list.count():
                    return
                sid = str(sess_list.item(row).data(Qt.ItemDataRole.UserRole) or "")
                msgs = self.chat_history.get_session_messages(acc.account_id, sid)
                lines = []
                for m in msgs:
                    snd = html.escape(str(m.get("sender") or ""))
                    txt = html.escape(str(m.get("text") or ""))
                    tm = html.escape(str(m.get("when_str") or ""))
                    lines.append(f'<div style="margin-bottom:6px;"><span style="color:#94A3B8">[{tm}]</span> <b>{snd}:</b> {txt}</div>')
                preview.setHtml("".join(lines) or "پیامی ثبت نشده است.")

            def _load_into_main() -> None:
                row = sess_list.currentRow()
                if row < 0:
                    return
                sid = str(sess_list.item(row).data(Qt.ItemDataRole.UserRole) or "")
                msgs = self.chat_history.get_session_messages(acc.account_id, sid)
                if msgs:
                    acc.messages = msgs
                    self._rerender_messages()
                    self._update_counts()
                    self._scroll_chat_to_bottom(force=True)
                    dlg.accept()

            def _clear_all() -> None:
                ans = QMessageBox.question(
                    dlg,
                    "پاک کردن تاریخچه چت",
                    "تمام چت‌های قدیمی ذخیره‌شده برای این اکانت پاک شود؟",
                )
                if ans == QMessageBox.StandardButton.Yes:
                    self.chat_history.clear_account_history(acc.account_id)
                    sess_list.clear()
                    preview.setPlainText("تاریخچه چت این اکانت پاک شد.")
                    load_btn.setEnabled(False)
                    clr_btn.setEnabled(False)

            sess_list.currentRowChanged.connect(_render_selected)
            load_btn.clicked.connect(_load_into_main)
            clr_btn.clicked.connect(_clear_all)
            sess_list.setCurrentRow(0)

        dlg.exec()

    def _on_worker_finished(self, account_id: str, run_id: str) -> None:
        acc = self._accounts.get(account_id)
        if acc is None or acc.run_id != run_id:
            return
        if hasattr(self, "reports_tab"):
            self.reports_tab.end_active_session(
                reason=acc.pending_leave_reason or "قطع ارتباط",
                account_id=account_id,
            )
        acc.pending_leave_reason = ""
        acc.is_connected = False
        acc.is_connecting = False
        acc.current_state = "disconnected"
        acc.voice_speakers.clear()
        acc.voice_live_activity.clear()
        acc.mic_state = {}
        acc.my_mic_level = 0.0
        if self.mic_publisher is not None and self.mic_publisher.active_account_id() == account_id:
            self.mic_publisher.stop()
        if self.audio_mixer is not None:
            self.audio_mixer.clear_account(account_id)
        if account_id == self.active_account_id:
            self._sync_active_account_chrome()
        else:
            self._rebuild_account_switchers()
            self._update_tray_badge()
        if hasattr(self, "automation_tab") and self.automation_tab._sub_pages.currentIndex() == 3:
            self.automation_tab.refresh_all_accounts_overview()

    def _cleanup_thread(self, account_id: str, run_id: str, thread_obj: QThread, worker_obj: WatcherWorker) -> None:
        worker_obj.deleteLater()
        thread_obj.deleteLater()
        acc = self._accounts.get(account_id)
        if acc is not None and acc.run_id == run_id:
            if acc.worker is worker_obj:
                acc.worker = None
            if acc.thread is thread_obj:
                acc.thread = None
            if not self._force_quit and acc.pending_auto_connect_url:
                next_url = acc.pending_auto_connect_url
                next_title = acc.pending_auto_course_title
                acc.pending_auto_connect_url = ""
                acc.pending_auto_course_title = ""
                acc.url = next_url
                acc.session_override = ""
                is_active_view = account_id == self.active_account_id
                if is_active_view:
                    self._syncing = True
                    try:
                        self.url_edit.setText(next_url)
                        self.session_edit.clear()
                    finally:
                        self._syncing = False
                    self._on_url_changed(next_url)
                switch = (
                    is_active_view
                    and (self.automation_tab.should_switch_to_chat(account_id) if hasattr(self, "automation_tab") else True)
                )
                self._connect_account(account_id, switch_to_chat=switch, entry_mode="auto", course_title=next_title)
                return

        if self._force_quit and not self._any_account_running():
            QApplication.quit()

    # ------------------------------------------------------------------ Events (100% Isolated Per Account)
    def _handle_worker_event(self, account_id: str, run_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        acc = self._accounts.get(account_id)
        if acc is None or acc.run_id != run_id:
            return
        is_active_view = account_id == self.active_account_id
        tag = f"[{acc.label}] " if len(self._account_order) > 1 else ""

        if event_type == "status":
            state = payload.get("state", "disconnected")
            acc.is_connected = state == "connected"
            acc.is_connecting = state in ("connecting", "reconnecting")
            acc.current_state = state
            if is_active_view:
                self._update_status_visuals(state)
                self._refresh_icons()
            self._rebuild_account_switchers()
            self._update_tray_badge()
            if hasattr(self, "automation_tab") and self.automation_tab._sub_pages.currentIndex() == 3:
                self.automation_tab.refresh_all_accounts_overview()
            if state == "error" and acc.entry_mode == "auto" and hasattr(self, "automation_tab"):
                self.automation_tab.notify_connection_failed(account_id, str(payload.get("text") or "خطای اتصال اتاق"))
            if hasattr(self, "reports_tab") and state != acc.last_reported_status:
                acc.last_reported_status = state
                ev_map = {
                    "connected": "اتصال به چت اتاق تایید شد",
                    "reconnecting": str(payload.get("text") or "تلاش برای اتصال مجدد"),
                    "error": str(payload.get("text") or "خطای اتصال"),
                }
                if state in ev_map:
                    self.reports_tab.record_event(ev_map[state], account_id=account_id)

        elif event_type == "bypass_info":
            alias = payload.get("alias", "شبکه")
            ip = payload.get("ip", "")
            acc.net_title = f"\u200e{alias} • مستقیم" if payload.get("enabled") else "مسیر پیش‌فرض"
            acc.net_ip = f"\u200e{ip}"
            if is_active_view:
                self.net_title_lbl.setText(acc.net_title)
                self.net_ip_lbl.setText(acc.net_ip)
            if hasattr(self, "reports_tab"):
                self.reports_tab.update_active_meta(adapter=alias, local_ip=ip, account_id=account_id)

        elif event_type == "ws_connected":
            if payload.get("bypass"):
                acc.net_title = f"\u200e{payload.get('adapter', 'Wi-Fi')} • مستقیم"
                acc.net_ip = f"\u200e{payload.get('local_ip', '')}"
                if is_active_view:
                    self.net_title_lbl.setText(acc.net_title)
                    self.net_ip_lbl.setText(acc.net_ip)
            if hasattr(self, "reports_tab"):
                self.reports_tab.update_active_meta(
                    adapter=str(payload.get("adapter") or ""),
                    local_ip=str(payload.get("local_ip") or ""),
                    account_id=account_id,
                )

        elif event_type == "room_info":
            room = payload.get("room_title") or ""
            if room:
                acc.room_title = room
                if is_active_view:
                    self.title_lbl.setText(room)
                    self.setWindowTitle(f"{room} ({acc.label}) — {APP_NAME}" if len(self._account_order) > 1 else f"{room} — {APP_NAME}")
                self._rebuild_account_switchers()
                if acc.history_session_id:
                    self.chat_history.update_session_title(account_id, acc.history_session_id, room)
            if hasattr(self, "reports_tab"):
                self.reports_tab.update_active_meta(
                    room_title=room or None,
                    user_name=str(payload.get("user_name") or "") or None,
                    account_id=account_id,
                )

        elif event_type == "pod_found":
            pname = payload.get("pod_name") or payload.get("pod_id")
            if pname and pname not in acc.found_pods:
                acc.found_pods.append(pname)

        elif event_type == "share_pod_found":
            pname = payload.get("pod_name") or payload.get("pod_id")
            if pname and pname not in acc.found_share_pods:
                acc.found_share_pods.append(pname)

        elif event_type == "shared_state":
            new_st = str(payload.get("status") or "").strip()
            # Never let a "stopped" event clobber an active error/loading state when no images exist yet
            if new_st != "stopped" or not acc.share_status:
                acc.share_status = dict(payload)
            elif acc.share_status.get("status") not in ("loading", "error"):
                acc.share_status = dict(payload)
            if is_active_view and hasattr(self, "share_tab"):
                if not acc.shared_images:
                    self.share_tab.sync_account_state(acc.label, acc.shared_images, acc.active_shared_id, acc.share_status)
                elif new_st in ("loading", "error") and payload.get("text"):
                    self.share_tab._meta_lbl.setText(str(payload.get("text") or "")[:90])

        elif event_type == "shared_file":
            fname = str(payload.get("name") or "").strip()
            if fname:
                self._append_log("info", f"{tag}📎 فایل اشتراکی در کلاس: {fname}")

        elif event_type == "shared_image":
            self._on_account_shared_image(acc, payload, is_active_view=is_active_view, tag=tag)

        elif event_type == "shared_frame":
            self._on_account_shared_frame(acc, payload, is_active_view=is_active_view)

        elif event_type == "voice_speakers":
            acc.voice_speakers = list(payload.get("speakers") or [])
            if is_active_view:
                self._update_voice_ui()

        elif event_type == "mic_state":
            prev_st = dict(acc.mic_state or {})
            acc.mic_state = dict(payload or {})
            # Sync live Windows microphone capturer with Adobe Connect publish state
            if self.mic_publisher is not None:
                is_pub = bool(acc.mic_state.get("mic_publishing", False))
                is_muted = bool(acc.mic_state.get("mic_muted", False))
                if is_pub:
                    if not self.mic_publisher.is_capturing() or self.mic_publisher.active_account_id() != account_id:
                        ok, err_msg = self.mic_publisher.start(account_id, muted=is_muted)
                        if not ok and err_msg:
                            self._append_log("error", f"{tag}{err_msg}")
                            self.show_toast(err_msg, kind="warn", duration_ms=3400)
                            if acc.worker is not None:
                                acc.worker.disconnect_my_mic()
                    else:
                        self.mic_publisher.set_muted(is_muted)
                elif self.mic_publisher.active_account_id() == account_id:
                    self.mic_publisher.stop()
            if payload.get("rights_just_granted"):
                self.show_toast(f"{tag}میزبان دسترسی میکروفون را برای شما فعال کرد! آماده صحبت هستید", kind="success", duration_ms=3400)
                if self.notify_chk.isChecked() and QSystemTrayIcon.isSystemTrayAvailable():
                    self.tray.showMessage(f"{tag}دسترسی میکروفون فعال شد", "اکنون می‌توانید میکروفون خود را وصل کنید و صحبت کنید.", QSystemTrayIcon.MessageIcon.Information, 3500)
            elif payload.get("rights_just_revoked"):
                self.show_toast(f"{tag}دسترسی میکروفون شما توسط میزبان بسته شد", kind="info", duration_ms=2800)
            elif prev_st.get("mic_connected") and not acc.mic_state.get("mic_connected"):
                acc.my_mic_level = 0.0
            if is_active_view:
                self._update_voice_ui()

        elif event_type == "user_count":
            acc.online_users_count = int(payload.get("count", 0))
            if is_active_view:
                self._update_counts()
            if hasattr(self, "reports_tab"):
                self.reports_tab.update_active_meta(peak_users=acc.online_users_count, account_id=account_id)

        elif event_type == "log":
            self._append_log(payload.get("level", "info"), f"{tag}{payload.get('text', '')}")

        elif event_type == "repeat_status":
            acc.repeat_live_status = dict(payload or {})
            if is_active_view:
                self._update_chat_bot_chip()

        elif event_type == "greeting_sent":
            sh = str(payload.get("session_hash") or "")
            if sh and sh not in acc.greeted_hashes:
                acc.greeted_hashes.append(sh)
                acc.greeted_hashes = acc.greeted_hashes[-50:]
                self._persist_settings()
            bot_msg = {
                "pod_id": str(payload.get("pod_id") or ""),
                "pod_name": str(payload.get("pod_name") or ""),
                "when_str": datetime.now().strftime("%H:%M:%S"),
                "sender": "پیام ورود خودکار",
                "from_pid": "bot_greeting",
                "recipient": "",
                "type": 4,
                "label": "پیام ورود",
                "text": str(payload.get("text") or ""),
                "is_history": False,
                "is_me": False,
                "is_auto_bot": True,
                "account_id": account_id,
            }
            acc.messages.append(bot_msg)
            if acc.history_session_id:
                self.chat_history.append_message(account_id, acc.history_session_id, bot_msg)
            if is_active_view:
                self._sync_greeting_ui()
                self._update_chat_bot_chip()
                if self._matches_filter(bot_msg):
                    self.empty_lbl.setVisible(False)
                    self.chat_list.setVisible(True)
                    self.chat_model.append_item(bot_msg)
                    if self.autoscroll_chk.isChecked():
                        self._scroll_chat_to_bottom(force=False)
            if hasattr(self, "reports_tab"):
                self.reports_tab.record_message(
                    "greeting",
                    str(payload.get("text") or ""),
                    pod_name=str(payload.get("pod_name") or ""),
                    account_id=account_id,
                )
            if self.notify_chk.isChecked() and QSystemTrayIcon.isSystemTrayAvailable() and (not self.isActiveWindow() or not self.isVisible() or self.isMinimized() or not is_active_view):
                self.tray.showMessage(f"{tag}پیام ورود ارسال شد", str(payload.get("text", ""))[:180], QSystemTrayIcon.MessageIcon.Information, 3500)

        elif event_type == "auto_sent":
            acc.auto_sent_count += 1
            bot_msg = {
                "pod_id": str(payload.get("pod_id") or ""),
                "pod_name": str(payload.get("pod_name") or ""),
                "when_str": datetime.now().strftime("%H:%M:%S"),
                "sender": "ربات تکرار خودکار",
                "from_pid": "bot_repeat",
                "recipient": "",
                "type": 4,
                "label": f"ربات تکرار ({payload.get('count', 3)}×)",
                "text": str(payload.get("text") or ""),
                "is_history": False,
                "is_me": False,
                "is_auto_bot": True,
                "account_id": account_id,
            }
            acc.messages.append(bot_msg)
            if acc.history_session_id:
                self.chat_history.append_message(account_id, acc.history_session_id, bot_msg)
            if is_active_view:
                self._update_chat_bot_chip()
                if self._matches_filter(bot_msg):
                    self.empty_lbl.setVisible(False)
                    self.chat_list.setVisible(True)
                    self.chat_model.append_item(bot_msg)
                    if self.autoscroll_chk.isChecked():
                        self._scroll_chat_to_bottom(force=False)
            if hasattr(self, "reports_tab"):
                self.reports_tab.record_message(
                    "auto_repeat",
                    str(payload.get("text") or ""),
                    pod_name=str(payload.get("pod_name") or ""),
                    repeat_count=int(payload.get("count", 0)),
                    account_id=account_id,
                )
            if self.notify_chk.isChecked() and QSystemTrayIcon.isSystemTrayAvailable() and (not self.isActiveWindow() or not self.isVisible() or self.isMinimized() or not is_active_view):
                self.tray.showMessage(
                    f"{tag}ارسال خودکار ({payload.get('count', 3)} بار تکرار)",
                    str(payload.get("text", ""))[:180],
                    QSystemTrayIcon.MessageIcon.Information,
                    3500,
                )

        elif event_type == "message":
            # Strictly append ONLY to this account's isolated messages list!
            msg_copy = dict(payload)
            msg_copy["account_id"] = account_id
            acc.messages.append(msg_copy)
            if acc.history_session_id:
                self.chat_history.append_message(account_id, acc.history_session_id, msg_copy)
            is_history = bool(msg_copy.get("is_history"))
            is_me = bool(msg_copy.get("is_me"))
            if not is_history:
                acc.total_new_count += 1
                if hasattr(self, "reports_tab"):
                    self.reports_tab.update_active_meta(received_delta=1, account_id=account_id)
                viewing_this_chat = (
                    is_active_view
                    and self.isActiveWindow()
                    and not self.isMinimized()
                    and self.isVisible()
                    and self.pages.currentIndex() == 0
                )
                if not viewing_this_chat:
                    acc.unread_count += 1
                    self._rebuild_account_switchers()
                    self._update_tray_badge()
                if (
                    self.notify_chk.isChecked()
                    and not (self.mute_me_chk.isChecked() and is_me)
                    and QSystemTrayIcon.isSystemTrayAvailable()
                    and (not self.isActiveWindow() or not self.isVisible() or self.isMinimized())
                ):
                    self.tray.showMessage(
                        f"{tag}{msg_copy.get('sender', '')} ({msg_copy.get('label', 'جدید')})",
                        str(msg_copy.get("text", ""))[:180],
                        QSystemTrayIcon.MessageIcon.Information,
                        4500,
                    )
            if is_active_view:
                self._update_counts()
                if self._matches_filter(msg_copy):
                    self.empty_lbl.setVisible(False)
                    self.chat_list.setVisible(True)
                    self.chat_model.append_item(msg_copy)
                    if self.autoscroll_chk.isChecked() and (self._chat_pinned_to_bottom or self.pages.currentIndex() != 0):
                        self._scroll_chat_to_bottom(force=True)

    # ------------------------------------------------------------------ Shared Images / Screen Share (Per-Account)
    def _update_share_nav_badge(self) -> None:
        badge = getattr(self, "_nav_share_badge", None)
        if badge is None:
            return
        cnt = int(self._cur_acc.unread_shared_count or 0)
        if cnt <= 0:
            badge.setVisible(False)
            return
        t = self._t()
        badge.setText("9+" if cnt > 9 else str(cnt))
        badge.setStyleSheet(
            f"background-color: {t['accent']}; color: {t['nav_active_fg']}; border-radius: 8px; "
            f"padding: 0 5px; font-size: 10px; font-weight: 700; border: none;"
        )
        badge.setVisible(True)

    def _sync_active_account_shared_ui(self) -> None:
        acc = self._cur_acc
        if hasattr(self, "share_tab"):
            self.share_tab.sync_account_state(acc.label, acc.shared_images, acc.active_shared_id, acc.share_status)
        if hasattr(self, "chat_share_bar"):
            latest = acc.shared_images[-1] if acc.shared_images else None
            self.chat_share_bar.set_item(latest, force_show=False)
        self._update_share_nav_badge()

    def _on_account_shared_image(
        self,
        acc: AccountRuntime,
        payload: Dict[str, Any],
        *,
        is_active_view: bool,
        tag: str,
    ) -> None:
        item = dict(payload)
        item["account_id"] = acc.account_id
        iid = str(item.get("id") or f"img_{uuid.uuid4().hex[:8]}")
        item["id"] = iid
        # Reject corrupt/empty images before touching gallery so valid photos never get hidden
        if pixmap_from_item(item).isNull():
            return

        # Replace existing item with identical id while preserving original arrival sequence
        replaced = False
        for i, old in enumerate(acc.shared_images):
            if str(old.get("id") or "") == iid:
                item["seq"] = int(old.get("seq") or i)
                item["received_at_ms"] = int(old.get("received_at_ms") or int(time.time() * 1000))
                acc.shared_images[i] = item
                replaced = True
                break
        if not replaced:
            acc.shared_seq += 1
            item["seq"] = acc.shared_seq
            item["received_at_ms"] = int(time.time() * 1000)
            acc.shared_images.append(item)
            if len(acc.shared_images) > 60:
                del acc.shared_images[:-60]
        follow = (not hasattr(self, "share_tab")) or self.share_tab.follow_instructor or not acc.active_shared_id
        if follow:
            acc.active_shared_id = iid

        viewing_shared = (
            is_active_view
            and self.isActiveWindow()
            and not self.isMinimized()
            and self.isVisible()
            and self.pages.currentIndex() == 7
        )
        if not viewing_shared and not replaced:
            acc.unread_shared_count += 1

        if (
            not replaced
            and self.notify_chk.isChecked()
            and QSystemTrayIcon.isSystemTrayAvailable()
            and (not self.isActiveWindow() or not self.isVisible() or self.isMinimized())
        ):
            self.tray.showMessage(
                f"{tag}تصویر جدید در کلاس",
                str(item.get("title") or "تصویر اشتراک‌گذاری‌شده از استاد")[:160],
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

        if is_active_view:
            if hasattr(self, "share_tab"):
                self.share_tab.sync_account_state(acc.label, acc.shared_images, acc.active_shared_id, acc.share_status)
            if hasattr(self, "chat_share_bar"):
                self.chat_share_bar.set_item(item, force_show=not replaced)
            self._update_share_nav_badge()

    def _on_account_shared_frame(
        self,
        acc: AccountRuntime,
        payload: Dict[str, Any],
        *,
        is_active_view: bool,
    ) -> None:
        iid = str(payload.get("id") or "")
        if not iid:
            return
        target: Optional[Dict[str, Any]] = None
        for existing in acc.shared_images:
            if str(existing.get("id") or "") == iid:
                target = existing
                break
        if target is None:
            self._on_account_shared_image(acc, payload, is_active_view=is_active_view, tag="")
            return
        target["image_bytes"] = payload.get("image_bytes")
        target["width"] = payload.get("width", target.get("width", 0))
        target["height"] = payload.get("height", target.get("height", 0))
        target["when_str"] = payload.get("when_str", target.get("when_str", ""))
        target["mime"] = payload.get("mime", target.get("mime", "image/jpeg"))
        target["is_live"] = True
        target.pop("_pixmap", None)

        if is_active_view:
            if hasattr(self, "share_tab"):
                self.share_tab.update_live_frame(target)
            if hasattr(self, "chat_share_bar") and self.chat_share_bar.isVisible():
                self.chat_share_bar.set_item(target, force_show=False)

    def _on_share_pdf_page_requested(self, ct_id: str, page_1based: int) -> None:
        acc = self._cur_acc
        if acc.worker is not None:
            acc.worker.request_pdf_page(ct_id, page_1based)

    def _on_share_refresh_requested(self) -> None:
        acc = self._cur_acc
        if acc.worker is not None and acc.is_connected:
            acc.worker.refresh_shared_content()
            self._append_log("info", f"[{acc.label}] درخواست تازه‌سازی تصاویر/اسلایدهای کلاس ارسال شد.")
        else:
            self._append_log("warn", f"[{acc.label}] برای تازه‌سازی تصویر ابتدا باید به کلاس متصل باشید.")

    def _on_share_screen_toggled(self, enabled: bool) -> None:
        self.settings["receive_screen_share"] = bool(enabled)
        for acc in self._accounts.values():
            if acc.worker is not None:
                acc.worker.set_receive_screen_share(bool(enabled))
        self._persist_settings()
        self._append_log("info", "دریافت اشتراک صفحه زنده استاد فعال شد." if enabled else "دریافت اشتراک صفحه زنده استاد غیرفعال شد.")
        self.show_toast("دریافت اشتراک صفحه زنده استاد فعال شد" if enabled else "دریافت اشتراک صفحه زنده استاد غیرفعال شد", "success" if enabled else "info")

    def _on_share_snapshot_requested(self) -> None:
        if not hasattr(self, "share_tab"):
            return
        raw = self.share_tab.get_current_image_bytes()
        if not raw:
            return
        acc = self._cur_acc
        ts = datetime.now().strftime("%H:%M:%S")
        snap_item: Dict[str, Any] = {
            "id": f"snap_{uuid.uuid4().hex[:8]}",
            "pod_id": "snapshot",
            "pod_name": "اسنپ‌شات صفحه زنده",
            "ct_id": "",
            "kind": "screen_snapshot",
            "title": f"اسنپ‌شات صفحه ({ts})",
            "mime": "image/jpeg",
            "image_bytes": bytes(raw),
            "width": 0,
            "height": 0,
            "when_str": ts,
            "is_live": False,
        }
        acc.shared_seq += 1
        snap_item["seq"] = acc.shared_seq
        snap_item["received_at_ms"] = int(time.time() * 1000)
        acc.shared_images.append(snap_item)
        if len(acc.shared_images) > 50:
            del acc.shared_images[:-50]
        acc.active_shared_id = snap_item["id"]
        self.share_tab.sync_account_state(acc.label, acc.shared_images, acc.active_shared_id, acc.share_status)
        self._append_log("info", f"📸 اسنپ‌شات از صفحه زنده استاد در گالری ذخیره شد ({ts}).")

    def _clear_shared_images(self) -> None:
        acc = self._cur_acc
        acc.shared_images.clear()
        acc.active_shared_id = ""
        acc.unread_shared_count = 0
        self._sync_active_account_shared_ui()

    def _ask_gemini_on_shared_image(self, image_bytes: bytes, title: str) -> None:
        if not image_bytes or not hasattr(self, "gemini_tab"):
            return
        # Convert to clean JPEG (<= 1600px) for fast Gemini Live transfer
        img = QImage()
        send_bytes = image_bytes
        if img.loadFromData(image_bytes):
            if img.width() > 1600:
                img = img.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if img.save(buf, "JPEG", 84):
                send_bytes = bytes(buf.data())
            buf.close()
        if self.pages.currentIndex() != 5:
            self._set_gemini_drawer_open(True, focus_input=False)
        prompt = (
            f"این تصویر ({title or 'محتوای کلاس'}) توسط استاد در صفحه وادانا / ادوبی کانکت به اشتراک گذاشته شده است. "
            "لطفاً محتوای آن را با دقت بررسی کن و نکات کلیدی، فرمول‌ها یا پاسخ تمرین‌های داخل آن را واضح و خلاصه به فارسی توضیح بده."
        )
        self.gemini_tab.trigger_image_prompt(
            send_bytes,
            prompt,
            user_label=f"🖼 ارسال تصویر کلاس به جمنای: {title or 'تصویر استاد'}",
        )

    # ------------------------------------------------------------------ Live Class Voice Controls
    def _toggle_voice_mute(self) -> None:
        if not bool(self.settings.get("voice_enabled", True)):
            self._set_voice_enabled(True)
            self._set_voice_muted(False)
            return
        cur_muted = bool(self.settings.get("voice_muted", False))
        self._set_voice_muted(not cur_muted)

    def _set_voice_muted(self, muted: bool) -> None:
        flag = bool(muted)
        self.settings["voice_muted"] = flag
        if self.audio_mixer is not None:
            self.audio_mixer.set_muted(flag)
        self._update_voice_ui()
        self._persist_settings()

    def _set_voice_enabled(self, enabled: bool) -> None:
        flag = bool(enabled)
        self.settings["voice_enabled"] = flag
        for acc in self._accounts.values():
            if acc.worker is not None:
                acc.worker.set_receive_voice(flag)
            if not flag:
                acc.voice_speakers.clear()
                acc.voice_live_activity.clear()
        if not flag and self.audio_mixer is not None:
            for aid in list(self._accounts.keys()):
                self.audio_mixer.clear_account(aid)
        self._update_voice_ui()
        self._persist_settings()
        self._append_log("info", "دریافت صدای زنده کلاس فعال شد." if flag else "دریافت صدای زنده کلاس غیرفعال شد.")

    def _on_voice_volume_changed(self, value: int) -> None:
        vol_pct = max(0, min(150, int(value)))
        self.settings["voice_volume"] = vol_pct
        if self.audio_mixer is not None:
            self.audio_mixer.set_volume(vol_pct / 100.0)
        if hasattr(self, "_voice_bar_vol") and self._voice_bar_vol.value() != vol_pct:
            self._voice_bar_vol.blockSignals(True)
            self._voice_bar_vol.setValue(vol_pct)
            self._voice_bar_vol.blockSignals(False)
        if vol_pct == 0 and not bool(self.settings.get("voice_muted", False)):
            self._set_voice_muted(True)
        elif vol_pct > 0 and bool(self.settings.get("voice_muted", False)):
            self._set_voice_muted(False)
        else:
            self._update_voice_ui()

    def _set_voice_active_account_only(self, active_only: bool) -> None:
        flag = bool(active_only)
        self.settings["voice_active_account_only"] = flag
        if self.audio_mixer is not None:
            self.audio_mixer.set_active_account_only(flag)
        self._persist_settings()

    def _on_mixer_speakers_changed(self, account_id: str, live_list: List[Dict[str, Any]]) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        acc.voice_live_activity = list(live_list or [])
        if account_id == self.active_account_id:
            self._update_voice_ui()

    def _merged_active_speakers(self, acc: AccountRuntime) -> List[Dict[str, Any]]:
        """Merge VoIP SharedObject roster with real-time PCM RMS speaking levels."""
        live_map: Dict[str, Dict[str, Any]] = {
            str(x.get("key") or ""): x for x in (acc.voice_live_activity or [])
        }
        merged: Dict[str, Dict[str, Any]] = {}
        for sp in (acc.voice_speakers or []):
            k = str(sp.get("key") or "")
            if not k:
                continue
            live = live_map.get(k)
            is_muted = bool(sp.get("is_muted", False))
            rms = float(live.get("rms", 0.0)) if live else 0.0
            speaking = (bool(live.get("speaking", False)) if live else False) or (bool(sp.get("is_speaking", False)) and not is_muted)
            merged[k] = {
                "key": k,
                "name": str(sp.get("name") or (live.get("name") if live else "") or "سخنران"),
                "is_muted": is_muted,
                "speaking": speaking,
                "rms": rms,
            }
        for k, live in live_map.items():
            if k not in merged:
                merged[k] = {
                    "key": k,
                    "name": str(live.get("name") or "سخنران"),
                    "is_muted": False,
                    "speaking": bool(live.get("speaking", False)),
                    "rms": float(live.get("rms", 0.0)),
                }
        out = list(merged.values())
        out.sort(key=lambda x: (not x["speaking"], x["is_muted"], -x["rms"], x["name"]))
        return out

    def _update_voice_ui(self) -> None:
        if not hasattr(self, "header_voice_btn"):
            return
        t = self._t()
        acc = self._cur_acc
        enabled = bool(self.settings.get("voice_enabled", True))
        muted = bool(self.settings.get("voice_muted", False)) or not enabled
        speakers = self._merged_active_speakers(acc) if enabled else []
        talking = [s for s in speakers if s.get("speaking")]

        if not enabled:
            state_prop = "error"
            label = " صدا خاموش"
            ico_name = "volume_off"
            ico_col = t["text_muted"]
        elif muted:
            state_prop = ""
            label = f" بی‌صدا ({len(talking)})" if talking else " بی‌صدا"
            ico_name = "volume_off"
            ico_col = t["danger_soft"]
        elif talking:
            state_prop = "connected"
            if len(talking) == 1:
                sname = str(talking[0].get("name") or "سخنران").strip()
                if len(sname) > 16:
                    sname = sname[:15] + "…"
                label = f" {sname}"
            else:
                label = f" {len(talking)} سخنران فعال"
            ico_name = "volume_on"
            ico_col = t["accent_soft"]
        else:
            state_prop = ""
            label = " صدای کلاس"
            ico_name = "volume_on"
            ico_col = t["text_sec"]

        self.header_voice_btn.setText(label)
        self.header_voice_btn.setProperty("live", state_prop)
        self.header_voice_btn.setIcon(make_line_icon(ico_name, ico_col, 14))
        if hasattr(self, "header_voice_menu_btn"):
            self.header_voice_menu_btn.setIcon(make_line_icon("chevron_down", t["text_sec"], 13))
        self.header_voice_btn.style().unpolish(self.header_voice_btn)
        self.header_voice_btn.style().polish(self.header_voice_btn)
        self._update_my_mic_ui()

        if hasattr(self, "voice_speakers_bar"):
            show_bar = enabled and len(speakers) > 0
            self.voice_speakers_bar.setVisible(show_bar)
            if show_bar:
                self._voice_bar_ico.setPixmap(
                    make_line_icon("mic", t["accent_soft"] if talking else t["text_muted"], 15).pixmap(15, 15)
                )
                self._voice_bar_mute_btn.setIcon(
                    make_line_icon("volume_off" if muted else "volume_on", t["danger_soft"] if muted else t["accent_soft"], 14)
                )
                self._clear_layout_items(self._voice_chips_lay)
                for sp in speakers[:5]:
                    sp_talking = bool(sp.get("speaking"))
                    sp_muted = bool(sp.get("is_muted"))
                    sname = str(sp.get("name") or "سخنران").strip()
                    if len(sname) > 20:
                        sname = sname[:19] + "…"
                    suffix = " • در حال صحبت" if sp_talking else (" (میوت)" if sp_muted else "")
                    chip = QLabel(f"● {sname}{suffix}", self._voice_chips_wrap)
                    chip.setFixedHeight(23)
                    if sp_talking:
                        chip.setStyleSheet(
                            f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                            f"border-radius: 10px; padding: 0 9px; font-size: 11px; font-weight: 700; color: {t['accent_soft']};"
                        )
                    else:
                        chip.setStyleSheet(
                            f"background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; "
                            f"border-radius: 10px; padding: 0 9px; font-size: 11px; color: {t['text_sec']};"
                        )
                    self._voice_chips_lay.addWidget(chip)
                    chip.show()
                if len(speakers) > 5:
                    more = QLabel(f"+{len(speakers) - 5}", self._voice_chips_wrap)
                    more.setObjectName("MiniMeta")
                    self._voice_chips_lay.addWidget(more)
                    more.show()
                self._voice_chips_lay.addStretch(1)

    def _on_mic_encoded_packet(self, account_id: str, flv_payload: bytes, rms: float) -> None:
        acc = self._accounts.get(account_id)
        if acc is None or acc.worker is None:
            return
        acc.worker.send_mic_audio_flv_payload(flv_payload, rms)

    def _on_mic_level_changed(self, account_id: str, rms: float) -> None:
        acc = self._accounts.get(account_id)
        if acc is None:
            return
        acc.my_mic_level = float(rms)
        if account_id == self.active_account_id:
            self._update_my_mic_ui()

    def _on_mic_capture_error(self, account_id: str, err_msg: str) -> None:
        self._append_log("error", err_msg)
        if account_id == self.active_account_id:
            self.show_toast(err_msg, kind="warn", duration_ms=3400)

    def _toggle_raise_hand(self) -> None:
        acc = self._cur_acc
        if not acc.is_connected or acc.worker is None:
            self.show_toast("ابتدا به کلاس متصل شوید", kind="info")
            return
        cur = bool((acc.mic_state or {}).get("hand_raised", False))
        ok = acc.worker.set_hand_raised(not cur)
        if ok:
            self.show_toast(
                "دست شما برای اجازه صحبت بالا رفت ✋" if not cur else "دست شما پایین آورده شد",
                kind="success" if not cur else "info",
            )
        else:
            self.show_toast("ارسال درخواست اجازه صحبت ناموفق بود", kind="warn")

    def _connect_my_mic(self) -> None:
        acc = self._cur_acc
        if not acc.is_connected or acc.worker is None:
            self.show_toast("ابتدا به کلاس متصل شوید", kind="info")
            return
        # Disconnect mic on any other account first (1 physical mic at a time)
        for other_id, other_acc in self._accounts.items():
            if other_id != acc.account_id and (other_acc.mic_state or {}).get("mic_connected"):
                if other_acc.worker is not None:
                    other_acc.worker.disconnect_my_mic()
        err = acc.worker.connect_my_mic()
        if err:
            self.show_toast(err, kind="warn", duration_ms=3200)
        else:
            self.show_toast("در حال اتصال میکروفون به کلاس...", kind="info")

    def _toggle_my_mic_mute(self) -> None:
        acc = self._cur_acc
        if not acc.is_connected or acc.worker is None:
            return
        ms = acc.mic_state or {}
        if not ms.get("mic_connected"):
            self._connect_my_mic()
            return
        new_muted = not bool(ms.get("mic_muted", False))
        acc.worker.set_my_mic_muted(new_muted)
        if self.mic_publisher is not None and self.mic_publisher.active_account_id() == acc.account_id:
            self.mic_publisher.set_muted(new_muted)
        self.show_toast(
            "میکروفون شما بی‌صدا شد 🔇" if new_muted else "میکروفون شما وصل شد 🎙",
            kind="info" if new_muted else "success",
        )

    def _disconnect_my_mic(self) -> None:
        acc = self._cur_acc
        if acc.worker is not None:
            acc.worker.disconnect_my_mic()
        if self.mic_publisher is not None and self.mic_publisher.active_account_id() == acc.account_id:
            self.mic_publisher.stop()
        self.show_toast("اتصال میکروفون قطع شد", kind="info")

    def _on_header_mic_clicked(self) -> None:
        acc = self._cur_acc
        ms = acc.mic_state or {}
        if not acc.is_connected:
            self.show_toast("ابتدا به کلاس متصل شوید", kind="info")
            return
        if ms.get("mic_connected"):
            self._toggle_my_mic_mute()
        elif ms.get("has_mic_rights"):
            self._connect_my_mic()
        else:
            if not ms.get("hand_raised"):
                self._toggle_raise_hand()
                self.show_toast("دست شما بالا رفت؛ منتظر تایید میکروفون توسط میزبان بمانید", kind="info", duration_ms=3200)
            else:
                self.show_toast("دست شما بالاست؛ منتظر تایید دسترسی میکروفون توسط میزبان...", kind="info", duration_ms=2800)

    def _update_my_mic_ui(self) -> None:
        if not hasattr(self, "header_hand_btn") or not hasattr(self, "header_mic_btn"):
            return
        t = self._t()
        acc = self._cur_acc
        connected = bool(acc.is_connected)
        ms = acc.mic_state or {}
        hand = bool(ms.get("hand_raised", False))
        has_rights = bool(ms.get("has_mic_rights", False))
        mic_conn = bool(ms.get("mic_connected", False))
        mic_connecting = bool(ms.get("mic_connecting", False))
        mic_muted = bool(ms.get("mic_muted", False))

        self.header_hand_btn.setVisible(True)
        self.header_mic_btn.setVisible(True)
        self.header_mic_disc_btn.setVisible(connected and (mic_conn or mic_connecting))
        if not connected:
            self.header_hand_btn.setText("✋ اجازه صحبت")
            self.header_hand_btn.setStyleSheet("")
            self.header_mic_btn.setText(" میکروفون")
            self.header_mic_btn.setIcon(make_line_icon("mic", t["text_muted"], 14))
            self.header_mic_btn.setStyleSheet("")
            return

        if hand:
            self.header_hand_btn.setText("✋ دست بالا")
            self.header_hand_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['warn_bg']}; border: 1px solid {t['warn_border']}; "
                f"border-radius: 9px; padding: 0 10px; font-size: 11px; font-weight: 700; color: {t['warn']}; }}"
            )
        else:
            self.header_hand_btn.setText("✋ اجازه صحبت")
            self.header_hand_btn.setStyleSheet("")

        if mic_conn:
            if mic_muted:
                self.header_mic_btn.setText(" میکروفون بسته")
                self.header_mic_btn.setIcon(make_line_icon("mic_off", t["danger_soft"], 14))
                self.header_mic_btn.setStyleSheet(
                    f"QPushButton {{ background-color: {t['danger_bg']}; border: 1px solid {t['danger_border']}; "
                    f"border-radius: 9px; padding: 0 10px; font-size: 11px; font-weight: 700; color: {t['danger_soft']}; }}"
                )
            else:
                speaking_dot = " ●" if acc.my_mic_level >= 0.04 else ""
                self.header_mic_btn.setText(f" در حال صحبت{speaking_dot}")
                self.header_mic_btn.setIcon(make_line_icon("mic", t["accent_soft"], 14))
                self.header_mic_btn.setStyleSheet(
                    f"QPushButton {{ background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 9px; padding: 0 10px; font-size: 11px; font-weight: 800; color: {t['accent_soft']}; }}"
                )
        elif mic_connecting:
            self.header_mic_btn.setText(" اتصال میکروفون...")
            self.header_mic_btn.setIcon(make_line_icon("mic", t["warn"], 14))
            self.header_mic_btn.setStyleSheet("")
        elif has_rights:
            self.header_mic_btn.setText(" وصل میکروفون")
            self.header_mic_btn.setIcon(make_line_icon("mic", t["accent_soft"], 14))
            self.header_mic_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                f"border-radius: 9px; padding: 0 10px; font-size: 11px; font-weight: 700; color: {t['accent_soft']}; }}"
            )
        else:
            self.header_mic_btn.setText(" بدون مجوز صدا")
            self.header_mic_btn.setIcon(make_line_icon("mic_off", t["text_muted"], 14))
            self.header_mic_btn.setStyleSheet("")

    def _show_voice_popover(self) -> None:
        t = self._t()
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        menu.setStyleSheet(
            f"QMenu {{ background-color: {t['popup_bg']}; border: 1px solid {t['btn_border']}; "
            f"border-radius: 12px; padding: 10px; color: {t['text']}; }}"
        )

        box = QWidget(menu)
        box.setMinimumWidth(256)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(4, 2, 4, 2)
        bl.setSpacing(8)

        hdr = QLabel("صدای زنده جلسه (VoIP)")
        hdr.setStyleSheet(f"font-weight: 700; font-size: 12.5px; color: {t['text']};")
        bl.addWidget(hdr)

        # Master receive voice checkbox
        chk_en = QCheckBox("دریافت خودکار صدای جلسه")
        chk_en.setChecked(bool(self.settings.get("voice_enabled", True)))
        chk_en.toggled.connect(self._set_voice_enabled)
        bl.addWidget(chk_en)

        # Mute toggle checkbox
        chk_mute = QCheckBox("بی‌صدا کردن موقت (Mute)")
        chk_mute.setChecked(bool(self.settings.get("voice_muted", False)))
        chk_mute.toggled.connect(self._set_voice_muted)
        bl.addWidget(chk_mute)

        # Volume slider (0% .. 150%)
        vol_row = QHBoxLayout()
        vol_row.setSpacing(8)
        vol_lbl = QLabel("ولوم:")
        vol_lbl.setStyleSheet(f"font-size: 11.5px; color: {t['text_sec']};")
        cur_vol = max(0, min(150, int(self.settings.get("voice_volume", 100))))
        vol_val = QLabel(f"{cur_vol}٪")
        vol_val.setFixedWidth(36)
        vol_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vol_val.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {t['accent_soft']};")
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setObjectName("VoiceSlider")
        sl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        sl.setRange(0, 150)
        sl.setValue(cur_vol)
        sl.valueChanged.connect(lambda v: (vol_val.setText(f"{v}٪"), self._on_voice_volume_changed(v)))
        vol_row.addWidget(vol_lbl)
        vol_row.addWidget(sl, 1)
        vol_row.addWidget(vol_val)
        bl.addLayout(vol_row)

        # Multi-account voice focus option
        chk_only = QCheckBox("فقط صدای اکانت فعال پخش شود")
        chk_only.setChecked(bool(self.settings.get("voice_active_account_only", True)))
        chk_only.setToolTip("در حالت چنداکانتی همزمان، فقط صدای کلاسی که هم‌اکنون انتخاب کرده‌اید پخش می‌شود.")
        chk_only.toggled.connect(self._set_voice_active_account_only)
        bl.addWidget(chk_only)

        # My Microphone & Raise Hand Controls inside Voice Popover
        acc = self._cur_acc
        ms = acc.mic_state or {}
        sep_mic = QFrame()
        sep_mic.setFrameShape(QFrame.Shape.HLine)
        sep_mic.setStyleSheet(f"color: {t['btn_border']};")
        bl.addWidget(sep_mic)

        mic_hdr = QLabel("میکروفون و اجازه صحبت شما")
        mic_hdr.setStyleSheet(f"font-weight: 700; font-size: 12px; color: {t['text']};")
        bl.addWidget(mic_hdr)

        if not acc.is_connected:
            mic_note = QLabel("پس از اتصال به کلاس می‌توانید اجازه صحبت بگیرید و صحبت کنید.")
            mic_note.setWordWrap(True)
            mic_note.setStyleSheet(f"font-size: 11px; color: {t['text_muted']};")
            bl.addWidget(mic_note)
        else:
            has_rights = bool(ms.get("has_mic_rights", False))
            hand_up = bool(ms.get("hand_raised", False))
            mic_conn = bool(ms.get("mic_connected", False))
            mic_muted = bool(ms.get("mic_muted", False))

            rights_lbl = QLabel(
                "✓ دسترسی میکروفون برای شما فعال است"
                if has_rights
                else "⏳ منتظر اجازه میزبان برای دسترسی میکروفون"
            )
            rights_lbl.setStyleSheet(
                f"font-size: 11px; font-weight: 600; color: {t['accent_soft'] if has_rights else t['warn']};"
            )
            bl.addWidget(rights_lbl)

            btn_hand = QPushButton("✋ پایین آوردن دست" if hand_up else "✋ درخواست اجازه صحبت (دست بالا)")
            btn_hand.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_hand.clicked.connect(lambda: (menu.close(), self._toggle_raise_hand()))
            bl.addWidget(btn_hand)

            if mic_conn:
                mic_row = QHBoxLayout()
                mic_row.setSpacing(6)
                btn_mute = QPushButton("🎙 وصل میکروفون" if mic_muted else "🔇 بی‌صدا (Mute)")
                btn_mute.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_mute.clicked.connect(lambda: (menu.close(), self._toggle_my_mic_mute()))
                btn_disc = QPushButton("قطع میکروفون")
                btn_disc.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_disc.clicked.connect(lambda: (menu.close(), self._disconnect_my_mic()))
                mic_row.addWidget(btn_mute, 1)
                mic_row.addWidget(btn_disc)
                bl.addLayout(mic_row)
            elif has_rights:
                btn_conn = QPushButton("🎤 اتصال میکروفون و شروع صحبت")
                btn_conn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_conn.clicked.connect(lambda: (menu.close(), self._connect_my_mic()))
                bl.addWidget(btn_conn)

        # Active speakers list inside popover
        speakers = self._merged_active_speakers(self._cur_acc)
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {t['btn_border']};")
        bl.addWidget(sep)

        sp_hdr = QLabel(f"سخنران‌های فعلی ({len(speakers)}):")
        sp_hdr.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {t['text_sec']};")
        bl.addWidget(sp_hdr)

        if speakers:
            for sp in speakers[:8]:
                st_txt = "🎙 در حال صحبت" if sp["speaking"] else ("🔇 میوت" if sp["is_muted"] else "🎤 میکروفون باز")
                row_lbl = QLabel(f"• {sp['name']}  —  {st_txt}")
                row_lbl.setStyleSheet(
                    f"font-size: 11.5px; color: {t['accent_soft'] if sp['speaking'] else t['text_sec']};"
                )
                bl.addWidget(row_lbl)
        else:
            empty_sp = QLabel("در حال حاضر کسی میکروفون فعال ندارد.")
            empty_sp.setStyleSheet(f"font-size: 11px; color: {t['text_muted']};")
            bl.addWidget(empty_sp)

        wa = QWidgetAction(menu)
        wa.setDefaultWidget(box)
        menu.addAction(wa)
        menu.exec(self.header_voice_btn.mapToGlobal(QPoint(0, self.header_voice_btn.height() + 4)))

    def _update_status_visuals(self, state: str) -> None:
        t = self._t()
        palette = {
            "connected": (t["accent_soft"], "متصل", t["accent_bg"], t["accent_border"]),
            "connecting": (t["warn"], "در حال اتصال", t["warn_bg"], t["warn_border"]),
            "reconnecting": (t["warn"], "تلاش مجدد", t["warn_bg"], t["warn_border"]),
            "error": (t["danger_soft"], "خطا", t["danger_bg"], t["danger_border"]),
            "disconnected": (t["text_muted"], "قطع", t["btn_bg"], t["btn_border"]),
        }
        col, label, bg, border = palette.get(state, palette["disconnected"])
        self.status_dot.setStyleSheet(f"color: {col}; font-size: 14px; background: transparent;")
        self.state_pill.setText(label)
        self.state_pill.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {border}; border-radius: 12px; "
            f"padding: 0px 12px; font-size: 11px; font-weight: 700; color: {col};"
        )

    def _update_tray_badge(self) -> None:
        total_unread = self.unread_count
        any_conn = self._any_account_connected()
        icon = make_app_icon(self._t()["accent"] if any_conn else "#64748B", total_unread)
        self.tray.setIcon(icon)
        self.setWindowIcon(icon)
        conn_cnt = sum(1 for a in self._accounts.values() if a.is_connected)
        tip = APP_NAME
        if len(self._account_order) > 1 and conn_cnt > 0:
            tip += f" — {conn_cnt} اکانت متصل"
        if total_unread > 0:
            tip += f" ({total_unread} جدید)"
        self.tray.setToolTip(tip)

    def _update_counts(self) -> None:
        acc = self._cur_acc
        self.sb_msg_lbl.setText(f"{len(acc.messages)} پیام")
        self.sb_usr_lbl.setText(f"{acc.online_users_count} کاربر")

    def _append_log(self, level: str, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        col = {"error": "#F87171", "warn": self._t()["warn"], "debug": "#64748B", "info": self._t()["log_info"]}.get(level, self._t()["text_sec"])
        self.sys_log.append(f'<span style="color:#64748B">[{ts}]</span> <span style="color:{col}">{html.escape(text)}</span>')

    # ------------------------------------------------------------------ Filtering
    def _matches_filter(self, m: Dict[str, Any]) -> bool:
        if self.active_filter != -1 and int(m.get("type", 0)) != self.active_filter:
            return False
        q = self.search_edit.text().strip().lower()
        if q:
            return q in f"{m.get('sender', '')} {m.get('text', '')} {m.get('recipient', '')}".lower()
        return True

    def _filtered_messages(self) -> List[Dict[str, Any]]:
        return [m for m in self.messages if self._matches_filter(m)]

    def _rerender_messages(self) -> None:
        items = self._filtered_messages()
        self.chat_model.set_items(items)
        has_items = len(items) > 0
        self.empty_lbl.setVisible(not has_items)
        self.chat_list.setVisible(has_items)
        if not has_items:
            self.empty_lbl.setText(
                "پیامی مطابق جستجو یا فیلتر پیدا نشد."
                if self.messages
                else "هنوز پیامی دریافت نشده است.\nاز بخش «اتصال و تایمر» لینک کلاس را وارد کرده و متصل شوید."
            )
        elif self.autoscroll_chk.isChecked():
            self._scroll_chat_to_bottom(force=True)

    # ------------------------------------------------------------------ Tray / Lifecycle
    def _minimize_to_tray(self) -> None:
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            self.tray.showMessage(APP_NAME, "برنامه در پس‌زمینه فعال است.", QSystemTrayIcon.MessageIcon.Information, 2200)
        else:
            self.showMinimized()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()
        if self.pages.currentIndex() == 0 and self._cur_acc.unread_count > 0:
            self._cur_acc.unread_count = 0
            self._rebuild_account_switchers()
            self._update_tray_badge()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self._restore_from_tray()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and self.pages.currentIndex() == 0
            and self._cur_acc.unread_count > 0
        ):
            self._cur_acc.unread_count = 0
            self._rebuild_account_switchers()
            self._update_tray_badge()

    def _disconnect_all_running_accounts(self, reason: str = "خروج از برنامه") -> bool:
        any_running = False
        for aid in list(self._account_order):
            acc = self._accounts.get(aid)
            if acc is not None and acc.is_thread_running():
                any_running = True
                self._disconnect_account(aid, manual=False, reason=reason)
        return any_running

    def _quit_app(self) -> None:
        if hasattr(self, "quizzes_tab") and self.quizzes_tab.has_active_attempt():
            ans = QMessageBox.warning(
                self,
                "آزمون در حال انجام",
                "یک آزمون آنلاین هم‌اکنون در حال انجام است! آیا مطمئن هستید که می‌خواهید از برنامه خارج شوید؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self._force_quit = True
        self._cancel_connect_timer(log=False)
        if hasattr(self, "reports_tab"):
            self.reports_tab.flush_on_close(reason="خروج از برنامه")
        if hasattr(self, "gemini_tab"):
            self.gemini_tab.shutdown()
        if hasattr(self, "share_tab"):
            self.share_tab.shutdown()
        if self.mic_publisher is not None:
            self.mic_publisher.shutdown()
        if self.audio_mixer is not None:
            self.audio_mixer.shutdown()
        if hasattr(self, "quizzes_tab"):
            self.quizzes_tab.shutdown()
        if hasattr(self, "automation_tab"):
            self.automation_tab.shutdown()
        self._shutdown_adapter_workers()
        self.chat_history.save(force=True)
        self._persist_settings()
        if self._disconnect_all_running_accounts(reason="خروج از برنامه"):
            QTimer.singleShot(3000, QApplication.quit)
        else:
            QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if hasattr(self, "quizzes_tab") and self.quizzes_tab.has_active_attempt() and not self._force_quit:
            ans = QMessageBox.warning(
                self,
                "آزمون در حال انجام",
                "یک آزمون آنلاین هم‌اکنون در حال انجام است! آیا مطمئن هستید که می‌خواهید پنجره را ببندید؟",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if hasattr(self, "reports_tab"):
            self.reports_tab.flush_on_close(reason="خروج از برنامه")
        if hasattr(self, "gemini_tab"):
            self.gemini_tab.shutdown()
        if hasattr(self, "share_tab"):
            self.share_tab.shutdown()
        if self.mic_publisher is not None:
            self.mic_publisher.shutdown()
        if self.audio_mixer is not None:
            self.audio_mixer.shutdown()
        if hasattr(self, "quizzes_tab"):
            self.quizzes_tab.shutdown()
        if hasattr(self, "automation_tab"):
            self.automation_tab.shutdown()
        self._shutdown_adapter_workers()
        self.chat_history.save(force=True)
        self._persist_settings()
        if self._any_account_running() and not self._force_quit:
            self._force_quit = True
            self._disconnect_all_running_accounts(reason="خروج از برنامه")
            QTimer.singleShot(3000, QApplication.quit)
            event.ignore()
            return
        self.tray.hide()
        event.accept()


_CRASH_FAULT_FILE = None


def _install_crash_handlers() -> None:
    """Capture uncaught Python & native C++/Qt faults into %TEMP% crash logs without cluttering workspace."""
    global _CRASH_FAULT_FILE
    tmp_dir = Path(tempfile.gettempdir())
    py_log = tmp_dir / "connect_chat_crash.log"
    native_log = tmp_dir / "connect_chat_native_crash.log"

    try:
        _CRASH_FAULT_FILE = open(native_log, "a", encoding="utf-8", errors="replace")
        faulthandler.enable(file=_CRASH_FAULT_FILE, all_threads=True)
    except Exception:
        pass

    def _log_exc(prefix: str, exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        try:
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            tb_txt = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            with open(py_log, "a", encoding="utf-8", errors="replace") as fh:
                fh.write(f"\n[{ts}] {prefix}\n{tb_txt}\n")
        except Exception:
            pass
        try:
            sys.__excepthook__(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = lambda et, ev, tb: _log_exc("UNHANDLED MAIN/QT EXCEPTION", et, ev, tb)
    if hasattr(threading, "excepthook"):
        threading.excepthook = lambda args: _log_exc(
            f"UNHANDLED THREAD EXCEPTION ({getattr(args.thread, 'name', 'thread')})",
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
        )


def main() -> None:
    _install_crash_handlers()
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MaKeHazerim.DesktopApp.1")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(make_app_icon())
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    win = ChatWatcherWindow()
    win.show()
    QTimer.singleShot(140, win.maybe_show_first_launch_style_picker)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
