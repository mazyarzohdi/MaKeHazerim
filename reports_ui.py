#!/usr/bin/env python3
"""
Bot Reports Tab UI — Frosted Glassmorphism Session History & Message Timeline

Displays:
- Summary KPI strip (Total Sessions, Total Attendance Time, Bot Messages, Manual Messages)
- Filter pills (همه / خودکار / دستی / دارای پیام ربات) + Live Search + Export & Clear buttons
- Clean, expandable frosted session cards showing join/leave time, Jalali date,
  duration, entry mode, leave reason, network/server details, stats badges,
  every bot & manual message sent during that class, and connection events
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from reports_store import (
    BotReportStore,
    KIND_LABELS,
    format_duration_fa,
    format_duration_hms,
)
from vadana_automation import TEHRAN_TZ, to_persian_digits


def _clear_vbox(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear_any_layout(item.layout())


def _clear_any_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            _clear_any_layout(item.layout())


class ReportsTabWidget(QWidget):
    """Readable frosted-glass reports viewer for bot actions & class attendance."""

    def __init__(
        self,
        app_dir: Path,
        theme_getter: Callable[[], Dict[str, Any]],
        icon_factory: Callable[..., Any],
        card_factory: Callable[..., QFrame],
        iran_now_getter: Callable[[], datetime],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._app_dir = app_dir
        self._get_theme = theme_getter
        self._make_icon = icon_factory
        self._make_card = card_factory
        self._get_now = iran_now_getter

        self.store = BotReportStore(app_dir / "bot_reports.json")
        self.store.close_stale_active_sessions(iran_dt=self._get_now())

        self._active_sessions: Dict[str, str] = {}  # account_id -> report_session_id
        self._filter_mode: str = "all"  # all | auto | manual | bot_msgs
        self._filter_account: str = "__all__"
        self._expanded_ids: Set[str] = set()
        if self.store.sessions:
            self._expanded_ids.add(str(self.store.sessions[0].get("id") or ""))

        self._live_dur_lbls: Dict[str, QLabel] = {}  # report_session_id -> QLabel
        self._dirty_render: bool = False
        self._rx_flush_counts: Dict[str, int] = {}
        self._syncing_acc_combo: bool = False

        self._build_ui()
        self.apply_theme()

        # Lightweight 1-second timer to tick elapsed duration of the active class
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._on_tick)
        self._tick_timer.start()

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Toolbar: Filter pills + Search + Export + Clear
        tb_frame = QFrame()
        tb_frame.setObjectName("SubStrip")
        tb = QHBoxLayout(tb_frame)
        tb.setContentsMargins(16, 10, 16, 10)
        tb.setSpacing(6)

        self._filter_btns: Dict[str, QPushButton] = {}
        for key, label in (
            ("all", "همه"),
            ("auto", "خودکار"),
            ("manual", "دستی"),
            ("bot_msgs", "دارای پیام ربات"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("FilterPill")
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._filter_btns[key] = btn
            tb.addWidget(btn)

        tb.addSpacing(4)
        self.account_filter_combo = QComboBox()
        self.account_filter_combo.setObjectName("GlassCombo")
        self.account_filter_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.account_filter_combo.setMinimumContentsLength(6)
        self.account_filter_combo.setFixedHeight(28)
        self.account_filter_combo.setMinimumWidth(96)
        self.account_filter_combo.addItem("همه اکانت‌ها", "__all__")
        self.account_filter_combo.currentIndexChanged.connect(self._on_account_filter_changed)
        self.account_filter_combo.setVisible(False)
        tb.addWidget(self.account_filter_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("SearchInput")
        self.search_edit.setPlaceholderText("جستجو در نام کلاس یا متن پیام...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _: self._rebuild_list())
        tb.addWidget(self.search_edit, 1)

        self.export_btn = QPushButton()
        self.export_btn.setObjectName("MiniIconBtn")
        self.export_btn.setFixedSize(30, 30)
        self.export_btn.setToolTip("خروجی گرفتن از گزارش‌ها (TXT / JSON)")
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self._export_reports)

        self.clear_btn = QPushButton()
        self.clear_btn.setObjectName("MiniIconBtn")
        self.clear_btn.setFixedSize(30, 30)
        self.clear_btn.setToolTip("پاک کردن همه گزارش‌های پایان‌یافته")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self._clear_reports)

        tb.addWidget(self.export_btn)
        tb.addWidget(self.clear_btn)
        root.addWidget(tb_frame)

        # Scrollable content (KPI strip + session cards)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sc.viewport().setAutoFillBackground(False)

        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 12, 18, 16)
        lay.setSpacing(12)

        # KPI Summary Grid (4 crisp frosted tiles)
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(10)
        self._kpi_val_labels: Dict[str, QLabel] = {}
        self._kpi_sub_labels: Dict[str, QLabel] = {}
        kpi_specs = (
            ("sessions", "کل جلسات", "۰ خودکار"),
            ("duration", "مجموع حضور", "کل زمان"),
            ("bot_msgs", "پیام‌های ربات", "تکرار و ورود"),
            ("manual_msgs", "ارسال دستی", "توسط کاربر"),
        )
        for col, (k, title, sub) in enumerate(kpi_specs):
            card = self._make_card(self._get_theme, radius=13)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            cl.setSpacing(3)
            tl = QLabel(title)
            tl.setObjectName("MiniMeta")
            vl = QLabel("۰")
            vl.setObjectName("KpiValue")
            sl = QLabel(sub)
            sl.setObjectName("MiniMeta")
            cl.addWidget(tl)
            cl.addWidget(vl)
            cl.addWidget(sl)
            self._kpi_val_labels[k] = vl
            self._kpi_sub_labels[k] = sl
            kpi_grid.addWidget(card, 0, col)
            kpi_grid.setColumnStretch(col, 1)
        lay.addLayout(kpi_grid)

        # Session cards list container
        self._list_container = QWidget()
        self._list_container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._list_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._list_lay = QVBoxLayout(self._list_container)
        self._list_lay.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self._list_lay.setContentsMargins(0, 0, 0, 0)
        self._list_lay.setSpacing(10)
        lay.addWidget(self._list_container)

        lay.addStretch(1)
        sc.setWidget(inner)
        root.addWidget(sc, 1)

    # ------------------------------------------------------------------ Public Reporting Hooks
    def start_session(
        self,
        entry_mode: str,
        room_title: str = "",
        course_title: str = "",
        host: str = "",
        adapter: str = "",
        local_ip: str = "",
        account_id: str = "default",
        account_label: str = "",
    ) -> str:
        acc_key = str(account_id or "default")
        # Close any lingering active session ONLY for this specific account
        prev_sid = self._active_sessions.get(acc_key, "")
        if prev_sid:
            self.store.end_session(prev_sid, reason="جابه‌جایی به کلاس جدید", iran_dt=self._get_now())
        session = self.store.start_session(
            entry_mode=entry_mode,
            room_title=room_title,
            course_title=course_title,
            host=host,
            adapter=adapter,
            local_ip=local_ip,
            iran_dt=self._get_now(),
            account_id=acc_key,
            account_label=account_label,
        )
        sid = str(session["id"])
        self._active_sessions[acc_key] = sid
        self._expanded_ids.add(sid)
        self._rx_flush_counts[acc_key] = 0
        self._sync_account_filter_choices()
        self._refresh_if_visible_or_mark()
        return sid

    def update_active_meta(
        self,
        *,
        room_title: Optional[str] = None,
        user_name: Optional[str] = None,
        host: Optional[str] = None,
        adapter: Optional[str] = None,
        local_ip: Optional[str] = None,
        peak_users: Optional[int] = None,
        received_delta: int = 0,
        account_id: str = "default",
    ) -> None:
        acc_key = str(account_id or "default")
        sid = self._active_sessions.get(acc_key, "")
        if not sid:
            return
        # Avoid thrashing disk on every single incoming chat message; flush every 5 rx messages
        should_persist = True
        if received_delta and room_title is None and user_name is None and host is None and adapter is None and local_ip is None and peak_users is None:
            cnt = self._rx_flush_counts.get(acc_key, 0) + received_delta
            self._rx_flush_counts[acc_key] = cnt
            should_persist = (cnt % 5 == 0)

        self.store.update_meta(
            sid,
            room_title=room_title,
            user_name=user_name,
            host=host,
            adapter=adapter,
            local_ip=local_ip,
            peak_users=peak_users,
            received_delta=received_delta,
            persist=should_persist,
        )
        if should_persist:
            self._refresh_if_visible_or_mark()

    def record_message(
        self,
        kind: str,
        text: str,
        pod_name: str = "",
        repeat_count: int = 0,
        account_id: str = "default",
    ) -> None:
        sid = self._active_sessions.get(str(account_id or "default"), "")
        if not sid:
            return
        self.store.record_message(
            sid,
            kind=kind,
            text=text,
            pod_name=pod_name,
            repeat_count=repeat_count,
            iran_dt=self._get_now(),
        )
        self._refresh_if_visible_or_mark()

    def record_event(self, text: str, account_id: str = "default") -> None:
        sid = self._active_sessions.get(str(account_id or "default"), "")
        if not sid:
            return
        self.store.record_event(sid, text=text, iran_dt=self._get_now())
        self._refresh_if_visible_or_mark()

    def end_active_session(self, reason: str = "قطع ارتباط", account_id: str = "default") -> None:
        acc_key = str(account_id or "default")
        sid = self._active_sessions.pop(acc_key, "")
        if not sid:
            return
        self.store.end_session(sid, reason=reason, iran_dt=self._get_now())
        self._refresh_if_visible_or_mark()

    def on_tab_shown(self) -> None:
        self._dirty_render = False
        self._sync_account_filter_choices()
        self._update_kpis()
        self._rebuild_list()

    def flush_on_close(self, reason: str = "خروج از برنامه") -> None:
        self._tick_timer.stop()
        if self._active_sessions:
            for acc_key in list(self._active_sessions.keys()):
                self.end_active_session(reason=reason, account_id=acc_key)
        else:
            self.store.save()

    # ------------------------------------------------------------------ Rendering & Theme
    def _refresh_if_visible_or_mark(self) -> None:
        self._update_kpis()
        if self.isVisible():
            self._dirty_render = False
            self._rebuild_list()
        else:
            self._dirty_render = True

    def apply_theme(self) -> None:
        t = self._get_theme()
        self.export_btn.setIcon(self._make_icon("export", t["text_sec"], 16))
        self.clear_btn.setIcon(self._make_icon("trash", t["text_sec"], 16))

        for k, lbl in self._kpi_val_labels.items():
            col = t["accent_soft"] if k in ("bot_msgs", "sessions") else t["text"]
            lbl.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {col};")

        self._sync_account_filter_choices()
        self._update_kpis()
        self._rebuild_list()

    def _sync_account_filter_choices(self) -> None:
        seen: Dict[str, str] = {}
        for s in self.store.sessions:
            aid = str(s.get("account_id") or "").strip()
            albl = str(s.get("account_label") or "").strip()
            if aid and albl and aid not in seen:
                seen[aid] = albl
        self._syncing_acc_combo = True
        try:
            cur = self._filter_account
            self.account_filter_combo.clear()
            self.account_filter_combo.addItem("همه اکانت‌ها", "__all__")
            for aid, albl in seen.items():
                self.account_filter_combo.addItem(albl, aid)
            idx = self.account_filter_combo.findData(cur)
            if idx >= 0:
                self.account_filter_combo.setCurrentIndex(idx)
            else:
                self._filter_account = "__all__"
                self.account_filter_combo.setCurrentIndex(0)
            self.account_filter_combo.setVisible(len(seen) > 1)
        finally:
            self._syncing_acc_combo = False

    def _on_account_filter_changed(self, _idx: int) -> None:
        if self._syncing_acc_combo:
            return
        self._filter_account = str(self.account_filter_combo.currentData() or "__all__")
        self._rebuild_list()

    def _set_filter(self, key: str) -> None:
        self._filter_mode = key
        for k, btn in self._filter_btns.items():
            btn.setChecked(k == key)
        self._rebuild_list()

    def _filtered_sessions(self) -> List[Dict[str, Any]]:
        q = self.search_edit.text().strip().lower()
        out: List[Dict[str, Any]] = []
        for s in self.store.sessions:
            if self._filter_account != "__all__" and str(s.get("account_id") or "") != self._filter_account:
                continue
            mode = s.get("entry_mode", "manual")
            msgs = s.get("sent_messages") or []
            has_bot = any(m.get("kind") in ("auto_repeat", "greeting") for m in msgs)
            if self._filter_mode == "auto" and mode != "auto":
                continue
            if self._filter_mode == "manual" and mode != "manual":
                continue
            if self._filter_mode == "bot_msgs" and not has_bot:
                continue
            if q:
                hay_parts = [
                    str(s.get("display_title") or ""),
                    str(s.get("room_title") or ""),
                    str(s.get("account_label") or ""),
                    str(s.get("jalali_full") or ""),
                    str(s.get("jalali_num") or ""),
                    str(s.get("user_name") or ""),
                    str(s.get("host") or ""),
                    str(s.get("leave_reason") or ""),
                ]
                hay_parts.extend(str(m.get("text") or "") for m in msgs)
                if q not in " ".join(hay_parts).lower():
                    continue
            out.append(s)
        return out

    def _update_kpis(self) -> None:
        now_ep = self._get_now().timestamp()
        stats = self.store.compute_stats(now_epoch=now_ep)
        self._kpi_val_labels["sessions"].setText(to_persian_digits(stats["total_sessions"]))
        self._kpi_sub_labels["sessions"].setText(f"{to_persian_digits(stats['auto_sessions'])} ورود خودکار")
        self._kpi_val_labels["duration"].setText(to_persian_digits(format_duration_hms(stats["total_secs"])))
        self._kpi_sub_labels["duration"].setText(format_duration_fa(stats["total_secs"]))
        self._kpi_val_labels["bot_msgs"].setText(to_persian_digits(stats["bot_msgs"]))
        self._kpi_val_labels["manual_msgs"].setText(to_persian_digits(stats["manual_msgs"]))

    def _on_tick(self) -> None:
        if not self._active_sessions or not self.isVisible():
            return
        now_ep = self._get_now().timestamp()
        any_live = False
        for sid in list(self._active_sessions.values()):
            s = self.store.get_session(sid)
            if s is not None:
                any_live = True
                lbl = self._live_dur_lbls.get(sid)
                if lbl is not None:
                    dur_str = to_persian_digits(format_duration_hms(max(0.0, now_ep - float(s.get("join_epoch") or now_ep))))
                    try:
                        lbl.setText(f"مدت: {dur_str}")
                    except RuntimeError:
                        self._live_dur_lbls.pop(sid, None)
        if any_live:
            self._update_kpis()

    def _toggle_expand(self, session_id: str) -> None:
        if session_id in self._expanded_ids:
            self._expanded_ids.remove(session_id)
        else:
            self._expanded_ids.add(session_id)
        self._rebuild_list()

    def _copy_session_report(self, session: Dict[str, Any]) -> None:
        txt = self.store.format_session_text(session, now_epoch=self._get_now().timestamp())
        QApplication.clipboard().setText(txt)

    def _delete_session(self, session_id: str) -> None:
        if session_id in self._active_sessions.values():
            QMessageBox.information(self, "جلسه فعال", "ابتدا اتصال جلسه جاری را قطع کنید.")
            return
        ans = QMessageBox.question(
            self,
            "حذف گزارش جلسه",
            "آیا از حذف گزارش این جلسه مطمئن هستید؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.store.delete_session(session_id)
            self._expanded_ids.discard(session_id)
            self._sync_account_filter_choices()
            self._update_kpis()
            self._rebuild_list()

    def _clear_reports(self) -> None:
        ended_count = sum(1 for s in self.store.sessions if s.get("status") != "active")
        if ended_count == 0:
            QMessageBox.information(self, "پاک کردن", "گزارش پایان‌یافته‌ای برای حذف وجود ندارد.")
            return
        ans = QMessageBox.question(
            self,
            "پاک کردن گزارش‌ها",
            f"آیا همه {to_persian_digits(ended_count)} گزارش پایان‌یافته حذف شوند؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.store.clear_all()
            self._expanded_ids = set(self._active_sessions.values())
            self._sync_account_filter_choices()
            self._update_kpis()
            self._rebuild_list()

    def _export_reports(self) -> None:
        visible = self._filtered_sessions()
        if not visible:
            QMessageBox.information(self, "خروجی گزارش", "گزارشی برای ذخیره وجود ندارد.")
            return
        stamp = self._get_now().strftime("%Y%m%d_%H%M%S")
        path, chosen_filter = QFileDialog.getSaveFileName(
            self,
            "ذخیره گزارش ربات",
            str(self._app_dir / f"bot_report_{stamp}.txt"),
            "Text Report (*.txt);;JSON Data (*.json)",
        )
        if not path:
            return
        try:
            if path.lower().endswith(".json") or "JSON" in chosen_filter:
                Path(path).write_text(json.dumps(visible, ensure_ascii=False, indent=2), encoding="utf-8")
            else:
                txt = self.store.export_text(visible, now_epoch=self._get_now().timestamp())
                Path(path).write_text(txt, encoding="utf-8")
            QMessageBox.information(self, "ذخیره شد", f"{len(visible)} گزارش با موفقیت ذخیره شد:\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "خطا", str(exc))

    def _rebuild_list(self) -> None:
        self._live_dur_lbls.clear()
        _clear_vbox(self._list_lay)
        t = self._get_theme()
        now_ep = self._get_now().timestamp()
        items = self._filtered_sessions()

        if not items:
            empty_card = self._make_card(self._get_theme, radius=14)
            el = QVBoxLayout(empty_card)
            el.setContentsMargins(18, 34, 18, 34)
            msg = (
                "گزارشی مطابق جستجو یا فیلتر فعلی پیدا نشد."
                if self.store.sessions
                else "هنوز گزارشی ثبت نشده است.\nپس از ورود به اولین کلاس (خودکار یا دستی)، زمان ورود و خروج و تمام پیام‌های ربات اینجا ذخیره می‌شوند."
            )
            lbl = QLabel(msg)
            lbl.setObjectName("EmptyState")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            el.addWidget(lbl)
            self._list_lay.addWidget(empty_card)
            return

        for s in items:
            sid = str(s.get("id") or "")
            is_active = s.get("status") == "active"
            is_auto = s.get("entry_mode") == "auto"
            is_exp = sid in self._expanded_ids

            msgs = s.get("sent_messages") or []
            rep_c = sum(1 for m in msgs if m.get("kind") == "auto_repeat")
            greet_c = sum(1 for m in msgs if m.get("kind") == "greeting")
            man_c = sum(1 for m in msgs if m.get("kind") == "manual")

            card = self._make_card(self._get_theme, radius=14)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            cl = QVBoxLayout(card)
            cl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
            cl.setContentsMargins(15, 12, 15, 12)
            cl.setSpacing(8)

            # Row 1: Title + badges + expand toggle
            top = QHBoxLayout()
            top.setSpacing(8)

            if is_active:
                dot = QLabel("●")
                dot.setStyleSheet(f"color: {t['accent_soft']}; font-size: 12px;")
                top.addWidget(dot)

            title = str(s.get("display_title") or s.get("room_title") or "کلاس")
            tl = QLabel(title)
            tl.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {t['text']};")
            tl.setWordWrap(True)
            top.addWidget(tl, 1)

            acc_lbl_txt = str(s.get("account_label") or "").strip()
            if acc_lbl_txt:
                acc_pill = QLabel(acc_lbl_txt)
                acc_pill.setStyleSheet(
                    f"background-color: {t['input_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 9px; padding: 2px 9px; font-size: 10px; font-weight: 700; color: {t['text']};"
                )
                top.addWidget(acc_pill)

            mode_pill = QLabel("خودکار" if is_auto else "دستی")
            if is_auto:
                mode_pill.setStyleSheet(
                    f"background-color: {t['accent_bg']}; border: 1px solid {t['accent_border']}; "
                    f"border-radius: 9px; padding: 2px 9px; font-size: 10px; font-weight: 700; color: {t['accent_soft']};"
                )
            else:
                mode_pill.setStyleSheet(
                    f"background-color: {t['chip_bg']}; border: 1px solid {t['input_border']}; "
                    f"border-radius: 9px; padding: 2px 9px; font-size: 10px; font-weight: 600; color: {t['text_sec']};"
                )
            top.addWidget(mode_pill)

            exp_btn = QPushButton("بستن جزئیات" if is_exp else "جزئیات")
            exp_btn.setObjectName("GlassBtn")
            exp_btn.setFixedHeight(26)
            exp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            exp_btn.clicked.connect(lambda _=False, x=sid: self._toggle_expand(x))
            top.addWidget(exp_btn)
            cl.addLayout(top)

            # Row 2: Date | Join | Leave | Duration chips
            meta_row = QHBoxLayout()
            meta_row.setSpacing(6)

            def _chip(text_val: str, highlight: bool = False) -> QLabel:
                lb = QLabel(text_val)
                bg = t["accent_bg"] if highlight else t["input_bg"]
                bd = t["accent_border"] if highlight else t["input_border"]
                fg = t["accent_soft"] if highlight else t["text_sec"]
                lb.setStyleSheet(
                    f"background-color: {bg}; border: 1px solid {bd}; border-radius: 8px; "
                    f"padding: 2px 8px; font-size: 10.5px; color: {fg};"
                )
                return lb

            j_date = str(s.get("jalali_full") or s.get("jalali_num") or "")
            if j_date:
                meta_row.addWidget(_chip(j_date))
            meta_row.addWidget(_chip(f"ورود: {to_persian_digits(s.get('join_time', '--:--:--'))}"))

            if is_active:
                leave_lb = _chip("خروج: در حال برگزاری", highlight=True)
                dur_val = format_duration_hms(max(0.0, now_ep - float(s.get("join_epoch") or now_ep)))
                dur_lb = _chip(f"مدت: {to_persian_digits(dur_val)}", highlight=True)
                self._live_dur_lbls[sid] = dur_lb
            else:
                leave_lb = _chip(f"خروج: {to_persian_digits(s.get('leave_time') or '--:--:--')}")
                dur_lb = _chip(f"مدت: {to_persian_digits(format_duration_hms(float(s.get('duration_secs') or 0.0)))}")
            meta_row.addWidget(leave_lb)
            meta_row.addWidget(dur_lb)
            meta_row.addStretch(1)
            cl.addLayout(meta_row)

            # Row 3: Compact counters strip
            stat_row = QHBoxLayout()
            stat_row.setSpacing(10)
            parts = []
            if rep_c:
                parts.append(f"تکرار خودکار: {to_persian_digits(rep_c)}")
            if greet_c:
                parts.append(f"پیام ورود: {to_persian_digits(greet_c)}")
            if man_c:
                parts.append(f"دستی: {to_persian_digits(man_c)}")
            if not (rep_c or greet_c or man_c):
                parts.append("بدون پیام ارسالی")
            parts.append(f"دریافتی: {to_persian_digits(s.get('received_count', 0))}")
            if s.get("peak_users"):
                parts.append(f"اوج کاربران: {to_persian_digits(s['peak_users'])}")
            stat_lbl = QLabel("  •  ".join(parts))
            stat_lbl.setObjectName("MiniMeta")
            stat_row.addWidget(stat_lbl, 1)

            if s.get("leave_reason") and not is_active:
                reason_lbl = QLabel(str(s["leave_reason"]))
                reason_lbl.setStyleSheet(f"font-size: 10.5px; color: {t['warn']}; font-weight: 600;")
                stat_row.addWidget(reason_lbl)
            cl.addLayout(stat_row)

            # Expanded Detail Section
            if is_exp:
                sep = QFrame()
                sep.setFixedHeight(1)
                sep.setStyleSheet(
                    f"background-color: rgba({t['divider'][0]}, {t['divider'][1]}, {t['divider'][2]}, {t['divider'][3]});"
                )
                cl.addWidget(sep)

                # Technical meta line
                tech_parts = []
                if s.get("user_name"):
                    tech_parts.append(f"نام کاربری: {s['user_name']}")
                if s.get("room_title") and s.get("room_title") != s.get("display_title"):
                    tech_parts.append(f"عنوان اتاق: {s['room_title']}")
                if s.get("host"):
                    tech_parts.append(f"سرور: {s['host']}")
                if s.get("adapter"):
                    ip_s = f" ({s['local_ip']})" if s.get("local_ip") else ""
                    tech_parts.append(f"شبکه: {s['adapter']}{ip_s}")
                if tech_parts:
                    tech_lbl = QLabel("  |  ".join(tech_parts))
                    tech_lbl.setObjectName("MiniMeta")
                    tech_lbl.setWordWrap(True)
                    cl.addWidget(tech_lbl)

                # Sent messages list
                cl.addSpacing(2)
                msg_head = QLabel(f"پیام‌های ارسالی در این کلاس ({to_persian_digits(len(msgs))})")
                msg_head.setStyleSheet(f"font-size: 11.5px; font-weight: 700; color: {t['text']};")
                cl.addWidget(msg_head)

                if msgs:
                    for m in msgs:
                        mrow = QFrame()
                        mrow.setObjectName("ReportMsgRow")
                        mrow.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
                        kind = str(m.get("kind") or "manual")
                        if kind == "auto_repeat":
                            k_lbl = f"ربات تکرار {to_persian_digits(m['repeat_count'])}×" if m.get("repeat_count") else "ربات تکرار"
                            m_bg, m_bd, m_fg = t["accent_bg"], t["accent_border"], t["accent_soft"]
                        elif kind == "greeting":
                            k_lbl = "پیام ورود"
                            m_bg, m_bd, m_fg = t["warn_bg"], t["warn_border"], t["warn"]
                        else:
                            k_lbl = KIND_LABELS.get(kind, "ارسال دستی")
                            m_bg, m_bd, m_fg = t["chip_bg"], t["input_border"], t["text_sec"]

                        mrow.setStyleSheet(
                            f"QFrame#ReportMsgRow {{ background-color: {t['input_bg']}; "
                            f"border: 1px solid {t['input_border']}; border-radius: 10px; }}"
                        )
                        ml = QVBoxLayout(mrow)
                        ml.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
                        ml.setContentsMargins(12, 8, 12, 9)
                        ml.setSpacing(6)

                        mh = QHBoxLayout()
                        mh.setSpacing(7)
                        kp = QLabel(k_lbl)
                        kp.setFixedHeight(20)
                        kp.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        kp.setStyleSheet(
                            f"background-color: {m_bg}; border: 1px solid {m_bd}; border-radius: 7px; "
                            f"padding: 0px 8px; font-size: 10px; font-weight: 700; color: {m_fg};"
                        )
                        mh.addWidget(kp)
                        tm = QLabel(to_persian_digits(str(m.get("time") or "")))
                        tm.setStyleSheet(f"border: none; background: transparent; font-size: 10.5px; color: {t['text_muted']};")
                        mh.addWidget(tm)
                        if m.get("pod_name"):
                            pd = QLabel(f"• {m['pod_name']}")
                            pd.setStyleSheet(f"border: none; background: transparent; font-size: 10.5px; color: {t['text_muted']};")
                            mh.addWidget(pd)
                        mh.addStretch(1)
                        cp_btn = QPushButton()
                        cp_btn.setObjectName("GhostIconBtn")
                        cp_btn.setFixedSize(24, 24)
                        cp_btn.setIcon(self._make_icon("copy", t["text_sec"], 13))
                        cp_btn.setToolTip("کپی متن پیام")
                        cp_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                        cp_btn.clicked.connect(lambda _=False, txt=str(m.get("text") or ""): QApplication.clipboard().setText(txt))
                        mh.addWidget(cp_btn)
                        ml.addLayout(mh)

                        body = QLabel(str(m.get("text") or ""))
                        body.setStyleSheet(f"border: none; background: transparent; font-size: 12.5px; color: {t['text']};")
                        body.setWordWrap(True)
                        body.setMinimumHeight(20)
                        body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
                        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                        ml.addWidget(body)
                        mrow.setMinimumHeight(60)
                        cl.addWidget(mrow)
                else:
                    nm = QLabel("در این جلسه پیامی توسط ربات یا کاربر ارسال نشده است.")
                    nm.setObjectName("MiniMeta")
                    cl.addWidget(nm)

                # Key connection events
                events = s.get("events") or []
                if events:
                    cl.addSpacing(4)
                    ev_head = QLabel("رویدادهای ورود و خروج")
                    ev_head.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {t['text_sec']};")
                    cl.addWidget(ev_head)
                    for e in events[-10:]:
                        ev_row = QHBoxLayout()
                        ev_row.setSpacing(6)
                        et = QLabel(to_persian_digits(str(e.get("time") or "")))
                        et.setFixedWidth(58)
                        et.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        et.setStyleSheet(
                            f"background-color: {t['chip_bg']}; border-radius: 6px; "
                            f"padding: 1px 5px; font-size: 10px; color: {t['text_muted']};"
                        )
                        ex = QLabel(str(e.get("text") or ""))
                        ex.setStyleSheet(f"font-size: 11px; color: {t['text_sec']};")
                        ex.setWordWrap(True)
                        ex.setMinimumHeight(18)
                        ev_row.addWidget(et)
                        ev_row.addWidget(ex, 1)
                        cl.addLayout(ev_row)

                # Card footer actions
                foot = QHBoxLayout()
                foot.addStretch(1)
                copy_all = QPushButton(" کپی گزارش جلسه")
                copy_all.setObjectName("GlassBtn")
                copy_all.setFixedHeight(26)
                copy_all.setIcon(self._make_icon("copy", t["text_sec"], 13))
                copy_all.setCursor(Qt.CursorShape.PointingHandCursor)
                copy_all.clicked.connect(lambda _=False, sess=s: self._copy_session_report(sess))
                foot.addWidget(copy_all)

                if not is_active:
                    del_btn = QPushButton(" حذف")
                    del_btn.setObjectName("GlassBtn")
                    del_btn.setFixedHeight(26)
                    del_btn.setIcon(self._make_icon("trash", t["danger_soft"], 13))
                    del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    del_btn.clicked.connect(lambda _=False, x=sid: self._delete_session(x))
                    foot.addWidget(del_btn)
                cl.addLayout(foot)

            self._list_lay.addWidget(card)
