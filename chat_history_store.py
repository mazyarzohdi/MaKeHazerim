#!/usr/bin/env python3
"""
Persistent Per-Account Chat History Store for MaKeHazerim (Windows Desktop).

Stores recent Adobe Connect class chat messages locally per account and session
so students retain previous chats across disconnects, restarts, and earlier classes.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


MAX_SESSIONS_PER_ACCOUNT = 20
MAX_MESSAGES_PER_SESSION = 300
MAX_TOTAL_RESTORE_MESSAGES = 250


def _dedup_key(msg: Dict[str, Any]) -> Tuple[str, str, str, str]:
    return (
        str(msg.get("pod_id") or ""),
        str(msg.get("when_ms") or msg.get("when_str") or ""),
        str(msg.get("from_pid") or msg.get("sender") or ""),
        str(msg.get("text") or ""),
    )


def _sanitize_message(msg: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "pod_id": str(msg.get("pod_id") or ""),
        "pod_name": str(msg.get("pod_name") or ""),
        "when_str": str(msg.get("when_str") or ""),
        "when_ms": msg.get("when_ms"),
        "sender": str(msg.get("sender") or "ناشناس"),
        "from_pid": str(msg.get("from_pid") or ""),
        "recipient": str(msg.get("recipient") or ""),
        "type": int(msg.get("type", 0) or 0),
        "label": str(msg.get("label") or "پیام"),
        "text": str(msg.get("text") or ""),
        "is_history": True,
        "is_me": bool(msg.get("is_me", False)),
        "is_auto_bot": bool(msg.get("is_auto_bot", False)),
    }


class ChatHistoryStore:
    """Thread-safe JSON persistence for per-account class chat sessions."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._accounts: Dict[str, List[Dict[str, Any]]] = {}
        self._dirty = False
        self._last_save_mono = 0.0
        self.load()

    def load(self) -> None:
        with self._lock:
            self._accounts = {}
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return
                accs = raw.get("accounts")
                if not isinstance(accs, dict):
                    return
                for aid, entry in accs.items():
                    if not isinstance(entry, dict):
                        continue
                    sessions = entry.get("sessions")
                    if not isinstance(sessions, list):
                        continue
                    clean_sessions: List[Dict[str, Any]] = []
                    for s in sessions[:MAX_SESSIONS_PER_ACCOUNT]:
                        if not isinstance(s, dict):
                            continue
                        msgs = s.get("messages")
                        if not isinstance(msgs, list):
                            msgs = []
                        clean_sessions.append({
                            "id": str(s.get("id") or uuid.uuid4().hex[:10]),
                            "room_title": str(s.get("room_title") or ""),
                            "course_title": str(s.get("course_title") or ""),
                            "host": str(s.get("host") or ""),
                            "jalali_date": str(s.get("jalali_date") or ""),
                            "started_at": str(s.get("started_at") or ""),
                            "updated_at": float(s.get("updated_at") or 0.0),
                            "messages": [
                                _sanitize_message(m)
                                for m in msgs[-MAX_MESSAGES_PER_SESSION:]
                                if isinstance(m, dict) and str(m.get("text") or "").strip()
                            ],
                        })
                    self._accounts[str(aid)] = clean_sessions
            except Exception:
                self._accounts = {}

    def save(self, force: bool = False) -> None:
        with self._lock:
            if not self._dirty and not force:
                return
            now = time.monotonic()
            if not force and (now - self._last_save_mono) < 1.2:
                return
            payload = {
                "version": 1,
                "accounts": {
                    aid: {"sessions": sess_list[:MAX_SESSIONS_PER_ACCOUNT]}
                    for aid, sess_list in self._accounts.items()
                },
            }
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                tmp.replace(self.path)
                self._dirty = False
                self._last_save_mono = now
            except Exception:
                pass

    def start_or_resume_session(
        self,
        account_id: str,
        *,
        room_title: str = "",
        course_title: str = "",
        host: str = "",
        jalali_date: str = "",
        time_str: str = "",
    ) -> str:
        with self._lock:
            sessions = self._accounts.setdefault(str(account_id), [])
            now_ts = time.time()
            title_norm = (course_title or room_title or host).strip()
            # Resume latest session if same room/course within the last 6 hours
            if sessions:
                latest = sessions[0]
                latest_title = (latest.get("course_title") or latest.get("room_title") or latest.get("host") or "").strip()
                age = now_ts - float(latest.get("updated_at") or 0.0)
                if title_norm and latest_title == title_norm and age < 6 * 3600:
                    latest["updated_at"] = now_ts
                    if room_title:
                        latest["room_title"] = room_title
                    if course_title:
                        latest["course_title"] = course_title
                    self._dirty = True
                    self.save(force=True)
                    return str(latest["id"])

            sid = uuid.uuid4().hex[:12]
            sessions.insert(0, {
                "id": sid,
                "room_title": room_title.strip(),
                "course_title": course_title.strip(),
                "host": host.strip(),
                "jalali_date": jalali_date.strip(),
                "started_at": time_str.strip(),
                "updated_at": now_ts,
                "messages": [],
            })
            if len(sessions) > MAX_SESSIONS_PER_ACCOUNT:
                del sessions[MAX_SESSIONS_PER_ACCOUNT:]
            self._dirty = True
            self.save(force=True)
            return sid

    def update_session_title(self, account_id: str, session_id: str, room_title: str) -> None:
        if not session_id or not room_title.strip():
            return
        with self._lock:
            for s in self._accounts.get(str(account_id), []):
                if s.get("id") == session_id:
                    s["room_title"] = room_title.strip()
                    s["updated_at"] = time.time()
                    self._dirty = True
                    self.save()
                    return

    def append_message(self, account_id: str, session_id: str, msg: Dict[str, Any]) -> None:
        if not isinstance(msg, dict) or not str(msg.get("text") or "").strip():
            return
        if msg.get("is_session_divider"):
            return
        with self._lock:
            sessions = self._accounts.get(str(account_id), [])
            target: Optional[Dict[str, Any]] = None
            for s in sessions:
                if s.get("id") == session_id:
                    target = s
                    break
            if target is None:
                if not sessions:
                    return
                target = sessions[0]
            clean = _sanitize_message(msg)
            key = _dedup_key(clean)
            msgs: List[Dict[str, Any]] = target.setdefault("messages", [])
            # Avoid duplicates inside the same session
            for existing in msgs[-80:]:
                if _dedup_key(existing) == key:
                    return
            msgs.append(clean)
            if len(msgs) > MAX_MESSAGES_PER_SESSION:
                del msgs[:-MAX_MESSAGES_PER_SESSION]
            target["updated_at"] = time.time()
            self._dirty = True
            self.save()

    def get_sessions(self, account_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            out: List[Dict[str, Any]] = []
            for s in self._accounts.get(str(account_id), []):
                msgs = s.get("messages") or []
                if not msgs:
                    continue
                title = (s.get("course_title") or s.get("room_title") or s.get("host") or "کلاس").strip()
                out.append({
                    "id": str(s.get("id") or ""),
                    "title": title,
                    "room_title": str(s.get("room_title") or ""),
                    "course_title": str(s.get("course_title") or ""),
                    "jalali_date": str(s.get("jalali_date") or ""),
                    "started_at": str(s.get("started_at") or ""),
                    "updated_at": float(s.get("updated_at") or 0.0),
                    "message_count": len(msgs),
                })
            return out

    def get_session_messages(self, account_id: str, session_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            for s in self._accounts.get(str(account_id), []):
                if s.get("id") == session_id:
                    return [dict(m, account_id=str(account_id), is_history=True) for m in (s.get("messages") or [])]
            return []

    def get_recent_messages_for_startup(
        self,
        account_id: str,
        *,
        max_sessions: int = 3,
        max_messages: int = MAX_TOTAL_RESTORE_MESSAGES,
    ) -> List[Dict[str, Any]]:
        """Return recent saved sessions' messages (oldest -> newest) with session divider pills."""
        with self._lock:
            non_empty = [s for s in self._accounts.get(str(account_id), []) if s.get("messages")]
            if not non_empty:
                return []
            chosen = list(reversed(non_empty[:max_sessions]))
            result: List[Dict[str, Any]] = []
            for s in chosen:
                title = (s.get("course_title") or s.get("room_title") or s.get("host") or "کلاس قبلی").strip()
                jdate = str(s.get("jalali_date") or "").strip()
                st_time = str(s.get("started_at") or "").strip()
                meta = " • ".join(p for p in (title, jdate, st_time) if p)
                result.append({
                    "pod_id": "",
                    "pod_name": "",
                    "when_str": st_time,
                    "sender": "تاریخچه چت",
                    "from_pid": "history_divider",
                    "recipient": "",
                    "type": 4,
                    "label": "چت قبلی",
                    "text": f"تاریخچه جلسه: {meta}",
                    "is_history": True,
                    "is_me": False,
                    "is_auto_bot": True,
                    "is_session_divider": True,
                    "account_id": str(account_id),
                })
                for m in s.get("messages") or []:
                    mc = dict(m)
                    mc["account_id"] = str(account_id)
                    mc["is_history"] = True
                    result.append(mc)
            if len(result) > max_messages:
                result = result[-max_messages:]
            return result

    def search_messages(self, account_id: str, query: str, limit: int = 100) -> List[Dict[str, Any]]:
        q = (query or "").strip().lower()
        if not q:
            return []
        with self._lock:
            hits: List[Dict[str, Any]] = []
            for s in self._accounts.get(str(account_id), []):
                title = (s.get("course_title") or s.get("room_title") or s.get("host") or "کلاس").strip()
                jdate = str(s.get("jalali_date") or "").strip()
                for m in reversed(s.get("messages") or []):
                    hay = f"{m.get('sender', '')} {m.get('text', '')} {title}".lower()
                    if q in hay:
                        hit = dict(m)
                        hit["session_title"] = title
                        hit["session_date"] = jdate
                        hits.append(hit)
                        if len(hits) >= limit:
                            return hits
            return hits

    def clear_account_history(self, account_id: str) -> None:
        with self._lock:
            self._accounts.pop(str(account_id), None)
            self._dirty = True
            self.save(force=True)
