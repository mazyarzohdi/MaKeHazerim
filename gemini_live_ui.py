#!/usr/bin/env python3
"""
Gemini Live Tab UI — Real-Time Voice & Text Assistant (ALWAYS via VPN)

Uses PySide6.QtMultimedia (QAudioSource 16 kHz Int16 mono / QAudioSink 24 kHz Int16 mono)
with zero extra native dependencies, matching the app's unified frosted dark/light
glassmorphism design and green/yellow accent themes.
"""

from __future__ import annotations

import asyncio
import queue
import re
import struct
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QIODevice, QThread, QTimer, Qt, Signal
from PySide6.QtMultimedia import (
    QAudio,
    QAudioDevice,
    QAudioFormat,
    QAudioSink,
    QAudioSource,
    QMediaDevices,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gemini_live import (
    DEFAULT_SYSTEM_INSTRUCTION,
    DEFAULT_THINKING_LEVEL,
    GEMINI_STUDY_TOOL_DECLARATIONS,
    GeminiLiveSessionRunner,
    VpnRouteInfo,
    probe_vpn_route,
)

_MAX_PLAY_BUFFER_BYTES = 24000 * 2 * 30  # ~30s of 24kHz Int16 mono PCM
_MAX_FEED_WIDGETS = 180

_FA_RE = re.compile(r"[\u0600-\u06FF]")
_EN_RE = re.compile(r"[A-Za-z]")


def _is_mostly_ltr(text: str) -> bool:
    return len(_EN_RE.findall(text or "")) > len(_FA_RE.findall(text or "")) * 1.2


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


def _pcm16_level(chunk: bytes) -> int:
    """Return 0..100 RMS-ish level estimate for a 16-bit LE PCM chunk."""
    if len(chunk) < 2:
        return 0
    n = len(chunk) // 2
    step = max(1, n // 128)
    acc = 0.0
    count = 0
    for i in range(0, n, step):
        val = struct.unpack_from("<h", chunk, i * 2)[0]
        acc += val * val
        count += 1
    if count == 0:
        return 0
    rms = (acc / count) ** 0.5
    return max(0, min(100, int((rms / 9000.0) * 100)))


# ---------------------------------------------------------------------- Worker
class GeminiLiveWorker(QThread):
    event_received = Signal(str, dict)

    def __init__(
        self,
        api_key: str,
        model: str,
        voice: str,
        thinking_level: str,
        system_instruction: str,
        require_vpn: bool,
        tool_executor: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    ) -> None:
        super().__init__()
        self.out_q: "queue.Queue[tuple[str, Any]]" = queue.Queue(maxsize=400)
        self._runner = GeminiLiveSessionRunner(
            api_key=api_key,
            model=model,
            voice=voice,
            thinking_level=thinking_level,
            system_instruction=system_instruction,
            require_vpn=require_vpn,
            outgoing_queue=self.out_q,
            on_event=lambda ev, data: self.event_received.emit(ev, data),
            tool_declarations=GEMINI_STUDY_TOOL_DECLARATIONS if tool_executor else None,
            tool_executor=tool_executor,
        )

    def send_audio(self, pcm_bytes: bytes) -> None:
        try:
            self.out_q.put_nowait(("audio", pcm_bytes))
        except queue.Full:
            pass

    def send_text(self, text: str) -> None:
        try:
            self.out_q.put_nowait(("text", text))
        except queue.Full:
            pass

    def send_image(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> None:
        try:
            self.out_q.put_nowait(("image", (bytes(image_bytes), mime_type)))
        except queue.Full:
            pass

    def send_image_and_text(self, image_bytes: bytes, text: str, mime_type: str = "image/jpeg") -> None:
        try:
            self.out_q.put_nowait(("image_and_text", (bytes(image_bytes), mime_type, str(text or ""))))
        except queue.Full:
            pass

    def send_audio_end(self) -> None:
        try:
            self.out_q.put_nowait(("audio_end", None))
        except queue.Full:
            pass

    def request_stop(self) -> None:
        self._runner.request_stop()

    def run(self) -> None:
        try:
            asyncio.run(self._runner.run())
        except Exception as exc:
            try:
                self.event_received.emit("error", {"text": f"خطای غیرمنتظره نشست جمنای: {exc}"})
            except Exception:
                pass


class VpnProbeWorker(QThread):
    """Non-blocking background worker for VPN / proxy route probing."""

    probed = Signal(object)  # VpnRouteInfo

    def run(self) -> None:
        try:
            info = probe_vpn_route()
        except Exception as exc:
            info = VpnRouteInfo(False, "blocked", "", "", f"خطا در بررسی VPN: {exc}")
        self.probed.emit(info)


# ---------------------------------------------------------------------- Tab Widget
class GeminiLiveTabWidget(QWidget):
    """Frosted-glass real-time Gemini Live voice & text conversation panel."""

    open_settings_requested = Signal()
    settings_dirty = Signal()
    state_changed = Signal(str, bool)  # (state, is_connected)

    def __init__(
        self,
        settings: Dict[str, Any],
        theme_getter: Callable[[], Dict[str, Any]],
        icon_factory: Callable[..., Any],
        card_factory: Callable[..., QFrame],
        config_getter: Callable[[], Dict[str, Any]],
        study_tool_executor: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
        exam_image_getter: Optional[Callable[[], Dict[str, Any]]] = None,
        exam_text_getter: Optional[Callable[[], Dict[str, Any]]] = None,
        exam_status_notice_getter: Optional[Callable[[], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._settings = settings
        self._get_theme = theme_getter
        self._make_icon = icon_factory
        self._make_card = card_factory
        self._get_config = config_getter
        self._study_tool_executor = study_tool_executor
        self._exam_image_getter = exam_image_getter
        self._exam_text_getter = exam_text_getter
        self._exam_status_notice_getter = exam_status_notice_getter
        self._pending_prompt: Optional[tuple[str, str]] = None
        self._pending_image_prompt: Optional[tuple[bytes, str, str]] = None

        self._worker: Optional[GeminiLiveWorker] = None
        self._vpn_probe_worker: Optional[VpnProbeWorker] = None
        self._retiring_workers: List[QThread] = []
        self._shutting_down: bool = False
        self._is_connected: bool = False
        self._is_connecting: bool = False
        self._mic_muted: bool = False
        self._spk_muted: bool = False
        self._cur_state: str = "disconnected"
        self._syncing: bool = False
        self._force_compact: bool = False
        self._compact_mode: bool = True

        # Audio I/O
        self._audio_source: Optional[QAudioSource] = None
        self._audio_in_io: Optional[QIODevice] = None
        self._audio_sink: Optional[QAudioSink] = None
        self._audio_out_io: Optional[QIODevice] = None
        self._mic_buffer = bytearray()
        self._play_buf = bytearray()
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(25)
        self._play_timer.timeout.connect(self._drain_playback_buffer)

        # Transcript bubbles
        self._messages: List[Dict[str, str]] = []  # {role: user|model|sys, text: str}
        self._bubble_refs: List[tuple[QFrame, QLabel, QLabel, str]] = []
        self._cur_user_bubble_lbl: Optional[QLabel] = None
        self._cur_model_bubble_lbl: Optional[QLabel] = None
        self._cur_user_text: str = ""
        self._cur_model_text: str = ""
        self._last_vpn_info: Optional[VpnRouteInfo] = None
        self._last_vpn_ok: bool = False
        self._last_vpn_full_text: str = "در حال بررسی VPN..."
        self._last_vpn_short_text: str = "VPN..."

        self._build_ui()
        self._refresh_audio_devices()
        self.apply_theme()

        # Non-blocking periodic VPN route badge refresh when idle (never blocks UI thread)
        self._vpn_timer = QTimer(self)
        self._vpn_timer.setInterval(12000)
        self._vpn_timer.timeout.connect(self._refresh_vpn_pill)
        self._vpn_timer.start()
        QTimer.singleShot(450, self._refresh_vpn_pill)

    # ------------------------------------------------------------------ UI Build
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header Strip inside tab
        hdr_wrap = QWidget()
        hdr_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._hdr_lay = QVBoxLayout(hdr_wrap)
        self._hdr_lay.setContentsMargins(16, 12, 16, 8)
        self._hdr_lay.setSpacing(10)

        top_card = self._make_card(self._get_theme, radius=14)
        self._top_card_lay = QVBoxLayout(top_card)
        self._top_card_lay.setContentsMargins(14, 11, 14, 11)
        self._top_card_lay.setSpacing(9)

        self._ttl_lbl = QLabel("Gemini Live")
        self._ttl_lbl.setObjectName("SectionTitle")

        self._state_pill = QLabel("قطع")
        self._state_pill.setFixedHeight(23)
        self._state_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._analyze_btn = QPushButton("گزارش آزمون‌ها")
        self._analyze_btn.setObjectName("GlassBtn")
        self._analyze_btn.setFixedHeight(28)
        self._analyze_btn.setToolTip("بررسی پاسخ‌های آزمون‌های تکمیل‌شده و ارائه گزارش پیشرفت درسی")
        self._analyze_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._analyze_btn.clicked.connect(
            lambda: self.trigger_prompt(
                "لطفاً با استفاده از ابزارهایت، وضعیت دروس، حضور در کلاس‌ها و پاسخ‌های من در آزمون‌های تکمیل‌شده را بررسی کن "
                "و یک گزارش پیشرفت درسی کامل شامل نقاط قوت، اشتباهات یا سؤالات بی‌پاسخ و برنامه پیشنهادی مطالعه ارائه بده."
            )
        )

        self._vision_btn = QPushButton(" سؤال آزمون")
        self._vision_btn.setObjectName("GlassBtn")
        self._vision_btn.setFixedHeight(28)
        self._vision_btn.setToolTip("استخراج متن سؤال فعال آزمون و گزینه‌ها و ارسال مستقیم به Gemini Live")
        self._vision_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._vision_btn.clicked.connect(self._send_exam_image_clicked)

        self._goto_settings_btn = QPushButton("تنظیم API")
        self._goto_settings_btn.setObjectName("GlassBtn")
        self._goto_settings_btn.setFixedHeight(28)
        self._goto_settings_btn.setToolTip("باز کردن تنظیمات کلید API و مدل Gemini Live")
        self._goto_settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._goto_settings_btn.clicked.connect(self.open_settings_requested.emit)

        self._toggle_btn = QPushButton(" شروع گفتگو")
        self._toggle_btn.setObjectName("GeminiPrimaryBtn")
        self._toggle_btn.setMinimumHeight(32)
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.clicked.connect(self._toggle_session)

        # Audio controls
        self._mic_combo = QComboBox()
        self._mic_combo.setObjectName("GlassCombo")
        self._mic_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._mic_combo.setMinimumContentsLength(6)
        self._mic_combo.setMinimumWidth(0)
        self._mic_combo.setToolTip("انتخاب میکروفون ورودی (می‌توانید CABLE Output را برای شنیدن صدای کلاس انتخاب کنید)")
        self._mic_combo.currentIndexChanged.connect(lambda _: self._emit_dirty())

        self._mic_btn = QPushButton("میکروفون باز")
        self._mic_btn.setObjectName("GlassBtn")
        self._mic_btn.setCheckable(True)
        self._mic_btn.setFixedHeight(30)
        self._mic_btn.setToolTip("بستن یا باز کردن میکروفون ورودی")
        self._mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mic_btn.clicked.connect(self._toggle_mic_mute)

        self._spk_combo = QComboBox()
        self._spk_combo.setObjectName("GlassCombo")
        self._spk_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._spk_combo.setMinimumContentsLength(6)
        self._spk_combo.setMinimumWidth(0)
        self._spk_combo.setToolTip("انتخاب خروجی صدا")
        self._spk_combo.currentIndexChanged.connect(lambda _: self._emit_dirty())

        self._spk_btn = QPushButton("صدا باز")
        self._spk_btn.setObjectName("GlassBtn")
        self._spk_btn.setCheckable(True)
        self._spk_btn.setFixedHeight(30)
        self._spk_btn.setToolTip("بستن یا باز کردن صدای خروجی دستیار")
        self._spk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._spk_btn.clicked.connect(self._toggle_spk_mute)

        self._refresh_dev_btn = QPushButton()
        self._refresh_dev_btn.setObjectName("MiniIconBtn")
        self._refresh_dev_btn.setFixedSize(30, 30)
        self._refresh_dev_btn.setToolTip("تازه‌سازی دستگاه‌های صوتی")
        self._refresh_dev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_dev_btn.clicked.connect(self._refresh_audio_devices)

        # VPN badge + level bar + clear button
        self._vpn_pill = QLabel("VPN...")
        self._vpn_pill.setFixedHeight(22)
        self._vpn_pill.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._vpn_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._lvl_lbl = QLabel("صدا:")
        self._lvl_lbl.setObjectName("MiniMeta")
        self._mic_level = QProgressBar()
        self._mic_level.setRange(0, 100)
        self._mic_level.setValue(0)
        self._mic_level.setTextVisible(False)
        self._mic_level.setFixedHeight(5)
        self._clear_btn = QPushButton("پاک کردن")
        self._clear_btn.setObjectName("GlassBtn")
        self._clear_btn.setFixedHeight(24)
        self._clear_btn.setToolTip("پاک کردن تاریخچه مکالمه نمایش‌داده‌شده")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.clicked.connect(self._clear_transcript)

        self._hdr_lay.addWidget(top_card)
        root.addWidget(hdr_wrap)

        # Transcript scroll area
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._scroll.viewport().setAutoFillBackground(False)

        self._feed_inner = QWidget()
        self._feed_inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._feed_lay = QVBoxLayout(self._feed_inner)
        self._feed_lay.setContentsMargins(16, 10, 16, 10)
        self._feed_lay.setSpacing(9)
        self._feed_lay.addStretch(1)
        self._scroll.setWidget(self._feed_inner)
        root.addWidget(self._scroll, 1)

        # Empty hint
        self._render_empty_hint()

        # Bottom text input bar (same style as main Chat compose bar!)
        comp_wrap = QFrame()
        comp_wrap.setObjectName("ComposeWrap")
        self._comp_wrap_lay = QHBoxLayout(comp_wrap)
        self._comp_wrap_lay.setContentsMargins(16, 10, 16, 12)

        box = self._make_card(self._get_theme, radius=13)
        bl = QHBoxLayout(box)
        bl.setContentsMargins(10, 4, 10, 4)
        bl.setSpacing(6)

        self._text_edit = QLineEdit()
        self._text_edit.setObjectName("ComposeInput")
        self._text_edit.setPlaceholderText("پیام متنی برای Gemini Live (حتی حین گفتگوی صوتی)...")
        self._text_edit.returnPressed.connect(self._send_text)

        self._send_btn = QPushButton()
        self._send_btn.setObjectName("GhostIconBtn")
        self._send_btn.setFixedSize(32, 30)
        self._send_btn.setToolTip("ارسال متن به Gemini Live (Enter)")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._send_text)

        bl.addWidget(self._text_edit, 1)
        bl.addWidget(self._send_btn)
        self._comp_wrap_lay.addWidget(box)
        root.addWidget(comp_wrap)

        self._rebuild_top_controls(compact=True)

    def _detach_top_controls(self) -> None:
        def _drain(lay) -> None:
            while lay.count():
                item = lay.takeAt(0)
                sub = item.layout()
                if sub is not None:
                    _drain(sub)
                    sub.deleteLater()

        _drain(self._top_card_lay)

    def _rebuild_top_controls(self, compact: bool) -> None:
        self._detach_top_controls()
        if compact:
            self._hdr_lay.setContentsMargins(10, 8, 10, 6)
            self._top_card_lay.setContentsMargins(10, 9, 10, 9)
            self._top_card_lay.setSpacing(7)
            self._feed_lay.setContentsMargins(10, 8, 10, 8)
            self._comp_wrap_lay.setContentsMargins(10, 8, 10, 10)

            self._ttl_lbl.hide()
            self._vision_btn.setText(" سؤال")
            self._analyze_btn.setText("گزارش")
            self._goto_settings_btn.setText("API")
            self._clear_btn.setText("پاک")
            self._text_edit.setPlaceholderText("پیام به Gemini Live...")
            self._sync_audio_btn_labels()

            r1 = QHBoxLayout()
            r1.setSpacing(6)
            r1.addWidget(self._state_pill)
            r1.addStretch(1)
            r1.addWidget(self._vision_btn)
            r1.addWidget(self._analyze_btn)
            r1.addWidget(self._goto_settings_btn)
            self._top_card_lay.addLayout(r1)

            self._toggle_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._top_card_lay.addWidget(self._toggle_btn)

            r2 = QHBoxLayout()
            r2.setSpacing(6)
            r2.addWidget(self._mic_combo, 1)
            r2.addWidget(self._mic_btn)
            r2.addWidget(self._refresh_dev_btn)
            self._top_card_lay.addLayout(r2)

            r3 = QHBoxLayout()
            r3.setSpacing(6)
            r3.addWidget(self._spk_combo, 1)
            r3.addWidget(self._spk_btn)
            self._top_card_lay.addLayout(r3)

            r4 = QHBoxLayout()
            r4.setSpacing(6)
            r4.addWidget(self._vpn_pill, 1)
            r4.addWidget(self._clear_btn)
            self._top_card_lay.addLayout(r4)

            r5 = QHBoxLayout()
            r5.setSpacing(6)
            r5.addWidget(self._lvl_lbl)
            r5.addWidget(self._mic_level, 1)
            self._top_card_lay.addLayout(r5)
        else:
            self._hdr_lay.setContentsMargins(16, 12, 16, 8)
            self._top_card_lay.setContentsMargins(14, 11, 14, 11)
            self._top_card_lay.setSpacing(9)
            self._feed_lay.setContentsMargins(16, 10, 16, 10)
            self._comp_wrap_lay.setContentsMargins(16, 10, 16, 12)

            self._ttl_lbl.show()
            self._vision_btn.setText(" سؤال آزمون")
            self._analyze_btn.setText("گزارش آزمون‌ها")
            self._goto_settings_btn.setText("تنظیم API")
            self._clear_btn.setText("پاک کردن")
            self._text_edit.setPlaceholderText("پیام متنی برای Gemini Live (حتی حین گفتگوی صوتی)...")
            self._sync_audio_btn_labels()

            self._toggle_btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            r1 = QHBoxLayout()
            r1.setSpacing(8)
            r1.addWidget(self._ttl_lbl)
            r1.addWidget(self._state_pill)
            r1.addStretch(1)
            r1.addWidget(self._vision_btn)
            r1.addWidget(self._analyze_btn)
            r1.addWidget(self._goto_settings_btn)
            r1.addWidget(self._toggle_btn)
            self._top_card_lay.addLayout(r1)

            r2 = QHBoxLayout()
            r2.setSpacing(8)
            r2.addWidget(self._mic_combo, 1)
            r2.addWidget(self._mic_btn)
            r2.addWidget(self._spk_combo, 1)
            r2.addWidget(self._spk_btn)
            r2.addWidget(self._refresh_dev_btn)
            self._top_card_lay.addLayout(r2)

            r3 = QHBoxLayout()
            r3.setSpacing(8)
            r3.addWidget(self._vpn_pill, 0)
            r3.addWidget(self._lvl_lbl)
            r3.addWidget(self._mic_level, 1)
            r3.addWidget(self._clear_btn)
            self._top_card_lay.addLayout(r3)

        self._apply_vpn_pill_style()
        self._apply_bubble_widths()
        self._apply_empty_hint_style()

    def _sync_audio_btn_labels(self) -> None:
        if self._compact_mode:
            self._mic_btn.setText("میک بسته" if self._mic_muted else "میک باز")
            self._spk_btn.setText("صدا بسته" if self._spk_muted else "صدا باز")
        else:
            self._mic_btn.setText("میکروفون بسته" if self._mic_muted else "میکروفون باز")
            self._spk_btn.setText("صدا بسته" if self._spk_muted else "صدا باز")

    def _apply_bubble_styles(self) -> None:
        t = self._get_theme()
        avail = self._scroll.viewport().width() if hasattr(self, "_scroll") and self._scroll.viewport() is not None else self.width()
        if self._compact_mode:
            lo = 96
            hi = max(160, min(320, (avail - 44) if avail > 180 else 268))
        else:
            lo = 180
            hi = max(220, min(460, (avail - 80) if avail > 260 else 460))
        alive: List[tuple[QFrame, QLabel, QLabel, str]] = []
        for card, hdr, body, role in self._bubble_refs:
            try:
                card.setMinimumWidth(lo)
                card.setMaximumWidth(hi)
                if role == "user":
                    fill, border, title_col = t["b_me_fill"], t["b_me_border"], t["b_sender_me"]
                else:
                    fill, border, title_col = t["b_new_fill"], t["b_new_border"], t["accent_soft"]
                card.setStyleSheet(
                    f"QFrame#GeminiBubble {{ background-color: rgba({fill[0]}, {fill[1]}, {fill[2]}, {fill[3]}); "
                    f"border: 1px solid rgba({border[0]}, {border[1]}, {border[2]}, {border[3]}); border-radius: 13px; }}"
                )
                hdr.setStyleSheet(
                    f"border: none; background: transparent; font-size: 10.5px; font-weight: 700; color: {title_col};"
                )
                body.setStyleSheet(
                    f"border: none; background: transparent; font-size: 12.5px; color: {t['text']};"
                )
                alive.append((card, hdr, body, role))
            except RuntimeError:
                pass
        self._bubble_refs = alive

    def _apply_bubble_widths(self) -> None:
        self._apply_bubble_styles()

    def _apply_empty_hint_style(self) -> None:
        if self._feed_lay.count() > 0:
            item = self._feed_lay.itemAt(0)
            if item and item.widget() and item.widget().objectName() == "GeminiEmptyHint":
                pad = 18 if self._compact_mode else 36
                item.widget().setStyleSheet(
                    f"color: {self._get_theme()['text_muted']}; font-size: 12px; padding: {pad}px;"
                )

    def _update_responsive_mode(self) -> None:
        w = self.width()
        want_compact = self._force_compact or (w > 0 and w < 600) or (w == 0)
        if want_compact != self._compact_mode:
            self._compact_mode = want_compact
            self._rebuild_top_controls(want_compact)
        else:
            self._apply_bubble_widths()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_responsive_mode()

    def set_compact_mode(self, compact: bool) -> None:
        """Switch layout between full tab mode and narrow side-drawer mode."""
        self._force_compact = bool(compact)
        self._update_responsive_mode()

    def focus_input(self) -> None:
        self._text_edit.setFocus()

    @property
    def is_live_connected(self) -> bool:
        return self._is_connected

    @property
    def live_state(self) -> str:
        return self._cur_state

    # ------------------------------------------------------------------ Helpers & Theme
    def collect_settings(self) -> Dict[str, Any]:
        return {
            "gemini_mic_name": str(self._mic_combo.currentData() or ""),
            "gemini_speaker_name": str(self._spk_combo.currentData() or ""),
        }

    def _emit_dirty(self) -> None:
        if not self._syncing:
            self.settings_dirty.emit()

    def _refresh_audio_devices(self) -> None:
        saved_mic = str(self._mic_combo.currentData() or self._settings.get("gemini_mic_name") or "")
        saved_spk = str(self._spk_combo.currentData() or self._settings.get("gemini_speaker_name") or "")
        self._syncing = True
        try:
            self._mic_combo.clear()
            self._mic_combo.addItem("میکروفون پیش‌فرض", "")
            for dev in QMediaDevices.audioInputs():
                self._mic_combo.addItem(dev.description(), dev.description())
            idx = self._mic_combo.findData(saved_mic)
            if idx >= 0:
                self._mic_combo.setCurrentIndex(idx)

            self._spk_combo.clear()
            self._spk_combo.addItem("خروجی پیش‌فرض", "")
            for dev in QMediaDevices.audioOutputs():
                self._spk_combo.addItem(dev.description(), dev.description())
            idx2 = self._spk_combo.findData(saved_spk)
            if idx2 >= 0:
                self._spk_combo.setCurrentIndex(idx2)
        finally:
            self._syncing = False

    def get_cached_vpn_info(self) -> VpnRouteInfo:
        """Return latest background-probed VPN info instantaneously without blocking UI."""
        if self._last_vpn_info is not None:
            return self._last_vpn_info
        return VpnRouteInfo(
            self._last_vpn_ok,
            "tun" if self._last_vpn_ok else "direct",
            self._last_vpn_short_text,
            "",
            self._last_vpn_full_text,
        )

    def _refresh_vpn_pill(self) -> None:
        if self._shutting_down or self._is_connected or self._is_connecting:
            return
        if self._vpn_probe_worker is not None and self._vpn_probe_worker.isRunning():
            return
        w = VpnProbeWorker()
        self._vpn_probe_worker = w
        w.probed.connect(self._on_vpn_probed)
        w.finished.connect(lambda worker=w: self._on_vpn_probe_finished(worker))
        w.start()

    def _on_vpn_probed(self, info: object) -> None:
        if self._shutting_down or not isinstance(info, VpnRouteInfo):
            return
        self._last_vpn_info = info
        if info.via_vpn:
            full_label = f"VPN: {info.adapter_name}" + (f" ({info.local_ip})" if info.local_ip else "")
            short_label = f"VPN: {info.adapter_name}"
        else:
            full_label = "VPN غیرفعال"
            short_label = "VPN غیرفعال"
        self._set_vpn_pill(info.via_vpn, full_label, short_label)

    def _on_vpn_probe_finished(self, worker: VpnProbeWorker) -> None:
        if self._vpn_probe_worker is worker:
            self._vpn_probe_worker = None
        try:
            if worker in self._retiring_workers:
                self._retiring_workers.remove(worker)
        except Exception:
            pass
        worker.deleteLater()

    def _set_vpn_pill(self, ok: bool, text: str, short_text: Optional[str] = None) -> None:
        self._last_vpn_ok = bool(ok)
        self._last_vpn_full_text = text
        self._last_vpn_short_text = short_text if short_text is not None else text
        self._apply_vpn_pill_style()

    def _apply_vpn_pill_style(self) -> None:
        t = self._get_theme()
        if self._last_vpn_ok:
            bg, bd, fg = t["accent_bg"], t["accent_border"], t["accent_soft"]
            prefix = "● "
        else:
            bg, bd, fg = t["danger_bg"], t["danger_border"], t["danger_soft"]
            prefix = "⚠ "
        shown = self._last_vpn_short_text if self._compact_mode else self._last_vpn_full_text
        full = f"{prefix}{shown}"
        if self._compact_mode:
            full = self._vpn_pill.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, 215)
        self._vpn_pill.setText(full)
        self._vpn_pill.setToolTip(self._last_vpn_full_text)
        self._vpn_pill.setContentsMargins(8, 0, 8, 0)
        self._vpn_pill.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {bd}; border-radius: 11px; "
            f"font-size: 10.5px; font-weight: 700; color: {fg};"
        )
        self._vpn_pill.setMinimumWidth(0)
        if not self._compact_mode:
            self._vpn_pill.adjustSize()

    def _update_state_pill(self, state: str, label: str = "") -> None:
        self._cur_state = state
        t = self._get_theme()
        palette = {
            "connected": (t["accent_soft"], "متصل", t["accent_bg"], t["accent_border"]),
            "connecting": (t["warn"], "در حال اتصال", t["warn_bg"], t["warn_border"]),
            "error": (t["danger_soft"], "خطا", t["danger_bg"], t["danger_border"]),
            "disconnected": (t["text_muted"], "قطع", t["btn_bg"], t["btn_border"]),
        }
        fg, default_lbl, bg, bd = palette.get(state, palette["disconnected"])
        self._state_pill.setText(label or default_lbl)
        self._state_pill.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {bd}; border-radius: 11px; "
            f"padding: 0px 10px; font-size: 10.5px; font-weight: 700; color: {fg};"
        )
        self.state_changed.emit(state, self._is_connected)

    def apply_theme(self) -> None:
        t = self._get_theme()
        self._vision_btn.setIcon(self._make_icon("camera", t["accent_soft"], 14))
        self._refresh_dev_btn.setIcon(self._make_icon("refresh", t["text_sec"], 14))
        self._send_btn.setIcon(self._make_icon("send", t["accent_soft"] if self._is_connected else t["text_muted"], 18))

        if self._is_connected or self._is_connecting:
            self._toggle_btn.setStyleSheet(
                f"QPushButton#GeminiPrimaryBtn {{ background-color: {t['danger_bg']}; "
                f"border: 1px solid {t['danger_border']}; border-radius: 10px; "
                f"color: {t['danger_soft']}; font-size: 12px; font-weight: 700; padding: 4px 14px; }}"
            )
            self._toggle_btn.setIcon(self._make_icon("power", t["danger_soft"], 14, 2.0))
        else:
            self._toggle_btn.setStyleSheet(
                f"QPushButton#GeminiPrimaryBtn {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                f"stop:0 {t['nav_active_a']}, stop:1 {t['nav_active_b']}); "
                f"border: 1px solid {t['nav_active_border']}; border-radius: 10px; "
                f"color: {t['nav_active_fg']}; font-size: 12px; font-weight: 700; padding: 4px 14px; }}"
            )
            self._toggle_btn.setIcon(self._make_icon("gemini", t["nav_active_fg"], 15))

        self._mic_level.setStyleSheet(
            f"QProgressBar {{ background-color: {t['input_bg']}; border: none; border-radius: 2px; }}"
            f"QProgressBar::chunk {{ background-color: {t['accent']}; border-radius: 2px; }}"
        )
        self._update_state_pill(self._cur_state)
        self._apply_vpn_pill_style()
        self._apply_bubble_styles()
        self._apply_empty_hint_style()

    # ------------------------------------------------------------------ Session Lifecycle
    def _retire_worker(self, worker: QThread) -> None:
        """Keep a stopping QThread alive until finished so GC never triggers Qt abort()."""
        if worker is None:
            return
        try:
            if isinstance(worker, GeminiLiveWorker):
                worker.event_received.disconnect(self._handle_event)
        except Exception:
            pass
        if worker not in self._retiring_workers:
            self._retiring_workers.append(worker)
        try:
            if hasattr(worker, "request_stop"):
                worker.request_stop()
        except Exception:
            pass
        if not worker.isRunning():
            self._release_retiring_worker(worker)

    def _release_retiring_worker(self, worker: QThread) -> None:
        try:
            if worker in self._retiring_workers:
                self._retiring_workers.remove(worker)
        except Exception:
            pass
        worker.deleteLater()

    def _toggle_session(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._stop_session()
        else:
            self._start_session()

    def _start_session(self) -> None:
        if self._shutting_down:
            return
        cfg = self._get_config()
        api_key = str(cfg.get("api_key") or "").strip()
        if not api_key:
            QMessageBox.information(
                self,
                "کلید API تنظیم نشده",
                "برای شروع گفتگو با Gemini Live ابتدا کلید API جمنای را در تب «ربات و تنظیمات» وارد و ذخیره کنید.",
            )
            self.open_settings_requested.emit()
            return

        if self._worker is not None:
            old_w = self._worker
            self._worker = None
            self._retire_worker(old_w)

        self._is_connecting = True
        self._is_connected = False
        self._toggle_btn.setText(" پایان گفتگو")
        self._update_state_pill("connecting", "در حال اتصال...")
        self.apply_theme()

        w = GeminiLiveWorker(
            api_key=api_key,
            model=str(cfg.get("model") or "gemini-live-1"),
            voice=str(cfg.get("voice") or "Fola"),
            thinking_level=str(cfg.get("thinking_level") or DEFAULT_THINKING_LEVEL),
            system_instruction=str(cfg.get("system_instruction") or DEFAULT_SYSTEM_INSTRUCTION),
            require_vpn=bool(cfg.get("require_vpn", True)),
            tool_executor=self._study_tool_executor,
        )
        self._worker = w
        w.event_received.connect(self._handle_event)
        w.finished.connect(lambda worker=w: self._on_worker_finished(worker))
        w.start()

    def _stop_session(self) -> None:
        self._stop_audio()
        if self._worker is not None:
            self._worker.request_stop()
        self._toggle_btn.setEnabled(False)

    def _on_worker_finished(self, worker: Optional[GeminiLiveWorker] = None) -> None:
        if worker is not None and worker is not self._worker:
            self._release_retiring_worker(worker)
            return
        self._stop_audio()
        self._is_connected = False
        self._is_connecting = False
        self._toggle_btn.setEnabled(True)
        self._toggle_btn.setText(" شروع گفتگو")
        self._mic_level.setValue(0)
        if self._cur_state != "error":
            self._update_state_pill("disconnected")
        else:
            self.state_changed.emit(self._cur_state, False)
        self.apply_theme()
        done_w = self._worker
        self._worker = None
        if done_w is not None:
            self._release_retiring_worker(done_w)

    # ------------------------------------------------------------------ Audio I/O (QtMultimedia)
    def _selected_input_device(self) -> QAudioDevice:
        target = str(self._mic_combo.currentData() or "")
        if target:
            for d in QMediaDevices.audioInputs():
                if d.description() == target:
                    return d
        return QMediaDevices.defaultAudioInput()

    def _selected_output_device(self) -> QAudioDevice:
        target = str(self._spk_combo.currentData() or "")
        if target:
            for d in QMediaDevices.audioOutputs():
                if d.description() == target:
                    return d
        return QMediaDevices.defaultAudioOutput()

    def _start_audio_input(self) -> None:
        self._stop_audio_input()
        try:
            in_fmt = QAudioFormat()
            in_fmt.setSampleRate(16000)
            in_fmt.setChannelCount(1)
            in_fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            in_dev = self._selected_input_device()
            if in_dev.isNull():
                return
            if not in_dev.isFormatSupported(in_fmt):
                pref = in_dev.preferredFormat()
                if pref.sampleFormat() == QAudioFormat.SampleFormat.Int16 and pref.channelCount() == 1:
                    in_fmt = pref
            src = QAudioSource(in_dev, in_fmt, self)
            io_dev = src.start()
            self._audio_source = src
            self._audio_in_io = io_dev
            if io_dev is not None:
                io_dev.readyRead.connect(self._on_mic_ready_read)
        except Exception as exc:
            self._stop_audio_input()
            self._add_sys_note(f"هشدار میکروفون (حالت متنی فعال است): {exc}", is_error=True)

    def _start_audio_output(self) -> None:
        self._stop_audio_output()
        try:
            out_fmt = QAudioFormat()
            out_fmt.setSampleRate(24000)
            out_fmt.setChannelCount(1)
            out_fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            out_dev = self._selected_output_device()
            if out_dev.isNull():
                return
            if not out_dev.isFormatSupported(out_fmt):
                pref = out_dev.preferredFormat()
                if pref.sampleFormat() == QAudioFormat.SampleFormat.Int16 and pref.channelCount() == 1:
                    out_fmt = pref
            sink = QAudioSink(out_dev, out_fmt, self)
            sink.setBufferSize(24000 * 2 * 2)  # ~2s OS buffer
            io_dev = sink.start()
            self._audio_sink = sink
            self._audio_out_io = io_dev
        except Exception as exc:
            self._stop_audio_output()
            self._add_sys_note(f"هشدار بلندگو (خروجی متنی فعال است): {exc}", is_error=True)

    def _start_audio(self) -> None:
        self._start_audio_input()
        self._start_audio_output()

    def _stop_audio_input(self) -> None:
        io_dev = self._audio_in_io
        self._audio_in_io = None
        if io_dev is not None:
            try:
                io_dev.readyRead.disconnect(self._on_mic_ready_read)
            except Exception:
                pass
        src = self._audio_source
        self._audio_source = None
        if src is not None:
            try:
                src.stop()
            except Exception:
                pass
            src.deleteLater()
        self._mic_buffer.clear()

    def _stop_audio_output(self) -> None:
        self._play_timer.stop()
        self._play_buf.clear()
        self._audio_out_io = None
        sink = self._audio_sink
        self._audio_sink = None
        if sink is not None:
            try:
                sink.stop()
            except Exception:
                pass
            sink.deleteLater()

    def _stop_audio(self) -> None:
        self._stop_audio_input()
        self._stop_audio_output()

    def _on_mic_ready_read(self) -> None:
        io_dev = self._audio_in_io
        if io_dev is None or self._worker is None or not self._is_connected:
            return
        try:
            if not io_dev.isOpen():
                return
            data = bytes(io_dev.readAll().data())
        except Exception:
            return
        if not data:
            return
        if self._mic_muted:
            self._mic_level.setValue(0)
            return
        self._mic_level.setValue(_pcm16_level(data))
        self._mic_buffer.extend(data)
        # Send ~100ms chunks (16000 * 2 bytes * 0.1s = 3200 bytes)
        while len(self._mic_buffer) >= 3200:
            chunk = bytes(self._mic_buffer[:3200])
            del self._mic_buffer[:3200]
            self._worker.send_audio(chunk)

    def _play_pcm24(self, pcm: bytes) -> None:
        if self._spk_muted or self._shutting_down or not pcm:
            return
        if self._audio_sink is None or self._audio_out_io is None:
            if self._is_connected:
                self._start_audio_output()
            if self._audio_sink is None or self._audio_out_io is None:
                return
        self._play_buf.extend(pcm)
        if len(self._play_buf) > _MAX_PLAY_BUFFER_BYTES:
            excess = len(self._play_buf) - _MAX_PLAY_BUFFER_BYTES
            excess += excess % 2
            del self._play_buf[:excess]
        self._drain_playback_buffer()
        if self._play_buf and not self._play_timer.isActive():
            self._play_timer.start()

    def _drain_playback_buffer(self) -> None:
        if self._spk_muted or not self._play_buf:
            self._play_timer.stop()
            return
        sink = self._audio_sink
        io_dev = self._audio_out_io
        if sink is None or io_dev is None:
            self._play_timer.stop()
            return
        try:
            if sink.state() == QAudio.State.StoppedState or not io_dev.isOpen():
                self._play_timer.stop()
                return
            free = int(sink.bytesFree())
            if free < 2:
                return
            to_write = min(len(self._play_buf), free)
            to_write -= to_write % 2
            if to_write <= 0:
                return
            written = io_dev.write(bytes(self._play_buf[:to_write]))
            if written and written > 0:
                del self._play_buf[:written]
            if not self._play_buf:
                self._play_timer.stop()
        except Exception:
            self._play_timer.stop()

    def _flush_playback(self) -> None:
        """Safely discard queued audio without calling crash-prone QAudioSink.reset()."""
        self._stop_audio_output()
        if self._is_connected and not self._spk_muted and not self._shutting_down:
            self._start_audio_output()

    def _toggle_mic_mute(self) -> None:
        self._mic_muted = self._mic_btn.isChecked()
        self._sync_audio_btn_labels()
        if self._mic_muted:
            self._mic_level.setValue(0)
            if self._worker is not None and self._is_connected:
                self._worker.send_audio_end()

    def _toggle_spk_mute(self) -> None:
        self._spk_muted = self._spk_btn.isChecked()
        self._sync_audio_btn_labels()
        if self._spk_muted:
            self._flush_playback()

    # ------------------------------------------------------------------ Events & Transcript
    def push_visual_frame(self, jpeg_bytes: bytes, mime_type: str = "image/jpeg") -> None:
        """Silently stream an updated exam frame while Live session is connected."""
        if self._worker is not None and self._is_connected and jpeg_bytes:
            self._worker.send_image(jpeg_bytes, mime_type=mime_type)

    def _append_exam_status_notice(self, prompt_text: str) -> str:
        """Append active exam control toggle notice (selection permission / Auto Approve) at end of prompt."""
        clean = (prompt_text or "").strip()
        if not clean or not callable(self._exam_status_notice_getter):
            return clean
        try:
            notice = str(self._exam_status_notice_getter() or "").strip()
        except Exception:
            notice = ""
        if not notice or notice in clean:
            return clean
        return f"{clean}\n\n{notice}"

    def trigger_image_prompt(
        self,
        jpeg_bytes: bytes,
        prompt_text: str,
        user_label: str = "🖼 ارسال تصویر سؤال آزمون برای بررسی",
        mime_type: str = "image/jpeg",
    ) -> None:
        """Send an image + prompt immediately if connected, or connect first and send once ready."""
        if not jpeg_bytes:
            return
        clean = self._append_exam_status_notice((prompt_text or "").strip())
        if self._worker is not None and self._is_connected:
            self._cur_user_bubble_lbl = None
            self._cur_user_text = ""
            self._add_static_bubble("user", user_label)
            self._worker.send_image_and_text(jpeg_bytes, clean, mime_type=mime_type)
            return
        self._pending_image_prompt = (bytes(jpeg_bytes), clean, user_label)
        if not self._is_connecting:
            self._start_session()

    def _send_exam_image_clicked(self) -> None:
        if callable(self._exam_text_getter):
            t_res = self._exam_text_getter()
            if isinstance(t_res, dict) and t_res.get("ok") and t_res.get("prompt"):
                prompt_txt = str(t_res["prompt"])
                label_txt = str(t_res.get("label") or "📝 ارسال متن سؤال فعلی آزمون و گزینه‌ها")
                emb_bytes = t_res.get("embedded_image_bytes")
                if isinstance(emb_bytes, (bytes, bytearray)) and emb_bytes:
                    self.trigger_image_prompt(bytes(emb_bytes), prompt_txt, user_label=label_txt)
                else:
                    self.trigger_prompt(prompt_txt, user_label=label_txt)
                return

        if not callable(self._exam_image_getter):
            return
        res = self._exam_image_getter()
        if not isinstance(res, dict) or not res.get("ok") or not res.get("jpeg_bytes"):
            err = (res or {}).get("error") if isinstance(res, dict) else "امکان دریافت سؤال آزمون وجود ندارد."
            QMessageBox.warning(self, "دستیار آزمون", str(err))
            return
        label = "🖼 ارسال تصویر صفحه برای بررسی سؤال"
        prompt = (
            "تصویر صفحه نمایش را برایت ارسال کردم. "
            "ابتدا در ذهن خود (بی‌صدا) متن سؤال و تک‌تک گزینه‌ها را با دقت کامل بررسی و بازبینی کن تا ۱۰۰٪ مطمئن شوی، "
            "سپس خیلی کوتاه فقط شماره و متن گزینه صحیح را بگو (بدون توضیح اضافه)."
        )
        self.trigger_image_prompt(bytes(res["jpeg_bytes"]), prompt, user_label=label)

    def trigger_prompt(
        self,
        prompt_text: str,
        user_label: Optional[str] = None,
        append_exam_status: bool = True,
    ) -> None:
        """Send a text prompt immediately if connected, or connect first and send once ready."""
        clean = (prompt_text or "").strip()
        if not clean:
            return
        wire_text = self._append_exam_status_notice(clean) if append_exam_status else clean
        bubble_text = (user_label or clean).strip()
        if self._worker is not None and self._is_connected:
            self._cur_user_bubble_lbl = None
            self._cur_user_text = ""
            self._add_static_bubble("user", bubble_text)
            self._worker.send_text(wire_text)
            return
        self._pending_prompt = (wire_text, bubble_text)
        if not self._is_connecting:
            self._start_session()

    def _handle_event(self, ev: str, payload: Dict[str, Any]) -> None:
        if ev == "vpn_info":
            adapter = str(payload.get("adapter") or "").strip()
            detail = str(payload.get("detail") or "VPN")
            short = f"VPN: {adapter}" if adapter else detail
            self._set_vpn_pill(bool(payload.get("via_vpn")), detail, short)
        elif ev == "status":
            state = str(payload.get("state") or "disconnected")
            label = str(payload.get("text") or "")
            self._is_connected = state == "connected"
            self._is_connecting = state == "connecting"
            self._update_state_pill(state, label)
            if state == "connected":
                self._start_audio()
                self._add_sys_note("گفتگوی صوتی Gemini Live از طریق VPN برقرار شد.")
                self.apply_theme()
                if self._pending_image_prompt is not None and self._worker is not None:
                    img_b, img_p, img_lbl = self._pending_image_prompt
                    self._pending_image_prompt = None
                    self._add_static_bubble("user", img_lbl)
                    self._worker.send_image_and_text(img_b, img_p, mime_type="image/jpeg")
                if self._pending_prompt is not None and self._worker is not None:
                    wire_p, lbl_p = self._pending_prompt
                    self._pending_prompt = None
                    self._add_static_bubble("user", lbl_p)
                    self._worker.send_text(wire_p)
        elif ev == "image_sent":
            src = str(payload.get("source") or "")
            if src == "manual":
                self._add_sys_note("🖼 تصویر زنده برای Gemini Live ارسال شد.")
            elif src:
                self._add_sys_note(f"🖼 تصویر زنده ({src}) برای Gemini Live ارسال شد.")
        elif ev == "tool_called":
            name_map = {
                "get_app_overview": "دریافت وضعیت کلی برنامه",
                "list_accounts": "بررسی لیست اکانت‌های فعال",
                "switch_account": "جابه‌جایی بین اکانت‌ها",
                "navigate_app": "جابه‌جایی در بخش‌های برنامه",
                "update_app_ui_preferences": "تغییر تنظیمات ظاهری و اعلان‌ها",
                "get_live_chat_messages": "خواندن پیام‌های چت زنده",
                "send_chat_message": "ارسال پیام در چت اتاق",
                "clear_live_chat": "پاک کردن صفحه چت",
                "control_room_connection": "کنترل اتصال اتاق و تایمر",
                "get_bot_and_room_settings": "خواندن تنظیمات ربات و اتاق",
                "configure_chat_bot": "تنظیم ربات تکرار و پیام ورود",
                "list_courses_and_schedule": "بررسی لیست دروس و برنامه هفتگی",
                "get_automation_status": "بررسی وضعیت اتوماسیون کلاس‌ها",
                "configure_automation": "تنظیم اتوماسیون کلاس‌ها",
                "list_available_quizzes": "بررسی فهرست آزمون‌ها",
                "get_active_exam_status": "استخراج متن سؤال و وضعیت آزمون",
                "capture_exam_question_image": "گرفتن تصویر زنده سؤال آزمون / صفحه",
                "select_exam_option": "پیشنهاد انتخاب / ثبت گزینه آزمون (نیازمند تأیید)",
                "navigate_exam_question": "درخواست جابه‌جایی سؤال آزمون (نیازمند تأیید)",
                "confirm_exam_action": "اجرای تصمیم کاربر برای گزینه آزمون",
                "scan_available_quizzes": "جستجوی آزمون‌های جدید",
                "get_quiz_history_and_answers": "بررسی پاسخ‌های آزمون‌های تکمیل‌شده",
                "get_bot_reports": "بررسی گزارشات ربات و حضور",
                "get_progress_overview": "جمع‌بندی گزارش پیشرفت درسی",
                "get_system_logs": "خواندن گزارش فنی سیستم",
            }
            fname = str(payload.get("name") or "")
            self._add_sys_note(f"🔎 در حال {name_map.get(fname, fname)}...")
        elif ev == "audio_chunk":
            pcm = payload.get("pcm")
            if isinstance(pcm, (bytes, bytearray)):
                self._play_pcm24(bytes(pcm))
        elif ev == "interrupted":
            self._flush_playback()
            self._cur_model_bubble_lbl = None
            self._cur_model_text = ""
        elif ev == "user_transcript":
            self._append_stream_bubble("user", str(payload.get("text") or ""))
        elif ev == "model_transcript":
            self._append_stream_bubble("model", str(payload.get("text") or ""))
        elif ev == "turn_complete":
            self._cur_user_bubble_lbl = None
            self._cur_user_text = ""
            self._cur_model_bubble_lbl = None
            self._cur_model_text = ""
        elif ev == "info":
            self._add_sys_note(str(payload.get("text") or ""))
        elif ev == "error":
            self._add_sys_note(f"خطا: {payload.get('text', '')}", is_error=True)

    def _send_text(self) -> None:
        txt = self._text_edit.text().strip()
        if not txt:
            return
        if self._worker is None or not self._is_connected:
            QMessageBox.information(self, "متصل نیستید", "ابتدا روی «شروع گفتگو» بزنید تا به Gemini Live متصل شوید.")
            return
        self._text_edit.clear()
        self._cur_user_bubble_lbl = None
        self._cur_user_text = ""
        self._add_static_bubble("user", txt)
        self._worker.send_text(self._append_exam_status_notice(txt))

    def _clear_empty_hint(self) -> None:
        if self._feed_lay.count() > 0:
            item = self._feed_lay.itemAt(0)
            if item and item.widget() and item.widget().objectName() == "GeminiEmptyHint":
                w = self._feed_lay.takeAt(0).widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()

    def _render_empty_hint(self) -> None:
        _clear_vbox(self._feed_lay)
        self._feed_lay.addStretch(1)
        hint = QLabel(
            "گفتگوی صوتی و متنی زنده با Gemini Live\n"
            "• تمام ترافیک این بخش فقط از طریق VPN عبور می‌کند.\n"
            "• کلید API را در تب «ربات و تنظیمات» وارد و ذخیره کنید.\n"
            "• برای شنیدن و ترجمه صدای کلاس می‌توانید میکروفون را روی CABLE Output بگذارید."
        )
        hint.setObjectName("GeminiEmptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        pad = 18 if self._compact_mode else 36
        hint.setStyleSheet(f"color: {self._get_theme()['text_muted']}; font-size: 12px; padding: {pad}px;")
        self._feed_lay.insertWidget(0, hint)

    def _clear_transcript(self) -> None:
        self._messages.clear()
        self._bubble_refs.clear()
        self._cur_user_bubble_lbl = None
        self._cur_model_bubble_lbl = None
        self._cur_user_text = ""
        self._cur_model_text = ""
        self._render_empty_hint()

    def _scroll_bottom(self) -> None:
        QTimer.singleShot(20, lambda: self._scroll.verticalScrollBar().setValue(self._scroll.verticalScrollBar().maximum()))

    def _trim_feed_widgets(self) -> None:
        # Keep the trailing stretch item; trim oldest feed rows beyond _MAX_FEED_WIDGETS
        while self._feed_lay.count() - 1 > _MAX_FEED_WIDGETS:
            item = self._feed_lay.takeAt(0)
            if item is None:
                break
            w = item.widget()
            if w is not None:
                self._bubble_refs = [ref for ref in self._bubble_refs if ref[0].parent() is not w]
                if self._cur_user_bubble_lbl is not None and w.isAncestorOf(self._cur_user_bubble_lbl):
                    self._cur_user_bubble_lbl = None
                if self._cur_model_bubble_lbl is not None and w.isAncestorOf(self._cur_model_bubble_lbl):
                    self._cur_model_bubble_lbl = None
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _make_bubble(self, role: str, text: str) -> QLabel:
        self._clear_empty_hint()
        t = self._get_theme()
        row = QWidget()
        row.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)

        card = QFrame()
        card.setObjectName("GeminiBubble")
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        lo, hi = (100, 268) if self._compact_mode else (200, 460)
        card.setMinimumWidth(lo)
        card.setMaximumWidth(hi)
        if role == "user":
            fill, border, title_txt, title_col = t["b_me_fill"], t["b_me_border"], "شما", t["b_sender_me"]
        else:
            fill, border, title_txt, title_col = t["b_new_fill"], t["b_new_border"], "Gemini Live", t["accent_soft"]

        card.setStyleSheet(
            f"QFrame#GeminiBubble {{ background-color: rgba({fill[0]}, {fill[1]}, {fill[2]}, {fill[3]}); "
            f"border: 1px solid rgba({border[0]}, {border[1]}, {border[2]}, {border[3]}); border-radius: 13px; }}"
        )
        cl = QVBoxLayout(card)
        cl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        cl.setContentsMargins(13, 8, 13, 9)
        cl.setSpacing(4)

        hdr = QLabel(title_txt)
        hdr.setFixedHeight(16)
        hdr.setStyleSheet(f"border: none; background: transparent; font-size: 10.5px; font-weight: 700; color: {title_col};")
        cl.addWidget(hdr)

        body = QLabel(text)
        body.setWordWrap(True)
        body.setMinimumHeight(18)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ltr = _is_mostly_ltr(text)
        body.setLayoutDirection(Qt.LayoutDirection.LeftToRight if ltr else Qt.LayoutDirection.RightToLeft)
        body.setAlignment(Qt.AlignmentFlag.AlignLeft if ltr else Qt.AlignmentFlag.AlignRight)
        body.setStyleSheet(f"border: none; background: transparent; font-size: 12.5px; color: {t['text']};")
        cl.addWidget(body)
        self._bubble_refs.append((card, hdr, body, role))

        if role == "user":
            rl.addWidget(card)
            rl.addStretch(1)
        else:
            rl.addStretch(1)
            rl.addWidget(card)

        insert_pos = max(0, self._feed_lay.count() - 1)
        self._feed_lay.insertWidget(insert_pos, row)
        self._trim_feed_widgets()
        self._scroll_bottom()
        return body

    def _add_static_bubble(self, role: str, text: str) -> None:
        self._make_bubble(role, text)

    def _append_stream_bubble(self, role: str, chunk: str) -> None:
        if not chunk:
            return
        if role == "user":
            if self._cur_user_bubble_lbl is None:
                self._cur_user_text = chunk
                self._cur_user_bubble_lbl = self._make_bubble("user", self._cur_user_text)
            else:
                self._cur_user_text += chunk
                self._cur_user_bubble_lbl.setText(self._cur_user_text)
                self._scroll_bottom()
        else:
            if self._cur_model_bubble_lbl is None:
                self._cur_model_text = chunk
                self._cur_model_bubble_lbl = self._make_bubble("model", self._cur_model_text)
            else:
                self._cur_model_text += chunk
                self._cur_model_bubble_lbl.setText(self._cur_model_text)
                self._scroll_bottom()

    def add_system_note(self, text: str, is_error: bool = False) -> None:
        self._add_sys_note(text, is_error=is_error)

    def _add_sys_note(self, text: str, is_error: bool = False) -> None:
        self._clear_empty_hint()
        t = self._get_theme()
        lbl = QLabel(text)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        col = t["danger_soft"] if is_error else t["text_muted"]
        lbl.setStyleSheet(f"font-size: 11px; color: {col}; padding: 3px 8px;")
        insert_pos = max(0, self._feed_lay.count() - 1)
        self._feed_lay.insertWidget(insert_pos, lbl)
        self._trim_feed_widgets()
        self._scroll_bottom()

    def shutdown(self) -> None:
        self._shutting_down = True
        self._vpn_timer.stop()
        self._stop_audio()
        workers: List[QThread] = []
        if self._worker is not None:
            workers.append(self._worker)
        if self._vpn_probe_worker is not None:
            workers.append(self._vpn_probe_worker)
        workers.extend(list(self._retiring_workers))
        for w in workers:
            try:
                if hasattr(w, "request_stop"):
                    w.request_stop()
            except Exception:
                pass
        for w in workers:
            try:
                if w.isRunning():
                    w.wait(2500)
            except Exception:
                pass
