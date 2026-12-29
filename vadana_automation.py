#!/usr/bin/env python3
"""
Vadamap & Vadana Automation Backend (Direct Interface / VPN Bypass)

Handles:
- Direct HTTP/HTTPS sessions bound to the physical non-VPN network adapter
  (reusing DirectNetworkConfig from chat_watcher.py)
- Accurate Iran Standard Time (Asia/Tehran) synchronization via SNTP / HTTP Date
  and Gregorian -> Jalali (Shamsi) conversion (zero external dependencies)
- Vadamap portal data fetching, caching, unit search, and term selection
- Vadana (Moodle) login, course table parsing, Persian schedule parsing,
  and live Adobe Connect room URL resolution (302 redirect capture)
- Windows DPAPI secret protection for optional local password storage
"""

from __future__ import annotations

import base64
import email.utils
import gzip
import html
import json
import re
import socket
import ssl
import struct
import sys
import threading
import time
import urllib.parse
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
    TEHRAN_TZ: Any = ZoneInfo("Asia/Tehran")
except Exception:
    TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None  # type: ignore

from chat_watcher import DirectNetworkConfig, _unchunk, detect_physical_interface

VADAMAP_HOST = "vadamap.ec.iau.ir"
VADAMAP_DATA_PATH = "/data/data.json"
VADAMAP_BASE_URL = f"https://{VADAMAP_HOST}"

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_DIGIT_TO_ASCII = str.maketrans(PERSIAN_DIGITS + ARABIC_DIGITS, "01234567890123456789")
_DIGIT_TO_FA = str.maketrans("0123456789", PERSIAN_DIGITS)

_FA_NORM_MAP = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ئ": "ی",
    "ك": "ک",
    "ة": "ه",
    "أ": "ا",
    "إ": "ا",
    "آ": "ا",
    "\u200c": " ",
    "\u200b": "",
    "\ufeff": "",
})

# Standard Iranian week order: Saturday = 0 .. Friday = 6
WEEKDAY_NAMES_FA = (
    "شنبه",
    "یکشنبه",
    "دوشنبه",
    "سه‌شنبه",
    "چهارشنبه",
    "پنجشنبه",
    "جمعه",
)

JALALI_MONTHS_FA = (
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)

_DAY_MAP: Dict[str, int] = {
    "شنبه": 0,
    "یکشنبه": 1,
    "دوشنبه": 2,
    "سهشنبه": 3,
    "چهارشنبه": 4,
    "پنجشنبه": 5,
    "جمعه": 6,
}

# Longer names first so "یکشنبه" matches before "شنبه"
_DAY_REGEX_ALT = r"(چهار\s*شنبه|پنج\s*شنبه|یک\s*شنبه|دو\s*شنبه|سه\s*شنبه|جمعه|شنبه)"

_SLOT_RE = re.compile(
    _DAY_REGEX_ALT
    + r"[^\d\n]{0,20}?"
    + r"(?:از\s*ساعت|از|ساعت)?\s*"
    + r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?"
    + r"\s*(?:تا|الی|لغایت|-|–|—)\s*"
    + r"(?:ساعت\s*)?"
    + r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?",
    re.IGNORECASE,
)

# Fallback: day + single range when Persian words are separated with spaces/punctuation
_INLINE_RANGE_RE = re.compile(
    r"(\d{1,2})\s*[:.]\s*(\d{2})\s*(?:تا|الی|-|–|—)\s*(\d{1,2})\s*[:.]\s*(\d{2})"
)


# ---------------------------------------------------------------------- Helpers
def to_ascii_digits(text: str) -> str:
    return (text or "").translate(_DIGIT_TO_ASCII)


def to_persian_digits(text: str) -> str:
    return str(text).translate(_DIGIT_TO_FA)


def normalize_fa(text: str) -> str:
    cleaned = to_ascii_digits(text or "").translate(_FA_NORM_MAP).lower()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def compact_fa(text: str) -> str:
    return normalize_fa(text).replace(" ", "")


def python_weekday_to_iran(py_weekday: int) -> int:
    """Convert Python datetime.weekday() (Mon=0..Sun=6) to Iran weekday (Sat=0..Fri=6)."""
    return (py_weekday + 2) % 7


# ---------------------------------------------------------------------- Jalali Calendar
def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """Convert Gregorian date (gy, gm, gd) to Solar Hijri / Jalali (jy, jm, jd).

    Uses the standard Kazimierz M. Borkowski / Jalaali calendar algorithm.
    Accurate for all dates from 1600 to 3177 CE.
    """
    g_d_m = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def format_jalali_full(dt_iran: datetime) -> str:
    """Return e.g. 'شنبه، ۵ دی ۱۴۰۵'."""
    jy, jm, jd = gregorian_to_jalali(dt_iran.year, dt_iran.month, dt_iran.day)
    wname = WEEKDAY_NAMES_FA[python_weekday_to_iran(dt_iran.weekday())]
    mname = JALALI_MONTHS_FA[jm - 1]
    return f"{wname}، {to_persian_digits(jd)} {mname} {to_persian_digits(jy)}"


def format_jalali_numeric(dt_iran: datetime) -> str:
    """Return e.g. '1405/10/05'."""
    jy, jm, jd = gregorian_to_jalali(dt_iran.year, dt_iran.month, dt_iran.day)
    return f"{jy:04d}/{jm:02d}/{jd:02d}"


