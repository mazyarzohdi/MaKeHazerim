#!/usr/bin/env python3
"""
Adobe Connect Live Chat Watcher (Direct Interface / VPN Bypass)

Connects directly to an Adobe Connect 10.x HTML5 WebSocket room through a
physical network adapter (bypassing Happ VPN / TUN tunnels on Windows without
requiring Administrator privileges), fetches chat history, and prints every
new chat message in real time.

Requirements:
    pip install websocket-client colorama
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import html
import json
import os
import random
import re
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

_SHARE_MEDIA_IMPORT_ERROR = ""
try:
    from ac_share_media import (
        FlvVideoStreamDecoder,
        NS_PKT_AUDIO,
        NS_PKT_VIDEO,
        PdfSlideRenderer,
        WhiteboardCanvasRenderer,
        extract_pdf_page_from_memento,
        is_image_filename,
        is_pdf_bytes,
        is_pdf_filename,
        normalize_image_bytes,
        parse_ws_binary_ns_packet,
    )
    HAS_SHARE_MEDIA = True
except Exception as _sm_exc:
    NS_PKT_AUDIO = 3
    NS_PKT_VIDEO = 4
    HAS_SHARE_MEDIA = False
    _SHARE_MEDIA_IMPORT_ERROR = str(_sm_exc)

try:
    from ac_audio_player import FlvAudioStreamDecoder
    HAS_VOICE_DECODER = True
except Exception:
    HAS_VOICE_DECODER = False

try:
    import websocket
except ImportError:
    print("Missing dependency: websocket-client. Install with: pip install websocket-client")
    sys.exit(1)

try:
    from colorama import Fore, Style, init as colorama_init
    colorama_init(autoreset=True)
except ImportError:
    class _DummyColor:
        def __getattr__(self, _: str) -> str:
            return ""
    Fore = Style = _DummyColor()  # type: ignore

# Optional Persian shaping for legacy cmd.exe consoles (Windows Terminal works natively)
try:
    import arabic_reshaper  # type: ignore
    from bidi.algorithm import get_display  # type: ignore
    HAS_BIDI = True
except ImportError:
    HAS_BIDI = False

# Windows Winsock option: IP_UNICAST_IF forces outbound packets out a specific interface index
IP_UNICAST_IF = 31

# Virtual / VPN / tunnel adapter keywords to exclude during auto-detection
VIRTUAL_ADAPTER_KEYWORDS = (
    "happ",
    "hiddify",
    "xray",
    "sing-box",
    "singbox",
    "wintun",
    "wireguard",
    "wiresock",
    "tap-windows",
    "tap ",
    "tun",
    "utun",
    "vpn",
    "virtualbox",
    "vmware",
    "hyper-v",
    "vethernet",
    "anyconnect",
    "cisco",
    "bluetooth",
    "loopback",
    "teredo",
    "isatap",
    "openvpn",
    "nordlynx",
    "proton",
    "tailscale",
    "zerotier",
    "warp",
    "cloudflare",
    "outline",
    "clash",
    "flclash",
    "mihomo",
    "metacube",
    "karing",
    "v2ray",
    "v2box",
    "nekobox",
    "nekoray",
    "throne",
    "shadowsocks",
    "amnezia",
    "oblivion",
    "mahsa",
    "biubiu",
    "npv",
    "napsternet",
    "psiphon",
    "lantern",
    "surfshark",
    "mullvad",
    "windscribe",
    "cyberghost",
    "expressvpn",
    "softether",
    "radmin",
    "hamachi",
    "fortinet",
    "fortissl",
    "globalprotect",
    "palo alto",
    "pulse",
    "wan miniport",
    "sstp",
    "l2tp",
    "pptp",
)

FALLBACK_DNS_SERVERS = ("178.22.122.100", "185.51.200.2", "1.1.1.1", "8.8.8.8")

CHAT_TYPE_LABELS = {
    0: ("همگانی", Fore.GREEN),
    1: ("ارائه‌دهندگان", Fore.MAGENTA),
    2: ("خصوصی", Fore.YELLOW),
    4: ("وضعیت", Fore.CYAN),
    5: ("میزبان‌ها", Fore.RED),
}

TYPING_STATUS_CODES = {6, 7}
_LOG_FILE_LOCK = threading.Lock()

_PERSIAN_NORM_MAP = str.maketrans({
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
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
    "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})
_ARABIC_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_EDGE_PUNCT_RE = re.compile(r"^[\s!.,،؛;:?؟…\-_*~\"'`()\[\]{}«»]+|[\s!.,،؛;:?؟…\-_*~\"'`()\[\]{}«»]+$")
_STRETCH_ANY_RE = re.compile(r"(.)\1{2,}", re.UNICODE)
_PERSIAN_END_STRETCH_RE = re.compile(r"([\u0621-\u06ff])\1+(?=\s|$)")


def make_session_hash(host: str, path: str, session: str) -> str:
    """Return a short SHA-256 hash identifying a room session without storing the raw token."""
    raw = f"{host.strip().lower()}|{path.strip().lower()}|{session.strip()}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def parse_duration_seconds(raw: str) -> int:
    """Parse durations like '3600', '90s', '45m', '1h', '1h30m', or '01:30:00' into seconds."""
    s = raw.strip().lower()
    if not s:
        raise ValueError("Empty duration.")
    if re.fullmatch(r"\d+", s):
        return int(s)
    if re.fullmatch(r"\d+:\d{1,2}(:\d{1,2})?", s):
        parts = [int(p) for p in s.split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    matches = re.findall(r"(\d+)\s*([hms])", s)
    if matches and "".join(f"{n}{u}" for n, u in matches) == re.sub(r"\s+", "", s):
        mult = {"h": 3600, "m": 60, "s": 1}
        return sum(int(n) * mult[u] for n, u in matches)
    raise ValueError(f"Invalid duration '{raw}'. Use seconds (3600), '1h30m', '45m', or '01:00:00'.")


def format_countdown(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def normalize_chat_text(text: str) -> str:
    """Normalize Persian/Arabic variants, English case, digits, punctuation, and stretching for repeat matching."""
    cleaned = (text or "").translate(_PERSIAN_NORM_MAP)
    cleaned = _ARABIC_DIACRITICS_RE.sub("", cleaned)
    cleaned = cleaned.casefold()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _EDGE_PUNCT_RE.sub("", cleaned).strip()
    cleaned = _STRETCH_ANY_RE.sub(r"\1", cleaned)
    cleaned = _PERSIAN_END_STRETCH_RE.sub(r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class RepeatDetector:
    """Tracks repeated public chat messages inside a sliding window with a global cooldown."""

    def __init__(
        self,
        enabled: bool = False,
        threshold: int = 3,
        window_seconds: float = 60.0,
        cooldown_seconds: float = 120.0,
        distinct_users: bool = True,
    ) -> None:
        self.enabled = enabled
        self.threshold = max(2, int(threshold))
        self.window_seconds = max(5.0, float(window_seconds))
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self.distinct_users = bool(distinct_users)
        # (pod_id, norm_text) -> list of (timestamp, sender_key, clean_raw_text)
        self._hits: Dict[Tuple[str, str], List[Tuple[float, str, str]]] = {}
        # Global timestamp of the last auto-sent message (blocks all auto-sends during cooldown)
        self._last_sent_at: Optional[float] = None
        self.last_status: Dict[str, Any] = {}

    def configure(
        self,
        enabled: bool,
        threshold: int,
        window_seconds: float,
        cooldown_seconds: float,
        distinct_users: bool,
    ) -> None:
        self.enabled = bool(enabled)
        self.threshold = max(2, int(threshold))
        self.window_seconds = max(5.0, float(window_seconds))
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self.distinct_users = bool(distinct_users)

    def reset(self) -> None:
        self._hits.clear()
        self._last_sent_at = None
        self.last_status = {}

    def cooldown_remaining(self, now: Optional[float] = None) -> float:
        if self._last_sent_at is None or self.cooldown_seconds <= 0:
            return 0.0
        ts = time.time() if now is None else now
        rem = self.cooldown_seconds - (ts - self._last_sent_at)
        return max(0.0, rem)

    @staticmethod
    def _pick_best_reply_text(entries: List[Tuple[float, str, str]]) -> str:
        """Choose the cleanest natural variant among matched messages to send."""
        candidates = [raw for (_t, _s, raw) in entries if raw]
        if not candidates:
            return ""
        # Prefer shortest non-stretched clean version (e.g. 'سلام' over 'سلاااام!!!')
        candidates.sort(key=lambda s: (len(s), s))
        return candidates[0][:1024]

    def record(
        self,
        pod_id: str,
        raw_text: str,
        sender_key: str,
        now: Optional[float] = None,
    ) -> Optional[str]:
        """Record a live public message. Returns the clean message text to send if threshold is hit."""
        if not self.enabled:
            self.last_status = {"state": "disabled"}
            return None

        clean_text = raw_text.strip()
        if not clean_text:
            return None
        norm = normalize_chat_text(clean_text)
        if not norm:
            return None

        ts = time.time() if now is None else now
        bucket = (str(pod_id), norm)

        # Global cooldown: block both repeated and different messages after any auto-send
        rem = self.cooldown_remaining(ts)
        if rem > 0.0:
            self.last_status = {
                "state": "cooldown",
                "text": clean_text[:60],
                "cooldown_remaining": int(round(rem)),
            }
            return None

        # Prune expired hits
        cutoff = ts - self.window_seconds
        entries = [(t, s, r) for (t, s, r) in self._hits.get(bucket, []) if t >= cutoff]
        s_key = (sender_key or "").strip().casefold() or f"anon_{len(entries)}"
        entries.append((ts, s_key, clean_text))
        self._hits[bucket] = entries

        if self.distinct_users:
            count = len({s for (_t, s, _r) in entries})
        else:
            count = len(entries)

        if count >= self.threshold:
            reply_text = self._pick_best_reply_text(entries) or clean_text[:1024]
            self._hits.clear()
            self._last_sent_at = ts
            self.last_status = {
                "state": "sent",
                "text": reply_text[:60],
                "count": count,
                "threshold": self.threshold,
                "cooldown_remaining": int(round(self.cooldown_seconds)),
            }
            return reply_text

        self.last_status = {
            "state": "counting",
            "text": clean_text[:60],
            "count": count,
            "threshold": self.threshold,
            "cooldown_remaining": 0,
        }
        return None


def configure_utf8_console() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def format_bidi(text: str, use_rtl_fix: bool) -> str:
    if not text or not use_rtl_fix or not HAS_BIDI:
        return text
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def beep_notification() -> None:
    if sys.platform == "win32":
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            return
        except Exception:
            pass
    sys.stdout.write("\a")
    sys.stdout.flush()


class DirectNetworkConfig:
    """Represents the physical interface used to bypass the VPN tunnel."""

    def __init__(
        self,
        enabled: bool,
        alias: Optional[str] = None,
        if_index: Optional[int] = None,
        source_ip: Optional[str] = None,
        dns_servers: Optional[List[str]] = None,
    ) -> None:
        self.enabled = enabled
        self.alias = alias or ""
        self.if_index = if_index
        self.source_ip = source_ip
        self.dns_servers = dns_servers or []
        self._dns_cache: Dict[str, Tuple[str, float]] = {}

    def apply_to_socket(self, sock: socket.socket) -> None:
        if not self.enabled:
            return
        if sys.platform == "win32" and self.if_index is not None:
            # Windows expects the interface index in network byte order (big-endian uint32)
            sock.setsockopt(socket.IPPROTO_IP, IP_UNICAST_IF, struct.pack("!I", self.if_index))
        if self.source_ip:
            sock.bind((self.source_ip, 0))

    def _dns_query_udp(self, hostname: str, dns_server: str, timeout: float = 2.5) -> Optional[str]:
        tx_id = random.randint(0, 65535)
        header = struct.pack("!HHHHHH", tx_id, 0x0100, 1, 0, 0, 0)
        qname = b"".join(bytes([len(label)]) + label.encode("ascii") for label in hostname.strip(".").split(".")) + b"\x00"
        question = qname + struct.pack("!HH", 1, 1)  # Type A, Class IN
        query = header + question

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        try:
            self.apply_to_socket(sock)
            sock.sendto(query, (dns_server, 53))
            data, _ = sock.recvfrom(4096)
        except OSError:
            return None
        finally:
            sock.close()

        if len(data) < 12:
            return None
        resp_id, flags, qdcount, ancount, _, _ = struct.unpack("!HHHHHH", data[:12])
        if resp_id != tx_id or (flags & 0x000F) != 0 or ancount == 0:
            return None

        # Skip question section
        offset = 12
        for _ in range(qdcount):
            while offset < len(data):
                length = data[offset]
                if length == 0:
                    offset += 1
                    break
                if (length & 0xC0) == 0xC0:
                    offset += 2
                    break
                offset += 1 + length
            offset += 4  # QTYPE + QCLASS

        # Parse answer section for first IPv4 A record
        for _ in range(ancount):
            if offset >= len(data):
                break
            if (data[offset] & 0xC0) == 0xC0:
                offset += 2
            else:
                while offset < len(data) and data[offset] != 0:
                    offset += 1 + data[offset]
                offset += 1
            if offset + 10 > len(data):
                break
            rtype, rclass, _ttl, rdlength = struct.unpack("!HHIH", data[offset : offset + 10])
            offset += 10
            if offset + rdlength > len(data):
                break
            if rtype == 1 and rclass == 1 and rdlength == 4:
                return socket.inet_ntoa(data[offset : offset + 4])
            offset += rdlength
        return None

    @staticmethod
    def _is_bogus_vpn_ip(ip: str) -> bool:
        return (not ip) or ip.startswith(("198.18.", "198.19.", "127.", "0.", "169.254."))

    def resolve(self, hostname: str) -> str:
        # Already an IPv4 address?
        try:
            socket.inet_aton(hostname)
            return hostname
        except OSError:
            pass

        cached = self._dns_cache.get(hostname)
        if cached and time.time() < cached[1]:
            return cached[0]

        # When VPN bypass is enabled, query DNS directly over the physical interface FIRST
        # so VPN FakeIP / hijacked DNS servers can never poison or stall resolution.
        if self.enabled:
            raw_servers = [s for s in self.dns_servers if s and not self._is_bogus_vpn_ip(s)]
            servers = list(dict.fromkeys(raw_servers + list(FALLBACK_DNS_SERVERS)))
            for server in servers:
                ip = self._dns_query_udp(hostname, server, timeout=1.2)
                if ip and not self._is_bogus_vpn_ip(ip):
                    self._dns_cache[hostname] = (ip, time.time() + 180)
                    return ip

        # Fallback to OS DNS (still reject VPN FakeIP 198.18.0.0/15 and loopback)
        try:
            sys_ip = socket.gethostbyname(hostname)
            if sys_ip and not self._is_bogus_vpn_ip(sys_ip):
                self._dns_cache[hostname] = (sys_ip, time.time() + 180)
                return sys_ip
        except OSError:
            sys_ip = ""

        if sys_ip and not self.enabled:
            return sys_ip
        raise socket.gaierror(f"Could not resolve hostname: {hostname}")

    def open_tcp(self, hostname: str, port: int, timeout: float = 15.0) -> Tuple[socket.socket, str]:
        ip = self.resolve(hostname)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            self.apply_to_socket(sock)
            sock.connect((ip, port))
            return sock, ip
        except Exception:
            sock.close()
            raise


_IFACE_CACHE_LOCK = threading.Lock()
_IFACE_CACHE_DATA: List[Dict[str, Any]] = []
_IFACE_CACHE_TS: float = 0.0
_IFACE_CACHE_TTL: float = 6.0


def _is_virtual_adapter(name: str, desc: str) -> bool:
    combined = f"{name} {desc}".lower()
    return any(kw in combined for kw in VIRTUAL_ADAPTER_KEYWORDS)


def list_active_interfaces(force_refresh: bool = False) -> List[Dict[str, Any]]:
    """Return active IPv4 network adapters on Windows with metadata (thread-safe TTL cache)."""
    if sys.platform != "win32":
        return []

    global _IFACE_CACHE_DATA, _IFACE_CACHE_TS
    now = time.monotonic()
    with _IFACE_CACHE_LOCK:
        if not force_refresh and _IFACE_CACHE_DATA and (now - _IFACE_CACHE_TS) < _IFACE_CACHE_TTL:
            return [dict(c) for c in _IFACE_CACHE_DATA]

        ps_script = r"""
