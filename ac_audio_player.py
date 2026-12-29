#!/usr/bin/env python3
"""
Adobe Connect Live VoIP Audio Decoder & Multi-Speaker Real-Time Mixer.

Decodes FLV audio payloads streamed over Adobe Connect 10.x HTML5 WebSockets
(Nellymoser 8/16/variable kHz, Speex 16 kHz, MP3, AAC, G.711 A-law/u-law, PCM)
using PyAV + NumPy, mixes all active speakers in real time at 24 kHz Mono Int16,
and outputs cleanly via PySide6.QtMultimedia.QAudioSink with zero extra native
audio dependencies.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

try:
    import av  # type: ignore
    HAS_PYAV = True
except ImportError:
    HAS_PYAV = False

try:
    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices
    HAS_QTMULTIMEDIA = True
except Exception:
    HAS_QTMULTIMEDIA = False


OUTPUT_SAMPLE_RATE = 24000
OUTPUT_CHANNELS = 1
BYTES_PER_SAMPLE = 2  # Int16
MIX_INTERVAL_MS = 20  # 20ms frame = 480 samples = 960 bytes
MIX_FRAME_SAMPLES = (OUTPUT_SAMPLE_RATE * MIX_INTERVAL_MS) // 1000
MIX_FRAME_BYTES = MIX_FRAME_SAMPLES * BYTES_PER_SAMPLE
MAX_SPEAKER_BUFFER_BYTES = (OUTPUT_SAMPLE_RATE * BYTES_PER_SAMPLE * 450) // 1000  # ~450ms jitter cap

# FLV Audio Tag soundFormat upper nibble (soundFormat & 0xF0)
FLV_AUDIO_PCM_BE = 0x00
FLV_AUDIO_ADPCM = 0x10
FLV_AUDIO_MP3 = 0x20
FLV_AUDIO_PCM_LE = 0x30
FLV_AUDIO_NELLYMOSER_16K = 0x40
FLV_AUDIO_NELLYMOSER_8K = 0x50
FLV_AUDIO_NELLYMOSER = 0x60
FLV_AUDIO_G711_ALAW = 0x70
FLV_AUDIO_G711_ULAW = 0x80
FLV_AUDIO_AAC = 0xA0
FLV_AUDIO_SPEEX = 0xB0

# Adobe Connect HTML5 AudioEncoderWorker soundFormat: kAudioNelly (0x60) | 22050Hz (0x08) | 16-bit (0x02) | Mono (0x00)
FLV_SOUND_FORMAT_NELLY_22K = 0x6A
MIC_ENCODE_RATE = 22050
MIC_FRAME_SAMPLES = 256
MIC_PACKET_FRAMES = 2  # 512 samples (~23.2ms) per binary WebSocket audio packet

FLV_RATE_TABLE = (5512, 11025, 22050, 44100)


def parse_flv_audio_header(sound_format: int) -> Tuple[int, int, int, int]:
    """
    Parse Adobe Connect / FLV 1-byte soundFormat header.
    Returns (codec_mask, sample_rate_hz, channels, bits_per_sample).
    """
    codec_mask = sound_format & 0xF0
    channels = 2 if (sound_format & 0x01) else 1
    bits = 16 if (sound_format & 0x02) else 8
    rate = FLV_RATE_TABLE[(sound_format >> 2) & 0x03]

    if codec_mask == FLV_AUDIO_NELLYMOSER_16K:
        rate, channels = 16000, 1
    elif codec_mask == FLV_AUDIO_NELLYMOSER_8K:
        rate, channels = 8000, 1
    elif codec_mask == FLV_AUDIO_NELLYMOSER:
        channels = 1
    elif codec_mask == FLV_AUDIO_SPEEX:
        rate, channels = 16000, 1
    elif codec_mask in (FLV_AUDIO_G711_ALAW, FLV_AUDIO_G711_ULAW):
        rate, channels = 8000, 1
    return codec_mask, rate, channels, bits


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Return normalized RMS loudness in [0.0, 1.0] for Int16 LE PCM."""
    if not pcm_bytes or len(pcm_bytes) < 2:
        return 0.0
    if HAS_NUMPY:
        arr = np.frombuffer(pcm_bytes[: (len(pcm_bytes) // 2) * 2], dtype=np.int16)
        if arr.size == 0:
            return 0.0
        rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2))) / 32768.0
        return max(0.0, min(1.0, rms * 3.5))
    # Pure Python fallback
    import struct
    count = len(pcm_bytes) // 2
    samples = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
    mean_sq = sum(s * s for s in samples) / float(max(1, count))
    return max(0.0, min(1.0, (math.sqrt(mean_sq) / 32768.0) * 3.5))