# ---------------------------------------------------------------------- Secret Storage (DPAPI)
def protect_secret(plaintext: str) -> str:
    """Encrypt a password for local storage using Windows DPAPI (current user scope)."""
    if not plaintext:
        return ""
    if sys.platform != "win32":
        return "b64:" + base64.b64encode(plaintext.encode("utf-8")).decode("ascii")
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

        raw = plaintext.encode("utf-8")
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        out_blob = DATA_BLOB()

        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "ConnectChatVadana",
            None,
            None,
            None,
            0x01,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(out_blob),
        )
        if not ok:
            return ""
        try:
            enc = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return "dpapi:" + base64.b64encode(enc).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""


def unprotect_secret(token: str) -> str:
    """Decrypt a DPAPI-protected password stored in settings.json."""
    if not token:
        return ""
    if token.startswith("b64:"):
        try:
            return base64.b64decode(token[4:].encode("ascii")).decode("utf-8")
        except Exception:
            return ""
    if not token.startswith("dpapi:"):
        # Legacy plaintext fallback (will be re-encrypted on next save)
        return token
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

        raw = base64.b64decode(token[6:].encode("ascii"))
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        out_blob = DATA_BLOB()

        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0x01,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(out_blob),
        )
        if not ok:
            return ""
        try:
            dec = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return dec.decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""


# ---------------------------------------------------------------------- Direct HTTP Session
def ensure_direct_network(preferred_name: Optional[str] = None) -> DirectNetworkConfig:
    """Return a physical non-VPN interface config for Iranian university portals with graceful fallback."""
    if preferred_name == "__none__":
        return DirectNetworkConfig(enabled=False)
    try:
        if preferred_name in (None, "", "__auto__"):
            return detect_physical_interface()
        return detect_physical_interface(preferred_name=preferred_name)
    except Exception:
        # Try auto-detection if a previously saved adapter name disappeared
        if preferred_name not in (None, "", "__auto__"):
            try:
                return detect_physical_interface()
            except Exception:
                pass
        return DirectNetworkConfig(enabled=False)


