#!/usr/bin/env python3
"""
Exams (آزمون‌ها) Tab UI — Native Frosted Glassmorphism Quiz Runner

Connects directly (bypassing VPN) to Vadana courses and quiz.ec.iau.ir API:
- View 0: Quiz list scanned across all enrolled courses
- View 1: Official exam rules & confirmation before starting (read-only until confirmed!)
- View 2: Live exam runner with monotonic countdown timer, auto-detect RTL/LTR text,
  clickable frosted option cards, auto-save batch sync, and backtracking rule enforcement
- View 3: Answer sheet review & submission confirmation / result screen
"""

from __future__ import annotations

import base64
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from PySide6.QtCore import QBuffer, QIODevice, QPoint, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from chat_watcher import format_countdown
from quiz_client import (
    QuizAttemptState,
    QuizInfo,
    QuizQuestion,
    QuizSessionInfo,
    VadanaQuizClient,
)
from quiz_history import QuizHistoryStore
from vadana_automation import (
    CourseInfo,
    VadanaClient,
    ensure_direct_network,
    to_persian_digits,
)

_PERSIAN_CHAR_RE = re.compile(r"[\u0600-\u06FF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)


def _is_mostly_ltr(text: str) -> bool:
    fa = len(_PERSIAN_CHAR_RE.findall(text or ""))
    en = len(_LATIN_CHAR_RE.findall(text or ""))
    return en > fa * 1.2


def _clear_vbox(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear_any(item.layout())


def _clear_any(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear_any(item.layout())


# ---------------------------------------------------------------------- Workers
class ScanQuizzesWorker(QThread):
    succeeded = Signal(list, list, object, list)  # quizzes, warnings, vadana_client, refreshed_courses
    failed = Signal(str)

    def __init__(
        self,
        vadana_client: Optional[VadanaClient],
        courses: List[CourseInfo],
        term_url: str,
        username: str,
        password: str,
        preferred_iface: Optional[str],
    ) -> None:
        super().__init__()
        self.vadana_client = vadana_client
        self.courses = list(courses)
        self.term_url = term_url
        self.username = username
        self.password = password
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            vc = self.vadana_client
            refreshed: Optional[List[CourseInfo]] = None
            if vc is None or not vc.logged_in or not vc.base_url:
                if not (self.term_url and self.username and self.password):
                    raise RuntimeError("ابتدا از تب «اتوماسیون» وارد سامانه وادانا شوید.")
                vc = VadanaClient(net)
                _name, refreshed = vc.login(self.term_url, self.username, self.password)
                self.courses = refreshed

            qc = VadanaQuizClient(net)
            try:
                quizzes, warnings = qc.scan_course_quizzes(vc, self.courses)
            except RuntimeError as exc:
                if str(exc) != "SESSION_EXPIRED":
                    raise
                if not (self.term_url and self.username and self.password):
                    raise RuntimeError("نشست وادانا منقضی شده؛ از تب اتوماسیون دوباره وارد شوید.")
                vc = VadanaClient(net)
                _name, refreshed = vc.login(self.term_url, self.username, self.password)
                self.courses = refreshed
                quizzes, warnings = qc.scan_course_quizzes(vc, self.courses)

            self.succeeded.emit(quizzes, warnings, vc, refreshed or [])
        except Exception as exc:
            self.failed.emit(str(exc))


class LoadQuizDetailsWorker(QThread):
    succeeded = Signal(object, object)  # QuizSessionInfo, VadanaClient
    failed = Signal(str)

    def __init__(
        self,
        vadana_client: Optional[VadanaClient],
        quiz: QuizInfo,
        term_url: str,
        username: str,
        password: str,
        preferred_iface: Optional[str],
    ) -> None:
        super().__init__()
        self.vadana_client = vadana_client
        self.quiz = quiz
        self.term_url = term_url
        self.username = username
        self.password = password
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            vc = self.vadana_client
            if vc is None or not vc.logged_in or not vc.base_url:
                if not (self.term_url and self.username and self.password):
                    raise RuntimeError("ابتدا از تب «اتوماسیون» وارد وادانا شوید.")
                vc = VadanaClient(net)
                vc.login(self.term_url, self.username, self.password)

            qc = VadanaQuizClient(net)
            try:
                info = qc.load_quiz_details(vc, self.quiz)
            except RuntimeError as exc:
                if str(exc) != "SESSION_EXPIRED":
                    raise
                vc = VadanaClient(net)
                vc.login(self.term_url, self.username, self.password)
                info = qc.load_quiz_details(vc, self.quiz)

            self.succeeded.emit(info, vc)
        except Exception as exc:
            self.failed.emit(str(exc))


class StartQuizAttemptWorker(QThread):
    succeeded = Signal(object)  # QuizAttemptState
    failed = Signal(str)

    def __init__(self, app_token: str, preferred_iface: Optional[str]) -> None:
        super().__init__()
        self.app_token = app_token
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            qc = VadanaQuizClient(net)
            state = qc.start_attempt(self.app_token)
            self.succeeded.emit(state)
        except Exception as exc:
            self.failed.emit(str(exc))


class SaveBatchWorker(QThread):
    succeeded = Signal(list)  # saved question_ids
    failed = Signal(str)

    def __init__(self, app_token: str, answers: List[Dict[str, Any]], preferred_iface: Optional[str]) -> None:
        super().__init__()
        self.app_token = app_token
        self.answers = list(answers)
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            qc = VadanaQuizClient(net)
            qc.save_batch(self.app_token, self.answers)
            self.succeeded.emit([str(a["question_id"]) for a in self.answers])
        except Exception as exc:
            self.failed.emit(str(exc))


class FinishQuizWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        app_token: str,
        final_sequence: int,
        answers: List[Dict[str, Any]],
        preferred_iface: Optional[str],
    ) -> None:
        super().__init__()
        self.app_token = app_token
        self.final_sequence = final_sequence
        self.answers = list(answers)
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            qc = VadanaQuizClient(net)
            msg = qc.finish_attempt(self.app_token, self.final_sequence, self.answers)
            self.succeeded.emit(msg)
        except Exception as exc:
            self.failed.emit(str(exc))


class LoadQuestionImageWorker(QThread):
    succeeded = Signal(str, bytes)  # url, image_bytes
    failed = Signal(str, str)       # url, error

    def __init__(self, url: str, preferred_iface: Optional[str]) -> None:
        super().__init__()
        self.url = url
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            qc = VadanaQuizClient(net)
            data = qc.fetch_media_bytes(self.url, timeout=15.0)
            if not data:
                raise RuntimeError("Empty image response")
            self.succeeded.emit(self.url, data)
        except Exception as exc:
            self.failed.emit(self.url, str(exc))


# ---------------------------------------------------------------------- Exams Tab Widget
class QuizzesTabWidget(QWidget):
    """Native frosted-glass quiz explorer and live exam runner."""

    open_automation_requested = Signal()
    analyze_with_gemini_requested = Signal(str)
    ask_gemini_vision_requested = Signal()
    exam_visual_changed = Signal()
    gemini_action_resolved = Signal(str)

    def __init__(
        self,
        app_dir: Path,
        theme_getter: Callable[[], Dict[str, Any]],
        icon_factory: Callable[..., Any],
        card_factory: Callable[..., QFrame],
        creds_getter: Callable[[], Dict[str, Any]],
        iface_getter: Callable[[], str],
        iran_now_getter: Optional[Callable[[], Any]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._get_theme = theme_getter
        self._make_icon = icon_factory
        self._make_card = card_factory
        self._get_creds = creds_getter
        self._get_iface = iface_getter
        self._get_now = iran_now_getter
        self.history = QuizHistoryStore(app_dir / "quiz_history.json")
        self._attempt_total_secs: int = 0
        self._last_completed_exam_title: str = ""

        # Quiz state (per-account quiz lists; active attempt bound to starting account)
        self._active_account_id: str = "acc_1"
        self._active_account_label: str = "اکانت ۱"
        self._quizzes_by_account: Dict[str, List[QuizInfo]] = {}
        self._scan_account_id: str = "acc_1"
        self._scan_on_sync: Optional[Callable[..., Any]] = None
        self._attempt_account_id: str = ""
        self._attempt_account_label: str = ""
        self._quizzes: List[QuizInfo] = []
        self._session_info: Optional[QuizSessionInfo] = None
        self._attempt: Optional[QuizAttemptState] = None
        self._current_idx: int = 0
        self._answers: Dict[str, Dict[str, Any]] = {}  # q_id -> {question_id, selected_id, sequence, finalized}
        self._synced_qids: Set[str] = set()
        self._sequence: int = 0
        self._attempt_active: bool = False
        self._auto_submitting: bool = False
        self._end_mono: float = 0.0
        self._save_status_text: str = ""
        self._img_cache: Dict[str, bytes] = {}
        self._active_img_url: str = ""
        self._allow_gemini_answer_control: bool = False
        self._gemini_auto_approve: bool = False
        self._pending_gemini_action: Optional[Dict[str, Any]] = None
        self._last_auto_advance_mono: float = 0.0

        # Workers
        self._scan_worker: Optional[ScanQuizzesWorker] = None
        self._details_worker: Optional[LoadQuizDetailsWorker] = None
        self._start_worker: Optional[StartQuizAttemptWorker] = None
        self._save_worker: Optional[SaveBatchWorker] = None
        self._finish_worker: Optional[FinishQuizWorker] = None
        self._img_worker: Optional[LoadQuestionImageWorker] = None

        self._build_ui()
        self.apply_theme()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_timer_tick)

    def has_active_attempt(self) -> bool:
        return self._attempt_active

    def set_active_account(self, account_id: str, account_label: str) -> None:
        self._active_account_id = str(account_id or "acc_1")
        self._active_account_label = str(account_label or "اکانت ۱")
        if self._attempt_active:
            return
        self._quizzes = list(self._quizzes_by_account.get(self._active_account_id) or [])
        if self._stack.currentIndex() in (1, 4):
            self._stack.setCurrentIndex(0)
        if self._quizzes:
            self._list_status_lbl.setText(
                f"✓ {to_persian_digits(len(self._quizzes))} آزمون برای «{self._active_account_label}» بارگذاری شده است."
            )
        else:
            self._list_status_lbl.setText(
                f"برای مشاهده آزمون‌های حساب «{self._active_account_label}»، روی «دریافت آزمون‌ها» بزنید."
            )
        self._rebuild_quiz_list()

    def remove_account(self, account_id: str) -> None:
        self._quizzes_by_account.pop(account_id, None)

    def get_observer_status(self) -> Dict[str, Any]:
        view_names = {0: "quiz_list", 1: "rules", 2: "in_exam", 3: "review", 4: "result"}
        view = view_names.get(self._stack.currentIndex(), "unknown")
        if not self._attempt_active or self._attempt is None:
            return {
                "active_exam_in_progress": False,
                "current_view": view,
                "selected_exam_title": self._session_info.exam_title if self._session_info else "",
                "selected_course_title": self._session_info.quiz.course_title if self._session_info else "",
                "duration_minutes": self._session_info.duration_minutes if self._session_info else 0,
                "total_questions": self._session_info.total_questions if self._session_info else 0,
            }
        rem_secs = max(0, int(round(self._end_mono - time.monotonic())))
        qs = self._attempt.questions
        answered_nums: List[int] = []
        unanswered_nums: List[int] = []
        for q in qs:
            sel = (self._answers.get(q.id) or {}).get("selected_id")
            if sel is not None and str(sel).strip() != "":
                answered_nums.append(q.number)
            else:
                unanswered_nums.append(q.number)
        cur_q_num = qs[self._current_idx].number if (0 <= self._current_idx < len(qs)) else 0
        status: Dict[str, Any] = {
            "active_exam_in_progress": True,
            "current_view": view,
            "exam_title": self._session_info.exam_title if self._session_info else "",
            "course_title": self._session_info.quiz.course_title if self._session_info else "",
            "remaining_time_seconds": rem_secs,
            "remaining_time_formatted": format_countdown(rem_secs),
            "total_questions": len(qs),
            "current_question_number": cur_q_num,
            "answered_count": len(answered_nums),
            "unanswered_count": len(unanswered_nums),
            "unanswered_question_numbers": unanswered_nums,
            "allow_backtracking": bool(self._attempt.allow_backtracking),
            "synced_answers_count": len(self._synced_qids),
            "gemini_answer_control_enabled": bool(self._allow_gemini_answer_control),
            "gemini_auto_approve_enabled": bool(self._gemini_auto_approve),
            "has_pending_gemini_action": bool(self._pending_gemini_action),
        }
        if self._pending_gemini_action:
            status["pending_gemini_action"] = {
                "request_id": self._pending_gemini_action.get("request_id", ""),
                "action": self._pending_gemini_action.get("action", ""),
                "question_number": self._pending_gemini_action.get("question_number", 0),
                "option_number": self._pending_gemini_action.get("option_number", 0),
                "option_text": self._pending_gemini_action.get("option_text", ""),
                "save_option": bool(self._pending_gemini_action.get("save_option", False)),
                "go_next": bool(self._pending_gemini_action.get("go_next", False)),
            }
        if 0 <= self._current_idx < len(qs):
            cq = qs[self._current_idx]
            sel_id = str((self._answers.get(cq.id) or {}).get("selected_id") or "")
            q_title_clean = _IMG_TAG_RE.sub("", cq.title).strip() if cq.image_url else cq.title.strip()
            status["current_question_title"] = q_title_clean
            status["current_question_has_image"] = bool(cq.image_url)
            status["current_question_options"] = [
                {
                    "number": i + 1,
                    "id": o.id,
                    "text": o.text,
                    "selected": o.id == sel_id,
                }
                for i, o in enumerate(cq.options)
            ]
            status["current_question_prompt"] = self.build_current_question_prompt(include_instruction=False)
        ctrl_notice = self.get_gemini_control_status_notice()
        if ctrl_notice:
            status["control_status_notice"] = ctrl_notice
        return status

    def get_gemini_control_status_notice(self) -> str:
        """Return a status footer informing Gemini which exam control toggles are currently ON."""
        if not self._attempt_active or self._attempt is None:
            return ""
        lines: List[str] = []
        if self._allow_gemini_answer_control:
            if self._gemini_auto_approve:
                lines.append(
                    "• گزینه «اجازه انتخاب جمنای» روشن است: پس از تعیین پاسخ صحیح، ابزار "
                    "select_exam_option را همراه با question_number سؤال فعلی و option_number گزینه صحیح صدا بزن."
                )
            else:
                lines.append(
                    "• گزینه «اجازه انتخاب جمنای» روشن است: پس از تعیین پاسخ صحیح، ابزار "
                    "select_exam_option را همراه با question_number و option_number صدا بزن تا درخواست انتخاب "
                    "برای تأیید کاربر روی صفحه نمایش داده شود (بدون تأیید بعدی کاربر confirm_exam_action را صدا نزن)."
                )
        if self._gemini_auto_approve:
            lines.append(
                "• گزینه «Auto Approve» روشن است: بلافاصله پس از صدا زدن select_exam_option، گزینه بدون نیاز "
                "به تأیید دستی انتخاب و ذخیره می‌شود و به‌صورت خودکار به سؤال بعدی منتقل می‌شوید؛ "
                "پس از ثبت خودکار حتماً در انتهای پاسخت بگو «رفتیم سؤال بعدی» (و برای آخرین سؤال «رفتیم صفحه مرور»)، "
                "هرگز پس از آن navigate_exam_question('next') را صدا نزن و متن سؤال بعدی را که در "
                "پاسخ ابزار برمی‌گردد دقیق بخوان و پاسخ بده."
            )
        if not lines:
            return ""
        return "[وضعیت فعال کنترل آزمون:\n" + "\n".join(lines) + "]"

    def get_embedded_question_image_bytes(self) -> Optional[bytes]:
        """Return raw bytes of an embedded figure image ONLY when the active question has image_url."""
        if not self._attempt_active or self._attempt is None or not self._attempt.questions:
            return None
        if not (0 <= self._current_idx < len(self._attempt.questions)):
            return None
        cq = self._attempt.questions[self._current_idx]
        url = (cq.image_url or "").strip()
        if not url:
            return None
        raw: Optional[bytes] = None
        if url in self._img_cache:
            raw = self._img_cache[url]
        elif url.startswith("data:image/") and ";base64," in url:
            try:
                raw = base64.b64decode(url.split(";base64,", 1)[1])
                self._img_cache[url] = raw
            except Exception:
                return None
        if not raw:
            return None
        # Ensure JPEG bytes for Gemini Live realtimeInput.video compatibility
        if raw[:2] == b"\xff\xd8":
            return raw
        img = QImage()
        if not img.loadFromData(raw):
            return raw
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        ok = img.save(buf, "JPEG", 90)
        out = bytes(buf.data()) if ok else raw
        buf.close()
        return out or raw

    def get_current_question_payload(self) -> Optional[Dict[str, Any]]:
        """Return exact lossless text & numbered options for the active exam question."""
        if not self._attempt_active or self._attempt is None or not self._attempt.questions:
            return None
        if not (0 <= self._current_idx < len(self._attempt.questions)):
            return None
        cq = self._attempt.questions[self._current_idx]
        sel_id = str((self._answers.get(cq.id) or {}).get("selected_id") or "")
        q_title_clean = _IMG_TAG_RE.sub("", cq.title).strip() if cq.image_url else cq.title.strip()
        return {
            "question_number": cq.number,
            "total_questions": len(self._attempt.questions),
            "question_id": cq.id,
            "question_title": q_title_clean,
            "has_image": bool(cq.image_url),
            "options": [
                {
                    "number": i + 1,
                    "id": o.id,
                    "text": o.text,
                    "selected": o.id == sel_id,
                }
                for i, o in enumerate(cq.options)
            ],
        }

    def format_current_question_context(self) -> str:
        """Format exact question stem + numbered options."""
        payload = self.get_current_question_payload()
        if not payload:
            return ""
        lines = [
            f"سؤال {payload['question_number']} از {payload['total_questions']}:",
            payload["question_title"],
            "گزینه‌ها:",
        ]
        for opt in payload["options"]:
            lines.append(f"{opt['number']}. {opt['text']}")
        if payload.get("has_image"):
            lines.append("(این سؤال تصویر پیوست دارد؛ در صورت نیاز تصویر پیوست را نیز بررسی کن.)")
        return "\n".join(lines)

    def build_current_question_prompt(self, include_instruction: bool = True) -> str:
        """Build complete text-only exam prompt with extracted question, options, and active toggle footer."""
        ctx = self.format_current_question_context()
        if not ctx:
            return ""
        parts: List[str] = []
        if include_instruction:
            parts.append(
                "متن سؤال فعلی آزمون و گزینه‌های آن استخراج و برای تو ارسال شد. "
                "ابتدا در ذهن خود (بی‌صدا) متن کامل سؤال و تک‌تک گزینه‌ها را دقیق بررسی و بازبینی کن تا ۱۰۰٪ مطمئن شوی، "
                "سپس خیلی کوتاه فقط شماره و متن گزینه صحیح را بگو (بدون توضیح اضافه) و عملیات لازم را انجام بده."
            )
        parts.append(ctx)
        notice = self.get_gemini_control_status_notice()
        if notice:
            parts.append(notice)
        return "\n\n".join(parts)

    def get_quizzes_snapshot(self) -> List[Dict[str, Any]]:
        self.history.load()
        done_titles = {str(a.get("exam_title") or "").strip() for a in self.history.attempts}
        return [
            {
                "course_id": q.course_id,
                "course_title": q.course_title,
                "title": q.title,
                "status_text": q.status_text,
                "kind": q.kind,
                "completed_locally": q.title.strip() in done_titles,
            }
            for q in self._quizzes
        ]

    def _reflow_ai_controls(self, compact: bool) -> None:
        if not hasattr(self, "_ai_ctrl_grid"):
            return
        self._ai_compact_layout = bool(compact)
        while self._ai_ctrl_grid.count():
            self._ai_ctrl_grid.takeAt(0)
        if compact:
            self._ai_ctrl_grid.addWidget(self._gemini_vision_btn, 0, 0)
            self._ai_ctrl_grid.addWidget(self._gemini_ctrl_btn, 1, 0)
            self._ai_ctrl_grid.addWidget(self._gemini_auto_approve_btn, 1, 1)
            self._ai_ctrl_grid.setColumnStretch(0, 0)
            self._ai_ctrl_grid.setColumnStretch(1, 0)
            self._ai_ctrl_grid.setColumnStretch(2, 1)
        else:
            self._ai_ctrl_grid.addWidget(self._gemini_vision_btn, 0, 0)
            self._ai_ctrl_grid.addWidget(self._gemini_ctrl_btn, 0, 1)
            self._ai_ctrl_grid.addWidget(self._gemini_auto_approve_btn, 0, 2)
            self._ai_ctrl_grid.setColumnStretch(0, 0)
            self._ai_ctrl_grid.setColumnStretch(1, 0)
            self._ai_ctrl_grid.setColumnStretch(2, 0)
            self._ai_ctrl_grid.setColumnStretch(3, 1)
        if hasattr(self, "_attempt_scroll") and self._attempt_scroll.widget() is not None:
            self._attempt_scroll.widget().updateGeometry()
            if self._attempt_scroll.widget().layout() is not None:
                self._attempt_scroll.widget().layout().activate()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        want_compact = self.width() < 560
        if hasattr(self, "_ai_compact_layout") and want_compact != self._ai_compact_layout:
            self._reflow_ai_controls(want_compact)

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

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._stack = QStackedWidget()
        self._stack.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._rules_scroll = self._build_rules_view()
        self._attempt_scroll = self._build_attempt_view()
        self._review_scroll = self._build_review_view()
        self._stack.addWidget(self._build_list_view())     # 0
        self._stack.addWidget(self._rules_scroll)          # 1
        self._stack.addWidget(self._attempt_scroll)        # 2
        self._stack.addWidget(self._review_scroll)         # 3
        self._stack.addWidget(self._build_result_view())   # 4
        root.addWidget(self._stack, 1)

    def _build_list_view(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(12)

        top_card = self._make_card(self._get_theme, radius=14)
        tl = QHBoxLayout(top_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(10)

        col = QVBoxLayout()
        col.setSpacing(2)
        title = QLabel("آزمون‌های آنلاین وادانا")
        title.setObjectName("SectionTitle")
        self._list_status_lbl = QLabel("برای مشاهده آزمون‌های دروس خود، روی «دریافت آزمون‌ها» بزنید.")
        self._list_status_lbl.setObjectName("MiniMeta")
        self._list_status_lbl.setWordWrap(True)
        col.addWidget(title)
        col.addWidget(self._list_status_lbl)
        tl.addLayout(col, 1)

        self._scan_btn = QPushButton(" دریافت آزمون‌ها")
        self._scan_btn.setObjectName("QuizPrimaryBtn")
        self._scan_btn.setMinimumHeight(34)
        self._scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scan_btn.clicked.connect(self.scan_quizzes)
        tl.addWidget(self._scan_btn)
        lay.addWidget(top_card)

        self._quiz_list_container = QWidget()
        self._quiz_list_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._quiz_list_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._quiz_list_lay = QVBoxLayout(self._quiz_list_container)
        self._quiz_list_lay.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self._quiz_list_lay.setContentsMargins(0, 0, 0, 0)
        self._quiz_list_lay.setSpacing(10)
        lay.addWidget(self._quiz_list_container)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_rules_view(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(12)

        nav = QHBoxLayout()
        back_btn = QPushButton("بازگشت به لیست آزمون‌ها")
        back_btn.setObjectName("GlassBtn")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(lambda: self._stack.setCurrentIndex(0))
        nav.addWidget(back_btn)
        nav.addStretch(1)
        lay.addLayout(nav)

        card = self._make_card(self._get_theme, radius=14)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        cl = QVBoxLayout(card)
        cl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(12)

        self._rules_title_lbl = QLabel("")
        self._rules_title_lbl.setStyleSheet("font-size: 16px; font-weight: 800;")
        self._rules_title_lbl.setWordWrap(True)
        cl.addWidget(self._rules_title_lbl)

        self._rules_student_lbl = QLabel("")
        self._rules_student_lbl.setObjectName("MiniMeta")
        cl.addWidget(self._rules_student_lbl)

        self._rules_chips_lay = QHBoxLayout()
        self._rules_chips_lay.setSpacing(8)
        cl.addLayout(self._rules_chips_lay)

        pol_title = QLabel("شرایط و قوانین آزمون")
        pol_title.setObjectName("SectionTitle")
        cl.addWidget(pol_title)

        self._rules_list_lay = QVBoxLayout()
        self._rules_list_lay.setSpacing(7)
        cl.addLayout(self._rules_list_lay)

        self._rules_err_lbl = QLabel("")
        self._rules_err_lbl.setWordWrap(True)
        self._rules_err_lbl.setVisible(False)
        cl.addWidget(self._rules_err_lbl)

        self._start_exam_btn = QPushButton("شروع آزمون")
        self._start_exam_btn.setObjectName("QuizPrimaryBtn")
        self._start_exam_btn.setMinimumHeight(40)
        self._start_exam_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_exam_btn.clicked.connect(self._confirm_and_start_exam)
        cl.addWidget(self._start_exam_btn)

        lay.addWidget(card)
        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_attempt_view(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 12, 18, 16)
        lay.setSpacing(12)

        # Sticky exam header card
        head_card = self._make_card(self._get_theme, radius=13)
        hl = QVBoxLayout(head_card)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self._q_exam_title_lbl = QLabel("")
        self._q_exam_title_lbl.setObjectName("CardTitle")
        self._q_exam_title_lbl.setWordWrap(True)
        row1.addWidget(self._q_exam_title_lbl, 1)

        self._q_save_lbl = QLabel("")
        self._q_save_lbl.setObjectName("MiniMeta")
        row1.addWidget(self._q_save_lbl)

        self._q_timer_lbl = QLabel("--:--")
        self._q_timer_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._q_timer_lbl.setFixedHeight(26)
        self._q_timer_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row1.addWidget(self._q_timer_lbl)
        hl.addLayout(row1)

        self._ai_ctrl_grid = QGridLayout()
        self._ai_ctrl_grid.setContentsMargins(0, 0, 0, 0)
        self._ai_ctrl_grid.setHorizontalSpacing(6)
        self._ai_ctrl_grid.setVerticalSpacing(6)
        self._ai_compact_layout: bool = True

        self._gemini_vision_btn = QPushButton(" ارسال سؤال به جمنای")
        self._gemini_vision_btn.setObjectName("GlassBtn")
        self._gemini_vision_btn.setFixedHeight(26)
        self._gemini_vision_btn.setToolTip(
            "استخراج متن همین سؤال و گزینه‌ها و ارسال مستقیم به Gemini Live "
            "(همراه با اطلاع‌رسانی وضعیت دکمه‌های اجازه انتخاب و Auto Approve)"
        )
        self._gemini_vision_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_vision_btn.clicked.connect(self.ask_gemini_vision_requested.emit)

        self._gemini_ctrl_btn = QPushButton(" اجازه انتخاب جمنای: خاموش")
        self._gemini_ctrl_btn.setObjectName("GlassBtn")
        self._gemini_ctrl_btn.setCheckable(True)
        self._gemini_ctrl_btn.setChecked(False)
        self._gemini_ctrl_btn.setFixedHeight(26)
        self._gemini_ctrl_btn.setToolTip(
            "با روشن کردن این گزینه، دستیار جمنای می‌تواند انتخاب و ثبت گزینه را پیشنهاد دهد "
            "(در حالت عادی هر اقدام نیازمند تأیید شماست)."
        )
        self._gemini_ctrl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_ctrl_btn.toggled.connect(self.set_gemini_answer_control_enabled)

        self._gemini_auto_approve_btn = QPushButton(" Auto Approve: خاموش")
        self._gemini_auto_approve_btn.setObjectName("GlassBtn")
        self._gemini_auto_approve_btn.setCheckable(True)
        self._gemini_auto_approve_btn.setChecked(False)
        self._gemini_auto_approve_btn.setFixedHeight(26)
        self._gemini_auto_approve_btn.setToolTip(
            "تأیید خودکار (Auto Approve): در صورت فعال بودن، انتخاب و ثبت گزینه توسط دستیار جمنای "
            "بلافاصله بدون نیاز به کلیک روی بنر تأیید اجرا می‌شود (ثبت نهایی کل آزمون همچنان دستی است)."
        )
        self._gemini_auto_approve_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_auto_approve_btn.toggled.connect(self.set_gemini_auto_approve_enabled)

        self._reflow_ai_controls(compact=True)
        hl.addLayout(self._ai_ctrl_grid)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self._q_progress_lbl = QLabel("سؤال ۱ از ۳۰")
        self._q_progress_lbl.setObjectName("MiniMeta")
        self._q_progress_bar = QProgressBar()
        self._q_progress_bar.setTextVisible(False)
        self._q_progress_bar.setFixedHeight(6)
        row2.addWidget(self._q_progress_lbl)
        row2.addWidget(self._q_progress_bar, 1)
        hl.addLayout(row2)
        lay.addWidget(head_card)

        # Pending Gemini Option Approval Banner (hidden until Gemini proposes an action)
        self._gemini_approval_card = self._make_card(self._get_theme, radius=13)
        self._gemini_approval_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        gal = QVBoxLayout(self._gemini_approval_card)
        gal.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        gal.setContentsMargins(14, 11, 14, 11)
        gal.setSpacing(8)

        ga_top = QHBoxLayout()
        ga_top.setSpacing(8)
        self._gemini_approval_title = QLabel("درخواست دستیار جمنای — نیازمند تأیید شما")
        self._gemini_approval_title.setStyleSheet("font-size: 12px; font-weight: 800;")
        ga_top.addWidget(self._gemini_approval_title, 1)
        gal.addLayout(ga_top)

        self._gemini_approval_lbl = QLabel("")
        self._gemini_approval_lbl.setWordWrap(True)
        self._gemini_approval_lbl.setStyleSheet("font-size: 12.5px;")
        gal.addWidget(self._gemini_approval_lbl)

        ga_btns = QHBoxLayout()
        ga_btns.setSpacing(8)
        self._gemini_approve_btn = QPushButton("✓ تأیید و ثبت")
        self._gemini_approve_btn.setObjectName("QuizPrimaryBtn")
        self._gemini_approve_btn.setFixedHeight(32)
        self._gemini_approve_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_approve_btn.clicked.connect(lambda: self.resolve_pending_gemini_action(True, source="ui"))

        self._gemini_reject_btn = QPushButton("✕ رد درخواست")
        self._gemini_reject_btn.setObjectName("GlassBtn")
        self._gemini_reject_btn.setFixedHeight(32)
        self._gemini_reject_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gemini_reject_btn.clicked.connect(lambda: self.resolve_pending_gemini_action(False, source="ui"))

        ga_btns.addWidget(self._gemini_approve_btn)
        ga_btns.addWidget(self._gemini_reject_btn)
        ga_btns.addStretch(1)
        gal.addLayout(ga_btns)
        self._gemini_approval_card.setVisible(False)
        lay.addWidget(self._gemini_approval_card)

        # Question & options card
        self._q_card = self._make_card(self._get_theme, radius=14)
        self._q_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        ql = QVBoxLayout(self._q_card)
        ql.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        ql.setContentsMargins(18, 16, 18, 16)
        ql.setSpacing(12)

        self._q_text_lbl = QLabel("")
        self._q_text_lbl.setWordWrap(True)
        self._q_text_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ql.addWidget(self._q_text_lbl)

        self._q_img_lbl = QLabel("")
        self._q_img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._q_img_lbl.setVisible(False)
        ql.addWidget(self._q_img_lbl)

        self._options_lay = QVBoxLayout()
        self._options_lay.setSpacing(8)
        ql.addLayout(self._options_lay)

        clear_row = QHBoxLayout()
        self._clear_opt_btn = QPushButton("پاک کردن انتخاب")
        self._clear_opt_btn.setObjectName("GlassBtn")
        self._clear_opt_btn.setFixedHeight(28)
        self._clear_opt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_opt_btn.clicked.connect(self._clear_current_answer)
        clear_row.addWidget(self._clear_opt_btn)
        clear_row.addStretch(1)
        ql.addLayout(clear_row)
        lay.addWidget(self._q_card)

        # Navigation buttons
        foot = QHBoxLayout()
        foot.setSpacing(10)
        self._prev_q_btn = QPushButton("سؤال قبلی")
        self._prev_q_btn.setObjectName("GlassBtn")
        self._prev_q_btn.setMinimumHeight(36)
        self._prev_q_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prev_q_btn.clicked.connect(self._go_prev_question)

        self._next_q_btn = QPushButton("سؤال بعدی")
        self._next_q_btn.setObjectName("QuizPrimaryBtn")
        self._next_q_btn.setMinimumHeight(36)
        self._next_q_btn.setMinimumWidth(112)
        self._next_q_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_q_btn.clicked.connect(self._go_next_or_review)

        foot.addWidget(self._prev_q_btn)
        foot.addStretch(1)
        foot.addWidget(self._next_q_btn)
        lay.addLayout(foot)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_review_view(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(12)

        card = self._make_card(self._get_theme, radius=14)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        cl = QVBoxLayout(card)
        cl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(10)

        head = QHBoxLayout()
        t_lbl = QLabel("مرور پاسخ‌نامه و ثبت نهایی")
        t_lbl.setObjectName("SectionTitle")
        self._rev_timer_lbl = QLabel("--:--")
        self._rev_timer_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        head.addWidget(t_lbl, 1)
        head.addWidget(self._rev_timer_lbl)
        cl.addLayout(head)

        self._rev_summary_lbl = QLabel("")
        self._rev_summary_lbl.setObjectName("MiniMeta")
        cl.addWidget(self._rev_summary_lbl)

        self._rev_list_lay = QVBoxLayout()
        self._rev_list_lay.setSpacing(7)
        cl.addLayout(self._rev_list_lay)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self._rev_back_btn = QPushButton("بازگشت به سؤالات")
        self._rev_back_btn.setObjectName("GlassBtn")
        self._rev_back_btn.setMinimumHeight(38)
        self._rev_back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rev_back_btn.clicked.connect(lambda: self._stack.setCurrentIndex(2))

        self._submit_final_btn = QPushButton("ثبت نهایی آزمون")
        self._submit_final_btn.setObjectName("QuizPrimaryBtn")
        self._submit_final_btn.setMinimumHeight(38)
        self._submit_final_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._submit_final_btn.clicked.connect(self._submit_exam)

        btns.addWidget(self._rev_back_btn)
        btns.addStretch(1)
        btns.addWidget(self._submit_final_btn)
        cl.addLayout(btns)

        lay.addWidget(card)
        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_result_view(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 28, 18, 16)
        lay.addStretch(1)

        card = self._make_card(self._get_theme, radius=16)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(24, 28, 24, 28)
        cl.setSpacing(14)

        self._res_icon_lbl = QLabel()
        self._res_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(self._res_icon_lbl)

        self._res_msg_lbl = QLabel("آزمون با موفقیت ثبت شد.")
        self._res_msg_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._res_msg_lbl.setStyleSheet("font-size: 16px; font-weight: 800;")
        self._res_msg_lbl.setWordWrap(True)
        cl.addWidget(self._res_msg_lbl)

        res_btns = QHBoxLayout()
        res_btns.setSpacing(10)
        analyze_btn = QPushButton("تحلیل پاسخ‌ها با Gemini Live")
        analyze_btn.setObjectName("QuizPrimaryBtn")
        analyze_btn.setMinimumHeight(38)
        analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        analyze_btn.clicked.connect(
            lambda: self.analyze_with_gemini_requested.emit(
                f"لطفاً پاسخ‌های آخرین آزمون تکمیل‌شده من («{self._last_completed_exam_title}») را بررسی کن، "
                "اشکالات یا سؤالات بی‌پاسخ را دقیق توضیح بده و گزارش پیشرفت درسی کوتاه و کاربردی ارائه کن."
            )
        )
        done_btn = QPushButton("بازگشت به لیست آزمون‌ها")
        done_btn.setObjectName("GlassBtn")
        done_btn.setMinimumHeight(38)
        done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        done_btn.clicked.connect(lambda: (self._stack.setCurrentIndex(0), self.set_active_account(self._active_account_id, self._active_account_label)))
        res_btns.addStretch(1)
        res_btns.addWidget(analyze_btn)
        res_btns.addWidget(done_btn)
        res_btns.addStretch(1)
        cl.addLayout(res_btns)

        lay.addWidget(card)
        lay.addStretch(2)
        return self._wrap_scroll(inner)

    # ------------------------------------------------------------------ Theme
    def apply_theme(self) -> None:
        t = self._get_theme()
        self._scan_btn.setIcon(self._make_icon("refresh", t["nav_active_fg"], 15))
        if hasattr(self, "_gemini_vision_btn"):
            self._gemini_vision_btn.setIcon(self._make_icon("camera", t["accent_soft"], 14))
        if hasattr(self, "_gemini_ctrl_btn"):
            self._refresh_gemini_ctrl_btn_style()
        if hasattr(self, "_gemini_auto_approve_btn"):
            self._refresh_auto_approve_btn_style()
        if hasattr(self, "_gemini_approval_card"):
            self._refresh_approval_banner()
        primary_qss = (
            f"QPushButton#QuizPrimaryBtn {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']}); "
            f"border: 1px solid {t['nav_active_border']}; border-radius: 10px; "
            f"color: {t['nav_active_fg']}; font-size: 12.5px; font-weight: 700; padding: 5px 16px; }}"
            f"QPushButton#QuizPrimaryBtn:disabled {{ opacity: 0.55; }}"
        )
        for btn in self.findChildren(QPushButton, "QuizPrimaryBtn"):
            btn.setStyleSheet(primary_qss)

        self._q_progress_bar.setStyleSheet(
            f"QProgressBar {{ background-color: {t['input_bg']}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background-color: {t['accent']}; border-radius: 3px; }}"
        )
        self._res_icon_lbl.setPixmap(self._make_icon("check_circle", t["accent"], 52).pixmap(52, 52))
        self._update_timer_style(9999)
        self._rebuild_quiz_list()
        if self._attempt is not None:
            self._render_current_question()

    def _update_timer_style(self, secs: int) -> None:
        t = self._get_theme()
        if secs <= 120:
            bg, bd, fg = t["danger_bg"], t["danger_border"], t["danger_soft"]
        elif secs <= 300:
            bg, bd, fg = t["warn_bg"], t["warn_border"], t["warn"]
        else:
            bg, bd, fg = t["accent_bg"], t["accent_border"], t["accent_soft"]
        style = (
            f"background-color: {bg}; border: 1px solid {bd}; border-radius: 10px; "
            f"padding: 2px 12px; font-family: 'Cascadia Code', 'Segoe UI', monospace; "
            f"font-size: 13px; font-weight: 700; color: {fg};"
        )
        self._q_timer_lbl.setStyleSheet(style)
        self._rev_timer_lbl.setStyleSheet(style)

    # ------------------------------------------------------------------ Scan & Details
    def scan_quizzes(self) -> None:
        if self._scan_worker and self._scan_worker.isRunning():
            return
        creds = self._get_creds()
        acc_id = str(creds.get("account_id") or self._active_account_id)
        acc_lbl = str(creds.get("account_label") or self._active_account_label)
        vc = creds.get("vadana_client")
        courses = creds.get("courses") or []
        term_url = str(creds.get("term_url") or "")
        sid = str(creds.get("student_id") or "")
        pw = str(creds.get("password") or "")
        if not courses and not (term_url and sid and pw):
            self._list_status_lbl.setText(f"⚠ ابتدا برای حساب «{acc_lbl}» از تب «اتوماسیون» وارد وادانا شوید.")
            return
        self._scan_account_id = acc_id
        self._scan_on_sync = creds.get("on_vadana_updated")
        self._scan_btn.setEnabled(False)
        self._list_status_lbl.setText(f"در حال بررسی دروس «{acc_lbl}» برای پیدا کردن آزمون‌ها (مستقیم بدون VPN)...")
        self._scan_worker = ScanQuizzesWorker(vc, courses, term_url, sid, pw, self._get_iface())
        self._scan_worker.succeeded.connect(self._on_scan_ok)
        self._scan_worker.failed.connect(self._on_scan_fail)
        self._scan_worker.finished.connect(self._cleanup_scan_worker)
        self._scan_worker.start()

    def _on_scan_ok(self, quizzes: List[QuizInfo], warnings: List[str], vc: VadanaClient, refreshed: List[CourseInfo]) -> None:
        self._quizzes_by_account[self._scan_account_id] = list(quizzes)
        if callable(self._scan_on_sync):
            self._scan_on_sync(vc, refreshed)
        if self._scan_account_id != self._active_account_id:
            return
        self._quizzes = list(quizzes)
        if quizzes:
            msg = f"✓ {to_persian_digits(len(quizzes))} آزمون برای «{self._active_account_label}» پیدا شد."
        else:
            msg = f"در حال حاضر آزمونی برای «{self._active_account_label}» ثبت نشده است."
        if warnings:
            msg += f" ({to_persian_digits(len(warnings))} هشدار بررسی)"
        self._list_status_lbl.setText(msg)
        self._rebuild_quiz_list()

    def _on_scan_fail(self, msg: str) -> None:
        self._list_status_lbl.setText(f"خطا در دریافت آزمون‌ها: {msg}")

    def _cleanup_scan_worker(self) -> None:
        self._scan_btn.setEnabled(True)
        if self._scan_worker is not None:
            self._scan_worker.deleteLater()
            self._scan_worker = None

    def _rebuild_quiz_list(self) -> None:
        _clear_vbox(self._quiz_list_lay)
        t = self._get_theme()
        if not self._quizzes:
            empty = self._make_card(self._get_theme, radius=14)
            el = QVBoxLayout(empty)
            el.setContentsMargins(18, 30, 18, 30)
            el.setSpacing(10)
            msg = QLabel("هنوز آزمونی بارگذاری نشده است.\nاگر هنوز وارد وادانا نشده‌اید، ابتدا در تب «اتوماسیون» لاگین کنید و سپس «دریافت آزمون‌ها» را بزنید.")
            msg.setObjectName("EmptyState")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            msg.setWordWrap(True)
            el.addWidget(msg)
            go_btn = QPushButton("رفتن به تب اتوماسیون")
            go_btn.setObjectName("GlassBtn")
            go_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            go_btn.clicked.connect(self.open_automation_requested.emit)
            el.addWidget(go_btn, 0, Qt.AlignmentFlag.AlignCenter)
            self._quiz_list_lay.addWidget(empty)
            return

        for q in self._quizzes:
            card = self._make_card(self._get_theme, radius=14)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            cl = QVBoxLayout(card)
            cl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
            cl.setContentsMargins(16, 13, 16, 13)
            cl.setSpacing(8)

            top = QHBoxLayout()
            top.setSpacing(8)
            tl = QLabel(q.title)
            tl.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {t['text']};")
            tl.setWordWrap(True)
            top.addWidget(tl, 1)

            if q.kind == "zabanquiz":
                btn = QPushButton("مشاهده قوانین و ورود")
                btn.setObjectName("GlassBtn")
                btn.setFixedHeight(30)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, qobj=q: self._open_quiz_rules(qobj))
                top.addWidget(btn)
            else:
                btn = QPushButton("باز کردن در مرورگر")
                btn.setObjectName("GlassBtn")
                btn.setFixedHeight(30)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, u=q.join_url: QDesktopServices.openUrl(QUrl(u)))
                top.addWidget(btn)
            cl.addLayout(top)

            meta = QHBoxLayout()
            meta.setSpacing(6)
            cchip = QLabel(q.course_title)
            cchip.setStyleSheet(
                f"background-color: {t['chip_bg']}; border-radius: 7px; padding: 2px 8px; "
                f"font-size: 10.5px; color: {t['text_sec']};"
            )
            meta.addWidget(cchip)
            if q.status_text:
                schip = QLabel(q.status_text)
                schip.setStyleSheet(
                    f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 7px; padding: 2px 8px; font-size: 10.5px; font-weight: 600; color: {t['accent_soft']};"
                )
                meta.addWidget(schip)
            meta.addStretch(1)
            cl.addLayout(meta)
            self._quiz_list_lay.addWidget(card)

    def _open_quiz_rules(self, quiz: QuizInfo) -> None:
        if self._details_worker and self._details_worker.isRunning():
            return
        creds = self._get_creds()
        self._details_on_sync = creds.get("on_vadana_updated")
        self._list_status_lbl.setText(f"در حال دریافت شرایط و قوانین «{quiz.title}» (بدون شروع آزمون)...")
        self._details_worker = LoadQuizDetailsWorker(
            vadana_client=creds.get("vadana_client"),
            quiz=quiz,
            term_url=str(creds.get("term_url") or ""),
            username=str(creds.get("student_id") or ""),
            password=str(creds.get("password") or ""),
            preferred_iface=self._get_iface(),
        )
        self._details_worker.succeeded.connect(self._on_rules_loaded)
        self._details_worker.failed.connect(self._on_rules_failed)
        self._details_worker.finished.connect(self._cleanup_details_worker)
        self._details_worker.start()

    def _on_rules_loaded(self, info: QuizSessionInfo, vc: VadanaClient) -> None:
        self._session_info = info
        on_sync = getattr(self, "_details_on_sync", None)
        if callable(on_sync):
            on_sync(vc, [])
        self._list_status_lbl.setText(f"✓ قوانین «{info.exam_title}» دریافت شد.")
        self._populate_rules_view(info)
        self._stack.setCurrentIndex(1)

    def _on_rules_failed(self, msg: str) -> None:
        self._list_status_lbl.setText(f"خطا در دریافت اطلاعات آزمون: {msg}")
        QMessageBox.warning(self, "خطای آزمون", msg)

    def _cleanup_details_worker(self) -> None:
        if self._details_worker is not None:
            self._details_worker.deleteLater()
            self._details_worker = None

    def _populate_rules_view(self, info: QuizSessionInfo) -> None:
        t = self._get_theme()
        self._rules_title_lbl.setText(info.exam_title)
        self._rules_title_lbl.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {t['text']};")
        self._rules_student_lbl.setText(f"{info.student_name}  •  شماره دانشجویی: {info.student_number}")
        self._rules_err_lbl.setVisible(False)
        self._start_exam_btn.setEnabled(True)
        self._start_exam_btn.setText("شروع آزمون")

        _clear_any(self._rules_chips_lay)
        back_lbl = "دارد" if info.allow_backtracking else "ندارد"
        for text_val in (
            f"{to_persian_digits(info.total_questions)} سؤال",
            f"{to_persian_digits(info.duration_minutes)} دقیقه",
            f"بازگشت به سؤال قبل: {back_lbl}",
        ):
            chip = QLabel(text_val)
            chip.setStyleSheet(
                f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                f"border-radius: 9px; padding: 4px 10px; font-size: 11px; font-weight: 700; color: {t['accent_soft']};"
            )
            self._rules_chips_lay.addWidget(chip)
        self._rules_chips_lay.addStretch(1)

        _clear_vbox(self._rules_list_lay)
        for rule in info.rules:
            rf = QFrame()
            rf.setObjectName("QuizRuleRow")
            rf.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            rf.setStyleSheet(
                f"QFrame#QuizRuleRow {{ background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; border-radius: 10px; }}"
            )
            rl = QHBoxLayout(rf)
            rl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
            rl.setContentsMargins(12, 10, 12, 10)
            lbl = QLabel(rule)
            lbl.setStyleSheet(f"border: none; background: transparent; font-size: 12px; color: {t['text']};")
            lbl.setWordWrap(True)
            lbl.setMinimumHeight(20)
            rl.addWidget(lbl)
            self._rules_list_lay.addWidget(rf)

    # ------------------------------------------------------------------ Live Attempt
    def _confirm_and_start_exam(self) -> None:
        if not self._session_info or (self._start_worker and self._start_worker.isRunning()):
            return
        ans = QMessageBox.question(
            self,
            "تأیید شروع آزمون",
            f"آیا از شروع «{self._session_info.exam_title}» مطمئن هستید؟\n\n"
            f"مدت زمان: {to_persian_digits(self._session_info.duration_minutes)} دقیقه\n"
            f"پس از تأیید، فرصت آزمون شما آغاز شده و شمارش معکوس شروع می‌شود.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._start_exam_btn.setEnabled(False)
        self._start_exam_btn.setText("در حال شروع آزمون...")
        self._start_worker = StartQuizAttemptWorker(self._session_info.app_token, self._get_iface())
        self._start_worker.succeeded.connect(self._on_attempt_started)
        self._start_worker.failed.connect(self._on_attempt_start_failed)
        self._start_worker.finished.connect(self._cleanup_start_worker)
        self._start_worker.start()

    def _on_attempt_started(self, state: QuizAttemptState) -> None:
        self._attempt = state
        self._attempt_active = True
        self._attempt_account_id = self._active_account_id
        self._attempt_account_label = self._active_account_label
        self._auto_submitting = False
        self._pending_gemini_action = None
        self._last_auto_advance_mono = 0.0
        self.set_gemini_auto_approve_enabled(False)
        self.set_gemini_answer_control_enabled(False)
        self._sequence = state.current_sequence
        self._answers.clear()
        self._synced_qids.clear()
        for qid, opt_id in state.saved_answers.items():
            self._answers[qid] = {
                "question_id": qid,
                "selected_id": opt_id,
                "sequence": state.current_sequence,
                "finalized": True,
            }
            self._synced_qids.add(qid)

        # Resume right after the last saved answer
        answered_indices = [i for i, q in enumerate(state.questions) if q.id in state.saved_answers]
        if answered_indices:
            self._current_idx = min(max(answered_indices) + 1, max(0, len(state.questions) - 1))
        else:
            self._current_idx = 0

        self._attempt_total_secs = int(state.remaining_time_seconds)
        self._end_mono = time.monotonic() + float(state.remaining_time_seconds)
        self._q_exam_title_lbl.setText(self._session_info.exam_title if self._session_info else "آزمون")
        self._q_save_lbl.setText("آماده پاسخ‌دهی")
        self._prev_q_btn.setVisible(state.allow_backtracking)
        self._rev_back_btn.setVisible(state.allow_backtracking)
        self._on_timer_tick()
        self._timer.start()
        self._render_current_question()
        self._stack.setCurrentIndex(2)

    def _on_attempt_start_failed(self, msg: str) -> None:
        t = self._get_theme()
        self._start_exam_btn.setEnabled(True)
        self._start_exam_btn.setText("شروع آزمون")
        if msg == "EXAM_COMPLETED":
            friendly = "شما قبلاً این آزمون را تکمیل کرده‌اید و فرصت مجدد وجود ندارد."
        elif msg == "QUIZ_UNAUTHORIZED":
            friendly = "نشست آزمون منقضی شده است؛ به لیست برگشته و دوباره وارد شوید."
        else:
            friendly = f"خطا در شروع آزمون: {msg}"
        self._rules_err_lbl.setText(friendly)
        self._rules_err_lbl.setStyleSheet(f"color: {t['danger_soft']}; font-size: 12px; font-weight: 600;")
        self._rules_err_lbl.setVisible(True)

    def _cleanup_start_worker(self) -> None:
        if self._start_worker is not None:
            self._start_worker.deleteLater()
            self._start_worker = None

    def _render_current_question(self) -> None:
        if not self._attempt or not self._attempt.questions:
            return
        t = self._get_theme()
        qs = self._attempt.questions
        self._current_idx = max(0, min(self._current_idx, len(qs) - 1))
        q = qs[self._current_idx]
        total = len(qs)

        self._q_progress_lbl.setText(f"سؤال {to_persian_digits(q.number)} از {to_persian_digits(total)}")
        self._q_progress_bar.setMaximum(total)
        self._q_progress_bar.setValue(self._current_idx + 1)

        q_display_title = _IMG_TAG_RE.sub("", q.title).strip() if q.image_url else q.title
        is_ltr_q = _is_mostly_ltr(q_display_title)
        self._q_text_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight if is_ltr_q else Qt.LayoutDirection.RightToLeft)
        self._q_text_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft if is_ltr_q else Qt.AlignmentFlag.AlignRight)
        self._q_text_lbl.setText(f"{q.number}. {q_display_title}")
        self._q_text_lbl.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {t['text']};")
        self._update_question_image(q.image_url)

        selected = (self._answers.get(q.id) or {}).get("selected_id")
        self._clear_opt_btn.setEnabled(bool(selected))
        proposed_opt_id = (
            str(self._pending_gemini_action.get("option_id") or "")
            if (self._pending_gemini_action and self._pending_gemini_action.get("question_id") == q.id)
            else ""
        )

        _clear_vbox(self._options_lay)
        for opt_idx, opt in enumerate(q.options, start=1):
            is_sel = str(selected or "") == opt.id
            is_prop = bool(proposed_opt_id and proposed_opt_id == opt.id and not is_sel)
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            is_ltr_o = _is_mostly_ltr(opt.text)
            btn.setLayoutDirection(Qt.LayoutDirection.LeftToRight if is_ltr_o else Qt.LayoutDirection.RightToLeft)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            btn.setMinimumHeight(44)
            if is_sel:
                bg, bd, fg, weight = t["accent_bg"], t["accent"], t["accent_soft"], 700
                bd_style = "solid"
            elif is_prop:
                bg, bd, fg, weight = t["warn_bg"], t["warn"], t["text"], 700
                bd_style = "dashed"
            else:
                bg, bd, fg, weight = t["input_bg"], t["input_border"], t["text"], 500
                bd_style = "solid"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; border: 1.5px {bd_style} {bd}; border-radius: 11px; }}"
                f"QPushButton:hover {{ border-color: {t['accent_soft']}; background-color: {t['btn_hover']}; }}"
            )

            ol = QHBoxLayout(btn)
            ol.setContentsMargins(14, 9, 14, 9)
            ol.setSpacing(10)

            dot = QLabel()
            dot.setFixedSize(14, 14)
            dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            if is_sel:
                dot.setStyleSheet(
                    f"background-color: {t['accent']}; border: 3px solid {t['accent_border']}; border-radius: 7px;"
                )
            elif is_prop:
                dot.setStyleSheet(
                    f"background-color: {t['warn']}; border: 3px solid {t['warn_border']}; border-radius: 7px;"
                )
            else:
                dot.setStyleSheet(
                    f"background: transparent; border: 1.5px solid {t['text_muted']}; border-radius: 7px;"
                )

            num_chip = QLabel(to_persian_digits(opt_idx))
            num_chip.setFixedSize(20, 20)
            num_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num_chip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            num_chip.setStyleSheet(
                f"background-color: {t['chip_bg']}; border: none; border-radius: 6px; "
                f"font-size: 10.5px; font-weight: 700; color: {t['accent_soft'] if is_sel else (t['warn'] if is_prop else t['text_sec'])};"
            )

            olbl = QLabel(opt.text)
            olbl.setWordWrap(True)
            olbl.setAlignment((Qt.AlignmentFlag.AlignLeft if is_ltr_o else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter)
            olbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            olbl.setStyleSheet(f"background: transparent; border: none; font-size: 13px; font-weight: {weight}; color: {fg};")

            ol.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            ol.addWidget(num_chip, 0, Qt.AlignmentFlag.AlignVCenter)
            ol.addWidget(olbl, 1)

            if is_prop:
                prop_tag = QLabel("پیشنهاد جمنای")
                prop_tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                prop_tag.setStyleSheet(
                    f"background-color: {t['warn_bg']}; border: 1px solid {t['warn_border']}; "
                    f"border-radius: 7px; padding: 1px 7px; font-size: 10px; font-weight: 700; color: {t['warn']};"
                )
                ol.addWidget(prop_tag, 0, Qt.AlignmentFlag.AlignVCenter)

            btn.clicked.connect(lambda _=False, qid=q.id, oid=opt.id: self._select_option(qid, oid))
            self._options_lay.addWidget(btn)

        self._prev_q_btn.setEnabled(self._attempt.allow_backtracking and self._current_idx > 0)
        is_last = self._current_idx >= total - 1
        self._next_q_btn.setText("مرور و ثبت نهایی" if is_last else "سؤال بعدی")
        self.exam_visual_changed.emit()

    def _update_question_image(self, image_url: str) -> None:
        self._active_img_url = (image_url or "").strip()
        if not self._active_img_url:
            self._q_img_lbl.clear()
            self._q_img_lbl.setVisible(False)
            return

        t = self._get_theme()
        if self._active_img_url in self._img_cache:
            self._set_question_image_bytes(self._img_cache[self._active_img_url])
            return

        if self._active_img_url.startswith("data:image/") and ";base64," in self._active_img_url:
            try:
                raw = base64.b64decode(self._active_img_url.split(";base64,", 1)[1])
                self._img_cache[self._active_img_url] = raw
                self._set_question_image_bytes(raw)
                return
            except Exception:
                pass

        self._q_img_lbl.setPixmap(QPixmap())
        self._q_img_lbl.setText("در حال بارگذاری تصویر سؤال...")
        self._q_img_lbl.setStyleSheet(f"color: {t['text_muted']}; font-size: 11.5px; padding: 8px;")
        self._q_img_lbl.setVisible(True)
        if self._img_worker is None or not self._img_worker.isRunning():
            self._img_worker = LoadQuestionImageWorker(self._active_img_url, self._get_iface())
            self._img_worker.succeeded.connect(self._on_q_img_loaded)
            self._img_worker.failed.connect(self._on_q_img_failed)
            self._img_worker.finished.connect(self._cleanup_img_worker)
            self._img_worker.start()

    def _set_question_image_bytes(self, raw: bytes) -> None:
        pix = QPixmap()
        if not pix.loadFromData(raw):
            self._q_img_lbl.setText("⚠ فرمت تصویر سؤال قابل نمایش نیست.")
            self._q_img_lbl.setVisible(True)
            return
        max_w = max(420, min(720, (self._q_card.width() or 640) - 44))
        if pix.width() > max_w:
            pix = pix.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation)
        self._q_img_lbl.setStyleSheet("padding: 4px; background: transparent;")
        self._q_img_lbl.setPixmap(pix)
        self._q_img_lbl.setVisible(True)
        self.exam_visual_changed.emit()

    def _on_q_img_loaded(self, url: str, raw: bytes) -> None:
        self._img_cache[url] = raw
        if url == self._active_img_url:
            self._set_question_image_bytes(raw)

    def _on_q_img_failed(self, url: str, msg: str) -> None:
        if url == self._active_img_url:
            t = self._get_theme()
            self._q_img_lbl.setPixmap(QPixmap())
            self._q_img_lbl.setText(f"⚠ خطا در دریافت تصویر سؤال: {msg}")
            self._q_img_lbl.setStyleSheet(f"color: {t['danger_soft']}; font-size: 11.5px; padding: 6px;")
            self._q_img_lbl.setVisible(True)

    def _cleanup_img_worker(self) -> None:
        if self._img_worker is not None:
            self._img_worker.deleteLater()
            self._img_worker = None

    def capture_exam_widget_jpeg(self) -> Dict[str, Any]:
        """Render the active in-app exam view (question card, options, images, timer) to JPEG."""
        idx = self._stack.currentIndex()
        scroll_map = {
            1: getattr(self, "_rules_scroll", None),
            2: getattr(self, "_attempt_scroll", None),
            3: getattr(self, "_review_scroll", None),
        }
        sc = scroll_map.get(idx)
        target_w = sc.widget() if isinstance(sc, QScrollArea) else None
        if target_w is None:
            return {"ok": False, "error": "هیچ صفحه آزمون فعالی برای تصویربرداری باز نیست."}

        target_w.ensurePolished()
        target_w.updateGeometry()
        if target_w.layout() is not None:
            target_w.layout().activate()
        vp = sc.viewport() if isinstance(sc, QScrollArea) else None
        vp_w = vp.width() if (vp is not None and self.isVisible()) else 0
        vp_h = vp.height() if (vp is not None and self.isVisible()) else 0
        w_target = vp_w if vp_w >= 480 else max(self.width() or 0, 760)
        if target_w.width() != w_target or target_w.height() < max(target_w.sizeHint().height(), 420):
            target_w.resize(w_target, max(target_w.sizeHint().height(), target_w.minimumSizeHint().height(), vp_h, 460))
            if target_w.layout() is not None:
                target_w.layout().activate()
            h_target = max(target_w.sizeHint().height(), target_w.minimumSizeHint().height(), vp_h, 460)
            target_w.resize(w_target, h_target)
            if target_w.layout() is not None:
                target_w.layout().activate()

        w = max(1, target_w.width())
        h = max(1, target_w.height())
        t = self._get_theme()
        bg_rgba = t.get("shell_mid", (24, 24, 28, 255))
        bg_col = QColor(int(bg_rgba[0]), int(bg_rgba[1]), int(bg_rgba[2]), 255)
        dpr = min(2.0, max(1.0, float(self.devicePixelRatioF() or 1.0)))

        img = QImage(int(round(w * dpr)), int(round(h * dpr)), QImage.Format.Format_RGB32)
        img.setDevicePixelRatio(dpr)
        img.fill(bg_col)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        target_w.render(painter, QPoint(0, 0))
        painter.end()

        if img.width() > 1400:
            img = img.scaledToWidth(1400, Qt.TransformationMode.SmoothTransformation)

        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        ok = img.save(buf, "JPEG", 90)
        jpeg_bytes = bytes(buf.data()) if ok else b""
        buf.close()
        if not jpeg_bytes:
            return {"ok": False, "error": "خطا در رمزگذاری تصویر آزمون."}

        view_names = {1: "rules", 2: "in_exam", 3: "review"}
        return {
            "ok": True,
            "capture_source": f"in_app_{view_names.get(idx, 'exam')}",
            "width": img.width(),
            "height": img.height(),
            "jpeg_bytes": jpeg_bytes,
            "jpeg_b64": base64.b64encode(jpeg_bytes).decode("ascii"),
        }

    def _select_option(self, q_id: str, opt_id: str, clear_pending: bool = True) -> None:
        if clear_pending and self._pending_gemini_action is not None:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
        existing = self._answers.get(q_id) or {}
        seq = existing.get("sequence") or (self._sequence + 1)
        self._answers[q_id] = {
            "question_id": q_id,
            "selected_id": opt_id,
            "sequence": seq,
            "finalized": bool(existing.get("finalized", False)),
        }
        self._synced_qids.discard(q_id)
        self._render_current_question()

    def _clear_current_answer(self, clear_pending: bool = True) -> None:
        if not self._attempt:
            return
        if clear_pending and self._pending_gemini_action is not None:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
        q = self._attempt.questions[self._current_idx]
        if q.id in self._answers:
            self._answers[q.id]["selected_id"] = None
            self._synced_qids.discard(q.id)
            self._render_current_question()

    # ------------------------------------------------------------------ Gemini Permission-Gated Option Control
    def is_gemini_answer_control_enabled(self) -> bool:
        return bool(self._allow_gemini_answer_control)

    def is_gemini_auto_approve_enabled(self) -> bool:
        return bool(self._gemini_auto_approve)

    def set_gemini_answer_control_enabled(self, enabled: bool) -> None:
        flag = bool(enabled)
        self._allow_gemini_answer_control = flag
        if hasattr(self, "_gemini_ctrl_btn"):
            self._gemini_ctrl_btn.blockSignals(True)
            self._gemini_ctrl_btn.setChecked(flag)
            self._gemini_ctrl_btn.blockSignals(False)
            self._refresh_gemini_ctrl_btn_style()
        if not flag:
            if self._gemini_auto_approve:
                self._gemini_auto_approve = False
                if hasattr(self, "_gemini_auto_approve_btn"):
                    self._gemini_auto_approve_btn.blockSignals(True)
                    self._gemini_auto_approve_btn.setChecked(False)
                    self._gemini_auto_approve_btn.blockSignals(False)
                    self._refresh_auto_approve_btn_style()
            if self._pending_gemini_action is not None:
                self._pending_gemini_action = None
                self._refresh_approval_banner()
                if self._attempt is not None:
                    self._render_current_question()

    def set_gemini_auto_approve_enabled(self, enabled: bool) -> None:
        flag = bool(enabled)
        self._gemini_auto_approve = flag
        if flag and not self._allow_gemini_answer_control:
            self._allow_gemini_answer_control = True
            if hasattr(self, "_gemini_ctrl_btn"):
                self._gemini_ctrl_btn.blockSignals(True)
                self._gemini_ctrl_btn.setChecked(True)
                self._gemini_ctrl_btn.blockSignals(False)
                self._refresh_gemini_ctrl_btn_style()
        if hasattr(self, "_gemini_auto_approve_btn"):
            self._gemini_auto_approve_btn.blockSignals(True)
            self._gemini_auto_approve_btn.setChecked(flag)
            self._gemini_auto_approve_btn.blockSignals(False)
            self._refresh_auto_approve_btn_style()
        if flag and self._pending_gemini_action is not None:
            self.resolve_pending_gemini_action(True, source="auto_approve")

    def _refresh_auto_approve_btn_style(self) -> None:
        if not hasattr(self, "_gemini_auto_approve_btn"):
            return
        t = self._get_theme()
        if self._gemini_auto_approve:
            self._gemini_auto_approve_btn.setText("⚡ Auto Approve: روشن")
            self._gemini_auto_approve_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['warn_bg']}; border: 1px solid {t['warn_border']}; "
                f"border-radius: 9px; padding: 2px 10px; font-size: 11px; font-weight: 700; color: {t['warn']}; }}"
            )
        else:
            self._gemini_auto_approve_btn.setText("⚡ Auto Approve: خاموش")
            self._gemini_auto_approve_btn.setStyleSheet("")

    def _refresh_gemini_ctrl_btn_style(self) -> None:
        if not hasattr(self, "_gemini_ctrl_btn"):
            return
        t = self._get_theme()
        if self._allow_gemini_answer_control:
            self._gemini_ctrl_btn.setText(" اجازه انتخاب جمنای: روشن")
            self._gemini_ctrl_btn.setIcon(self._make_icon("gemini", t["accent_soft"], 13))
            self._gemini_ctrl_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                f"border-radius: 9px; padding: 2px 10px; font-size: 11px; font-weight: 700; color: {t['accent_soft']}; }}"
            )
        else:
            self._gemini_ctrl_btn.setText(" اجازه انتخاب جمنای: خاموش")
            self._gemini_ctrl_btn.setIcon(self._make_icon("gemini", t["text_muted"], 13))
            self._gemini_ctrl_btn.setStyleSheet("")

    def _refresh_approval_banner(self) -> None:
        if not hasattr(self, "_gemini_approval_card"):
            return
        act = self._pending_gemini_action
        if not act:
            self._gemini_approval_card.setVisible(False)
            return
        t = self._get_theme()
        self._gemini_approval_title.setStyleSheet(
            f"font-size: 12px; font-weight: 800; color: {t['warn']}; background: transparent; border: none;"
        )
        self._gemini_approval_lbl.setStyleSheet(
            f"font-size: 12.5px; color: {t['text']}; background: transparent; border: none;"
        )
        kind = act.get("action")
        q_num = to_persian_digits(act.get("question_number") or 0)
        reason = str(act.get("reason") or "").strip()
        if kind == "select":
            opt_num = to_persian_digits(act.get("option_number") or 0)
            opt_txt = str(act.get("option_text") or "")
            if act.get("save_option") and act.get("go_next"):
                desc = f"سؤال {q_num}: انتخاب گزینه {opt_num} («{opt_txt}»)، ذخیره در سرور و رفتن به سؤال بعدی"
                self._gemini_approve_btn.setText("✓ تأیید، ثبت و سؤال بعدی")
            elif act.get("save_option"):
                desc = f"سؤال {q_num}: انتخاب و ثبت (ذخیره در سرور) گزینه {opt_num} («{opt_txt}»)"
                self._gemini_approve_btn.setText("✓ تأیید و ثبت گزینه")
            else:
                desc = f"سؤال {q_num}: انتخاب گزینه {opt_num} («{opt_txt}»)"
                self._gemini_approve_btn.setText("✓ تأیید انتخاب")
        elif kind == "clear":
            desc = f"سؤال {q_num}: پاک کردن گزینه انتخاب‌شده"
            self._gemini_approve_btn.setText("✓ تأیید پاک کردن")
        elif kind == "navigate":
            d = act.get("direction")
            if d == "prev":
                desc = f"بازگشت از سؤال {q_num} به سؤال قبلی"
                self._gemini_approve_btn.setText("✓ تأیید بازگشت")
            elif d == "review":
                desc = f"ذخیره پاسخ سؤال {q_num} و رفتن به صفحه مرور پاسخ‌نامه"
                self._gemini_approve_btn.setText("✓ تأیید و مرور پاسخ‌نامه")
            else:
                desc = f"ذخیره پاسخ سؤال {q_num} و رفتن به سؤال بعدی"
                self._gemini_approve_btn.setText("✓ تأیید و سؤال بعدی")
        else:
            desc = "اقدام پیشنهادی دستیار جمنای"
            self._gemini_approve_btn.setText("✓ تأیید")

        if reason:
            desc += f"\nدلیل: {reason}"
        self._gemini_approval_lbl.setText(desc)
        self._gemini_approval_card.setVisible(True)

    def request_gemini_exam_option(
        self,
        *,
        question_number: Optional[int] = None,
        option_number: Optional[int] = None,
        option_id: str = "",
        option_text: str = "",
        save_option: bool = True,
        go_next: Optional[bool] = None,
        clear_selection: bool = False,
        reason: str = "",
    ) -> Dict[str, Any]:
        """Queue an exam option selection/save proposal requiring explicit user approval."""
        if not self._attempt_active or self._attempt is None or not self._attempt.questions:
            return {"ok": False, "error": "هیچ آزمون فعالی در حال اجرا نیست."}
        if not self._allow_gemini_answer_control:
            return {
                "ok": False,
                "permission_required": True,
                "error": (
                    "دسترسی انتخاب و ثبت گزینه برای دستیار جمنای خاموش است. "
                    "از کاربر بخواه ابتدا دکمه «اجازه انتخاب جمنای» را در بالای صفحه آزمون روشن کند."
                ),
            }
        if self._stack.currentIndex() != 2:
            self._stack.setCurrentIndex(2)

        q = self._attempt.questions[self._current_idx]
        if question_number is not None:
            try:
                req_q_num = int(question_number)
            except Exception:
                req_q_num = 0
            if req_q_num > 0 and req_q_num != q.number:
                q_title_clean = _IMG_TAG_RE.sub("", q.title).strip() if q.image_url else q.title.strip()
                err_res: Dict[str, Any] = {
                    "ok": False,
                    "stale_question": True,
                    "error": (
                        f"شماره سؤال ارسالی ({req_q_num}) با سؤال فعال فعلی روی صفحه ({q.number}) مطابقت ندارد. "
                        "لطفاً ابتدا سؤال فعال فعلی زیر را دقیق بخوان و سپس گزینه صحیح همین سؤال را انتخاب کن."
                    ),
                    "current_question_number": q.number,
                    "current_question_title": q_title_clean,
                    "current_question_has_image": bool(q.image_url),
                    "current_question_options": [
                        {"number": i + 1, "id": o.id, "text": o.text}
                        for i, o in enumerate(q.options)
                    ],
                    "current_question_prompt": self.build_current_question_prompt(include_instruction=False),
                }
                notice = self.get_gemini_control_status_notice()
                if notice:
                    err_res["control_status_notice"] = notice
                return err_res
        elif self._gemini_auto_approve and (time.monotonic() - self._last_auto_advance_mono) < 0.75:
            q_title_clean = _IMG_TAG_RE.sub("", q.title).strip() if q.image_url else q.title.strip()
            dup_res: Dict[str, Any] = {
                "ok": False,
                "duplicate_rapid_call": True,
                "error": (
                    f"بلافاصله پس از انتقال خودکار به سؤال {q.number} درخواست تکراری بدون question_number دریافت شد "
                    "و برای جلوگیری از انتخاب اشتباه یا رد شدن سؤال متوقف گردید. ابتدا متن سؤال فعلی زیر را دقیق بخوان "
                    f"و سپس select_exam_option را حتماً با question_number={q.number} صدا بزن."
                ),
                "current_question_number": q.number,
                "current_question_title": q_title_clean,
                "current_question_has_image": bool(q.image_url),
                "current_question_options": [
                    {"number": i + 1, "id": o.id, "text": o.text}
                    for i, o in enumerate(q.options)
                ],
                "current_question_prompt": self.build_current_question_prompt(include_instruction=False),
            }
            notice = self.get_gemini_control_status_notice()
            if notice:
                dup_res["control_status_notice"] = notice
            return dup_res
        req_id = uuid.uuid4().hex[:8]

        if clear_selection or option_number == 0:
            self._pending_gemini_action = {
                "request_id": req_id,
                "action": "clear",
                "question_id": q.id,
                "question_number": q.number,
                "option_id": "",
                "option_number": 0,
                "option_text": "",
                "save_option": False,
                "go_next": False,
                "reason": str(reason or "").strip(),
            }
            if self._gemini_auto_approve:
                res = self.resolve_pending_gemini_action(True, request_id=req_id, source="auto_approve")
                res["auto_approved"] = True
                return res
            self._refresh_approval_banner()
            self._render_current_question()
            return {
                "ok": True,
                "status": "awaiting_user_confirmation",
                "request_id": req_id,
                "question_number": q.number,
                "action": "clear",
                "message": "درخواست پاک کردن گزینه برای تأیید کاربر روی صفحه آزمون نمایش داده شد. منتظر تأیید کاربر بمان.",
            }

        chosen_idx: int = -1
        chosen_opt = None
        if option_id:
            for i, o in enumerate(q.options):
                if o.id == str(option_id).strip():
                    chosen_idx, chosen_opt = i, o
                    break
        if chosen_opt is None and option_number is not None:
            try:
                num = int(option_number)
                if 1 <= num <= len(q.options):
                    chosen_idx, chosen_opt = num - 1, q.options[num - 1]
            except Exception:
                pass
        if chosen_opt is None and option_text:
            needle = str(option_text).strip().lower()
            for i, o in enumerate(q.options):
                if o.text.strip().lower() == needle:
                    chosen_idx, chosen_opt = i, o
                    break
            if chosen_opt is None:
                for i, o in enumerate(q.options):
                    if needle and needle in o.text.strip().lower():
                        chosen_idx, chosen_opt = i, o
                        break

        if chosen_opt is None:
            return {
                "ok": False,
                "error": f"گزینه مورد نظر در سؤال {q.number} پیدا نشد.",
                "available_options": [{"number": i + 1, "id": o.id, "text": o.text} for i, o in enumerate(q.options)],
            }

        effective_go_next = bool(go_next) if go_next is not None else bool(self._gemini_auto_approve)
        self._pending_gemini_action = {
            "request_id": req_id,
            "action": "select",
            "question_id": q.id,
            "question_number": q.number,
            "option_id": chosen_opt.id,
            "option_number": chosen_idx + 1,
            "option_text": chosen_opt.text,
            "save_option": bool(save_option or effective_go_next),
            "go_next": effective_go_next,
            "reason": str(reason or "").strip(),
        }
        if self._gemini_auto_approve:
            res = self.resolve_pending_gemini_action(True, request_id=req_id, source="auto_approve")
            res["auto_approved"] = True
            return res
        self._refresh_approval_banner()
        self._render_current_question()
        return {
            "ok": True,
            "status": "awaiting_user_confirmation",
            "request_id": req_id,
            "question_number": q.number,
            "option_number": chosen_idx + 1,
            "option_id": chosen_opt.id,
            "option_text": chosen_opt.text,
            "save_option": bool(save_option or go_next),
            "go_next": bool(go_next),
            "message": (
                f"پیشنهاد انتخاب گزینه {chosen_idx + 1} («{chosen_opt.text}») روی صفحه آزمون برای تأیید کاربر نمایش داده شد. "
                "کوتاه به کاربر بگو و منتظر تأیید او (با کلیک روی دکمه تأیید یا اعلام شفاهی/متنی) بمان؛ بدون تأیید کاربر هرگز confirm_exam_action را صدا نزن."
            ),
        }

    def request_gemini_exam_navigation(
        self,
        direction: str,
        reason: str = "",
        *,
        question_number: Optional[int] = None,
        allow_skip_unanswered: bool = False,
    ) -> Dict[str, Any]:
        """Queue a next/prev/review exam navigation proposal requiring user approval."""
        if not self._attempt_active or self._attempt is None or not self._attempt.questions:
            return {"ok": False, "error": "هیچ آزمون فعالی در حال اجرا نیست."}
        if not self._allow_gemini_answer_control:
            return {
                "ok": False,
                "permission_required": True,
                "error": "دسترسی کنترل آزمون برای دستیار جمنای خاموش است. کاربر باید ابتدا دکمه «اجازه انتخاب جمنای» را روشن کند.",
            }
        d = (direction or "").strip().lower()
        if d not in ("next", "prev", "review"):
            return {"ok": False, "error": "جهت نامعتبر است؛ از 'next'، 'prev' یا 'review' استفاده کن."}
        if d == "prev":
            if not self._attempt.allow_backtracking:
                return {"ok": False, "error": "بازگشت به سؤال قبلی در این آزمون مجاز نیست."}
            if self._current_idx <= 0:
                return {"ok": False, "error": "هم‌اکنون روی سؤال اول هستید."}

        q = self._attempt.questions[self._current_idx]
        q_title_clean = _IMG_TAG_RE.sub("", q.title).strip() if q.image_url else q.title.strip()
        if question_number is not None:
            try:
                req_q_num = int(question_number)
            except Exception:
                req_q_num = 0
            if req_q_num > 0 and req_q_num != q.number:
                return {
                    "ok": False,
                    "stale_question": True,
                    "error": (
                        f"شماره سؤال ارسالی ({req_q_num}) با سؤال فعال فعلی ({q.number}) مطابقت ندارد؛ "
                        "جابه‌جایی متوقف شد تا سؤالی رد نشود."
                    ),
                    "current_question_number": q.number,
                    "current_question_title": q_title_clean,
                    "current_question_has_image": bool(q.image_url),
                    "current_question_options": [
                        {"number": i + 1, "id": o.id, "text": o.text}
                        for i, o in enumerate(q.options)
                    ],
                    "current_question_prompt": self.build_current_question_prompt(include_instruction=False),
                }

        cur_sel = str((self._answers.get(q.id) or {}).get("selected_id") or "").strip()
        is_unanswered_forward = d in ("next", "review") and not cur_sel
        if is_unanswered_forward and not allow_skip_unanswered:
            skip_res: Dict[str, Any] = {
                "ok": False,
                "skipped_prevented": True,
                "error": (
                    f"سؤال {q.number} هنوز بدون پاسخ است و برای جلوگیری از رد شدن تصادفی سؤال، انتقال متوقف شد! "
                    "در حالت Auto Approve ابزار select_exam_option خودش پس از ثبت گزینه به سؤال بعدی می‌رود و "
                    f"نیازی به navigate_exam_question نیست. ابتدا سؤال {q.number} را بخوان و با "
                    f"select_exam_option(question_number={q.number}, option_number=...) پاسخ بده."
                ),
                "current_question_number": q.number,
                "current_question_title": q_title_clean,
                "current_question_has_image": bool(q.image_url),
                "current_question_options": [
                    {"number": i + 1, "id": o.id, "text": o.text}
                    for i, o in enumerate(q.options)
                ],
                "current_question_prompt": self.build_current_question_prompt(include_instruction=False),
            }
            notice = self.get_gemini_control_status_notice()
            if notice:
                skip_res["control_status_notice"] = notice
            return skip_res

        req_id = uuid.uuid4().hex[:8]
        self._pending_gemini_action = {
            "request_id": req_id,
            "action": "navigate",
            "direction": d,
            "question_id": q.id,
            "question_number": q.number,
            "option_id": "",
            "option_number": 0,
            "option_text": "",
            "save_option": d in ("next", "review"),
            "go_next": d == "next",
            "reason": str(reason or "").strip(),
        }
        # Never auto-approve skipping an unanswered question even if allow_skip_unanswered=True
        if self._gemini_auto_approve and not is_unanswered_forward:
            res = self.resolve_pending_gemini_action(True, request_id=req_id, source="auto_approve")
            res["auto_approved"] = True
            return res
        self._refresh_approval_banner()
        return {
            "ok": True,
            "status": "awaiting_user_confirmation",
            "request_id": req_id,
            "direction": d,
            "question_number": q.number,
            "message": "درخواست جابه‌جایی سؤال برای تأیید کاربر نمایش داده شد. منتظر تأیید کاربر بمان.",
        }

    def resolve_pending_gemini_action(
        self,
        approve: bool,
        request_id: str = "",
        source: str = "gemini",
    ) -> Dict[str, Any]:
        """Execute or reject the pending Gemini exam action after explicit user decision."""
        act = self._pending_gemini_action
        if not act:
            return {"ok": False, "error": "درخواست در انتظار تأییدی وجود ندارد."}
        if request_id and str(request_id).strip() != str(act.get("request_id") or ""):
            return {"ok": False, "error": "شناسه درخواست با درخواست فعال فعلی مطابقت ندارد."}

        if not approve:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
            if self._attempt is not None:
                self._render_current_question()
            if source == "ui":
                self.gemini_action_resolved.emit("✕ درخواست پیشنهادی دستیار جمنای توسط کاربر رد شد.")
            return {"ok": True, "status": "rejected", "message": "درخواست توسط کاربر رد و لغو شد."}

        if not self._attempt_active or self._attempt is None or not self._attempt.questions:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
            return {"ok": False, "error": "آزمون فعال نیست."}
        if not self._allow_gemini_answer_control:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
            return {"ok": False, "permission_required": True, "error": "دسترسی انتخاب گزینه برای جمنای خاموش است."}

        q = self._attempt.questions[self._current_idx]
        if str(act.get("question_id") or "") != q.id:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
            return {"ok": False, "error": "سؤال فعلی تغییر کرده است؛ لطفاً برای سؤال جدید مجدداً درخواست دهید."}

        self._pending_gemini_action = None
        self._refresh_approval_banner()

        kind = act.get("action")
        if kind == "select":
            opt_id = str(act.get("option_id") or "").strip()
            opt_num = int(act.get("option_number") or 0)
            opt_txt = str(act.get("option_text") or "")
            if not opt_id:
                return {"ok": False, "error": f"شناسه گزینه برای سؤال {q.number} نامعتبر است؛ سؤال بدون تغییر ماند."}
            self._select_option(q.id, opt_id, clear_pending=False)
            saved_val = str((self._answers.get(q.id) or {}).get("selected_id") or "").strip()
            if saved_val != opt_id:
                return {"ok": False, "error": f"ثبت گزینه برای سؤال {q.number} تأیید نشد؛ انتقال به سؤال بعد متوقف شد."}
            saved_to_server = False
            moved_next = False
            if act.get("go_next"):
                self._go_next_or_review()
                self._last_auto_advance_mono = time.monotonic()
                saved_to_server = True
                moved_next = True
            elif act.get("save_option"):
                self._finalize_current()
                self._flush_unsynced_answers()
                saved_to_server = True

            prefix = "⚡ Auto Approve: " if source == "auto_approve" else "✓ با تأیید کاربر، "
            summary = f"{prefix}گزینه {to_persian_digits(opt_num)} سؤال {to_persian_digits(q.number)}"
            if moved_next:
                summary += " انتخاب، ثبت و به سؤال بعدی منتقل شد."
            elif saved_to_server:
                summary += " انتخاب و در سرور ثبت (ذخیره) شد."
            else:
                summary += " انتخاب شد."
            if source in ("ui", "auto_approve"):
                self.gemini_action_resolved.emit(summary)

            new_view = {2: "in_exam", 3: "review"}.get(self._stack.currentIndex(), "in_exam")
            new_q_num = (
                self._attempt.questions[self._current_idx].number
                if (self._attempt and 0 <= self._current_idx < len(self._attempt.questions))
                else 0
            )
            res_dict: Dict[str, Any] = {
                "ok": True,
                "status": "executed",
                "action": "select",
                "question_number": q.number,
                "option_number": opt_num,
                "option_text": opt_txt,
                "saved_to_server": saved_to_server,
                "moved_to_next": moved_next,
                "current_view": new_view,
                "current_question_number": new_q_num,
            }
            if moved_next and new_view == "in_exam" and self._attempt and 0 <= self._current_idx < len(self._attempt.questions):
                nq = self._attempt.questions[self._current_idx]
                nq_title = _IMG_TAG_RE.sub("", nq.title).strip() if nq.image_url else nq.title.strip()
                res_dict["next_question_title"] = nq_title
                res_dict["next_question_has_image"] = bool(nq.image_url)
                res_dict["next_question_options"] = [
                    {"number": i + 1, "id": o.id, "text": o.text}
                    for i, o in enumerate(nq.options)
                ]
                res_dict["next_question_prompt"] = self.build_current_question_prompt(include_instruction=False)
                auto_phrase = (
                    "حتماً در انتهای پاسخت به کاربر بگو «رفتیم سؤال بعدی». "
                    if (source == "auto_approve" or self._gemini_auto_approve)
                    else ""
                )
                res_dict["instruction"] = (
                    f"{auto_phrase}"
                    f"به‌صورت خودکار به سؤال {nq.number} منتقل شدی؛ هرگز navigate_exam_question('next') را صدا نزن! "
                    f"ابتدا متن سؤال {nq.number} را دقیق بررسی کن و سپس با select_exam_option(question_number={nq.number}, option_number=...) پاسخ بده."
                )
            elif new_view == "review" and self._attempt:
                unanswered_nums = [
                    qq.number for qq in self._attempt.questions
                    if not str((self._answers.get(qq.id) or {}).get("selected_id") or "").strip()
                ]
                res_dict["unanswered_question_numbers"] = unanswered_nums
                if source == "auto_approve" or self._gemini_auto_approve:
                    res_dict["instruction"] = "آخرین سؤال ثبت شد و وارد صفحه مرور شدیم؛ در انتهای پاسخت بگو «رفتیم صفحه مرور»."
            ctrl_notice = self.get_gemini_control_status_notice()
            if ctrl_notice:
                res_dict["control_status_notice"] = ctrl_notice
            return res_dict

        if kind == "clear":
            self._clear_current_answer(clear_pending=False)
            if source in ("ui", "auto_approve"):
                pfx = "⚡ Auto Approve: " if source == "auto_approve" else "✓ "
                self.gemini_action_resolved.emit(f"{pfx}انتخاب سؤال {to_persian_digits(q.number)} پاک شد.")
            return {"ok": True, "status": "executed", "action": "clear", "question_number": q.number}

        if kind == "navigate":
            d = act.get("direction")
            if d == "prev":
                self._go_prev_question()
            elif d == "review":
                self._finalize_current()
                self._flush_unsynced_answers()
                self._populate_review_view()
                self._stack.setCurrentIndex(3)
            else:
                self._go_next_or_review()
            if source in ("ui", "auto_approve"):
                pfx = "⚡ Auto Approve: " if source == "auto_approve" else "✓ "
                self.gemini_action_resolved.emit(f"{pfx}جابه‌جایی سؤال انجام شد.")
            new_view = {2: "in_exam", 3: "review"}.get(self._stack.currentIndex(), "in_exam")
            new_q_num = (
                self._attempt.questions[self._current_idx].number
                if (self._attempt and 0 <= self._current_idx < len(self._attempt.questions))
                else 0
            )
            nav_res: Dict[str, Any] = {
                "ok": True,
                "status": "executed",
                "action": "navigate",
                "direction": d,
                "current_view": new_view,
                "current_question_number": new_q_num,
            }
            if new_view == "in_exam" and self._attempt and 0 <= self._current_idx < len(self._attempt.questions):
                nq = self._attempt.questions[self._current_idx]
                nq_title = _IMG_TAG_RE.sub("", nq.title).strip() if nq.image_url else nq.title.strip()
                nav_res["current_question_title"] = nq_title
                nav_res["current_question_has_image"] = bool(nq.image_url)
                nav_res["current_question_options"] = [
                    {"number": i + 1, "id": o.id, "text": o.text}
                    for i, o in enumerate(nq.options)
                ]
                nav_res["current_question_prompt"] = self.build_current_question_prompt(include_instruction=False)
            ctrl_notice = self.get_gemini_control_status_notice()
            if ctrl_notice:
                nav_res["control_status_notice"] = ctrl_notice
            return nav_res

        return {"ok": False, "error": "نوع درخواست نامعتبر است."}

    def _finalize_current(self) -> None:
        if not self._attempt:
            return
        q = self._attempt.questions[self._current_idx]
        rec = self._answers.get(q.id)
        if rec is None:
            self._sequence += 1
            self._answers[q.id] = {
                "question_id": q.id,
                "selected_id": None,
                "sequence": self._sequence,
                "finalized": True,
            }
        elif not rec.get("finalized"):
            self._sequence += 1
            rec["sequence"] = self._sequence
            rec["finalized"] = True

    def _flush_unsynced_answers(self) -> None:
        if not self._session_info or (self._save_worker and self._save_worker.isRunning()):
            return
        pending = [
            rec for qid, rec in self._answers.items()
            if rec.get("finalized") and qid not in self._synced_qids
        ]
        if not pending:
            return
        pending.sort(key=lambda r: int(r.get("sequence") or 0))
        self._q_save_lbl.setText("در حال ذخیره پاسخ‌ها...")
        self._save_worker = SaveBatchWorker(self._session_info.app_token, pending, self._get_iface())
        self._save_worker.succeeded.connect(self._on_save_ok)
        self._save_worker.failed.connect(self._on_save_fail)
        self._save_worker.finished.connect(self._cleanup_save_worker)
        self._save_worker.start()

    def _on_save_ok(self, qids: List[str]) -> None:
        self._synced_qids.update(qids)
        self._q_save_lbl.setText("✓ پاسخ‌ها ذخیره شد")

    def _on_save_fail(self, msg: str) -> None:
        self._q_save_lbl.setText("⚠ خطا در ذخیره (در ارسال نهایی مجدداً ارسال می‌شود)")

    def _cleanup_save_worker(self) -> None:
        if self._save_worker is not None:
            self._save_worker.deleteLater()
            self._save_worker = None

    def _go_prev_question(self) -> None:
        if self._attempt and self._attempt.allow_backtracking and self._current_idx > 0:
            self._pending_gemini_action = None
            self._refresh_approval_banner()
            self._current_idx -= 1
            self._render_current_question()

    def _go_next_or_review(self) -> None:
        if not self._attempt:
            return
        self._pending_gemini_action = None
        self._refresh_approval_banner()
        self._finalize_current()
        self._flush_unsynced_answers()
        if self._current_idx >= len(self._attempt.questions) - 1:
            self._populate_review_view()
            self._stack.setCurrentIndex(3)
        else:
            self._current_idx += 1
            self._render_current_question()

    def _populate_review_view(self) -> None:
        if not self._attempt:
            return
        t = self._get_theme()
        answered = 0
        _clear_vbox(self._rev_list_lay)
        for q in self._attempt.questions:
            sel = (self._answers.get(q.id) or {}).get("selected_id")
            opt_txt = next((o.text for o in q.options if o.id == str(sel or "")), "")
            if opt_txt:
                answered += 1
            row = QFrame()
            row.setObjectName("QuizReviewRow")
            row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            row.setStyleSheet(
                f"QFrame#QuizReviewRow {{ background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; border-radius: 9px; }}"
            )
            rl = QVBoxLayout(row)
            rl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.setSpacing(4)
            ql = QLabel(f"{q.number}. {q.title}")
            ql.setStyleSheet(f"border: none; background: transparent; font-size: 11.5px; font-weight: 600; color: {t['text']};")
            ql.setWordWrap(True)
            ql.setMinimumHeight(18)
            al = QLabel(opt_txt if opt_txt else "بدون پاسخ")
            al.setStyleSheet(
                f"border: none; background: transparent; font-size: 11px; font-weight: 700; "
                f"color: {t['accent_soft'] if opt_txt else t['danger_soft']};"
            )
            al.setWordWrap(True)
            al.setMinimumHeight(16)
            rl.addWidget(ql)
            rl.addWidget(al)
            self._rev_list_lay.addWidget(row)

        total = len(self._attempt.questions)
        self._rev_summary_lbl.setText(
            f"پاسخ‌داده‌شده: {to_persian_digits(answered)} از {to_persian_digits(total)}  •  "
            f"بی‌پاسخ: {to_persian_digits(total - answered)}"
        )

    def _on_timer_tick(self) -> None:
        if not self._attempt_active:
            return
        import time as _t
        rem = max(0.0, self._end_mono - _t.monotonic())
        cd = format_countdown(rem)
        self._q_timer_lbl.setText(cd)
        self._rev_timer_lbl.setText(cd)
        self._update_timer_style(int(rem))
        if rem <= 1.0 and not self._auto_submitting:
            self._auto_submitting = True
            self._finalize_current()
            self._submit_exam()

    def _submit_exam(self) -> None:
        if not self._session_info or not self._attempt or (self._finish_worker and self._finish_worker.isRunning()):
            return
        self._submit_final_btn.setEnabled(False)
        self._submit_final_btn.setText("در حال ثبت نهایی...")
        all_answers = list(self._answers.values())
        self._finish_worker = FinishQuizWorker(
            self._session_info.app_token,
            self._sequence,
            all_answers,
            self._get_iface(),
        )
        self._finish_worker.succeeded.connect(self._on_finish_ok)
        self._finish_worker.failed.connect(self._on_finish_fail)
        self._finish_worker.finished.connect(self._cleanup_finish_worker)
        self._finish_worker.start()

    def _on_finish_ok(self, message: str) -> None:
        self._timer.stop()
        was_active = self._attempt_active
        self._attempt_active = False
        self._pending_gemini_action = None
        self.set_gemini_auto_approve_enabled(False)
        self.set_gemini_answer_control_enabled(False)

        # Save completed quiz snapshot for Gemini Live review & progress reporting
        if self._session_info and self._attempt and was_active:
            rem_left = max(0.0, self._end_mono - time.monotonic())
            used_secs = max(0, int(round(self._attempt_total_secs - rem_left)))
            review_items: List[Dict[str, Any]] = []
            for q in self._attempt.questions:
                sel_id = str((self._answers.get(q.id) or {}).get("selected_id") or "")
                sel_txt = next((o.text for o in q.options if o.id == sel_id), "")
                review_items.append({
                    "number": q.number,
                    "question_id": q.id,
                    "title": q.title,
                    "selected_option_id": sel_id,
                    "selected_option_text": sel_txt,
                    "options": [{"id": o.id, "text": o.text} for o in q.options],
                })
            self._last_completed_exam_title = self._session_info.exam_title
            iran_dt = self._get_now() if callable(self._get_now) else None
            self.history.record_completed_attempt(
                exam_id=self._session_info.exam_id,
                exam_title=self._session_info.exam_title,
                course_id=self._session_info.quiz.course_id,
                course_title=self._session_info.quiz.course_title,
                duration_minutes=self._session_info.duration_minutes,
                time_used_seconds=used_secs,
                server_message=message or "",
                items=review_items,
                iran_dt=iran_dt,
                account_id=self._attempt_account_id or self._active_account_id,
                account_label=self._attempt_account_label or self._active_account_label,
            )

        self._res_msg_lbl.setText(message or "آزمون با موفقیت ثبت شد.")
        self._stack.setCurrentIndex(4)

    def _on_finish_fail(self, msg: str) -> None:
        self._auto_submitting = False
        self._submit_final_btn.setEnabled(True)
        self._submit_final_btn.setText("ثبت نهایی آزمون")
        QMessageBox.warning(self, "خطا در ثبت آزمون", msg)

    def _cleanup_finish_worker(self) -> None:
        self._submit_final_btn.setEnabled(True)
        self._submit_final_btn.setText("ثبت نهایی آزمون")
        if self._finish_worker is not None:
            self._finish_worker.deleteLater()
            self._finish_worker = None

    def shutdown(self) -> None:
        self._timer.stop()
        for w in (self._scan_worker, self._details_worker, self._start_worker, self._save_worker, self._finish_worker, self._img_worker):
            if w is not None and w.isRunning():
                w.wait(2500)
