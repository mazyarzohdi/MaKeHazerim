#!/usr/bin/env python3
"""
Adobe Connect Share Pod Media Decoders & Renderers.

Pure-Python / Pillow / pypdfium2 / PyAV helpers (zero Qt dependency) used by
AdobeConnectChatWatcher to decode and render visual content shared by an
instructor in Vadana's Adobe Connect HTML5 rooms:
  - Static images (PNG, JPEG, GIF, WebP, BMP)
  - Shared PDF documents / slides (via pypdfium2, with Adobe Connect memento sync)
  - Whiteboard & image/PDF annotation overlays (WB8 shapes)
  - Live Screen Share binary WebSocket NetStream video frames
    (FLV1 Sorenson H.263, On2 VP6, Flash ScreenVideo v1/v2, H.264/AVC, MJPEG)
"""

from __future__ import annotations

import html
import io
import math
import os
import re
import struct
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

# In PyInstaller frozen builds, explicitly register _MEIPASS/pypdfium2_raw so pdfium.dll loads reliably.
if getattr(sys, "frozen", False):
    _meipass = getattr(sys, "_MEIPASS", "")
    if _meipass:
        for _dll_dir in (os.path.join(_meipass, "pypdfium2_raw"), _meipass):
            if os.path.isdir(_dll_dir):
                try:
                    os.add_dll_directory(_dll_dir)
                except Exception:
                    pass
                if _dll_dir not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = _dll_dir + os.pathsep + os.environ.get("PATH", "")

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

PDFIUM_IMPORT_ERROR = ""
try:
    import pypdfium2 as pdfium  # type: ignore
    HAS_PYPDFIUM2 = True
except Exception as _pdf_exc:
    HAS_PYPDFIUM2 = False
    PDFIUM_IMPORT_ERROR = str(_pdf_exc)

try:
    import av  # type: ignore
    HAS_PYAV = True
except Exception:
    HAS_PYAV = False


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".jfif", ".tif", ".tiff")
PDF_EXTENSIONS = (".pdf",)

# Adobe Connect FLV video codec IDs (lower 4 bits of first video payload byte)
FLV_CODEC_RGB = 0
FLV_CODEC_JPEG = 1
FLV_CODEC_SORENSON_H263 = 2
FLV_CODEC_SCREEN_VIDEO_V1 = 3
FLV_CODEC_ON2_VP6 = 4
FLV_CODEC_ON2_VP6_ALPHA = 5
FLV_CODEC_SCREEN_VIDEO_V2 = 6
FLV_CODEC_H264 = 7

# Adobe Connect binary WebSocket packet types
NS_PKT_AUDIO = 3
NS_PKT_VIDEO = 4


def is_image_filename(name: str) -> bool:
    low = (name or "").strip().lower().split("?", 1)[0]
    return any(low.endswith(ext) for ext in IMAGE_EXTENSIONS)


def is_pdf_filename(name: str) -> bool:
    low = (name or "").strip().lower().split("?", 1)[0]
    return any(low.endswith(ext) for ext in PDF_EXTENSIONS)