class DirectHttpSession:
    """Lightweight cookie-aware HTTP/HTTPS client bound directly to the physical adapter."""

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )

    def __init__(self, net: DirectNetworkConfig) -> None:
        self.net = net
        self.cookies: Dict[str, Dict[str, str]] = {}  # domain -> {name: value}
        self.last_server_utc: Optional[datetime] = None

    def clear_cookies(self) -> None:
        self.cookies.clear()

    def _cookie_header(self, host: str) -> str:
        host_l = host.lower()
        pairs: List[str] = []
        for dom, jar in self.cookies.items():
            if host_l == dom or host_l.endswith("." + dom):
                for k, v in jar.items():
                    pairs.append(f"{k}={v}")
        return "; ".join(pairs)

    def _store_cookies(self, host: str, headers: List[Tuple[str, str]]) -> None:
        host_l = host.lower()
        for hk, hv in headers:
            if hk.lower() != "set-cookie":
                continue
            sc = SimpleCookie()
            try:
                sc.load(hv)
            except Exception:
                part = hv.split(";", 1)[0]
                if "=" in part:
                    ck_name, ck_val = part.split("=", 1)
                    ck_name = ck_name.strip()
                    ck_val = ck_val.strip()
                    if ck_val.lower() == "deleted":
                        self.cookies.get(host_l, {}).pop(ck_name, None)
                    else:
                        self.cookies.setdefault(host_l, {})[ck_name] = ck_val
                continue

            for name, morsel in sc.items():
                dom = (morsel["domain"] or host_l).lstrip(".").lower()
                max_age = str(morsel["max-age"] or "").strip()
                if morsel.value.lower() == "deleted" or max_age == "0":
                    self.cookies.get(dom, {}).pop(name, None)
                else:
                    self.cookies.setdefault(dom, {})[name] = morsel.value

    def _capture_date_header(self, headers: List[Tuple[str, str]]) -> None:
        for hk, hv in headers:
            if hk.lower() == "date":
                try:
                    dt = email.utils.parsedate_to_datetime(hv)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    self.last_server_utc = dt.astimezone(timezone.utc)
                except Exception:
                    pass
                break

    def _request_once(
        self,
        method: str,
        url: str,
        data: Optional[Dict[str, str]] = None,
        referer: Optional[str] = None,
        timeout: float = 20.0,
    ) -> Tuple[int, List[Tuple[str, str]], bytes]:
        parsed = urllib.parse.urlparse(url)
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            raise ValueError(f"Unsupported URL scheme: {url}")
        host = parsed.hostname or ""
        if not host:
            raise ValueError(f"Invalid URL: {url}")
        port = parsed.port or (443 if scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        body_bytes = b""
        hdrs = [
            f"{method.upper()} {path} HTTP/1.1",
            f"Host: {parsed.netloc}",
            f"User-Agent: {self.USER_AGENT}",
            "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
            "Accept-Language: fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding: gzip, deflate",
            "Connection: close",
        ]
        ck = self._cookie_header(host)
        if ck:
            hdrs.append(f"Cookie: {ck}")
        if referer:
            hdrs.append(f"Referer: {referer}")
        if method.upper() == "POST" and data is not None:
            body_bytes = urllib.parse.urlencode(data).encode("utf-8")
            hdrs.append("Content-Type: application/x-www-form-urlencoded")
            hdrs.append(f"Content-Length: {len(body_bytes)}")

        raw_sock, _ip = self.net.open_tcp(host, port, timeout=timeout)
        if scheme == "https":
            ctx = ssl.create_default_context()
            sock: socket.socket = ctx.wrap_socket(raw_sock, server_hostname=host)
        else:
            sock = raw_sock

        try:
            sock.settimeout(timeout)
            sock.sendall(("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + body_bytes)
            chunks: List[bytes] = []
            while True:
                try:
                    c = sock.recv(65536)
                    if not c:
                        break
                    chunks.append(c)
                except socket.timeout:
                    break
        finally:
            try:
                sock.close()
            except Exception:
                pass

        raw = b"".join(chunks)
        sep = raw.find(b"\r\n\r\n")
        if sep == -1:
            raise RuntimeError(f"پاسخ نامعتبر از سرور {host}")

        head_str = raw[:sep].decode("iso-8859-1", errors="replace")
        resp_body = raw[sep + 4 :]
        lines = head_str.split("\r\n")
        m = re.search(r"\s(\d{3})\b", lines[0])
        status = int(m.group(1)) if m else 0

        resp_headers: List[Tuple[str, str]] = []
        for ln in lines[1:]:
            if ":" in ln:
                hk, hv = ln.split(":", 1)
                resp_headers.append((hk.strip(), hv.strip()))

        self._store_cookies(host, resp_headers)
        self._capture_date_header(resp_headers)

        hmap = {hk.lower(): hv for hk, hv in resp_headers}
        if "chunked" in hmap.get("transfer-encoding", "").lower():
            resp_body = _unchunk(resp_body)
        ce = hmap.get("content-encoding", "").lower()
        if "gzip" in ce:
            try:
                resp_body = gzip.decompress(resp_body)
            except Exception:
                pass
        elif "deflate" in ce:
            try:
                resp_body = zlib.decompress(resp_body)
            except Exception:
                try:
                    resp_body = zlib.decompress(resp_body, -zlib.MAX_WBITS)
                except Exception:
                    pass

        return status, resp_headers, resp_body

    def request(
        self,
        method: str,
        url: str,
        data: Optional[Dict[str, str]] = None,
        referer: Optional[str] = None,
        follow_redirects: bool = True,
        max_redirects: int = 10,
        timeout: float = 20.0,
        retries: int = 2,
    ) -> Tuple[int, str, List[Tuple[str, str]], str]:
        cur_method = method.upper()
        cur_url = url
        cur_data = data
        cur_ref = referer

        for _ in range(max_redirects + 1):
            last_exc: Optional[Exception] = None
            status = 0
            resp_headers: List[Tuple[str, str]] = []
            resp_body = b""
            for attempt in range(retries + 1):
                try:
                    status, resp_headers, resp_body = self._request_once(
                        cur_method, cur_url, data=cur_data, referer=cur_ref, timeout=timeout
                    )
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    if attempt < retries:
                        time.sleep(0.5)
            if last_exc is not None:
                raise last_exc

            hmap = {hk.lower(): hv for hk, hv in resp_headers}
            if follow_redirects and status in (301, 302, 303, 307, 308) and "location" in hmap:
                cur_ref = cur_url
                cur_url = urllib.parse.urljoin(cur_url, hmap["location"])
                if status in (301, 302, 303):
                    cur_method = "GET"
                    cur_data = None
                continue

            charset = "utf-8"
            ct = hmap.get("content-type", "")
            mc = re.search(r"charset=([^\s;]+)", ct, re.I)
            if mc:
                charset = mc.group(1).strip('"\'')
            try:
                text = resp_body.decode(charset, errors="replace")
            except LookupError:
                text = resp_body.decode("utf-8", errors="replace")
            return status, cur_url, resp_headers, text

        raise RuntimeError(f"تعداد ریدایرکت‌ها از حد مجاز بیشتر شد: {url}")

    def request_json(
        self,
        method: str,
        url: str,
        json_body: Optional[Any] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = 20.0,
        retries: int = 3,
    ) -> Tuple[int, Any, str]:
        """Perform a direct HTTP/HTTPS JSON request bypassing VPN tunnels.

        Returns (status_code, parsed_json_or_none, raw_text).
        """
        parsed = urllib.parse.urlparse(url)
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            raise ValueError(f"Unsupported URL scheme: {url}")
        host = parsed.hostname or ""
        port = parsed.port or (443 if scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        body_bytes = b""
        if json_body is not None:
            body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")

        hdrs = [
            f"{method.upper()} {path} HTTP/1.1",
            f"Host: {parsed.netloc}",
            f"User-Agent: {self.USER_AGENT}",
            "Accept: application/json",
            "Accept-Language: fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding: gzip, deflate",
            "Connection: close",
        ]
        if json_body is not None:
            hdrs.append("Content-Type: application/json")
            hdrs.append(f"Content-Length: {len(body_bytes)}")
        if headers:
            for k, v in headers.items():
                if v is not None and v != "":
                    hdrs.append(f"{k}: {v}")
        raw_req = ("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + body_bytes

        last_exc: Optional[Exception] = None
        for attempt in range(retries + 1):
            sock: Optional[socket.socket] = None
            try:
                raw_sock, _ip = self.net.open_tcp(host, port, timeout=timeout)
                if scheme == "https":
                    ctx = ssl.create_default_context()
                    sock = ctx.wrap_socket(raw_sock, server_hostname=host)
                else:
                    sock = raw_sock
                sock.settimeout(timeout)
                sock.sendall(raw_req)
                chunks: List[bytes] = []
                while True:
                    try:
                        c = sock.recv(65536)
                        if not c:
                            break
                        chunks.append(c)
                    except socket.timeout:
                        break
                raw = b"".join(chunks)
                sep = raw.find(b"\r\n\r\n")
                if sep == -1:
                    raise RuntimeError(f"پاسخ نامعتبر از سرور {host}")
                head_str = raw[:sep].decode("iso-8859-1", errors="replace")
                resp_body = raw[sep + 4 :]
                lines = head_str.split("\r\n")
                m = re.search(r"\s(\d{3})\b", lines[0])
                status = int(m.group(1)) if m else 0
                hmap: Dict[str, str] = {}
                for ln in lines[1:]:
                    if ":" in ln:
                        hk, hv = ln.split(":", 1)
                        hmap[hk.strip().lower()] = hv.strip()
                self._capture_date_header(list(hmap.items()))
                if "chunked" in hmap.get("transfer-encoding", "").lower():
                    resp_body = _unchunk(resp_body)
                ce = hmap.get("content-encoding", "").lower()
                if "gzip" in ce:
                    try:
                        resp_body = gzip.decompress(resp_body)
                    except Exception:
                        pass
                elif "deflate" in ce:
                    try:
                        resp_body = zlib.decompress(resp_body)
                    except Exception:
                        try:
                            resp_body = zlib.decompress(resp_body, -zlib.MAX_WBITS)
                        except Exception:
                            pass
                text = resp_body.decode("utf-8", errors="replace")
                parsed_json: Any = None
                try:
                    parsed_json = json.loads(text) if text.strip() else None
                except Exception:
                    parsed_json = None
                return status, parsed_json, text
            except Exception as exc:
                last_exc = exc
                if attempt < retries:
                    time.sleep(0.5)
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except Exception:
                        pass
        raise last_exc or RuntimeError(f"خطا در اتصال به {host}")


# ---------------------------------------------------------------------- Iran Clock Sync
def _sntp_query_utc(net: DirectNetworkConfig, host: str, timeout: float = 3.0) -> Optional[datetime]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        ip = net.resolve(host)
        net.apply_to_socket(sock)
        pkt = b"\x1b" + 47 * b"\0"
        t0 = time.monotonic()
        sock.sendto(pkt, (ip, 123))
        data, _ = sock.recvfrom(1024)
        rtt = time.monotonic() - t0
        if len(data) < 48:
            return None
        sec, frac = struct.unpack("!II", data[40:48])
        if sec == 0:
            return None
        unix_ts = (sec - 2208988800) + (frac / 4294967296.0) + (rtt / 2.0)
        return datetime.fromtimestamp(unix_ts, tz=timezone.utc)
    except Exception:
        return None
    finally:
        try:
            sock.close()
        except Exception:
            pass


def fetch_iran_time(net: DirectNetworkConfig, extra_http_url: Optional[str] = None) -> Tuple[datetime, str, bool]:
    """Fetch accurate UTC instant over direct interface and return (iran_dt, source_name, is_synced)."""
    # 1. Fast & accurate Iranian NTP pool
    for ntp_host in ("ir.pool.ntp.org", "ntp.day.ir"):
        utc_dt = _sntp_query_utc(net, ntp_host, timeout=2.5)
        if utc_dt is not None:
            return utc_dt.astimezone(TEHRAN_TZ), f"NTP ({ntp_host})", True

    # 2. HTTP Date header from reliable Iranian endpoints
    sess = DirectHttpSession(net)
    urls = ["https://www.time.ir/", f"{VADAMAP_BASE_URL}/"]
    if extra_http_url:
        urls.append(extra_http_url)
    for url in urls:
        try:
            sess.request("GET", url, follow_redirects=True, timeout=6.0, retries=0)
            if sess.last_server_utc is not None:
                host = urllib.parse.urlparse(url).netloc
                return sess.last_server_utc.astimezone(TEHRAN_TZ), host, True
        except Exception:
            continue

    # 3. Fallback to local OS clock converted to Asia/Tehran
    return datetime.now(tz=TEHRAN_TZ), "ساعت سیستم", False


class IranClock:
    """Monotonic-anchored Tehran clock synced from the internet."""

    def __init__(self) -> None:
        self._anchor_epoch_utc: Optional[float] = None
        self._anchor_mono: float = 0.0
        self.source: str = "در حال همگام‌سازی..."
        self.synced: bool = False
        self.last_sync_mono: float = 0.0

    def update(self, iran_dt: datetime, source: str, synced: bool) -> None:
        self._anchor_epoch_utc = iran_dt.astimezone(timezone.utc).timestamp()
        self._anchor_mono = time.monotonic()
        self.last_sync_mono = self._anchor_mono
        self.source = source
        self.synced = synced

    def now(self) -> datetime:
        if self._anchor_epoch_utc is None:
            return datetime.now(tz=TEHRAN_TZ)
        elapsed = max(0.0, time.monotonic() - self._anchor_mono)
        return datetime.fromtimestamp(self._anchor_epoch_utc + elapsed, tz=TEHRAN_TZ)

    def needs_resync(self, interval_seconds: float = 900.0) -> bool:
        if not self.synced or self._anchor_epoch_utc is None:
            return True
        return (time.monotonic() - self.last_sync_mono) >= interval_seconds


# ---------------------------------------------------------------------- Data Models
@dataclass
class ClassSlot:
    weekday: int  # 0=شنبه .. 6=جمعه
    start_hour: int
    start_min: int
    end_hour: int
    end_min: int
    raw: str = ""

    @property
    def weekday_name(self) -> str:
        return WEEKDAY_NAMES_FA[self.weekday] if 0 <= self.weekday < 7 else ""

    @property
    def start_total_mins(self) -> int:
        return self.start_hour * 60 + self.start_min

    @property
    def end_total_mins(self) -> int:
        return self.end_hour * 60 + self.end_min

    @property
    def time_range_str(self) -> str:
        return f"{self.start_hour:02d}:{self.start_min:02d} تا {self.end_hour:02d}:{self.end_min:02d}"

    @property
    def display_fa(self) -> str:
        return f"{self.weekday_name}: {to_persian_digits(self.time_range_str)}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "weekday": self.weekday,
            "start_hour": self.start_hour,
            "start_min": self.start_min,
            "end_hour": self.end_hour,
            "end_min": self.end_min,
            "raw": self.raw,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ClassSlot":
        return cls(
            weekday=int(d["weekday"]),
            start_hour=int(d["start_hour"]),
            start_min=int(d["start_min"]),
            end_hour=int(d["end_hour"]),
            end_min=int(d["end_min"]),
            raw=str(d.get("raw", "")),
        )


@dataclass
class CourseInfo:
    course_id: str
    title: str
    url: str
    slots: List[ClassSlot] = field(default_factory=list)
    join_url: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "course_id": self.course_id,
            "title": self.title,
            "url": self.url,
            "slots": [s.to_dict() for s in self.slots],
            "join_url": self.join_url,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CourseInfo":
        return cls(
            course_id=str(d.get("course_id", "")),
            title=str(d.get("title", "")),
            url=str(d.get("url", "")),
            slots=[ClassSlot.from_dict(s) for s in (d.get("slots") or [])],
            join_url=str(d.get("join_url", "")),
        )


@dataclass
class ActiveOccurrence:
    course: CourseInfo
    slot: ClassSlot
    start_dt: datetime
    end_dt: datetime
    seconds_until_start: float
    is_active: bool


def parse_schedule_text(raw_text: str) -> List[ClassSlot]:
    """Extract Persian weekly class schedule slots from arbitrary badge/row text."""
    norm = to_ascii_digits(html.unescape(raw_text or "")).translate(_FA_NORM_MAP)
    slots: List[ClassSlot] = []
    seen = set()

    for m in _SLOT_RE.finditer(norm):
        day_raw = re.sub(r"\s+", "", m.group(1))
        weekday = _DAY_MAP.get(day_raw)
        if weekday is None:
            continue
        sh, sm = int(m.group(2)), int(m.group(3) or 0)
        eh, em = int(m.group(4)), int(m.group(5) or 0)
        if not (0 <= sh <= 23 and 0 <= sm <= 59 and 0 <= eh <= 23 and 0 <= em <= 59):
            continue
        if (eh * 60 + em) <= (sh * 60 + sm):
            continue
        key = (weekday, sh, sm, eh, em)
        if key in seen:
            continue
        seen.add(key)
        slots.append(ClassSlot(weekday, sh, sm, eh, em, raw=m.group(0).strip()))

    return slots


def evaluate_schedule(
    courses: List[CourseInfo],
    iran_now: datetime,
    pre_join_minutes: int = 2,
) -> Tuple[List[ActiveOccurrence], Optional[ActiveOccurrence]]:
    """Return (currently_active_occurrences, next_upcoming_occurrence)."""
    now_local = iran_now.astimezone(TEHRAN_TZ)
    today_iran = python_weekday_to_iran(now_local.weekday())
    lead = timedelta(minutes=int(pre_join_minutes))

    active: List[ActiveOccurrence] = []
    upcoming: List[ActiveOccurrence] = []

    for course in courses:
        for slot in course.slots:
            delta_days = (slot.weekday - today_iran) % 7
            # Check today's instance (delta=0) and also next week (+7) for upcoming
            for offset_days in (delta_days, delta_days + 7) if delta_days == 0 else (delta_days,):
                occ_date = (now_local + timedelta(days=offset_days)).date()
                start_dt = datetime(
                    occ_date.year, occ_date.month, occ_date.day,
                    slot.start_hour, slot.start_min, 0, tzinfo=TEHRAN_TZ,
                )
                end_dt = datetime(
                    occ_date.year, occ_date.month, occ_date.day,
                    slot.end_hour, slot.end_min, 0, tzinfo=TEHRAN_TZ,
                )
                join_at = start_dt - lead  # positive = earlier, negative = later
                if join_at >= end_dt:
                    continue
                secs_until = (start_dt - now_local).total_seconds()
                if join_at <= now_local < end_dt:
                    active.append(ActiveOccurrence(course, slot, start_dt, end_dt, secs_until, True))
                elif join_at > now_local:
                    upcoming.append(ActiveOccurrence(course, slot, start_dt, end_dt, secs_until, False))

    # Prefer the most recently started active class (handles back-to-back cleanly)
    active.sort(key=lambda o: (o.start_dt, o.course.course_id), reverse=True)
    upcoming.sort(key=lambda o: o.start_dt)
    next_occ = upcoming[0] if upcoming else None
    return active, next_occ


# ---------------------------------------------------------------------- Vadamap Client
_VADAMAP_CACHE_LOCK = threading.Lock()


class VadamapClient:
    def __init__(self, net: DirectNetworkConfig, cache_path: Optional[Path] = None) -> None:
        self.net = net
        self.cache_path = cache_path
        self._data: Optional[Dict[str, Any]] = None

    def load_data(self, force_refresh: bool = False) -> Dict[str, Any]:
        if not force_refresh and self._data is not None:
            return self._data

        if not force_refresh and self.cache_path and self.cache_path.exists():
            try:
                age = time.time() - self.cache_path.stat().st_mtime
                if age < 86400 * 3:  # 3-day local cache
                    parsed = json.loads(self.cache_path.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict) and parsed.get("provinces"):
                        self._data = parsed
                        return parsed
            except Exception:
                pass

        sess = DirectHttpSession(self.net)
        status, _url, _hdrs, body = sess.request("GET", f"{VADAMAP_BASE_URL}{VADAMAP_DATA_PATH}", timeout=25.0)
        if status != 200:
            # Try stale cache if server temporarily fails
            if self.cache_path and self.cache_path.exists():
                parsed = json.loads(self.cache_path.read_text(encoding="utf-8"))
                self._data = parsed
                return parsed
            raise RuntimeError(f"دریافت اطلاعات وادامپ ناموفق بود (HTTP {status})")

        parsed = json.loads(body)
        if not isinstance(parsed, dict) or not parsed.get("provinces"):
            raise RuntimeError("ساختار اطلاعات وادامپ نامعتبر است.")

        self._data = parsed
        if self.cache_path:
            try:
                with _VADAMAP_CACHE_LOCK:
                    self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                    tmp_path = self.cache_path.with_suffix(".tmp")
                    tmp_path.write_text(json.dumps(parsed, ensure_ascii=False), encoding="utf-8")
                    tmp_path.replace(self.cache_path)
            except Exception:
                pass
        return parsed

    def search_units(self, query: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
        data = self.load_data(force_refresh=force_refresh)
        q_norm = normalize_fa(query)
        q_stripped = re.sub(r"^(واحد|مرکز|دانشگاه)\s+", "", q_norm).strip()
        q_tokens = [tok for tok in q_norm.split() if tok]
        if not q_norm:
            return []

        scored: List[Tuple[int, Dict[str, Any]]] = []
        for prov in data.get("provinces") or []:
            pname = str(prov.get("name") or "")
            pid = str(prov.get("id") or "")
            pname_n = normalize_fa(pname)
            for unit in prov.get("units") or []:
                uname = str(unit.get("name") or "")
                uid = str(unit.get("id") or "")
                uname_n = normalize_fa(uname)
                uname_s = re.sub(r"^(واحد|مرکز|دانشگاه)\s+", "", uname_n).strip()
                terms = list(unit.get("terms") or [])
                if not terms:
                    continue

                score = 0
                if uname_n == q_norm:
                    score = 100
                elif q_stripped and uname_s == q_stripped:
                    score = 95
                elif uname_n.startswith(q_norm):
                    score = 80
                elif q_stripped and uname_s.startswith(q_stripped):
                    score = 75
                elif q_norm in uname_n:
                    score = 60
                elif q_stripped and q_stripped in uname_n:
                    score = 55
                elif q_tokens and all(tok in f"{uname_n} {pname_n}" for tok in q_tokens):
                    score = 40

                if score > 0:
                    # Slight boost for shorter exact unit names over longer sub-branch titles
                    score_adj = score * 100 - len(uname)
                    scored.append((
                        score_adj,
                        {
                            "province_id": pid,
                            "province_name": pname,
                            "unit_id": uid,
                            "unit_name": uname,
                            "terms": terms,
                            "supporters": list(unit.get("supporters") or []),
                        },
                    ))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:25]]

    @staticmethod
    def pick_term(terms: List[Dict[str, Any]], prefer_text: str = "نیمسال اول") -> Optional[Dict[str, Any]]:
        if not terms:
            return None
        pref_c = compact_fa(prefer_text)
        # 1. Active term matching preference
        for t in terms:
            if t.get("active") is True and pref_c in compact_fa(str(t.get("title") or "")):
                return t
        # 2. Any active term
        for t in terms:
            if t.get("active") is True:
                return t
        # 3. Term matching preference
        for t in terms:
            if pref_c in compact_fa(str(t.get("title") or "")):
                return t
        return terms[0]


# ---------------------------------------------------------------------- Vadana Moodle Client
class VadanaClient:
    def __init__(self, net: DirectNetworkConfig) -> None:
        self.net = net
        self.session = DirectHttpSession(net)
        self.base_url: str = ""
        self.logged_in: bool = False
        self.student_name: str = ""

    def _is_login_page(self, url: str, body: str) -> bool:
        low_u = url.lower()
        if "/login/index.php" in low_u or "/local/vadanalogin/" in low_u:
            return True
        if re.search(r'name=["\']logintoken["\']', body, re.I) and re.search(r'id=["\']loginform["\']', body, re.I):
            return True
        return False

    def _extract_login_error(self, body: str) -> str:
        if BeautifulSoup is not None:
            soup = BeautifulSoup(body, "lxml")
            for sel in ("#loginerrormessage", ".alert-danger", ".loginerrors", ".error"):
                el = soup.select_one(sel)
                if el:
                    txt = " ".join(el.get_text(" ", strip=True).split())
                    if txt:
                        return txt
        m = re.search(r"(?:نام کاربری|رمز عبور|اطلاعات ورود|invalid login)[^<]{0,120}", body, re.I)
        if m:
            return html.unescape(m.group(0)).strip()
        return "شماره دانشجویی یا رمز عبور نادرست است."

    def login(self, term_url: str, username: str, password: str) -> Tuple[str, List[CourseInfo]]:
        """Login to a Vadana Moodle term URL and return (student_name, courses)."""
        self.session.clear_cookies()
        self.logged_in = False
        clean_term = term_url.strip().rstrip("/")
        self.base_url = clean_term

        status, login_page_url, _hdrs, login_html = self.session.request("GET", clean_term, timeout=25.0)
        if status >= 400:
            raise RuntimeError(f"دسترسی به صفحه ورود وادانا ناموفق بود (HTTP {status})")

        # Parse login form action & logintoken
        action = f"{clean_term}/login/index.php"
        token = ""
        m_act = re.search(r'<form[^>]*action=["\']([^"\']*login/index\.php[^"\']*)["\']', login_html, re.I)
        if m_act:
            action = urllib.parse.urljoin(login_page_url, html.unescape(m_act.group(1)))
        m_tok = re.search(r'name=["\']logintoken["\'][^>]*value=["\']([^"\']+)["\']', login_html, re.I)
        if not m_tok:
            m_tok = re.search(r'value=["\']([^"\']+)["\'][^>]*name=["\']logintoken["\']', login_html, re.I)
        if m_tok:
            token = html.unescape(m_tok.group(1))

        payload = {"username": username.strip(), "password": password}
        if token:
            payload["logintoken"] = token

        st2, dash_url, _hdrs2, dash_html = self.session.request(
            "POST", action, data=payload, referer=login_page_url, timeout=25.0
        )
        if st2 >= 400:
            raise RuntimeError(f"ارسال اطلاعات ورود ناموفق بود (HTTP {st2})")

        if self._is_login_page(dash_url, dash_html):
            raise RuntimeError(self._extract_login_error(dash_html))

        # Ensure we are on /my/ dashboard (where Vadana displays the full course schedule table)
        parsed_dash = urllib.parse.urlparse(dash_url)
        if "/my" not in parsed_dash.path:
            st_my, dash_url, _hdrs_my, dash_html = self.session.request(
                "GET", f"{clean_term}/my/", referer=dash_url, timeout=25.0
            )
            if self._is_login_page(dash_url, dash_html):
                raise RuntimeError("نشست کاربری وادانا تایید نشد.")

        self.logged_in = True
        self.student_name = self._parse_student_name(dash_html)
        courses = self._parse_courses(dash_html, dash_url)
        return self.student_name, courses

    def refresh_courses(self) -> Tuple[str, List[CourseInfo]]:
        if not self.base_url:
            raise RuntimeError("ابتدا باید وارد سامانه وادانا شوید.")
        st, dash_url, _hdrs, dash_html = self.session.request("GET", f"{self.base_url}/my/", timeout=25.0)
        if st >= 400:
            raise RuntimeError(f"خطا در دریافت میزکار (HTTP {st})")
        if self._is_login_page(dash_url, dash_html):
            self.logged_in = False
            raise RuntimeError("SESSION_EXPIRED")
        name = self._parse_student_name(dash_html)
        if name:
            self.student_name = name
        courses = self._parse_courses(dash_html, dash_url)
        return self.student_name, courses

    def _parse_student_name(self, dash_html: str) -> str:
        # Vadana header greeting: "خوش اومدی <نام کاربر>! 👋"
        m = re.search(r"خوش\s*(?:اومدی|آمدید|آمدی)\s+([^!<\n👋]{1,40})", dash_html)
        if m:
            return html.unescape(m.group(1)).strip()
        if BeautifulSoup is not None:
            soup = BeautifulSoup(dash_html, "lxml")
            el = soup.select_one(".usertext") or soup.select_one("[data-title*='profile']")
            if el:
                return " ".join(el.get_text(" ", strip=True).split())
        return ""

    def _parse_courses(self, dash_html: str, page_url: str) -> List[CourseInfo]:
        courses: List[CourseInfo] = []
        seen_ids = set()

        if BeautifulSoup is not None:
            soup = BeautifulSoup(dash_html, "lxml")
            for tr in soup.find_all("tr"):
                a = tr.find("a", href=re.compile(r"course/view\.php\?.*id=\d+"))
                if not a:
                    continue
                href = urllib.parse.urljoin(page_url, a["href"])
                cid_m = re.search(r"[?&]id=(\d+)", href)
                if not cid_m:
                    continue
                cid = cid_m.group(1)
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                title = " ".join(a.get_text(" ", strip=True).split())

                slots: List[ClassSlot] = []
                badges = tr.select(".custom-schedule-badge")
                if badges:
                    for b in badges:
                        slots.extend(parse_schedule_text(b.get_text(" ", strip=True)))
                if not slots:
                    slots.extend(parse_schedule_text(tr.get_text(" ", strip=True)))

                courses.append(CourseInfo(course_id=cid, title=title, url=href, slots=slots))

            # Fallback if unit uses card-style dashboard instead of table
            if not courses:
                for a in soup.find_all("a", href=re.compile(r"course/view\.php\?.*id=\d+")):
                    href = urllib.parse.urljoin(page_url, a["href"])
                    cid_m = re.search(r"[?&]id=(\d+)", href)
                    if not cid_m:
                        continue
                    cid = cid_m.group(1)
                    if cid in seen_ids:
                        continue
                    title = " ".join(a.get_text(" ", strip=True).split())
                    if not title or len(title) < 2:
                        continue
                    seen_ids.add(cid)
                    parent_text = a.parent.get_text(" ", strip=True) if a.parent else ""
                    courses.append(CourseInfo(course_id=cid, title=title, url=href, slots=parse_schedule_text(parent_text)))
        else:
            for m in re.finditer(r'<a[^>]+href=["\']([^"\']*course/view\.php\?[^"\']*id=(\d+)[^"\']*)["\'][^>]*>(.*?)</a>', dash_html, re.S | re.I):
                cid = m.group(2)
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                href = urllib.parse.urljoin(page_url, html.unescape(m.group(1)))
                title = re.sub(r"<[^>]+>", "", html.unescape(m.group(3))).strip()
                courses.append(CourseInfo(course_id=cid, title=title, url=href))

        return courses

    def _extract_join_urls_from_course_page(self, course: CourseInfo) -> List[str]:
        st, final_url, _hdrs, page_html = self.session.request("GET", course.url, timeout=20.0)
        if st >= 400:
            raise RuntimeError(f"خطا در باز کردن صفحه درس (HTTP {st})")
        if self._is_login_page(final_url, page_html):
            self.logged_in = False
            raise RuntimeError("SESSION_EXPIRED")

        urls: List[str] = []

        def _add(raw_href: str) -> None:
            if not raw_href:
                return
            full = urllib.parse.urljoin(final_url, html.unescape(raw_href))
            if full not in urls:
                urls.append(full)

        if BeautifulSoup is not None:
            soup = BeautifulSoup(page_html, "lxml")
            for a in soup.find_all("a", href=True):
                h = a["href"]
                if "adobevc/join.php" in h.lower():
                    _add(h)
            for a in soup.find_all("a", href=True):
                h = a["href"]
                hl = h.lower()
                if "adobeconnect" in hl and ("view.php" in hl or "join.php" in hl):
                    _add(h)

        for m in re.finditer(r'href=["\']([^"\']*adobevc/join\.php[^"\']*)["\']', page_html, re.I):
            _add(m.group(1))

        fallback = f"{self.base_url}/local/adobevc/join.php?courseid={course.course_id}"
        if fallback not in urls:
            urls.append(fallback)
        if urls:
            course.join_url = urls[0]
        return urls

    def resolve_join_url(self, course: CourseInfo, force_refresh: bool = False) -> str:
        """Fetch course page to locate the exact Adobe Connect join URL (cached on course)."""
        if course.join_url and not force_refresh:
            return course.join_url
        urls = self._extract_join_urls_from_course_page(course)
        return urls[0]

    @staticmethod
    def _is_adobe_session_url(url: str) -> bool:
        low = (url or "").lower()
        if "session=" not in low:
            return False
        if "/login/" in low or "/local/vadanalogin/" in low:
            return False
        return low.startswith(("http://", "https://"))

    def _follow_join_endpoint(self, join_url: str, referer: str) -> Tuple[Optional[str], str]:
        cur_url = join_url
        ref = referer
        for _ in range(8):
            st, _final_url, hdrs, body = self.session.request(
                "GET", cur_url, referer=ref, follow_redirects=False, timeout=20.0
            )
            hmap = {hk.lower(): hv for hk, hv in hdrs}
            loc = hmap.get("location", "")
            if st in (301, 302, 303, 307, 308) and loc:
                abs_loc = urllib.parse.urljoin(cur_url, loc)
                if self._is_adobe_session_url(abs_loc):
                    return abs_loc, "ok"
                low_loc = abs_loc.lower()
                if "/login/" in low_loc or "/local/vadanalogin/" in low_loc:
                    self.logged_in = False
                    return None, "session_expired"
                if "course/view.php" in low_loc or low_loc.rstrip("/") == self.base_url.rstrip("/"):
                    return None, "not_open"
                ref = cur_url
                cur_url = abs_loc
                continue

            if self._is_login_page(cur_url, body):
                self.logged_in = False
                return None, "session_expired"

            # Direct embedded Adobe Connect ?session=... link
            m_ac = re.search(r"https?://[^\s\"'<>]+\?[^\s\"'<>]*session=[^\s\"'<>]+", body, re.I)
            if m_ac:
                cand = html.unescape(m_ac.group(0))
                if self._is_adobe_session_url(cand):
                    return cand, "ok"

            # Meta refresh or JS redirect to launch URL
            m_meta = re.search(
                r'<meta[^>]+http-equiv=["\']?refresh["\']?[^>]+content=["\'][^"\']*url=([^"\'>;\s]+)',
                body,
                re.I,
            )
            if m_meta:
                nxt = urllib.parse.urljoin(cur_url, html.unescape(m_meta.group(1)))
                if self._is_adobe_session_url(nxt):
                    return nxt, "ok"
                if nxt != cur_url:
                    ref = cur_url
                    cur_url = nxt
                    continue

            # Moodle mod/adobeconnect/view.php page containing a Join Meeting link
            if "adobeconnect" in cur_url.lower() and "view.php" in cur_url.lower():
                m_btn = re.search(r'href=["\']([^"\']*(?:adobeconnect/join\.php|adobevc/join\.php|launch\.php)[^"\']*)["\']', body, re.I)
                if m_btn:
                    nxt = urllib.parse.urljoin(cur_url, html.unescape(m_btn.group(1)))
                    if nxt != cur_url:
                        ref = cur_url
                        cur_url = nxt
                        continue

            return None, "not_open"

        return None, "not_open"

    def try_get_adobe_connect_url(self, course: CourseInfo) -> Tuple[Optional[str], str]:
        """Try opening the class join endpoint without launching a browser.

        Returns (adobe_connect_url, status_code_str):
            - (url, "ok") when redirected to a live Adobe Connect session URL
            - (None, "not_open") when class has not started / no session issued
            - (None, "session_expired") when Moodle redirected back to login
        """
        tried: List[str] = []
        if course.join_url:
            url, status = self._follow_join_endpoint(course.join_url, course.url)
            if status in ("ok", "session_expired"):
                return url, status
            tried.append(course.join_url)

        # Refresh course page to check all join links (in case cached link changed or multiple sessions exist)
        try:
            candidates = self._extract_join_urls_from_course_page(course)
        except RuntimeError as exc:
            if str(exc) == "SESSION_EXPIRED":
                return None, "session_expired"
            raise

        for cand in candidates:
            if cand in tried:
                continue
            url, status = self._follow_join_endpoint(cand, course.url)
            if status == "ok" and url:
                course.join_url = cand
                return url, "ok"
            if status == "session_expired":
                return None, "session_expired"

        return None, "not_open"