class FlvAudioStreamDecoder:
    """
    Decodes per-speaker Adobe Connect FLV audio packets into unified
    24 kHz Mono Int16 LE PCM bytes using PyAV.
    """

    def __init__(self, target_rate: int = OUTPUT_SAMPLE_RATE) -> None:
        self.target_rate = int(target_rate)
        self._codec_key: Optional[Tuple[int, int, int, int]] = None
        self._ctx: Any = None
        self._resampler: Any = None
        self.codec_name: str = ""
        self.packets_decoded: int = 0
        self._aac_configured: bool = False

    def _ensure_decoder(self, codec_mask: int, rate: int, channels: int, bits: int) -> bool:
        key = (codec_mask, rate, channels, bits)
        if self._codec_key == key and self._ctx is not None:
            return True
        if not HAS_PYAV:
            return False

        codec_candidates: Dict[int, Tuple[str, ...]] = {
            FLV_AUDIO_NELLYMOSER_16K: ("nellymoser",),
            FLV_AUDIO_NELLYMOSER_8K: ("nellymoser",),
            FLV_AUDIO_NELLYMOSER: ("nellymoser",),
            FLV_AUDIO_SPEEX: ("libspeex", "speex"),
            FLV_AUDIO_MP3: ("mp3", "mp3float"),
            FLV_AUDIO_AAC: ("aac",),
            FLV_AUDIO_G711_ALAW: ("pcm_alaw",),
            FLV_AUDIO_G711_ULAW: ("pcm_mulaw",),
            FLV_AUDIO_ADPCM: ("adpcm_swf",),
            FLV_AUDIO_PCM_LE: ("pcm_s16le" if bits == 16 else "pcm_u8",),
            FLV_AUDIO_PCM_BE: ("pcm_s16le" if bits == 16 else "pcm_u8",),
        }
        names = codec_candidates.get(codec_mask)
        if not names:
            return False

        self.close()
        for cname in names:
            try:
                ctx = av.CodecContext.create(cname, "r")
                try:
                    ctx.sample_rate = rate
                except Exception:
                    pass
                try:
                    ctx.layout = "stereo" if channels == 2 else "mono"
                except Exception:
                    pass
                if codec_mask != FLV_AUDIO_AAC:
                    try:
                        ctx.open()
                    except Exception:
                        pass
                self._ctx = ctx
                self._resampler = av.AudioResampler(
                    format="s16",
                    layout="mono",
                    rate=self.target_rate,
                )
                self._codec_key = key
                self.codec_name = cname
                self._aac_configured = False
                return True
            except Exception:
                continue
        return False

    def decode_payload(self, payload: bytes) -> Optional[Tuple[bytes, float]]:
        """
        Feed one FLV audio tag payload (starting with soundFormat byte).
        Returns (pcm_24k_mono_s16le_bytes, rms_level) or None if no audio produced.
        """
        if not payload or len(payload) < 2:
            return None

        sound_format = payload[0]
        codec_mask, rate, channels, bits = parse_flv_audio_header(sound_format)

        if not self._ensure_decoder(codec_mask, rate, channels, bits):
            return None

        if codec_mask == FLV_AUDIO_AAC:
            if len(payload) < 3:
                return None
            aac_pkt_type = payload[1]
            if aac_pkt_type == 0:
                try:
                    self._ctx = av.CodecContext.create("aac", "r")
                    self._ctx.extradata = bytes(payload[2:])
                    self._ctx.open()
                    self._aac_configured = True
                except Exception:
                    return None
                return None
            if aac_pkt_type != 1:
                return None
            audio_body = payload[2:]
        else:
            audio_body = payload[1:]

        if not audio_body:
            return None

        try:
            pkt = av.Packet(audio_body)
            frames = self._ctx.decode(pkt)
        except Exception:
            return None

        if not frames:
            return None

        out_chunks: List[bytes] = []
        for frame in frames:
            try:
                # Ensure Nellymoser / Speex / G.711 carry the true FLV sample rate before resampling
                if codec_mask in (
                    FLV_AUDIO_NELLYMOSER_16K,
                    FLV_AUDIO_NELLYMOSER_8K,
                    FLV_AUDIO_NELLYMOSER,
                    FLV_AUDIO_SPEEX,
                    FLV_AUDIO_G711_ALAW,
                    FLV_AUDIO_G711_ULAW,
                ) and frame.sample_rate != rate:
                    frame.sample_rate = rate

                resampled_list = self._resampler.resample(frame)
                if not isinstance(resampled_list, list):
                    resampled_list = [resampled_list] if resampled_list is not None else []
                for rf in resampled_list:
                    if rf is None or rf.samples <= 0:
                        continue
                    if HAS_NUMPY:
                        arr = rf.to_ndarray()
                        if arr.ndim > 1:
                            arr = arr[0]
                        out_chunks.append(np.ascontiguousarray(arr, dtype=np.int16).tobytes())
                    else:
                        out_chunks.append(bytes(rf.planes[0])[: rf.samples * BYTES_PER_SAMPLE])
            except Exception:
                continue

        if not out_chunks:
            return None
        pcm = b"".join(out_chunks)
        if not pcm:
            return None
        self.packets_decoded += 1
        return pcm, compute_pcm16_rms(pcm)

    def close(self) -> None:
        if self._ctx is not None:
            try:
                self._ctx.close()
            except Exception:
                pass
            self._ctx = None
        self._resampler = None
        self._codec_key = None
        self._aac_configured = False


