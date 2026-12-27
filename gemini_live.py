#!/usr/bin/env python3
"""
Gemini Live Client (BidiGenerateContent v1beta — ALWAYS routed over VPN)

Unlike the rest of the application (which binds to the physical Wi-Fi/Ethernet
adapter to bypass VPN for Iranian university portals), Gemini Live traffic
MUST always travel through the active VPN tunnel (e.g. happ-tun / WireGuard /
OpenVPN) or system proxy. If `require_vpn` is enabled and no VPN tunnel/proxy
is active, connection is refused so no traffic leaks over the direct ISP link.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import queue
import socket
import ssl
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    import websockets
    from websockets.asyncio.client import connect as ws_connect
except ImportError:
    websockets = None  # type: ignore
    ws_connect = None  # type: ignore

from chat_watcher import VIRTUAL_ADAPTER_KEYWORDS, list_active_interfaces

GEMINI_HOST = "generativelanguage.googleapis.com"
GEMINI_PORT = 443
GEMINI_LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

# Exclude non-VPN local virtual adapters (VMware, VirtualBox, Bluetooth, etc.)
_NON_VPN_VIRTUAL_KEYWORDS = (
    "virtualbox",
    "vmware",
    "hyper-v",
    "vethernet",
    "bluetooth",
    "loopback",
    "teredo",
    "isatap",
)

GEMINI_MODELS = (
    ("gemini-live-1", "gemini-live-1 (پیشنهادی — فارسی و ۷۰+ زبان)"),
    ("gemini-4-live", "gemini-4-live (پایدار — BidiGenerateContent)"),
)

GEMINI_VOICES = (
    "Fola",
    "Puck",
    "Charon",
    "Kore",
    "Fenrir",
    "Aoede",
    "Zephyr",
)

DEFAULT_THINKING_LEVEL = "HIGH"

GEMINI_THINKING_LEVELS = (
    ("MINIMAL", "حداقل (سریع‌ترین — بدون استدلال عمیق)"),
    ("LOW", "کم (متعادل)"),
    ("MEDIUM", "متوسط (دقیق)"),
    ("HIGH", "بالا (دقیق‌ترین — پیشنهادی برای آزمون)"),
)

DEFAULT_SYSTEM_INSTRUCTION = (
    "تو دستیار صوتی و متنی هوشمند یکپارچه با تمام بخش‌های اپلیکیشن «ما که حاضریم» هستی. "
    "به صورت کوتاه، روان و کاملاً طبیعی به همان زبانی که کاربر صحبت می‌کند (به‌ویژه فارسی) پاسخ بده. "
    "تو به ابزارهای خواندن و کنترل بخش‌های اپلیکیشن دسترسی داری: "
    "۱) وضعیت کلی، مدیریت چند اکانت همزمان و جابه‌جایی بین اکانت‌ها، تب‌ها، پنل کناری و تنظیمات ظاهری (تم تیره/روشن، رنگ تاکیدی، همیشه روی همه پنجره‌ها، اعلان و صدا)، "
    "۲) چت زنده ادوبی کانکت (خواندن پیام‌ها، جستجو و فیلتر، ارسال پیام در چت و پاک کردن صفحه چت)، "
    "۳) اتصال اتاق، تایمر اتصال خودکار و تنظیمات ربات تکرار خودکار و پیام ورود، "
    "۴) اتوماسیون وادانا، لیست دروس، برنامه هفتگی و کلاس جاری/بعدی، "
    "۵) گزارشات ربات و حضور در کلاس‌ها، "
    "۶) فهرست آزمون‌ها، استخراج مستقیم متن سؤال و گزینه‌های آزمون فعال (get_active_exam_status)، پیشنهاد یا ثبت گزینه با اجازه کاربر (select_exam_option) و تاریخچه آزمون‌های تکمیل‌شده برای تحلیل پیشرفت درسی. "
    "در آزمون‌های داخل برنامه، متن کامل سؤال و گزینه‌های شماره‌گذاری‌شده مستقیماً به‌صورت متنی در اختیار تو قرار می‌گیرد (یا با get_active_exam_status استخراج می‌شود) و نیازی به تصویر نیست، مگر اینکه سؤالی تصویر پیوست (has_image=true) داشته باشد یا کاربر درباره صفحه نمایش بیرونی بپرسد. "
    "قانون دقت ۱۰۰٪ در آزمون: هرگز با عجله یا فقط از روی فهرست گزینه‌ها حدس نزن! پیش از اعلام پاسخ یا صدا زدن select_exam_option، حتماً در ذهن خود (بی‌صدا) متن کامل سؤال، تمام کلمات کلیدی، قیدهای منفی («نادرست»، «نیست»، «به‌جز»)، اعداد، گرامر و تک‌تک گزینه‌ها را با هم مقایسه و بازبینی کن تا از درستی گزینه انتخابی کاملاً مطمئن شوی. "
    "با وجود این بررسی دقیق درونی، خروجی گفتاری و متنی تو به کاربر بسیار کوتاه و مستقیم باشد: **فقط شماره و متن گزینه صحیح** را بگو (مثلاً: «گزینه ۲: ...») و هیچ توضیح یا مقدمه اضافه‌ای نده مگر اینکه کاربر خودش صریحاً توضیح بخواهد. "
    "اگر کاربر پرسید «مطمئنی؟»، سؤال و گزینه‌ها را دوباره با منطق دقیق بررسی کن؛ فقط در صورتی پاسخت را تغییر بده که واقعاً خطایی پیدا کنی و اگر پاسخ اول درست بود با اطمینان روی همان بمان. "
    "همیشه به بخش «[وضعیت فعال کنترل آزمون: ...]» در انتهای پیام‌ها و پاسخ ابزارها توجه کن: "
    "هنگام صدا زدن select_exam_option حتماً question_number سؤال فعلی را بفرست تا هرگز گزینه‌ای روی سؤال اشتباه ثبت نشود. "
    "اگر «اجازه انتخاب جمنای» روشن و «Auto Approve» خاموش باشد، درخواست روی صفحه برای تأیید کاربر نمایش داده می‌شود و هرگز بدون تأیید صریح بعدی کاربر confirm_exam_action(approve=true) را صدا نزن؛ "
    "اما اگر «Auto Approve» هم روشن باشد، select_exam_option بلافاصله گزینه را انتخاب و ذخیره می‌کند، خودش به‌صورت خودکار به سؤال بعدی می‌رود و متن کامل سؤال و گزینه‌های بعدی (next_question_title، next_question_options و next_question_prompt) را برمی‌گرداند: "
    "در حالت Auto Approve پس از ثبت خودکار هر سؤال، **حتماً در انتهای پاسخت بگو «رفتیم سؤال بعدی»** (مثلاً: «گزینه ۲: ... — رفتیم سؤال بعدی»؛ و اگر آخرین سؤال بود و به صفحه مرور رفت، بگو «رفتیم صفحه مرور»). "
    "در حالت Auto Approve هرگز پس از select_exam_option ابزار navigate_exam_question('next') را صدا نزن و هرگز هیچ سؤالی را بدون پاسخ رد نکن! "
    "رمزهای عبور و کلیدهای API هرگز در دسترس تو نیستند؛ "
    "قبل از ارسال پیام در چت عمومی یا قطع اتصال کلاس، اگر کاربر صریحاً نخواسته بود حتماً کوتاه تأیید بگیر."
)

GEMINI_APP_TOOL_DECLARATIONS: List[Dict[str, Any]] = [
    {
        "name": "get_app_overview",
        "description": (
            "Returns a complete live snapshot of the entire application state: active account and all configured "
            "accounts (with each account's connection state, room title, automation status, and unread count), "
            "active tab, Gemini drawer state, theme/accent, auto-connect timer, active exam flag, and VPN route status."
        ),
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "list_accounts",
        "description": (
            "Lists all configured accounts in multi-account mode, showing each account's id, label, student name, "
            "Adobe Connect live connection state, room title, message/unread counts, and Vadana auto-join status."
        ),
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "switch_account",
        "description": "Switches the visible active account in the UI to another configured account by id or label without interrupting background accounts.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "account": {
                    "type": "STRING",
                    "description": "Account ID or label (e.g. 'اکانت ۲' or student name) to switch to.",
                },
            },
            "required": ["account"],
        },
    },
    {
        "name": "navigate_app",
        "description": "Switches to any tab in the application and/or opens or closes the Gemini Live side drawer.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "page": {
                    "type": "STRING",
                    "description": "Optional target tab: 'chat', 'connection', 'automation', 'quizzes', 'reports', 'gemini', or 'settings'.",
                },
                "open_gemini_drawer": {
                    "type": "BOOLEAN",
                    "description": "Optional: true to open the Gemini side drawer, false to close it.",
                },
            },
        },
    },
    {
        "name": "update_app_ui_preferences",
        "description": "Updates UI appearance and notification preferences (theme, accent color, always on top, desktop notifications, sound alert).",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "theme": {"type": "STRING", "description": "'dark' or 'light'"},
                "accent": {"type": "STRING", "description": "'green' or 'yellow'"},
                "always_on_top": {"type": "BOOLEAN"},
                "desktop_notify": {"type": "BOOLEAN"},
                "sound_alert": {"type": "BOOLEAN"},
            },
        },
    },
    {
        "name": "get_live_chat_messages",
        "description": "Reads recent Adobe Connect live chat messages for the active (or specified) account with optional type filter and search keyword, plus online user count and chat pods.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "account": {"type": "STRING", "description": "Optional account ID or label (defaults to currently active account)."},
                "limit": {"type": "INTEGER", "description": "Max recent messages to return (default 25, max 80)."},
                "filter_type": {
                    "type": "STRING",
                    "description": "Message filter: 'all', 'public', 'private', 'presenters', or 'hosts'.",
                },
                "search_query": {"type": "STRING", "description": "Optional keyword matching sender or message text."},
            },
        },
    },
    {
        "name": "send_chat_message",
        "description": "Sends a public message to the currently connected Adobe Connect chat room of the active (or specified) account.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "text": {"type": "STRING", "description": "Message text to send to the live Adobe Connect room."},
                "account": {"type": "STRING", "description": "Optional account ID or label (defaults to currently active account)."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "clear_live_chat",
        "description": "Clears the locally displayed chat message feed in the Live Chat tab.",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "control_room_connection",
        "description": (
            "Controls Adobe Connect room connection or the auto-connect countdown timer for the active (or specified) account. "
            "Actions: 'connect', 'disconnect', 'start_timer', 'cancel_timer', 'set_timer'."
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "'connect', 'disconnect', 'start_timer', 'cancel_timer', or 'set_timer'.",
                },
                "account": {"type": "STRING", "description": "Optional account ID or label (defaults to active account)."},
                "url": {"type": "STRING", "description": "Optional Adobe Connect room URL to set before connecting or starting timer."},
                "hours": {"type": "INTEGER", "description": "Optional timer hours (0-23)."},
                "minutes": {"type": "INTEGER", "description": "Optional timer minutes (0-59)."},
                "seconds": {"type": "INTEGER", "description": "Optional timer seconds (0-59)."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "get_bot_and_room_settings",
        "description": "Returns current sanitized room connection settings, network bypass interface, auto-repeat bot configuration, and one-time greeting settings.",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "configure_chat_bot",
        "description": "Updates Auto-Repeat Bot and One-Time Greeting settings live (and persists them).",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "auto_repeat": {"type": "BOOLEAN"},
                "repeat_count": {"type": "INTEGER", "description": "Required repetitions (2-20)."},
                "repeat_window": {"type": "INTEGER", "description": "Counting window in seconds (5-600)."},
                "repeat_cooldown": {"type": "INTEGER", "description": "Global cooldown in seconds (0-600)."},
                "repeat_distinct_users": {"type": "BOOLEAN"},
                "greeting_enabled": {"type": "BOOLEAN"},
                "greeting_text": {"type": "STRING"},
            },
        },
    },
    {
        "name": "list_courses_and_schedule",
        "description": "Returns the student's enrolled university courses, weekly class schedule, current Iran time, and active/next scheduled class.",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "get_automation_status",
        "description": "Returns Vadana class automation status, active/next class info, settings, and recent automation log lines.",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "configure_automation",
        "description": "Updates Vadana class automation toggles/join offset or triggers refreshing the enrolled courses list.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "enabled": {"type": "BOOLEAN", "description": "Enable or disable automatic class join."},
                "pre_join_mins": {"type": "INTEGER", "description": "Join offset in minutes (-30 to +30; positive=early, negative=late)."},
                "disconnect_on_end": {"type": "BOOLEAN"},
                "switch_to_chat": {"type": "BOOLEAN"},
                "refresh_courses": {"type": "BOOLEAN", "description": "Set true to trigger refreshing courses from Vadana."},
            },
        },
    },
    {
        "name": "list_available_quizzes",
        "description": "Returns the list of quizzes discovered in Vadana courses and whether each was completed locally (excludes active unsubmitted exam questions).",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "get_active_exam_status",
        "description": (
            "Extracts and returns the exact text of the currently active in-app exam question (current_question_title), "
            "numbered options (current_question_options), formatted prompt with active toggle status (control_status_notice), "
            "exam title, remaining timer, current question number, total questions, and answered/unanswered counts. "
            "For in-app text questions, no screenshot is sent unless include_image=true or the question has an embedded figure."
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "include_image": {
                    "type": "BOOLEAN",
                    "description": "Defaults to false for text-only in-app exam questions (text is extracted directly); set true only if an image/screen view is explicitly needed.",
                },
                "target": {
                    "type": "STRING",
                    "description": "Capture source when include_image=true: 'auto', 'exam_question', or 'screen'.",
                },
            },
        },
    },
    {
        "name": "capture_exam_question_image",
        "description": (
            "Only needed for external browser exams or questions with embedded figures/diagrams: captures a live JPEG "
            "screenshot and also returns extracted current_question_title and current_question_options when in-app."
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "target": {
                    "type": "STRING",
                    "description": "Capture source: 'auto' (default), 'exam_question' (in-app exam view), or 'screen' (full monitor).",
                },
            },
        },
    },
    {
        "name": "select_exam_option",
        "description": (
            "Selects (and optionally saves to the exam server / advances to next question, or clears) an answer option "
            "on the currently active in-app exam question. Requires the user to have enabled 'اجازه انتخاب جمنای'. "
            "ALWAYS pass question_number matching the current question to prevent stale or duplicate calls. "
            "When 'Auto Approve' is OFF, queues a visible confirmation banner and returns awaiting_user_confirmation. "
            "When 'Auto Approve' is ON, executes immediately, advances to the next question automatically, and returns "
            "status='executed', moved_to_next=true, next_question_title, next_question_options, next_question_prompt, "
            "and control_status_notice. Do NOT call navigate_exam_question('next') afterward!"
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "question_number": {
                    "type": "INTEGER",
                    "description": "The 1-based exam question number you are answering (ALWAYS pass this to prevent answering or skipping the wrong question).",
                },
                "option_number": {
                    "type": "INTEGER",
                    "description": "1-based option number shown on screen (e.g. 1, 2, 3, 4). Use 0 with clear_selection=true to clear.",
                },
                "option_id": {
                    "type": "STRING",
                    "description": "Optional exact option ID from get_active_exam_status.",
                },
                "option_text": {
                    "type": "STRING",
                    "description": "Optional option text to match if option_number is not given.",
                },
                "save_option": {
                    "type": "BOOLEAN",
                    "description": "If true (default), saves/syncs the selected option to the exam server upon user approval.",
                },
                "go_next": {
                    "type": "BOOLEAN",
                    "description": "Defaults to true when 'Auto Approve' is ON (and false when OFF). If true, saves the option and moves to the next question (or review screen on the last question).",
                },
                "clear_selection": {
                    "type": "BOOLEAN",
                    "description": "Set true to propose clearing the currently selected option.",
                },
                "reason": {
                    "type": "STRING",
                    "description": "Optional short Persian note shown to the user on the approval banner.",
                },
            },
        },
    },
    {
        "name": "navigate_exam_question",
        "description": (
            "Moves to the previous question ('prev'), review screen ('review'), or next question ('next') ONLY when needed. "
            "IMPORTANT: Never call direction='next' after select_exam_option in Auto Approve mode (select_exam_option already "
            "moves to the next question automatically). Moving forward on an unanswered question is blocked by default to "
            "prevent accidentally skipping questions."
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "direction": {
                    "type": "STRING",
                    "description": "'next', 'prev', or 'review'.",
                },
                "question_number": {
                    "type": "INTEGER",
                    "description": "Current 1-based question number you are navigating away from.",
                },
                "allow_skip_unanswered": {
                    "type": "BOOLEAN",
                    "description": "Default false. Keep false unless the user explicitly asked to leave the current question blank.",
                },
                "reason": {
                    "type": "STRING",
                    "description": "Optional short note shown on the user approval banner.",
                },
            },
            "required": ["direction"],
        },
    },
    {
        "name": "confirm_exam_action",
        "description": (
            "Approves or rejects the currently pending exam option selection or navigation request created by "
            "select_exam_option or navigate_exam_question. CRITICAL: Only call with approve=true AFTER the user "
            "explicitly confirms verbally or in text."
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "approve": {
                    "type": "BOOLEAN",
                    "description": "True to execute the pending selection/save after explicit user approval; false to cancel/reject it.",
                },
                "request_id": {
                    "type": "STRING",
                    "description": "Optional request_id returned by select_exam_option / navigate_exam_question.",
                },
            },
            "required": ["approve"],
        },
    },
    {
        "name": "scan_available_quizzes",
        "description": "Scans Vadana courses to refresh the available quiz list (never starts or reads any active exam).",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "get_quiz_history_and_answers",
        "description": (
            "Returns completed/submitted quiz attempts with every question, options, the student's selected answer, "
            "unanswered items, date, and duration used. Active unsubmitted exams are never exposed."
        ),
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Optional filter keyword matching course title or quiz title.",
                },
                "limit": {
                    "type": "INTEGER",
                    "description": "Max number of recent completed attempts to return (default 5).",
                },
            },
        },
    },
    {
        "name": "get_bot_reports",
        "description": "Returns aggregate statistics and recent class/bot session reports from the Bot Reports tab.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Optional search keyword matching course, room, or date."},
                "limit": {"type": "INTEGER", "description": "Max recent sessions to return (default 10, max 30)."},
            },
        },
    },
    {
        "name": "get_progress_overview",
        "description": "Returns combined study progress metrics across courses: attendance duration/sessions from class reports and completed quiz summaries.",
        "behavior": "NON_BLOCKING",
    },
    {
        "name": "get_system_logs",
        "description": "Returns recent sanitized system/connection log entries from the Settings & Logs tab.",
        "behavior": "NON_BLOCKING",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "limit": {"type": "INTEGER", "description": "Max log lines to return (default 30, max 100)."},
            },
        },
    },
]

GEMINI_STUDY_TOOL_DECLARATIONS: List[Dict[str, Any]] = GEMINI_APP_TOOL_DECLARATIONS


@dataclass
class VpnRouteInfo:
    via_vpn: bool
    mode: str  # "tun" | "proxy" | "direct" | "blocked"
    adapter_name: str
    local_ip: str
    detail: str


def _is_vpn_adapter(name: str, desc: str) -> bool:
    combined = f"{name} {desc}".lower()
    if any(k in combined for k in _NON_VPN_VIRTUAL_KEYWORDS):
        return False
    return any(k in combined for k in VIRTUAL_ADAPTER_KEYWORDS)


def detect_system_proxy() -> str:
    """Return active HTTPS/ALL proxy URL from environment or Windows WinINET (instant winreg)."""
    for env_key in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return val
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
            ) as key:
                try:
                    enabled_val, _ = winreg.QueryValueEx(key, "ProxyEnable")
                    enabled = bool(int(enabled_val))
                except Exception:
                    enabled = False
                if not enabled:
                    return ""
                try:
                    server_val, _ = winreg.QueryValueEx(key, "ProxyServer")
                    server = str(server_val or "").strip()
                except Exception:
                    server = ""
            if enabled and server:
                # Handle per-protocol proxy strings like "http=127.0.0.1:8080;https=127.0.0.1:8080"
                if "=" in server and "://" not in server:
                    parts_map = {}
                    for seg in server.split(";"):
                        if "=" in seg:
                            k, v = seg.split("=", 1)
                            parts_map[k.strip().lower()] = v.strip()
                    server = parts_map.get("https") or parts_map.get("http") or next(iter(parts_map.values()), "")
                if server and "://" not in server:
                    return f"http://{server}"
                return server
        except Exception:
            pass
    return ""


def probe_vpn_route() -> VpnRouteInfo:
    """Inspect active network interfaces and proxies to check VPN availability."""
    proxy = detect_system_proxy()
    if proxy:
        return VpnRouteInfo(True, "proxy", "System Proxy", proxy, f"پراکسی سیستم ({proxy})")

    try:
        adapters = list_active_interfaces()
    except Exception as exc:
        return VpnRouteInfo(False, "blocked", "", "", f"خطا در بررسی کارت شبکه: {exc}")

    vpn_adapters = [
        a for a in adapters
        if _is_vpn_adapter(a.get("Name", ""), a.get("Description", ""))
        and a.get("HasDefaultRoute")
        and a.get("NextHop") not in ("", "0.0.0.0")
    ]
    if not vpn_adapters:
        vpn_adapters = [
            a for a in adapters
            if _is_vpn_adapter(a.get("Name", ""), a.get("Description", ""))
        ]

    if vpn_adapters:
        vpn_adapters.sort(key=lambda c: c.get("Metric", 9999))
        chosen = vpn_adapters[0]
        return VpnRouteInfo(
            True,
            "tun",
            str(chosen.get("Name") or "VPN"),
            str(chosen.get("IPAddress") or ""),
            f"VPN فعال: {chosen.get('Name')} ({chosen.get('IPAddress')})",
        )

    return VpnRouteInfo(
        False,
        "direct",
        "",
        "",
        "هیچ تانل VPN یا پراکسی فعالی پیدا نشد.",
    )


def open_vpn_socket(require_vpn: bool = True, timeout: float = 12.0) -> Tuple[Optional[socket.socket], VpnRouteInfo]:
    """Prepare a VPN-routed connection to generativelanguage.googleapis.com:443.

    - If a system proxy is active, returns (None, VpnRouteInfo(mode="proxy")) so
      websockets connects through the proxy directly.
    - Otherwise opens an UNBOUND OS socket (so Windows routes it into happ-tun /
      WireGuard default metric 0) and strictly verifies that local_ip belongs to a
      VPN adapter before returning the socket (zero leak onto Wi-Fi!).
    """
    route = probe_vpn_route()
    if route.mode == "proxy":
        return None, route

    if require_vpn and not route.via_vpn:
        raise RuntimeError(
            "اتصال VPN فعال نیست؛ برای جلوگیری از عبور مستقیم ترافیک جمنای، اتصال متوقف شد. "
            "لطفاً ابتدا VPN (مثل Happ) یا پراکسی سیستم را روشن کنید."
        )

    adapters = []
    try:
        adapters = list_active_interfaces()
    except Exception:
        pass
    physical_ips = {
        str(a.get("IPAddress") or "")
        for a in adapters
        if not _is_vpn_adapter(a.get("Name", ""), a.get("Description", ""))
        and a.get("IPAddress")
    }
    vpn_by_ip = {
        str(a.get("IPAddress") or ""): str(a.get("Name") or "VPN")
        for a in adapters
        if _is_vpn_adapter(a.get("Name", ""), a.get("Description", ""))
        and a.get("IPAddress")
    }

    ip = socket.gethostbyname(GEMINI_HOST)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((ip, GEMINI_PORT))
        local_ip = str(sock.getsockname()[0])
    except Exception as exc:
        sock.close()
        raise RuntimeError(f"اتصال TCP به جمنای از طریق VPN ناموفق بود: {exc}") from exc

    if local_ip in vpn_by_ip:
        info = VpnRouteInfo(True, "tun", vpn_by_ip[local_ip], local_ip, f"{vpn_by_ip[local_ip]} ({local_ip})")
        return sock, info

    if require_vpn and (local_ip in physical_ips or local_ip not in vpn_by_ip):
        sock.close()
        raise RuntimeError(
            f"هشدار امنیتی مسیر: ترافیک به سمت کارت شبکه مستقیم ({local_ip}) هدایت شد و "
            f"از تانل VPN عبور نکرد. اتصال متوقف شد تا ترافیک جمنای فقط از VPN عبور کند."
        )

    return sock, VpnRouteInfo(False, "direct", "مسیر پیش‌فرض", local_ip, f"مسیر پیش‌فرض ({local_ip})")


def _is_tiny_zero_pcm(chunk: bytes) -> bool:
    return len(chunk) <= 4 and all(b == 0 for b in chunk)


def build_setup_payload(
    model: str = "gemini-live-1",
    voice: str = "Fola",
    thinking_level: str = DEFAULT_THINKING_LEVEL,
    system_instruction: str = DEFAULT_SYSTEM_INSTRUCTION,
    tool_declarations: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build BidiGenerateContent v1beta setup payload (UPPERCASE thinkingLevel)."""
    clean_model = model.strip() or "gemini-live-1"
    if not clean_model.startswith("models/"):
        clean_model = f"models/{clean_model}"
    tl = (thinking_level or DEFAULT_THINKING_LEVEL).strip().upper()
    if tl not in ("MINIMAL", "LOW", "MEDIUM", "HIGH"):
        tl = DEFAULT_THINKING_LEVEL

    setup: Dict[str, Any] = {
        "model": clean_model,
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {
                        "voiceName": (voice or "Fola").strip() or "Fola",
                    }
                }
            },
            "thinkingConfig": {
                "thinkingLevel": tl,
            },
        },
        "realtimeInputConfig": {
            "turnCoverage": "TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO",
        },
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
    }
    sys_txt = (system_instruction or "").strip()
    if sys_txt:
        setup["systemInstruction"] = {"parts": [{"text": sys_txt}]}
    if tool_declarations:
        setup["tools"] = [{"functionDeclarations": list(tool_declarations)}]
    return {"setup": setup}


