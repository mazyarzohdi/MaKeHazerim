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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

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
    "xray",
    "sing-box",
    "singbox",
    "wintun",
    "wireguard",
    "wiresock",
    "tap-windows",
    "tap ",
    "tun",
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
    "v2ray",
    "nekobox",
    "nekoray",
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
    "\u200b": "",
    "\ufeff": "",
})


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
    """Normalize whitespace and Arabic/Persian character variants for repeat matching."""
    cleaned = text.translate(_PERSIAN_NORM_MAP).strip().lower()
    cleaned = re.sub(r"\s+", " ", cleaned)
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
        # (pod_id, norm_text) -> list of (timestamp, sender_key)
        self._hits: Dict[Tuple[str, str], List[Tuple[float, str]]] = {}
        # Global timestamp of the last auto-sent message (blocks all auto-sends during cooldown)
        self._last_sent_at: Optional[float] = None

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

    def record(
        self,
        pod_id: str,
        raw_text: str,
        sender_key: str,
        now: Optional[float] = None,
    ) -> Optional[str]:
        """Record a live public message. Returns the clean message text to send if threshold is hit."""
        if not self.enabled:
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
        if self._last_sent_at is not None and (ts - self._last_sent_at) < self.cooldown_seconds:
            return None

        # Prune expired hits
        cutoff = ts - self.window_seconds
        entries = [(t, s) for (t, s) in self._hits.get(bucket, []) if t >= cutoff]
        entries.append((ts, sender_key or "unknown"))
        self._hits[bucket] = entries

        if self.distinct_users:
            count = len({s for (_t, s) in entries})
        else:
            count = len(entries)

        if count >= self.threshold:
            self._hits.clear()
            self._last_sent_at = ts
            return clean_text[:1024]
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

        # Fast path: use OS DNS first, verify it is not a VPN fake-IP (198.18.0.0/15)
        try:
            sys_ip = socket.gethostbyname(hostname)
            if sys_ip and not sys_ip.startswith(("198.18.", "198.19.", "127.")):
                self._dns_cache[hostname] = (sys_ip, time.time() + 180)
                return sys_ip
        except OSError:
            sys_ip = ""

        if self.enabled:
            servers = list(dict.fromkeys(self.dns_servers + list(FALLBACK_DNS_SERVERS)))
            for server in servers:
                ip = self._dns_query_udp(hostname, server, timeout=1.0)
                if ip and not ip.startswith(("198.18.", "198.19.", "127.")):
                    self._dns_cache[hostname] = (ip, time.time() + 180)
                    return ip

        if sys_ip:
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
    chosen = physical[0]
    return DirectNetworkConfig(
        enabled=True,
        alias=chosen["Name"],
        if_index=int(chosen["ifIndex"]),
        source_ip=chosen["IPAddress"],
        dns_servers=list(chosen.get("Dns") or []),
    )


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
    pod_id = str(change_item.get("name", "")).strip() or None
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
        history_count: int = 5,
        beep: bool = False,
        log_path: Optional[Path] = None,
        rtl_fix: bool = False,
        debug: bool = False,
        auto_reconnect: bool = True,
        on_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        auto_repeat: bool = False,
        repeat_count: int = 3,
        repeat_window: float = 60.0,
        repeat_cooldown: float = 120.0,
        repeat_distinct_users: bool = True,
        greeting_enabled: bool = False,
        greeting_text: str = "",
        greeting_already_sent: bool = False,
        greeting_delay: float = 0.8,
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

        self.my_user_id: Optional[str] = None
        self.my_user_name: str = ""
        self.room_title: str = ""
        self.seen_keys: Set[Tuple[str, str, str, str]] = set()
        self.chat_pods: Dict[str, str] = {}  # pod_id -> pod_name
        self.history_responders: Dict[str, str] = {}  # responderId -> pod_id
        self._online_users: Set[str] = set()
        self.next_responder_id = 1
        self._stop = False
        self._active_ws: Optional[websocket.WebSocket] = None
        self._ws_send_lock = threading.Lock()

    def _ws_send(self, ws: websocket.WebSocket, data: str) -> None:
        with self._ws_send_lock:
            ws.send(data)

    def configure_greeting(self, enabled: bool, text: str) -> None:
        self.greeting_enabled = bool(enabled)
        self.greeting_text = str(text or "").strip()
        if not self.greeting_enabled or not self.greeting_text:
            self._pending_greeting = None

    def reset_greeting_sent(self) -> None:
        self._greeting_sent = False

    def _maybe_send_pending_greeting(self, logged_in: bool) -> None:
        if (
            not logged_in
            or self._greeting_sent
            or not self.greeting_enabled
            or not self.greeting_text
            or self._pending_greeting is None
        ):
            return
        pod_id, send_at = self._pending_greeting
        if time.monotonic() < send_at:
            return
        self._pending_greeting = None
        clean_text = self.greeting_text.strip()[:1024]
        if not clean_text:
            return
        sent_ok = self.send_chat_message(pod_id, clean_text)
        if sent_ok:
            self._greeting_sent = True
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
                    "text": f"👋 پیام ورود ارسال شد (فقط یک‌بار برای این سشن): «{clean_text}»",
                })
            else:
                disp = format_bidi(clean_text, self.rtl_fix)
                print(f"{Fore.CYAN}[پیام ورود] {Style.BRIGHT}{disp}{Style.RESET_ALL}")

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
        """Send a user-typed public chat message to the specified or first chat pod."""
        target_pod = pod_id
        if not target_pod:
            if not self.chat_pods:
                return False
            target_pod = next(iter(self.chat_pods.keys()))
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
            msg_type = int(msg_type)
        except (TypeError, ValueError):
            msg_type = 0
        label, label_color = CHAT_TYPE_LABELS.get(msg_type, ("پیام", Fore.WHITE))
        pod_name = self.chat_pods.get(pod_id, f"Chat {pod_id}")

        target_info = f" -> {recipient}" if (msg_type == 2 and recipient) else ""
        is_me = bool(self.my_user_id and str(msg.get("fromPID", "")) == str(self.my_user_id))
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
            sender_key = str(msg.get("fromPID") or sender)
            to_repeat = self.repeat_detector.record(pod_id, str(text), sender_key)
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
        self.history_responders.clear()
        self._online_users.clear()
        self._pending_greeting = None

        self._emit("status", {"state": "connecting", "text": "در حال دریافت اطلاعات اتاق..."})
        room_title, params = fetch_launch_params(self.net, self.host, self.path, self.session)
        self.room_title = room_title
        if self.on_event:
            self._emit("room_info", {"room_title": room_title, "user_name": self.my_user_name, "user_id": self.my_user_id})
            self._emit("log", {"level": "info", "text": f"اتاق: {room_title}"})
        else:
            print(f"{Fore.CYAN}[*] Room: {Style.BRIGHT}{format_bidi(room_title, self.rtl_fix)}{Style.RESET_ALL}")

        if self._stop:
            return

        ws, rtmp_url = self._open_websocket(params)
        self._active_ws = ws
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
                    continue

                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                mtype = obj.get("type")
                if mtype == "WSFunc":
                    continue

                if self.debug and mtype in ("NCSink", "SOSync"):
                    so_name = obj.get("name", "")
                    if "gShell_users" not in so_name:
                        if self.on_event:
                            self._emit("log", {"level": "debug", "text": raw[:400]})
                        else:
                            print(f"{Style.DIM}[debug] {raw[:500]}{Style.RESET_ALL}")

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
                                if self.on_event:
                                    self._emit("status", {"state": "connected", "text": "متصل — در حال دریافت چت‌ها"})
                                    self._emit("log", {"level": "info", "text": "لاگین تایید شد. در حال پیدا کردن پادهای چت..."})
                                else:
                                    print(f"{Fore.GREEN}[+] Login accepted! Discovering chat pods...{Style.RESET_ALL}")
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
                            history = arg0.get("history") if isinstance(arg0, dict) else None
                            if isinstance(history, dict) and history:
                                msgs = list(history.values())
                                msgs.sort(key=lambda m: float(m.get("when", 0)) if isinstance(m, dict) else 0.0)
                                if self.history_count > 0:
                                    cutoff = max(0, len(msgs) - self.history_count)
                                    for old_msg in msgs[:cutoff]:
                                        if isinstance(old_msg, dict):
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
                                        if isinstance(m, dict):
                                            self.seen_keys.add(self._make_dedup_key(pod_id, m))
                            elif logged_in:
                                if self.on_event:
                                    self._emit("log", {"level": "info", "text": f"پیام قبلی در پاد {pod_id} وجود ندارد. منتظر پیام جدید..."})
                                else:
                                    print(f"{Style.DIM}[*] No prior chat history in pod {pod_id}. Waiting for new messages...{Style.RESET_ALL}")

                elif mtype == "SOSync":
                    so_name = str(obj.get("name") or "")
                    so_method = obj.get("method")
                    if so_name == "presenters/all/gShell_objects" and so_method == "onSync":
                        for item in obj.get("changeList") or []:
                            if not isinstance(item, dict):
                                continue
                            pod_id, pod_data = extract_pod_info(item)
                            if pod_id and isinstance(pod_data, dict) and pod_data.get("type") == "FtChat":
                                pod_name = str(pod_data.get("name") or f"Chat {pod_id}")
                                self._subscribe_chat_pod(ws, pod_id, pod_name)

                    elif so_name == "presenters/all/gShell_users" and so_method == "onSync":
                        changed = False
                        for item in obj.get("changeList") or []:
                            if not isinstance(item, dict):
                                continue
                            code = str(item.get("code") or "")
                            uid = str(item.get("name") or "").strip()
                            if code == "clear":
                                self._online_users.clear()
                                changed = True
                            elif uid and code == "delete":
                                self._online_users.discard(uid)
                                changed = True
                            elif uid and code in ("change", "success", "add"):
                                self._online_users.add(uid)
                                changed = True
                        if changed and self.on_event:
                            self._emit("user_count", {"count": len(self._online_users)})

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
            self._active_ws = None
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
        default=5,
        help="Number of recent existing messages to display on connect (default: 5; 0 = only new messages).",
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
