#!/usr/bin/env python3
"""
Vadana Quiz Portal Client (quiz.ec.iau.ir API — Direct Interface / VPN Bypass)

Supports:
- Scanning Vadana course pages for zabanquiz exams (local/zabanquiz/join.php)
  and standard Moodle quizzes (mod/quiz/view.php)
- Read-only SSO token exchange via POST https://quiz.ec.iau.ir/api/auth/login
  (does NOT consume any exam attempt!)
- Starting/resuming an attempt via POST /api/exam/start (ONLY on explicit user action)
- Saving answers via POST /api/exam/save-batch
- Submitting answers via POST /api/exam/finish
"""

from __future__ import annotations

import base64
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None  # type: ignore

from chat_watcher import DirectNetworkConfig
from vadana_automation import CourseInfo, DirectHttpSession, VadanaClient

QUIZ_API_BASE = "https://quiz.ec.iau.ir/api"


@dataclass
class QuizInfo:
    course_id: str
    course_title: str
    title: str
    status_text: str
    join_url: str
    kind: str = "zabanquiz"  # "zabanquiz" | "moodle_quiz"

    @property
    def unique_key(self) -> str:
        return f"{self.course_id}|{self.join_url}"


@dataclass
class QuizSessionInfo:
    quiz: QuizInfo
    app_token: str
    student_name: str
    student_number: str
    exam_id: int
    exam_title: str
    duration_minutes: int
    total_questions: int
    allow_backtracking: bool
    rules: List[str] = field(default_factory=list)
    expires_at: int = 0


@dataclass
class QuizOption:
    id: str
    text: str


@dataclass
class QuizQuestion:
    id: str
    number: int
    title: str
    options: List[QuizOption] = field(default_factory=list)
    image_url: str = ""


_IMG_SRC_RE = re.compile(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)


def _extract_question_image_url(raw_q: Dict[str, Any], title_text: str) -> str:
    """Extract an optional question image URL from API fields or embedded <img> tags."""
    raw_val = ""
    for key in ("image_url", "image", "img", "picture", "photo", "media_url", "file_url", "attachment"):
        val = raw_q.get(key)
        if isinstance(val, dict):
            val = val.get("url") or val.get("src") or val.get("path") or ""
        if isinstance(val, str) and val.strip():
            raw_val = val.strip()
            break
    if not raw_val and title_text:
        m = _IMG_SRC_RE.search(title_text)
        if m:
            raw_val = m.group(1).strip()
    if not raw_val:
        return ""
    if raw_val.startswith("data:image/"):
        return raw_val
    return urllib.parse.urljoin("https://quiz.ec.iau.ir/", raw_val)


@dataclass
class QuizAttemptState:
    attempt_id: str
    remaining_time_seconds: int
    current_sequence: int
    allow_backtracking: bool
    questions: List[QuizQuestion] = field(default_factory=list)
    saved_answers: Dict[str, str] = field(default_factory=dict)  # question_id -> option_id
    fetched_at_mono: float = 0.0


def _extract_api_error(data: Any, fallback: str) -> str:
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if data.get("message"):
            return str(data["message"])
    return fallback


