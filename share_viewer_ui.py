#!/usr/bin/env python3
"""
Frosted-glass Shared Images, PDF Slides, Whiteboard & Live Screen Viewer
for MaKeHazerim (Windows Desktop PySide6).

Provides:
  - ShareViewerTabWidget: Dedicated full-featured viewer tab with smooth Fit/Zoom/Pan,
    PDF page controls, live screen snapshot capture, thumbnail history strip,
    Save PNG/JPG, Copy to Clipboard, Pop-out floating window, and Ask Gemini Live.
  - ChatSharePreviewBar: Compact / expandable live shared-image bar embedded directly
    inside the Live Chat tab so students never miss a shared slide or image.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


KIND_META: Dict[str, tuple[str, str]] = {
    "image": ("تصویر", "image"),
    "file_image": ("فایل تصویری", "image"),
    "pdf": ("سند / اسلاید", "report"),
    "screen": ("صفحه زنده", "screen"),
    "screen_snapshot": ("اسنپ‌شات صفحه", "camera"),
    "whiteboard": ("وایت‌بورد", "whiteboard"),
}


def pixmap_from_item(item: Optional[Dict[str, Any]]) -> QPixmap:
    if not isinstance(item, dict):
        return QPixmap()
    cached = item.get("_pixmap")
    if isinstance(cached, QPixmap) and not cached.isNull():
        return cached
    raw = item.get("image_bytes")
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return QPixmap()
    pix = QPixmap()
    if pix.loadFromData(bytes(raw)):
        item["_pixmap"] = pix
        return pix
    return QPixmap()


def sort_gallery_items(items: List[Dict[str, Any]], mode: str = "smart") -> List[Dict[str, Any]]:
    """Return gallery items in a deterministic, clean order.

    - 'smart': chronological order where pages of the same PDF stay neatly sorted ascending (1, 2, 3...)
    - 'newest': newest received first
    - 'oldest': oldest received first
    """
    if not items:
        return []
    indexed = list(enumerate(items))
    if mode == "newest":
        indexed.sort(
            key=lambda pair: (
                int(pair[1].get("seq") or pair[0]),
                int(pair[1].get("received_at_ms") or 0),
                pair[0],
            ),
            reverse=True,
        )
        return [it for _, it in indexed]
    if mode == "oldest":
        indexed.sort(
            key=lambda pair: (
                int(pair[1].get("seq") or pair[0]),
                int(pair[1].get("received_at_ms") or 0),
                pair[0],
            )
        )
        return [it for _, it in indexed]

    # 'smart': group PDF pages of the same document at the document's first arrival seq, ordered by page_num
    doc_first_seq: Dict[str, int] = {}
    for idx, it in indexed:
        seq = int(it.get("seq") or idx)
        if it.get("kind") == "pdf" and it.get("ct_id"):
            dkey = f"{it.get('pod_id', '')}:{it.get('ct_id', '')}"
            if dkey not in doc_first_seq or seq < doc_first_seq[dkey]:
                doc_first_seq[dkey] = seq

    def _smart_key(pair: tuple[int, Dict[str, Any]]) -> tuple[int, int, int]:
        idx, it = pair
        seq = int(it.get("seq") or idx)
        if it.get("kind") == "pdf" and it.get("ct_id"):
            dkey = f"{it.get('pod_id', '')}:{it.get('ct_id', '')}"
            return (doc_first_seq.get(dkey, seq), int(it.get("page_num") or 0), seq)
        return (seq, 0, idx)

    indexed.sort(key=_smart_key)
    return [it for _, it in indexed]


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\r\n\t]+', "_", str(name or "").strip()).strip("._ ")
    return cleaned[:64] or "shared_image"


class InteractiveImageCanvas(QScrollArea):
    """Smooth Fit/Zoom/Pan image display canvas with double-click fit toggle and context menu."""

    zoom_changed = Signal(float, bool)  # (zoom_factor, is_fit_mode)
    copy_requested = Signal()
    save_requested = Signal()
    gemini_requested = Signal()
    popout_requested = Signal()

    def __init__(self, theme_getter: Callable[[], Dict[str, Any]], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._t = theme_getter
        self._pixmap = QPixmap()
        self._fit_mode: bool = True
        self._zoom: float = 1.0
        self._panning: bool = False
        self._pan_start = QPoint()
        self._h_start = 0
        self._v_start = 0

        self.setWidgetResizable(False)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.viewport().setAutoFillBackground(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        self._img_label = QLabel()
        self._img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_label.setStyleSheet("background: transparent; border: none;")
        self.setWidget(self._img_label)

    def has_image(self) -> bool:
        return not self._pixmap.isNull()

    def current_pixmap(self) -> QPixmap:
        return self._pixmap

    def set_pixmap(self, pix: QPixmap, *, preserve_zoom: bool = False) -> None:
        self._pixmap = pix if (pix is not None and not pix.isNull()) else QPixmap()
        if not preserve_zoom:
            self._fit_mode = True
            self._zoom = 1.0
        self._render()

    def set_fit_mode(self) -> None:
        self._fit_mode = True
        self._render()

    def set_zoom(self, factor: float) -> None:
        self._fit_mode = False
        self._zoom = max(0.2, min(4.0, float(factor)))
        self._render()

    def zoom_step(self, delta: float) -> None:
        if self._pixmap.isNull():
            return
        base = self._effective_scale() if self._fit_mode else self._zoom
        self.set_zoom(base + delta)

    def _effective_scale(self) -> float:
        if self._pixmap.isNull():
            return 1.0
        vw = max(120, self.viewport().width() - 16)
        vh = max(120, self.viewport().height() - 16)
        pw = max(1, self._pixmap.width())
        ph = max(1, self._pixmap.height())
        if self._fit_mode:
            return min(vw / float(pw), vh / float(ph), 1.5)
        return self._zoom

    def _render(self) -> None:
        if self._pixmap.isNull():
            self._img_label.clear()
            self._img_label.resize(1, 1)
            self.zoom_changed.emit(1.0, True)
            return

        scale = self._effective_scale()
        tw = max(1, int(round(self._pixmap.width() * scale)))
        th = max(1, int(round(self._pixmap.height() * scale)))
        scaled = self._pixmap.scaled(
            tw,
            th,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._img_label.setPixmap(scaled)
        self._img_label.resize(scaled.size())
        self.viewport().setCursor(
            Qt.CursorShape.OpenHandCursor if not self._fit_mode else Qt.CursorShape.ArrowCursor
        )
        self.zoom_changed.emit(scale, self._fit_mode)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._fit_mode and not self._pixmap.isNull():
            self._render()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if not self._pixmap.isNull() and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            delta = 0.15 if event.angleDelta().y() > 0 else -0.15
            self.zoom_step(delta)
            event.accept()
            return
        super().wheelEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._pixmap.isNull() and event.button() == Qt.MouseButton.LeftButton:
            if self._fit_mode:
                self.set_zoom(1.0)
            else:
                self.set_fit_mode()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._fit_mode and event.button() == Qt.MouseButton.LeftButton and not self._pixmap.isNull():
            self._panning = True
            self._pan_start = event.position().toPoint()
            self._h_start = self.horizontalScrollBar().value()
            self._v_start = self.verticalScrollBar().value()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._panning:
            delta = event.position().toPoint() - self._pan_start
            self.horizontalScrollBar().setValue(self._h_start - delta.x())
            self.verticalScrollBar().setValue(self._v_start - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._panning:
            self._panning = False
            self.viewport().setCursor(
                Qt.CursorShape.OpenHandCursor if not self._fit_mode else Qt.CursorShape.ArrowCursor
            )
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _show_context_menu(self, pos: QPoint) -> None:
        if self._pixmap.isNull():
            return
        menu = QMenu(self)
        menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        a_copy = menu.addAction("کپی تصویر در کلیپ‌بورد")
        a_save = menu.addAction("ذخیره تصویر...")
        a_gem = menu.addAction("پرسش از Gemini Live درباره این تصویر")
        menu.addSeparator()
        a_fit = menu.addAction("تناسب با کادر (Fit)")
        a_100 = menu.addAction("بزرگنمایی ۱۰۰٪")
        a_pop = menu.addAction("باز کردن در پنجره جدا")
        chosen = menu.exec(self.mapToGlobal(pos))
        if chosen == a_copy:
            self.copy_requested.emit()
        elif chosen == a_save:
            self.save_requested.emit()
        elif chosen == a_gem:
            self.gemini_requested.emit()
        elif chosen == a_fit:
            self.set_fit_mode()
        elif chosen == a_100:
            self.set_zoom(1.0)
        elif chosen == a_pop:
            self.popout_requested.emit()


class SharedImagePopoutDialog(QDialog):
    """Floating resizable window for viewing a shared image or live professor screen with gallery navigation."""

    prev_requested = Signal()
    next_requested = Signal()

    def __init__(
        self,
        theme_getter: Callable[[], Dict[str, Any]],
        title: str,
        pixmap: QPixmap,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._t = theme_getter
        self.setWindowTitle(title or "پیش‌نمایش تصویر کلاس")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(960, 640)
        self.setMinimumSize(460, 320)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._btn_prev = QPushButton("› قبلی")
        self._btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_prev.clicked.connect(self.prev_requested.emit)
        self._pos_lbl = QLabel("")
        self._pos_lbl.setStyleSheet("font-size: 11.5px; font-weight: 700;")
        self._btn_next = QPushButton("بعدی ‹")
        self._btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_next.clicked.connect(self.next_requested.emit)
        bar.addWidget(self._btn_prev)
        bar.addWidget(self._pos_lbl)
        bar.addWidget(self._btn_next)

        self._title_lbl = QLabel(title or "تصویر اشتراکی")
        self._title_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        bar.addWidget(self._title_lbl, 1)

        self._ontop_btn = QPushButton("همیشه رو")
        self._ontop_btn.setCheckable(True)
        self._ontop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ontop_btn.toggled.connect(self._toggle_ontop)
        bar.addWidget(self._ontop_btn)

        btn_fit = QPushButton("تناسب")
        btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_z_in = QPushButton("+")
        btn_z_in.setFixedWidth(30)
        btn_z_in.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_z_out = QPushButton("−")
        btn_z_out.setFixedWidth(30)
        btn_z_out.setCursor(Qt.CursorShape.PointingHandCursor)
        bar.addWidget(btn_z_out)
        bar.addWidget(btn_fit)
        bar.addWidget(btn_z_in)
        lay.addLayout(bar)

        self.canvas = InteractiveImageCanvas(self._t, self)
        self.canvas.set_pixmap(pixmap)
        lay.addWidget(self.canvas, 1)

        btn_fit.clicked.connect(self.canvas.set_fit_mode)
        btn_z_in.clicked.connect(lambda: self.canvas.zoom_step(0.2))
        btn_z_out.clicked.connect(lambda: self.canvas.zoom_step(-0.2))
        self.apply_theme()

    def update_live_pixmap(
        self,
        title: str,
        pix: QPixmap,
        *,
        preserve_zoom: bool = True,
        index: int = -1,
        total: int = 0,
    ) -> None:
        if title:
            self._title_lbl.setText(title)
            self.setWindowTitle(title)
        self.canvas.set_pixmap(pix, preserve_zoom=preserve_zoom)
        self.update_nav_state(index, total)

    def update_nav_state(self, index: int, total: int) -> None:
        has_multi = total > 1 and 0 <= index < total
        self._btn_prev.setVisible(total > 1)
        self._btn_next.setVisible(total > 1)
        self._pos_lbl.setVisible(total > 1)
        if has_multi:
            self._pos_lbl.setText(f"{index + 1} / {total}")
            self._btn_prev.setEnabled(index > 0)
            self._btn_next.setEnabled(index < total - 1)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Right:
            self.prev_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Left:
            self.next_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _toggle_ontop(self, on: bool) -> None:
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(on))
        self.show()

    def apply_theme(self) -> None:
        t = self._t()
        bg = "#121212" if t.get("text", "").upper() == "#F1F5F9" else "#F8FAFC"
        self.setStyleSheet(
            f"QDialog {{ background-color: {bg}; color: {t['text']}; }}"
            f"QPushButton {{ background-color: {t['btn_bg']}; border: 1px solid {t['btn_border']}; "
            f"border-radius: 8px; padding: 4px 10px; color: {t['text']}; font-size: 11.5px; }}"
            f"QPushButton:hover {{ border-color: {t['accent_soft']}; }}"
            f"QPushButton:checked {{ background-color: {t['accent_bg']}; border-color: {t['accent_border']}; color: {t['accent_soft']}; font-weight: 700; }}"
        )


class ChatSharePreviewBar(QFrame):
    """
    Sleek collapsible shared-image bar embedded at the top of Live Chat.
    Starts compact (single-line strip with thumbnail) and can expand to show a live
    preview right above the chat feed without leaving the Live Chat tab.
    """

    open_full_requested = Signal()
    ask_gemini_requested = Signal()
    save_requested = Signal()
    copy_requested = Signal()

    def __init__(
        self,
        theme_getter: Callable[[], Dict[str, Any]],
        icon_factory: Callable[..., Any],
        card_factory: Any,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._t = theme_getter
        self._icon = icon_factory
        self._card_factory = card_factory
        self._expanded: bool = False
        self._dismissed_id: str = ""
        self._current_item: Optional[Dict[str, Any]] = None

        self.setObjectName("SubStrip")
        self.setVisible(False)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 7, 14, 7)
        root.setSpacing(6)

        self._card = card_factory(self._t, radius=12)
        cl = QVBoxLayout(self._card)
        cl.setContentsMargins(10, 7, 10, 7)
        cl.setSpacing(7)

        # Compact top row
        row = QHBoxLayout()
        row.setSpacing(8)

        self._thumb_lbl = QLabel()
        self._thumb_lbl.setFixedSize(56, 34)
        self._thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._thumb_lbl.setStyleSheet("border-radius: 6px; background: rgba(0,0,0,40);")
        row.addWidget(self._thumb_lbl)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        self._title_lbl = QLabel("تصویر اشتراکی استاد")
        self._title_lbl.setObjectName("CardTitle")
        self._meta_lbl = QLabel("")
        self._meta_lbl.setObjectName("MiniMeta")
        info_col.addWidget(self._title_lbl)
        info_col.addWidget(self._meta_lbl)
        row.addLayout(info_col, 1)

        self._toggle_btn = QPushButton("نمایش اینجا")
        self._toggle_btn.setObjectName("GlassBtn")
        self._toggle_btn.setFixedHeight(26)
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.clicked.connect(self._toggle_expand)
        row.addWidget(self._toggle_btn)

        self._full_btn = QPushButton("نمای کامل")
        self._full_btn.setObjectName("CardActionBtn")
        self._full_btn.setFixedHeight(26)
        self._full_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._full_btn.clicked.connect(self.open_full_requested.emit)
        row.addWidget(self._full_btn)

        self._close_btn = QPushButton()
        self._close_btn.setObjectName("GhostIconBtn")
        self._close_btn.setFixedSize(24, 24)
        self._close_btn.setToolTip("بستن نوار پیش‌نمایش (تصاویر در تب «تصاویر کلاس» باقی می‌مانند)")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self._dismiss_bar)
        row.addWidget(self._close_btn)
        cl.addLayout(row)

        # Expandable inline preview container
        self._preview_wrap = QWidget()
        self._preview_wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._preview_wrap.setVisible(False)
        pl = QVBoxLayout(self._preview_wrap)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.setSpacing(6)

        self._big_preview = QLabel()
        self._big_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._big_preview.setFixedHeight(210)
        self._big_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self._big_preview.setToolTip("برای باز کردن در نمای کامل کلیک کنید")
        self._big_preview.mousePressEvent = lambda _ev: self.open_full_requested.emit()  # type: ignore
        pl.addWidget(self._big_preview)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self._btn_copy = QPushButton("کپی تصویر")
        self._btn_copy.setObjectName("GlassBtn")
        self._btn_copy.setFixedHeight(26)
        self._btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy.clicked.connect(self.copy_requested.emit)

        self._btn_save = QPushButton("ذخیره...")
        self._btn_save.setObjectName("GlassBtn")
        self._btn_save.setFixedHeight(26)
        self._btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_save.clicked.connect(self.save_requested.emit)

        self._btn_gem = QPushButton("پرسش از جمنای")
        self._btn_gem.setObjectName("GlassBtn")
        self._btn_gem.setFixedHeight(26)
        self._btn_gem.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_gem.clicked.connect(self.ask_gemini_requested.emit)

        act_row.addWidget(self._btn_copy)
        act_row.addWidget(self._btn_save)
        act_row.addWidget(self._btn_gem)
        act_row.addStretch(1)
        pl.addLayout(act_row)
        cl.addWidget(self._preview_wrap)

        root.addWidget(self._card)
        self.apply_theme()

    def set_item(self, item: Optional[Dict[str, Any]], *, force_show: bool = False) -> None:
        self._current_item = item
        if item is None:
            self.setVisible(False)
            return
        iid = str(item.get("id") or "")
        if not force_show and iid and iid == self._dismissed_id:
            return
        if force_show:
            self._dismissed_id = ""
        pix = pixmap_from_item(item)
        if pix.isNull():
            self.setVisible(False)
            return

        kind = str(item.get("kind") or "image")
        kind_label = KIND_META.get(kind, ("تصویر", "image"))[0]
        title = str(item.get("title") or "تصویر اشتراکی").strip()
        if len(title) > 42:
            title = title[:41] + "…"
        page_str = ""
        if item.get("page_num") and item.get("page_count"):
            page_str = f" • صفحه {item['page_num']}/{item['page_count']}"
        live_tag = " • LIVE" if item.get("is_live") else ""
        self._title_lbl.setText(title)
        self._meta_lbl.setText(f"{kind_label}{page_str}{live_tag} • {item.get('when_str', '')}")

        self._thumb_lbl.setPixmap(
            pix.scaled(54, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        if self._expanded:
            self._render_big_preview(pix)
        self.setVisible(True)

    def _render_big_preview(self, pix: QPixmap) -> None:
        avail_w = max(320, self.width() - 56)
        self._big_preview.setPixmap(
            pix.scaled(avail_w, 204, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )

    def _toggle_expand(self) -> None:
        self._expanded = not self._expanded
        self._preview_wrap.setVisible(self._expanded)
        self._toggle_btn.setText("جمع کردن" if self._expanded else "نمایش اینجا")
        if self._expanded and self._current_item:
            pix = pixmap_from_item(self._current_item)
            if not pix.isNull():
                self._render_big_preview(pix)

    def _dismiss_bar(self) -> None:
        if self._current_item:
            self._dismissed_id = str(self._current_item.get("id") or "")
        self.setVisible(False)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._expanded and self._current_item:
            pix = pixmap_from_item(self._current_item)
            if not pix.isNull():
                self._render_big_preview(pix)

    def apply_theme(self) -> None:
        t = self._t()
        self._close_btn.setIcon(self._icon("win_close", t["text_sec"], 12))
        self._btn_copy.setIcon(self._icon("copy", t["text_sec"], 13))
        self._btn_save.setIcon(self._icon("export", t["text_sec"], 13))
        self._btn_gem.setIcon(self._icon("gemini", t["accent_soft"], 13))
        self._big_preview.setStyleSheet(
            f"background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; border-radius: 10px;"
        )


class ShareViewerTabWidget(QWidget):
    """
    Full-featured frosted-glass viewer for shared images, PDF slides, whiteboards,
    and live screen shares from Vadana Adobe Connect rooms.
    """

    ask_gemini_requested = Signal(bytes, str)           # (image_bytes, title)
    pdf_page_requested = Signal(str, int)               # (ct_id, page_1based)
    screen_share_toggled = Signal(bool)                 # enabled
    snapshot_requested = Signal()                       # save current live screen frame to gallery
    refresh_requested = Signal()                        # force re-sync/re-fetch active Share Pod
    clear_history_requested = Signal()
    toast_requested = Signal(str, str)                  # (message, kind)

    def __init__(
        self,
        app_dir: Path,
        theme_getter: Callable[[], Dict[str, Any]],
        icon_factory: Callable[..., Any],
        card_factory: Any,
        toggle_factory: Any,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._app_dir = app_dir
        self._t = theme_getter
        self._icon = icon_factory
        self._card_factory = card_factory
        self._toggle_factory = toggle_factory

        self._items: List[Dict[str, Any]] = []
        self._raw_items: List[Dict[str, Any]] = []
        self._active_item: Optional[Dict[str, Any]] = None
        self._active_id: str = ""
        self._latest_id: str = ""
        self._status_info: Dict[str, Any] = {}
        self._account_label: str = ""
        self._follow_instructor: bool = True
        self._sort_mode: str = "smart"  # smart | newest | oldest
        self._popout_dlg: Optional[SharedImagePopoutDialog] = None
        self._thumb_buttons: Dict[str, QPushButton] = {}

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._build_ui()
        self.apply_theme()

    @property
    def follow_instructor(self) -> bool:
        return self._follow_instructor

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # ---- Top Control & Status Card ----
        top_card = self._card_factory(self._t, radius=14)
        tl = QVBoxLayout(top_card)
        tl.setContentsMargins(14, 10, 14, 10)
        tl.setSpacing(8)

        # Row 1: Status pill + Title + Meta + Live Screen Toggle
        r1 = QHBoxLayout()
        r1.setSpacing(8)

        self._kind_pill = QLabel("در انتظار اشتراک‌گذاری")
        self._kind_pill.setFixedHeight(24)
        self._kind_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        r1.addWidget(self._kind_pill)

        self._title_lbl = QLabel("هنوز تصویری از سمت استاد دریافت نشده است")
        self._title_lbl.setObjectName("SectionTitle")
        self._title_lbl.setMinimumWidth(0)
        r1.addWidget(self._title_lbl, 1)

        self._meta_lbl = QLabel("")
        self._meta_lbl.setObjectName("MiniMeta")
        r1.addWidget(self._meta_lbl)

        screen_lbl = QLabel("صفحه زنده")
        screen_lbl.setObjectName("MiniMeta")
        self._screen_toggle = self._toggle_factory(self._t)
        self._screen_toggle.setChecked(True)
        self._screen_toggle.setToolTip("دریافت خودکار استریم زنده صفحه نمایش استاد (Share Screen)")
        self._screen_toggle.toggled.connect(self.screen_share_toggled.emit)
        r1.addSpacing(4)
        r1.addWidget(screen_lbl)
        r1.addWidget(self._screen_toggle)
        tl.addLayout(r1)

        # Row 2: Zoom + Copy / Save / Gemini / Popout (spacious even on compact 900px windows)
        r2 = QHBoxLayout()
        r2.setSpacing(6)

        self._btn_zoom_out = QPushButton("−")
        self._btn_zoom_out.setObjectName("MiniIconBtn")
        self._btn_zoom_out.setFixedSize(28, 28)
        self._btn_zoom_out.setToolTip("کوچک‌نمایی")
        self._btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_step(-0.2))

        self._btn_fit = QPushButton("تناسب")
        self._btn_fit.setObjectName("GlassBtn")
        self._btn_fit.setFixedHeight(28)
        self._btn_fit.setToolTip("تنظیم خودکار تصویر با کادر (دبل‌کلیک روی تصویر)")
        self._btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_fit.clicked.connect(self._on_fit_clicked)

        self._btn_zoom_in = QPushButton("+")
        self._btn_zoom_in.setObjectName("MiniIconBtn")
        self._btn_zoom_in.setFixedSize(28, 28)
        self._btn_zoom_in.setToolTip("بزرگ‌نمایی (یا Ctrl + اسکرول)")
        self._btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_step(0.2))

        r2.addWidget(self._btn_zoom_out)
        r2.addWidget(self._btn_fit)
        r2.addWidget(self._btn_zoom_in)
        r2.addStretch(1)

        self._btn_refresh = QPushButton(" تازه‌سازی")
        self._btn_refresh.setObjectName("GlassBtn")
        self._btn_refresh.setFixedHeight(28)
        self._btn_refresh.setToolTip("بررسی و دریافت مجدد تصویر/PDF فعال کلاس از سرور")
        self._btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_refresh.clicked.connect(self.refresh_requested.emit)

        self._btn_copy = QPushButton(" کپی")
        self._btn_copy.setObjectName("GlassBtn")
        self._btn_copy.setFixedHeight(28)
        self._btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_copy.clicked.connect(self.copy_current_image)

        self._btn_save = QPushButton(" ذخیره")
        self._btn_save.setObjectName("GlassBtn")
        self._btn_save.setFixedHeight(28)
        self._btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_save.clicked.connect(self.save_current_image)

        self._btn_gemini = QPushButton(" جمنای")
        self._btn_gemini.setObjectName("CardActionBtn")
        self._btn_gemini.setFixedHeight(28)
        self._btn_gemini.setToolTip("ارسال این تصویر به دستیار Gemini Live برای توضیح یا حل تمرین")
        self._btn_gemini.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_gemini.clicked.connect(self.ask_gemini_current_image)

        self._btn_popout = QPushButton()
        self._btn_popout.setObjectName("MiniIconBtn")
        self._btn_popout.setFixedSize(28, 28)
        self._btn_popout.setToolTip("باز کردن تصویر در پنجره جداگانه")
        self._btn_popout.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_popout.clicked.connect(self.open_popout)

        r2.addWidget(self._btn_refresh)
        r2.addWidget(self._btn_copy)
        r2.addWidget(self._btn_save)
        r2.addWidget(self._btn_gemini)
        r2.addWidget(self._btn_popout)
        tl.addLayout(r2)
        root.addWidget(top_card)

        # ---- Main Stage Card ----
        stage_card = self._card_factory(self._t, radius=14)
        sl = QVBoxLayout(stage_card)
        sl.setContentsMargins(10, 10, 10, 8)
        sl.setSpacing(6)

        self._empty_box = QWidget()
        self._empty_box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ebl = QVBoxLayout(self._empty_box)
        ebl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ebl.setSpacing(8)
        self._empty_ico = QLabel()
        self._empty_ico.setFixedSize(44, 44)
        self._empty_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title = QLabel("تصویری برای نمایش وجود ندارد")
        self._empty_title.setObjectName("SectionTitle")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_desc = QLabel(
            "به محض اینکه استاد در کلاس وادانا (Adobe Connect) تصویری، فایل PDF/اسلاید،\n"
            "وایت‌بورد یا صفحه نمایش خود را به اشتراک بگذارد، به‌صورت خودکار اینجا دریافت و نمایش داده می‌شود."
        )
        self._empty_desc.setObjectName("EmptyState")
        self._empty_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_desc.setWordWrap(True)
        ebl.addWidget(self._empty_ico, 0, Qt.AlignmentFlag.AlignHCenter)
        ebl.addWidget(self._empty_title)
        ebl.addWidget(self._empty_desc)
        sl.addWidget(self._empty_box, 1)

        self.canvas = InteractiveImageCanvas(self._t, stage_card)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.copy_requested.connect(self.copy_current_image)
        self.canvas.save_requested.connect(self.save_current_image)
        self.canvas.gemini_requested.connect(self.ask_gemini_current_image)
        self.canvas.popout_requested.connect(self.open_popout)
        self.canvas.setVisible(False)
        sl.addWidget(self.canvas, 1)

        # Gallery Prev / Next Navigation Bar (works for ALL images, PDFs, whiteboards & snapshots)
        self._gal_nav = QWidget()
        self._gal_nav.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        gnl = QHBoxLayout(self._gal_nav)
        gnl.setContentsMargins(4, 2, 4, 0)
        gnl.setSpacing(8)

        self._btn_gal_prev = QPushButton("› تصویر قبلی")
        self._btn_gal_prev.setObjectName("GlassBtn")
        self._btn_gal_prev.setFixedHeight(28)
        self._btn_gal_prev.setToolTip("رفتن به تصویر قبلی در گالری (کلید جهت راست ←/→)")
        self._btn_gal_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_gal_prev.clicked.connect(lambda: self.step_gallery(-1))

        self._gal_pos_lbl = QLabel("تصویر ۱ از ۱")
        self._gal_pos_lbl.setObjectName("MiniMeta")
        self._gal_pos_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._gal_pos_lbl.setMinimumWidth(96)

        self._btn_gal_next = QPushButton("تصویر بعدی ‹")
        self._btn_gal_next.setObjectName("GlassBtn")
        self._btn_gal_next.setFixedHeight(28)
        self._btn_gal_next.setToolTip("رفتن به تصویر بعدی در گالری (کلید جهت چپ)")
        self._btn_gal_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_gal_next.clicked.connect(lambda: self.step_gallery(1))

        self._btn_jump_latest = QPushButton("● مشاهده جدیدترین اسلاید")
        self._btn_jump_latest.setObjectName("CardActionBtn")
        self._btn_jump_latest.setFixedHeight(28)
        self._btn_jump_latest.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_jump_latest.clicked.connect(self._jump_to_latest_slide)
        self._btn_jump_latest.setVisible(False)

        gnl.addStretch(1)
        gnl.addWidget(self._btn_gal_prev)
        gnl.addWidget(self._gal_pos_lbl)
        gnl.addWidget(self._btn_gal_next)
        gnl.addWidget(self._btn_jump_latest)
        gnl.addStretch(1)
        self._gal_nav.setVisible(False)
        sl.addWidget(self._gal_nav)

        # Contextual footer deck inside stage card (PDF page switcher / Live Screen Snapshot)
        self._pdf_nav = QWidget()
        self._pdf_nav.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        pnl = QHBoxLayout(self._pdf_nav)
        pnl.setContentsMargins(4, 2, 4, 0)
        pnl.setSpacing(8)
        pnl.addStretch(1)
        self._btn_pdf_prev = QPushButton("› صفحه قبلی PDF")
        self._btn_pdf_prev.setObjectName("GlassBtn")
        self._btn_pdf_prev.setFixedHeight(26)
        self._btn_pdf_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_pdf_prev.clicked.connect(lambda: self._step_pdf(-1))

        self._pdf_page_lbl = QLabel("صفحه ۱ از ۱")
        self._pdf_page_lbl.setObjectName("MiniMeta")
        self._pdf_page_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf_page_lbl.setMinimumWidth(84)

        self._btn_pdf_next = QPushButton("صفحه بعدی PDF ‹")
        self._btn_pdf_next.setObjectName("GlassBtn")
        self._btn_pdf_next.setFixedHeight(26)
        self._btn_pdf_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_pdf_next.clicked.connect(lambda: self._step_pdf(1))

        pnl.addWidget(self._btn_pdf_prev)
        pnl.addWidget(self._pdf_page_lbl)
        pnl.addWidget(self._btn_pdf_next)
        pnl.addStretch(1)
        self._pdf_nav.setVisible(False)
        sl.addWidget(self._pdf_nav)

        self._snap_bar = QWidget()
        self._snap_bar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        sbl = QHBoxLayout(self._snap_bar)
        sbl.setContentsMargins(4, 2, 4, 0)
        sbl.addStretch(1)
        self._btn_snap = QPushButton(" ثبت اسنپ‌شات از صفحه زنده در گالری")
        self._btn_snap.setObjectName("GlassBtn")
        self._btn_snap.setFixedHeight(27)
        self._btn_snap.setToolTip("ذخیره یک تصویر ثابت از لحظه فعلی صفحه نمایش استاد در گالری")
        self._btn_snap.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_snap.clicked.connect(self.snapshot_requested.emit)
        sbl.addWidget(self._btn_snap)
        sbl.addStretch(1)
        self._snap_bar.setVisible(False)
        sl.addWidget(self._snap_bar)

        root.addWidget(stage_card, 1)

        # ---- Bottom Gallery History Card ----
        gal_card = self._card_factory(self._t, radius=14)
        gl = QVBoxLayout(gal_card)
        gl.setContentsMargins(12, 8, 12, 8)
        gl.setSpacing(6)

        gh = QHBoxLayout()
        gh.setSpacing(8)
        self._gal_title = QLabel("گالری تصاویر دریافت‌شده (0)")
        self._gal_title.setObjectName("CardTitle")
        gh.addWidget(self._gal_title, 1)

        self._btn_sort = QPushButton("مرتب‌سازی: هوشمند")
        self._btn_sort.setObjectName("GlassBtn")
        self._btn_sort.setFixedHeight(25)
        self._btn_sort.setToolTip("تغییر ترتیب گالری (هوشمند بر اساس صفحه و زمان / جدیدترین / قدیمی‌ترین)")
        self._btn_sort.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_sort.clicked.connect(self._cycle_sort_mode)
        gh.addWidget(self._btn_sort)

        self._btn_follow = QPushButton("همگام با استاد: روشن")
        self._btn_follow.setObjectName("GlassBtn")
        self._btn_follow.setCheckable(True)
        self._btn_follow.setChecked(True)
        self._btn_follow.setFixedHeight(25)
        self._btn_follow.setToolTip("وقتی روشن است، با آمدن تصویر جدید از استاد به‌طور خودکار به آن منتقل می‌شود.")
        self._btn_follow.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_follow.toggled.connect(self._on_follow_toggled)
        gh.addWidget(self._btn_follow)

        self._btn_clear = QPushButton("پاک کردن گالری")
        self._btn_clear.setObjectName("GlassBtn")
        self._btn_clear.setFixedHeight(25)
        self._btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_clear.clicked.connect(self.clear_history_requested.emit)
        gh.addWidget(self._btn_clear)
        gl.addLayout(gh)

        self._gal_scroll = QScrollArea()
        self._gal_scroll.setWidgetResizable(True)
        self._gal_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._gal_scroll.setFixedHeight(96)
        self._gal_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._gal_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._gal_scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._gal_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._gal_scroll.viewport().setAutoFillBackground(False)

        self._gal_inner = QWidget()
        self._gal_inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._gal_inner.setSizePolicy(QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Fixed)
        self._gal_lay = QHBoxLayout(self._gal_inner)
        self._gal_lay.setContentsMargins(2, 3, 2, 3)
        self._gal_lay.setSpacing(8)
        self._gal_lay.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._gal_scroll.setWidget(self._gal_inner)
        gl.addWidget(self._gal_scroll)
        root.addWidget(gal_card)

        self._sync_action_buttons()

    # ------------------------------------------------------------------ Public API
    def set_screen_share_checked(self, enabled: bool) -> None:
        self._screen_toggle.blockSignals(True)
        self._screen_toggle.setChecked(bool(enabled))
        self._screen_toggle.blockSignals(False)

    def sync_account_state(
        self,
        account_label: str,
        items: List[Dict[str, Any]],
        active_id: str,
        status_info: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Bind viewer completely to one AccountRuntime's isolated shared-images list."""
        self._account_label = account_label
        # Filter out any corrupt/undecodable image entries so valid images are never hidden
        valid_raw = [it for it in (items or []) if not pixmap_from_item(it).isNull()]
        self._raw_items = valid_raw
        self._latest_id = str(valid_raw[-1].get("id") or "") if valid_raw else ""
        self._items = sort_gallery_items(valid_raw, self._sort_mode)
        self._status_info = dict(status_info or {})

        desired_id = str(active_id or "") if self._follow_instructor else (self._active_id or str(active_id or ""))
        chosen: Optional[Dict[str, Any]] = None
        if desired_id:
            for it in self._items:
                if str(it.get("id") or "") == desired_id:
                    chosen = it
                    break
        if chosen is None and self._items:
            chosen = self._items[-1] if self._sort_mode != "newest" else self._items[0]
        self._active_id = str(chosen.get("id") or "") if chosen else ""
        self._active_item = chosen

        self._rebuild_gallery()
        self._display_active_item(preserve_zoom=False)

    def _current_index(self) -> int:
        if not self._items or not self._active_id:
            return -1
        for i, it in enumerate(self._items):
            if str(it.get("id") or "") == self._active_id:
                return i
        return -1

    def step_gallery(self, delta: int) -> None:
        if len(self._items) <= 1:
            return
        idx = self._current_index()
        if idx < 0:
            idx = 0
        nxt = max(0, min(len(self._items) - 1, idx + delta))
        if nxt == idx:
            return
        target_id = str(self._items[nxt].get("id") or "")
        if target_id:
            self.select_item(target_id, user_triggered=True)

    def _cycle_sort_mode(self) -> None:
        order = ("smart", "newest", "oldest")
        labels = {"smart": "مرتب‌سازی: هوشمند", "newest": "مرتب‌سازی: جدیدترین", "oldest": "مرتب‌سازی: قدیمی‌ترین"}
        short_labels = {"smart": "هوشمند", "newest": "جدیدترین", "oldest": "قدیمی‌ترین"}
        nxt = order[(order.index(self._sort_mode) + 1) % len(order)]
        self._sort_mode = nxt
        self._btn_sort.setText(labels[nxt])
        self._items = sort_gallery_items(self._raw_items, self._sort_mode)
        self._rebuild_gallery()
        self._update_gallery_nav()
        self.toast_requested.emit(f"ترتیب نمایش گالری روی «{short_labels[nxt]}» تنظیم شد", "success")

    def _on_follow_toggled(self, checked: bool) -> None:
        self._follow_instructor = bool(checked)
        self._btn_follow.setText("همگام با استاد: روشن" if checked else "همگام با استاد: خاموش")
        if checked and self._latest_id and self._latest_id != self._active_id:
            self.select_item(self._latest_id, user_triggered=False)
        else:
            self._update_gallery_nav()
        self.toast_requested.emit(
            "همگام‌سازی خودکار با اسلاید استاد روشن شد" if checked else "حالت مرور آزاد گالری فعال شد",
            "success" if checked else "info",
        )

    def _jump_to_latest_slide(self) -> None:
        if self._latest_id:
            self._btn_follow.setChecked(True)
            self.select_item(self._latest_id, user_triggered=False)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if len(self._items) > 1:
            if event.key() == Qt.Key.Key_Right:
                self.step_gallery(-1)
                event.accept()
                return
            if event.key() == Qt.Key.Key_Left:
                self.step_gallery(1)
                event.accept()
                return
        super().keyPressEvent(event)

    def update_live_frame(self, item: Dict[str, Any]) -> None:
        """Update canvas smoothly when a new live screen-share frame arrives without rebuilding the gallery."""
        if self._active_item is None or str(self._active_item.get("id") or "") != str(item.get("id") or ""):
            return
        pix = pixmap_from_item(item)
        if pix.isNull():
            return
        self._active_item = item
        self.canvas.set_pixmap(pix, preserve_zoom=True)
        self._update_header_for_item(item)
        if self._popout_dlg is not None and self._popout_dlg.isVisible():
            idx = self._current_index()
            self._popout_dlg.update_live_pixmap(
                str(item.get("title") or "صفحه نمایش زنده"),
                pix,
                preserve_zoom=True,
                index=idx,
                total=len(self._items),
            )

    def select_item(self, item_id: str, *, user_triggered: bool = True) -> None:
        for it in self._items:
            if str(it.get("id") or "") == item_id:
                self._active_id = item_id
                self._active_item = it
                # If user manually browses an older slide, pause auto-follow so live updates don't hijack view
                if user_triggered and self._latest_id and item_id != self._latest_id and self._follow_instructor:
                    self._follow_instructor = False
                    self._btn_follow.blockSignals(True)
                    self._btn_follow.setChecked(False)
                    self._btn_follow.setText("همگام با استاد: خاموش")
                    self._btn_follow.blockSignals(False)
                self._display_active_item(preserve_zoom=False)
                self._refresh_thumb_selection()
                btn = self._thumb_buttons.get(item_id)
                if btn is not None:
                    self._gal_scroll.ensureWidgetVisible(btn, 40, 10)
                if self._popout_dlg is not None and self._popout_dlg.isVisible():
                    pix = pixmap_from_item(it)
                    if not pix.isNull():
                        self._popout_dlg.update_live_pixmap(
                            str(it.get("title") or "تصویر کلاس"),
                            pix,
                            preserve_zoom=False,
                            index=self._current_index(),
                            total=len(self._items),
                        )
                return

    def get_current_image_bytes(self) -> Optional[bytes]:
        if not self._active_item:
            return None
        raw = self._active_item.get("image_bytes")
        return bytes(raw) if isinstance(raw, (bytes, bytearray)) and raw else None

    def get_current_title(self) -> str:
        if not self._active_item:
            return ""
        return str(self._active_item.get("title") or "تصویر کلاس")

    # ------------------------------------------------------------------ Actions
    def _on_fit_clicked(self) -> None:
        if self.canvas._fit_mode:
            self.canvas.set_zoom(1.0)
        else:
            self.canvas.set_fit_mode()

    def _on_zoom_changed(self, scale: float, is_fit: bool) -> None:
        pct = int(round(scale * 100))
        self._btn_fit.setText(f"تناسب ({pct}٪)" if is_fit else f"{pct}٪")

    def _step_pdf(self, delta: int) -> None:
        if not self._active_item or self._active_item.get("kind") != "pdf":
            return
        ct_id = str(self._active_item.get("ct_id") or "")
        cur_p = int(self._active_item.get("page_num") or 1)
        tot_p = int(self._active_item.get("page_count") or 1)
        nxt = max(1, min(tot_p, cur_p + delta))
        if ct_id and nxt != cur_p:
            self.pdf_page_requested.emit(ct_id, nxt)

    def copy_current_image(self) -> None:
        pix = pixmap_from_item(self._active_item)
        if pix.isNull():
            return
        QApplication.clipboard().setPixmap(pix)
        self._meta_lbl.setText("✓ در کلیپ‌بورد کپی شد")

    def save_current_image(self) -> None:
        if not self._active_item:
            return
        pix = pixmap_from_item(self._active_item)
        raw = self.get_current_image_bytes()
        if pix.isNull() and not raw:
            return
        mime = str(self._active_item.get("mime") or "image/png").lower()
        ext = ".jpg" if "jpeg" in mime or "jpg" in mime else ".png"
        stem = _sanitize_filename(self.get_current_title())
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_path = str(self._app_dir / f"{stem}_{ts}{ext}")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره تصویر اشتراک‌گذاری‌شده",
            default_path,
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg)",
        )
        if not path:
            return
        try:
            p = Path(path)
            if p.suffix.lower() in (".jpg", ".jpeg"):
                pix.save(str(p), "JPG", 92)
            else:
                pix.save(str(p), "PNG")
            self._meta_lbl.setText(f"✓ ذخیره شد: {p.name}")
        except Exception as exc:
            QMessageBox.warning(self, "خطا در ذخیره تصویر", str(exc))

    def ask_gemini_current_image(self) -> None:
        raw = self.get_current_image_bytes()
        if not raw:
            return
        self.ask_gemini_requested.emit(raw, self.get_current_title())

    def open_popout(self) -> None:
        pix = pixmap_from_item(self._active_item)
        if pix.isNull():
            return
        title = self.get_current_title()
        if self._popout_dlg is None:
            self._popout_dlg = SharedImagePopoutDialog(self._t, title, pix, self)
            self._popout_dlg.prev_requested.connect(lambda: self.step_gallery(-1))
            self._popout_dlg.next_requested.connect(lambda: self.step_gallery(1))
        self._popout_dlg.update_live_pixmap(
            title,
            pix,
            preserve_zoom=False,
            index=self._current_index(),
            total=len(self._items),
        )
        self._popout_dlg.show()
        self._popout_dlg.raise_()
        self._popout_dlg.activateWindow()

    # ------------------------------------------------------------------ Rendering Helpers
    def _display_active_item(self, *, preserve_zoom: bool) -> None:
        item = self._active_item
        if item is None:
            self.canvas.set_pixmap(QPixmap())
            self.canvas.setVisible(False)
            self._empty_box.setVisible(True)
            st_text = str(self._status_info.get("text") or "").strip()
            st_state = str(self._status_info.get("status") or "").strip()
            if st_state == "loading" and st_text:
                self._kind_pill.setText("در حال دریافت...")
                self._title_lbl.setText(st_text)
            elif st_state == "error" and st_text:
                self._kind_pill.setText("خطا")
                self._title_lbl.setText(st_text)
            elif st_state == "unsupported" and st_text:
                self._kind_pill.setText("محتوای غیرتصویری")
                self._title_lbl.setText(st_text)
            else:
                self._kind_pill.setText("در انتظار اشتراک‌گذاری")
                self._title_lbl.setText("هنوز تصویری از سمت استاد دریافت نشده است")
            self._meta_lbl.setText("")
            self._gal_nav.setVisible(False)
            self._pdf_nav.setVisible(False)
            self._snap_bar.setVisible(False)
            self._sync_action_buttons()
            self._style_kind_pill(st_state or "idle")
            return

        pix = pixmap_from_item(item)
        if pix.isNull():
            # Fallback to another valid gallery item instead of hiding everything
            fallback = next((it for it in self._items if not pixmap_from_item(it).isNull()), None)
            if fallback is not None and fallback is not item:
                self._active_item = fallback
                self._active_id = str(fallback.get("id") or "")
                pix = pixmap_from_item(fallback)
                item = fallback
            else:
                self.canvas.setVisible(False)
                self._empty_box.setVisible(True)
                self._gal_nav.setVisible(False)
                self._sync_action_buttons()
                return

        self._empty_box.setVisible(False)
        self.canvas.setVisible(True)
        self.canvas.set_pixmap(pix, preserve_zoom=preserve_zoom)
        self._update_header_for_item(item)
        self._update_gallery_nav()
        self._sync_action_buttons()

    def _update_gallery_nav(self) -> None:
        total = len(self._items)
        idx = self._current_index()
        show_nav = total > 1 and 0 <= idx < total
        self._gal_nav.setVisible(show_nav)
        if show_nav:
            self._gal_pos_lbl.setText(f"تصویر {idx + 1} از {total}")
            self._btn_gal_prev.setEnabled(idx > 0)
            self._btn_gal_next.setEnabled(idx < total - 1)
            has_newer = bool(self._latest_id and self._latest_id != self._active_id and not self._follow_instructor)
            self._btn_jump_latest.setVisible(has_newer)
        else:
            self._btn_jump_latest.setVisible(False)

    def _update_header_for_item(self, item: Dict[str, Any]) -> None:
        kind = str(item.get("kind") or "image")
        klabel = KIND_META.get(kind, ("تصویر", "image"))[0]
        is_live = bool(item.get("is_live"))
        self._kind_pill.setText(f"● {klabel} (LIVE)" if is_live else klabel)
        self._style_kind_pill("live" if is_live else kind)

        title = str(item.get("title") or "تصویر اشتراکی").strip()
        self._title_lbl.setText(title)

        w = int(item.get("width") or 0)
        h = int(item.get("height") or 0)
        dim = f"{w}×{h}" if (w and h) else ""
        pod_name = str(item.get("pod_name") or "").strip()
        when_s = str(item.get("when_str") or "").strip()
        parts = [p for p in (dim, pod_name, when_s) if p]
        self._meta_lbl.setText(" • ".join(parts))

        is_pdf = kind == "pdf" and int(item.get("page_count") or 0) > 1
        self._pdf_nav.setVisible(is_pdf)
        if is_pdf:
            cur_p = int(item.get("page_num") or 1)
            tot_p = int(item.get("page_count") or 1)
            self._pdf_page_lbl.setText(f"صفحه {cur_p} از {tot_p}")
            self._btn_pdf_prev.setEnabled(cur_p > 1)
            self._btn_pdf_next.setEnabled(cur_p < tot_p)

        self._snap_bar.setVisible(is_live)

    def _sync_action_buttons(self) -> None:
        has_img = self._active_item is not None and not pixmap_from_item(self._active_item).isNull()
        for b in (
            self._btn_zoom_out,
            self._btn_fit,
            self._btn_zoom_in,
            self._btn_copy,
            self._btn_save,
            self._btn_gemini,
            self._btn_popout,
        ):
            b.setEnabled(has_img)
        self._btn_clear.setEnabled(len(self._items) > 0)

    def _clear_gallery_widgets(self) -> None:
        self._thumb_buttons.clear()
        while self._gal_lay.count():
            it = self._gal_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _rebuild_gallery(self) -> None:
        self._clear_gallery_widgets()
        self._gal_title.setText(f"گالری تصاویر دریافت‌شده ({len(self._items)})")
        if not self._items:
            lbl = QLabel("تصاویر و اسلایدهای دریافتی این کلاس به ترتیب اینجا ذخیره می‌شوند.")
            lbl.setObjectName("MiniMeta")
            self._gal_lay.addWidget(lbl)
            self._gal_inner.adjustSize()
            return

        for idx, item in enumerate(self._items):
            iid = str(item.get("id") or "")
            pix = pixmap_from_item(item)
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedSize(130, 80)
            btn.clicked.connect(lambda _=False, x=iid: self.select_item(x, user_triggered=True))

            bl = QVBoxLayout(btn)
            bl.setContentsMargins(5, 5, 5, 4)
            bl.setSpacing(3)

            thumb = QLabel()
            thumb.setFixedSize(118, 48)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            if not pix.isNull():
                thumb.setPixmap(
                    pix.scaled(116, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
            bl.addWidget(thumb)

            short_t = str(item.get("title") or "تصویر").strip()
            if item.get("page_num") and item.get("page_count"):
                short_t = f"ص{item['page_num']}: {short_t}"
            else:
                short_t = f"#{idx + 1} {short_t}"
            if len(short_t) > 17:
                short_t = short_t[:16] + "…"
            cap = QLabel(short_t)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            cap.setStyleSheet("font-size: 10px; background: transparent; border: none;")
            bl.addWidget(cap)

            tip = f"{item.get('title', '')}\n{item.get('pod_name', '')} • {item.get('when_str', '')}"
            btn.setToolTip(tip.strip())
            self._thumb_buttons[iid] = btn
            self._gal_lay.addWidget(btn)

        self._gal_inner.adjustSize()
        self._refresh_thumb_selection()
        sel_btn = self._thumb_buttons.get(self._active_id)
        if sel_btn is not None:
            self._gal_scroll.ensureWidgetVisible(sel_btn, 40, 10)

    def _refresh_thumb_selection(self) -> None:
        t = self._t()
        for iid, btn in self._thumb_buttons.items():
            is_sel = iid == self._active_id
            if is_sel:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {t['accent_bg']}; border: 2px solid {t['accent_soft']}; "
                    f"border-radius: 10px; color: {t['text']}; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {t['input_bg']}; border: 1px solid {t['input_border']}; "
                    f"border-radius: 10px; color: {t['text_sec']}; }}"
                    f"QPushButton:hover {{ border-color: {t['accent_soft']}; background-color: {t['btn_hover']}; }}"
                )

    def _style_kind_pill(self, mode: str) -> None:
        t = self._t()
        if mode == "live":
            bg, bd, fg = t["danger_bg"], t["danger_border"], t["danger_soft"]
        elif mode in ("image", "file_image", "pdf", "whiteboard", "screen_snapshot"):
            bg, bd, fg = t["accent_bg"], t["accent_border"], t["accent_soft"]
        elif mode == "loading":
            bg, bd, fg = t["warn_bg"], t["warn_border"], t["warn"]
        elif mode == "error":
            bg, bd, fg = t["danger_bg"], t["danger_border"], t["danger_soft"]
        else:
            bg, bd, fg = t["btn_bg"], t["btn_border"], t["text_muted"]
        self._kind_pill.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {bd}; border-radius: 11px; "
            f"padding: 0px 10px; font-size: 11px; font-weight: 700; color: {fg};"
        )

    def set_ui_style(self, style: str) -> None:
        """Apply cinema-clean stage styling in Minimalism mode."""
        is_min = str(style).strip().lower() == "minimal"
        t = self._t()
        if is_min:
            is_dark = str(t.get("bg_base", "#0C0E13")).lower().startswith("#0")
            stage_bg = "#080A0E" if is_dark else "#F1F5F9"
            self.canvas.setStyleSheet(f"background-color: {stage_bg}; border-radius: 10px;")
        else:
            self.canvas.setStyleSheet("")
        self.apply_theme()

    def apply_theme(self) -> None:
        t = self._t()
        self._btn_refresh.setIcon(self._icon("refresh", t["text_sec"], 14))
        self._btn_copy.setIcon(self._icon("copy", t["text_sec"], 14))
        self._btn_save.setIcon(self._icon("export", t["text_sec"], 14))
        self._btn_gemini.setIcon(self._icon("gemini", t["accent_soft"], 14))
        self._btn_popout.setIcon(self._icon("screen", t["text_sec"], 15))
        self._btn_snap.setIcon(self._icon("camera", t["accent_soft"], 14))
        self._empty_ico.setPixmap(self._icon("image", t["text_muted"], 40, 1.5).pixmap(40, 40))
        self._refresh_thumb_selection()
        cur_kind = (
            "live"
            if (self._active_item and self._active_item.get("is_live"))
            else (str(self._active_item.get("kind")) if self._active_item else str(self._status_info.get("status") or "idle"))
        )
        self._style_kind_pill(cur_kind)
        if self._popout_dlg is not None:
            self._popout_dlg.apply_theme()

    def shutdown(self) -> None:
        if self._popout_dlg is not None:
            try:
                self._popout_dlg.close()
            except Exception:
                pass
            self._popout_dlg = None
