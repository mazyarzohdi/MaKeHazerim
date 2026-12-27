#!/usr/bin/env python3
"""
Persistent Completed Quiz History Store (quiz_history.json)

Stores completed/submitted quiz attempts (questions, options, student's answers,
duration used, timestamps, course info) so Gemini Live can review the student's
answers and generate accurate progress reports across courses.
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
)

MAX_STORED_ATTEMPTS = 200


class QuizHistoryStore:
    """Simple JSON persistence for completed student quiz attempts."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.attempts: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.attempts = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("attempts"), list):
                self.attempts = [a for a in raw["attempts"] if isinstance(a, dict)]
            elif isinstance(raw, list):
                self.attempts = [a for a in raw if isinstance(a, dict)]
            else:
                self.attempts = []
        except Exception:
            self.attempts = []

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            trimmed = self.attempts[:MAX_STORED_ATTEMPTS]
            self.path.write_text(
                json.dumps({"version": 1, "attempts": trimmed}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def record_completed_attempt(
        self,
        *,
        exam_id: int,
        exam_title: str,
        course_id: str,
        course_title: str,
        duration_minutes: int,
        time_used_seconds: int,
        server_message: str,
        items: List[Dict[str, Any]],
        iran_dt: Optional[datetime] = None,
        account_id: str = "",
        account_label: str = "",
    ) -> Dict[str, Any]:
        now = (iran_dt or datetime.now(tz=TEHRAN_TZ)).astimezone(TEHRAN_TZ)
        answered = sum(1 for it in items if str(it.get("selected_option_text") or "").strip())
        total = len(items)
        record: Dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "account_id": str(account_id or "").strip(),
            "account_label": str(account_label or "").strip(),
            "exam_id": int(exam_id or 0),
            "exam_title": str(exam_title or "آزمون").strip(),
            "course_id": str(course_id or "").strip(),
            "course_title": str(course_title or "").strip(),
            "duration_minutes": int(duration_minutes or 0),
            "time_used_seconds": max(0, int(time_used_seconds or 0)),
            "total_questions": total,
            "answered_count": answered,
            "unanswered_count": max(0, total - answered),
            "server_message": str(server_message or "").strip(),
            "completed_at_jalali": format_jalali_full(now),
            "completed_at_num": format_jalali_numeric(now),
            "completed_at_time": now.strftime("%H:%M:%S"),
            "completed_at_iso": now.isoformat(),
            "items": list(items),
        }
        self.attempts.insert(0, record)
        if len(self.attempts) > MAX_STORED_ATTEMPTS:
            self.attempts = self.attempts[:MAX_STORED_ATTEMPTS]
        self.save()
        return record

    def search_attempts(self, query: str = "", limit: int = 5) -> List[Dict[str, Any]]:
        self.load()
        q = (query or "").strip().lower()
        out = []
        for a in self.attempts:
            if q:
                hay = f"{a.get('exam_title', '')} {a.get('course_title', '')} {a.get('completed_at_jalali', '')}".lower()
                if q not in hay:
                    continue
            out.append(a)
            if len(out) >= limit:
                break
        return out

    def summarize_progress(self) -> Dict[str, Any]:
        self.load()
        by_course: Dict[str, Dict[str, Any]] = {}
        for a in self.attempts:
            ct = str(a.get("course_title") or "سایر دروس").strip()
            entry = by_course.setdefault(ct, {
                "course_title": ct,
                "completed_quizzes": 0,
                "total_questions": 0,
                "answered_questions": 0,
                "unanswered_questions": 0,
                "total_time_seconds": 0,
                "quizzes": [],
            })
            entry["completed_quizzes"] += 1
            entry["total_questions"] += int(a.get("total_questions") or 0)
            entry["answered_questions"] += int(a.get("answered_count") or 0)
            entry["unanswered_questions"] += int(a.get("unanswered_count") or 0)
            entry["total_time_seconds"] += int(a.get("time_used_seconds") or 0)
            entry["quizzes"].append({
                "exam_title": a.get("exam_title"),
                "date": a.get("completed_at_num"),
                "answered": a.get("answered_count"),
                "total": a.get("total_questions"),
                "time_used_seconds": a.get("time_used_seconds"),
            })
        return {
            "total_completed_quizzes": len(self.attempts),
            "courses": list(by_course.values()),
        }