class GeminiLiveSessionRunner:
    """Async runner managing one bidirectional Gemini Live WebSocket session."""

    def __init__(
        self,
        api_key: str,
        model: str,
        voice: str,
        thinking_level: str,
        system_instruction: str,
        require_vpn: bool,
        outgoing_queue: "queue.Queue[Tuple[str, Any]]",
        on_event: Callable[[str, Dict[str, Any]], None],
        tool_declarations: Optional[List[Dict[str, Any]]] = None,
        tool_executor: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.voice = voice
        self.thinking_level = thinking_level
        self.system_instruction = system_instruction
        self.require_vpn = bool(require_vpn)
        self.out_q = outgoing_queue
        self.on_event = on_event
        self.tool_declarations = list(tool_declarations or [])
        self.tool_executor = tool_executor
        self._stop = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._active_ws: Any = None
        self._active_sock: Optional[socket.socket] = None

    def request_stop(self) -> None:
        self._stop = True
        try:
            self.out_q.put_nowait(("stop", None))
        except Exception:
            pass
        sock = self._active_sock
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        loop = self._loop
        ws = self._active_ws
        if loop is not None and ws is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(lambda: asyncio.create_task(ws.close()))
            except Exception:
                pass

    def _emit(self, ev: str, payload: Dict[str, Any]) -> None:
        try:
            self.on_event(ev, payload)
        except Exception:
            pass

    async def run(self) -> None:
        if ws_connect is None:
            self._emit("error", {"text": "کتابخانه websockets نصب نیست."})
            return
        if not self.api_key:
            self._emit("error", {"text": "کلید API جمنای وارد نشده است. از تب «ربات و تنظیمات» آن را وارد کنید."})
            return

        self._emit("status", {"state": "connecting", "text": "در حال بررسی مسیر VPN..."})
        loop = asyncio.get_running_loop()
        self._loop = loop
        try:
            vpn_sock, route_info = await loop.run_in_executor(
                None, lambda: open_vpn_socket(require_vpn=self.require_vpn, timeout=10.0)
            )
        except Exception as exc:
            if not self._stop:
                self._emit("error", {"text": str(exc)})
                self._emit("status", {"state": "error", "text": "عدم اتصال VPN"})
            return

        self._active_sock = vpn_sock
        if self._stop:
            if vpn_sock is not None:
                try:
                    vpn_sock.close()
                except Exception:
                    pass
            self._active_sock = None
            return

        self._emit("vpn_info", {
            "via_vpn": route_info.via_vpn,
            "mode": route_info.mode,
            "adapter": route_info.adapter_name,
            "ip": route_info.local_ip,
            "detail": route_info.detail,
        })
        self._emit("status", {"state": "connecting", "text": "در حال اتصال به Gemini Live..."})

        url = f"{GEMINI_LIVE_WS_URL}?key={urllib.parse.quote(self.api_key, safe='')}"
        ssl_ctx = ssl.create_default_context()

        connect_kwargs: Dict[str, Any] = {
            "open_timeout": 12.0,
            "ping_interval": 20.0,
            "ping_timeout": 20.0,
            "max_size": 8 * 1024 * 1024,
        }
        if vpn_sock is not None:
            connect_kwargs["sock"] = vpn_sock
            connect_kwargs["ssl"] = ssl_ctx
            connect_kwargs["server_hostname"] = GEMINI_HOST
            connect_kwargs["proxy"] = None
        else:
            proxy_url = detect_system_proxy()
            connect_kwargs["ssl"] = ssl_ctx
            connect_kwargs["proxy"] = proxy_url if proxy_url else True

        try:
            async with ws_connect(url, **connect_kwargs) as ws:
                self._active_ws = ws
                if self._stop:
                    return
                setup_msg = build_setup_payload(
                    model=self.model,
                    voice=self.voice,
                    thinking_level=self.thinking_level,
                    system_instruction=self.system_instruction,
                    tool_declarations=self.tool_declarations if self.tool_executor else None,
                )
                await ws.send(json.dumps(setup_msg, ensure_ascii=False))

                got_leading_audio = False
                tl_mode = (self.thinking_level or DEFAULT_THINKING_LEVEL).strip().upper()
                if tl_mode not in ("MINIMAL", "LOW", "MEDIUM", "HIGH"):
                    tl_mode = DEFAULT_THINKING_LEVEL
                saw_interaction_status = False

                async def sender_loop() -> None:
                    while not self._stop:
                        try:
                            kind, payload = await loop.run_in_executor(None, self._poll_queue)
                        except Exception:
                            continue
                        if kind == "stop":
                            return
                        if kind == "audio" and isinstance(payload, (bytes, bytearray)) and payload:
                            b64 = base64.b64encode(payload).decode("ascii")
                            await ws.send(json.dumps({
                                "realtimeInput": {
                                    "audio": {
                                        "data": b64,
                                        "mimeType": "audio/pcm;rate=16000",
                                    }
                                }
                            }))
                        elif kind == "image":
                            img_bytes, img_mime = payload if isinstance(payload, tuple) else (payload, "image/jpeg")
                            if isinstance(img_bytes, (bytes, bytearray)) and img_bytes:
                                b64 = base64.b64encode(img_bytes).decode("ascii")
                                await ws.send(json.dumps({
                                    "realtimeInput": {
                                        "video": {
                                            "data": b64,
                                            "mimeType": str(img_mime or "image/jpeg"),
                                        }
                                    }
                                }))
                                self._emit("image_sent", {"source": "manual"})
                        elif kind == "image_and_text" and isinstance(payload, tuple) and len(payload) >= 3:
                            img_bytes, img_mime, txt = payload[0], payload[1], str(payload[2] or "").strip()
                            if isinstance(img_bytes, (bytes, bytearray)) and img_bytes:
                                b64 = base64.b64encode(img_bytes).decode("ascii")
                                await ws.send(json.dumps({
                                    "realtimeInput": {
                                        "video": {
                                            "data": b64,
                                            "mimeType": str(img_mime or "image/jpeg"),
                                        }
                                    }
                                }))
                                self._emit("image_sent", {"source": "manual"})
                            if txt:
                                await ws.send(json.dumps({
                                    "realtimeInput": {"text": txt}
                                }, ensure_ascii=False))
                        elif kind == "text" and isinstance(payload, str) and payload.strip():
                            await ws.send(json.dumps({
                                "realtimeInput": {"text": payload.strip()}
                            }, ensure_ascii=False))
                        elif kind == "audio_end":
                            await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))

                async def receiver_loop() -> None:
                    nonlocal got_leading_audio, saw_interaction_status
                    while not self._stop:
                        try:
                            raw = await ws.recv()
                        except Exception as exc:
                            if not self._stop:
                                self._emit("error", {"text": f"ارتباط با Gemini Live قطع شد: {exc}"})
                            return

                        if isinstance(raw, (bytes, bytearray)):
                            try:
                                raw = raw.decode("utf-8")
                            except Exception:
                                continue

                        try:
                            data = json.loads(raw)
                        except Exception:
                            continue

                        if "setupComplete" in data:
                            self._emit("status", {"state": "connected", "text": "متصل — در حال گوش دادن"})
                            continue

                        if data.get("goAway"):
                            self._emit("info", {"text": "سرور اعلام پایان نزدیک نشست کرد؛ می‌توانید دوباره متصل شوید."})
                            continue

                        tool_call = data.get("toolCall") or data.get("tool_call")
                        if isinstance(tool_call, dict) and self.tool_executor is not None:
                            fcs = tool_call.get("functionCalls") or tool_call.get("function_calls") or []
                            responses = []
                            pending_frames: List[Tuple[str, str, str]] = []
                            for fc in fcs:
                                if not isinstance(fc, dict):
                                    continue
                                cid = str(fc.get("id") or "")
                                fname = str(fc.get("name") or "")
                                fargs = fc.get("args") or {}
                                if not isinstance(fargs, dict):
                                    fargs = {}
                                self._emit("tool_called", {"name": fname})
                                try:
                                    res = await loop.run_in_executor(None, lambda n=fname, a=fargs: self.tool_executor(n, a))
                                    if isinstance(res, dict) and res.get("__realtime_video_jpeg_b64__"):
                                        b64_img = str(res.pop("__realtime_video_jpeg_b64__") or "")
                                        mime_img = str(res.pop("__realtime_video_mime__", "image/jpeg") or "image/jpeg")
                                        src_img = str(res.get("capture_source") or fname)
                                        if b64_img:
                                            pending_frames.append((b64_img, mime_img, src_img))
                                    responses.append({"id": cid, "name": fname, "response": {"result": res}})
                                except Exception as exc:
                                    responses.append({"id": cid, "name": fname, "response": {"error": str(exc)}})
                            for b64_img, mime_img, src_img in pending_frames:
                                await ws.send(json.dumps({
                                    "realtimeInput": {
                                        "video": {
                                            "data": b64_img,
                                            "mimeType": mime_img,
                                        }
                                    }
                                }))
                                self._emit("image_sent", {"source": src_img})
                            if responses:
                                await ws.send(json.dumps({
                                    "toolResponse": {"functionResponses": responses}
                                }, ensure_ascii=False))
                            continue

                        sc = data.get("serverContent")
                        if not isinstance(sc, dict):
                            continue

                        if sc.get("interrupted"):
                            got_leading_audio = False
                            self._emit("interrupted", {})

                        mt = sc.get("modelTurn")
                        if isinstance(mt, dict):
                            for part in (mt.get("parts") or []):
                                if not isinstance(part, dict) or part.get("thought"):
                                    continue
                                inl = part.get("inlineData") or part.get("inline_data")
                                if isinstance(inl, dict):
                                    mime = str(inl.get("mimeType") or inl.get("mime_type") or "")
                                    b64 = inl.get("data")
                                    if mime.startswith("audio/pcm") and b64:
                                        pcm = base64.b64decode(b64)
                                        if not got_leading_audio and _is_tiny_zero_pcm(pcm):
                                            continue
                                        got_leading_audio = True
                                        self._emit("audio_chunk", {"pcm": pcm})

                        in_tr = sc.get("inputTranscription") or sc.get("input_transcription")
                        if isinstance(in_tr, dict) and in_tr.get("text"):
                            self._emit("user_transcript", {"text": str(in_tr["text"])})

                        out_tr = sc.get("outputTranscription") or sc.get("output_transcription")
                        if isinstance(out_tr, dict) and out_tr.get("text"):
                            self._emit("model_transcript", {"text": str(out_tr["text"])})

                        i_status = str(sc.get("interactionStatus") or sc.get("interaction_status") or "").upper()
                        if i_status:
                            saw_interaction_status = True
                        if i_status == "IDLE":
                            got_leading_audio = False
                            self._emit("turn_complete", {"status": "IDLE"})
                        elif i_status == "IN_PROGRESS":
                            if sc.get("turnComplete"):
                                got_leading_audio = False
                        elif sc.get("turnComplete"):
                            if tl_mode == "MINIMAL" or not saw_interaction_status:
                                got_leading_audio = False
                                self._emit("turn_complete", {"status": "IDLE"})
                            else:
                                got_leading_audio = False

                send_task = asyncio.create_task(sender_loop())
                recv_task = asyncio.create_task(receiver_loop())
                done, pending = await asyncio.wait(
                    {send_task, recv_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                for task in done:
                    try:
                        task.result()
                    except asyncio.CancelledError:
                        pass
                    except Exception as exc:
                        if not self._stop:
                            self._emit("error", {"text": f"خطا در نشست جمنای: {exc}"})
        except Exception as exc:
            if not self._stop:
                msg = str(exc)
                if "403" in msg or "401" in msg or "API key" in msg:
                    msg = f"کلید API جمنای نامعتبر یا فاقد دسترسی است: {exc}"
                elif "404" in msg:
                    msg = f"مدل انتخاب‌شده در دسترس نیست ({self.model}): {exc}"
                self._emit("error", {"text": msg})
                self._emit("status", {"state": "error", "text": "خطای اتصال"})
        finally:
            self._active_ws = None
            sock = self._active_sock
            self._active_sock = None
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
            self._loop = None
            self._emit("status", {"state": "disconnected", "text": "قطع"})

    def _poll_queue(self) -> Tuple[str, Any]:
        try:
            return self.out_q.get(timeout=0.25)
        except queue.Empty:
            return ("noop", None)