$adapters = Get-NetAdapter | Where-Object { $_.Status -eq 'Up' }
$routes = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue
$result = foreach ($a in $adapters) {
    $ipObj = Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' } |
        Select-Object -First 1
    if ($ipObj) {
        $route = $routes | Where-Object { $_.InterfaceIndex -eq $a.ifIndex } | Select-Object -First 1
        $dns = (Get-DnsClientServerAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue).ServerAddresses
        [PSCustomObject]@{
            Name = $a.Name
            Description = $a.InterfaceDescription
            ifIndex = [int]$a.ifIndex
            IPAddress = $ipObj.IPAddress
            HasDefaultRoute = [bool]$route
            NextHop = if ($route) { $route.NextHop } else { '' }
            Metric = if ($route) { [int]$route.InterfaceMetric } else { 9999 }
            Dns = @($dns | Where-Object { $_ })
        }
    }
}
$result | ConvertTo-Json -Compress -Depth 3
"""
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = proc.stdout.strip()
        if not raw:
            _IFACE_CACHE_DATA = []
            _IFACE_CACHE_TS = time.monotonic()
            return []
        parsed = json.loads(raw)
        candidates = parsed if isinstance(parsed, list) else [parsed]
        for c in candidates:
            c["isVirtual"] = _is_virtual_adapter(c.get("Name", ""), c.get("Description", ""))
        candidates.sort(key=lambda c: (c["isVirtual"], not c.get("HasDefaultRoute", False), c.get("Metric", 9999)))
        _IFACE_CACHE_DATA = [dict(c) for c in candidates]
        _IFACE_CACHE_TS = time.monotonic()
        return [dict(c) for c in _IFACE_CACHE_DATA]


def detect_physical_interface(preferred_name: Optional[str] = None) -> DirectNetworkConfig:
    """Auto-detect the active non-VPN physical IPv4 interface on Windows."""
    if sys.platform != "win32":
        return DirectNetworkConfig(enabled=False)

    try:
        candidates = list_active_interfaces()
        if not candidates:
            raise RuntimeError("No active IPv4 network adapters found.")
    except Exception as exc:
        raise RuntimeError(f"Failed to detect network adapters: {exc}") from exc

    if preferred_name:
        pref_low = preferred_name.lower()
        for c in candidates:
            if c["Name"].lower() == pref_low or pref_low in c["Name"].lower() or pref_low in c["Description"].lower():
                return DirectNetworkConfig(
                    enabled=True,
                    alias=c["Name"],
                    if_index=int(c["ifIndex"]),
                    source_ip=c["IPAddress"],
                    dns_servers=list(c.get("Dns") or []),
                )
        available = ", ".join(f"{c['Name']} ({c['IPAddress']})" for c in candidates)
        raise RuntimeError(f"Interface '{preferred_name}' not found. Active adapters: {available}")

    physical = [
        c for c in candidates
        if not _is_virtual_adapter(c.get("Name", ""), c.get("Description", ""))
        and c.get("HasDefaultRoute")
        and c.get("NextHop") not in ("", "0.0.0.0")
    ]
    if not physical:
        # Fallback: any non-virtual adapter with a real IP
        physical = [
            c for c in candidates
            if not _is_virtual_adapter(c.get("Name", ""), c.get("Description", ""))
        ]
    if not physical:
        available = ", ".join(f"{c['Name']} ({c['IPAddress']})" for c in candidates)
        raise RuntimeError(f"Could not find a physical non-VPN adapter. Active adapters: {available}")

    physical.sort(key=lambda c: c.get("Metric", 9999))
    # If multiple physical adapters exist, pick the first one that can open a quick direct TCP probe
    if len(physical) > 1:
        for cand in physical:
            probe_net = DirectNetworkConfig(
                enabled=True,
                alias=cand["Name"],
                if_index=int(cand["ifIndex"]),
                source_ip=cand["IPAddress"],
                dns_servers=list(cand.get("Dns") or []),
            )
            ok, _detail = probe_direct_connectivity(probe_net, timeout=2.2)
            if ok:
                return probe_net

    chosen = physical[0]
    return DirectNetworkConfig(
        enabled=True,
        alias=chosen["Name"],
        if_index=int(chosen["ifIndex"]),
        source_ip=chosen["IPAddress"],
        dns_servers=list(chosen.get("Dns") or []),
    )


def probe_direct_connectivity(
    net: DirectNetworkConfig,
    host: str = "vadamap.ec.iau.ir",
    port: int = 443,
    timeout: float = 4.0,
) -> Tuple[bool, str]:
    """Verify whether DirectNetworkConfig can resolve and reach an Iranian university endpoint directly."""
    try:
        t0 = time.monotonic()
        sock, ip = net.open_tcp(host, port, timeout=timeout)
        local_ip = sock.getsockname()[0]
        sock.close()
        ms = int(round((time.monotonic() - t0) * 1000))
        if net.enabled:
            return True, f"اتصال مستقیم از {net.alias} ({local_ip}) به {ip} موفق ({ms}ms)"
        return True, f"اتصال از مسیر پیش‌فرض به {ip} موفق ({ms}ms)"
    except Exception as exc:
        return False, str(exc)


def _unchunk(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        j = data.find(b"\r\n", i)
        if j == -1:
            break
        sz_str = data[i:j].split(b";", 1)[0].strip()
        if not sz_str:
            break
        try:
            sz = int(sz_str, 16)
        except ValueError:
            return data
        if sz == 0:
            break
        out.extend(data[j + 2 : j + 2 + sz])
        i = j + 2 + sz + 2
    return bytes(out)


def direct_https_get(
    net: DirectNetworkConfig,
    host: str,
    path_and_query: str,
    session_cookie: Optional[str] = None,
    port: int = 443,
    timeout: float = 20.0,
) -> Tuple[int, str, str]:
    """Perform an HTTPS GET bypassing system proxies and VPN tunnel."""
    raw_sock, _ip = net.open_tcp(host, port, timeout=timeout)
    ctx = ssl.create_default_context()
    tls_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
    try:
        headers = [
            f"GET {path_and_query} HTTP/1.1",
            f"Host: {host}",
            "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept: text/html,application/xml,*/*",
            "Connection: close",
        ]
        if session_cookie:
            headers.append(f"Cookie: BREEZESESSION={session_cookie}")
        tls_sock.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("utf-8"))

        chunks: List[bytes] = []
        while True:
            try:
                chunk = tls_sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
            except socket.timeout:
                break
    finally:
        tls_sock.close()

    data = b"".join(chunks)
    sep = data.find(b"\r\n\r\n")
    if sep == -1:
        raise RuntimeError(f"Invalid HTTP response from {host}")
    head_raw = data[:sep].decode("utf-8", errors="replace")
    body = data[sep + 4 :]

    first_line = head_raw.splitlines()[0] if head_raw else ""
    m_status = re.search(r"\s(\d{3})\b", first_line)
    status_code = int(m_status.group(1)) if m_status else 0

    if "transfer-encoding: chunked" in head_raw.lower():
        body = _unchunk(body)

    return status_code, head_raw, body.decode("utf-8", errors="replace")


def _parse_http_headers(head_raw: str) -> Dict[str, str]:
    headers: Dict[str, str] = {}
    for line in head_raw.splitlines()[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return headers


def _norm_id(val: Any) -> str:
    """
    Normalize Adobe Connect AMF0 numeric/string IDs (e.g., 15.0, 15, '15.0', '15')
    to canonical string form ('15') so SharedObject slots and numeric fields match.
    """
    if val is None or isinstance(val, bool):
        return ""
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if val != val:  # NaN
            return ""
        return str(int(val)) if val.is_integer() else str(val)
    s = str(val).strip()
    if not s or s.lower() in ("none", "null", "undefined", "nan"):
        return ""
    if re.fullmatch(r"-?\d+\.0+", s):
        return s.split(".", 1)[0]
    return s


def _encode_http_target(path: str, query: str) -> str:
    """
    Percent-encode spaces and non-ASCII UTF-8 bytes in HTTP/1.1 request-target while
    preserving valid existing %XX escapes and URL delimiters.
    """
    raw_path = path or "/"
    # Avoid double-encoding valid %XX sequences while encoding spaces & Persian UTF-8
    safe_path = urllib.parse.quote(raw_path, safe="/:@!$&'()*+,;=-._~%")
    if not query:
        return safe_path
    safe_query = urllib.parse.quote(query, safe="=&/:@!$'()*+,;=-._~%?")
    return f"{safe_path}?{safe_query}"


def _sanitize_url_for_log(url: str) -> str:
    """Strip sensitive query tokens (ticket/session) before writing URLs to user logs."""
    try:
        p = urllib.parse.urlparse(url)
        return f"{p.scheme}://{p.netloc}{p.path}"
    except Exception:
        return url.split("?", 1)[0]


def direct_https_get_bytes(
    net: DirectNetworkConfig,
    url: str,
    session_cookie: Optional[str] = None,
    referer: Optional[str] = None,
    timeout: float = 25.0,
    max_bytes: int = 35 * 1024 * 1024,
    max_redirects: int = 5,
) -> Tuple[int, str, bytes, str]:
    """
    Binary-safe HTTP(S) GET over DirectNetworkConfig (bypassing VPN/system proxies).
    Properly percent-encodes spaces/UTF-8 filenames, follows redirects, respects
    Content-Length, handles chunked/gzip/deflate, and caps response size.
    Returns (status_code, content_type, body_bytes, final_url).
    """
    current_url = url.strip()
    for _ in range(max_redirects + 1):
        parsed = urllib.parse.urlparse(current_url)
        scheme = (parsed.scheme or "https").lower()
        host = parsed.hostname or ""
        if not host:
            raise ValueError(f"Invalid URL (missing host): {current_url}")
        port = parsed.port or (443 if scheme == "https" else 80)
        path_q = _encode_http_target(parsed.path or "/", parsed.query or "")
        host_header = f"{host}:{port}" if parsed.port else host

        raw_sock, _ip = net.open_tcp(host, port, timeout=timeout)
        if scheme == "https":
            ctx = ssl.create_default_context()
            conn_sock: socket.socket = ctx.wrap_socket(raw_sock, server_hostname=host)
        else:
            conn_sock = raw_sock

        try:
            req_lines = [
                f"GET {path_q} HTTP/1.1",
                f"Host: {host_header}",
                "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept: image/avif,image/webp,image/apng,image/*,application/pdf,*/*;q=0.8",
                "Accept-Encoding: gzip, deflate",
                "Connection: close",
            ]
            if referer:
                req_lines.append(f"Referer: {referer}")
            if session_cookie:
                req_lines.append(f"Cookie: BREEZESESSION={session_cookie}")
            conn_sock.sendall(("\r\n".join(req_lines) + "\r\n\r\n").encode("ascii"))

            buf = bytearray()
            header_end = -1
            expected_len: Optional[int] = None
            is_chunked = False
            while True:
                try:
                    chunk = conn_sock.recv(65536)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    if len(buf) > max_bytes + 65536:
                        raise RuntimeError(f"Response exceeded size limit ({max_bytes} bytes)")
                    if header_end == -1:
                        sep = buf.find(b"\r\n\r\n")
                        if sep != -1:
                            header_end = sep
                            head_probe = bytes(buf[:sep]).decode("utf-8", errors="replace")
                            hdrs_probe = _parse_http_headers(head_probe)
                            is_chunked = "chunked" in hdrs_probe.get("transfer-encoding", "").lower()
                            if not is_chunked and "content-length" in hdrs_probe:
                                try:
                                    expected_len = int(hdrs_probe["content-length"].strip())
                                except (TypeError, ValueError):
                                    expected_len = None
                    if header_end != -1 and expected_len is not None:
                        if len(buf) - (header_end + 4) >= expected_len:
                            break
                except socket.timeout:
                    break
        finally:
            try:
                conn_sock.close()
            except Exception:
                pass

        data = bytes(buf)
        sep = data.find(b"\r\n\r\n")
        if sep == -1:
            raise RuntimeError(f"Invalid HTTP response from {host}")
        head_raw = data[:sep].decode("utf-8", errors="replace")
        body = data[sep + 4 :]

        first_line = head_raw.splitlines()[0] if head_raw else ""
        m_status = re.search(r"\s(\d{3})\b", first_line)
        status_code = int(m_status.group(1)) if m_status else 0
        hdrs = _parse_http_headers(head_raw)

        if status_code in (301, 302, 303, 307, 308) and hdrs.get("location"):
            current_url = urllib.parse.urljoin(current_url, hdrs["location"].strip())
            continue

        if "chunked" in hdrs.get("transfer-encoding", "").lower():
            body = _unchunk(body)

        enc = hdrs.get("content-encoding", "").lower()
        if "gzip" in enc:
            try:
                body = gzip.decompress(body)
            except Exception:
                pass
        elif "deflate" in enc:
            try:
                body = zlib.decompress(body)
            except Exception:
                try:
                    body = zlib.decompress(body, -zlib.MAX_WBITS)
                except Exception:
                    pass

        return status_code, hdrs.get("content-type", ""), body, current_url

    raise RuntimeError(f"Too many HTTP redirects for {url}")


def resolve_ac_url(
    base_url: str,
    target_url: str,
    extra_params: Optional[Dict[str, Any]] = None,
) -> str:
    """Resolve an Adobe Connect content URL (absolute, root-relative, or relative) safely."""
    raw = str(target_url or "").strip()
    if not raw:
        return ""
    if raw.startswith("./"):
        raw = raw[2:]
    parsed_base = urllib.parse.urlparse(base_url)
    origin = f"{parsed_base.scheme or 'https'}://{parsed_base.netloc}" if parsed_base.netloc else base_url
    if raw.startswith("//"):
        base_scheme = parsed_base.scheme or "https"
        resolved = f"{base_scheme}:{raw}"
    elif raw.startswith(("http://", "https://")):
        resolved = raw
    elif raw.startswith("/"):
        resolved = urllib.parse.urljoin(origin + "/", raw)
    elif raw.startswith(("_a", "system/", "content/", "common/", "api/")):
        # Adobe Connect asset paths like '_a12345/p67890/output/...' are always origin-root paths
        resolved = f"{origin}/{raw}"
    else:
        resolved = urllib.parse.urljoin(base_url if base_url.endswith("/") else base_url + "/", raw)

    if isinstance(extra_params, dict) and extra_params:
        parsed = urllib.parse.urlparse(resolved)
        existing_qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        add_pairs: List[Tuple[str, str]] = []
        for k, v in extra_params.items():
            ks = str(k).strip()
            if not ks or ks in existing_qs or v is None:
                continue
            add_pairs.append((ks, str(v)))
        if add_pairs:
            extra_q = urllib.parse.urlencode(add_pairs)
            new_q = f"{parsed.query}&{extra_q}" if parsed.query else extra_q
            resolved = urllib.parse.urlunparse(parsed._replace(query=new_q))
    return resolved


def extract_so_item_value(change_item: Dict[str, Any]) -> Tuple[Optional[str], str, Any]:
    """
    Extract (slot_name, change_code, unpacked_value) from an Adobe Connect SOSync changeList item.
    Matches the official HTML5 SharedObject.handleOnSyncMessage convention where live server
    values are carried inside oldValue.arg_0 (with fallback to newValue/value).
    """
    slot = str(change_item.get("name", "")).strip() or None
    code = str(change_item.get("code", "")).strip().lower()
    if code in ("delete", "clear"):
        return slot, code, None

    for key in ("oldValue", "newValue", "value"):
        if key not in change_item:
            continue
        val = change_item.get(key)
        if val is None:
            continue
        if isinstance(val, dict) and "arg_0" in val:
            return slot, code, val["arg_0"]
        return slot, code, val
    return slot, code, None


def parse_room_url(raw_url: str, override_session: Optional[str] = None) -> Tuple[str, str, str]:
    """Return (host, room_path, session_token) from an Adobe Connect room URL."""
    url = raw_url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc
    path = parsed.path or "/"
    if not path.endswith("/"):
        path += "/"
    qs = urllib.parse.parse_qs(parsed.query)
    session = override_session or (qs.get("session", [None])[0])
    if not host:
        raise ValueError("Invalid URL: missing hostname.")
    if not session:
        raise ValueError(
            "No 'session=' parameter found in URL. Pass a full room URL with ?session=... or use --session."
        )
    return host, path, session


def fetch_common_info(net: DirectNetworkConfig, host: str, session: str) -> Dict[str, str]:
    status, _head, body = direct_https_get(net, host, "/api/xml?action=common-info", session_cookie=session)
    if status != 200:
        raise RuntimeError(f"common-info returned HTTP {status}")
    info: Dict[str, str] = {}
    for tag, key in [("name", "user_name"), ("login", "user_login"), ("version", "version")]:
        m = re.search(rf"<{tag}>([^<]*)</{tag}>", body)
        if m:
            info[key] = html.unescape(m.group(1))
    m_user = re.search(r'user-id="([^"]+)"', body)
    if m_user:
        info["user_id"] = m_user.group(1)
    m_tz = re.search(r'time-zone-java-id="([^"]+)"', body)
    if m_tz:
        info["timezone"] = m_tz.group(1)
    return info


def fetch_launch_params(net: DirectNetworkConfig, host: str, path: str, session: str) -> Tuple[str, Dict[str, str]]:
    query = urllib.parse.urlencode({"session": session, "html-view": "true"})
    status, _head, page = direct_https_get(net, host, f"{path}?{query}", session_cookie=session)
    if status != 200:
        raise RuntimeError(f"Room launch page returned HTTP {status}")

    m_title = re.search(r"<title[^>]*>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    room_title = html.unescape(m_title.group(1)).strip() if m_title else path

    m_swf = re.search(r"var\s+swfParam\s*=\s*'([^']+)';", page)
    if not m_swf:
        raise RuntimeError(
            "Could not find room launch parameters (swfParam). "
            "Your session token may have expired or the room may require login."
        )

    decoded = urllib.parse.unquote(urllib.parse.unquote(m_swf.group(1)))
    params: Dict[str, str] = {}
    for part in decoded.replace(";", "&").split("&"):
        if "=" in part:
            k, v = part.split("=", 1)
            params[k] = v

    for required in ("ticket", "connectors", "connector_proto", "appInstance"):
        if not params.get(required):
            raise RuntimeError(f"Missing required launch parameter '{required}'. Session may be invalid.")
    return room_title, params


def parse_proto_list(raw: str, default_proto: str, default_port: int) -> List[Tuple[str, int]]:
    items: List[Tuple[str, int]] = []
    for entry in (raw or "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        if ":" in entry:
            p, pt = entry.split(":", 1)
            items.append((p.strip(), int(pt.strip())))
        else:
            items.append((entry, default_port))
    return items or [(default_proto, default_port)]


def format_timestamp(when_ms: Any) -> str:
    try:
        ts_sec = float(when_ms) / 1000.0
        # Display local system time (Iran Standard Time UTC+03:30 on Tehran machines)
        dt = datetime.fromtimestamp(ts_sec)
        return dt.strftime("%H:%M:%S")
    except Exception:
        return datetime.now().strftime("%H:%M:%S")


def extract_pod_info(change_item: Dict[str, Any]) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    pod_id = _norm_id(change_item.get("name")) or None
    for candidate_key in ("oldValue", "newValue", "value"):
        val = change_item.get(candidate_key)
        if isinstance(val, dict):
            if isinstance(val.get("arg_0"), dict):
                return pod_id, val["arg_0"]
            return pod_id, val
    return pod_id, None


class AdobeConnectChatWatcher:
    def __init__(
        self,
        net: DirectNetworkConfig,
        host: str,
        path: str,
        session: str,
        history_count: int = 200,
        beep: bool = False,
        log_path: Optional[Path] = None,
        rtl_fix: bool = False,
        debug: bool = False,
        auto_reconnect: bool = True,
        on_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        auto_repeat: bool = True,
        repeat_count: int = 3,
        repeat_window: float = 60.0,
        repeat_cooldown: float = 120.0,
        repeat_distinct_users: bool = True,
        greeting_enabled: bool = False,
        greeting_text: str = "",
        greeting_already_sent: bool = False,
        greeting_delay: float = 1.8,
        receive_shared_media: bool = True,
        receive_screen_share: bool = True,
        receive_voice: bool = True,
        on_audio_pcm: Optional[Callable[[str, str, bytes, float], None]] = None,
    ) -> None:
        self.net = net
        self.host = host
        self.path = path
        self.session = session
        self.history_count = history_count
        self.beep = beep
        self.log_path = log_path
        self.rtl_fix = rtl_fix
        self.debug = debug
        self.auto_reconnect = auto_reconnect
        self.on_event = on_event
        self.repeat_detector = RepeatDetector(
            enabled=auto_repeat,
            threshold=repeat_count,
            window_seconds=repeat_window,
            cooldown_seconds=repeat_cooldown,
            distinct_users=repeat_distinct_users,
        )
        self.greeting_enabled = bool(greeting_enabled)
        self.greeting_text = str(greeting_text or "").strip()
        self.greeting_delay = max(0.0, float(greeting_delay))
        self.session_hash = make_session_hash(host, path, session)
        self._greeting_sent = bool(greeting_already_sent)
        self._pending_greeting: Optional[Tuple[str, float]] = None

        self.receive_shared_media = bool(receive_shared_media)
        self.receive_screen_share = bool(receive_screen_share)
        self.receive_voice = bool(receive_voice)
        self.on_audio_pcm = on_audio_pcm
        self.launch_params: Dict[str, str] = {}
        self._base_url: str = f"https://{self.host}{self.path}"

        self.my_user_id: Optional[str] = None
        self.my_room_user_id: str = ""
        self.my_user_name: str = ""
        self.my_role: str = "viewer"
        self.my_enhanced_rights: Dict[str, Any] = {}
        self.my_user_status: int = 0
        self.hand_raised: bool = False
        self.voip_enabled_for_participants: bool = False
        self.has_mic_rights: bool = False
        self.my_mic_connecting: bool = False
        self.my_mic_connected: bool = False
        self.my_mic_publishing: bool = False
        self.my_mic_muted: bool = False
        self._my_voip_stream_id: str = ""
        self._my_voip_user_obj: Dict[str, Any] = {}
        self._my_pub_ns_id: str = ""
        self._my_pub_stream_name: str = ""
        self._my_pub_ready: bool = False
        self._last_vad_emit_mono: float = 0.0
        self._last_vad_speaking: bool = False
        self.room_title: str = ""
        self.seen_keys: Set[Tuple[str, str, str, str]] = set()
        self.chat_pods: Dict[str, str] = {}  # pod_id -> pod_name
        self._active_chat_pod_id: Optional[str] = None
        self._logged_in: bool = False
        self._greeting_retries: int = 0
        self.history_responders: Dict[str, str] = {}  # responderId -> pod_id
        self._online_users: Set[str] = set()
        self._user_names: Dict[str, str] = {}
        self.next_responder_id = 1
        self._stop = False
        self._active_ws: Optional[websocket.WebSocket] = None
        self._ws_send_lock = threading.Lock()

        # Live VoIP / Voice reception state (multi-speaker)
        self.voip_users: Dict[str, Dict[str, Any]] = {}        # uid -> voipUsers SO descriptor
        self._active_audio_streams: Dict[str, Dict[str, Any]] = {}  # ns_id -> audio stream info + decoder
        self._stream_audio_ns: Dict[str, str] = {}             # stream_id -> ns_id
        self._uid_audio_ns: Dict[str, str] = {}                # uid -> ns_id

        # Share Pod / File Share / PDF / Whiteboard / Live Screen Share state
        self._share_lock = threading.Lock()
        self.share_pods: Dict[str, str] = {}          # pod_id -> pod_name (FtContent)
        self.file_share_pods: Dict[str, str] = {}     # pod_id -> pod_name (FtFileShare)
        self.content_db: Dict[str, Dict[str, Any]] = {}  # ctID str -> ContentDescriptor dict
        self.stream_list: Dict[str, Dict[str, Any]] = {} # streamID str -> StreamDescriptor dict
        self.share_pod_state: Dict[str, Dict[str, Any]] = {}  # pod_id -> active ctID / sharerID / sig
        self._subscribed_pdf_sos: Set[str] = set()
        self._subscribed_wb_sos: Set[str] = set()
        self._pdf_renderers: Dict[str, Any] = {}      # ctID -> PdfSlideRenderer
        self._pdf_pages: Dict[str, int] = {}          # ctID -> 1-based page
        self._pdf_pod_map: Dict[str, str] = {}        # ctID -> pod_id
        self._pod_base_image: Dict[str, bytes] = {}   # pod_id -> latest base image/pdf PNG for WB overlay
        self._pod_latest_item: Dict[str, Dict[str, Any]] = {}  # pod_id -> latest emitted base item metadata
        self._pod_overlay_wb: Dict[str, str] = {}     # pod_id -> overlay wbCTID (if any)
        self._wb_renderers: Dict[Tuple[str, str], Any] = {}  # (wb_ctID, page_id) -> WhiteboardCanvasRenderer
        self._wb_pages: Dict[str, str] = {}           # wb_ctID -> current page id
        self._wb_meta: Dict[str, Dict[str, Any]] = {} # wb_ctID -> {pod_id, overlay, title}
        self._wb_render_scheduled: Set[str] = set()   # wb_ctID with pending coalesced render
        self._active_screen_streams: Dict[str, Dict[str, Any]] = {}  # ns_id -> stream info + decoder
        self._pod_screen_ns: Dict[str, str] = {}      # pod_id -> ns_id
        self._seen_file_share_keys: Set[str] = set()
        self._fetched_share_sigs: Set[str] = set()
        self._missing_ct_logged: Set[str] = set()
        self._next_ns_num: int = 1
        self._share_executor: Optional[ThreadPoolExecutor] = None
        self._session_gen: int = 0

    def _ws_send(self, ws: websocket.WebSocket, data: str) -> None:
        with self._ws_send_lock:
            ws.send(data)

    def _ws_send_binary(self, ws: websocket.WebSocket, data: bytes) -> None:
        with self._ws_send_lock:
            ws.send(data, opcode=websocket.ABNF.OPCODE_BINARY)

    def _room_uid_arg(self) -> Any:
        uid = _norm_id(self.my_room_user_id)
        if uid.isdigit():
            return int(uid)
        return uid

    def _is_self_uid(self, uid: str) -> bool:
        u = _norm_id(uid)
        if not u:
            return False
        if self.my_room_user_id and u == _norm_id(self.my_room_user_id):
            return True
        if self.my_user_id and u == _norm_id(self.my_user_id):
            return True
        return False

    def get_mic_state(self) -> Dict[str, Any]:
        return {
            "room_user_id": self.my_room_user_id,
            "role": self.my_role,
            "hand_raised": self.hand_raised,
            "voip_for_participants": self.voip_enabled_for_participants,
            "has_mic_rights": self.has_mic_rights,
            "mic_connecting": self.my_mic_connecting,
            "mic_connected": self.my_mic_connected,
            "mic_publishing": self.my_mic_publishing,
            "mic_muted": self.my_mic_muted,
        }

    def _emit_mic_state(self, event_name: str = "mic_state", extra: Optional[Dict[str, Any]] = None) -> None:
        payload = self.get_mic_state()
        if extra:
            payload.update(extra)
        self._emit(event_name, payload)

    def _recompute_mic_rights(self, ws: Optional[websocket.WebSocket] = None, announce: bool = True) -> None:
        prev = self.has_mic_rights
        role_ok = self.my_role in ("owner", "presenter")
        enhanced_ok = bool(self.my_enhanced_rights.get("FtVoice"))
        self.has_mic_rights = bool(role_ok or self.voip_enabled_for_participants or enhanced_ok)
        if self.has_mic_rights != prev:
            if self.has_mic_rights and announce:
                self._emit("log", {"level": "info", "text": "🎙 میزبان دسترسی میکروفون را برای شما فعال کرد!"})
                self._emit_mic_state("mic_state", {"rights_just_granted": True})
            elif not self.has_mic_rights:
                if self.my_mic_connected or self.my_mic_connecting:
                    self._stop_my_publish_stream(ws)
                    self.my_mic_connecting = False
                    self.my_mic_connected = False
                    self.my_mic_publishing = False
                if announce:
                    self._emit("log", {"level": "warn", "text": "🔇 دسترسی میکروفون شما توسط میزبان بسته شد."})
                self._emit_mic_state("mic_state", {"rights_just_revoked": True})
        else:
            self._emit_mic_state("mic_state")

    def set_hand_raised(self, raised: bool) -> bool:
        """Raise or lower hand in Adobe Connect to request speaking permission from host."""
        ws = self._active_ws
        if ws is None or not self._logged_in or not self.my_room_user_id:
            return False
        uid_arg = self._room_uid_arg()
        flag = bool(raised)
        full_name = self.my_user_name or self._user_names.get(self.my_room_user_id, "") or "دانشجو"
        new_status = ((self.my_user_status // 10) * 10 + 1) if flag else ((self.my_user_status // 10) * 10)
        try:
            if self.my_role == "viewer":
                self._ws_send(ws, json.dumps({
                    "type": "NCFunc",
                    "method": "call",
                    "method-name": "userMgrCall",
                    "params": ["raiseHandQueueRequest", [uid_arg, flag, full_name]],
                }))
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "call",
                "method-name": "userMgrCall",
                "params": ["createRaiseHandToast", [uid_arg, self.my_role, flag]],
            }))
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "call",
                "method-name": "userMgrCall",
                "params": ["setUserStatusAt", [uid_arg, new_status]],
            }))
            self.my_user_status = new_status
            self.hand_raised = flag
            self._emit("log", {
                "level": "info",
                "text": "✋ درخواست اجازه صحبت (دست بالا) برای میزبان ارسال شد." if flag else "دست پایین آورده شد.",
            })
            self._emit_mic_state("mic_state")
            return True
        except Exception as exc:
            self._emit("log", {"level": "error", "text": f"خطا در ارسال درخواست اجازه صحبت: {exc}"})
            return False

    def connect_my_mic(self) -> Optional[str]:
        """Connect our microphone to Adobe Connect VoIP (requires host mic rights)."""
        ws = self._active_ws
        if ws is None or not self._logged_in or not self.my_room_user_id:
            return "ابتدا باید به کلاس متصل باشید."
        if not self.has_mic_rights:
            return "هنوز دسترسی میکروفون ندارید. ابتدا روی «اجازه صحبت» بزنید تا میزبان مجوز دهد."
        if self.my_mic_connected or self.my_mic_connecting:
            return None
        uid_arg = self._room_uid_arg()
        full_name = self.my_user_name or self._user_names.get(self.my_room_user_id, "") or "دانشجو"
        voip_desc = {
            "userName": full_name,
            "isMuted": False,
            "isSpeaking": False,
            "activityLevel": 0,
        }
        try:
            self.my_mic_connecting = True
            self.my_mic_muted = False
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "call",
                "method-name": "voipCall",
                "params": ["addVoipUser", [uid_arg, voip_desc, True]],
            }))
            self._emit("log", {"level": "info", "text": "🎤 در حال اتصال میکروفون به اتاق کلاس..."})
            self._emit_mic_state("mic_state")
            return None
        except Exception as exc:
            self.my_mic_connecting = False
            self._emit_mic_state("mic_state")
            return f"خطا در اتصال میکروفون: {exc}"

    def set_my_mic_muted(self, muted: bool) -> bool:
        """Mute or unmute our active Adobe Connect microphone without disconnecting."""
        ws = self._active_ws
        if ws is None or not self._logged_in or not self.my_room_user_id:
            return False
        if not (self.my_mic_connected or self.my_mic_connecting):
            return False
        flag = bool(muted)
        self.my_mic_muted = flag
        uid_arg = self._room_uid_arg()
        voip_obj = dict(self._my_voip_user_obj or {})
        voip_obj.setdefault("userName", self.my_user_name or "دانشجو")
        voip_obj["isMuted"] = flag
        if flag:
            voip_obj["isSpeaking"] = False
            voip_obj["activityLevel"] = 0
        self._my_voip_user_obj = voip_obj
        try:
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "call",
                "method-name": "voipCall",
                "params": ["updateVoipUser", [uid_arg, voip_obj]],
            }))
            self._emit("log", {
                "level": "info",
                "text": "🔇 میکروفون شما بی‌صدا شد." if flag else "🎙 میکروفون شما وصل شد (در حال صحبت).",
            })
            self._emit_mic_state("mic_state")
            return True
        except Exception as exc:
            self._emit("log", {"level": "error", "text": f"خطا در تغییر وضعیت میکروفون: {exc}"})
            return False

    def disconnect_my_mic(self) -> bool:
        """Disconnect our microphone from Adobe Connect VoIP and stop publishing."""
        ws = self._active_ws
        self._stop_my_publish_stream(ws)
        was_active = self.my_mic_connected or self.my_mic_connecting
        self.my_mic_connecting = False
        self.my_mic_connected = False
        self.my_mic_publishing = False
        self.my_mic_muted = False
        self._my_voip_stream_id = ""
        self._my_voip_user_obj = {}
        if ws is not None and self._logged_in and self.my_room_user_id and was_active:
            try:
                self._ws_send(ws, json.dumps({
                    "type": "NCFunc",
                    "method": "call",
                    "method-name": "voipCall",
                    "params": ["removeVoipUser", [self._room_uid_arg()]],
                }))
            except Exception:
                pass
        if was_active:
            self._emit("log", {"level": "info", "text": "🎤 اتصال میکروفون قطع شد."})
        self._emit_mic_state("mic_state")
        return True

    def _stop_my_publish_stream(self, ws: Optional[websocket.WebSocket]) -> None:
        ns_id = self._my_pub_ns_id
        self._my_pub_ns_id = ""
        self._my_pub_stream_name = ""
        self._my_pub_ready = False
        self.my_mic_publishing = False
        if ns_id and ws is not None:
            try:
                self._ws_send(ws, json.dumps({"type": "NSFunc", "method": "stop", "nsId": ns_id}))
                self._ws_send(ws, json.dumps({"type": "NCFunc", "method": "destroyNetStream", "nsId": ns_id}))
            except Exception:
                pass

    def _maybe_start_my_publish_stream(self, ws: websocket.WebSocket) -> None:
        sid = _norm_id(self._my_voip_stream_id)
        if not sid:
            return
        sdesc = self.stream_list.get(sid)
        if not isinstance(sdesc, dict):
            return
        stream_name = str(sdesc.get("streamName") or "").strip()
        if not stream_name:
            return
        if self._my_pub_ns_id and self._my_pub_stream_name == stream_name:
            return
        self._stop_my_publish_stream(ws)
        ns_id = f"nsID_{self._next_ns_num}"
        self._next_ns_num += 1
        self._my_pub_ns_id = ns_id
        self._my_pub_stream_name = stream_name
        self._my_pub_ready = False
        self._ws_send(ws, json.dumps({
            "type": "NCFunc",
            "method": "createNetStream",
            "nsId": ns_id,
            "mediaAvailable": True,
            "streamName": stream_name,
        }))

    def send_mic_audio_flv_payload(self, flv_payload: bytes, rms: float = 0.0) -> bool:
        """Wrap an encoded FLV audio tag (0x6A + Nellymoser) into Adobe Connect binary NS packet and send."""
        ws = self._active_ws
        ns_id = self._my_pub_ns_id
        if (
            ws is None
            or not self._my_pub_ready
            or not ns_id
            or self.my_mic_muted
            or not flv_payload
        ):
            return False
        ns_bytes = ns_id.encode("utf-8")
        ts_ms = int(time.time() * 1000) & 0xFFFFFFFF
        pkt = struct.pack("!BII", NS_PKT_AUDIO, ts_ms, len(ns_bytes)) + ns_bytes + flv_payload
        try:
            self._ws_send_binary(ws, pkt)
        except Exception:
            return False

        # Throttled VAD speaking status updates so host/classmates see our live mic wave
        now = time.monotonic()
        speaking = rms >= 0.04
        if (speaking != self._last_vad_speaking and (now - self._last_vad_emit_mono) >= 0.35) or (
            speaking and (now - self._last_vad_emit_mono) >= 1.2
        ):
            self._last_vad_emit_mono = now
            self._last_vad_speaking = speaking
            voip_obj = dict(self._my_voip_user_obj or {})
            voip_obj.setdefault("userName", self.my_user_name or "دانشجو")
            voip_obj["isMuted"] = False
            voip_obj["isSpeaking"] = speaking
            voip_obj["activityLevel"] = int(max(0, min(100, round(rms * 100))))
            self._my_voip_user_obj = voip_obj
            try:
                self._ws_send(ws, json.dumps({
                    "type": "NCFunc",
                    "method": "call",
                    "method-name": "voipCall",
                    "params": ["updateVoipUser", [self._room_uid_arg(), voip_obj]],
                }))
            except Exception:
                pass
        return True

    def _pick_target_chat_pod(self, explicit_pod_id: Optional[str] = None) -> Optional[str]:
        if explicit_pod_id and str(explicit_pod_id) in self.chat_pods:
            return str(explicit_pod_id)
        if self._active_chat_pod_id and self._active_chat_pod_id in self.chat_pods:
            return self._active_chat_pod_id
        if self.chat_pods:
            return next(iter(self.chat_pods.keys()))
        return None

    def configure_greeting(self, enabled: bool, text: str) -> None:
        self.greeting_enabled = bool(enabled)
        self.greeting_text = str(text or "").strip()
        if not self.greeting_enabled or not self.greeting_text:
            self._pending_greeting = None
            return
        # If user enabled greeting while already in a room and greeting hasn't been sent yet, schedule it!
        if self._logged_in and not self._greeting_sent and self._pending_greeting is None:
            pod_id = self._pick_target_chat_pod()
            if pod_id:
                self._greeting_retries = 0
                self._pending_greeting = (pod_id, time.monotonic() + 0.5)

    def reset_greeting_sent(self) -> None:
        self._greeting_sent = False
        self._greeting_retries = 0
        if self._logged_in and self.greeting_enabled and self.greeting_text:
            pod_id = self._pick_target_chat_pod()
            if pod_id:
                self._pending_greeting = (pod_id, time.monotonic() + 0.5)

    def _maybe_send_pending_greeting(self, logged_in: bool) -> None:
        if (
            not logged_in
            or self._greeting_sent
            or not self.greeting_enabled
            or not self.greeting_text
            or self._pending_greeting is None
        ):
            return
        scheduled_pod_id, send_at = self._pending_greeting
        if time.monotonic() < send_at:
            return
        self._pending_greeting = None
        clean_text = self.greeting_text.strip()[:1024]
        if not clean_text:
            return
        # Prefer the active chat pod (where real messages/history live) over the first discovered pod
        pod_id = self._pick_target_chat_pod() or scheduled_pod_id
        sent_ok = self.send_chat_message(pod_id, clean_text)
        if sent_ok:
            self._greeting_sent = True
            self._greeting_retries = 0
            pod_name = self.chat_pods.get(pod_id, f"Chat {pod_id}")
            if self.on_event:
                self._emit("greeting_sent", {
                    "session_hash": self.session_hash,
                    "pod_id": pod_id,
                    "pod_name": pod_name,
                    "text": clean_text,
                })
                self._emit("log", {
                    "level": "info",
                    "text": f"👋 پیام ورود ارسال شد (فقط یک‌بار برای این سشن در {pod_name}): «{clean_text}»",
                })
            else:
                disp = format_bidi(clean_text, self.rtl_fix)
                print(f"{Fore.CYAN}[پیام ورود] {Style.BRIGHT}{disp}{Style.RESET_ALL}")
        elif self._greeting_retries < 2:
            self._greeting_retries += 1
            self._pending_greeting = (pod_id, time.monotonic() + 2.0)

    def configure_auto_repeat(
        self,
        enabled: bool,
        threshold: int = 3,
        window_seconds: float = 60.0,
        cooldown_seconds: float = 120.0,
        distinct_users: bool = True,
    ) -> None:
        self.repeat_detector.configure(
            enabled=enabled,
            threshold=threshold,
            window_seconds=window_seconds,
            cooldown_seconds=cooldown_seconds,
            distinct_users=distinct_users,
        )

    def send_manual_message(self, text: str, pod_id: Optional[str] = None) -> bool:
        """Send a user-typed public chat message to the specified or active chat pod."""
        target_pod = self._pick_target_chat_pod(pod_id)
        if not target_pod:
            return False
        return self.send_chat_message(str(target_pod), text)

    def send_chat_message(self, pod_id: str, text: str) -> bool:
        """Send ONLY plain message text (never sender name) to public chat in pod_id."""
        clean_text = str(text).strip()[:1024]
        if not clean_text:
            return False
        ws = self._active_ws
        if ws is None:
            return False
        payload = {
            "type": "NCFunc",
            "method": "call",
            "method-name": "clientToServerCall",
            # [k_TYPE_EVERYONE=0, text, recipientId=-1, color="Default", typingStatus=-1]
            "params": [str(pod_id), "sendMessage", [0, clean_text, -1, "Default", -1]],
        }
        try:
            self._ws_send(ws, json.dumps(payload))
            return True
        except Exception as exc:
            if self.on_event:
                self._emit("log", {"level": "error", "text": f"خطا در ارسال خودکار پیام: {exc}"})
            else:
                print(f"{Fore.RED}[!] Auto-send failed: {exc}{Style.RESET_ALL}")
            return False

    def _emit(self, event_type: str, payload: Dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event_type, payload)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop = True
        ws = self._active_ws
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass

    def _log_file(self, line: str) -> None:
        if not self.log_path:
            return
        try:
            with _LOG_FILE_LOCK:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except Exception as exc:
            if not self.on_event:
                print(f"{Fore.RED}[!] Failed to write log file: {exc}")
            else:
                self._emit("log", {"level": "error", "text": f"خطا در ذخیره فایل لاگ: {exc}"})

    def _make_dedup_key(self, pod_id: str, msg: Dict[str, Any]) -> Tuple[str, str, str, str]:
        return (
            str(pod_id),
            str(msg.get("when", "")),
            str(msg.get("fromPID", "") or msg.get("fromName", "")),
            str(msg.get("text", "")),
        )

    def _print_message(self, pod_id: str, msg: Dict[str, Any], is_history: bool = False) -> None:
        if not isinstance(msg, dict):
            return
        if msg.get("typingStatus") in TYPING_STATUS_CODES:
            return
        text = msg.get("text")
        if text is None or str(text) == "":
            return

        key = self._make_dedup_key(pod_id, msg)
        if key in self.seen_keys:
            return
        self.seen_keys.add(key)

        when_str = format_timestamp(msg.get("when"))
        sender = str(msg.get("fromName") or "ناشناس").strip()
        recipient = str(msg.get("toName") or "").strip()
        msg_type = msg.get("type", 0)
        try:
            msg_type = int(float(msg_type))
        except (TypeError, ValueError):
            msg_type = 0
        if pod_id in self.chat_pods:
            self._active_chat_pod_id = pod_id
        label, label_color = CHAT_TYPE_LABELS.get(msg_type, ("پیام", Fore.WHITE))
        pod_name = self.chat_pods.get(pod_id, f"Chat {pod_id}")

        target_info = f" -> {recipient}" if (msg_type == 2 and recipient) else ""
        from_pid_norm = _norm_id(msg.get("fromPID"))
        is_me = bool(self.my_user_id and from_pid_norm == _norm_id(self.my_user_id))
        sender_color = Fore.CYAN if is_me else Fore.LIGHTYELLOW_EX

        plain_line = f"{datetime.now().strftime('%Y-%m-%d')} [{when_str}] [{label}{target_info}] ({pod_name}) {sender}: {text}"
        self._log_file(plain_line)

        if self.on_event:
            self._emit("message", {
                "pod_id": pod_id,
                "pod_name": pod_name,
                "when_str": when_str,
                "when_ms": msg.get("when"),
                "sender": sender,
                "from_pid": str(msg.get("fromPID") or ""),
                "recipient": recipient,
                "type": msg_type,
                "label": label,
                "text": str(text),
                "is_history": is_history,
                "is_me": is_me,
            })
        else:
            disp_sender = format_bidi(sender, self.rtl_fix)
            disp_text = format_bidi(str(text), self.rtl_fix)
            disp_label = format_bidi(label, self.rtl_fix)
            disp_target = format_bidi(target_info, self.rtl_fix)

            prefix = "[تاریخچه]" if is_history else "[جدید]"
            prefix_color = Style.DIM if is_history else f"{Style.BRIGHT}{Fore.GREEN}"
            pod_tag = f" ({format_bidi(pod_name, self.rtl_fix)})" if len(self.chat_pods) > 1 else ""

            print(
                f"{prefix_color}{prefix}{Style.RESET_ALL} "
                f"{Fore.BLUE}[{when_str}]{Style.RESET_ALL} "
                f"{label_color}[{disp_label}{disp_target}]{Style.RESET_ALL}{pod_tag} "
                f"{sender_color}{disp_sender}{Style.RESET_ALL}: "
                f"{Style.BRIGHT}{disp_text}{Style.RESET_ALL}"
            )

        if not is_history and self.beep and not is_me:
            beep_notification()

        # Auto-repeat bot: only live, public (type=0), non-self messages; sends ONLY message text
        if not is_history and not is_me and msg_type == 0:
            sender_key = from_pid_norm or sender.casefold()
            to_repeat = self.repeat_detector.record(pod_id, str(text), sender_key)
            if self.on_event and self.repeat_detector.enabled and self.repeat_detector.last_status:
                self._emit("repeat_status", dict(self.repeat_detector.last_status))
            if to_repeat:
                sent_ok = self.send_chat_message(pod_id, to_repeat)
                if sent_ok:
                    if self.on_event:
                        self._emit("auto_sent", {
                            "pod_id": pod_id,
                            "pod_name": pod_name,
                            "text": to_repeat,
                            "count": self.repeat_detector.threshold,
                        })
                        self._emit("log", {
                            "level": "info",
                            "text": f"🤖 ارسال خودکار ({self.repeat_detector.threshold} بار تکرار در {pod_name}): «{to_repeat}»",
                        })
                    else:
                        disp_rep = format_bidi(to_repeat, self.rtl_fix)
                        print(f"{Fore.MAGENTA}[ارسال خودکار] ({self.repeat_detector.threshold}x): {Style.BRIGHT}{disp_rep}{Style.RESET_ALL}")
                elif self.on_event:
                    self._emit("log", {
                        "level": "warn",
                        "text": f"⚠ ربات تکرار حد نصاب «{to_repeat}» را تشخیص داد اما ارسال WebSocket ناموفق بود.",
                    })

    def _subscribe_chat_pod(self, ws: websocket.WebSocket, pod_id: str, pod_name: str) -> None:
        if pod_id in self.chat_pods:
            return
        self.chat_pods[pod_id] = pod_name
        if self.on_event:
            self._emit("pod_found", {"pod_id": pod_id, "pod_name": pod_name})
            self._emit("log", {"level": "info", "text": f"پاد چت پیدا شد: {pod_name} (id={pod_id})"})
        else:
            print(
                f"{Fore.CYAN}[+] Chat pod found: {Style.BRIGHT}{format_bidi(pod_name, self.rtl_fix)}"
                f"{Style.RESET_ALL}{Fore.CYAN} (id={pod_id}){Style.RESET_ALL}"
            )
        # Subscribe to live messages SharedObject
        self._ws_send(ws, json.dumps({
            "type": "NCFunc",
            "method": "createAndConnectSharedObject",
            "soName": f"public/all/{pod_id}_message",
            "persistence": False,
        }))
        # Request existing chat history
        rid = str(self.next_responder_id)
        self.next_responder_id += 1
        self.history_responders[rid] = pod_id
        self._ws_send(ws, json.dumps({
            "type": "NCFunc",
            "method": "call",
            "method-name": "clientToServerCall",
            "params": [pod_id, "getHistory", []],
            "responderId": int(rid),
        }))
        # Schedule one-time greeting on the first discovered chat pod
        if (
            self.greeting_enabled
            and not self._greeting_sent
            and self.greeting_text.strip()
            and self._pending_greeting is None
        ):
            self._pending_greeting = (pod_id, time.monotonic() + self.greeting_delay)

    # ------------------------------------------------------------------ Share Pod / Images / PDF / Whiteboard / Screen Share
    def set_receive_shared_media(self, enabled: bool) -> None:
        self.receive_shared_media = bool(enabled)

    def set_receive_screen_share(self, enabled: bool) -> None:
        self.receive_screen_share = bool(enabled)
        if not self.receive_screen_share:
            ws = self._active_ws
            for pod_id in list(self._pod_screen_ns.keys()):
                self._stop_screen_stream_for_pod(ws, pod_id)

    def set_receive_voice(self, enabled: bool) -> None:
        flag = bool(enabled)
        self.receive_voice = flag
        ws = self._active_ws
        if not flag:
            for sid in list(self._stream_audio_ns.keys()):
                self._stop_audio_stream(ws, sid)
            self._emit_voip_roster()
        elif ws is not None:
            self._sync_all_voice_streams(ws)

    def _reset_audio_state(self) -> None:
        with self._share_lock:
            self.voip_users.clear()
            self._stream_audio_ns.clear()
            self._uid_audio_ns.clear()
            for st in self._active_audio_streams.values():
                dec = st.get("decoder")
                if dec is not None:
                    try:
                        dec.close()
                    except Exception:
                        pass
            self._active_audio_streams.clear()
        self._stop_my_publish_stream(None)
        self.my_room_user_id = ""
        self.my_role = "viewer"
        self.my_enhanced_rights = {}
        self.my_user_status = 0
        self.hand_raised = False
        self.voip_enabled_for_participants = False
        self.has_mic_rights = False
        self.my_mic_connecting = False
        self.my_mic_connected = False
        self.my_mic_publishing = False
        self.my_mic_muted = False
        self._my_voip_stream_id = ""
        self._my_voip_user_obj = {}
        self._emit("voice_speakers", {"speakers": []})
        self._emit_mic_state("mic_state")

    def _emit_voip_roster(self) -> None:
        roster: List[Dict[str, Any]] = []
        seen_uids: Set[str] = set()
        for uid, info in list(self.voip_users.items()):
            if not isinstance(info, dict):
                continue
            if self._is_self_uid(str(uid)):
                continue
            seen_uids.add(str(uid))
            name = str(info.get("userName") or self._user_names.get(str(uid)) or f"کاربر {uid}").strip()
            roster.append({
                "key": f"uid_{uid}",
                "uid": str(uid),
                "name": name,
                "is_muted": bool(info.get("isMuted", False)),
                "is_speaking": bool(info.get("isSpeaking", False)) and not bool(info.get("isMuted", False)),
                "stream_id": str(info.get("streamId") or ""),
            })
        for st in list(self._active_audio_streams.values()):
            uid = str(st.get("uid") or "")
            if uid and uid in seen_uids:
                continue
            roster.append({
                "key": str(st.get("speaker_key") or st.get("stream_id") or ""),
                "uid": uid,
                "name": str(st.get("user_name") or "سخنران"),
                "is_muted": False,
                "is_speaking": bool(st.get("logged_audio", False)),
                "stream_id": str(st.get("stream_id") or ""),
            })
        self._emit("voice_speakers", {"speakers": roster})

    def _stop_audio_stream(self, ws: Optional[websocket.WebSocket], stream_id: str) -> None:
        sid = str(stream_id or "")
        ns_id = self._stream_audio_ns.pop(sid, None)
        if not ns_id:
            return
        st = self._active_audio_streams.pop(ns_id, None)
        if st:
            uid = str(st.get("uid") or "")
            if uid and self._uid_audio_ns.get(uid) == ns_id:
                self._uid_audio_ns.pop(uid, None)
            dec = st.get("decoder")
            if dec is not None:
                try:
                    dec.close()
                except Exception:
                    pass
        if ws is not None:
            try:
                self._ws_send(ws, json.dumps({"type": "NSFunc", "method": "stop", "nsId": ns_id}))
                self._ws_send(ws, json.dumps({"type": "NCFunc", "method": "destroyNetStream", "nsId": ns_id}))
            except Exception:
                pass

    def _stop_audio_stream_for_uid(self, ws: Optional[websocket.WebSocket], uid: str) -> None:
        ns_id = self._uid_audio_ns.pop(str(uid), None)
        if not ns_id:
            return
        st = self._active_audio_streams.get(ns_id)
        if st:
            self._stop_audio_stream(ws, str(st.get("stream_id") or ""))

    def _ensure_audio_stream(
        self,
        ws: websocket.WebSocket,
        stream_id: str,
        uid: str = "",
        user_name: str = "",
    ) -> None:
        if not self.receive_voice or not HAS_VOICE_DECODER:
            return
        sid = _norm_id(stream_id)
        if not sid:
            return
        sdesc = self.stream_list.get(sid)
        if not isinstance(sdesc, dict):
            return
        stream_name = str(sdesc.get("streamName") or "").strip()
        if not stream_name:
            return
        stream_type = str(sdesc.get("streamType") or "").strip()
        pub_uid = _norm_id(uid) or _norm_id(sdesc.get("streamPublisherID"))
        if pub_uid and self._is_self_uid(pub_uid):
            return
        if "screenshare" in stream_name.lower() or stream_type.lower() == "screenshare":
            return

        display_name = (
            str(user_name or "").strip()
            or (str(self.voip_users.get(pub_uid, {}).get("userName") or "").strip() if pub_uid else "")
            or (self._user_names.get(pub_uid, "") if pub_uid else "")
            or ("صدای اتاق" if stream_type == "TelephonyAudio" else f"سخنران {pub_uid or sid}")
        )

        # Already subscribed to this stream? Just refresh speaker name!
        existing_ns = self._stream_audio_ns.get(sid)
        if existing_ns and existing_ns in self._active_audio_streams:
            cur = self._active_audio_streams[existing_ns]
            if cur.get("stream_name") == stream_name:
                if display_name:
                    cur["user_name"] = display_name
                return
            self._stop_audio_stream(ws, sid)

        is_telephony = stream_type == "TelephonyAudio"
        play_name = f"mp3:{stream_name}" if is_telephony and not stream_name.startswith("mp3:") else stream_name

        ns_id = f"nsID_{self._next_ns_num}"
        self._next_ns_num += 1
        speaker_key = f"uid_{pub_uid}" if pub_uid else f"sid_{sid}"
        self._stream_audio_ns[sid] = ns_id
        if pub_uid:
            self._uid_audio_ns[pub_uid] = ns_id
        self._active_audio_streams[ns_id] = {
            "uid": pub_uid,
            "speaker_key": speaker_key,
            "user_name": display_name,
            "stream_id": sid,
            "stream_name": stream_name,
            "play_name": play_name,
            "is_telephony": is_telephony,
            "decoder": FlvAudioStreamDecoder(),
            "created": False,
            "logged_audio": False,
        }
        try:
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "createNetStream",
                "nsId": ns_id,
                "mediaAvailable": True,
                "streamName": stream_name,
            }))
        except Exception as exc:
            self._stop_audio_stream(ws, sid)
            if self.on_event:
                self._emit("log", {"level": "warn", "text": f"خطا در اتصال به صدای «{display_name}»: {exc}"})

    def _sync_all_voice_streams(self, ws: websocket.WebSocket) -> None:
        if not self.receive_voice or not HAS_VOICE_DECODER:
            return
        # 1. Subscribe all active VoIP users from public/all/voipUsers
        for uid, info in list(self.voip_users.items()):
            if not isinstance(info, dict):
                continue
            sid = _norm_id(info.get("streamId"))
            uname = str(info.get("userName") or self._user_names.get(_norm_id(uid)) or "").strip()
            if sid:
                self._ensure_audio_stream(ws, sid, uid=_norm_id(uid), user_name=uname)
        # 2. Also subscribe TelephonyAudio / cameraVoip / voip streams directly from streamList
        for sid, sdesc in list(self.stream_list.items()):
            if not isinstance(sdesc, dict):
                continue
            stype = str(sdesc.get("streamType") or "").strip()
            sname = str(sdesc.get("streamName") or "").strip().lower()
            if "screenshare" in sname or stype.lower() == "screenshare":
                continue
            if stype in ("TelephonyAudio", "cameraVoip", "voip", "audio") or sname.startswith(("cameravoip", "voip", "audio")):
                pub_uid = _norm_id(sdesc.get("streamPublisherID"))
                self._ensure_audio_stream(ws, _norm_id(sid), uid=pub_uid)
        self._emit_voip_roster()

    def request_pdf_page(self, ct_id: str, page_1based: int) -> bool:
        """Render and emit a specific 1-based page of an already-loaded shared PDF."""
        cid = _norm_id(ct_id)
        with self._share_lock:
            renderer = self._pdf_renderers.get(cid)
            pod_id = self._pdf_pod_map.get(cid, "")
        if renderer is None or not renderer.available:
            return False
        page_clamped = max(1, min(renderer.page_count, int(page_1based)))
        self._pdf_pages[cid] = page_clamped
        ex = self._share_executor
        gen = self._session_gen
        if ex is not None:
            ex.submit(self._render_and_emit_pdf_page, gen, pod_id, cid, page_clamped, False)
            return True
        return False

    def refresh_shared_content(self) -> bool:
        """Force re-sync and re-download of all active Share Pods and live screen shares."""
        ws = self._active_ws
        if ws is None or self._stop or not self.receive_shared_media or not HAS_SHARE_MEDIA:
            return False
        self._fetched_share_sigs.clear()
        self._missing_ct_logged.clear()
        synced_any = False
        for pid, pstate in list(self.share_pod_state.items()):
            pstate["last_sig"] = ""
            ct_id = _norm_id(pstate.get("ctID"))
            if ct_id and ct_id != "0":
                synced_any = True
                self._sync_share_pod_content(ws, pid)
        if self.receive_screen_share:
            if self._sync_fallback_screen_streams(ws):
                synced_any = True
        if not synced_any and self.on_event:
            pod_cnt = len(self.share_pods)
            cdb_cnt = len(self.content_db)
            self._emit("log", {
                "level": "info",
                "text": f"بررسی مجدد اشتراک‌گذاری: {pod_cnt} پاد Share و {cdb_cnt} محتوا ثبت شده، محتوای فعالی در حال نمایش نیست.",
            })
        return synced_any

    def _has_any_active_share_pod(self) -> bool:
        for pstate in self.share_pod_state.values():
            cid = _norm_id(pstate.get("ctID"))
            if not cid:
                continue
            try:
                if int(float(cid)) > 0:
                    return True
            except (TypeError, ValueError):
                return True
        return bool(self._active_screen_streams)

    def _sync_fallback_screen_streams(self, ws: websocket.WebSocket) -> bool:
        """
        Fallback detector: if public/all/streamList reports an active screenshare stream
        that isn't already subscribed by any FtContent pod, subscribe to it directly.
        """
        if not self.receive_shared_media or not self.receive_screen_share or not HAS_SHARE_MEDIA:
            return False
        subscribed_stream_ids = {
            _norm_id(st.get("stream_id")) for st in self._active_screen_streams.values()
        }
        started = False
        for raw_sid, sdesc in list(self.stream_list.items()):
            if not isinstance(sdesc, dict):
                continue
            sid = _norm_id(raw_sid)
            if not sid or sid in subscribed_stream_ids:
                continue
            stype = str(sdesc.get("streamType") or "").strip().lower()
            sname = str(sdesc.get("streamName") or "").strip()
            if stype != "screenshare" and "screenshare" not in sname.lower():
                continue
            pub_uid = _norm_id(sdesc.get("streamPublisherID"))
            if self.my_user_id and pub_uid and pub_uid == _norm_id(self.my_user_id):
                continue
            pub_name = self._user_names.get(pub_uid, "") if pub_uid else ""
            title = f"اشتراک صفحه نمایش {pub_name}".strip() if pub_name else "اشتراک صفحه نمایش استاد"
            self._start_screen_stream(ws, f"screen_auto_{sid}", f"auto_{sid}", sid, title)
            started = True
        return started

    def _reset_share_state(self) -> None:
        self._session_gen += 1
        with self._share_lock:
            self.share_pods.clear()
            self.file_share_pods.clear()
            self.content_db.clear()
            self.stream_list.clear()
            self.share_pod_state.clear()
            self._subscribed_pdf_sos.clear()
            self._subscribed_wb_sos.clear()
            self._pdf_pages.clear()
            self._pdf_pod_map.clear()
            self._pod_base_image.clear()
            self._pod_latest_item.clear()
            self._pod_overlay_wb.clear()
            self._wb_renderers.clear()
            self._wb_pages.clear()
            self._wb_meta.clear()
            self._wb_render_scheduled.clear()
            self._pod_screen_ns.clear()
            self._seen_file_share_keys.clear()
            self._fetched_share_sigs.clear()
            self._missing_ct_logged.clear()
            for r in self._pdf_renderers.values():
                try:
                    r.close()
                except Exception:
                    pass
            self._pdf_renderers.clear()
            for st in self._active_screen_streams.values():
                dec = st.get("decoder")
                if dec is not None:
                    try:
                        dec.close()
                    except Exception:
                        pass
            self._active_screen_streams.clear()

    def _subscribe_share_pod(self, ws: websocket.WebSocket, pod_id: str, pod_name: str) -> None:
        if pod_id in self.share_pods:
            return
        self.share_pods[pod_id] = pod_name
        self.share_pod_state[pod_id] = {"ctID": "", "sharerID": "", "last_sig": ""}
        if self.on_event:
            self._emit("share_pod_found", {"pod_id": pod_id, "pod_name": pod_name, "pod_type": "FtContent"})
            self._emit("log", {"level": "info", "text": f"پاد اشتراک‌گذاری پیدا شد: {pod_name} (id={pod_id})"})
        self._ws_send(ws, json.dumps({
            "type": "NCFunc",
            "method": "createAndConnectSharedObject",
            "soName": f"presenters/all/{pod_id}_Content",
            "persistence": True,
        }))

    def _subscribe_file_share_pod(self, ws: websocket.WebSocket, pod_id: str, pod_name: str) -> None:
        if pod_id in self.file_share_pods:
            return
        self.file_share_pods[pod_id] = pod_name
        if self.on_event:
            self._emit("share_pod_found", {"pod_id": pod_id, "pod_name": pod_name, "pod_type": "FtFileShare"})
            self._emit("log", {"level": "info", "text": f"پاد فایل‌های اشتراکی پیدا شد: {pod_name} (id={pod_id})"})
        self._ws_send(ws, json.dumps({
            "type": "NCFunc",
            "method": "createAndConnectSharedObject",
            "soName": f"presenters/all/FtFileShare_FileInfo_{pod_id}",
            "persistence": True,
        }))

    def _stop_screen_stream_for_pod(self, ws: Optional[websocket.WebSocket], pod_id: str) -> None:
        ns_id = self._pod_screen_ns.pop(pod_id, None)
        if not ns_id:
            return
        st = self._active_screen_streams.pop(ns_id, None)
        if st and st.get("decoder") is not None:
            try:
                st["decoder"].close()
            except Exception:
                pass
        if ws is not None:
            try:
                self._ws_send(ws, json.dumps({"type": "NSFunc", "method": "stop", "nsId": ns_id}))
                self._ws_send(ws, json.dumps({"type": "NCFunc", "method": "destroyNetStream", "nsId": ns_id}))
            except Exception:
                pass

    def _start_screen_stream(
        self,
        ws: websocket.WebSocket,
        pod_id: str,
        ct_id: str,
        stream_id: str,
        title: str,
    ) -> None:
        if not self.receive_screen_share or not HAS_SHARE_MEDIA:
            return
        sid = _norm_id(stream_id)
        sdesc = self.stream_list.get(sid)
        if not isinstance(sdesc, dict):
            # Stream metadata may arrive slightly after ContentDb_so; _on_stream_list_sync will retry
            return
        stream_name = str(sdesc.get("streamName") or "").strip()
        if not stream_name:
            return

        # Already subscribed to this exact screen stream for this pod?
        existing_ns = self._pod_screen_ns.get(pod_id)
        if existing_ns and existing_ns in self._active_screen_streams:
            cur = self._active_screen_streams[existing_ns]
            if cur.get("stream_name") == stream_name and cur.get("ct_id") == ct_id:
                return
            self._stop_screen_stream_for_pod(ws, pod_id)

        ns_id = f"nsID_{self._next_ns_num}"
        self._next_ns_num += 1
        pod_name = self.share_pods.get(pod_id, f"Share {pod_id}")
        self._pod_screen_ns[pod_id] = ns_id
        self._active_screen_streams[ns_id] = {
            "pod_id": pod_id,
            "pod_name": pod_name,
            "ct_id": ct_id,
            "stream_id": sid,
            "stream_name": stream_name,
            "title": title or "اشتراک صفحه نمایش استاد",
            "decoder": FlvVideoStreamDecoder(max_fps=4.0, max_width=1600, jpeg_quality=84),
            "created": False,
            "snapshot_emitted": False,
        }
        if self.on_event:
            self._emit("shared_state", {
                "pod_id": pod_id,
                "pod_name": pod_name,
                "ct_id": ct_id,
                "kind": "screen",
                "status": "loading",
                "title": title or "اشتراک صفحه نمایش استاد",
                "text": "در حال دریافت تصویر زنده صفحه نمایش استاد...",
            })
            self._emit("log", {"level": "info", "text": f"دریافت اشتراک صفحه نمایش ({stream_name}) آغاز شد..."})
        try:
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "createNetStream",
                "nsId": ns_id,
                "mediaAvailable": True,
                "streamName": stream_name,
            }))
        except Exception as exc:
            self._stop_screen_stream_for_pod(ws, pod_id)
            if self.on_event:
                self._emit("log", {"level": "warn", "text": f"خطا در شروع دریافت اشتراک صفحه: {exc}"})

    def _handle_ns_sync(self, ws: websocket.WebSocket, obj: Dict[str, Any]) -> None:
        if obj.get("method") != "onStatus":
            return
        ns_id = str(obj.get("nsId") or "")
        status = obj.get("status") or {}
        if status.get("code") != "Success" or status.get("description") != "StreamCreated":
            return

        # 0. Check our own outbound VoIP microphone publish stream
        if self._my_pub_ns_id and ns_id == self._my_pub_ns_id and not self._my_pub_ready:
            self._my_pub_ready = True
            self.my_mic_connecting = False
            self.my_mic_connected = True
            self.my_mic_publishing = True
            try:
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "publish",
                    "nsId": ns_id,
                    "streamName": self._my_pub_stream_name,
                }))
                self._emit("log", {"level": "info", "text": "🎙 میکروفون متصل شد — آماده صحبت هستید!"})
                self._emit_mic_state("mic_state")
            except Exception as exc:
                self.disconnect_my_mic()
                self._emit("log", {"level": "error", "text": f"خطا در انتشار صدای میکروفون: {exc}"})
            return

        # 1. Check live screen share video stream (explicitly enable video, disable audio)
        st = self._active_screen_streams.get(ns_id)
        if st and not st.get("created"):
            st["created"] = True
            try:
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "receiveVideo",
                    "nsId": ns_id,
                    "action": True,
                }))
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "receiveAudio",
                    "nsId": ns_id,
                    "action": False,
                }))
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "play",
                    "nsId": ns_id,
                    "streamName": st["stream_name"],
                    "start": -1,
                    "length": -1,
                    "reset": 1,
                    "mediaAvailable": True,
                }))
            except Exception as exc:
                self._stop_screen_stream_for_pod(ws, st["pod_id"])
                if self.on_event:
                    self._emit("log", {"level": "warn", "text": f"خطا در پخش اشتراک صفحه: {exc}"})
            return

        # 2. Check live VoIP audio stream (audio-only: receiveAudio=True, receiveVideo=False)
        ast = self._active_audio_streams.get(ns_id)
        if ast and not ast.get("created"):
            ast["created"] = True
            try:
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "receiveAudio",
                    "nsId": ns_id,
                    "action": True,
                }))
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "receiveVideo",
                    "nsId": ns_id,
                    "action": False,
                }))
                self._ws_send(ws, json.dumps({
                    "type": "NSFunc",
                    "method": "play",
                    "nsId": ns_id,
                    "streamName": ast["play_name"],
                    "start": -1,
                    "length": -1,
                    "reset": 1,
                    "mediaAvailable": True,
                }))
            except Exception as exc:
                self._stop_audio_stream(ws, str(ast.get("stream_id") or ""))
                if self.on_event:
                    self._emit("log", {"level": "warn", "text": f"خطا در پخش صدای «{ast.get('user_name', '')}»: {exc}"})

    def _handle_ws_binary(self, raw: bytes) -> None:
        if not self._active_screen_streams and not self._active_audio_streams:
            return
        if not HAS_SHARE_MEDIA:
            return
        parsed = parse_ws_binary_ns_packet(bytes(raw))
        if parsed is None:
            return
        pkt_type, _ts, ns_id, payload = parsed

        # Live VoIP Audio packet (pkt_type == 3)
        if pkt_type == NS_PKT_AUDIO:
            if not self.receive_voice or not HAS_VOICE_DECODER:
                return
            ast = self._active_audio_streams.get(ns_id)
            if not ast:
                return
            dec = ast.get("decoder")
            if dec is None:
                return
            decoded_audio = dec.decode_payload(payload)
            if decoded_audio is None:
                return
            pcm_bytes, rms = decoded_audio
            if not ast.get("logged_audio"):
                ast["logged_audio"] = True
                self._emit("log", {
                    "level": "info",
                    "text": f"🎙 دریافت صدای «{ast.get('user_name', 'سخنران')}» ({dec.codec_name or 'audio'})",
                })
                self._emit_voip_roster()
            if self.on_audio_pcm is not None:
                try:
                    self.on_audio_pcm(
                        str(ast.get("speaker_key") or ns_id),
                        str(ast.get("user_name") or "سخنران"),
                        pcm_bytes,
                        float(rms),
                    )
                except Exception:
                    pass
            return

        # Live Screen Share Video packet (pkt_type == 4)
        if pkt_type != NS_PKT_VIDEO or not self.receive_shared_media or not self.receive_screen_share:
            return
        st = self._active_screen_streams.get(ns_id)
        if not st:
            return
        decoder = st.get("decoder")
        if decoder is None:
            return
        decoded = decoder.decode_payload(payload)
        if decoded is None:
            return
        img_bytes, w, h, mime = decoded
        now_str = datetime.now().strftime("%H:%M:%S")
        pod_id = st["pod_id"]
        self._pod_base_image[pod_id] = img_bytes
        item_payload = {
            "id": f"screen_{pod_id}_{st['ct_id']}",
            "pod_id": pod_id,
            "pod_name": st["pod_name"],
            "ct_id": st["ct_id"],
            "kind": "screen",
            "title": st["title"],
            "mime": mime,
            "image_bytes": img_bytes,
            "width": w,
            "height": h,
            "when_str": now_str,
            "codec": decoder.codec_name,
            "is_live": True,
        }
        if not st.get("snapshot_emitted"):
            st["snapshot_emitted"] = True
            self._emit("shared_image", item_payload)
            self._emit("log", {"level": "info", "text": f"🖥 تصویر صفحه نمایش استاد دریافت شد ({w}×{h}, {decoder.codec_name})"})
        else:
            self._emit("shared_frame", item_payload)

    def _build_document_candidate_urls(self, doc: Dict[str, Any], is_pdf: bool) -> List[str]:
        """Build ordered list of candidate HTTPS URLs for an Adobe Connect document/image."""
        candidates: List[str] = []
        params_dict = doc.get("parameters") if isinstance(doc.get("parameters"), dict) else {}
        ticket = self.launch_params.get("ticket", "")
        origin = f"https://{self.host}"

        def _add(u: str, add_params: bool = True, prefer_origin: bool = False) -> None:
            if not u:
                return
            base = origin + "/" if prefer_origin else self._base_url
            full = resolve_ac_url(base, u, extra_params=params_dict if add_params else None)
            if full and full not in candidates:
                candidates.append(full)

        the_url = str(doc.get("theUrl") or "").strip()
        dl_url = str(doc.get("downloadUrl") or "").strip()
        out_path = str(doc.get("contentOutputPath") or "").strip()
        the_name = str(doc.get("theName") or "").strip()

        # Replicate official Adobe Connect HTML5 PDFModel.getPDFURL():
        #   t = downloadUrl.replace("/system/download?download-url=", "").replace("&name=", "")
        # where downloadUrl is typically "/system/download?download-url=/_a123/p456/output/&name=file.PDF"
        # (both download-url AND name are combined to form the direct file URL!).
        pdf_direct_urls: List[str] = []
        if dl_url:
            exact_ac = dl_url.replace("/system/download?download-url=", "").replace("&name=", "")
            if exact_ac and exact_ac != dl_url:
                pdf_direct_urls.append(exact_ac)
            if "download-url=" in dl_url:
                try:
                    qs = urllib.parse.parse_qs(urllib.parse.urlparse(dl_url).query, keep_blank_values=True)
                    inner = (qs.get("download-url") or [""])[0].strip()
                    fname = (qs.get("name") or [""])[0].strip()
                    if inner:
                        if fname:
                            if inner.endswith("/"):
                                joined = inner + fname
                            elif not inner.lower().endswith(fname.lower()):
                                joined = inner + "/" + fname
                            else:
                                joined = inner
                            if joined not in pdf_direct_urls:
                                pdf_direct_urls.append(joined)
                        if inner not in pdf_direct_urls:
                            pdf_direct_urls.append(inner)
                except Exception:
                    pass

        dl_with_ticket = (
            dl_url + (f"&ticket={ticket}" if ticket and "ticket=" not in dl_url else "")
            if dl_url
            else ""
        )

        if is_pdf:
            for u in pdf_direct_urls:
                _add(u, add_params=False, prefer_origin=True)
                if ticket and "ticket=" not in u:
                    sep = "&" if "?" in u else "?"
                    _add(f"{u}{sep}ticket={ticket}", add_params=False, prefer_origin=True)
            if out_path:
                base_out = out_path if out_path.endswith("/") else out_path + "/"
                _add(base_out + "connect.pdf?pdfhtmlclient=true", add_params=True, prefer_origin=True)
                if ticket:
                    _add(base_out + f"connect.pdf?pdfhtmlclient=true&ticket={ticket}", add_params=True, prefer_origin=True)
                if the_name and is_pdf_filename(the_name):
                    _add(base_out + the_name, add_params=False, prefer_origin=True)
            if dl_url:
                _add(dl_url, add_params=False, prefer_origin=True)
            if dl_with_ticket:
                _add(dl_with_ticket, add_params=False, prefer_origin=True)
            if the_url:
                _add(the_url, add_params=True)
        else:
            if the_url:
                _add(the_url, add_params=True)
                _add(the_url, add_params=True, prefer_origin=True)
            for u in pdf_direct_urls:
                _add(u, add_params=False, prefer_origin=True)
            if dl_url:
                _add(dl_url, add_params=False, prefer_origin=True)
            if dl_with_ticket:
                _add(dl_with_ticket, add_params=False, prefer_origin=True)
            if out_path and the_name:
                base_out = out_path if out_path.endswith("/") else out_path + "/"
                _add(base_out + the_name, add_params=False, prefer_origin=True)

        return candidates

    def _download_first_valid(
        self,
        urls: List[str],
        expect_pdf: bool = False,
    ) -> Tuple[Optional[bytes], str, str]:
        """Try candidate URLs over DirectNetworkConfig until valid image/PDF bytes arrive."""
        errors: List[str] = []
        referer = f"https://{self.host}{self.path}"
        for url in urls:
            if self._stop:
                return None, "", "stopped"
            try:
                status, ctype, body, final_url = direct_https_get_bytes(
                    self.net,
                    url,
                    session_cookie=self.session,
                    referer=referer,
                    timeout=25.0,
                )
                if status != 200 or not body:
                    errors.append(f"HTTP {status} ({_sanitize_url_for_log(url).split('/')[-1][:28]})")
                    continue
                if expect_pdf:
                    if is_pdf_bytes(body) or "pdf" in ctype.lower():
                        return body, final_url, ""
                    errors.append(f"not-pdf({ctype or 'unknown'},{len(body)}B)")
                    continue
                ok, norm_bytes, _w, _h, _mime = normalize_image_bytes(body)
                if ok and norm_bytes:
                    return body, final_url, ""
                errors.append(f"not-image({ctype or 'unknown'},{len(body)}B)")
            except Exception as exc:
                errors.append(str(exc)[:80])
        summary = " | ".join(errors[:3]) if errors else "download-failed"
        return None, "", summary

    def _get_wb_renderer(self, wb_id: str, page_id: Optional[str] = None) -> Optional[Any]:
        wb_norm = _norm_id(wb_id)
        if not wb_norm or not HAS_SHARE_MEDIA:
            return None
        pid = _norm_id(page_id) if page_id is not None else self._wb_pages.get(wb_norm, "1")
        if not pid:
            pid = "1"
        key = (wb_norm, pid)
        r = self._wb_renderers.get(key)
        if r is None:
            r = WhiteboardCanvasRenderer()
            self._wb_renderers[key] = r
        return r

    def _composite_pod_overlay_if_any(self, pod_id: str, base_bytes: bytes) -> bytes:
        """If pod_id has an active overlay whiteboard (wbCTID) with shapes on its current page, draw them onto base_bytes."""
        wb_id = self._pod_overlay_wb.get(pod_id)
        if not wb_id:
            return base_bytes
        cur_page = self._wb_pages.get(wb_id)
        if not cur_page:
            return base_bytes
        wb_r = self._wb_renderers.get((wb_id, cur_page))
        if wb_r is None or wb_r.shape_count() == 0:
            return base_bytes
        ok, merged, _w, _h = wb_r.render(background_bytes=base_bytes)
        return merged if (ok and merged) else base_bytes

    def _fetch_and_emit_image(
        self,
        gen: int,
        pod_id: str,
        ct_id: str,
        title: str,
        urls: List[str],
        kind: str = "image",
        file_key: str = "",
    ) -> None:
        if self._stop or gen != self._session_gen or not HAS_SHARE_MEDIA:
            return
        pod_name = self.share_pods.get(pod_id) or self.file_share_pods.get(pod_id) or f"Share {pod_id}"
        raw, final_url, err = self._download_first_valid(urls, expect_pdf=False)
        if self._stop or gen != self._session_gen:
            return
        if not raw:
            if self.on_event:
                self._emit("shared_state", {
                    "pod_id": pod_id,
                    "pod_name": pod_name,
                    "ct_id": ct_id,
                    "kind": kind,
                    "status": "error",
                    "title": title,
                    "text": f"خطا در دریافت تصویر «{title}»: {err}",
                })
                self._emit("log", {"level": "warn", "text": f"دریافت تصویر اشتراکی «{title}» ناموفق بود: {err}"})
            return

        ok, img_bytes, w, h, mime = normalize_image_bytes(raw)
        if not ok or not img_bytes:
            return
        if pod_id in self.share_pods:
            self._pod_base_image[pod_id] = img_bytes
        display_bytes = self._composite_pod_overlay_if_any(pod_id, img_bytes)
        item_id = f"{kind}_{pod_id}_{ct_id or file_key}_{hashlib.sha1(img_bytes[:4096]).hexdigest()[:10]}"
        payload = {
            "id": item_id,
            "pod_id": pod_id,
            "pod_name": pod_name,
            "ct_id": ct_id,
            "kind": kind,
            "title": title or "تصویر اشتراک‌گذاری‌شده",
            "mime": "image/png" if display_bytes is not img_bytes else mime,
            "image_bytes": display_bytes,
            "width": w,
            "height": h,
            "when_str": datetime.now().strftime("%H:%M:%S"),
            "source_url": final_url,
            "is_live": False,
        }
        if pod_id in self.share_pods:
            self._pod_latest_item[pod_id] = dict(payload)
        self._emit("shared_image", payload)
        self._emit("log", {"level": "info", "text": f"🖼 تصویر اشتراکی دریافت شد: «{payload['title']}» ({w}×{h})"})

    def _fetch_and_emit_pdf(
        self,
        gen: int,
        pod_id: str,
        ct_id: str,
        title: str,
        urls: List[str],
        kind: str = "pdf",
    ) -> None:
        if self._stop or gen != self._session_gen or not HAS_SHARE_MEDIA:
            return
        pod_name = self.share_pods.get(pod_id) or self.file_share_pods.get(pod_id) or f"Share {pod_id}"
        raw, final_url, err = self._download_first_valid(urls, expect_pdf=True)
        if self._stop or gen != self._session_gen:
            return
        if not raw or not is_pdf_bytes(raw):
            if self.on_event:
                self._emit("shared_state", {
                    "pod_id": pod_id,
                    "pod_name": pod_name,
                    "ct_id": ct_id,
                    "kind": kind,
                    "status": "error",
                    "title": title,
                    "text": f"خطا در دریافت سند PDF «{title}»: {err}",
                })
                self._emit("log", {"level": "warn", "text": f"دریافت PDF اشتراکی «{title}» ناموفق بود: {err}"})
            return

        renderer = PdfSlideRenderer(raw, title=title or "اسلاید / سند PDF")
        if not renderer.available:
            pdf_err = getattr(renderer, "last_error", "") or "unknown"
            renderer.close()
            if self.on_event:
                self._emit("shared_state", {
                    "pod_id": pod_id,
                    "pod_name": pod_name,
                    "ct_id": ct_id,
                    "kind": kind,
                    "status": "error",
                    "title": title,
                    "text": f"فایل PDF «{title}» دریافت شد اما رندر صفحه ناموفق بود ({pdf_err}).",
                })
                self._emit("log", {"level": "warn", "text": f"سند PDF «{title}» دریافت شد اما رندر صفحه با pypdfium2 ناموفق بود: {pdf_err}"})
            return

        with self._share_lock:
            old_r = self._pdf_renderers.get(ct_id)
            if old_r is not None:
                try:
                    old_r.close()
                except Exception:
                    pass
            self._pdf_renderers[ct_id] = renderer
            self._pdf_pod_map[ct_id] = pod_id
            page_num = self._pdf_pages.get(ct_id, 1)

        self._render_and_emit_pdf_page(gen, pod_id, ct_id, page_num, True, source_url=final_url)

    def _render_and_emit_pdf_page(
        self,
        gen: int,
        pod_id: str,
        ct_id: str,
        page_1based: int,
        from_instructor: bool = True,
        source_url: str = "",
    ) -> None:
        if self._stop or gen != self._session_gen:
            return
        with self._share_lock:
            renderer = self._pdf_renderers.get(ct_id)
        if renderer is None or not renderer.available:
            return
        ok, png_bytes, w, h, total_pages = renderer.render_page(page_1based, max_width=1600)
        if not ok or not png_bytes or self._stop or gen != self._session_gen:
            return
        pod_name = self.share_pods.get(pod_id) or self.file_share_pods.get(pod_id) or f"Share {pod_id}"
        if pod_id in self.share_pods:
            self._pod_base_image[pod_id] = png_bytes
        display_bytes = self._composite_pod_overlay_if_any(pod_id, png_bytes)
        clamped_page = max(1, min(total_pages, int(page_1based)))
        payload = {
            "id": f"pdf_{pod_id}_{ct_id}_p{clamped_page}",
            "pod_id": pod_id,
            "pod_name": pod_name,
            "ct_id": ct_id,
            "kind": "pdf",
            "title": renderer.title,
            "mime": "image/png",
            "image_bytes": display_bytes,
            "width": w,
            "height": h,
            "when_str": datetime.now().strftime("%H:%M:%S"),
            "source_url": source_url,
            "page_num": clamped_page,
            "page_count": total_pages,
            "is_live": False,
        }
        if pod_id in self.share_pods:
            self._pod_latest_item[pod_id] = dict(payload)
        self._emit("shared_image", payload)
        if from_instructor:
            self._emit("log", {
                "level": "info",
                "text": f"📄 اسلاید / سند «{renderer.title}» — صفحه {clamped_page} از {total_pages}",
            })

    def _subscribe_whiteboard_so(
        self,
        ws: websocket.WebSocket,
        wb_id: str,
        pod_id: str,
        title: str,
        overlay: bool = False,
    ) -> None:
        wb_norm = _norm_id(wb_id)
        if not wb_norm or wb_norm == "0" or not HAS_SHARE_MEDIA:
            return
        self._wb_meta[wb_norm] = {"pod_id": pod_id, "overlay": overlay, "title": title or "وایت‌بورد کلاس"}
        if overlay:
            self._pod_overlay_wb[pod_id] = wb_norm
        so_name = f"public/all/{wb_norm}_WB8"
        if so_name not in self._subscribed_wb_sos:
            self._subscribed_wb_sos.add(so_name)
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "createAndConnectSharedObject",
                "soName": so_name,
                "persistence": True,
            }))

    def _schedule_whiteboard_render(self, wb_id: str) -> None:
        """Coalesce rapid stroke bursts (80ms) without EVER dropping the final stroke."""
        wb_norm = _norm_id(wb_id)
        ex = self._share_executor
        if not wb_norm or ex is None or self._stop:
            return
        with self._share_lock:
            if wb_norm in self._wb_render_scheduled:
                return
            self._wb_render_scheduled.add(wb_norm)
        gen = self._session_gen

        def _run() -> None:
            time.sleep(0.08)
            with self._share_lock:
                self._wb_render_scheduled.discard(wb_norm)
            if self._stop or gen != self._session_gen:
                return
            self._emit_whiteboard_render(wb_norm)

        ex.submit(_run)

    def _emit_whiteboard_render(self, wb_id: str) -> None:
        wb_norm = _norm_id(wb_id)
        page_id = self._wb_pages.get(wb_norm, "1")
        renderer = self._wb_renderers.get((wb_norm, page_id))
        meta = self._wb_meta.get(wb_norm) or {}
        if renderer is None:
            return
        pod_id = str(meta.get("pod_id") or "")
        is_overlay = bool(meta.get("overlay"))
        bg = self._pod_base_image.get(pod_id) if is_overlay else None
        if is_overlay:
            # Wait until underlying PDF/image is downloaded before emitting an overlay whiteboard
            if not bg:
                return
            if renderer.shape_count() == 0:
                base_item = self._pod_latest_item.get(pod_id)
                if isinstance(base_item, dict):
                    restored = dict(base_item)
                    restored["image_bytes"] = bg
                    restored["when_str"] = datetime.now().strftime("%H:%M:%S")
                    self._emit("shared_image", restored)
                return
        ok, png_bytes, w, h = renderer.render(background_bytes=bg)
        if not ok or not png_bytes:
            return
        # For overlay annotations on a PDF/image, preserve the slide's ID & page controls!
        if is_overlay:
            base_item = self._pod_latest_item.get(pod_id)
            if isinstance(base_item, dict):
                updated = dict(base_item)
                updated["image_bytes"] = png_bytes
                updated["mime"] = "image/png"
                updated["width"] = w
                updated["height"] = h
                updated["when_str"] = datetime.now().strftime("%H:%M:%S")
                self._emit("shared_image", updated)
                return
        pod_name = self.share_pods.get(pod_id, f"Share {pod_id}")
        self._emit("shared_image", {
            "id": f"wb_{pod_id}_{wb_norm}_{page_id}",
            "pod_id": pod_id,
            "pod_name": pod_name,
            "ct_id": wb_norm,
            "kind": "whiteboard",
            "title": str(meta.get("title") or "وایت‌بورد کلاس"),
            "mime": "image/png",
            "image_bytes": png_bytes,
            "width": w,
            "height": h,
            "when_str": datetime.now().strftime("%H:%M:%S"),
            "is_live": False,
        })

    def _sync_share_pod_content(self, ws: websocket.WebSocket, pod_id: str) -> None:
        """Inspect active ctID for Share Pod `pod_id` and fetch/subscribe to its visual content."""
        if not self.receive_shared_media or not HAS_SHARE_MEDIA:
            return
        pstate = self.share_pod_state.get(pod_id)
        if not pstate:
            return
        pod_name = self.share_pods.get(pod_id, f"Share {pod_id}")
        ct_id = _norm_id(pstate.get("ctID"))
        try:
            ct_num = int(float(ct_id)) if ct_id else 0
        except (TypeError, ValueError):
            ct_num = 1 if ct_id else 0

        if not ct_id or ct_num <= 0:
            self._stop_screen_stream_for_pod(ws, pod_id)
            self._pod_overlay_wb.pop(pod_id, None)
            if pstate.get("last_sig"):
                pstate["last_sig"] = ""
                # Only report "stopped" when NO other Share Pod has active content!
                if not self._has_any_active_share_pod():
                    self._emit("shared_state", {
                        "pod_id": pod_id,
                        "pod_name": pod_name,
                        "ct_id": "",
                        "kind": "none",
                        "status": "stopped",
                        "title": "",
                        "text": "اشتراک‌گذاری متوقف شد.",
                    })
            return

        cdesc = self.content_db.get(ct_id)
        if not isinstance(cdesc, dict):
            if ct_id not in self._missing_ct_logged:
                self._missing_ct_logged.add(ct_id)
                self._emit("log", {
                    "level": "info",
                    "text": f"پاد «{pod_name}» محتوای ctID={ct_id} را اعلام کرد؛ در انتظار همگام‌سازی ContentDb_so...",
                })
            return

        share_type = str(cdesc.get("shareType") or "").strip().lower()
        # Infer shareType when omitted/blank on non-standard Adobe Connect descriptors
        if not share_type:
            if isinstance(cdesc.get("documentDescriptor"), dict) and cdesc.get("documentDescriptor"):
                share_type = "document"
            elif isinstance(cdesc.get("screenDescriptor"), dict) and cdesc.get("screenDescriptor"):
                share_type = "screen"
            elif isinstance(cdesc.get("whiteboardDescriptor"), dict) and cdesc.get("whiteboardDescriptor"):
                share_type = "wb"

        # Subscribe to overlay whiteboard annotations if attached (wbCTID)
        wb_overlay_id = _norm_id(cdesc.get("wbCTID"))
        if wb_overlay_id and wb_overlay_id != "0":
            self._subscribe_whiteboard_so(ws, wb_overlay_id, pod_id, "حاشیه‌نویسی روی تصویر", overlay=True)
        else:
            self._pod_overlay_wb.pop(pod_id, None)

        if share_type == "screen":
            sdesc = cdesc.get("screenDescriptor") if isinstance(cdesc.get("screenDescriptor"), dict) else {}
            stream_id = _norm_id(sdesc.get("streamID"))
            pstate["last_sig"] = f"screen:{ct_id}:{stream_id}"
            if stream_id:
                self._start_screen_stream(ws, pod_id, ct_id, stream_id, "اشتراک صفحه نمایش استاد")
            return

        # Non-screen content: stop any active screen stream on this pod
        self._stop_screen_stream_for_pod(ws, pod_id)

        if share_type == "wb":
            wdesc = cdesc.get("whiteboardDescriptor") if isinstance(cdesc.get("whiteboardDescriptor"), dict) else {}
            wtitle = str(wdesc.get("theName") or "وایت‌بورد کلاس").strip()
            sig = f"wb:{ct_id}"
            if pstate.get("last_sig") != sig:
                pstate["last_sig"] = sig
                self._emit("shared_state", {
                    "pod_id": pod_id,
                    "pod_name": pod_name,
                    "ct_id": ct_id,
                    "kind": "whiteboard",
                    "status": "active",
                    "title": wtitle,
                    "text": f"وایت‌بورد فعال شد: {wtitle}",
                })
            self._subscribe_whiteboard_so(ws, ct_id, pod_id, wtitle, overlay=False)
            return

        if share_type == "document":
            doc = cdesc.get("documentDescriptor") if isinstance(cdesc.get("documentDescriptor"), dict) else {}
            doc_type = str(doc.get("theType") or "").strip().lower()
            doc_name = str(doc.get("theName") or f"محتوای {ct_id}").strip()
            doc_suffix = str(doc.get("theSuffix") or "").strip().lower()
            the_url = str(doc.get("theUrl") or "").strip()
            dl_url = str(doc.get("downloadUrl") or "").strip()
            out_path = str(doc.get("contentOutputPath") or "").strip()

            is_img = (
                doc_type == "image"
                or is_image_filename(doc_name)
                or is_image_filename(the_url)
                or (doc_suffix and is_image_filename("x." + doc_suffix.lstrip(".")))
            )
            is_pdf = (
                doc_type in ("pdf2swf", "pdf", "flashpaper")
                or is_pdf_filename(doc_name)
                or is_pdf_filename(the_url)
                or is_pdf_filename(dl_url)
                or doc_suffix.lstrip(".") == "pdf"
            )

            sig = f"doc:{ct_id}:{doc_type}:{the_url}:{dl_url}:{out_path}"
            if sig in self._fetched_share_sigs and pstate.get("last_sig") == sig:
                return
            pstate["last_sig"] = sig

            ex = self._share_executor
            gen = self._session_gen
            if is_img:
                urls = self._build_document_candidate_urls(doc, is_pdf=False)
                if urls and ex is not None:
                    self._fetched_share_sigs.add(sig)
                    self._emit("shared_state", {
                        "pod_id": pod_id,
                        "pod_name": pod_name,
                        "ct_id": ct_id,
                        "kind": "image",
                        "status": "loading",
                        "title": doc_name,
                        "text": f"در حال دریافت تصویر «{doc_name}»...",
                    })
                    self._emit("log", {"level": "info", "text": f"در حال دریافت تصویر اشتراکی «{doc_name}» ({len(urls)} مسیر)..."})
                    ex.submit(self._fetch_and_emit_image, gen, pod_id, ct_id, doc_name, urls, "image")
                else:
                    self._emit("log", {"level": "warn", "text": f"آدرس دانلود تصویر «{doc_name}» در ContentDb_so خالی بود."})
            elif is_pdf:
                pdf_so = f"public/all/{ct_id}_pdfContent8"
                if pdf_so not in self._subscribed_pdf_sos:
                    self._subscribed_pdf_sos.add(pdf_so)
                    self._ws_send(ws, json.dumps({
                        "type": "NCFunc",
                        "method": "createAndConnectSharedObject",
                        "soName": pdf_so,
                        "persistence": True,
                    }))
                urls = self._build_document_candidate_urls(doc, is_pdf=True)
                if urls and ex is not None:
                    self._fetched_share_sigs.add(sig)
                    self._emit("shared_state", {
                        "pod_id": pod_id,
                        "pod_name": pod_name,
                        "ct_id": ct_id,
                        "kind": "pdf",
                        "status": "loading",
                        "title": doc_name,
                        "text": f"در حال دریافت فایل PDF «{doc_name}»...",
                    })
                    self._emit("log", {"level": "info", "text": f"در حال دریافت فایل PDF «{doc_name}» ({len(urls)} مسیر)..."})
                    ex.submit(self._fetch_and_emit_pdf, gen, pod_id, ct_id, doc_name, urls, "pdf")
                else:
                    self._emit("shared_state", {
                        "pod_id": pod_id,
                        "pod_name": pod_name,
                        "ct_id": ct_id,
                        "kind": "pdf",
                        "status": "error",
                        "title": doc_name,
                        "text": f"آدرس دانلود فایل PDF «{doc_name}» یافت نشد.",
                    })
                    self._emit("log", {"level": "warn", "text": f"آدرس دانلود PDF «{doc_name}» در ContentDb_so یافت نشد (keys={sorted(doc.keys())})."})
            else:
                # Slides / PPTX / other non-image content: notify user clearly
                self._emit("shared_state", {
                    "pod_id": pod_id,
                    "pod_name": pod_name,
                    "ct_id": ct_id,
                    "kind": doc_type or "document",
                    "status": "unsupported",
                    "title": doc_name,
                    "text": f"محتوای اشتراکی «{doc_name}» ({doc_type or 'document'}) در کلاس فعال است.",
                })
                self._emit("log", {"level": "info", "text": f"محتوای اشتراکی غیرتصویری در «{pod_name}»: «{doc_name}» (theType={doc_type or '?'})"})
        else:
            self._emit("log", {"level": "info", "text": f"پاد «{pod_name}» محتوای ctID={ct_id} با shareType={share_type or '?'} دارد."})

    def _handle_file_share_sync(self, pod_id: str, change_list: List[Dict[str, Any]]) -> None:
        if not self.receive_shared_media or not HAS_SHARE_MEDIA:
            return
        ex = self._share_executor
        gen = self._session_gen
        pod_name = self.file_share_pods.get(pod_id, f"Files {pod_id}")
        for item in change_list:
            if not isinstance(item, dict):
                continue
            slot, code, val = extract_so_item_value(item)
            if not slot or code in ("delete", "clear") or not isinstance(val, dict):
                continue
            fname = str(val.get("name") or "").strip()
            dl_url = str(val.get("downloadUrl") or "").strip()
            sco_id = str(val.get("scoId") or slot).strip()
            if not fname or not dl_url:
                continue
            fkey = f"{pod_id}:{sco_id}:{dl_url}"
            if fkey in self._seen_file_share_keys:
                continue
            self._seen_file_share_keys.add(fkey)
            full_dl = resolve_ac_url(self._base_url, dl_url)
            ticket = self.launch_params.get("ticket", "")
            dl_with_ticket = (
                full_dl + (f"&ticket={ticket}" if ticket and "ticket=" not in full_dl else "")
            )
            self._emit("shared_file", {
                "pod_id": pod_id,
                "pod_name": pod_name,
                "sco_id": sco_id,
                "name": fname,
                "size": val.get("size", 0),
                "download_url": dl_with_ticket,
            })
            if ex is None:
                continue
            if is_image_filename(fname):
                candidates = [dl_with_ticket, full_dl]
                ex.submit(self._fetch_and_emit_image, gen, pod_id, sco_id, fname, candidates, "file_image", fkey)
            elif is_pdf_filename(fname):
                candidates = [dl_with_ticket, full_dl]
                ex.submit(self._fetch_and_emit_pdf, gen, pod_id, f"file_{sco_id}", fname, candidates, "pdf")

    def _open_websocket(self, params: Dict[str, str]) -> Tuple[websocket.WebSocket, str]:
        connectors = [c.strip() for c in params["connectors"].split(",") if c.strip()]
        conn_protos = parse_proto_list(params["connector_proto"], "wss", 443)
        edges = [e.strip() for e in params.get("edges", "").split(",") if e.strip()]
        origins = [o.strip() for o in params.get("origins", "").split(",") if o.strip()]
        rtmp_protos = parse_proto_list(params.get("protos", ""), "rtmp", 1935)
        app_instance = params["appInstance"]

        last_err: Optional[Exception] = None
        for connector in connectors:
            for conn_proto, conn_port in conn_protos:
                try:
                    raw_sock, conn_ip = self.net.open_tcp(connector, conn_port, timeout=15.0)
                    local_ip, local_port = raw_sock.getsockname()
                    if conn_proto.lower() == "wss":
                        ctx = ssl.create_default_context()
                        sock: socket.socket = ctx.wrap_socket(raw_sock, server_hostname=connector)
                    else:
                        sock = raw_sock

                    ws_url = f"{conn_proto}://{connector}:{conn_port}"
                    ws = websocket.create_connection(
                        ws_url,
                        socket=sock,
                        http_proxy_host=None,
                        http_proxy_port=None,
                        header=[
                            f"Origin: https://{self.host}",
                            f"Cookie: BREEZESESSION={self.session}",
                        ],
                        timeout=15.0,
                    )

                    edge = edges[0] if edges else self.host
                    origin = origins[0] if origins else f"{edge}:8506"
                    rtmp_proto, rtmp_port = rtmp_protos[0]
                    rtmp_url = f"{rtmp_proto}://{edge}:{rtmp_port}/?rtmp://{origin}/meetingas3app/{app_instance}"

                    bypass_info = (
                        f"direct via {self.net.alias} ({local_ip}:{local_port}) -> {conn_ip}:{conn_port}"
                        if self.net.enabled
                        else f"default route ({local_ip}:{local_port}) -> {conn_ip}:{conn_port}"
                    )
                    if self.on_event:
                        self._emit("ws_connected", {
                            "ws_url": ws_url,
                            "local_ip": local_ip,
                            "local_port": local_port,
                            "remote_ip": conn_ip,
                            "remote_port": conn_port,
                            "adapter": self.net.alias if self.net.enabled else "مسیر پیش‌فرض",
                            "bypass": self.net.enabled,
                        })
                        self._emit("log", {"level": "info", "text": f"اتصال WebSocket برقرار شد: {ws_url} ({bypass_info})"})
                    else:
                        print(f"{Fore.GREEN}[+] Connected to {ws_url} [{bypass_info}]{Style.RESET_ALL}")
                    return ws, rtmp_url
                except Exception as exc:
                    last_err = exc
                    if self.debug:
                        if self.on_event:
                            self._emit("log", {"level": "warn", "text": f"تلاش WS ناموفق ({connector}:{conn_port}): {exc}"})
                        else:
                            print(f"{Fore.YELLOW}[debug] WS connect attempt failed ({connector}:{conn_port}): {exc}")
        raise RuntimeError(f"Could not connect to any Adobe Connect WebSocket endpoint: {last_err}")

    def _run_session_once(self) -> None:
        self.chat_pods.clear()
        self._active_chat_pod_id = None
        self._logged_in = False
        self._greeting_retries = 0
        self.history_responders.clear()
        self._online_users.clear()
        self._user_names.clear()
        self._pending_greeting = None
        self._reset_share_state()
        self._reset_audio_state()

        self._emit("status", {"state": "connecting", "text": "در حال دریافت اطلاعات اتاق..."})
        room_title, params = fetch_launch_params(self.net, self.host, self.path, self.session)
        self.room_title = room_title
        self.launch_params = dict(params)
        raw_base = str(params.get("basepath") or params.get("basePath") or "").strip()
        if raw_base.startswith(("http://", "https://")):
            self._base_url = raw_base
        else:
            self._base_url = f"https://{self.host}{self.path}"
        if self.on_event:
            self._emit("room_info", {"room_title": room_title, "user_name": self.my_user_name, "user_id": self.my_user_id})
            self._emit("log", {"level": "info", "text": f"اتاق: {room_title}"})
        else:
            print(f"{Fore.CYAN}[*] Room: {Style.BRIGHT}{format_bidi(room_title, self.rtl_fix)}{Style.RESET_ALL}")

        if self._stop:
            return

        ws, rtmp_url = self._open_websocket(params)
        self._active_ws = ws
        self._share_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ac_share")
        try:
            self._ws_send(ws, json.dumps({"type": "WSFunc", "method": "startHeartbeat", "value": True}))
            self._ws_send(ws, json.dumps({
                "type": "NCFunc",
                "method": "connect",
                "url": rtmp_url,
                "params": {
                    "ticket": params["ticket"],
                    "reconnection": False,
                    "swfUrl": f"https://{self.host}/common/meetinghtml/index.html?view=mobileHtml",
                },
            }))

            ws.settimeout(0.5)
            last_heartbeat_sent = time.time()
            last_server_activity = time.time()
            logged_in = False

            while not self._stop:
                now = time.time()
                if now - last_heartbeat_sent >= 3.0:
                    self._ws_send(ws, json.dumps({"type": "WSFunc", "method": "startHeartbeat", "value": True}))
                    last_heartbeat_sent = now
                if now - last_server_activity > 45.0:
                    raise TimeoutError("No response from server for 45 seconds (stale connection).")

                self._maybe_send_pending_greeting(logged_in)

                try:
                    raw = ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                except OSError:
                    if self._stop:
                        return
                    raise

                if not raw:
                    if self._stop:
                        return
                    raise ConnectionError("WebSocket closed by remote host.")
                last_server_activity = time.time()

                if isinstance(raw, (bytes, bytearray)):
                    self._handle_ws_binary(bytes(raw))
                    continue

                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                mtype = obj.get("type")
                if mtype == "WSFunc":
                    continue

                if self.debug and mtype in ("NCSink", "SOSync", "NsSync"):
                    so_name = obj.get("name", "")
                    if "gShell_users" not in so_name:
                        if self.on_event:
                            self._emit("log", {"level": "debug", "text": raw[:400]})
                        else:
                            print(f"{Style.DIM}[debug] {raw[:500]}{Style.RESET_ALL}")

                if mtype == "NsSync":
                    self._handle_ns_sync(ws, obj)
                    continue

                if mtype == "NCSink":
                    method = obj.get("method")
                    if method == "onStatus":
                        status_info = obj.get("status") or {}
                        code = status_info.get("code", "")
                        if code == "NetConnection.Connect.Success":
                            if self.on_event:
                                self._emit("log", {"level": "info", "text": "ورود به نشست اتاق انجام شد. در انتظار تایید لاگین..."})
                            else:
                                print(f"{Fore.GREEN}[+] Joined room session. Waiting for login confirmation...{Style.RESET_ALL}")
                        elif code in (
                            "NetConnection.Connect.Rejected",
                            "NetConnection.Connect.Failed",
                            "NetConnection.Connect.Closed",
                        ):
                            desc = status_info.get("description", "")
                            raise RuntimeError(f"Room connection status: {code} ({desc})")

                    elif method == "onCommand":
                        cmd = obj.get("command")
                        cparams = obj.get("params") or {}
                        if cmd == "loginHandler":
                            arg0 = cparams.get("arg_0") or {}
                            lcmd = arg0.get("command")
                            if lcmd == "accepted":
                                logged_in = True
                                self._logged_in = True
                                room_uid = _norm_id(arg0.get("userID"))
                                if room_uid:
                                    self.my_room_user_id = room_uid
                                if self.on_event:
                                    self._emit("status", {"state": "connected", "text": "متصل — در حال دریافت چت و تصاویر"})
                                    self._emit("log", {"level": "info", "text": "لاگین تایید شد. در حال پیدا کردن پادهای چت و اشتراک‌گذاری..."})
                                else:
                                    print(f"{Fore.GREEN}[+] Login accepted! Discovering chat & share pods...{Style.RESET_ALL}")
                                self._ws_send(ws, json.dumps({
                                    "type": "NCFunc",
                                    "method": "createAndConnectSharedObject",
                                    "soName": "presenters/all/gShell_objects",
                                    "persistence": True,
                                }))
                                self._ws_send(ws, json.dumps({
                                    "type": "NCFunc",
                                    "method": "createAndConnectSharedObject",
                                    "soName": "presenters/all/gShell_users",
                                    "persistence": False,
                                }))
                                self._ws_send(ws, json.dumps({
                                    "type": "NCFunc",
                                    "method": "createAndConnectSharedObject",
                                    "soName": "presenters/all/gShell_advancedUserDescs",
                                    "persistence": False,
                                }))
                                self._ws_send(ws, json.dumps({
                                    "type": "NCFunc",
                                    "method": "createAndConnectSharedObject",
                                    "soName": "public/all/voipParams",
                                    "persistence": False,
                                }))
                                if self.receive_shared_media:
                                    if not HAS_SHARE_MEDIA:
                                        self._emit("log", {
                                            "level": "warn",
                                            "text": f"ماژول نمایش تصاویر کلاس بارگذاری نشد: {_SHARE_MEDIA_IMPORT_ERROR or 'import error'}",
                                        })
                                    self._ws_send(ws, json.dumps({
                                        "type": "NCFunc",
                                        "method": "createAndConnectSharedObject",
                                        "soName": "presenters/all/ContentDb_so",
                                        "persistence": True,
                                    }))
                                self._ws_send(ws, json.dumps({
                                    "type": "NCFunc",
                                    "method": "createAndConnectSharedObject",
                                    "soName": "public/all/streamList",
                                    "persistence": False,
                                }))
                                self._ws_send(ws, json.dumps({
                                    "type": "NCFunc",
                                    "method": "createAndConnectSharedObject",
                                    "soName": "public/all/voipUsers",
                                    "persistence": False,
                                }))
                                if self.receive_voice:
                                    self._ws_send(ws, json.dumps({
                                        "type": "NCFunc",
                                        "method": "createAndConnectSharedObject",
                                        "soName": "presenters/all/unifiedVoice",
                                        "persistence": False,
                                    }))
                            else:
                                raise RuntimeError(f"Room login rejected: {arg0}")
                        elif cmd == "ejected":
                            raise RuntimeError("Disconnected/ejected from room (maybe opened elsewhere or session ended).")
                        elif cmd == "serverToClientCall":
                            ns = str(cparams.get("arg_0") or "")
                            fn = str(cparams.get("arg_1") or "")
                            payload = cparams.get("arg_2")
                            if fn == "onReceiveMessage" and ns.startswith("FtChatClass"):
                                pod_id = ns.replace("FtChatClass", "", 1)
                                msg_dict = payload[0] if isinstance(payload, list) and payload else payload
                                if isinstance(msg_dict, dict):
                                    self._print_message(pod_id, msg_dict, is_history=False)

                    elif method == "onResponder":
                        rid = str(obj.get("responderId", ""))
                        pod_id = self.history_responders.pop(rid, None)
                        if pod_id is not None:
                            rparams = obj.get("params") or {}
                            arg0 = rparams.get("arg_0") if isinstance(rparams, dict) else None
                            history = arg0.get("history") if isinstance(arg0, dict) else arg0
                            msgs: List[Dict[str, Any]] = []
                            if isinstance(history, dict) and history:
                                msgs = [m for m in history.values() if isinstance(m, dict)]
                            elif isinstance(history, list) and history:
                                msgs = [m for m in history if isinstance(m, dict)]
                            if msgs:
                                self._active_chat_pod_id = pod_id
                                msgs.sort(key=lambda m: float(m.get("when", 0) or 0.0))
                                if self.history_count > 0:
                                    cutoff = max(0, len(msgs) - self.history_count)
                                    for old_msg in msgs[:cutoff]:
                                        self.seen_keys.add(self._make_dedup_key(pod_id, old_msg))
                                    recent = msgs[cutoff:]
                                    if recent:
                                        if not self.on_event:
                                            print(f"{Style.DIM}--- آخرین {len(recent)} پیام قبلی ({self.chat_pods.get(pod_id, pod_id)}) ---{Style.RESET_ALL}")
                                        for m in recent:
                                            self._print_message(pod_id, m, is_history=True)
                                        if not self.on_event:
                                            print(f"{Style.DIM}--- منتظر پیام‌های جدید ---{Style.RESET_ALL}")
                                else:
                                    for m in msgs:
                                        self.seen_keys.add(self._make_dedup_key(pod_id, m))
                            elif logged_in:
                                if self.on_event:
                                    self._emit("log", {"level": "info", "text": f"پیام قبلی در پاد {pod_id} وجود ندارد. منتظر پیام جدید..."})
                                else:
                                    print(f"{Style.DIM}[*] No prior chat history in pod {pod_id}. Waiting for new messages...{Style.RESET_ALL}")

                elif mtype == "SOSync":
                    so_name = str(obj.get("name") or "")
                    so_method = obj.get("method")
                    change_list = obj.get("changeList") or []

                    if so_name == "presenters/all/gShell_objects" and so_method == "onSync":
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            if str(item.get("code") or "").strip().lower() in ("delete", "clear"):
                                continue
                            pod_id, pod_data = extract_pod_info(item)
                            if not pod_id or not isinstance(pod_data, dict):
                                continue
                            ptype = pod_data.get("type")
                            if ptype == "FtChat":
                                pod_name = str(pod_data.get("name") or f"Chat {pod_id}")
                                self._subscribe_chat_pod(ws, pod_id, pod_name)
                            elif ptype == "FtContent" and self.receive_shared_media:
                                pod_name = str(pod_data.get("name") or f"Share {pod_id}")
                                self._subscribe_share_pod(ws, pod_id, pod_name)
                            elif ptype == "FtFileShare" and self.receive_shared_media:
                                pod_name = str(pod_data.get("name") or f"Files {pod_id}")
                                self._subscribe_file_share_pod(ws, pod_id, pod_name)

                    elif so_name == "presenters/all/gShell_users" and so_method == "onSync":
                        changed = False
                        my_rights_touched = False
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            uid = _norm_id(slot or item.get("name"))
                            if code == "clear":
                                self._online_users.clear()
                                self._user_names.clear()
                                changed = True
                            elif uid and code == "delete":
                                self._online_users.discard(uid)
                                self._user_names.pop(uid, None)
                                changed = True
                            elif uid and code in ("change", "success", "add"):
                                self._online_users.add(uid)
                                if isinstance(val, dict):
                                    uname = str(val.get("fullName") or val.get("name") or "").strip()
                                    if uname:
                                        self._user_names[uid] = uname
                                    if self.my_room_user_id and uid == _norm_id(self.my_room_user_id):
                                        if uname and not self.my_user_name:
                                            self.my_user_name = uname
                                        role = str(val.get("role") or self.my_role).strip().lower()
                                        if role:
                                            self.my_role = role
                                        er = val.get("enhancedRights")
                                        self.my_enhanced_rights = dict(er) if isinstance(er, dict) else {}
                                        my_rights_touched = True
                                changed = True
                        if changed and self.on_event:
                            self._emit("user_count", {"count": len(self._online_users)})
                        if my_rights_touched:
                            self._recompute_mic_rights(ws, announce=True)

                    elif so_name == "presenters/all/gShell_advancedUserDescs" and so_method == "onSync":
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            uid = _norm_id(slot or item.get("name"))
                            if self.my_room_user_id and uid == _norm_id(self.my_room_user_id) and isinstance(val, dict):
                                raw_st = val.get("status")
                                try:
                                    st_int = int(float(raw_st)) if raw_st is not None else 0
                                except (TypeError, ValueError):
                                    st_int = 0
                                self.my_user_status = st_int
                                new_hand = (st_int % 10) == 1
                                if new_hand != self.hand_raised:
                                    self.hand_raised = new_hand
                                    self._emit_mic_state("mic_state")

                    elif so_name == "public/all/voipParams" and so_method == "onSync":
                        touched = False
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            if slot == "isVoipEnabledForParticipants":
                                self.voip_enabled_for_participants = False if code in ("delete", "clear") else bool(val)
                                touched = True
                        if touched:
                            self._recompute_mic_rights(ws, announce=True)

                    elif so_name == "presenters/all/ContentDb_so" and so_method == "onSync":
                        updated_ct_ids: Set[str] = set()
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            slot_norm = _norm_id(slot)
                            if code == "clear":
                                self.content_db.clear()
                            elif slot_norm and code == "delete":
                                self.content_db.pop(slot_norm, None)
                            elif slot_norm and isinstance(val, dict):
                                self.content_db[slot_norm] = val
                                updated_ct_ids.add(slot_norm)
                        if updated_ct_ids:
                            for pid, pstate in list(self.share_pod_state.items()):
                                active_ct = _norm_id(pstate.get("ctID"))
                                if active_ct and active_ct in updated_ct_ids:
                                    self._sync_share_pod_content(ws, pid)

                    elif so_name == "public/all/streamList" and so_method == "onSync":
                        updated_streams: Set[str] = set()
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            slot_norm = _norm_id(slot)
                            if code == "clear":
                                self.stream_list.clear()
                                for sid in list(self._stream_audio_ns.keys()):
                                    self._stop_audio_stream(ws, sid)
                                for pid in list(self._pod_screen_ns.keys()):
                                    self._stop_screen_stream_for_pod(ws, pid)
                            elif slot_norm and code == "delete":
                                self.stream_list.pop(slot_norm, None)
                                self._stop_audio_stream(ws, slot_norm)
                                for pid, ns_id in list(self._pod_screen_ns.items()):
                                    st = self._active_screen_streams.get(ns_id)
                                    if st and _norm_id(st.get("stream_id")) == slot_norm:
                                        self._stop_screen_stream_for_pod(ws, pid)
                            elif slot_norm and isinstance(val, dict):
                                self.stream_list[slot_norm] = val
                                updated_streams.add(slot_norm)
                        if updated_streams:
                            for pid, pstate in list(self.share_pod_state.items()):
                                active_ct = _norm_id(pstate.get("ctID"))
                                cdesc = self.content_db.get(active_ct)
                                if isinstance(cdesc, dict) and str(cdesc.get("shareType") or "").lower() == "screen":
                                    self._sync_share_pod_content(ws, pid)
                            if self.receive_shared_media and self.receive_screen_share:
                                self._sync_fallback_screen_streams(ws)
                            if self.receive_voice:
                                self._sync_all_voice_streams(ws)
                            if self._my_voip_stream_id and self._my_voip_stream_id in updated_streams:
                                self._maybe_start_my_publish_stream(ws)

                    elif so_name == "public/all/voipUsers" and so_method == "onSync":
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            slot_norm = _norm_id(slot)
                            if code == "clear":
                                self.voip_users.clear()
                                for sid in list(self._stream_audio_ns.keys()):
                                    self._stop_audio_stream(ws, sid)
                                if self.my_mic_connected or self.my_mic_connecting:
                                    self._stop_my_publish_stream(ws)
                                    self.my_mic_connecting = False
                                    self.my_mic_connected = False
                                    self._my_voip_stream_id = ""
                                    self._emit_mic_state("mic_state")
                            elif slot_norm and code == "delete":
                                self.voip_users.pop(slot_norm, None)
                                if self._is_self_uid(slot_norm):
                                    self._stop_my_publish_stream(ws)
                                    self.my_mic_connecting = False
                                    self.my_mic_connected = False
                                    self.my_mic_muted = False
                                    self._my_voip_stream_id = ""
                                    self._my_voip_user_obj = {}
                                    self._emit_mic_state("mic_state")
                                else:
                                    self._stop_audio_stream_for_uid(ws, slot_norm)
                            elif slot_norm and isinstance(val, dict):
                                self.voip_users[slot_norm] = val
                                sid = _norm_id(val.get("streamId"))
                                if self._is_self_uid(slot_norm):
                                    prev_muted = self.my_mic_muted
                                    self._my_voip_user_obj = dict(val)
                                    self._my_voip_stream_id = sid
                                    self.my_mic_connected = True
                                    self.my_mic_connecting = False
                                    remote_muted = bool(val.get("isMuted", False))
                                    if remote_muted != prev_muted:
                                        self.my_mic_muted = remote_muted
                                        self._emit("log", {
                                            "level": "warn" if remote_muted else "info",
                                            "text": "🔇 میکروفون شما توسط میزبان بی‌صدا شد." if remote_muted else "🎙 میکروفون شما فعال شد.",
                                        })
                                    if sid:
                                        self._maybe_start_my_publish_stream(ws)
                                    self._emit_mic_state("mic_state")
                                else:
                                    uname = str(val.get("userName") or self._user_names.get(slot_norm) or "").strip()
                                    if sid and self.receive_voice:
                                        self._ensure_audio_stream(ws, sid, uid=slot_norm, user_name=uname)
                        self._emit_voip_roster()

                    elif so_name == "presenters/all/unifiedVoice" and so_method == "onSync":
                        if self.receive_voice:
                            self._sync_all_voice_streams(ws)

                    elif so_name.startswith("presenters/all/") and so_name.endswith("_Content") and so_method == "onSync":
                        pod_id = so_name[len("presenters/all/") : -len("_Content")]
                        pstate = self.share_pod_state.setdefault(pod_id, {"ctID": "", "sharerID": "", "last_sig": ""})
                        relevant = False
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            if code == "clear":
                                pstate["ctID"] = ""
                                pstate["sharerID"] = ""
                                relevant = True
                            elif slot in ("ctID", "sharerID"):
                                pstate[slot] = "" if code == "delete" else _norm_id(val)
                                relevant = True
                        if relevant:
                            self._sync_share_pod_content(ws, pod_id)

                    elif so_name.startswith("presenters/all/FtFileShare_FileInfo_") and so_method == "onSync":
                        pod_id = so_name[len("presenters/all/FtFileShare_FileInfo_") :]
                        self._handle_file_share_sync(pod_id, change_list)

                    elif so_name.startswith("public/all/") and so_name.endswith("_pdfContent8") and so_method == "onSync":
                        ct_id = _norm_id(so_name[len("public/all/") : -len("_pdfContent8")])
                        for item in change_list:
                            if not isinstance(item, dict):
                                continue
                            slot, code, val = extract_so_item_value(item)
                            if slot == "memento" and code not in ("delete", "clear") and val:
                                new_page = extract_pdf_page_from_memento(val, default_page=1)
                                prev_page = self._pdf_pages.get(ct_id)
                                self._pdf_pages[ct_id] = new_page
                                if new_page != prev_page:
                                    with self._share_lock:
                                        has_r = ct_id in self._pdf_renderers
                                        pod_id = self._pdf_pod_map.get(ct_id, "")
                                    if has_r and self._share_executor is not None:
                                        self._share_executor.submit(
                                            self._render_and_emit_pdf_page,
                                            self._session_gen,
                                            pod_id,
                                            ct_id,
                                            new_page,
                                            True,
                                        )

                    elif so_name.startswith("public/all/") and "_WB8" in so_name and so_method == "onSync":
                        rest = so_name[len("public/all/") :]
                        if rest.endswith("_WB8"):
                            wb_id = _norm_id(rest[: -len("_WB8")])
                            for item in change_list:
                                if not isinstance(item, dict):
                                    continue
                                slot, code, val = extract_so_item_value(item)
                                if slot == "currentPage" and val is not None and code not in ("delete", "clear"):
                                    page_id = _norm_id(val)
                                    if page_id and self._wb_pages.get(wb_id) != page_id:
                                        self._wb_pages[wb_id] = page_id
                                        self._get_wb_renderer(wb_id, page_id)
                                        shapes_so = f"public/all/{wb_id}_WB8_{page_id}"
                                        if shapes_so not in self._subscribed_wb_sos:
                                            self._subscribed_wb_sos.add(shapes_so)
                                            self._ws_send(ws, json.dumps({
                                                "type": "NCFunc",
                                                "method": "createAndConnectSharedObject",
                                                "soName": shapes_so,
                                                "persistence": True,
                                            }))
                                        else:
                                            # Returning to an already-subscribed page: immediately re-render its cached shapes!
                                            self._schedule_whiteboard_render(wb_id)
                        else:
                            wb_raw, _sep, page_raw = rest.partition("_WB8_")
                            wb_id = _norm_id(wb_raw)
                            page_id = _norm_id(page_raw)
                            if wb_id and page_id:
                                r = self._get_wb_renderer(wb_id, page_id)
                                if r is not None:
                                    wb_changed = False
                                    for item in change_list:
                                        if not isinstance(item, dict):
                                            continue
                                        slot, code, val = extract_so_item_value(item)
                                        if slot in ("tID", "lastDepthOnPage"):
                                            continue
                                        if code == "clear":
                                            r.clear()
                                            wb_changed = True
                                        elif slot and code == "delete":
                                            r.set_shape(slot, None)
                                            wb_changed = True
                                        elif slot and isinstance(val, dict):
                                            r.set_shape(slot, val)
                                            wb_changed = True
                                    if wb_changed and self._wb_pages.get(wb_id, page_id) == page_id:
                                        self._schedule_whiteboard_render(wb_id)

                    elif so_name.startswith("public/all/") and so_name.endswith("_message"):
                        pod_id = so_name[len("public/all/") : -len("_message")]
                        if so_method == "onData":
                            cmd_str = obj.get("cmdString")
                            sparams = obj.get("params") or {}
                            if cmd_str == "message":
                                msg_dict = sparams.get("arg_0") if isinstance(sparams, dict) else None
                                if isinstance(msg_dict, dict):
                                    self._print_message(pod_id, msg_dict, is_history=False)
                            elif cmd_str == "clearHistory":
                                if self.on_event:
                                    self._emit("clear_history", {"pod_id": pod_id, "pod_name": self.chat_pods.get(pod_id, pod_id)})
                                    self._emit("log", {"level": "warn", "text": f"تاریخچه چت توسط میزبان پاک شد (pod {pod_id})."})
                                else:
                                    print(f"{Fore.YELLOW}[!] Chat history cleared by host/presenter (pod {pod_id}).{Style.RESET_ALL}")
        finally:
            self._logged_in = False
            self._active_ws = None
            ex = self._share_executor
            self._share_executor = None
            self._reset_share_state()
            self._reset_audio_state()
            if ex is not None:
                try:
                    ex.shutdown(wait=False, cancel_futures=True)
                except Exception:
                    pass
            try:
                ws.close()
            except Exception:
                pass

    def run_forever(self) -> None:
        self._emit("status", {"state": "connecting", "text": "در حال بررسی نشست (Session)..."})
        info = fetch_common_info(self.net, self.host, self.session)
        self.my_user_id = info.get("user_id")
        self.my_user_name = info.get("user_name", "")
        if self.my_user_name:
            if self.on_event:
                self._emit("room_info", {
                    "room_title": self.room_title,
                    "user_name": self.my_user_name,
                    "user_id": self.my_user_id,
                    "server_version": info.get("version", "?"),
                })
                self._emit("log", {"level": "info", "text": f"ورود با نام: {self.my_user_name} (سرور {info.get('version', '?')})"})
            else:
                print(
                    f"{Fore.CYAN}[*] Signed in as: {Style.BRIGHT}{format_bidi(self.my_user_name, self.rtl_fix)}"
                    f"{Style.RESET_ALL} (user_id={self.my_user_id}, server={info.get('version', '?')})"
                )
        else:
            if self.on_event:
                self._emit("log", {"level": "warn", "text": "نام کاربر برنگشت؛ احتمالاً توکن Session منقضی شده یا نامعتبر است."})
            else:
                print(f"{Fore.YELLOW}[!] Warning: Session did not return a user name. Check if the session token is still active.{Style.RESET_ALL}")

        backoff = 3
        while not self._stop:
            try:
                self._run_session_once()
                backoff = 3
                if self._stop or not self.auto_reconnect:
                    break
            except KeyboardInterrupt:
                self._stop = True
                break
            except Exception as exc:
                if self._stop:
                    break
                if self.on_event:
                    self._emit("status", {"state": "error", "text": f"خطای اتصال: {exc}"})
                    self._emit("log", {"level": "error", "text": str(exc)})
                else:
                    print(f"{Fore.RED}[!] Connection error: {exc}{Style.RESET_ALL}")
                if not self.auto_reconnect:
                    break
                if self.on_event:
                    self._emit("status", {"state": "reconnecting", "text": f"تلاش مجدد تا {backoff} ثانیه دیگر..."})
                else:
                    print(f"{Fore.YELLOW}[*] Reconnecting in {backoff}s... (Press Ctrl+C to quit){Style.RESET_ALL}")
                for _ in range(backoff * 5):
                    if self._stop:
                        break
                    time.sleep(0.2)
                backoff = min(backoff * 2, 30)

        self._emit("status", {"state": "disconnected", "text": "قطع ارتباط"})


def main() -> None:
    configure_utf8_console()

    parser = argparse.ArgumentParser(
        description="Watch live chat messages from an Adobe Connect room while bypassing VPN/TUN tunnels."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("ADOBE_CONNECT_URL", ""),
        help="Full Adobe Connect room URL including ?session=...",
    )
    parser.add_argument(
        "--session",
        default=None,
        help="Optional BREEZESESSION token override (if omitted, extracted from URL).",
    )
    parser.add_argument(
        "--interface",
        default=None,
        help="Physical network adapter name to bind (e.g. 'Wi-Fi' or 'Ethernet'). Auto-detected if omitted.",
    )
    parser.add_argument(
        "--if-index",
        type=int,
        default=None,
        help="Override Windows interface index directly.",
    )
    parser.add_argument(
        "--source-ip",
        default=None,
        help="Override local source IPv4 address directly.",
    )
    parser.add_argument(
        "--no-bypass",
        action="store_true",
        help="Do not bind to a physical adapter; use the default OS routing table.",
    )
    parser.add_argument(
        "--history",
        type=int,
        default=200,
        help="Number of recent existing messages to display on connect (default: 200; 0 = only new messages).",
    )
    parser.add_argument(
        "--beep",
        action="store_true",
        help="Play a subtle notification sound when a new chat message arrives.",
    )
    parser.add_argument(
        "--log",
        default=None,
        help="Optional UTF-8 file path to append chat messages (e.g. chats.txt).",
    )
    parser.add_argument(
        "--rtl-fix",
        action="store_true",
        help="Reshape Persian/Arabic text for legacy cmd.exe consoles (requires arabic-reshaper & python-bidi).",
    )
    parser.add_argument(
        "--auto-repeat",
        action="store_true",
        help="Auto-send the plain text of a public message when repeated N times.",
    )
    parser.add_argument(
        "--repeat-count",
        type=int,
        default=3,
        help="Number of repetitions required to trigger auto-send (default: 3).",
    )
    parser.add_argument(
        "--repeat-window",
        type=float,
        default=60.0,
        help="Time window in seconds to count repetitions (default: 60).",
    )
    parser.add_argument(
        "--repeat-cooldown",
        type=float,
        default=120.0,
        help="Global cooldown in seconds after auto-sending any message (default: 120).",
    )
    parser.add_argument(
        "--repeat-any-user",
        action="store_true",
        help="Count repeats even if sent by the same user (default: distinct users only).",
    )
    parser.add_argument(
        "--delay",
        default=None,
        help="Wait before connecting (e.g. '3600', '1h', '1h30m', '45m', '01:00:00').",
    )
    parser.add_argument(
        "--greeting",
        default="",
        help="Optional one-time greeting message sent on first join only (e.g. 'سلام خسته نباشید').",
    )
    parser.add_argument(
        "--greeting-delay",
        type=float,
        default=0.8,
        help="Seconds to wait after subscribing to the chat pod before sending greeting (default: 0.8).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print raw protocol events for troubleshooting.",
    )
    args = parser.parse_args()

    raw_url = args.url.strip()
    if not raw_url:
        raw_url = input("Enter Adobe Connect room URL (with ?session=...): ").strip()
    if not raw_url:
        print(f"{Fore.RED}[!] No URL provided.")
        sys.exit(1)

    try:
        host, path, session = parse_room_url(raw_url, override_session=args.session)
    except ValueError as exc:
        print(f"{Fore.RED}[!] {exc}")
        sys.exit(1)

    if args.no_bypass:
        net = DirectNetworkConfig(enabled=False)
        print(f"{Fore.YELLOW}[*] VPN bypass disabled (--no-bypass). Using default OS routing.{Style.RESET_ALL}")
    elif args.if_index is not None or args.source_ip is not None:
        net = DirectNetworkConfig(
            enabled=True,
            alias=args.interface or "manual",
            if_index=args.if_index,
            source_ip=args.source_ip,
        )
        print(
            f"{Fore.GREEN}[*] Direct VPN bypass (manual): ifIndex={net.if_index}, sourceIP={net.source_ip}{Style.RESET_ALL}"
        )
    else:
        try:
            net = detect_physical_interface(preferred_name=args.interface)
            print(
                f"{Fore.GREEN}[*] Direct VPN bypass active: adapter='{net.alias}', "
                f"ifIndex={net.if_index}, sourceIP={net.source_ip}{Style.RESET_ALL}"
            )
            if net.dns_servers:
                print(f"{Style.DIM}    Direct DNS fallback: {', '.join(net.dns_servers)}{Style.RESET_ALL}")
        except Exception as exc:
            print(f"{Fore.RED}[!] Failed to configure VPN bypass: {exc}{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}    Use --interface 'Wi-Fi' or --no-bypass if needed.{Style.RESET_ALL}")
            sys.exit(1)

    if args.rtl_fix and not HAS_BIDI:
        print(
            f"{Fore.YELLOW}[!] --rtl-fix requested, but arabic-reshaper/python-bidi are not installed. "
            f"Run: pip install arabic-reshaper python-bidi{Style.RESET_ALL}"
        )

    if args.delay:
        try:
            delay_secs = parse_duration_seconds(args.delay)
        except ValueError as exc:
            print(f"{Fore.RED}[!] {exc}")
            sys.exit(1)
        if delay_secs > 0:
            deadline = time.monotonic() + delay_secs
            print(f"{Fore.YELLOW}[*] Scheduled connect in {format_countdown(delay_secs)}. Press Ctrl+C to cancel.{Style.RESET_ALL}")
            try:
                while True:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    sys.stdout.write(f"\r{Fore.CYAN}[*] Connecting in {format_countdown(rem)} ... {Style.RESET_ALL}")
                    sys.stdout.flush()
                    time.sleep(min(1.0, rem))
                sys.stdout.write("\r" + " " * 50 + "\r")
                sys.stdout.flush()
            except KeyboardInterrupt:
                print(f"\n{Fore.CYAN}[*] Cancelled.{Style.RESET_ALL}")
                return

    watcher = AdobeConnectChatWatcher(
        net=net,
        host=host,
        path=path,
        session=session,
        history_count=max(0, args.history),
        beep=args.beep,
        log_path=Path(args.log) if args.log else None,
        rtl_fix=args.rtl_fix,
        debug=args.debug,
        auto_repeat=args.auto_repeat,
        repeat_count=args.repeat_count,
        repeat_window=args.repeat_window,
        repeat_cooldown=args.repeat_cooldown,
        repeat_distinct_users=not args.repeat_any_user,
        greeting_enabled=bool(args.greeting.strip()),
        greeting_text=args.greeting.strip(),
        greeting_delay=args.greeting_delay,
    )

    print(f"{Style.DIM}[*] Press Ctrl+C to stop.{Style.RESET_ALL}\n")
    try:
        watcher.run_forever()
    except KeyboardInterrupt:
        pass
    print(f"\n{Fore.CYAN}[*] Stopped.{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
