#!/usr/bin/env python3
"""
Automation Tab UI — Multi-Account Vadamap/Vadana Login, Live Iran Clock, Weekly Schedule & Auto-Joiner

Supports multiple simultaneously active accounts: each account maintains its own
independent VadanaClient (cookie jar), course list, weekly schedule, auto-join
settings, background login/refresh/join workers, and automation log. All accounts
are ticked concurrently by a single shared IranClock so multiple accounts can
join their own classes at the exact same time without any interference.
"""

from __future__ import annotations

import html
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import (
    QPointF,
    QRectF,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTextBrowser,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from chat_watcher import format_countdown, probe_direct_connectivity
from vadana_automation import (
    ActiveOccurrence,
    ClassSlot,
    CourseInfo,
    IranClock,
    TEHRAN_TZ,
    WEEKDAY_NAMES_FA,
    VadamapClient,
    VadanaClient,
    ensure_direct_network,
    evaluate_schedule,
    fetch_iran_time,
    format_jalali_full,
    format_jalali_numeric,
    protect_secret,
    python_weekday_to_iran,
    to_persian_digits,
    unprotect_secret,
)

# Harmonious translucent block palette for the weekly timetable
SLOT_PALETTE_DARK = (
    ((16, 185, 129, 76), (52, 211, 153, 210)),   # emerald
    ((56, 189, 248, 72), (56, 189, 248, 200)),   # sky
    ((168, 85, 247, 74), (192, 132, 252, 205)),  # violet
    ((251, 191, 36, 70), (251, 191, 36, 205)),   # amber
    ((244, 114, 182, 68), (244, 114, 182, 200)), # rose
    ((45, 212, 191, 70), (45, 212, 191, 200)),   # teal
    ((129, 140, 248, 74), (165, 180, 252, 205)), # indigo
    ((251, 146, 60, 70), (251, 146, 60, 200)),   # orange
)

SLOT_PALETTE_LIGHT = (
    ((16, 185, 129, 54), (5, 150, 105, 195)),
    ((14, 165, 233, 50), (2, 132, 199, 190)),
    ((147, 51, 234, 46), (126, 34, 206, 185)),
    ((217, 119, 6, 48), (180, 83, 9, 190)),
    ((219, 39, 119, 46), (190, 24, 93, 180)),
    ((13, 148, 136, 50), (15, 118, 110, 190)),
    ((79, 70, 229, 46), (67, 56, 202, 185)),
    ((234, 88, 12, 48), (194, 65, 12, 185)),
)

MAX_ACCOUNT_LOG_LINES = 200


# ---------------------------------------------------------------------- Background Workers (Account-Scoped)
class ClockSyncWorker(QThread):
    synced = Signal(object, str, bool)

    def __init__(self, preferred_iface: Optional[str], extra_url: str = "") -> None:
        super().__init__()
        self.preferred_iface = preferred_iface
        self.extra_url = extra_url

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            dt, src, ok = fetch_iran_time(net, extra_http_url=self.extra_url or None)
            self.synced.emit(dt, src, ok)
        except Exception:
            self.synced.emit(datetime.now(tz=TEHRAN_TZ), "ساعت سیستم", False)


class DirectProbeWorker(QThread):
    probed = Signal(bool, str)

    def __init__(self, preferred_iface: Optional[str]) -> None:
        super().__init__()
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            ok, detail = probe_direct_connectivity(net, host="vadamap.ec.iau.ir", port=443, timeout=4.5)
            self.probed.emit(ok, detail)
        except Exception as exc:
            self.probed.emit(False, str(exc))


class VadamapSearchWorker(QThread):
    results_ready = Signal(str, str, list, str)  # account_id, query, matches, adapter_label
    failed = Signal(str, str)                    # account_id, error_msg

    def __init__(
        self,
        account_id: str,
        query: str,
        preferred_iface: Optional[str],
        cache_path: Path,
        force_refresh: bool = False,
    ) -> None:
        super().__init__()
        self.account_id = account_id
        self.query = query
        self.preferred_iface = preferred_iface
        self.cache_path = cache_path
        self.force_refresh = force_refresh

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            client = VadamapClient(net, cache_path=self.cache_path)
            matches = client.search_units(self.query, force_refresh=self.force_refresh)
            adapter_label = f"{net.alias} ({net.source_ip})" if net.enabled else "مسیر پیش‌فرض"
            self.results_ready.emit(self.account_id, self.query, matches, adapter_label)
        except Exception as exc:
            self.failed.emit(self.account_id, str(exc))


class VadanaLoginWorker(QThread):
    succeeded = Signal(str, str, list, object, str)  # account_id, student_name, courses, client, adapter_label
    failed = Signal(str, str)                        # account_id, error_msg

    def __init__(
        self,
        account_id: str,
        term_url: str,
        username: str,
        password: str,
        preferred_iface: Optional[str],
    ) -> None:
        super().__init__()
        self.account_id = account_id
        self.term_url = term_url
        self.username = username
        self.password = password
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            net = ensure_direct_network(self.preferred_iface)
            client = VadanaClient(net)
            student_name, courses = client.login(self.term_url, self.username, self.password)
            adapter_label = f"{net.alias} ({net.source_ip})" if net.enabled else "مسیر پیش‌فرض"
            self.succeeded.emit(self.account_id, student_name, courses, client, adapter_label)
        except Exception as exc:
            self.failed.emit(self.account_id, str(exc))


class VadanaRefreshCoursesWorker(QThread):
    succeeded = Signal(str, str, list, object)  # account_id, student_name, courses, client
    failed = Signal(str, str)                   # account_id, error_msg

    def __init__(
        self,
        account_id: str,
        client: Optional[VadanaClient],
        term_url: str,
        username: str,
        password: str,
        preferred_iface: Optional[str],
    ) -> None:
        super().__init__()
        self.account_id = account_id
        self.client = client
        self.term_url = term_url
        self.username = username
        self.password = password
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        try:
            c = self.client
            if c is not None and c.logged_in and c.base_url:
                try:
                    name, courses = c.refresh_courses()
                    self.succeeded.emit(self.account_id, name, courses, c)
                    return
                except RuntimeError as exc:
                    if str(exc) != "SESSION_EXPIRED":
                        raise
            if not (self.term_url and self.username and self.password):
                raise RuntimeError("نشست منقضی شده است؛ لطفاً دوباره وارد شوید.")
            net = ensure_direct_network(self.preferred_iface)
            c = VadanaClient(net)
            name, courses = c.login(self.term_url, self.username, self.password)
            self.succeeded.emit(self.account_id, name, courses, c)
        except Exception as exc:
            self.failed.emit(self.account_id, str(exc))


class VadanaJoinWorker(QThread):
    # (account_id, course_id, course_title, occ_key, end_dt, adobe_url, status, error_msg, client, student_name, courses_or_none)
    completed = Signal(str, str, str, str, object, str, str, str, object, str, object)

    def __init__(
        self,
        account_id: str,
        client: Optional[VadanaClient],
        course: CourseInfo,
        occ_key: str,
        end_dt: Optional[datetime],
        term_url: str,
        username: str,
        password: str,
        preferred_iface: Optional[str],
    ) -> None:
        super().__init__()
        self.account_id = account_id
        self.client = client
        self.course = course
        self.occ_key = occ_key
        self.end_dt = end_dt
        self.term_url = term_url
        self.username = username
        self.password = password
        self.preferred_iface = preferred_iface

    def run(self) -> None:
        c = self.client
        refreshed_courses: Optional[List[CourseInfo]] = None
        student_name = c.student_name if c else ""
        try:
            # Ensure we have a live Vadana session (direct non-VPN)
            if c is None or not c.logged_in or not c.base_url:
                if not (self.term_url and self.username and self.password):
                    self.completed.emit(
                        self.account_id, self.course.course_id, self.course.title, self.occ_key, self.end_dt,
                        "", "need_login", "برای ورود به کلاس ابتدا در وادانا لاگین کنید.",
                        c, student_name, None,
                    )
                    return
                net = ensure_direct_network(self.preferred_iface)
                c = VadanaClient(net)
                student_name, refreshed_courses = c.login(self.term_url, self.username, self.password)
                for rc in refreshed_courses:
                    if rc.course_id == self.course.course_id:
                        self.course = rc
                        break

            url, status = c.try_get_adobe_connect_url(self.course)
            if status == "session_expired" and self.term_url and self.username and self.password:
                net = ensure_direct_network(self.preferred_iface)
                c = VadanaClient(net)
                student_name, refreshed_courses = c.login(self.term_url, self.username, self.password)
                for rc in refreshed_courses:
                    if rc.course_id == self.course.course_id:
                        self.course = rc
                        break
                url, status = c.try_get_adobe_connect_url(self.course)

            self.completed.emit(
                self.account_id, self.course.course_id, self.course.title, self.occ_key, self.end_dt,
                url or "", status, "", c, student_name, refreshed_courses,
            )
        except Exception as exc:
            self.completed.emit(
                self.account_id, self.course.course_id, self.course.title, self.occ_key, self.end_dt,
                "", "error", str(exc), c, student_name, refreshed_courses,
            )


# ---------------------------------------------------------------------- Per-Account State
@dataclass
class AccountAutoState:
    account_id: str
    label: str = "اکانت ۱"
    color: str = "#10B981"
    unit_name: str = ""
    selected_unit_id: str = ""
    selected_term_url: str = ""
    selected_term_title: str = ""
    student_id: str = ""
    password: str = ""
    remember_password: bool = True
    auto_enabled: bool = False
    pre_join_mins: int = 2
    retry_secs: int = 25
    disconnect_on_end: bool = True
    switch_to_chat: bool = True
    login_on_startup: bool = False
    courses: List[CourseInfo] = field(default_factory=list)
    student_name: str = ""

    # Runtime (strictly per-account)
    vadana_client: Optional[VadanaClient] = None
    unit_matches: List[Dict[str, Any]] = field(default_factory=list)
    active_auto_occ_key: str = ""
    active_auto_title: str = ""
    active_auto_end_dt: Optional[datetime] = None
    skipped_occ_keys: Set[str] = field(default_factory=set)
    next_join_retry_mono: float = 0.0
    last_active_ids: Set[str] = field(default_factory=set)
    pending_auto_login: bool = False
    login_status_text: str = ""
    log_entries: List[str] = field(default_factory=list)

    # Rich live auto-join status for clear UI & failure notifications
    auto_phase: str = "off"  # off | waiting | attempting | not_open | connected | failed
    auto_status_text: str = ""
    auto_last_error: str = ""
    auto_attempt_count: int = 0
    auto_notified_fail_key: str = ""
    auto_notified_wait_key: str = ""

    # Concurrent per-account workers
    search_worker: Optional[VadamapSearchWorker] = None
    login_worker: Optional[VadanaLoginWorker] = None
    refresh_worker: Optional[VadanaRefreshCoursesWorker] = None
    join_worker: Optional[VadanaJoinWorker] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AccountAutoState":
        enc_pw = str(data.get("auto_password_enc") or "")
        courses = [
            CourseInfo.from_dict(d)
            for d in (data.get("auto_cached_courses") or [])
            if isinstance(d, dict)
        ]
        st = cls(
            account_id=str(data.get("id") or "acc_1"),
            label=str(data.get("label") or "اکانت ۱"),
            color=str(data.get("color") or "#10B981"),
            unit_name=str(data.get("auto_unit_name") or ""),
            selected_unit_id=str(data.get("auto_selected_unit_id") or ""),
            selected_term_url=str(data.get("auto_selected_term_url") or ""),
            selected_term_title=str(data.get("auto_selected_term_title") or ""),
            student_id=str(data.get("auto_student_id") or ""),
            password=unprotect_secret(enc_pw) if enc_pw else "",
            remember_password=bool(data.get("auto_remember_password", True)),
            auto_enabled=bool(data.get("auto_enabled", False)),
            pre_join_mins=max(-30, min(30, int(data.get("auto_pre_join_mins", 2)))),
            retry_secs=max(10, min(120, int(data.get("auto_retry_secs", 25)))),
            disconnect_on_end=bool(data.get("auto_disconnect_on_end", True)),
            switch_to_chat=bool(data.get("auto_switch_to_chat", True)),
            login_on_startup=bool(data.get("auto_login_on_startup", False)),
            courses=courses,
            student_name=str(data.get("auto_cached_student_name") or ""),
        )
        if st.selected_term_url and st.selected_term_title:
            st.login_status_text = (
                f"ترم ذخیره‌شده: {st.selected_term_title}"
                + (f"  •  {len(st.courses)} درس" if st.courses else "")
            )
        return st

    def to_settings_dict(self) -> Dict[str, Any]:
        pw = self.password if self.remember_password else ""
        return {
            "auto_unit_name": self.unit_name.strip(),
            "auto_selected_unit_id": self.selected_unit_id,
            "auto_selected_term_url": self.selected_term_url,
            "auto_selected_term_title": self.selected_term_title,
            "auto_student_id": self.student_id.strip(),
            "auto_password_enc": protect_secret(pw) if pw else "",
            "auto_remember_password": self.remember_password,
            "auto_enabled": self.auto_enabled,
            "auto_pre_join_mins": int(self.pre_join_mins),
            "auto_retry_secs": int(self.retry_secs),
            "auto_disconnect_on_end": self.disconnect_on_end,
            "auto_switch_to_chat": self.switch_to_chat,
            "auto_login_on_startup": self.login_on_startup,
            "auto_cached_courses": [c.to_dict() for c in self.courses],
            "auto_cached_student_name": self.student_name,
        }


# ---------------------------------------------------------------------- Custom Weekly Timeline
class WeeklyScheduleWidget(QWidget):
    """Custom-painted frosted glass 7-day horizontal timetable with live Iran NOW marker."""

    course_clicked = Signal(str)  # course_id

    def __init__(self, theme_getter, is_dark_getter, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._get_theme = theme_getter
        self._is_dark = is_dark_getter
        self._courses: List[CourseInfo] = []
        self._iran_now: datetime = datetime.now(tz=TEHRAN_TZ)
        self._active_ids: Set[str] = set()
        self._hit_boxes: List[Tuple[QRectF, CourseInfo, ClassSlot]] = []
        self._hovered_idx: int = -1
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setMinimumHeight(346)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, courses: List[CourseInfo], iran_now: datetime, active_ids: Set[str]) -> None:
        self._courses = list(courses)
        self._iran_now = iran_now
        self._active_ids = set(active_ids)
        self.update()

    def set_now(self, iran_now: datetime, active_ids: Set[str]) -> None:
        self._iran_now = iran_now
        self._active_ids = set(active_ids)
        self.update()

    def _hour_bounds(self) -> Tuple[int, int]:
        lo, hi = 7, 22
        for c in self._courses:
            for s in c.slots:
                lo = min(lo, max(0, s.start_hour))
                hi = max(hi, min(24, s.end_hour + (1 if s.end_min > 0 else 0)))
        if hi <= lo:
            return 7, 22
        return lo, hi

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self._get_theme()
        is_dark = self._is_dark()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        label_col_w = 66.0
        pad_l = 18.0
        header_h = 26.0
        pad_b = 10.0
        grid_left = pad_l
        grid_right = w - label_col_w - 10.0
        grid_w = max(120.0, grid_right - grid_left)
        grid_top = header_h
        grid_h = max(210.0, h - header_h - pad_b)
        row_h = grid_h / 7.0

        lo_hr, hi_hr = self._hour_bounds()
        span_mins = float((hi_hr - lo_hr) * 60)

        # Right-to-left (RTL) timeline: earliest hour starts on the right next to weekday names
        def x_for_min(total_min: float) -> float:
            frac = max(0.0, min(1.0, (total_min - lo_hr * 60.0) / span_mins))
            return grid_right - frac * grid_w

        now_local = self._iran_now.astimezone(TEHRAN_TZ)
        today_iran = python_weekday_to_iran(now_local.weekday())

        day_font = QFont("Vazirmatn", 9, QFont.Weight.DemiBold)
        day_bold = QFont("Vazirmatn", 9, QFont.Weight.Bold)
        hr_font = QFont("Cascadia Code", 8)

        div_col = QColor(*t["divider"])
        grid_line_col = QColor(div_col.red(), div_col.green(), div_col.blue(), max(18, int(div_col.alpha() * 0.9)))

        for d in range(7):
            ry = grid_top + d * row_h
            row_rect = QRectF(grid_left, ry + 1.5, grid_right - grid_left, row_h - 3.0)
            if d == today_iran:
                ac = QColor(t["accent"])
                p.setBrush(QColor(ac.red(), ac.green(), ac.blue(), 34 if is_dark else 30))
                p.setPen(QPen(QColor(ac.red(), ac.green(), ac.blue(), 95), 1.0))
                p.drawRoundedRect(row_rect, 8, 8)
            else:
                p.setBrush(QColor(255, 255, 255, 7 if is_dark else 58) if d % 2 == 0 else Qt.BrushStyle.NoBrush)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(row_rect, 7, 7)

            lbl_rect = QRectF(grid_right + 8.0, ry, label_col_w - 6.0, row_h)
            if d == today_iran:
                p.setFont(day_bold)
                p.setPen(QColor(t["accent_soft"]))
            else:
                p.setFont(day_font)
                p.setPen(QColor(t["text_sec"]))
            p.drawText(lbl_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, WEEKDAY_NAMES_FA[d])

        step_hr = 2 if grid_w < 540 else 1
        p.setFont(hr_font)
        last_label_x = float("inf")
        for hr in range(lo_hr, hi_hr + 1):
            x = x_for_min(hr * 60)
            p.setPen(QPen(grid_line_col, 1.0, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(x, grid_top), QPointF(x, grid_top + grid_h))
            is_regular = (hr - lo_hr) % step_hr == 0
            if (is_regular or hr == hi_hr) and abs(last_label_x - x) >= 26.0:
                p.setPen(QColor(t["text_muted"]))
                tr = QRectF(x - 18, 2, 36, header_h - 4)
                p.drawText(tr, Qt.AlignmentFlag.AlignCenter, f"{hr:02d}")
                last_label_x = x

        palette = SLOT_PALETTE_DARK if is_dark else SLOT_PALETTE_LIGHT
        self._hit_boxes.clear()
        title_font = QFont("Vazirmatn", 8, QFont.Weight.DemiBold)
        time_font = QFont("Cascadia Code", 7)
        fm_t = QFontMetrics(title_font)

        if not self._courses:
            p.setFont(QFont("Vazirmatn", 10))
            p.setPen(QColor(t["text_muted"]))
            p.drawText(
                QRectF(grid_left, grid_top, grid_w, grid_h),
                Qt.AlignmentFlag.AlignCenter,
                "هنوز برنامه هفتگی برای این اکانت بارگذاری نشده است.\nاز تب «ورود و دروس» وارد سامانه وادانا شوید.",
            )
            p.end()
            return

        color_map: Dict[str, int] = {}
        for idx, c in enumerate(self._courses):
            color_map[c.course_id] = idx % len(palette)

        block_idx = 0
        for c in self._courses:
            fill_rgba, border_rgba = palette[color_map[c.course_id]]
            for s in c.slots:
                x_start = x_for_min(s.start_total_mins)
                x_end = x_for_min(s.end_total_mins)
                x_left = min(x_start, x_end)
                x_right = max(x_start, x_end)
                bw = max(14.0, x_right - x_left)
                if (x_right - x_left) < bw:
                    x_left = max(grid_left, x_right - bw)
                ry = grid_top + s.weekday * row_h
                brect = QRectF(x_left + 1.0, ry + 5.0, max(12.0, bw - 2.0), row_h - 10.0)

                is_live_now = (
                    c.course_id in self._active_ids
                    and s.weekday == today_iran
                    and s.start_total_mins <= (now_local.hour * 60 + now_local.minute) < s.end_total_mins
                )
                is_hov = block_idx == self._hovered_idx

                fill = QColor(*fill_rgba)
                border = QColor(*border_rgba)
                if is_live_now:
                    ac = QColor(t["accent"])
                    fill = QColor(ac.red(), ac.green(), ac.blue(), 105 if is_dark else 85)
                    border = QColor(t["accent_soft"])
                elif is_hov:
                    fill.setAlpha(min(220, fill.alpha() + 45))
                    border.setAlpha(255)

                p.setBrush(fill)
                p.setPen(QPen(border, 1.8 if is_live_now else (1.4 if is_hov else 1.0)))
                p.drawRoundedRect(brect, 7, 7)

                p.save()
                clip = QPainterPath()
                clip.addRoundedRect(brect.adjusted(2, 1, -2, -1), 5, 5)
                p.setClipPath(clip)

                inner = brect.adjusted(4, 2, -4, -2)
                if inner.width() >= 34:
                    p.setFont(title_font)
                    p.setPen(QColor(t["text"]))
                    elided = fm_t.elidedText(c.title, Qt.TextElideMode.ElideRight, int(inner.width()))
                    if inner.height() >= 30 and inner.width() >= 58:
                        p.drawText(
                            QRectF(inner.left(), inner.top(), inner.width(), inner.height() * 0.56),
                            Qt.AlignmentFlag.AlignCenter,
                            elided,
                        )
                        p.setFont(time_font)
                        p.setPen(QColor(t["text_sec"]))
                        rng = f"{s.start_hour:02d}:{s.start_min:02d}-{s.end_hour:02d}:{s.end_min:02d}"
                        p.drawText(
                            QRectF(inner.left(), inner.top() + inner.height() * 0.50, inner.width(), inner.height() * 0.50),
                            Qt.AlignmentFlag.AlignCenter,
                            rng,
                        )
                    else:
                        p.drawText(inner, Qt.AlignmentFlag.AlignCenter, elided)
                p.restore()

                self._hit_boxes.append((brect, c, s))
                block_idx += 1

        now_min = now_local.hour * 60 + now_local.minute + now_local.second / 60.0
        if lo_hr * 60 <= now_min <= hi_hr * 60:
            nx = x_for_min(now_min)
            ac_soft = QColor(t["accent_soft"])
            p.setPen(QPen(QColor(ac_soft.red(), ac_soft.green(), ac_soft.blue(), 190), 1.6))
            p.drawLine(QPointF(nx, grid_top - 2), QPointF(nx, grid_top + grid_h))
            p.setBrush(ac_soft)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(nx, grid_top - 2), 3.6, 3.6)

        p.end()

    def _hit_test(self, pos: QPointF) -> int:
        for i, (rect, _c, _s) in enumerate(self._hit_boxes):
            if rect.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        idx = self._hit_test(event.position())
        if idx != self._hovered_idx:
            self._hovered_idx = idx
            self.setCursor(Qt.CursorShape.PointingHandCursor if idx >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()
        if idx >= 0:
            _rect, c, s = self._hit_boxes[idx]
            tip = f"{c.title}\n{s.display_fa}\nبرای تلاش ورود کلیک کنید"
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hovered_idx != -1:
            self._hovered_idx = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._hit_test(event.position())
            if idx >= 0:
                self.course_clicked.emit(self._hit_boxes[idx][1].course_id)
                return
        super().mousePressEvent(event)


# ---------------------------------------------------------------------- Automation Tab Widget
class AutomationTabWidget(QWidget):
    """Multi-account Automation tab: independent Vadana logins, schedules, and simultaneous auto-joiners."""

    join_class_requested = Signal(str, str, str, str, object)  # account_id, adobe_url, course_title, occ_key, end_dt
    leave_class_requested = Signal(str, str)                   # account_id, course_title
    status_badge_changed = Signal(str, str)                    # state_key, tooltip
    account_state_changed = Signal(str)                        # account_id
    add_account_requested = Signal()
    select_account_requested = Signal(str, bool)               # account_id, switch_to_chat
    connect_account_requested = Signal(str)                    # account_id
    disconnect_account_requested = Signal(str)                 # account_id
    rename_account_requested = Signal(str)                     # account_id
    delete_account_requested = Signal(str)                     # account_id
    settings_dirty = Signal()
    notify_requested = Signal(str, str)                        # title, body
    auto_live_status_changed = Signal(str, dict)               # account_id, status_payload
    toast_requested = Signal(str, str)                         # message, kind

    def __init__(
        self,
        accounts_data: List[Dict[str, Any]],
        active_account_id: str,
        app_dir: Path,
        theme_getter: Callable[[], Dict[str, Any]],
        is_dark_getter: Callable[[], bool],
        icon_factory: Callable[..., Any],
        card_factory: Callable[..., QFrame],
        toggle_factory: Callable[..., QWidget],
        setting_row_factory: Callable[[str, str, QWidget], QWidget],
        iface_getter: Callable[[], str],
        is_chat_active_getter: Callable[[str], bool],
        account_live_info_getter: Optional[Callable[[str], Dict[str, Any]]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._cache_path = app_dir / "vadamap_cache.json"
        self._get_theme = theme_getter
        self._is_dark = is_dark_getter
        self._make_icon = icon_factory
        self._make_card = card_factory
        self._make_toggle = toggle_factory
        self._make_setting_row = setting_row_factory
        self._get_iface = iface_getter
        self._is_chat_active = is_chat_active_getter
        self._get_live_info = account_live_info_getter

        self._clock = IranClock()
        self._accounts: Dict[str, AccountAutoState] = {}
        self._account_order: List[str] = []
        for raw in (accounts_data or []):
            if isinstance(raw, dict):
                st = AccountAutoState.from_dict(raw)
                self._accounts[st.account_id] = st
                self._account_order.append(st.account_id)
        if not self._accounts:
            st = AccountAutoState(account_id="acc_1", label="اکانت ۱")
            self._accounts[st.account_id] = st
            self._account_order.append(st.account_id)

        self._active_id: str = active_account_id if active_account_id in self._accounts else self._account_order[0]
        self._last_ui_minute_key: str = ""
        self._syncing: bool = False
        self._clock_worker: Optional[ClockSyncWorker] = None
        self._probe_worker: Optional[DirectProbeWorker] = None
        self._overview_countdown_lbls: Dict[str, QLabel] = {}
        self._overview_dirty: bool = True

        self._build_ui()
        self._load_active_account_to_ui()
        self.apply_theme()

        # Shared 1-second tick driving Iran clock + ALL accounts' schedulers concurrently
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._on_tick)
        self._tick_timer.start()

        QTimer.singleShot(350, self.sync_iran_clock)
        QTimer.singleShot(900, self._maybe_startup_logins)

    # ------------------------------------------------------------------ Active Account Accessors
    def _cur(self) -> AccountAutoState:
        st = self._accounts.get(self._active_id)
        if st is None:
            self._active_id = self._account_order[0]
            st = self._accounts[self._active_id]
        return st

    def get_account_state(self, account_id: Optional[str] = None) -> AccountAutoState:
        if account_id and account_id in self._accounts:
            return self._accounts[account_id]
        return self._cur()

    @property
    def _courses(self) -> List[CourseInfo]:
        return self._cur().courses

    @property
    def _student_name(self) -> str:
        return self._cur().student_name

    @property
    def _vadana_client(self) -> Optional[VadanaClient]:
        return self._cur().vadana_client

    @property
    def _active_auto_title(self) -> str:
        return self._cur().active_auto_title

    # ------------------------------------------------------------------ Multi-Account Lifecycle API
    def set_active_account(self, account_id: str) -> None:
        if account_id not in self._accounts:
            return
        if account_id == self._active_id:
            self._sync_account_badge_header()
            return
        self._flush_ui_to_active_account()
        self._active_id = account_id
        self._load_active_account_to_ui()
        self._rebuild_courses_ui()
        self._rebuild_day_cards_ui()
        self.weekly_widget.set_data(self._cur().courses, self._clock.now(), self._cur().last_active_ids)
        self._update_active_account_ui(force=True)
        if self._sub_pages.currentIndex() == 3:
            self.refresh_all_accounts_overview()

    def add_account(self, acc_data: Dict[str, Any], switch: bool = False) -> None:
        st = AccountAutoState.from_dict(acc_data)
        if st.account_id in self._accounts:
            return
        self._accounts[st.account_id] = st
        self._account_order.append(st.account_id)
        if switch:
            self.set_active_account(st.account_id)
        self._overview_dirty = True
        if self._sub_pages.currentIndex() == 3:
            self.refresh_all_accounts_overview()
        self._update_status_badge()

    def remove_account(self, account_id: str) -> None:
        if account_id not in self._accounts or len(self._accounts) <= 1:
            return
        st = self._accounts.pop(account_id)
        if account_id in self._account_order:
            self._account_order.remove(account_id)
        for w in (st.search_worker, st.login_worker, st.refresh_worker, st.join_worker):
            if w is not None and w.isRunning():
                w.wait(1500)
        if self._active_id == account_id:
            self._active_id = self._account_order[0]
            self._load_active_account_to_ui()
            self._rebuild_courses_ui()
            self._rebuild_day_cards_ui()
            self.weekly_widget.set_data(self._cur().courses, self._clock.now(), self._cur().last_active_ids)
        self._overview_dirty = True
        if self._sub_pages.currentIndex() == 3:
            self.refresh_all_accounts_overview()
        self._update_status_badge()

    def update_account_meta(self, account_id: str, label: Optional[str] = None, color: Optional[str] = None) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        if label is not None and label.strip():
            st.label = label.strip()
        if color is not None and color.strip():
            st.color = color.strip()
        if account_id == self._active_id:
            self._sync_account_badge_header()
        self._overview_dirty = True
        if self._sub_pages.currentIndex() == 3:
            self.refresh_all_accounts_overview()

    def open_all_accounts_subtab(self) -> None:
        self._switch_sub(3)

    def set_account_auto_enabled(self, account_id: str, enabled: bool) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        flag = bool(enabled)
        if st.auto_enabled == flag:
            return
        st.auto_enabled = flag
        if flag:
            st.next_join_retry_mono = 0.0
            st.auto_attempt_count = 0
            st.auto_last_error = ""
            st.auto_notified_fail_key = ""
            st.auto_notified_wait_key = ""
            st.auto_phase = "waiting"
            st.auto_status_text = "ورود خودکار روشن شد — در حال بررسی برنامه کلاسی..."
            self._log_for(account_id, "info", "ورود خودکار به کلاس‌ها فعال شد.")
        else:
            st.auto_phase = "off"
            st.auto_status_text = "ورود خودکار خاموش است."
            st.auto_last_error = ""
            self._log_for(account_id, "warn", "ورود خودکار به کلاس‌ها متوقف شد.")
        if account_id == self._active_id:
            self._syncing = True
            try:
                self.auto_enabled_chk.setChecked(flag)
                if hasattr(self, "quick_auto_chk"):
                    self.quick_auto_chk.setChecked(flag)
            finally:
                self._syncing = False
        self._emit_dirty()
        self.account_state_changed.emit(account_id)
        self._update_status_badge()
        self._emit_live_auto_status(account_id)
        self._tick_all_accounts(force_ui=True)
        self.toast_requested.emit(
            f"ورود خودکار برای «{st.label}» روشن و ذخیره شد" if flag else f"ورود خودکار برای «{st.label}» خاموش شد",
            "success" if flag else "info",
        )

    def collect_account_settings(self, account_id: str) -> Dict[str, Any]:
        if account_id == self._active_id:
            self._flush_ui_to_active_account()
        st = self._accounts.get(account_id)
        return st.to_settings_dict() if st is not None else {}

    def collect_settings(self) -> Dict[str, Any]:
        return self.collect_account_settings(self._active_id)

    def get_account_auto_summary(self, account_id: str) -> Dict[str, Any]:
        st = self._accounts.get(account_id)
        if st is None:
            return {}
        now = self._clock.now()
        active_occs, next_occ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        return {
            "account_id": st.account_id,
            "label": st.label,
            "student_name": st.student_name,
            "student_id": st.student_id,
            "unit_name": st.unit_name,
            "term_title": st.selected_term_title,
            "logged_in_vadana": bool(st.vadana_client and st.vadana_client.logged_in),
            "courses_count": len(st.courses),
            "auto_enabled": st.auto_enabled,
            "join_offset_minutes": st.pre_join_mins,
            "active_auto_class": st.active_auto_title,
            "active_schedule_class": active_occs[0].course.title if active_occs else "",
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
                {"course_id": c.course_id, "title": c.title, "schedule": [s.display_fa for s in c.slots]}
                for c in st.courses
            ],
        }

    def get_active_auto_count(self) -> int:
        return sum(1 for st in self._accounts.values() if st.auto_enabled)

    # ------------------------------------------------------------------ UI Build
    def _wrap_scroll(self, inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAutoFillBackground(False)
        sc.setWidget(inner)
        return sc

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sub-toolbar: sub-tab pills + active account pill + status badge
        sub_bar = QFrame()
        sub_bar.setObjectName("SubStrip")
        sb_lay = QHBoxLayout(sub_bar)
        sb_lay.setContentsMargins(16, 10, 16, 10)
        sb_lay.setSpacing(6)

        self._sub_btns: List[QPushButton] = []
        for idx, lbl in enumerate(("ورود و دروس", "برنامه هفتگی", "تنظیمات خودکار", "همه اکانت‌ها")):
            btn = QPushButton(lbl)
            btn.setObjectName("FilterPill")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=idx: self._switch_sub(i))
            self._sub_btns.append(btn)
            sb_lay.addWidget(btn)

        sb_lay.addStretch(1)

        self._active_acc_pill = QLabel("")
        self._active_acc_pill.setFixedHeight(23)
        self._active_acc_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_lay.addWidget(self._active_acc_pill)

        self._min_clock_pill = QLabel("--:--")
        self._min_clock_pill.setObjectName("IpChip")
        self._min_clock_pill.setFixedHeight(23)
        self._min_clock_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._min_clock_pill.setVisible(False)
        sb_lay.addWidget(self._min_clock_pill)

        self.auto_status_pill = QLabel("متوقف")
        self.auto_status_pill.setObjectName("StatePill")
        self.auto_status_pill.setFixedHeight(23)
        self.auto_status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_lay.addWidget(self.auto_status_pill)

        root.addWidget(sub_bar)

        # Live Iran Date & Clock Banner
        clk_wrap = QWidget()
        clk_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        cw = QVBoxLayout(clk_wrap)
        cw.setContentsMargins(18, 12, 18, 4)

        clk_card = self._make_card(self._get_theme, radius=13)
        self._clk_card = clk_card
        cl = QHBoxLayout(clk_card)
        cl.setContentsMargins(14, 9, 14, 9)
        cl.setSpacing(10)

        date_col = QVBoxLayout()
        date_col.setSpacing(1)
        self.jalali_lbl = QLabel("در حال همگام‌سازی تاریخ...")
        self.jalali_lbl.setObjectName("CardTitle")
        self.sync_src_lbl = QLabel("دریافت ساعت دقیق ایران از اینترنت (مستقیم)")
        self.sync_src_lbl.setObjectName("MiniMeta")
        date_col.addWidget(self.jalali_lbl)
        date_col.addWidget(self.sync_src_lbl)
        cl.addLayout(date_col, 1)

        self.clock_lbl = QLabel("--:--:--")
        self.clock_lbl.setObjectName("IranClockBig")
        self.clock_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.clock_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(self.clock_lbl)

        self.sync_clock_btn = QPushButton()
        self.sync_clock_btn.setObjectName("MiniIconBtn")
        self.sync_clock_btn.setFixedSize(30, 30)
        self.sync_clock_btn.setToolTip("همگام‌سازی مجدد ساعت و تاریخ ایران")
        self.sync_clock_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_clock_btn.clicked.connect(self.sync_iran_clock)
        cl.addWidget(self.sync_clock_btn)

        cw.addWidget(clk_card)

        # Always-visible Auto-Join Readiness & Live Status Card (removes confusion across sub-tabs)
        self.auto_hero_card = self._make_card(self._get_theme, radius=13)
        ahl = QVBoxLayout(self.auto_hero_card)
        ahl.setContentsMargins(14, 10, 14, 10)
        ahl.setSpacing(7)

        ah_top = QHBoxLayout()
        ah_top.setSpacing(8)
        self.quick_auto_title = QLabel("ورود خودکار به کلاس‌ها")
        self.quick_auto_title.setObjectName("CardTitle")
        self.quick_auto_chk = self._make_toggle(self._get_theme)
        self.quick_auto_chk.toggled.connect(self._on_auto_enabled_toggled)
        self.vpn_probe_btn = QPushButton("تست عبور از VPN")
        self.vpn_probe_btn.setObjectName("GlassBtn")
        self.vpn_probe_btn.setFixedHeight(26)
        self.vpn_probe_btn.setToolTip("بررسی اتصال مستقیم کلاس‌ها به سرور دانشگاه حتی هنگام روشن بودن VPN")
        self.vpn_probe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.vpn_probe_btn.clicked.connect(self._run_direct_vpn_probe)
        ah_top.addWidget(self.quick_auto_title)
        ah_top.addStretch(1)
        ah_top.addWidget(self.vpn_probe_btn)
        ah_top.addWidget(self.quick_auto_chk)
        ahl.addLayout(ah_top)

        self.steps_strip_lbl = QLabel("")
        self.steps_strip_lbl.setObjectName("MiniMeta")
        self.steps_strip_lbl.setWordWrap(True)
        ahl.addWidget(self.steps_strip_lbl)

        ah_alert_row = QHBoxLayout()
        ah_alert_row.setSpacing(8)
        self.auto_live_banner = QLabel("")
        self.auto_live_banner.setWordWrap(True)
        self.hero_retry_btn = QPushButton("تلاش مجدد الان")
        self.hero_retry_btn.setObjectName("GlassBtn")
        self.hero_retry_btn.setFixedHeight(26)
        self.hero_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hero_retry_btn.clicked.connect(lambda: self._retry_active_class_now(self._active_id))
        self.hero_retry_btn.setVisible(False)
        ah_alert_row.addWidget(self.auto_live_banner, 1)
        ah_alert_row.addWidget(self.hero_retry_btn)
        ahl.addLayout(ah_alert_row)

        cw.addWidget(self.auto_hero_card)
        root.addWidget(clk_wrap)

        # Sub-pages
        self._sub_pages = QStackedWidget()
        self._sub_pages.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._sub_pages.addWidget(self._build_login_courses_page())       # 0
        self._sub_pages.addWidget(self._build_schedule_page())            # 1
        self._sub_pages.addWidget(self._build_scheduler_settings_page())  # 2
        self._sub_pages.addWidget(self._build_all_accounts_page())        # 3
        root.addWidget(self._sub_pages, 1)

    def _build_login_courses_page(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 10, 18, 16)
        lay.setSpacing(12)

        login_card = self._make_card(self._get_theme, radius=14)
        ll = QVBoxLayout(login_card)
        ll.setContentsMargins(16, 14, 16, 14)
        ll.setSpacing(9)

        head_r = QHBoxLayout()
        ht = QLabel("ورود خودکار از طریق وادامپ و وادانا")
        ht.setObjectName("SectionTitle")
        badge = QLabel("بدون VPN • مستقیم")
        badge.setObjectName("DirectBadge")
        head_r.addWidget(ht, 1)
        head_r.addWidget(badge)
        ll.addLayout(head_r)

        u_lbl = QLabel("نام واحد دانشگاهی")
        u_lbl.setObjectName("FieldLabel")
        ll.addWidget(u_lbl)

        u_row = QHBoxLayout()
        u_row.setSpacing(8)
        self.unit_edit = QLineEdit()
        self.unit_edit.setObjectName("GlassInput")
        self.unit_edit.setPlaceholderText("مثلاً: واحد تهران مرکز")
        self.unit_edit.textChanged.connect(self._on_form_field_changed)
        self.unit_edit.returnPressed.connect(lambda: self._search_vadamap(self._active_id, False))
        self.search_unit_btn = QPushButton("جستجوی واحد")
        self.search_unit_btn.setObjectName("GlassBtn")
        self.search_unit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_unit_btn.clicked.connect(lambda: self._search_vadamap(self._active_id, False))
        self.refresh_vadamap_btn = QPushButton()
        self.refresh_vadamap_btn.setObjectName("MiniIconBtn")
        self.refresh_vadamap_btn.setFixedSize(32, 32)
        self.refresh_vadamap_btn.setToolTip("دریافت مجدد لیست واحدها از وادامپ")
        self.refresh_vadamap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_vadamap_btn.clicked.connect(lambda: self._search_vadamap(self._active_id, True))
        u_row.addWidget(self.unit_edit, 1)
        u_row.addWidget(self.search_unit_btn)
        u_row.addWidget(self.refresh_vadamap_btn)
        ll.addLayout(u_row)

        self.picker_row_widget = QWidget()
        self.picker_row_widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        pr = QGridLayout(self.picker_row_widget)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setHorizontalSpacing(8)
        pr.setVerticalSpacing(4)
        ul2 = QLabel("واحد یافت‌شده")
        ul2.setObjectName("FieldLabel")
        tl2 = QLabel("نیمسال / ترم")
        tl2.setObjectName("FieldLabel")
        self.unit_combo = QComboBox()
        self.unit_combo.setObjectName("GlassCombo")
        self.unit_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.unit_combo.setMinimumContentsLength(6)
        self.unit_combo.setMinimumWidth(0)
        self.unit_combo.currentIndexChanged.connect(self._on_unit_combo_changed)
        self.term_combo = QComboBox()
        self.term_combo.setObjectName("GlassCombo")
        self.term_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.term_combo.setMinimumContentsLength(6)
        self.term_combo.setMinimumWidth(0)
        self.term_combo.currentIndexChanged.connect(self._on_term_combo_changed)
        pr.addWidget(ul2, 0, 0)
        pr.addWidget(tl2, 0, 1)
        pr.addWidget(self.unit_combo, 1, 0)
        pr.addWidget(self.term_combo, 1, 1)
        pr.setColumnStretch(0, 1)
        pr.setColumnStretch(1, 1)
        self.picker_row_widget.setVisible(False)
        ll.addWidget(self.picker_row_widget)

        cg = QGridLayout()
        cg.setHorizontalSpacing(8)
        cg.setVerticalSpacing(4)
        id_lbl = QLabel("شماره دانشجویی")
        id_lbl.setObjectName("FieldLabel")
        pw_lbl = QLabel("رمز عبور")
        pw_lbl.setObjectName("FieldLabel")
        self.student_id_edit = QLineEdit()
        self.student_id_edit.setObjectName("GlassInput")
        self.student_id_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.student_id_edit.setPlaceholderText("مثال: 400123456")
        self.student_id_edit.textChanged.connect(self._on_form_field_changed)

        pw_wrap = QWidget()
        pw_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        pw_lay = QHBoxLayout(pw_wrap)
        pw_lay.setContentsMargins(0, 0, 0, 0)
        pw_lay.setSpacing(6)
        self.password_edit = QLineEdit()
        self.password_edit.setObjectName("GlassInput")
        self.password_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("••••••••")
        self.password_edit.returnPressed.connect(lambda: self._start_login_flow(self._active_id))
        self.password_edit.textChanged.connect(self._on_form_field_changed)
        self.show_pw_btn = QPushButton()
        self.show_pw_btn.setObjectName("MiniIconBtn")
        self.show_pw_btn.setCheckable(True)
        self.show_pw_btn.setFixedSize(32, 32)
        self.show_pw_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_pw_btn.toggled.connect(
            lambda c: self.password_edit.setEchoMode(QLineEdit.EchoMode.Normal if c else QLineEdit.EchoMode.Password)
        )
        pw_lay.addWidget(self.password_edit, 1)
        pw_lay.addWidget(self.show_pw_btn)

        cg.addWidget(id_lbl, 0, 0)
        cg.addWidget(pw_lbl, 0, 1)
        cg.addWidget(self.student_id_edit, 1, 0)
        cg.addWidget(pw_wrap, 1, 1)
        cg.setColumnStretch(0, 1)
        cg.setColumnStretch(1, 1)
        ll.addLayout(cg)

        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        self.remember_pw_chk = self._make_toggle(self._get_theme)
        self.remember_pw_chk.toggled.connect(self._on_form_field_changed)
        rem_lbl = QLabel("ذخیره امن رمز عبور")
        rem_lbl.setObjectName("MiniMeta")
        act_row.addWidget(self.remember_pw_chk)
        act_row.addWidget(rem_lbl)
        act_row.addStretch(1)

        self.logout_btn = QPushButton("خروج از حساب")
        self.logout_btn.setObjectName("GlassBtn")
        self.logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logout_btn.clicked.connect(lambda: self._logout_account(self._active_id))
        self.logout_btn.setVisible(False)
        act_row.addWidget(self.logout_btn)

        self.login_btn = QPushButton("ورود و دریافت دروس")
        self.login_btn.setObjectName("AccentPrimaryBtn")
        self.login_btn.setMinimumHeight(34)
        self.login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_btn.clicked.connect(lambda: self._start_login_flow(self._active_id))
        act_row.addWidget(self.login_btn)
        ll.addLayout(act_row)

        self.login_status_lbl = QLabel("")
        self.login_status_lbl.setObjectName("MiniMeta")
        self.login_status_lbl.setWordWrap(True)
        ll.addWidget(self.login_status_lbl)

        lay.addWidget(login_card)

        courses_card = self._make_card(self._get_theme, radius=14)
        cl = QVBoxLayout(courses_card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(10)

        ch = QHBoxLayout()
        ch.setSpacing(8)
        self.courses_title_lbl = QLabel("درس‌های من")
        self.courses_title_lbl.setObjectName("SectionTitle")
        self.courses_meta_lbl = QLabel("0 درس")
        self.courses_meta_lbl.setObjectName("MiniMeta")
        self.refresh_courses_btn = QPushButton()
        self.refresh_courses_btn.setObjectName("MiniIconBtn")
        self.refresh_courses_btn.setFixedSize(28, 28)
        self.refresh_courses_btn.setToolTip("بروزرسانی لیست دروس از وادانا")
        self.refresh_courses_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_courses_btn.clicked.connect(lambda: self._refresh_courses(self._active_id))
        ch.addWidget(self.courses_title_lbl)
        ch.addWidget(self.courses_meta_lbl)
        ch.addStretch(1)
        ch.addWidget(self.refresh_courses_btn)
        cl.addLayout(ch)

        self.courses_list_lay = QVBoxLayout()
        self.courses_list_lay.setSpacing(8)
        cl.addLayout(self.courses_list_lay)
        lay.addWidget(courses_card)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_schedule_page(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 10, 18, 16)
        lay.setSpacing(12)

        tl_card = self._make_card(self._get_theme, radius=14)
        tll = QVBoxLayout(tl_card)
        tll.setContentsMargins(14, 12, 14, 12)
        tll.setSpacing(6)

        th = QHBoxLayout()
        tt = QLabel("نمای هفتگی کلاس‌ها")
        tt.setObjectName("SectionTitle")
        tsub = QLabel("خط رنگی عمودی، ساعت فعلی ایران را نشان می‌دهد")
        tsub.setObjectName("MiniMeta")
        th.addWidget(tt)
        th.addStretch(1)
        th.addWidget(tsub)
        tll.addLayout(th)

        self.weekly_widget = WeeklyScheduleWidget(self._get_theme, self._is_dark)
        self.weekly_widget.course_clicked.connect(lambda cid: self._manual_join_by_id(self._active_id, cid))
        tll.addWidget(self.weekly_widget)
        lay.addWidget(tl_card)

        self.day_cards_container = QWidget()
        self.day_cards_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.day_cards_lay = QVBoxLayout(self.day_cards_container)
        self.day_cards_lay.setContentsMargins(0, 0, 0, 0)
        self.day_cards_lay.setSpacing(8)
        lay.addWidget(self.day_cards_container)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_scheduler_settings_page(self) -> QWidget:
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 10, 18, 16)
        lay.setSpacing(12)

        c_auto = self._make_card(self._get_theme, radius=14)
        al = QVBoxLayout(c_auto)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(10)

        at = QLabel("زمان‌بندی و ورود خودکار به کلاس‌ها")
        at.setObjectName("SectionTitle")
        al.addWidget(at)

        self.auto_enabled_chk = self._make_toggle(self._get_theme)
        self.auto_enabled_chk.toggled.connect(self._on_auto_enabled_toggled)
        self._auto_enabled_row = self._make_setting_row(
            "فعال‌سازی ورود خودکار برای این اکانت",
            "ورود خودکار سر ساعت بر اساس برنامه هفتگی همین اکانت.",
            self.auto_enabled_chk,
        )
        al.addWidget(self._auto_enabled_row)

        self.next_class_banner = QLabel("کلاسی برای زمان‌بندی وجود ندارد.")
        self.next_class_banner.setObjectName("AutoSummaryBanner")
        self.next_class_banner.setWordWrap(True)
        al.addWidget(self.next_class_banner)

        spins = QHBoxLayout()
        spins.setSpacing(8)
        self.pre_join_spin = QSpinBox()
        self.pre_join_spin.setObjectName("GlassSpin")
        self.pre_join_spin.setRange(0, 30)
        self.pre_join_spin.setSuffix(" دقیقه")
        self.pre_join_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pre_join_spin.setToolTip("میزان فاصله زمانی نسبت به ساعت شروع رسمی کلاس (صفر = سر ساعت)")
        self.pre_join_spin.valueChanged.connect(self._on_scheduler_pref_changed)

        self.join_offset_mode = QComboBox()
        self.join_offset_mode.setObjectName("GlassCombo")
        self.join_offset_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.join_offset_mode.setMinimumContentsLength(6)
        self.join_offset_mode.setMinimumWidth(0)
        self.join_offset_mode.addItem("زودتر از شروع", "early")
        self.join_offset_mode.addItem("دیرتر از شروع", "late")
        self.join_offset_mode.setToolTip("انتخاب ورود زودتر (قبل از شروع) یا با تأخیر (بعد از شروع)")
        self.join_offset_mode.currentIndexChanged.connect(self._on_scheduler_pref_changed)

        self.retry_secs_spin = QSpinBox()
        self.retry_secs_spin.setObjectName("GlassSpin")
        self.retry_secs_spin.setRange(10, 120)
        self.retry_secs_spin.setSuffix(" ثانیه تلاش مجدد")
        self.retry_secs_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.retry_secs_spin.valueChanged.connect(self._on_scheduler_pref_changed)

        spins.addWidget(self.pre_join_spin, 1)
        spins.addWidget(self.join_offset_mode, 1)
        spins.addWidget(self.retry_secs_spin, 1)
        al.addLayout(spins)

        self.join_timing_hint_lbl = QLabel("")
        self.join_timing_hint_lbl.setObjectName("MiniMeta")
        self.join_timing_hint_lbl.setWordWrap(True)
        al.addWidget(self.join_timing_hint_lbl)

        self.disconnect_on_end_chk = self._make_toggle(self._get_theme)
        self.disconnect_on_end_chk.toggled.connect(self._on_scheduler_pref_changed)
        al.addWidget(
            self._make_setting_row(
                "قطع اتصال خودکار در پایان کلاس",
                "پس از رسیدن به ساعت پایان، نشست کلاس قبلی همین اکانت بسته می‌شود.",
                self.disconnect_on_end_chk,
            )
        )

        self.switch_to_chat_chk = self._make_toggle(self._get_theme)
        self.switch_to_chat_chk.toggled.connect(self._on_scheduler_pref_changed)
        al.addWidget(
            self._make_setting_row(
                "انتقال خودکار به تب چت زنده",
                "وقتی این اکانت انتخاب شده باشد، پس از اتصال به تب چت زنده منتقل می‌شود.",
                self.switch_to_chat_chk,
            )
        )

        self.login_on_startup_chk = self._make_toggle(self._get_theme)
        self.login_on_startup_chk.toggled.connect(self._on_scheduler_pref_changed)
        al.addWidget(
            self._make_setting_row(
                "بروزرسانی خودکار دروس هنگام اجرا",
                "در صورت ذخیره بودن رمز، هنگام باز شدن برنامه وارد وادانا شده و لیست دروس تازه را می‌گیرد.",
                self.login_on_startup_chk,
            )
        )
        lay.addWidget(c_auto)

        c_act = self._make_card(self._get_theme, radius=14)
        ql = QVBoxLayout(c_act)
        ql.setContentsMargins(16, 12, 16, 12)
        ql.setSpacing(8)
        qt = QLabel("کنترل دستی کلاس جاری")
        qt.setObjectName("SectionTitle")
        ql.addWidget(qt)

        qrow = QHBoxLayout()
        qrow.setSpacing(8)
        self.retry_now_btn = QPushButton("بررسی و ورود همین الان")
        self.retry_now_btn.setObjectName("AccentPrimaryBtn")
        self.retry_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retry_now_btn.clicked.connect(lambda: self._retry_active_class_now(self._active_id))

        self.skip_current_btn = QPushButton("توقف موقت کلاس فعلی")
        self.skip_current_btn.setObjectName("GlassBtn")
        self.skip_current_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_current_btn.clicked.connect(lambda: self._skip_current_class(self._active_id))
        qrow.addWidget(self.retry_now_btn)
        qrow.addWidget(self.skip_current_btn)
        qrow.addStretch(1)
        ql.addLayout(qrow)
        lay.addWidget(c_act)

        c_log = self._make_card(self._get_theme, radius=14)
        lg = QVBoxLayout(c_log)
        lg.setContentsMargins(16, 12, 16, 12)
        lg.setSpacing(8)
        lgh = QHBoxLayout()
        lgt = QLabel("گزارش اتوماسیون این اکانت")
        lgt.setObjectName("SectionTitle")
        clr = QPushButton("پاک کردن")
        clr.setObjectName("GlassBtn")
        clr.setCursor(Qt.CursorShape.PointingHandCursor)
        clr.clicked.connect(self._clear_active_account_log)
        lgh.addWidget(lgt, 1)
        lgh.addWidget(clr)
        lg.addLayout(lgh)

        self.auto_log = QTextBrowser()
        self.auto_log.setObjectName("SysLog")
        self.auto_log.setFixedHeight(150)
        lg.addWidget(self.auto_log)
        lay.addWidget(c_log)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _build_all_accounts_page(self) -> QWidget:
        """Simultaneous Multi-Account Live Monitor & Control Dashboard."""
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 10, 18, 16)
        lay.setSpacing(12)

        top_card = self._make_card(self._get_theme, radius=14)
        tl = QVBoxLayout(top_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(9)

        hr = QHBoxLayout()
        hr.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(2)
        ttl = QLabel("مدیریت همزمان اکانت‌های فعال")
        ttl.setObjectName("SectionTitle")
        self._all_acc_summary_lbl = QLabel("همه اکانت‌ها به صورت مستقل به کلاس‌های خود متصل می‌شوند و پیام‌هایشان کاملاً جدا است.")
        self._all_acc_summary_lbl.setObjectName("MiniMeta")
        self._all_acc_summary_lbl.setWordWrap(True)
        col.addWidget(ttl)
        col.addWidget(self._all_acc_summary_lbl)
        hr.addLayout(col, 1)

        self._add_acc_overview_btn = QPushButton("+ اکانت جدید")
        self._add_acc_overview_btn.setObjectName("AccentPrimaryBtn")
        self._add_acc_overview_btn.setMinimumHeight(32)
        self._add_acc_overview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_acc_overview_btn.clicked.connect(self.add_account_requested.emit)
        hr.addWidget(self._add_acc_overview_btn)
        tl.addLayout(hr)

        bulk = QHBoxLayout()
        bulk.setSpacing(8)
        self._login_all_btn = QPushButton("ورود همه اکانت‌ها به وادانا")
        self._login_all_btn.setObjectName("GlassBtn")
        self._login_all_btn.setFixedHeight(30)
        self._login_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._login_all_btn.clicked.connect(self._login_all_saved_accounts)

        self._enable_all_auto_btn = QPushButton("فعال‌سازی ورود خودکار همه")
        self._enable_all_auto_btn.setObjectName("GlassBtn")
        self._enable_all_auto_btn.setFixedHeight(30)
        self._enable_all_auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._enable_all_auto_btn.clicked.connect(lambda: self._set_all_auto(True))

        self._disable_all_auto_btn = QPushButton("توقف خودکار همه")
        self._disable_all_auto_btn.setObjectName("GlassBtn")
        self._disable_all_auto_btn.setFixedHeight(30)
        self._disable_all_auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._disable_all_auto_btn.clicked.connect(lambda: self._set_all_auto(False))

        bulk.addWidget(self._login_all_btn)
        bulk.addWidget(self._enable_all_auto_btn)
        bulk.addWidget(self._disable_all_auto_btn)
        bulk.addStretch(1)
        tl.addLayout(bulk)
        lay.addWidget(top_card)

        self._all_acc_container = QWidget()
        self._all_acc_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._all_acc_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._all_acc_lay = QVBoxLayout(self._all_acc_container)
        self._all_acc_lay.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self._all_acc_lay.setContentsMargins(0, 0, 0, 0)
        self._all_acc_lay.setSpacing(10)
        lay.addWidget(self._all_acc_container)

        lay.addStretch(1)
        return self._wrap_scroll(inner)

    def _login_all_saved_accounts(self) -> None:
        for aid in self._account_order:
            st = self._accounts.get(aid)
            if st and st.student_id.strip() and st.password and (st.selected_term_url or st.unit_name.strip()):
                self._start_login_flow(aid)

    def _set_all_auto(self, enabled: bool) -> None:
        for aid in self._account_order:
            self.set_account_auto_enabled(aid, enabled)
        self.refresh_all_accounts_overview()

    def refresh_all_accounts_overview(self) -> None:
        self._overview_dirty = False
        self._overview_countdown_lbls.clear()
        self._clear_layout(self._all_acc_lay)
        t = self._get_theme()
        now = self._clock.now()

        connected_cnt = 0
        auto_cnt = 0
        for aid in self._account_order:
            st = self._accounts.get(aid)
            if not st:
                continue
            if st.auto_enabled:
                auto_cnt += 1
            if self._is_chat_active(aid):
                connected_cnt += 1

        self._all_acc_summary_lbl.setText(
            f"{to_persian_digits(len(self._account_order))} اکانت تعریف‌شده  •  "
            f"{to_persian_digits(connected_cnt)} متصل به کلاس  •  "
            f"{to_persian_digits(auto_cnt)} ورود خودکار فعال"
        )

        can_delete = len(self._account_order) > 1
        for aid in self._account_order:
            st = self._accounts.get(aid)
            if st is None:
                continue
            live = self._get_live_info(aid) if callable(self._get_live_info) else {}
            is_selected = aid == self._active_id
            is_conn = bool(live.get("is_connected"))
            is_connecting = bool(live.get("is_connecting"))
            room_title = str(live.get("room_title") or "")
            msg_count = int(live.get("messages_count") or 0)
            unread = int(live.get("unread_count") or 0)
            online = int(live.get("online_users") or 0)

            card = self._make_card(self._get_theme, radius=14)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            cl = QVBoxLayout(card)
            cl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
            cl.setContentsMargins(15, 12, 15, 12)
            cl.setSpacing(8)

            # Top row: color dot + account name + selected chip + live status + auto toggle
            r1 = QHBoxLayout()
            r1.setSpacing(8)

            dot = QLabel("●")
            dot.setStyleSheet(f"color: {st.color}; font-size: 13px; background: transparent;")
            r1.addWidget(dot)

            name_str = st.label
            if st.student_name and st.student_name not in name_str:
                name_str = f"{name_str} ({st.student_name})"
            nl = QLabel(name_str)
            nl.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {t['text']};")
            r1.addWidget(nl)

            if is_selected:
                sel_chip = QLabel("نمای فعال")
                sel_chip.setStyleSheet(
                    f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 8px; padding: 1px 7px; font-size: 10px; font-weight: 700; color: {t['accent_soft']};"
                )
                r1.addWidget(sel_chip)

            if is_conn:
                st_txt, st_bg, st_bd, st_fg = "متصل به کلاس", t["accent_bg"], t["accent_border"], t["accent_soft"]
            elif is_connecting:
                st_txt, st_bg, st_bd, st_fg = "در حال اتصال", t["warn_bg"], t["warn_border"], t["warn"]
            else:
                st_txt, st_bg, st_bd, st_fg = "قطع", t["btn_bg"], t["btn_border"], t["text_muted"]
            st_pill = QLabel(st_txt)
            st_pill.setStyleSheet(
                f"background-color: {st_bg}; border: 1px solid {st_bd}; border-radius: 9px; "
                f"padding: 2px 9px; font-size: 10px; font-weight: 700; color: {st_fg};"
            )
            r1.addWidget(st_pill)

            if unread > 0:
                ub = QLabel(f"{to_persian_digits(unread)} جدید")
                ub.setStyleSheet(
                    f"background-color: {t['danger_bg']}; border: 1px solid {t['danger_border']}; "
                    f"border-radius: 9px; padding: 1px 7px; font-size: 10px; font-weight: 700; color: {t['danger_soft']};"
                )
                r1.addWidget(ub)

            r1.addStretch(1)

            auto_lbl = QLabel("خودکار:")
            auto_lbl.setObjectName("MiniMeta")
            auto_tog = self._make_toggle(self._get_theme)
            auto_tog.setChecked(st.auto_enabled)
            auto_tog.toggled.connect(lambda checked, x=aid: self.set_account_auto_enabled(x, checked))
            r1.addWidget(auto_lbl)
            r1.addWidget(auto_tog)
            cl.addLayout(r1)

            # Row 2: Account metadata & live schedule countdown
            meta_parts: List[str] = []
            if st.unit_name:
                meta_parts.append(st.unit_name)
            if st.student_id:
                meta_parts.append(f"ش.د: {st.student_id}")
            vad_logged = bool(st.vadana_client and st.vadana_client.logged_in)
            meta_parts.append(
                f"وادانا: {'متصل' if vad_logged else 'کش‌شده' if st.courses else 'وارد نشده'} ({to_persian_digits(len(st.courses))} درس)"
            )
            if is_conn and room_title:
                meta_parts.append(f"اتاق: {room_title}")
            if is_conn or msg_count > 0:
                meta_parts.append(f"{to_persian_digits(msg_count)} پیام • {to_persian_digits(online)} کاربر")
            meta_lbl = QLabel("  •  ".join(meta_parts))
            meta_lbl.setObjectName("MiniMeta")
            meta_lbl.setWordWrap(True)
            cl.addWidget(meta_lbl)

            sched_lbl = QLabel(self._format_account_schedule_line(st, now))
            sched_lbl.setStyleSheet(
                f"background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; "
                f"border-radius: 8px; padding: 6px 10px; font-size: 11.5px; color: {t['text']};"
            )
            sched_lbl.setWordWrap(True)
            self._overview_countdown_lbls[aid] = sched_lbl
            cl.addWidget(sched_lbl)

            # Row 3: Quick action buttons
            acts = QHBoxLayout()
            acts.setSpacing(6)

            chat_btn = QPushButton("مشاهده چت")
            chat_btn.setObjectName("GlassBtn")
            chat_btn.setFixedHeight(27)
            chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            chat_btn.clicked.connect(lambda _=False, x=aid: self.select_account_requested.emit(x, True))
            acts.addWidget(chat_btn)

            setup_btn = QPushButton("دروس و تنظیمات")
            setup_btn.setObjectName("GlassBtn")
            setup_btn.setFixedHeight(27)
            setup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            setup_btn.clicked.connect(lambda _=False, x=aid: (self.select_account_requested.emit(x, False), self._switch_sub(0)))
            acts.addWidget(setup_btn)

            if is_conn or is_connecting:
                cbtn = QPushButton("قطع اتصال")
                cbtn.setObjectName("GlassBtn")
                cbtn.setFixedHeight(27)
                cbtn.setCursor(Qt.CursorShape.PointingHandCursor)
                cbtn.clicked.connect(lambda _=False, x=aid: self.disconnect_account_requested.emit(x))
            else:
                cbtn = QPushButton("اتصال / بررسی کلاس")
                cbtn.setObjectName("GlassBtn")
                cbtn.setFixedHeight(27)
                cbtn.setCursor(Qt.CursorShape.PointingHandCursor)
                cbtn.clicked.connect(lambda _=False, x=aid: self._quick_join_or_connect(x))
            acts.addWidget(cbtn)

            acts.addStretch(1)

            ren_btn = QPushButton("تغییر نام")
            ren_btn.setObjectName("GlassBtn")
            ren_btn.setFixedHeight(27)
            ren_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ren_btn.clicked.connect(lambda _=False, x=aid: self.rename_account_requested.emit(x))
            acts.addWidget(ren_btn)

            del_btn = QPushButton("حذف")
            del_btn.setObjectName("GlassBtn")
            del_btn.setFixedHeight(27)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['danger_bg']}; border: 1px solid {t['danger_border']}; "
                f"border-radius: 8px; padding: 0 10px; font-size: 11px; font-weight: 700; color: {t['danger_soft']}; }}"
            )
            del_btn.clicked.connect(lambda _=False, x=aid: self.delete_account_requested.emit(x))
            acts.addWidget(del_btn)

            cl.addLayout(acts)
            self._all_acc_lay.addWidget(card)

    def _quick_join_or_connect(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        now = self._clock.now()
        active_occs, _ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        if active_occs:
            self._retry_active_class_now(account_id)
        else:
            self.connect_account_requested.emit(account_id)

    def _format_account_schedule_line(self, st: AccountAutoState, now: datetime) -> str:
        active_occs, next_occ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        if active_occs:
            cur = active_occs[0]
            rem = max(0.0, (cur.end_dt - now).total_seconds())
            occ_key = f"{cur.course.course_id}|{cur.start_dt.isoformat()}"
            skip_note = " (موقتاً متوقف)" if occ_key in st.skipped_occ_keys else ""
            return f"● کلاس فعال الان: «{cur.course.title}» ({cur.slot.display_fa}){skip_note}  •  باقی‌مانده: {format_countdown(rem)}"
        if next_occ:
            rem = max(0.0, (next_occ.start_dt - now).total_seconds())
            return f"کلاس بعدی: «{next_occ.course.title}» ({next_occ.slot.display_fa})  •  تا شروع: {format_countdown(rem)}"
        if st.courses:
            return "کلاس زمان‌بندی‌شده‌ای در برنامه هفتگی این اکانت ثبت نشده است."
        return "هنوز درسی برای این اکانت بارگذاری نشده است (از «دروس و تنظیمات» وارد وادانا شوید)."

    # ------------------------------------------------------------------ Sub-nav & Theme
    def _switch_sub(self, idx: int) -> None:
        self._sub_pages.setCurrentIndex(idx)
        for i, b in enumerate(self._sub_btns):
            b.setChecked(i == idx)
        if idx == 1:
            self.weekly_widget.set_data(self._cur().courses, self._clock.now(), self._cur().last_active_ids)
        elif idx == 3:
            self.refresh_all_accounts_overview()

    def _sync_account_badge_header(self) -> None:
        st = self._cur()
        t = self._get_theme()
        self._active_acc_pill.setText(f"● {st.label}")
        self._active_acc_pill.setStyleSheet(
            f"background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; "
            f"border-radius: 11px; padding: 0 10px; font-size: 10.5px; font-weight: 700; color: {st.color};"
        )

    def apply_theme(self) -> None:
        t = self._get_theme()
        self.sync_clock_btn.setIcon(self._make_icon("refresh", t["text_sec"], 15))
        self.refresh_vadamap_btn.setIcon(self._make_icon("refresh", t["text_sec"], 15))
        self.refresh_courses_btn.setIcon(self._make_icon("refresh", t["text_sec"], 14))
        self.show_pw_btn.setIcon(self._make_icon("eye", t["text_sec"], 15))

        self.clock_lbl.setStyleSheet(
            f"font-family: 'Cascadia Code', 'Segoe UI', monospace; font-size: 20px; "
            f"font-weight: 700; color: {t['accent_soft']}; letter-spacing: 1px;"
        )
        primary_qss = (
            f"QPushButton#AccentPrimaryBtn {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
            f"stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']}); "
            f"border: 1px solid {t['nav_active_border']}; border-radius: 10px; "
            f"color: {t['nav_active_fg']}; font-size: 12.5px; font-weight: 700; padding: 5px 16px; }}"
            f"QPushButton#AccentPrimaryBtn:disabled {{ opacity: 0.55; }}"
        )
        self.login_btn.setStyleSheet(primary_qss)
        self.retry_now_btn.setStyleSheet(primary_qss)
        if hasattr(self, "_add_acc_overview_btn"):
            self._add_acc_overview_btn.setStyleSheet(primary_qss)
        self.next_class_banner.setStyleSheet(
            f"background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; "
            f"border-radius: 10px; padding: 9px 12px; font-size: 12px; color: {t['text']};"
        )
        for lbl in self.findChildren(QLabel, "DirectBadge"):
            lbl.setStyleSheet(
                f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                f"border-radius: 10px; padding: 2px 10px; font-size: 10.5px; font-weight: 700; color: {t['accent_soft']};"
            )
        self._sync_account_badge_header()
        self._update_status_badge()
        self._update_auto_hero_card()
        self._rebuild_courses_ui()
        self._rebuild_day_cards_ui()
        self.weekly_widget.set_data(self._cur().courses, self._clock.now(), self._cur().last_active_ids)
        if self._sub_pages.currentIndex() == 3:
            self.refresh_all_accounts_overview()

    # ------------------------------------------------------------------ Form <-> Active Account Sync
    def _flush_ui_to_active_account(self) -> None:
        st = self._cur()
        st.unit_name = self.unit_edit.text().strip()
        st.student_id = self.student_id_edit.text().strip()
        st.password = self.password_edit.text()
        st.remember_password = self.remember_pw_chk.isChecked()
        st.auto_enabled = self.auto_enabled_chk.isChecked()
        st.pre_join_mins = self._join_offset_minutes()
        st.retry_secs = self.retry_secs_spin.value()
        st.disconnect_on_end = self.disconnect_on_end_chk.isChecked()
        st.switch_to_chat = self.switch_to_chat_chk.isChecked()
        st.login_on_startup = self.login_on_startup_chk.isChecked()

    def _load_active_account_to_ui(self) -> None:
        st = self._cur()
        self._syncing = True
        try:
            self.unit_edit.setText(st.unit_name)
            self.student_id_edit.setText(st.student_id)
            self.password_edit.setText(st.password)
            self.remember_pw_chk.setChecked(st.remember_password)
            self.auto_enabled_chk.setChecked(st.auto_enabled)
            if hasattr(self, "quick_auto_chk"):
                self.quick_auto_chk.setChecked(st.auto_enabled)
            self.pre_join_spin.setValue(min(30, abs(st.pre_join_mins)))
            mode_idx = self.join_offset_mode.findData("late" if st.pre_join_mins < 0 else "early")
            if mode_idx >= 0:
                self.join_offset_mode.setCurrentIndex(mode_idx)
            self.retry_secs_spin.setValue(st.retry_secs)
            self.disconnect_on_end_chk.setChecked(st.disconnect_on_end)
            self.switch_to_chat_chk.setChecked(st.switch_to_chat)
            self.login_on_startup_chk.setChecked(st.login_on_startup)
            self.logout_btn.setVisible(bool(st.vadana_client and st.vadana_client.logged_in))
            self.login_btn.setEnabled(not (st.login_worker is not None and st.login_worker.isRunning()))
            self.search_unit_btn.setEnabled(not (st.search_worker is not None and st.search_worker.isRunning()))
            self.refresh_vadamap_btn.setEnabled(self.search_unit_btn.isEnabled())
            self.refresh_courses_btn.setEnabled(not (st.refresh_worker is not None and st.refresh_worker.isRunning()))
            self.login_status_lbl.setText(st.login_status_text)

            # Unit/term picker
            self.unit_combo.clear()
            self.term_combo.clear()
            if st.unit_matches:
                for m in st.unit_matches:
                    self.unit_combo.addItem(f"{m['unit_name']} ({m['province_name']})", m["unit_id"])
                pick_idx = 0
                if st.selected_unit_id:
                    found = self.unit_combo.findData(st.selected_unit_id)
                    if found >= 0:
                        pick_idx = found
                self.unit_combo.setCurrentIndex(pick_idx)
                self.picker_row_widget.setVisible(True)
                self._populate_terms_for_index(st, pick_idx)
            else:
                self.picker_row_widget.setVisible(False)

            # Account-specific automation log
            self.auto_log.clear()
            if st.log_entries:
                self.auto_log.setHtml("<br>".join(st.log_entries))
                sb = self.auto_log.verticalScrollBar()
                sb.setValue(sb.maximum())
        finally:
            self._syncing = False
        self._sync_account_badge_header()
        self._update_join_timing_hint()
        self._update_auto_hero_card()

    def _update_join_timing_hint(self) -> None:
        if not hasattr(self, "join_timing_hint_lbl"):
            return
        mins = self._join_offset_minutes()
        retry = self.retry_secs_spin.value()
        if mins > 0:
            desc = f"ورود خودکار {to_persian_digits(mins)} دقیقه قبل از ساعت شروع کلاس آغاز می‌شود"
        elif mins < 0:
            desc = f"ورود خودکار {to_persian_digits(abs(mins))} دقیقه بعد از ساعت شروع کلاس آغاز می‌شود"
        else:
            desc = "ورود خودکار دقیقاً سر ساعت شروع کلاس آغاز می‌شود"
        self.join_timing_hint_lbl.setText(
            f"📌 {desc} و اگر کلاس هنوز باز نشده باشد هر {to_persian_digits(retry)} ثانیه دوباره بررسی می‌کند."
        )

    def _run_direct_vpn_probe(self) -> None:
        if self._probe_worker is not None and self._probe_worker.isRunning():
            return
        self.vpn_probe_btn.setEnabled(False)
        self.vpn_probe_btn.setText("در حال تست...")
        self._probe_worker = DirectProbeWorker(self._get_iface())
        self._probe_worker.probed.connect(self._on_direct_vpn_probed)
        self._probe_worker.finished.connect(self._cleanup_probe_worker)
        self._probe_worker.start()

    def _on_direct_vpn_probed(self, ok: bool, detail: str) -> None:
        if ok:
            self._log_for(self._active_id, "info", f"✓ تست بایپس VPN موفق: {detail}")
            self.auto_live_banner.setText(f"✓ اتصال مستقیم بدون VPN برقرار است: {detail}")
        else:
            self._log_for(self._active_id, "error", f"✗ تست اتصال مستقیم ناموفق: {detail}")
            self.auto_live_banner.setText(
                f"⚠ اتصال مستقیم به دانشگاه برقرار نشد ({detail}). "
                "اگر VPN دارید از تب «اتصال و تایمر» کارت شبکه فیزیکی (Wi-Fi/Ethernet) را بررسی کنید."
            )
            self.notify_requested.emit(
                "خطای اتصال مستقیم دانشگاه",
                f"اتصال مستقیم با سرور دانشگاه برقرار نشد: {detail[:120]}",
            )

    def _cleanup_probe_worker(self) -> None:
        self.vpn_probe_btn.setEnabled(True)
        self.vpn_probe_btn.setText("تست اتصال بدون VPN")
        if self._probe_worker is not None:
            self._probe_worker.deleteLater()
            self._probe_worker = None

    def _emit_live_auto_status(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        retry_rem = max(0, int(round(st.next_join_retry_mono - time.monotonic()))) if st.next_join_retry_mono > 0 else 0
        payload = {
            "account_id": account_id,
            "label": st.label,
            "enabled": st.auto_enabled,
            "phase": st.auto_phase,
            "text": st.auto_status_text,
            "error": st.auto_last_error,
            "attempts": st.auto_attempt_count,
            "retry_secs": retry_rem,
            "course_title": st.active_auto_title,
        }
        self.auto_live_status_changed.emit(account_id, payload)

    def notify_connection_failed(self, account_id: str, reason: str) -> None:
        """Called by main window when an auto-joined Adobe Connect room fails to connect."""
        st = self._accounts.get(account_id)
        if st is None or not st.auto_enabled:
            return
        if not st.active_auto_occ_key:
            return
        title = st.active_auto_title or "کلاس"
        # Release active_auto_occ_key so scheduler will fetch a fresh Vadana session URL on next retry!
        st.active_auto_occ_key = ""
        st.auto_phase = "failed"
        st.auto_last_error = reason.strip() or "اتصال به اتاق ادوبی کانکت برقرار نشد"
        st.auto_status_text = f"اتصال به «{title}» ناموفق بود: {st.auto_last_error}"
        st.next_join_retry_mono = time.monotonic() + float(st.retry_secs)
        self._log_for(account_id, "error", f"✗ {st.auto_status_text} — دریافت مجدد لینک تا {st.retry_secs} ثانیه دیگر.")
        fail_key = f"wsfail|{title}|{st.auto_last_error[:40]}"
        if st.auto_notified_fail_key != fail_key:
            st.auto_notified_fail_key = fail_key
            self.notify_requested.emit(
                f"خطای ورود خودکار ({st.label})",
                f"اتصال به «{title}» ناموفق بود: {st.auto_last_error[:130]}",
            )
        self._update_status_badge()
        self._update_auto_hero_card()
        self._emit_live_auto_status(account_id)

    def _on_form_field_changed(self, *_: Any) -> None:
        if self._syncing:
            return
        sender = self.sender()
        self._flush_ui_to_active_account()
        self._emit_dirty()
        if sender is self.remember_pw_chk:
            on = self.remember_pw_chk.isChecked()
            self.toast_requested.emit(
                "ذخیره امن رمز عبور وادانا فعال شد" if on else "ذخیره رمز عبور وادانا غیرفعال شد",
                "success" if on else "info",
            )

    def _on_scheduler_pref_changed(self, *_: Any) -> None:
        if self._syncing:
            return
        sender = self.sender()
        self._flush_ui_to_active_account()
        self._update_join_timing_hint()
        self._emit_dirty()
        self._tick_all_accounts(force_ui=True)
        if sender is self.disconnect_on_end_chk:
            on = self.disconnect_on_end_chk.isChecked()
            self.toast_requested.emit(
                "قطع اتصال خودکار در پایان کلاس فعال شد" if on else "قطع اتصال خودکار در پایان کلاس غیرفعال شد",
                "success" if on else "info",
            )
        elif sender is self.switch_to_chat_chk:
            on = self.switch_to_chat_chk.isChecked()
            self.toast_requested.emit(
                "انتقال خودکار به تب چت زنده فعال شد" if on else "انتقال خودکار به تب چت زنده غیرفعال شد",
                "success" if on else "info",
            )
        elif sender is self.login_on_startup_chk:
            on = self.login_on_startup_chk.isChecked()
            self.toast_requested.emit(
                "بروزرسانی خودکار دروس هنگام اجرا فعال شد" if on else "بروزرسانی خودکار دروس هنگام اجرا غیرفعال شد",
                "success" if on else "info",
            )
        elif sender is self.join_offset_mode:
            mode_txt = "زودتر از شروع" if self.join_offset_mode.currentData() == "early" else "دیرتر از شروع"
            self.toast_requested.emit(f"زمان ورود روی «{mode_txt}» ذخیره شد", "success")

    def _join_offset_minutes(self) -> int:
        val = self.pre_join_spin.value()
        if val == 0:
            return 0
        return -val if self.join_offset_mode.currentData() == "late" else val

    def should_switch_to_chat(self, account_id: Optional[str] = None) -> bool:
        return self.get_account_state(account_id).switch_to_chat

    def current_iran_now(self) -> datetime:
        return self._clock.now()

    def get_quiz_credentials_context(self, account_id: Optional[str] = None) -> Dict[str, Any]:
        aid = account_id if (account_id and account_id in self._accounts) else self._active_id
        if aid == self._active_id:
            self._flush_ui_to_active_account()
        st = self._accounts[aid]
        return {
            "account_id": st.account_id,
            "account_label": st.label,
            "vadana_client": st.vadana_client,
            "courses": list(st.courses),
            "term_url": st.selected_term_url,
            "student_id": st.student_id.strip(),
            "password": st.password,
            "on_vadana_updated": lambda client, refreshed, x=st.account_id: self._on_external_vadana_update(x, client, refreshed),
        }

    def _on_external_vadana_update(self, account_id: str, client: VadanaClient, refreshed_courses: List[CourseInfo]) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        if client is not None:
            st.vadana_client = client
            if account_id == self._active_id:
                self.logout_btn.setVisible(bool(client.logged_in))
        if refreshed_courses:
            st.courses = list(refreshed_courses)
            if account_id == self._active_id:
                self._rebuild_courses_ui()
                self._rebuild_day_cards_ui()
            self._emit_dirty()
        self.account_state_changed.emit(account_id)

    def notify_manual_disconnect(self, account_id: Optional[str] = None) -> None:
        """Called when the user disconnects an account manually while in an auto-joined class."""
        st = self.get_account_state(account_id)
        if st.active_auto_occ_key:
            st.skipped_occ_keys.add(st.active_auto_occ_key)
            self._log_for(st.account_id, "warn", f"کلاس «{st.active_auto_title}» توسط کاربر قطع شد؛ تا شروع کلاس بعدی مجدداً وارد نمی‌شود.")
            st.active_auto_occ_key = ""
            st.active_auto_title = ""
            st.active_auto_end_dt = None
            self._update_status_badge()
            self.account_state_changed.emit(st.account_id)

    def _emit_dirty(self) -> None:
        if not self._syncing:
            self.settings_dirty.emit()

    def _log_for(self, account_id: str, level: str, text: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        now = self._clock.now()
        ts = now.strftime("%H:%M:%S")
        t = self._get_theme()
        col = {"error": "#F87171", "warn": t["warn"], "info": t["log_info"]}.get(level, t["text_sec"])
        line = f'<span style="color:#64748B">[{ts}]</span> <span style="color:{col}">{html.escape(text)}</span>'
        st.log_entries.append(line)
        if len(st.log_entries) > MAX_ACCOUNT_LOG_LINES:
            st.log_entries = st.log_entries[-MAX_ACCOUNT_LOG_LINES:]
        if account_id == self._active_id:
            self.auto_log.append(line)

    def _clear_active_account_log(self) -> None:
        self._cur().log_entries.clear()
        self.auto_log.clear()

    # ------------------------------------------------------------------ Iran Clock Sync
    def sync_iran_clock(self) -> None:
        if self._clock_worker is not None and self._clock_worker.isRunning():
            return
        self.sync_clock_btn.setEnabled(False)
        self.sync_src_lbl.setText("در حال دریافت ساعت دقیق ایران...")
        extra_url = self._cur().selected_term_url
        if not extra_url:
            for st in self._accounts.values():
                if st.selected_term_url:
                    extra_url = st.selected_term_url
                    break
        self._clock_worker = ClockSyncWorker(self._get_iface(), extra_url=extra_url)
        self._clock_worker.synced.connect(self._on_clock_synced)
        self._clock_worker.finished.connect(self._cleanup_clock_worker)
        self._clock_worker.start()

    def _on_clock_synced(self, iran_dt: datetime, source: str, ok: bool) -> None:
        self._clock.update(iran_dt, source, ok)
        if ok:
            self.sync_src_lbl.setText(f"● همگام با {source}  •  {format_jalali_numeric(iran_dt)}")
            self._log_for(self._active_id, "info", f"ساعت و تاریخ ایران همگام شد: {format_jalali_full(iran_dt)} {iran_dt.strftime('%H:%M:%S')} ({source})")
        else:
            self.sync_src_lbl.setText(f"⚠ {source} (اینترنت مستقیم در دسترس نبود)")
            self._log_for(self._active_id, "warn", "همگام‌سازی ساعت از اینترنت انجام نشد؛ موقتاً از ساعت سیستم استفاده می‌شود.")
        self._update_clock_display()
        self._tick_all_accounts(force_ui=True)

    def _cleanup_clock_worker(self) -> None:
        self.sync_clock_btn.setEnabled(True)
        if self._clock_worker is not None:
            self._clock_worker.deleteLater()
            self._clock_worker = None

    def _update_clock_display(self) -> None:
        now = self._clock.now()
        self.jalali_lbl.setText(format_jalali_full(now))
        self.clock_lbl.setText(now.strftime("%H:%M:%S"))
        if hasattr(self, "_min_clock_pill"):
            self._min_clock_pill.setText(f"{format_jalali_numeric(now)}  •  {now.strftime('%H:%M')}")

    def set_ui_style(self, style: str) -> None:
        """Compact 1-row top chrome in Minimalism mode; full classic stacked cards in Modern mode."""
        is_min = str(style).strip().lower() == "minimal"
        if hasattr(self, "_clk_card"):
            self._clk_card.setVisible(not is_min)
        if hasattr(self, "_min_clock_pill"):
            self._min_clock_pill.setVisible(is_min)
        if hasattr(self, "_auto_enabled_row"):
            self._auto_enabled_row.setVisible(not is_min)
        if hasattr(self, "_active_acc_pill"):
            self._active_acc_pill.setVisible(not is_min)

    # ------------------------------------------------------------------ Vadamap Search (Per-Account)
    def _set_login_status(self, account_id: str, text: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        st.login_status_text = text
        if account_id == self._active_id:
            self.login_status_lbl.setText(text)

    def _search_vadamap(self, account_id: str, force_refresh: bool = False) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        if account_id == self._active_id:
            self._flush_ui_to_active_account()
        query = st.unit_name.strip()
        if not query:
            self._set_login_status(account_id, "⚠ لطفاً نام واحد دانشگاهی (مثلاً: واحد تهران مرکز) را وارد کنید.")
            if account_id == self._active_id:
                self.unit_edit.setFocus()
            return
        if st.search_worker is not None and st.search_worker.isRunning():
            return
        if account_id == self._active_id:
            self.search_unit_btn.setEnabled(False)
            self.refresh_vadamap_btn.setEnabled(False)
        self._set_login_status(account_id, "در حال جستجو در وادامپ (مستقیم بدون VPN)...")
        w = VadamapSearchWorker(account_id, query, self._get_iface(), self._cache_path, force_refresh=force_refresh)
        st.search_worker = w
        w.results_ready.connect(self._on_vadamap_results)
        w.failed.connect(self._on_vadamap_error)
        w.finished.connect(lambda aid=account_id, wrk=w: self._cleanup_account_worker(aid, "search", wrk))
        w.start()

    def _on_vadamap_results(self, account_id: str, query: str, matches: List[Dict[str, Any]], adapter_label: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        st.unit_matches = matches
        if not matches:
            if account_id == self._active_id:
                self.picker_row_widget.setVisible(False)
            self._set_login_status(account_id, f"⚠ واحدی با نام «{query}» در وادامپ پیدا نشد.")
            self._log_for(account_id, "warn", f"جستجوی وادامپ برای «{query}» نتیجه‌ای نداشت.")
            if st.pending_auto_login:
                st.pending_auto_login = False
                if account_id == self._active_id:
                    self.login_btn.setEnabled(True)
            return

        pick_idx = 0
        if st.selected_unit_id:
            for i, m in enumerate(matches):
                if str(m.get("unit_id") or "") == st.selected_unit_id:
                    pick_idx = i
                    break

        chosen = matches[pick_idx]
        st.selected_unit_id = str(chosen["unit_id"])
        terms = list(chosen.get("terms") or [])
        preferred = VadamapClient.pick_term(terms, prefer_text="نیمسال اول")
        if preferred:
            st.selected_term_url = str(preferred.get("url") or "")
            st.selected_term_title = str(preferred.get("title") or "")

        if account_id == self._active_id:
            self._syncing = True
            try:
                self.unit_combo.clear()
                for m in matches:
                    self.unit_combo.addItem(f"{m['unit_name']} ({m['province_name']})", m["unit_id"])
                self.unit_combo.setCurrentIndex(pick_idx)
            finally:
                self._syncing = False
            self.picker_row_widget.setVisible(True)
            self._populate_terms_for_index(st, pick_idx)

        self._set_login_status(
            account_id,
            f"✓ یافت شد: {chosen['unit_name']} ({len(matches)} نتیجه)  •  ترم: {st.selected_term_title}  •  {adapter_label}",
        )
        self._log_for(account_id, "info", f"وادامپ: «{chosen['unit_name']}» ← {st.selected_term_title} ({st.selected_term_url})")
        self._emit_dirty()

        if st.pending_auto_login:
            st.pending_auto_login = False
            self._do_vadana_login(account_id)

    def _on_vadamap_error(self, account_id: str, msg: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        st.pending_auto_login = False
        if account_id == self._active_id:
            self.login_btn.setEnabled(True)
        self._set_login_status(account_id, f"خطا در اتصال به وادامپ: {msg}")
        self._log_for(account_id, "error", f"خطای وادامپ: {msg}")

    def _populate_terms_for_index(self, st: AccountAutoState, unit_idx: int) -> None:
        if not (0 <= unit_idx < len(st.unit_matches)):
            return
        unit = st.unit_matches[unit_idx]
        st.selected_unit_id = str(unit["unit_id"])
        terms = list(unit.get("terms") or [])
        preferred = VadamapClient.pick_term(terms, prefer_text="نیمسال اول")

        self._syncing = True
        try:
            self.term_combo.clear()
            pick_t = 0
            for i, term in enumerate(terms):
                title = str(term.get("title") or term.get("url") or "")
                suffix = " (فعال)" if term.get("active") is True else ""
                self.term_combo.addItem(f"{title}{suffix}", term)
                if st.selected_term_url and term.get("url") == st.selected_term_url:
                    pick_t = i
                elif not st.selected_term_url and preferred and term.get("url") == preferred.get("url"):
                    pick_t = i
            self.term_combo.setCurrentIndex(pick_t)
            cur = self.term_combo.currentData()
            if isinstance(cur, dict):
                st.selected_term_url = str(cur.get("url") or "")
                st.selected_term_title = str(cur.get("title") or "")
        finally:
            self._syncing = False

    def _on_unit_combo_changed(self, idx: int) -> None:
        if self._syncing or idx < 0:
            return
        st = self._cur()
        st.selected_term_url = ""
        self._populate_terms_for_index(st, idx)
        self._emit_dirty()

    def _on_term_combo_changed(self, idx: int) -> None:
        if self._syncing or idx < 0:
            return
        cur = self.term_combo.currentData()
        if isinstance(cur, dict):
            st = self._cur()
            st.selected_term_url = str(cur.get("url") or "")
            st.selected_term_title = str(cur.get("title") or "")
            self._emit_dirty()

    # ------------------------------------------------------------------ Vadana Login & Courses (Per-Account)
    def _maybe_startup_logins(self) -> None:
        for aid in list(self._account_order):
            st = self._accounts.get(aid)
            if (
                st
                and st.login_on_startup
                and st.student_id.strip()
                and st.password
                and (st.selected_term_url or st.unit_name.strip())
            ):
                self._log_for(aid, "info", "در حال بروزرسانی خودکار لیست دروس هنگام اجرای برنامه...")
                self._start_login_flow(aid)

    def _start_login_flow(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        if account_id == self._active_id:
            self._flush_ui_to_active_account()
        if (st.login_worker and st.login_worker.isRunning()) or (
            st.search_worker and st.search_worker.isRunning()
        ):
            return
        sid = st.student_id.strip()
        pw = st.password
        unit_q = st.unit_name.strip()
        if not unit_q and not st.selected_term_url:
            self._set_login_status(account_id, "⚠ لطفاً نام واحد دانشگاهی را وارد کنید.")
            if account_id == self._active_id:
                self.unit_edit.setFocus()
            return
        if not sid or not pw:
            self._set_login_status(account_id, "⚠ لطفاً شماره دانشجویی و رمز عبور را وارد کنید.")
            if account_id == self._active_id:
                (self.student_id_edit if not sid else self.password_edit).setFocus()
            return

        cur_unit_name = ""
        if account_id == self._active_id:
            idx = self.unit_combo.currentIndex()
            if 0 <= idx < len(st.unit_matches):
                cur_unit_name = str(st.unit_matches[idx].get("unit_name") or "")

        need_search = (
            not st.selected_term_url
            or (unit_q and cur_unit_name and unit_q not in cur_unit_name and cur_unit_name not in unit_q)
        )
        if need_search:
            if account_id == self._active_id:
                self.login_btn.setEnabled(False)
            st.pending_auto_login = True
            self._search_vadamap(account_id, force_refresh=False)
            return

        self._do_vadana_login(account_id)

    def _do_vadana_login(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        sid = st.student_id.strip()
        pw = st.password
        term_url = st.selected_term_url
        if not term_url:
            if account_id == self._active_id:
                self.login_btn.setEnabled(True)
            self._set_login_status(account_id, "⚠ آدرس ترم وادانا مشخص نیست.")
            return
        if account_id == self._active_id:
            self.login_btn.setEnabled(False)
        self._set_login_status(account_id, f"در حال ورود به وادانا ({st.selected_term_title or term_url})...")
        self._log_for(account_id, "info", f"در حال ورود به {term_url} با شماره دانشجویی {sid}...")
        w = VadanaLoginWorker(account_id, term_url, sid, pw, self._get_iface())
        st.login_worker = w
        w.succeeded.connect(self._on_login_succeeded)
        w.failed.connect(self._on_login_failed)
        w.finished.connect(lambda aid=account_id, wrk=w: self._cleanup_account_worker(aid, "login", wrk))
        w.start()

    def _on_login_succeeded(
        self,
        account_id: str,
        student_name: str,
        courses: List[CourseInfo],
        client: VadanaClient,
        adapter_label: str,
    ) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        st.vadana_client = client
        st.student_name = student_name
        st.courses = list(courses)
        greet = f"خوش اومدی {student_name}!" if student_name else "ورود موفق"
        hint = " — برای ورود خودکار سر وقت، کلید «ورود خودکار» در بالای صفحه را روشن کنید." if (courses and not st.auto_enabled) else ""
        self._set_login_status(account_id, f"✓ {greet}  •  {len(courses)} درس بارگذاری شد  •  {adapter_label}{hint}")
        self._log_for(account_id, "info", f"{greet} — {len(courses)} درس و برنامه کلاسی دریافت شد ({adapter_label}).")
        if account_id == self._active_id:
            self.logout_btn.setVisible(True)
            self._rebuild_courses_ui()
            self._rebuild_day_cards_ui()
        self._overview_dirty = True
        self._tick_all_accounts(force_ui=True)
        self._emit_dirty()
        self.account_state_changed.emit(account_id)

    def _on_login_failed(self, account_id: str, msg: str) -> None:
        self._set_login_status(account_id, f"خطای ورود: {msg}")
        self._log_for(account_id, "error", f"ورود به وادانا ناموفق بود: {msg}")

    def _refresh_courses(self, account_id: Optional[str] = None) -> None:
        aid = account_id if (account_id and account_id in self._accounts) else self._active_id
        st = self._accounts.get(aid)
        if st is None or (st.refresh_worker and st.refresh_worker.isRunning()):
            return
        if aid == self._active_id:
            self._flush_ui_to_active_account()
            self.refresh_courses_btn.setEnabled(False)
        self._log_for(aid, "info", "در حال بروزرسانی لیست دروس و برنامه هفتگی...")
        w = VadanaRefreshCoursesWorker(
            aid,
            st.vadana_client,
            st.selected_term_url,
            st.student_id.strip(),
            st.password,
            self._get_iface(),
        )
        st.refresh_worker = w
        w.succeeded.connect(self._on_refresh_succeeded)
        w.failed.connect(self._on_refresh_failed)
        w.finished.connect(lambda x=aid, wrk=w: self._cleanup_account_worker(x, "refresh", wrk))
        w.start()

    def _on_refresh_succeeded(self, account_id: str, student_name: str, courses: List[CourseInfo], client: VadanaClient) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        st.vadana_client = client
        if student_name:
            st.student_name = student_name
        st.courses = list(courses)
        self._log_for(account_id, "info", f"لیست دروس بروزرسانی شد ({len(courses)} درس).")
        if account_id == self._active_id:
            self.logout_btn.setVisible(True)
            self._rebuild_courses_ui()
            self._rebuild_day_cards_ui()
        self._overview_dirty = True
        self._tick_all_accounts(force_ui=True)
        self._emit_dirty()
        self.account_state_changed.emit(account_id)

    def _on_refresh_failed(self, account_id: str, msg: str) -> None:
        self._log_for(account_id, "error", f"خطا در بروزرسانی دروس: {msg}")

    def _logout_account(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        st.vadana_client = None
        st.courses.clear()
        st.student_name = ""
        st.active_auto_occ_key = ""
        st.active_auto_title = ""
        st.active_auto_end_dt = None
        st.auto_enabled = False
        self._set_login_status(account_id, "از حساب وادانا خارج شدید.")
        self._log_for(account_id, "info", "نشست کاربری وادانا بسته شد.")
        if account_id == self._active_id:
            self.logout_btn.setVisible(False)
            self._syncing = True
            try:
                self.auto_enabled_chk.setChecked(False)
            finally:
                self._syncing = False
            self._rebuild_courses_ui()
            self._rebuild_day_cards_ui()
        self._overview_dirty = True
        self._tick_all_accounts(force_ui=True)
        self._emit_dirty()
        self.account_state_changed.emit(account_id)

    def _cleanup_account_worker(self, account_id: str, kind: str, worker: QThread) -> None:
        st = self._accounts.get(account_id)
        if st is not None:
            attr = f"{kind}_worker"
            if getattr(st, attr, None) is worker:
                setattr(st, attr, None)
            if account_id == self._active_id:
                if kind == "search":
                    self.search_unit_btn.setEnabled(True)
                    self.refresh_vadamap_btn.setEnabled(True)
                elif kind == "login":
                    self.login_btn.setEnabled(True)
                elif kind == "refresh":
                    self.refresh_courses_btn.setEnabled(True)
        worker.deleteLater()

    # ------------------------------------------------------------------ Courses & Day Cards UI (Active Account)
    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_child_layout(item.layout())

    def _clear_child_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_child_layout(item.layout())

    def _rebuild_courses_ui(self) -> None:
        self._clear_layout(self.courses_list_lay)
        st = self._cur()
        t = self._get_theme()
        now = self._clock.now()
        active_occs, next_occ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        active_ids = {o.course.course_id for o in active_occs}
        next_id = next_occ.course.course_id if next_occ else None

        meta = f"{to_persian_digits(len(st.courses))} درس"
        if st.student_name:
            meta = f"{st.student_name}  •  {meta}"
        self.courses_meta_lbl.setText(meta)

        if not st.courses:
            empty = QLabel(
                f"هنوز درسی برای «{st.label}» بارگذاری نشده است.\n"
                "نام واحد، شماره دانشجویی و رمز عبور را وارد کرده و روی «ورود و دریافت دروس» بزنید."
            )
            empty.setObjectName("MiniMeta")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setContentsMargins(8, 22, 8, 22)
            self.courses_list_lay.addWidget(empty)
            return

        display_courses = sorted(
            st.courses,
            key=lambda c: (0 if c.course_id in active_ids else (1 if c.course_id == next_id else 2)),
        )
        aid = st.account_id
        for c in display_courses:
            is_live = c.course_id in active_ids
            is_next = (not is_live) and (c.course_id == next_id)

            row_card = QFrame()
            border_c = t["accent_border"] if is_live else (t["warn_border"] if is_next else t["input_border"])
            bg_c = t["accent_bg"] if is_live else t["input_bg"]
            row_card.setStyleSheet(
                f"QFrame {{ background-color: {bg_c}; border: 1px solid {border_c}; border-radius: 11px; }}"
            )
            rl = QVBoxLayout(row_card)
            rl.setContentsMargins(12, 10, 12, 10)
            rl.setSpacing(6)

            top = QHBoxLayout()
            top.setSpacing(8)
            tl = QLabel(c.title)
            tl.setStyleSheet(f"border: none; background: transparent; font-size: 12.5px; font-weight: 700; color: {t['text']};")
            tl.setWordWrap(True)
            top.addWidget(tl, 1)

            if is_live:
                st_lbl = QLabel("در حال برگزاری")
                st_lbl.setStyleSheet(
                    f"background-color: {t['accent']}; border: none; border-radius: 9px; "
                    f"padding: 2px 8px; font-size: 10px; font-weight: 700; color: {t['nav_active_fg']};"
                )
                top.addWidget(st_lbl)
            elif is_next:
                st_lbl = QLabel("کلاس بعدی")
                st_lbl.setStyleSheet(
                    f"background-color: {t['warn_bg']}; border: 1px solid {t['warn_border']}; border-radius: 9px; "
                    f"padding: 2px 8px; font-size: 10px; font-weight: 700; color: {t['warn']};"
                )
                top.addWidget(st_lbl)

            join_b = QPushButton("ورود")
            join_b.setObjectName("GlassBtn")
            join_b.setFixedHeight(26)
            join_b.setCursor(Qt.CursorShape.PointingHandCursor)
            join_b.clicked.connect(lambda _=False, x=aid, cid=c.course_id: self._manual_join_by_id(x, cid))
            top.addWidget(join_b)
            rl.addLayout(top)

            if c.slots:
                chips = QHBoxLayout()
                chips.setSpacing(6)
                for s in c.slots:
                    ch = QLabel(s.display_fa)
                    ch.setStyleSheet(
                        f"background-color: {t['chip_bg']}; border: none; border-radius: 7px; "
                        f"padding: 3px 8px; font-size: 10.5px; color: {t['text_sec']};"
                    )
                    chips.addWidget(ch)
                chips.addStretch(1)
                rl.addLayout(chips)
            else:
                ns = QLabel("زمان کلاسی ثبت نشده است")
                ns.setStyleSheet(f"border: none; background: transparent; font-size: 10.5px; color: {t['text_muted']};")
                rl.addWidget(ns)

            self.courses_list_lay.addWidget(row_card)

    def _rebuild_day_cards_ui(self) -> None:
        self._clear_layout(self.day_cards_lay)
        st = self._cur()
        if not st.courses:
            return
        t = self._get_theme()
        now_local = self._clock.now().astimezone(TEHRAN_TZ)
        today_iran = python_weekday_to_iran(now_local.weekday())

        by_day: Dict[int, List[Tuple[ClassSlot, CourseInfo]]] = {d: [] for d in range(7)}
        for c in st.courses:
            for s in c.slots:
                by_day[s.weekday].append((s, c))

        aid = st.account_id
        for d in range(7):
            entries = by_day[d]
            if not entries:
                continue
            entries.sort(key=lambda pair: (pair[0].start_total_mins, pair[0].end_total_mins))
            is_today = d == today_iran

            card = self._make_card(self._get_theme, radius=12)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(6)

            hdr = QHBoxLayout()
            dl = QLabel(WEEKDAY_NAMES_FA[d])
            dl.setStyleSheet(
                f"font-size: 13px; font-weight: 700; color: {t['accent_soft'] if is_today else t['text']};"
            )
            hdr.addWidget(dl)
            if is_today:
                tb = QLabel("امروز")
                tb.setStyleSheet(
                    f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 9px; padding: 1px 8px; font-size: 10px; font-weight: 700; color: {t['accent_soft']};"
                )
                hdr.addWidget(tb)
            hdr.addStretch(1)
            cl.addLayout(hdr)

            for s, c in entries:
                er = QHBoxLayout()
                er.setSpacing(8)
                tm = QLabel(to_persian_digits(s.time_range_str))
                tm.setStyleSheet(
                    f"background-color: {t['chip_bg']}; border-radius: 7px; padding: 2px 8px; "
                    f"font-size: 11px; font-weight: 600; color: {t['text_sec']};"
                )
                tm.setFixedWidth(116)
                tm.setAlignment(Qt.AlignmentFlag.AlignCenter)
                cn = QLabel(c.title)
                cn.setStyleSheet(f"font-size: 12px; color: {t['text']};")
                er.addWidget(tm)
                er.addWidget(cn, 1)

                jb = QPushButton("ورود")
                jb.setObjectName("GlassBtn")
                jb.setFixedHeight(24)
                jb.setCursor(Qt.CursorShape.PointingHandCursor)
                jb.clicked.connect(lambda _=False, x=aid, cid=c.course_id: self._manual_join_by_id(x, cid))
                er.addWidget(jb)
                cl.addLayout(er)

            self.day_cards_lay.addWidget(card)

    # ------------------------------------------------------------------ Simultaneous Multi-Account Scheduler
    def _on_auto_enabled_toggled(self, enabled: bool) -> None:
        if self._syncing:
            return
        self.set_account_auto_enabled(self._active_id, enabled)

    def _on_tick(self) -> None:
        self._update_clock_display()
        if self._clock.needs_resync(interval_seconds=900.0):
            self.sync_iran_clock()
        self._tick_all_accounts(force_ui=False)

    def _tick_all_accounts(self, force_ui: bool = False) -> None:
        now = self._clock.now()
        active_eval: Optional[Tuple[List[ActiveOccurrence], Optional[ActiveOccurrence]]] = None

        # Evaluate and run auto-join / auto-disconnect for EVERY account simultaneously!
        for aid in list(self._account_order):
            st = self._accounts.get(aid)
            if st is None:
                continue
            active_occs, next_occ = evaluate_schedule(st.courses, now, st.pre_join_mins)
            new_active_ids = {o.course.course_id for o in active_occs}
            changed_active = new_active_ids != st.last_active_ids
            st.last_active_ids = new_active_ids

            if aid == self._active_id:
                active_eval = (active_occs, next_occ)
                if changed_active:
                    force_ui = True

            # Live countdown label update in "All Accounts" sub-tab
            if self._sub_pages.currentIndex() == 3:
                ov_lbl = self._overview_countdown_lbls.get(aid)
                if ov_lbl is not None:
                    try:
                        ov_lbl.setText(self._format_account_schedule_line(st, now))
                    except RuntimeError:
                        self._overview_countdown_lbls.pop(aid, None)

            if not st.auto_enabled or not st.courses:
                continue

            # 1. End of class auto-disconnect (strictly scoped to this account)
            if (
                not active_occs
                and st.active_auto_occ_key
                and st.active_auto_end_dt is not None
                and now >= st.active_auto_end_dt
                and st.disconnect_on_end
            ):
                ended_title = st.active_auto_title
                st.active_auto_occ_key = ""
                st.active_auto_title = ""
                st.active_auto_end_dt = None
                self._log_for(aid, "info", f"زمان کلاس «{ended_title}» به پایان رسید؛ قطع اتصال خودکار.")
                self.leave_class_requested.emit(aid, ended_title)
                self.account_state_changed.emit(aid)
                continue

            # 2. Enter active class (or switch to a newly started back-to-back class for THIS account)
            if active_occs:
                target = active_occs[0]
                occ_key = f"{target.course.course_id}|{target.start_dt.isoformat()}"
                if occ_key in st.skipped_occ_keys:
                    continue
                if occ_key == st.active_auto_occ_key and self._is_chat_active(aid):
                    continue
                if st.join_worker is not None and st.join_worker.isRunning():
                    continue
                if time.monotonic() < st.next_join_retry_mono:
                    continue

                st.next_join_retry_mono = time.monotonic() + float(st.retry_secs)
                self._launch_join_worker(aid, target.course, occ_key, target.end_dt)

        self._update_active_account_ui(force=force_ui, cached_eval=active_eval)

    def _update_active_account_ui(
        self,
        force: bool = False,
        cached_eval: Optional[Tuple[List[ActiveOccurrence], Optional[ActiveOccurrence]]] = None,
    ) -> None:
        now = self._clock.now()
        st = self._cur()
        if cached_eval is not None:
            active_occs, next_occ = cached_eval
        else:
            active_occs, next_occ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        active_ids = {o.course.course_id for o in active_occs}

        min_key = now.strftime("%Y-%m-%d %H:%M")
        if force or min_key != self._last_ui_minute_key:
            self._last_ui_minute_key = min_key
            self.weekly_widget.set_now(now, active_ids)
            if force or self._sub_pages.currentIndex() == 0:
                self._rebuild_courses_ui()
            if force or self._sub_pages.currentIndex() == 1:
                self._rebuild_day_cards_ui()
            if self._sub_pages.currentIndex() == 3 and self._overview_dirty:
                self.refresh_all_accounts_overview()

        offset_mins = st.pre_join_mins
        if active_occs:
            cur = active_occs[0]
            rem = max(0.0, (cur.end_dt - now).total_seconds())
            occ_key = f"{cur.course.course_id}|{cur.start_dt.isoformat()}"
            skip_note = " (موقتاً متوقف شده)" if occ_key in st.skipped_occ_keys else ""
            self.next_class_banner.setText(
                f"● کلاس فعال الان ({st.label}): «{cur.course.title}» ({cur.slot.display_fa}){skip_note}\n"
                f"زمان باقی‌مانده تا پایان: {format_countdown(rem)}"
            )
        elif next_occ:
            join_at = next_occ.start_dt - timedelta(minutes=offset_mins)
            if now >= next_occ.start_dt and offset_mins < 0:
                rem = max(0.0, (join_at - now).total_seconds())
                self.next_class_banner.setText(
                    f"کلاس شروع شده ({st.label}): «{next_occ.course.title}» — {next_occ.slot.display_fa}\n"
                    f"زمان باقی‌مانده تا ورود (با تأخیر {to_persian_digits(abs(offset_mins))} دقیقه): {format_countdown(rem)}"
                )
            else:
                rem = max(0.0, (next_occ.start_dt - now).total_seconds())
                if offset_mins > 0:
                    note = f" (شروع بررسی از {join_at.strftime('%H:%M')})"
                elif offset_mins < 0:
                    note = f" (ورود با تأخیر از {join_at.strftime('%H:%M')})"
                else:
                    note = ""
                self.next_class_banner.setText(
                    f"کلاس بعدی ({st.label}): «{next_occ.course.title}» — {next_occ.slot.display_fa}{note}\n"
                    f"زمان باقی‌مانده تا شروع: {format_countdown(rem)}"
                )
        elif st.courses:
            self.next_class_banner.setText(f"کلاس زمان‌بندی‌شده‌ای در برنامه هفتگی «{st.label}» پیدا نشد.")
        else:
            self.next_class_banner.setText(f"ابتدا از تب «ورود و دروس» با حساب «{st.label}» وارد وادانا شوید.")

        self._update_status_badge(active_occs)
        self._update_auto_hero_card(active_occs, next_occ)

    def _update_auto_hero_card(
        self,
        active_occs: Optional[List[ActiveOccurrence]] = None,
        next_occ: Optional[ActiveOccurrence] = None,
    ) -> None:
        if not hasattr(self, "auto_live_banner"):
            return
        t = self._get_theme()
        st = self._cur()
        now = self._clock.now()
        if active_occs is None and next_occ is None:
            active_occs, next_occ = evaluate_schedule(st.courses, now, st.pre_join_mins)

        logged_ok = bool((st.vadana_client and st.vadana_client.logged_in) or (st.student_id.strip() and st.selected_term_url))
        courses_ok = len(st.courses) > 0
        auto_ok = st.auto_enabled
        s1 = "✓ ۱. ورود وادانا" if logged_ok else "○ ۱. ورود وادانا"
        s2 = f"✓ ۲. برنامه ({to_persian_digits(len(st.courses))} درس)" if courses_ok else "○ ۲. دریافت دروس"
        s3 = "✓ ۳. ورود خودکار روشن" if auto_ok else "○ ۳. ورود خودکار خاموش"
        self.steps_strip_lbl.setText(f"{s1}   ←   {s2}   ←   {s3}")

        retry_rem = max(0, int(round(st.next_join_retry_mono - time.monotonic()))) if st.next_join_retry_mono > 0 else 0
        phase = st.auto_phase
        show_retry = False
        bg, brd, fg = t["input_bg"], t["input_border"], t["text_sec"]
        msg = ""

        if not auto_ok:
            if not courses_ok:
                msg = "ابتدا وارد وادانا شوید تا برنامه هفتگی دریافت شود، سپس کلید «ورود خودکار» بالا را روشن کنید."
            else:
                msg = "ورود خودکار خاموش است. برای ورود خودکار سر وقت کلاس‌ها، کلید بالا را روشن کنید."
        elif st.active_auto_occ_key and self._is_chat_active(st.account_id):
            bg, brd, fg = t["accent_bg"], t["accent_border"], t["accent_soft"]
            msg = f"✓ متصل به کلاس «{st.active_auto_title}» (ورود خودکار فعال است)"
        elif phase == "attempting" or (st.join_worker is not None and st.join_worker.isRunning()):
            bg, brd, fg = t["warn_bg"], t["warn_border"], t["warn"]
            msg = st.auto_status_text or f"در حال تلاش برای دریافت لینک و ورود به کلاس (تلاش {to_persian_digits(max(1, st.auto_attempt_count))})..."
        elif phase == "failed":
            bg, brd, fg = t["danger_bg"], t["danger_border"], t["danger_soft"]
            retry_note = f"  •  تلاش مجدد تا {to_persian_digits(retry_rem)}ث" if retry_rem > 0 else ""
            msg = f"✗ ناموفق: {st.auto_last_error or st.auto_status_text}{retry_note}"
            show_retry = bool(active_occs)
        elif phase == "not_open":
            bg, brd, fg = t["warn_bg"], t["warn_border"], t["warn"]
            retry_note = f" (بررسی بعدی تا {to_persian_digits(retry_rem)} ثانیه دیگر)" if retry_rem > 0 else ""
            msg = f"⏳ {st.auto_status_text or 'کلاس هنوز توسط استاد باز نشده است'}{retry_note}"
            show_retry = bool(active_occs)
        elif active_occs:
            cur = active_occs[0]
            occ_key = f"{cur.course.course_id}|{cur.start_dt.isoformat()}"
            if occ_key in st.skipped_occ_keys:
                bg, brd, fg = t["btn_bg"], t["btn_border"], t["text_muted"]
                msg = f"ورود خودکار برای کلاس جاری «{cur.course.title}» موقتاً متوقف شده است."
                show_retry = True
            else:
                bg, brd, fg = t["warn_bg"], t["warn_border"], t["warn"]
                msg = f"کلاس فعال الان: «{cur.course.title}» — آماده اتصال خودکار"
                show_retry = True
        elif next_occ:
            rem = max(0.0, (next_occ.start_dt - now).total_seconds())
            bg, brd, fg = t["accent_bg"], t["accent_border"], t["accent_soft"]
            msg = f"● آماده — کلاس بعدی: «{next_occ.course.title}» ({next_occ.slot.display_fa}) تا {format_countdown(rem)} دیگر"
        else:
            msg = "ورود خودکار روشن است اما کلاس زمان‌بندی‌شده‌ای در برنامه دروس ثبت نشده است."

        self.auto_live_banner.setText(msg)
        self.auto_live_banner.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {brd}; border-radius: 9px; "
            f"padding: 7px 10px; font-size: 11.5px; font-weight: 600; color: {fg};"
        )
        self.hero_retry_btn.setVisible(show_retry)
        if st.account_id == self._active_id:
            self._emit_live_auto_status(st.account_id)

    def _update_status_badge(self, active_occs: Optional[List[ActiveOccurrence]] = None) -> None:
        t = self._get_theme()
        st = self._cur()
        enabled = st.auto_enabled
        has_active = bool(active_occs) if active_occs is not None else bool(st.last_active_ids)
        if not enabled:
            state, label, col, bg, brd = "idle", "متوقف", t["text_muted"], t["btn_bg"], t["btn_border"]
        elif st.active_auto_occ_key and self._is_chat_active(st.account_id):
            state, label, col, bg, brd = "in_class", "در کلاس", t["accent_soft"], t["accent_bg"], t["accent_border"]
        elif st.auto_phase == "failed":
            state, label, col, bg, brd = "error", "خطا در ورود", t["danger_soft"], t["danger_bg"], t["danger_border"]
        elif st.auto_phase == "not_open":
            state, label, col, bg, brd = "waiting_open", "منتظر استاد", t["warn"], t["warn_bg"], t["warn_border"]
        elif has_active:
            state, label, col, bg, brd = "joining", "در حال ورود", t["warn"], t["warn_bg"], t["warn_border"]
        else:
            state, label, col, bg, brd = "waiting", "در انتظار کلاس", t["accent_soft"], t["accent_bg"], t["accent_border"]

        self.auto_status_pill.setText(label)
        self.auto_status_pill.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {brd}; border-radius: 11px; "
            f"padding: 0 10px; font-size: 10.5px; font-weight: 700; color: {col};"
        )
        total_auto = self.get_active_auto_count()
        tip = f"اتوماسیون ({st.label}): {label}"
        if len(self._accounts) > 1:
            tip += f" | {to_persian_digits(total_auto)} از {to_persian_digits(len(self._accounts))} اکانت خودکار فعال"
        self.status_badge_changed.emit(state, tip)

    def _retry_active_class_now(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        now = self._clock.now()
        active_occs, _ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        if not active_occs:
            self._log_for(account_id, "warn", "در این لحظه هیچ کلاسی در بازه زمانی فعال نیست.")
            return
        target = active_occs[0]
        occ_key = f"{target.course.course_id}|{target.start_dt.isoformat()}"
        st.skipped_occ_keys.discard(occ_key)
        st.next_join_retry_mono = 0.0
        self._launch_join_worker(account_id, target.course, occ_key, target.end_dt)

    def _skip_current_class(self, account_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        now = self._clock.now()
        active_occs, _ = evaluate_schedule(st.courses, now, st.pre_join_mins)
        if active_occs:
            target = active_occs[0]
            occ_key = f"{target.course.course_id}|{target.start_dt.isoformat()}"
            st.skipped_occ_keys.add(occ_key)
            self._log_for(account_id, "warn", f"ورود خودکار برای کلاس «{target.course.title}» موقتاً متوقف شد.")
        if st.active_auto_occ_key:
            st.skipped_occ_keys.add(st.active_auto_occ_key)
            title = st.active_auto_title
            st.active_auto_occ_key = ""
            st.active_auto_title = ""
            st.active_auto_end_dt = None
            self.leave_class_requested.emit(account_id, title)
        self._tick_all_accounts(force_ui=True)
        self.account_state_changed.emit(account_id)

    def _manual_join_by_id(self, account_id: str, course_id: str) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        course = next((c for c in st.courses if c.course_id == course_id), None)
        if not course:
            return
        now = self._clock.now()
        active_occs, _ = evaluate_schedule([course], now, st.pre_join_mins)
        if active_occs:
            occ_key = f"{course.course_id}|{active_occs[0].start_dt.isoformat()}"
            end_dt = active_occs[0].end_dt
            st.skipped_occ_keys.discard(occ_key)
        else:
            occ_key = f"{course.course_id}|manual"
            end_dt = None
        self._log_for(account_id, "info", f"درخواست ورود دستی به «{course.title}»...")
        self._launch_join_worker(account_id, course, occ_key, end_dt)

    def _launch_join_worker(self, account_id: str, course: CourseInfo, occ_key: str, end_dt: Optional[datetime]) -> None:
        st = self._accounts.get(account_id)
        if st is None or (st.join_worker is not None and st.join_worker.isRunning()):
            return
        if account_id == self._active_id:
            self._flush_ui_to_active_account()
        st.auto_attempt_count += 1
        st.auto_phase = "attempting"
        st.active_auto_title = course.title
        st.auto_status_text = f"در حال دریافت لینک و ورود به «{course.title}» (تلاش {to_persian_digits(st.auto_attempt_count)})..."
        self._log_for(account_id, "info", f"در حال دریافت لینک Adobe Connect برای «{course.title}» (تلاش {st.auto_attempt_count})...")
        if account_id == self._active_id:
            self._update_status_badge()
            self._update_auto_hero_card()
        self._emit_live_auto_status(account_id)
        w = VadanaJoinWorker(
            account_id=account_id,
            client=st.vadana_client,
            course=course,
            occ_key=occ_key,
            end_dt=end_dt,
            term_url=st.selected_term_url,
            username=st.student_id.strip(),
            password=st.password,
            preferred_iface=self._get_iface(),
        )
        st.join_worker = w
        w.completed.connect(self._on_join_completed)
        w.finished.connect(lambda aid=account_id, wrk=w: self._cleanup_account_worker(aid, "join", wrk))
        w.start()

    def _on_join_completed(
        self,
        account_id: str,
        course_id: str,
        course_title: str,
        occ_key: str,
        end_dt: Optional[datetime],
        adobe_url: str,
        status: str,
        error_msg: str,
        client: Optional[VadanaClient],
        student_name: str,
        refreshed_courses: Optional[List[CourseInfo]],
    ) -> None:
        st = self._accounts.get(account_id)
        if st is None:
            return
        if client is not None:
            st.vadana_client = client
            if account_id == self._active_id:
                self.logout_btn.setVisible(client.logged_in)
        if student_name:
            st.student_name = student_name
        if isinstance(refreshed_courses, list) and refreshed_courses:
            st.courses = refreshed_courses
            if account_id == self._active_id:
                self._rebuild_courses_ui()
                self._rebuild_day_cards_ui()
            self._emit_dirty()

        if status == "ok" and adobe_url:
            st.active_auto_occ_key = occ_key if end_dt is not None else ""
            st.active_auto_title = course_title
            st.active_auto_end_dt = end_dt
            st.auto_phase = "connected"
            st.auto_last_error = ""
            st.auto_attempt_count = 0
            st.auto_notified_fail_key = ""
            st.auto_notified_wait_key = ""
            st.auto_status_text = f"لینک «{course_title}» دریافت شد؛ در حال اتصال به چت زنده..."
            self._log_for(account_id, "info", f"✓ لینک کلاس «{course_title}» دریافت شد؛ در حال اتصال به چت زنده...")
            self.notify_requested.emit(
                f"ورود خودکار ({st.label})",
                f"کلاس «{course_title}» شروع شد و حساب «{st.label}» متصل می‌شود.",
            )
            self.join_class_requested.emit(account_id, adobe_url, course_title, occ_key, end_dt)
            self._update_status_badge()
            self._update_auto_hero_card()
            self._emit_live_auto_status(account_id)
            self.account_state_changed.emit(account_id)
            if self._sub_pages.currentIndex() == 3:
                self.refresh_all_accounts_overview()
        elif status == "not_open":
            st.auto_phase = "not_open"
            st.auto_last_error = ""
            st.auto_status_text = f"کلاس «{course_title}» هنوز توسط استاد باز نشده است (تلاش {to_persian_digits(st.auto_attempt_count)})"
            self._log_for(
                account_id,
                "warn",
                f"کلاس «{course_title}» هنوز توسط استاد/سامانه باز نشده است. تلاش مجدد تا {st.retry_secs} ثانیه دیگر...",
            )
            wait_key = f"wait|{occ_key}"
            if st.auto_notified_wait_key != wait_key:
                st.auto_notified_wait_key = wait_key
                self.notify_requested.emit(
                    f"در انتظار شروع کلاس ({st.label})",
                    f"کلاس «{course_title}» هنوز باز نشده است؛ برنامه هر {to_persian_digits(st.retry_secs)} ثانیه مجدداً بررسی می‌کند.",
                )
            self._update_status_badge()
            self._update_auto_hero_card()
            self._emit_live_auto_status(account_id)
        elif status == "need_login":
            st.auto_phase = "failed"
            st.auto_last_error = error_msg or "نشست وادانا فعال نیست؛ ابتدا با ذخیره رمز وارد وادانا شوید."
            st.auto_status_text = st.auto_last_error
            self._log_for(account_id, "warn", st.auto_last_error)
            fail_key = f"need_login|{occ_key}"
            if st.auto_notified_fail_key != fail_key:
                st.auto_notified_fail_key = fail_key
                self.notify_requested.emit(
                    f"ورود خودکار ناموفق ({st.label})",
                    f"برای ورود خودکار به «{course_title}» لازم است ابتدا وارد حساب وادانا شوید.",
                )
            self._update_status_badge()
            self._update_auto_hero_card()
            self._emit_live_auto_status(account_id)
        else:
            st.auto_phase = "failed"
            st.auto_last_error = error_msg or status or "خطای نامشخص اتصال"
            st.auto_status_text = f"ورود به «{course_title}» ناموفق بود: {st.auto_last_error}"
            self._log_for(account_id, "error", f"خطا در دریافت لینک «{course_title}»: {st.auto_last_error}")
            fail_key = f"err|{occ_key}|{st.auto_last_error[:40]}"
            if st.auto_notified_fail_key != fail_key:
                st.auto_notified_fail_key = fail_key
                self.notify_requested.emit(
                    f"ورود خودکار ناموفق ({st.label})",
                    f"اتصال به «{course_title}» انجام نشد: {st.auto_last_error[:130]}",
                )
            self._update_status_badge()
            self._update_auto_hero_card()
            self._emit_live_auto_status(account_id)

    def shutdown(self) -> None:
        """Stop timers and wait cleanly for all accounts' background workers."""
        self._tick_timer.stop()
        if self._clock_worker is not None and self._clock_worker.isRunning():
            self._clock_worker.wait(1500)
        if self._probe_worker is not None and self._probe_worker.isRunning():
            self._probe_worker.wait(1500)
        for st in self._accounts.values():
            for w in (st.search_worker, st.login_worker, st.refresh_worker, st.join_worker):
                if w is not None and w.isRunning():
                    w.wait(2000)