class _SpeakerChannel:
    __slots__ = ("account_id", "speaker_key", "speaker_name", "buf", "last_rms", "last_rx_mono")

    def __init__(self, account_id: str, speaker_key: str, speaker_name: str) -> None:
        self.account_id = account_id
        self.speaker_key = speaker_key
        self.speaker_name = speaker_name
        self.buf = bytearray()
        self.last_rms: float = 0.0
        self.last_rx_mono: float = 0.0


def mix_pcm16_chunks(chunks: List[bytes], volume: float = 1.0) -> bytes:
    """Mix one or more equal-length Int16 LE PCM buffers cleanly with soft clipping."""
    if not chunks:
        return b""
    max_len = max(len(c) for c in chunks)
    max_len = (max_len // 2) * 2
    if max_len <= 0:
        return b""

    vol = max(0.0, min(1.8, float(volume)))
    if HAS_NUMPY:
        n_samples = max_len // 2
        acc = np.zeros(n_samples, dtype=np.float32)
        for c in chunks:
            usable = (len(c) // 2) * 2
            if usable <= 0:
                continue
            arr = np.frombuffer(c[:usable], dtype=np.int16).astype(np.float32)
            acc[: arr.size] += arr
        if vol != 1.0:
            acc *= vol
        # Soft saturation above ~90% prevents harsh digital crackle when 2+ people speak loudly
        peak = float(np.max(np.abs(acc))) if acc.size else 0.0
        if peak > 30000.0:
            acc = np.tanh(acc / 32768.0) * 32000.0
        mixed = np.clip(acc, -32768.0, 32767.0).astype(np.int16)
        return mixed.tobytes()

    import struct
    n_samples = max_len // 2
    acc_py = [0.0] * n_samples
    for c in chunks:
        cnt = len(c) // 2
        if cnt <= 0:
            continue
        vals = struct.unpack(f"<{cnt}h", c[: cnt * 2])
        for i, v in enumerate(vals):
            acc_py[i] += v
    out_vals = [max(-32768, min(32767, int(round(v * vol)))) for v in acc_py]
    return struct.pack(f"<{n_samples}h", *out_vals)


if HAS_QTMULTIMEDIA:
    class LiveClassAudioMixer(QObject):
        """
        Thread-safe multi-speaker, multi-account live audio mixer backed by
        PySide6.QtMultimedia.QAudioSink (24 kHz Mono Int16).
        """

        speakers_changed = Signal(str, list)  # (account_id, [{"key", "name", "rms", "speaking"}])

        def __init__(self, parent: Optional[QObject] = None) -> None:
            super().__init__(parent)
            self._lock = threading.Lock()
            self._channels: Dict[Tuple[str, str], _SpeakerChannel] = {}
            self._muted: bool = False
            self._volume: float = 1.0
            self._active_account_id: str = ""
            self._active_account_only: bool = True
            self._shutting_down: bool = False

            self._sink: Optional[QAudioSink] = None
            self._out_io: Any = None
            self._last_audio_mono: float = 0.0
            self._last_ui_emit_mono: float = 0.0
            self._last_emitted_sig: Dict[str, Any] = {}

            self._mix_timer = QTimer(self)
            self._mix_timer.setInterval(MIX_INTERVAL_MS)
            self._mix_timer.timeout.connect(self._on_mix_tick)
            self._mix_timer.start()

        # ------------------------------------------------------------------ Config
        def is_muted(self) -> bool:
            return self._muted

        def volume(self) -> float:
            return self._volume

        def set_muted(self, muted: bool) -> None:
            flag = bool(muted)
            if flag == self._muted:
                return
            self._muted = flag
            if flag:
                self._stop_sink()

        def set_volume(self, volume: float) -> None:
            self._volume = max(0.0, min(1.5, float(volume)))

        def set_active_account(self, account_id: str) -> None:
            self._active_account_id = str(account_id or "")

        def set_active_account_only(self, active_only: bool) -> None:
            self._active_account_only = bool(active_only)

        # ------------------------------------------------------------------ Producer API (Thread-Safe)
        def push_pcm(
            self,
            account_id: str,
            speaker_key: str,
            speaker_name: str,
            pcm_s16le: bytes,
            rms: float = 0.0,
        ) -> None:
            if self._shutting_down or not pcm_s16le:
                return
            aid = str(account_id or "")
            skey = str(speaker_key or "speaker")
            sname = str(speaker_name or "سخنران").strip() or "سخنران"
            now = time.monotonic()
            with self._lock:
                ch = self._channels.get((aid, skey))
                if ch is None:
                    ch = _SpeakerChannel(aid, skey, sname)
                    self._channels[(aid, skey)] = ch
                elif sname and sname != "سخنران":
                    ch.speaker_name = sname
                ch.last_rms = max(float(rms), ch.last_rms * 0.5)
                ch.last_rx_mono = now
                if not self._muted and (not self._active_account_only or not self._active_account_id or aid == self._active_account_id):
                    ch.buf.extend(pcm_s16le)
                    # Keep jitter latency tight (< 450ms) so live speech never drifts behind
                    if len(ch.buf) > MAX_SPEAKER_BUFFER_BYTES:
                        excess = len(ch.buf) - (MAX_SPEAKER_BUFFER_BYTES // 2)
                        excess -= excess % 2
                        del ch.buf[:excess]

        def remove_speaker(self, account_id: str, speaker_key: str) -> None:
            with self._lock:
                self._channels.pop((str(account_id or ""), str(speaker_key or "")), None)

        def clear_account(self, account_id: str) -> None:
            aid = str(account_id or "")
            with self._lock:
                for k in [key for key in self._channels if key[0] == aid]:
                    self._channels.pop(k, None)
            self._last_emitted_sig.pop(aid, None)
            self.speakers_changed.emit(aid, [])

        # ------------------------------------------------------------------ Sink Lifecycle
        def _ensure_sink(self) -> bool:
            if self._shutting_down:
                return False
            if self._sink is not None and self._out_io is not None:
                return True
            try:
                dev = QMediaDevices.defaultAudioOutput()
                if dev.isNull():
                    return False
                fmt = QAudioFormat()
                fmt.setSampleRate(OUTPUT_SAMPLE_RATE)
                fmt.setChannelCount(OUTPUT_CHANNELS)
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                if not dev.isFormatSupported(fmt):
                    # Try 48 kHz or preferred Int16 mono if 24 kHz unsupported
                    pref = dev.preferredFormat()
                    if pref.sampleFormat() == QAudioFormat.SampleFormat.Int16 and pref.channelCount() == 1:
                        fmt = pref
                sink = QAudioSink(dev, fmt, self)
                sink.setBufferSize(OUTPUT_SAMPLE_RATE * BYTES_PER_SAMPLE)  # ~1s OS buffer
                io_dev = sink.start()
                if io_dev is None:
                    sink.stop()
                    sink.deleteLater()
                    return False
                self._sink = sink
                self._out_io = io_dev
                return True
            except Exception:
                self._stop_sink()
                return False

        def _stop_sink(self) -> None:
            sink = self._sink
            self._sink = None
            self._out_io = None
            if sink is not None:
                try:
                    sink.stop()
                except Exception:
                    pass
                try:
                    sink.deleteLater()
                except Exception:
                    pass

        # ------------------------------------------------------------------ Mixing Tick (UI Thread, 20ms)
        def _on_mix_tick(self) -> None:
            if self._shutting_down:
                return
            now = time.monotonic()
            chunks_to_mix: List[bytes] = []
            by_account: Dict[str, List[Dict[str, Any]]] = {}

            with self._lock:
                stale_keys: List[Tuple[str, str]] = []
                for key, ch in self._channels.items():
                    age = now - ch.last_rx_mono
                    if age > 4.0 and not ch.buf:
                        stale_keys.append(key)
                        continue
                    if age > 0.45:
                        ch.last_rms *= 0.6
                        if ch.last_rms < 0.01:
                            ch.last_rms = 0.0

                    allow_play = (
                        not self._muted
                        and self._volume > 0.001
                        and (not self._active_account_only or not self._active_account_id or ch.account_id == self._active_account_id)
                    )
                    if ch.buf:
                        take = min(len(ch.buf), MIX_FRAME_BYTES * 2)
                        take -= take % 2
                        if take > 0:
                            raw_slice = bytes(ch.buf[:take])
                            del ch.buf[:take]
                            if allow_play:
                                chunks_to_mix.append(raw_slice)
                    if ch.last_rms >= 0.025 or age <= 0.65:
                        by_account.setdefault(ch.account_id, []).append({
                            "key": ch.speaker_key,
                            "name": ch.speaker_name,
                            "rms": round(ch.last_rms, 3),
                            "speaking": ch.last_rms >= 0.035 and age <= 0.5,
                        })
                for sk in stale_keys:
                    self._channels.pop(sk, None)

            if chunks_to_mix and not self._muted and self._volume > 0.001:
                mixed = mix_pcm16_chunks(chunks_to_mix, volume=self._volume)
                if mixed and self._ensure_sink() and self._out_io is not None:
                    try:
                        free = self._sink.bytesFree() if self._sink is not None else len(mixed)
                        if free >= len(mixed):
                            self._out_io.write(mixed)
                        elif free >= 2:
                            self._out_io.write(mixed[: (free // 2) * 2])
                        self._last_audio_mono = now
                    except Exception:
                        self._stop_sink()
            elif self._sink is not None and (now - self._last_audio_mono) > 3.5:
                # Idle auto-suspend so OS audio device isn't held during silence
                self._stop_sink()

            # Emit speaker activity updates at <= 4 Hz so UI stays light & crisp
            if (now - self._last_ui_emit_mono) >= 0.25:
                self._last_ui_emit_mono = now
                all_aids = set(by_account.keys()) | set(self._last_emitted_sig.keys())
                for aid in all_aids:
                    lst = by_account.get(aid, [])
                    lst.sort(key=lambda x: (not x["speaking"], -x["rms"], x["name"]))
                    sig = tuple((x["key"], x["name"], x["speaking"], round(x["rms"], 1)) for x in lst)
                    if self._last_emitted_sig.get(aid) != sig:
                        if lst:
                            self._last_emitted_sig[aid] = sig
                        else:
                            self._last_emitted_sig.pop(aid, None)
                        self.speakers_changed.emit(aid, lst)

        def shutdown(self) -> None:
            self._shutting_down = True
            try:
                self._mix_timer.stop()
            except Exception:
                pass
            self._stop_sink()
            with self._lock:
                self._channels.clear()
else:
    LiveClassAudioMixer = None  # type: ignore


class FlvNellymoserEncoder:
    """
    Encodes local microphone PCM (any mono/stereo Int16/Float32 sample rate) into
    Adobe Connect native 22050 Hz Mono Nellymoser FLV audio tag payloads (0x6A + 64B blocks).
    """

    def __init__(self, target_rate: int = MIC_ENCODE_RATE) -> None:
        self.target_rate = int(target_rate)
        self._ctx: Any = None
        self._buf = bytearray()  # float32 22050 Hz mono samples
        self._pending_blocks: List[bytes] = []
        self._open_encoder()

    def _open_encoder(self) -> None:
        if not HAS_PYAV:
            return
        try:
            ctx = av.CodecContext.create("nellymoser", "w")
            ctx.sample_rate = self.target_rate
            ctx.layout = "mono"
            ctx.format = "flt"
            ctx.open()
            self._ctx = ctx
        except Exception:
            self._ctx = None

    @property
    def ready(self) -> bool:
        return self._ctx is not None and HAS_NUMPY

    def reset(self) -> None:
        self._buf.clear()
        self._pending_blocks.clear()

    def encode_pcm16(
        self,
        pcm_s16le: bytes,
        sample_rate: int,
        channels: int = 1,
    ) -> List[Tuple[bytes, float]]:
        """
        Feed raw Int16 LE microphone PCM.
        Returns a list of (flv_payload_bytes, rms_level) ready to wrap in Adobe Connect binary NS pkt.
        """
        if not self.ready or not pcm_s16le or len(pcm_s16le) < 2:
            return []
        usable = (len(pcm_s16le) // 2) * 2
        arr = np.frombuffer(pcm_s16le[:usable], dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            n_frames = arr.size // channels
            if n_frames <= 0:
                return []
            arr = arr[: n_frames * channels].reshape(n_frames, channels).mean(axis=1)

        if sample_rate != self.target_rate and arr.size > 1:
            dst_len = max(1, int(round(arr.size * (self.target_rate / float(sample_rate)))))
            x_old = np.linspace(0.0, 1.0, arr.size, endpoint=False)
            x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False)
            arr = np.interp(x_new, x_old, arr).astype(np.float32)

        self._buf.extend(np.ascontiguousarray(arr, dtype=np.float32).tobytes())
        frame_bytes = MIC_FRAME_SAMPLES * 4
        out_packets: List[Tuple[bytes, float]] = []

        while len(self._buf) >= frame_bytes:
            raw_f = bytes(self._buf[:frame_bytes])
            del self._buf[:frame_bytes]
            chunk = np.frombuffer(raw_f, dtype=np.float32)
            rms = float(np.sqrt(np.mean(chunk * chunk)))
            rms_norm = max(0.0, min(1.0, rms * 3.8))
            try:
                fr = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="flt", layout="mono")
                fr.sample_rate = self.target_rate
                for pkt in self._ctx.encode(fr):
                    b = bytes(pkt)
                    if b:
                        self._pending_blocks.append(b)
                if len(self._pending_blocks) >= MIC_PACKET_FRAMES:
                    body = b"".join(self._pending_blocks[:MIC_PACKET_FRAMES])
                    del self._pending_blocks[:MIC_PACKET_FRAMES]
                    out_packets.append((bytes([FLV_SOUND_FORMAT_NELLY_22K]) + body, rms_norm))
            except Exception:
                continue
        return out_packets

    def close(self) -> None:
        self.reset()
        if self._ctx is not None:
            try:
                self._ctx.close()
            except Exception:
                pass
            self._ctx = None


if HAS_QTMULTIMEDIA:
    class LiveClassMicPublisher(QObject):
        """
        Captures the Windows default microphone via PySide6.QtMultimedia.QAudioSource,
        encodes 22050 Hz Mono Nellymoser frames via PyAV, and emits binary FLV payloads
        for live Adobe Connect WebSocket publishing.
        """

        encoded_packet = Signal(str, bytes, float)  # (account_id, flv_payload, rms)
        level_changed = Signal(str, float)          # (account_id, rms)
        error_occurred = Signal(str, str)           # (account_id, error_msg)

        def __init__(self, parent: Optional[QObject] = None) -> None:
            super().__init__(parent)
            self._source: Optional[QAudioSource] = None
            self._in_io: Any = None
            self._encoder: Optional[FlvNellymoserEncoder] = None
            self._account_id: str = ""
            self._sample_rate: int = MIC_ENCODE_RATE
            self._channels: int = 1
            self._muted: bool = False
            self._last_level_emit: float = 0.0

        def is_capturing(self) -> bool:
            return self._source is not None and bool(self._account_id)

        def active_account_id(self) -> str:
            return self._account_id

        def set_muted(self, muted: bool) -> None:
            self._muted = bool(muted)
            if self._muted and self._account_id:
                self.level_changed.emit(self._account_id, 0.0)

        def start(self, account_id: str, muted: bool = False) -> Tuple[bool, str]:
            aid = str(account_id or "")
            if self._source is not None and self._account_id == aid:
                self._muted = bool(muted)
                return True, ""
            self.stop()

            dev = QMediaDevices.defaultAudioInput()
            if dev.isNull():
                msg = "میکروفونی روی سیستم پیدا نشد. اتصال میکروفون را بررسی کنید."
                self.error_occurred.emit(aid, msg)
                return False, msg

            enc = FlvNellymoserEncoder(target_rate=MIC_ENCODE_RATE)
            if not enc.ready:
                msg = "کدک ارسال صدای Nellymoser آماده نیست (PyAV/NumPy)."
                self.error_occurred.emit(aid, msg)
                return False, msg

            fmt = QAudioFormat()
            fmt.setSampleRate(MIC_ENCODE_RATE)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not dev.isFormatSupported(fmt):
                # Try 16kHz / 44.1kHz / 48kHz Int16 mono or device preferred Int16
                picked = None
                for sr in (16000, 44100, 48000):
                    for ch in (1, 2):
                        cand = QAudioFormat()
                        cand.setSampleRate(sr)
                        cand.setChannelCount(ch)
                        cand.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                        if dev.isFormatSupported(cand):
                            picked = cand
                            break
                    if picked is not None:
                        break
                if picked is None:
                    pref = dev.preferredFormat()
                    if pref.sampleFormat() == QAudioFormat.SampleFormat.Int16:
                        picked = pref
                if picked is None:
                    enc.close()
                    msg = "فرمت صوتی میکروفون توسط سیستم پشتیبانی نشد."
                    self.error_occurred.emit(aid, msg)
                    return False, msg
                fmt = picked

            try:
                src = QAudioSource(dev, fmt, self)
                src.setBufferSize(fmt.sampleRate() * fmt.channelCount() * 2 // 5)  # ~200ms buffer
                io_dev = src.start()
                if io_dev is None:
                    src.deleteLater()
                    enc.close()
                    msg = "دسترسی به میکروفون ویندوز ممکن نشد. تنظیمات حریم خصوصی میکروفون را بررسی کنید."
                    self.error_occurred.emit(aid, msg)
                    return False, msg
                self._source = src
                self._in_io = io_dev
                self._encoder = enc
                self._account_id = aid
                self._sample_rate = fmt.sampleRate()
                self._channels = fmt.channelCount()
                self._muted = bool(muted)
                io_dev.readyRead.connect(self._on_mic_ready_read)
                return True, ""
            except Exception as exc:
                enc.close()
                msg = f"خطا در راه‌اندازی میکروفون: {exc}"
                self.error_occurred.emit(aid, msg)
                return False, msg

        def _on_mic_ready_read(self) -> None:
            io_dev = self._in_io
            enc = self._encoder
            aid = self._account_id
            if io_dev is None or enc is None or not aid:
                return
            try:
                raw = bytes(io_dev.readAll().data())
            except Exception:
                return
            if not raw:
                return
            if self._muted:
                return
            packets = enc.encode_pcm16(raw, self._sample_rate, self._channels)
            now = time.monotonic()
            max_rms = 0.0
            for flv_payload, rms in packets:
                if rms > max_rms:
                    max_rms = rms
                self.encoded_packet.emit(aid, flv_payload, rms)
            if packets and (now - self._last_level_emit) >= 0.12:
                self._last_level_emit = now
                self.level_changed.emit(aid, max_rms)

        def stop(self) -> None:
            aid = self._account_id
            self._account_id = ""
            if self._in_io is not None:
                try:
                    self._in_io.readyRead.disconnect(self._on_mic_ready_read)
                except Exception:
                    pass
                self._in_io = None
            if self._source is not None:
                try:
                    self._source.stop()
                except Exception:
                    pass
                try:
                    self._source.deleteLater()
                except Exception:
                    pass
                self._source = None
            if self._encoder is not None:
                self._encoder.close()
                self._encoder = None
            if aid:
                self.level_changed.emit(aid, 0.0)

        def shutdown(self) -> None:
            self.stop()
else:
    LiveClassMicPublisher = None  # type: ignore