class VadanaQuizClient:
    """Direct (non-VPN) client for quiz.ec.iau.ir REST API."""

    def __init__(self, net: DirectNetworkConfig) -> None:
        self.net = net
        self.session = DirectHttpSession(net)

    def scan_course_quizzes(
        self,
        vadana_client: VadanaClient,
        courses: List[CourseInfo],
    ) -> Tuple[List[QuizInfo], List[str]]:
        """Inspect each course page on Vadana and return (quizzes, warnings)."""
        quizzes: List[QuizInfo] = []
        warnings: List[str] = []
        seen_urls = set()

        for course in courses:
            try:
                st, final_url, _hdrs, page_html = vadana_client.session.request(
                    "GET", course.url, timeout=20.0, retries=3
                )
            except Exception as exc:
                warnings.append(f"خطا در بررسی درس «{course.title}»: {exc}")
                continue

            if st >= 400:
                warnings.append(f"درس «{course.title}» با کد HTTP {st} برگشت.")
                continue
            if vadana_client._is_login_page(final_url, page_html):
                vadana_client.logged_in = False
                raise RuntimeError("SESSION_EXPIRED")

            if BeautifulSoup is None:
                for m in re.finditer(r'href=["\']([^"\']*local/zabanquiz/join\.php[^"\']*)["\']', page_html, re.I):
                    full_u = urllib.parse.urljoin(final_url, m.group(1))
                    if full_u in seen_urls:
                        continue
                    seen_urls.add(full_u)
                    quizzes.append(QuizInfo(course.course_id, course.title, "آزمون آنلاین", "", full_u, "zabanquiz"))
                continue

            soup = BeautifulSoup(page_html, "lxml")

            # 1. Vadana zabanquiz cards (.courseBlock)
            for blk in soup.select(".courseBlock"):
                a = blk.find("a", href=re.compile(r"local/zabanquiz/join\.php", re.I))
                if not a:
                    continue
                full_u = urllib.parse.urljoin(final_url, a["href"])
                if full_u in seen_urls:
                    continue
                seen_urls.add(full_u)
                t_el = blk.select_one(".courseBlockRightInfoTop")
                s_el = blk.select_one(".courseBlockRightInfoBottom")
                title = " ".join(t_el.get_text(" ", strip=True).split()) if t_el else "آزمون آنلاین"
                status = " ".join(s_el.get_text(" ", strip=True).split()) if s_el else ""
                quizzes.append(QuizInfo(course.course_id, course.title, title, status, full_u, "zabanquiz"))

            # Fallback if a zabanquiz link isn't wrapped in .courseBlock
            for a in soup.find_all("a", href=re.compile(r"local/zabanquiz/join\.php", re.I)):
                full_u = urllib.parse.urljoin(final_url, a["href"])
                if full_u in seen_urls:
                    continue
                seen_urls.add(full_u)
                txt = " ".join(a.get_text(" ", strip=True).split()) or "آزمون آنلاین"
                quizzes.append(QuizInfo(course.course_id, course.title, txt, "", full_u, "zabanquiz"))

            # 2. Standard Moodle quiz links (informational / browser open)
            for a in soup.find_all("a", href=re.compile(r"mod/quiz/view\.php\?.*id=\d+", re.I)):
                full_u = urllib.parse.urljoin(final_url, a["href"])
                if full_u in seen_urls:
                    continue
                seen_urls.add(full_u)
                txt = " ".join(a.get_text(" ", strip=True).split()) or "آزمون مودل"
                quizzes.append(QuizInfo(course.course_id, course.title, txt, "آزمون مودل (مرورگر)", full_u, "moodle_quiz"))

        return quizzes, warnings

    def load_quiz_details(self, vadana_client: VadanaClient, quiz: QuizInfo) -> QuizSessionInfo:
        """Exchange Vadana SSO redirect for quiz app_token & read exam rules (READ-ONLY)."""
        st, _u, hdrs, _body = vadana_client.session.request(
            "GET", quiz.join_url, follow_redirects=False, timeout=20.0, retries=3
        )
        hmap = {hk.lower(): hv for hk, hv in hdrs}
        loc = hmap.get("location", "")
        if not loc:
            raise RuntimeError("لینک انتقال به سامانه آزمون از وادانا دریافت نشد.")
        low_loc = loc.lower()
        if "/login/" in low_loc or "/local/vadanalogin/" in low_loc:
            vadana_client.logged_in = False
            raise RuntimeError("SESSION_EXPIRED")

        parsed = urllib.parse.urlparse(loc)
        sso_token = parsed.path.strip("/")
        if not sso_token or "." not in sso_token:
            raise RuntimeError("توکن ورود به سامانه آزمون نامعتبر است.")

        st_l, data, _raw = self.session.request_json(
            "POST",
            f"{QUIZ_API_BASE}/auth/login",
            json_body={"token": sso_token},
            timeout=20.0,
            retries=3,
        )
        if st_l >= 400 or not isinstance(data, dict) or not data.get("app_token"):
            raise RuntimeError(_extract_api_error(data, f"ورود به سامانه آزمون ناموفق بود (HTTP {st_l})"))

        exam = data.get("exam") or {}
        user = data.get("user") or {}
        return QuizSessionInfo(
            quiz=quiz,
            app_token=str(data["app_token"]),
            student_name=str(user.get("name") or ""),
            student_number=str(user.get("student_number") or ""),
            exam_id=int(exam.get("exam_id") or 0),
            exam_title=str(exam.get("title") or quiz.title),
            duration_minutes=int(exam.get("duration_minutes") or 0),
            total_questions=int(exam.get("total_questions") or 0),
            allow_backtracking=bool(exam.get("allow_backtracking", False)),
            rules=[str(r) for r in (exam.get("rules") or [])],
            expires_at=int(data.get("expires_at") or 0),
        )

    def start_attempt(self, app_token: str) -> QuizAttemptState:
        """Start or resume an exam attempt (POST /api/exam/start).

        IMPORTANT: Only invoke after explicit user confirmation!
        """
        st, data, _raw = self.session.request_json(
            "POST",
            f"{QUIZ_API_BASE}/exam/start",
            headers={"Authorization": f"Bearer {app_token}"},
            timeout=25.0,
            retries=2,
        )
        if st == 401:
            raise RuntimeError("QUIZ_UNAUTHORIZED")
        if st >= 400 or not isinstance(data, dict):
            if isinstance(data, dict) and data.get("status") in ("compeleted", "completed"):
                raise RuntimeError("EXAM_COMPLETED")
            raise RuntimeError(_extract_api_error(data, f"شروع آزمون ناموفق بود (HTTP {st})"))

        questions: List[QuizQuestion] = []
        for q in (data.get("questions") or []):
            opts = [
                QuizOption(id=str(o.get("id")), text=str(o.get("text") or ""))
                for o in (q.get("options") or [])
            ]
            q_title = str(q.get("title") or "")
            questions.append(
                QuizQuestion(
                    id=str(q.get("id")),
                    number=int(q.get("number") or (len(questions) + 1)),
                    title=q_title,
                    options=opts,
                    image_url=_extract_question_image_url(q, q_title),
                )
            )
        questions.sort(key=lambda item: item.number)

        raw_saved = data.get("saved_answers") or {}
        saved_answers = {str(k): str(v) for k, v in raw_saved.items() if v is not None and str(v) != ""}

        return QuizAttemptState(
            attempt_id=str(data.get("attempt_id") or ""),
            remaining_time_seconds=max(0, int(data.get("remaining_time_seconds") or 0)),
            current_sequence=int(data.get("current_sequence") or 0),
            allow_backtracking=bool(data.get("allow_backtracking", False)),
            questions=questions,
            saved_answers=saved_answers,
            fetched_at_mono=time.monotonic(),
        )

    def save_batch(self, app_token: str, answers: List[Dict[str, Any]]) -> Any:
        """Save a batch of finalized answers (POST /api/exam/save-batch)."""
        payload_answers = []
        for a in answers:
            sel = a.get("selected_id")
            payload_answers.append({
                "question_id": a.get("question_id"),
                "selected_id": str(sel) if (sel is not None and str(sel) != "") else None,
                "sequence": a.get("sequence"),
            })
        st, data, _raw = self.session.request_json(
            "POST",
            f"{QUIZ_API_BASE}/exam/save-batch",
            json_body={"answers": payload_answers},
            headers={"Authorization": f"Bearer {app_token}"},
            timeout=20.0,
            retries=2,
        )
        if st == 401:
            raise RuntimeError("QUIZ_UNAUTHORIZED")
        if st >= 400:
            raise RuntimeError(_extract_api_error(data, f"خطا در ذخیره پاسخ‌ها (HTTP {st})"))
        return data

    def finish_attempt(self, app_token: str, final_sequence: int, answers: List[Dict[str, Any]]) -> str:
        """Submit and finish the exam attempt (POST /api/exam/finish)."""
        formatted = []
        for a in answers:
            raw_sel = a.get("selected_id")
            parsed_sel: Optional[int] = None
            if raw_sel is not None and str(raw_sel).strip() != "":
                try:
                    parsed_sel = int(str(raw_sel).strip())
                except ValueError:
                    parsed_sel = None
            formatted.append({
                "question_id": a.get("question_id"),
                "sequence": a.get("sequence"),
                "selected_id": parsed_sel,
            })
        st, data, _raw = self.session.request_json(
            "POST",
            f"{QUIZ_API_BASE}/exam/finish",
            json_body={"final_sequence": int(final_sequence), "answers": formatted},
            headers={"Authorization": f"Bearer {app_token}"},
            timeout=25.0,
            retries=2,
        )
        if st == 401:
            raise RuntimeError("QUIZ_UNAUTHORIZED")
        if st >= 400:
            raise RuntimeError(_extract_api_error(data, f"خطا در ثبت نهایی آزمون (HTTP {st})"))
        if isinstance(data, dict) and data.get("message"):
            return str(data["message"])
        return "آزمون با موفقیت ثبت شد."

    def fetch_media_bytes(self, url: str, timeout: float = 15.0) -> bytes:
        """Download binary image/media directly over the non-VPN interface."""
        clean = (url or "").strip()
        if not clean:
            return b""
        if clean.startswith("data:image/") and ";base64," in clean:
            try:
                return base64.b64decode(clean.split(";base64,", 1)[1])
            except Exception:
                return b""
        cur_url = clean
        for _ in range(5):
            status, hdrs, body = self.session._request_once("GET", cur_url, timeout=timeout)
            hmap = {hk.lower(): hv for hk, hv in hdrs}
            if status in (301, 302, 303, 307, 308) and "location" in hmap:
                cur_url = urllib.parse.urljoin(cur_url, hmap["location"])
                continue
            if status >= 400:
                raise RuntimeError(f"HTTP {status}")
            return body
        return b""
