#!/usr/bin/env python3
"""
Persistent Bot Reports Store (JSON)

Records every Adobe Connect class/room session (manual or automated), including:
- Course/room title, entry mode (خودکار / دستی), server host, adapter & local IP
- Exact Iran join/leave time, Jalali date, duration, and leave reason
- All bot messages (auto-repeat, one-time greeting) and manual sent messages
- Key session stats (received messages, peak online users) and connection events
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from vadana_automation import (
    TEHRAN_TZ,
    format_jalali_full,
    format_jalali_numeric,
    to_persian_digits,
)

MAX_STORED_SESSIONS = 500
MAX_EVENTS_PER_SESSION = 60

KIND_LABELS: Dict[str, str] = {
    "auto_repeat": "ربات تکرار",
    "greeting": "پیام ورود",
    "manual": "ارسال دستی",
}


def format_duration_hms(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_duration_fa(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{to_persian_digits(h)} ساعت و {to_persian_digits(m)} دقیقه"
    if m > 0:
        return f"{to_persian_digits(m)} دقیقه و {to_persian_digits(s)} ثانیه"
    return f"{to_persian_digits(s)} ثانیه"


class BotReportStore:
    """Thread-safe-enough single-UI-thread JSON persistence for class & bot reports."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.sessions: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.sessions = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self.sessions = [s for s in raw if isinstance(s, dict)]
            elif isinstance(raw, dict) and isinstance(raw.get("sessions"), list):
                self.sessions = [s for s in raw["sessions"] if isinstance(s, dict)]
            else:
                self.sessions = []
        except Exception:
            self.sessions = []

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            trimmed = self.sessions[:MAX_STORED_SESSIONS]
            self.path.write_text(
                json.dumps({"version": 1, "sessions": trimmed}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def close_stale_active_sessions(self, reason: str = "خروج از برنامه", iran_dt: Optional[datetime] = None) -> int:
        now = (iran_dt or datetime.now(tz=TEHRAN_TZ)).astimezone(TEHRAN_TZ)
        changed = 0
        for s in self.sessions:
            if s.get("status") == "active":
                s["status"] = "ended"
                s["leave_reason"] = s.get("leave_reason") or reason
                if not s.get("leave_time"):
                    s["leave_time"] = now.strftime("%H:%M:%S")
                if s.get("duration_secs") is None:
                    try:
                        start_ep = float(s.get("join_epoch") or now.timestamp())
                        s["duration_secs"] = max(0.0, now.timestamp() - start_ep)
                    except Exception:
                        s["duration_secs"] = 0.0
                changed += 1
        if changed:
            self.save()
        return changed

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        for s in self.sessions:
            if s.get("id") == session_id:
                return s
        return None

    def start_session(
        self,
        entry_mode: str,
        room_title: str = "",
        course_title: str = "",
        host: str = "",
        adapter: str = "",
        local_ip: str = "",
        iran_dt: Optional[datetime] = None,
        account_id: str = "",
        account_label: str = "",
    ) -> Dict[str, Any]:
        now = (iran_dt or datetime.now(tz=TEHRAN_TZ)).astimezone(TEHRAN_TZ)
        sid = uuid.uuid4().hex[:12]
        display_title = (course_title or room_title or host or "کلاس بدون عنوان").strip()
        session: Dict[str, Any] = {
            "id": sid,
            "account_id": str(account_id or "").strip(),
            "account_label": str(account_label or "").strip(),
            "course_title": course_title.strip(),
            "room_title": room_title.strip(),
            "display_title": display_title,
            "entry_mode": "auto" if entry_mode == "auto" else "manual",
            "host": host.strip(),
            "adapter": adapter.strip(),
            "local_ip": local_ip.strip(),
            "user_name": "",
            "jalali_full": format_jalali_full(now),
            "jalali_num": format_jalali_numeric(now),
            "join_iso": now.isoformat(),
            "join_epoch": now.timestamp(),
            "join_time": now.strftime("%H:%M:%S"),
            "leave_iso": "",
            "leave_epoch": None,
            "leave_time": "",
            "duration_secs": None,
            "leave_reason": "",
            "status": "active",
            "received_count": 0,
            "peak_users": 0,
            "sent_messages": [],
            "events": [
                {"time": now.strftime("%H:%M:%S"), "text": f"شروع اتصال ({'خودکار' if entry_mode == 'auto' else 'دستی'})"}
            ],
        }
        self.sessions.insert(0, session)
        if len(self.sessions) > MAX_STORED_SESSIONS:
            self.sessions = self.sessions[:MAX_STORED_SESSIONS]
        self.save()
        return session

    def update_meta(
        self,
        session_id: str,
        *,
        room_title: Optional[str] = None,
        user_name: Optional[str] = None,
        host: Optional[str] = None,
        adapter: Optional[str] = None,
        local_ip: Optional[str] = None,
        peak_users: Optional[int] = None,
        received_delta: int = 0,
        persist: bool = True,
    ) -> Optional[Dict[str, Any]]:
        s = self.get_session(session_id)
        if s is None:
            return None
        dirty = False
        if room_title and room_title.strip():
            s["room_title"] = room_title.strip()
            s["display_title"] = (s.get("course_title") or s["room_title"]).strip()
            dirty = True
        if user_name and user_name.strip():
            s["user_name"] = user_name.strip()
            dirty = True
        if host and host.strip():
            s["host"] = host.strip()
            dirty = True
        if adapter is not None and adapter.strip():
            s["adapter"] = adapter.strip()
            dirty = True
        if local_ip is not None and local_ip.strip():
            s["local_ip"] = local_ip.strip()
            dirty = True
        if peak_users is not None and int(peak_users) > int(s.get("peak_users") or 0):
            s["peak_users"] = int(peak_users)
            dirty = True
        if received_delta:
            s["received_count"] = int(s.get("received_count") or 0) + int(received_delta)
            dirty = True
        if dirty and persist:
            self.save()
        return s

    def record_message(
        self,
        session_id: str,
        kind: str,
        text: str,
        pod_name: str = "",
        repeat_count: int = 0,
        iran_dt: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        s = self.get_session(session_id)
        if s is None:
            return None
        clean = str(text or "").strip()
        if not clean:
            return None
        now = (iran_dt or datetime.now(tz=TEHRAN_TZ)).astimezone(TEHRAN_TZ)
        entry = {
            "kind": kind if kind in KIND_LABELS else "manual",
            "text": clean,
            "pod_name": str(pod_name or "").strip(),
            "repeat_count": int(repeat_count or 0),
            "time": now.strftime("%H:%M:%S"),
            "iso": now.isoformat(),
        }
        s.setdefault("sent_messages", []).append(entry)
        self.save()
        return entry

    def record_event(
        self,
        session_id: str,
        text: str,
        iran_dt: Optional[datetime] = None,
        persist: bool = True,
    ) -> None:
        s = self.get_session(session_id)
        if s is None:
            return
        now = (iran_dt or datetime.now(tz=TEHRAN_TZ)).astimezone(TEHRAN_TZ)
        ev_list = s.setdefault("events", [])
        ev_list.append({"time": now.strftime("%H:%M:%S"), "text": str(text or "").strip()})
        if len(ev_list) > MAX_EVENTS_PER_SESSION:
            s["events"] = ev_list[-MAX_EVENTS_PER_SESSION:]
        if persist:
            self.save()

    def end_session(
        self,
        session_id: str,
        reason: str = "قطع ارتباط",
        iran_dt: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        s = self.get_session(session_id)
        if s is None:
            return None
        now = (iran_dt or datetime.now(tz=TEHRAN_TZ)).astimezone(TEHRAN_TZ)
        s["status"] = "ended"
        s["leave_iso"] = now.isoformat()
        s["leave_epoch"] = now.timestamp()
        s["leave_time"] = now.strftime("%H:%M:%S")
        s["leave_reason"] = reason or "قطع ارتباط"
        try:
            start_ep = float(s.get("join_epoch") or now.timestamp())
            s["duration_secs"] = max(0.0, now.timestamp() - start_ep)
        except Exception:
            s["duration_secs"] = 0.0
        self.record_event(session_id, f"خروج از کلاس ({s['leave_reason']})", iran_dt=now, persist=False)
        self.save()
        return s

    def delete_session(self, session_id: str) -> bool:
        before = len(self.sessions)
        self.sessions = [s for s in self.sessions if s.get("id") != session_id]
        if len(self.sessions) != before:
            self.save()
            return True
        return False

    def clear_all(self) -> None:
        self.sessions = [s for s in self.sessions if s.get("status") == "active"]
        self.save()

    def compute_stats(self, now_epoch: Optional[float] = None) -> Dict[str, Any]:
        total_secs = 0.0
        bot_msgs = 0
        manual_msgs = 0
        auto_sessions = 0
        ep_now = now_epoch if now_epoch is not None else datetime.now(tz=TEHRAN_TZ).timestamp()
        for s in self.sessions:
            if s.get("entry_mode") == "auto":
                auto_sessions += 1
            if s.get("status") == "active":
                total_secs += max(0.0, ep_now - float(s.get("join_epoch") or ep_now))
            else:
                total_secs += max(0.0, float(s.get("duration_secs") or 0.0))
            for m in s.get("sent_messages") or []:
                if m.get("kind") in ("auto_repeat", "greeting"):
                    bot_msgs += 1
                else:
                    manual_msgs += 1
        return {
            "total_sessions": len(self.sessions),
            "auto_sessions": auto_sessions,
            "total_secs": total_secs,
            "bot_msgs": bot_msgs,
            "manual_msgs": manual_msgs,
        }

    @staticmethod
    def format_session_text(s: Dict[str, Any], now_epoch: Optional[float] = None) -> str:
        title = s.get("display_title") or s.get("room_title") or "کلاس"
        mode = "خودکار" if s.get("entry_mode") == "auto" else "دستی"
        ep_now = now_epoch if now_epoch is not None else datetime.now(tz=TEHRAN_TZ).timestamp()
        if s.get("status") == "active":
            dur = format_duration_hms(max(0.0, ep_now - float(s.get("join_epoch") or ep_now)))
            leave = "در حال برگزاری"
        else:
            dur = format_duration_hms(float(s.get("duration_secs") or 0.0))
            leave = s.get("leave_time") or "نامشخص"

        lines = [
            f"=== {title} ===",
            f"تاریخ: {s.get('jalali_full', '')} ({s.get('jalali_num', '')})",
            f"نحوه ورود: {mode} | ورود: {s.get('join_time', '')} | خروج: {leave} | مدت: {dur}",
        ]
        if s.get("account_label"):
            lines.insert(1, f"اکانت: {s['account_label']}")
        if s.get("leave_reason"):
            lines.append(f"دلیل خروج: {s['leave_reason']}")
        meta_parts = []
        if s.get("user_name"):
            meta_parts.append(f"نام کاربری: {s['user_name']}")
        if s.get("host"):
            meta_parts.append(f"سرور: {s['host']}")
        if s.get("adapter"):
            ip_part = f" ({s['local_ip']})" if s.get("local_ip") else ""
            meta_parts.append(f"شبکه: {s['adapter']}{ip_part}")
        meta_parts.append(f"دریافتی: {s.get('received_count', 0)}")
        meta_parts.append(f"اوج کاربران: {s.get('peak_users', 0)}")
        lines.append(" | ".join(meta_parts))

        msgs = s.get("sent_messages") or []
        if msgs:
            lines.append(f"پیام‌های ارسالی ({len(msgs)}):")
            for m in msgs:
                k = KIND_LABELS.get(m.get("kind", ""), "پیام")
                if m.get("kind") == "auto_repeat" and m.get("repeat_count"):
                    k = f"{k} {m['repeat_count']}×"
                pod = f" ({m['pod_name']})" if m.get("pod_name") else ""
                lines.append(f"  [{m.get('time', '')}] [{k}]{pod}: {m.get('text', '')}")
        else:
            lines.append("پیام ارسالی: ثبت نشده است.")

        events = s.get("events") or []
        if events:
            lines.append("رویدادها:")
            for ev in events:
                lines.append(f"  [{ev.get('time', '')}] {ev.get('text', '')}")
        return "\n".join(lines)

    def export_text(self, sessions: List[Dict[str, Any]], now_epoch: Optional[float] = None) -> str:
        header = [
            "گزارش فعالیت ربات و کلاس‌ها — ما که حاضریم",
            f"تعداد جلسات در این خروجی: {len(sessions)}",
            "",
        ]
        blocks = [self.format_session_text(s, now_epoch=now_epoch) for s in sessions]
        return "\n".join(header) + ("\n\n".join(blocks) + "\n" if blocks else "موردی وجود ندارد.\n")