def detect_image_mime(raw: bytes) -> Optional[str]:
    if not raw or len(raw) < 8:
        return None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if raw[:4] == b"RIFF" and len(raw) >= 12 and raw[8:12] == b"WEBP":
        return "image/webp"
    if raw[:2] == b"BM":
        return "image/bmp"
    if raw[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    return None


def is_pdf_bytes(raw: bytes) -> bool:
    return bool(raw and len(raw) >= 5 and raw[:5] == b"%PDF-")


def normalize_image_bytes(
    raw: bytes,
    max_dim: int = 2400,
) -> Tuple[bool, bytes, int, int, str]:
    """
    Validate and normalize downloaded image bytes into a Qt-friendly format (PNG/JPEG).
    Returns (ok, out_bytes, width, height, mime).
    """
    if not raw:
        return False, b"", 0, 0, ""

    mime = detect_image_mime(raw)
    if HAS_PIL:
        try:
            with Image.open(io.BytesIO(raw)) as im:
                im.load()
                w, h = im.size
                if w <= 0 or h <= 0:
                    return False, b"", 0, 0, ""
                need_convert = (
                    mime not in ("image/png", "image/jpeg")
                    or im.mode not in ("RGB", "RGBA", "L")
                    or max(w, h) > max_dim
                )
                if not need_convert and mime in ("image/png", "image/jpeg"):
                    return True, raw, w, h, mime

                if max(w, h) > max_dim:
                    scale = max_dim / float(max(w, h))
                    nw = max(1, int(round(w * scale)))
                    nh = max(1, int(round(h * scale)))
                    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
                    w, h = im.size

                has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
                buf = io.BytesIO()
                if has_alpha or mime == "image/png":
                    out_im = im.convert("RGBA") if has_alpha else im.convert("RGB")
                    out_im.save(buf, format="PNG", optimize=True)
                    return True, buf.getvalue(), w, h, "image/png"
                out_im = im.convert("RGB")
                out_im.save(buf, format="JPEG", quality=90)
                return True, buf.getvalue(), w, h, "image/jpeg"
        except Exception:
            return False, b"", 0, 0, ""

    if mime in ("image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"):
        return True, raw, 0, 0, mime
    return False, b"", 0, 0, ""


def parse_pdf_memento(memento: Any) -> Dict[str, str]:
    """Parse Adobe Connect PDF SharedObject memento string '|tPgNum-2|zoom-100|...'."""
    out: Dict[str, str] = {}
    if not isinstance(memento, str) or not memento:
        return out
    for part in memento.split("|"):
        if not part or "-" not in part:
            continue
        k, v = part.split("-", 1)
        if k:
            out[k] = v
    return out


def extract_pdf_page_from_memento(memento: Any, default_page: int = 1) -> int:
    """Return 1-based page number from an Adobe Connect PDF memento string."""
    parsed = parse_pdf_memento(memento)
    for key in ("tPgNum", "pgNum", "page", "currentPage"):
        raw = parsed.get(key)
        if raw is not None:
            try:
                num = int(float(raw))
                # Adobe Connect's tPgNum is 0-indexed (see PDF viewer: Number(tPgNum) + 1)
                if key == "tPgNum":
                    return max(1, num + 1)
                return max(1, num)
            except (TypeError, ValueError):
                pass
    return max(1, int(default_page))


class PdfSlideRenderer:
    """Thread-safe PDF page-to-PNG renderer backed by pypdfium2."""

    def __init__(self, pdf_bytes: bytes, title: str = "") -> None:
        self._pdf_bytes = bytes(pdf_bytes)
        self.title = title or "سند PDF"
        self._lock = threading.Lock()
        self._doc: Any = None
        self._page_count: int = 0
        self.last_error: str = ""
        self._cache: Dict[Tuple[int, int], Tuple[bytes, int, int]] = {}
        self._init_doc()

    def _init_doc(self) -> None:
        if not HAS_PYPDFIUM2:
            self.last_error = PDFIUM_IMPORT_ERROR or "pypdfium2 unavailable"
            return
        if not self._pdf_bytes:
            self.last_error = "empty PDF data"
            return
        try:
            self._doc = pdfium.PdfDocument(self._pdf_bytes)
            self._page_count = len(self._doc)
            if self._page_count <= 0:
                self.last_error = "PDF has 0 pages"
        except Exception as exc:
            self._doc = None
            self._page_count = 0
            self.last_error = str(exc)

    @property
    def available(self) -> bool:
        return self._doc is not None and self._page_count > 0

    @property
    def page_count(self) -> int:
        return self._page_count

    @property
    def raw_pdf_bytes(self) -> bytes:
        return self._pdf_bytes

    def render_page(self, page_1based: int, max_width: int = 1600) -> Tuple[bool, bytes, int, int, int]:
        """
        Render a 1-based page of the PDF to crisp PNG bytes.
        Returns (ok, png_bytes, width, height, total_pages).
        """
        with self._lock:
            if not self.available:
                return False, b"", 0, 0, 0
            idx = max(0, min(self._page_count - 1, int(page_1based) - 1))
            cache_key = (idx, max_width)
            cached = self._cache.get(cache_key)
            if cached is not None:
                return True, cached[0], cached[1], cached[2], self._page_count

            try:
                page = self._doc[idx]
                pw, ph = page.get_size()
                scale = 2.0
                if pw > 0:
                    scale = min(2.5, max(1.0, float(max_width) / float(pw)))
                bitmap = page.render(scale=scale)
                pil_img = bitmap.to_pil()
                if pil_img.mode != "RGB":
                    pil_img = pil_img.convert("RGB")
                w, h = pil_img.size
                buf = io.BytesIO()
                pil_img.save(buf, format="PNG", optimize=True)
                png_bytes = buf.getvalue()
                try:
                    bitmap.close()
                except Exception:
                    pass
                try:
                    page.close()
                except Exception:
                    pass
                # Bounded LRU-ish cache (at most 12 rendered pages per PDF)
                if len(self._cache) >= 12:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[cache_key] = (png_bytes, w, h)
                return True, png_bytes, w, h, self._page_count
            except Exception:
                return False, b"", 0, 0, self._page_count

    def close(self) -> None:
        with self._lock:
            self._cache.clear()
            if self._doc is not None:
                try:
                    self._doc.close()
                except Exception:
                    pass
                self._doc = None


def _parse_ac_color(val: Any, default: Tuple[int, int, int] = (30, 41, 59)) -> Tuple[int, int, int]:
    """Convert Adobe Connect integer/hex color (e.g. 0xFF0000 or '#ff0000' or 16711680) to RGB."""
    if val is None:
        return default
    if isinstance(val, (int, float)):
        iv = int(val) & 0xFFFFFF
        return ((iv >> 16) & 0xFF, (iv >> 8) & 0xFF, iv & 0xFF)
    s = str(val).strip()
    if s.startswith("#"):
        s = s[1:]
    elif s.lower().startswith("0x"):
        s = s[2:]
    if len(s) == 6:
        try:
            iv = int(s, 16)
            return ((iv >> 16) & 0xFF, (iv >> 8) & 0xFF, iv & 0xFF)
        except ValueError:
            pass
    try:
        iv = int(float(s)) & 0xFFFFFF
        return ((iv >> 16) & 0xFF, (iv >> 8) & 0xFF, iv & 0xFF)
    except (TypeError, ValueError):
        return default


def _strip_html_tags(text: str) -> str:
    cleaned = re.sub(r"<br\s*/?>", "\n", str(text or ""), flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    return html.unescape(cleaned).strip()


class WhiteboardCanvasRenderer:
    """Renders Adobe Connect WB8 SharedObject shapes onto a PNG canvas or background image."""

    def __init__(self, width: int = 960, height: int = 720) -> None:
        self.base_w = 800.0
        self.base_h = 600.0
        self.out_w = max(320, int(width))
        self.out_h = max(240, int(height))
        self._lock = threading.Lock()
        self._shapes: Dict[str, Dict[str, Any]] = {}

    def clear(self) -> None:
        with self._lock:
            self._shapes.clear()

    def set_shape(self, shape_id: str, data: Optional[Dict[str, Any]]) -> None:
        with self._lock:
            if data is None:
                self._shapes.pop(shape_id, None)
            elif isinstance(data, dict):
                self._shapes[shape_id] = dict(data)

    def shape_count(self) -> int:
        with self._lock:
            return len(self._shapes)

    def render(self, background_bytes: Optional[bytes] = None) -> Tuple[bool, bytes, int, int]:
        """Render all current shapes onto either a white board or an underlying image."""
        if not HAS_PIL:
            return False, b"", 0, 0

        with self._lock:
            shapes_copy = list(self._shapes.values())

        try:
            if background_bytes:
                with Image.open(io.BytesIO(background_bytes)) as bg:
                    bg.load()
                    canvas = bg.convert("RGBA")
            else:
                canvas = Image.new("RGBA", (self.out_w, self.out_h), (255, 255, 255, 255))

            w, h = canvas.size
            # Default Adobe Connect whiteboard vector space is 800x600, but expand dynamically
            # if shapes report coordinates outside 800x600 (e.g., overlay over wide slides/PDFs).
            base_w = self.base_w
            base_h = self.base_h
            for sh in shapes_copy:
                try:
                    rx = float(sh.get("x", 0) or 0) + max(0.0, float(sh.get("w", sh.get("width", 0)) or 0))
                    ry = float(sh.get("y", 0) or 0) + max(0.0, float(sh.get("h", sh.get("height", 0)) or 0))
                    if rx > base_w:
                        base_w = rx
                    if ry > base_h:
                        base_h = ry
                except (TypeError, ValueError):
                    pass

            sx = float(w) / max(1.0, base_w)
            sy = float(h) / max(1.0, base_h)
            overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay, "RGBA")

            def _draw_arrowhead(tip_x: float, tip_y: float, from_x: float, from_y: float, color_rgba: Tuple[int, int, int, int], width_px: int) -> None:
                ang = math.atan2(tip_y - from_y, tip_x - from_x)
                head_len = max(10.0, width_px * 3.4)
                spread = math.pi / 6.5
                p1 = (tip_x - head_len * math.cos(ang - spread), tip_y - head_len * math.sin(ang - spread))
                p2 = (tip_x - head_len * math.cos(ang + spread), tip_y - head_len * math.sin(ang + spread))
                draw.polygon([(tip_x, tip_y), p1, p2], fill=color_rgba)

            shapes_copy.sort(key=lambda d: float(d.get("depth", 0) or 0))
            for sh in shapes_copy:
                stype = str(sh.get("type") or "").strip().lower()
                x = float(sh.get("x", 0) or 0) * sx
                y = float(sh.get("y", 0) or 0) * sy
                raw_w = float(sh.get("w", sh.get("width", 0)) or 0)
                raw_h = float(sh.get("h", sh.get("height", 0)) or 0)
                sw = raw_w * sx
                sh_h = raw_h * sy
                alpha_raw = sh.get("alpha", 1.0)
                try:
                    alpha_f = float(alpha_raw)
                    if alpha_f > 1.0:
                        alpha_f = min(1.0, alpha_f / 100.0)
                except (TypeError, ValueError):
                    alpha_f = 1.0
                # Adobe Connect HTML5 renders PENCIL ("newpencil") / highlighter semi-transparently
                if stype == "newpencil" and alpha_f > 0.5:
                    alpha_f = 0.42
                elif stype == "marker" and alpha_f >= 0.99:
                    alpha_f = 0.45
                alpha = max(15, min(255, int(round(alpha_f * 255))))
                stroke_rgb = _parse_ac_color(sh.get("strokeCol"), (220, 38, 38))
                fill_col_raw = sh.get("fillCol")
                has_fill = fill_col_raw is not None and str(fill_col_raw).strip() not in ("", "-1", "none", "transparent")
                fill_rgb = _parse_ac_color(fill_col_raw, (255, 255, 255)) if has_fill else None
                try:
                    lw = max(1, int(round(float(sh.get("strokeWeight", 2) or 2) * max(sx, sy))))
                except (TypeError, ValueError):
                    lw = 2

                pts = sh.get("pts")
                if isinstance(pts, (list, tuple)) and len(pts) >= 2:
                    raw_pairs: List[Tuple[float, float]] = []
                    # pts can be list of {x, y} dicts (standard Adobe Connect WB8) or flat [x0, y0, ...]
                    if isinstance(pts[0], dict):
                        for pt in pts:
                            if isinstance(pt, dict) and "x" in pt and "y" in pt:
                                try:
                                    raw_pairs.append((float(pt["x"]), float(pt["y"])))
                                except (TypeError, ValueError):
                                    pass
                    else:
                        for i in range(0, len(pts) - 1, 2):
                            try:
                                raw_pairs.append((float(pts[i]), float(pts[i + 1])))
                            except (TypeError, ValueError):
                                pass

                    if raw_pairs:
                        # In official Adobe Connect WB8 HTML5 client, pts are normalized [0..1]
                        # fractions of shape (width, height): x + pt.x * sw, y + pt.y * sh_h!
                        max_abs = max(max(abs(px), abs(py)) for px, py in raw_pairs)
                        is_normalized = (max_abs <= 1.05) and (abs(raw_w) > 2.0 or abs(raw_h) > 2.0)
                        coords: List[Tuple[float, float]] = []
                        if is_normalized:
                            for px, py in raw_pairs:
                                coords.append((x + px * sw, y + py * sh_h))
                        else:
                            for px, py in raw_pairs:
                                coords.append((x + px * sx, y + py * sy))

                        rgba = stroke_rgb + (alpha,)
                        if len(coords) >= 2:
                            draw.line(coords, fill=rgba, width=lw, joint="curve")
                            # Round end caps for crisp pen strokes
                            if lw >= 3:
                                r_cap = lw / 2.0
                                for ex, ey in (coords[0], coords[-1]):
                                    draw.ellipse([ex - r_cap, ey - r_cap, ex + r_cap, ey + r_cap], fill=rgba)
                        elif len(coords) == 1:
                            r_cap = max(2.0, lw / 2.0)
                            cx0, cy0 = coords[0]
                            draw.ellipse([cx0 - r_cap, cy0 - r_cap, cx0 + r_cap, cy0 + r_cap], fill=rgba)
                elif "ellipse" in stype or "circle" in stype:
                    box = [min(x, x + sw), min(y, y + sh_h), max(x, x + sw), max(y, y + sh_h)]
                    draw.ellipse(
                        box,
                        fill=(fill_rgb + (alpha,)) if fill_rgb else None,
                        outline=stroke_rgb + (alpha,),
                        width=lw,
                    )
                elif "rect" in stype:
                    box = [min(x, x + sw), min(y, y + sh_h), max(x, x + sw), max(y, y + sh_h)]
                    if "round" in stype:
                        draw.rounded_rectangle(
                            box,
                            radius=max(4, int(round(10 * sx))),
                            fill=(fill_rgb + (alpha,)) if fill_rgb else None,
                            outline=stroke_rgb + (alpha,),
                            width=lw,
                        )
                    else:
                        draw.rectangle(
                            box,
                            fill=(fill_rgb + (alpha,)) if fill_rgb else None,
                            outline=stroke_rgb + (alpha,),
                            width=lw,
                        )
                elif "line" in stype or "arrow" in stype:
                    if sh.get("basePercentX") is not None and sh.get("headPercentX") is not None:
                        try:
                            bx = x + float(sh.get("basePercentX", 0)) * sw
                            by = y + float(sh.get("basePercentY", 0)) * sh_h
                            hx = x + float(sh.get("headPercentX", 1)) * sw
                            hy = y + float(sh.get("headPercentY", 1)) * sh_h
                        except (TypeError, ValueError):
                            bx, by, hx, hy = x, y, x + sw, y + sh_h
                    else:
                        bx, by, hx, hy = x, y, x + sw, y + sh_h
                    rgba = stroke_rgb + (alpha,)
                    draw.line([(bx, by), (hx, hy)], fill=rgba, width=lw)
                    arrows_mode = str(sh.get("arrows") or "").strip().lower()
                    if "bi" in arrows_mode:
                        _draw_arrowhead(hx, hy, bx, by, rgba, lw)
                        _draw_arrowhead(bx, by, hx, hy, rgba, lw)
                    elif "arrow" in arrows_mode and "no" not in arrows_mode:
                        _draw_arrowhead(hx, hy, bx, by, rgba, lw)

                txt = _strip_html_tags(str(sh.get("text") or sh.get("htmlText") or ""))
                if txt:
                    try:
                        font = ImageFont.truetype("segoeui.ttf", max(12, int(round(16 * sy))))
                    except Exception:
                        font = ImageFont.load_default()
                    draw.text((x + 4, y + 4), txt, fill=stroke_rgb + (255,), font=font)

            merged = Image.alpha_composite(canvas, overlay).convert("RGB")
            buf = io.BytesIO()
            merged.save(buf, format="PNG", optimize=True)
            return True, buf.getvalue(), w, h
        except Exception:
            return False, b"", 0, 0


def parse_ws_binary_ns_packet(raw: bytes) -> Optional[Tuple[int, int, str, bytes]]:
    """
    Parse Adobe Connect HTML5 binary WebSocket NetStream packet:
      byte 0       : packet type (3 = AUDIO_DATA, 4 = VIDEO_DATA)
      bytes 1..5   : big-endian int32 timestamp
      bytes 5..9   : big-endian int32 nsId length
      bytes 9..9+L : ASCII nsId string (e.g. 'nsID_1')
      bytes 9+L..  : raw FLV media tag payload
    Returns (pkt_type, timestamp, ns_id, payload) or None if invalid.
    """
    if not raw or len(raw) < 10:
        return None
    pkt_type = raw[0]
    timestamp, ns_len = struct.unpack(">ii", raw[1:9])
    if ns_len <= 0 or ns_len > 256 or (9 + ns_len) >= len(raw):
        return None
    ns_id = raw[9 : 9 + ns_len].decode("ascii", errors="ignore")
    payload = raw[9 + ns_len :]
    return pkt_type, timestamp, ns_id, payload


class FlvVideoStreamDecoder:
    """
    Decodes Adobe Connect live Screen Share video payloads (FLV VideoTag body)
    into JPEG frames using PyAV (with pure JPEG passthrough for codec=1).
    """

    def __init__(self, max_fps: float = 4.0, max_width: int = 1600, jpeg_quality: int = 84) -> None:
        self.max_fps = max(0.5, float(max_fps))
        self.max_width = max(320, int(max_width))
        self.jpeg_quality = max(50, min(95, int(jpeg_quality)))
        self._codec_id: Optional[int] = None
        self._ctx: Any = None
        self._avc_nal_len_size: int = 4
        self._got_keyframe: bool = False
        self._last_emit_mono: float = 0.0
        self.frames_decoded: int = 0
        self.codec_name: str = ""

    def _ensure_codec(self, codec_id: int) -> bool:
        if self._codec_id == codec_id and self._ctx is not None:
            return True
        if not HAS_PYAV:
            return False

        codec_map = {
            FLV_CODEC_SORENSON_H263: "flv",
            FLV_CODEC_SCREEN_VIDEO_V1: "flashsv",
            FLV_CODEC_ON2_VP6: "vp6f",
            FLV_CODEC_ON2_VP6_ALPHA: "vp6a",
            FLV_CODEC_SCREEN_VIDEO_V2: "flashsv2",
            FLV_CODEC_H264: "h264",
        }
        av_name = codec_map.get(codec_id)
        if not av_name:
            return False

        self.close()
        try:
            ctx = av.CodecContext.create(av_name, "r")
            ctx.thread_type = "AUTO"
            self._ctx = ctx
            self._codec_id = codec_id
            self.codec_name = av_name
            self._got_keyframe = False
            return True
        except Exception:
            self._ctx = None
            self._codec_id = None
            return False

    def _configure_avc_extradata(self, cfg: bytes) -> bool:
        """Configure H.264 decoder with AVCDecoderConfigurationRecord (FLV AVC packet type 0)."""
        if not cfg or len(cfg) < 7 or self._ctx is None:
            return False
        try:
            self._avc_nal_len_size = (cfg[4] & 0x03) + 1
            # Re-open context cleanly with AVCC extradata
            self._ctx = av.CodecContext.create("h264", "r")
            self._ctx.extradata = bytes(cfg)
            self._ctx.open()
            return True
        except Exception:
            return False

    def _avcc_to_annexb(self, body: bytes) -> bytes:
        out = bytearray()
        nlen = self._avc_nal_len_size
        i = 0
        total = len(body)
        while i + nlen <= total:
            sz = int.from_bytes(body[i : i + nlen], "big")
            i += nlen
            if sz <= 0 or i + sz > total:
                break
            out.extend(b"\x00\x00\x00\x01")
            out.extend(body[i : i + sz])
            i += sz
        return bytes(out)

    def decode_payload(self, payload: bytes) -> Optional[Tuple[bytes, int, int, str]]:
        """
        Feed one FLV video tag payload.
        Returns (image_bytes, width, height, mime) when a frame is ready to display,
        or None if throttled / waiting for keyframe / undecodable.
        """
        if not payload or len(payload) < 2:
            return None

        fmt_byte = payload[0]
        codec_id = fmt_byte & 0x0F
        frame_type = (fmt_byte & 0xF0) >> 4
        is_keyframe = frame_type == 1

        # Direct JPEG codec (no PyAV required)
        if codec_id == FLV_CODEC_JPEG:
            now = time.monotonic()
            if now - self._last_emit_mono < (1.0 / self.max_fps):
                return None
            ok, out_b, w, h, mime = normalize_image_bytes(payload[1:], max_dim=self.max_width)
            if ok:
                self._last_emit_mono = now
                self.frames_decoded += 1
                self.codec_name = "jpeg"
                return out_b, w, h, mime
            return None

        if not self._ensure_codec(codec_id):
            return None

        if codec_id == FLV_CODEC_H264:
            if len(payload) < 5:
                return None
            avc_pkt_type = payload[1]
            if avc_pkt_type == 0:
                self._configure_avc_extradata(payload[5:])
                return None
            if avc_pkt_type != 1:
                return None
            pkt_bytes = payload[5:]
            # If extradata wasn't configured via AVCC, try Annex-B conversion
            if not getattr(self._ctx, "extradata", None):
                pkt_bytes = self._avcc_to_annexb(pkt_bytes)
        else:
            # Wait for first keyframe on inter-frame codecs (FLV1 / VP6 / ScreenVideo)
            if not self._got_keyframe and not is_keyframe:
                return None
            if is_keyframe:
                self._got_keyframe = True
            pkt_bytes = payload[1:]

        if not pkt_bytes:
            return None

        try:
            packet = av.Packet(pkt_bytes)
            frames = self._ctx.decode(packet)
        except Exception:
            return None

        if not frames:
            return None

        self.frames_decoded += len(frames)
        now = time.monotonic()
        if self.frames_decoded > 1 and (now - self._last_emit_mono) < (1.0 / self.max_fps):
            return None

        frame = frames[-1]
        try:
            if HAS_PIL:
                pil_img = frame.to_image()
                if pil_img.mode != "RGB":
                    pil_img = pil_img.convert("RGB")
                w, h = pil_img.size
                if w > self.max_width:
                    nh = max(1, int(round(h * (self.max_width / float(w)))))
                    pil_img = pil_img.resize((self.max_width, nh), Image.Resampling.BILINEAR)
                    w, h = pil_img.size
                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=self.jpeg_quality)
                self._last_emit_mono = now
                return buf.getvalue(), w, h, "image/jpeg"
        except Exception:
            return None
        return None

    def close(self) -> None:
        if self._ctx is not None:
            try:
                self._ctx.close()
            except Exception:
                pass
            self._ctx = None
        self._codec_id = None
        self._got_keyframe = False
