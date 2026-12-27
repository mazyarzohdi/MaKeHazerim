package ir.makehazerim.app

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.graphics.pdf.PdfRenderer
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.provider.MediaStore
import androidx.core.content.FileProvider
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.Inflater
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt
import kotlin.math.tanh

/**
 * Native Android media engine for Adobe Connect / Vadana Share Pods & Live VoIP:
 *  1) Crisp hardware-backed PDF slide rendering via android.graphics.pdf.PdfRenderer
 *  2) Real-time multi-speaker VoIP audio decoder & 24kHz Mono Int16 soft-clipping mixer
 *     supporting Nellymoser (8/16/var kHz), MP3 (MediaCodec), AAC (MediaCodec),
 *     G.711 A-law / u-law, and Linear PCM
 *  3) Live Screen Share video decoder supporting JPEG, Flash ScreenVideo v1/v2 (zlib tiles),
 *     and H.264/AVC (MediaCodec)
 *  4) Gallery save (MediaStore) & Android share sheet for shared slides/images
 */
class ClassMediaBridge(
    private val context: Context,
    private val onSpeakersActivity: (String, List<Map<String, Any>>) -> Unit
) {
    companion object {
        private const val OUTPUT_SAMPLE_RATE = 24000
        private const val MIX_INTERVAL_MS = 20L
        private const val MIX_FRAME_SAMPLES = 480 // 20ms @ 24kHz
        private const val MAX_SPEAKER_BUFFER_SAMPLES = 10800 // ~450ms jitter cap

        // FLV Audio soundFormat upper nibble
        private const val FLV_AUDIO_PCM_BE = 0x00
        private const val FLV_AUDIO_MP3 = 0x20
        private const val FLV_AUDIO_PCM_LE = 0x30
        private const val FLV_AUDIO_NELLYMOSER_16K = 0x40
        private const val FLV_AUDIO_NELLYMOSER_8K = 0x50
        private const val FLV_AUDIO_NELLYMOSER = 0x60
        private const val FLV_AUDIO_G711_ALAW = 0x70
        private const val FLV_AUDIO_G711_ULAW = 0x80
        private const val FLV_AUDIO_AAC = 0xA0
        private val FLV_RATES = intArrayOf(5512, 11025, 22050, 44100)

        // FLV Video codec IDs
        private const val FLV_VIDEO_JPEG = 1
        private const val FLV_VIDEO_SCREEN_V1 = 3
        private const val FLV_VIDEO_SCREEN_V2 = 6
        private const val FLV_VIDEO_H264 = 7
    }

    // -------------------------------------------------------------------------
    // 1. Native PDF Slide Renderer (android.graphics.pdf.PdfRenderer)
    // -------------------------------------------------------------------------
    private data class OpenPdfDoc(
        val file: File,
        val pfd: ParcelFileDescriptor,
        val renderer: PdfRenderer,
        val pageCount: Int
    )

    private val pdfLock = Any()
    private val openPdfs = HashMap<String, OpenPdfDoc>()

    fun openPdf(docId: String, bytes: ByteArray): Map<String, Any> {
        if (bytes.isEmpty()) {
            return mapOf("ok" to false, "error" to "Empty PDF bytes")
        }
        synchronized(pdfLock) {
            closePdfLocked(docId)
            return try {
                val dir = File(context.cacheDir, "ac_pdfs").apply { mkdirs() }
                val safeName = docId.replace(Regex("[^a-zA-Z0-9_-]"), "_").take(48)
                val file = File(dir, "pdf_${safeName}_${System.currentTimeMillis()}.pdf")
                FileOutputStream(file).use { it.write(bytes) }
                val pfd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
                val renderer = PdfRenderer(pfd)
                val count = renderer.pageCount
                if (count <= 0) {
                    renderer.close()
                    pfd.close()
                    file.delete()
                    mapOf("ok" to false, "error" to "PDF has 0 pages")
                } else {
                    openPdfs[docId] = OpenPdfDoc(file, pfd, renderer, count)
                    mapOf("ok" to true, "pageCount" to count)
                }
            } catch (t: Throwable) {
                mapOf("ok" to false, "error" to (t.message ?: t.javaClass.simpleName))
            }
        }
    }

    fun renderPdfPage(docId: String, page1Based: Int, maxWidth: Int = 1440): Map<String, Any> {
        synchronized(pdfLock) {
            val doc = openPdfs[docId]
                ?: return mapOf("ok" to false, "error" to "PDF document not opened: $docId")
            val idx = (page1Based - 1).coerceIn(0, doc.pageCount - 1)
            return try {
                doc.renderer.openPage(idx).use { page ->
                    val pw = max(1, page.width)
                    val ph = max(1, page.height)
                    val targetW = maxWidth.coerceIn(320, 1800)
                    val scale = (targetW.toFloat() / pw.toFloat()).coerceIn(1.0f, 2.5f)
                    val outW = max(1, (pw * scale).roundToInt())
                    val outH = max(1, (ph * scale).roundToInt())

                    val bmp = Bitmap.createBitmap(outW, outH, Bitmap.Config.ARGB_8888)
                    val canvas = Canvas(bmp)
                    canvas.drawColor(Color.WHITE)
                    page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)

                    val bos = ByteArrayOutputStream()
                    bmp.compress(Bitmap.CompressFormat.PNG, 100, bos)
                    bmp.recycle()
                    mapOf(
                        "ok" to true,
                        "pngBytes" to bos.toByteArray(),
                        "width" to outW,
                        "height" to outH,
                        "pageNum" to (idx + 1),
                        "pageCount" to doc.pageCount
                    )
                }
            } catch (t: Throwable) {
                mapOf("ok" to false, "error" to (t.message ?: t.javaClass.simpleName))
            }
        }
    }

    fun closePdf(docId: String) {
        synchronized(pdfLock) {
            closePdfLocked(docId)
        }
    }

    private fun closePdfLocked(docId: String) {
        val doc = openPdfs.remove(docId) ?: return
        try {
            doc.renderer.close()
        } catch (_: Throwable) {
        }
        try {
            doc.pfd.close()
        } catch (_: Throwable) {
        }
        try {
            doc.file.delete()
        } catch (_: Throwable) {
        }
    }

    // -------------------------------------------------------------------------
    // 2. Live Multi-Speaker VoIP Audio Decoder & Real-Time Mixer
    // -------------------------------------------------------------------------
    private class SpeakerAudioChannel(
        val accountId: String,
        val speakerKey: String,
        @Volatile var speakerName: String
    ) {
        val lock = Any()
        val ring = ShortArray(MAX_SPEAKER_BUFFER_SAMPLES + 4096)
        var readPos = 0
        var writePos = 0
        var buffered = 0
        @Volatile var lastRms = 0f
        @Volatile var lastRxMs = 0L
        @Volatile var codecName = ""

        val nellymoser = NellymoserDecoder()
        var mediaCodec: MediaCodec? = null
        var mediaCodecMime: String = ""
        var mediaCodecRate: Int = 0
        var mediaCodecChannels: Int = 1
        var aacConfigured: Boolean = false

        fun pushSamples(samples: ShortArray) {
            if (samples.isEmpty()) return
            synchronized(lock) {
                for (s in samples) {
                    if (buffered >= MAX_SPEAKER_BUFFER_SAMPLES) {
                        // Trim oldest half to keep live latency tight
                        val drop = MAX_SPEAKER_BUFFER_SAMPLES / 2
                        readPos = (readPos + drop) % ring.size
                        buffered -= drop
                    }
                    ring[writePos] = s
                    writePos = (writePos + 1) % ring.size
                    buffered++
                }
            }
        }

        fun popSamples(dst: FloatArray, count: Int): Int {
            synchronized(lock) {
                val n = min(count, buffered)
                for (i in 0 until n) {
                    dst[i] += ring[readPos].toFloat()
                    readPos = (readPos + 1) % ring.size
                }
                buffered -= n
                return n
            }
        }

        fun releaseCodecs() {
            synchronized(lock) {
                try {
                    mediaCodec?.stop()
                } catch (_: Throwable) {
                }
                try {
                    mediaCodec?.release()
                } catch (_: Throwable) {
                }
                mediaCodec = null
                mediaCodecMime = ""
                aacConfigured = false
            }
        }
    }

    private val audioChannels = ConcurrentHashMap<String, SpeakerAudioChannel>()
    @Volatile private var voiceMuted: Boolean = false
    @Volatile private var voiceVolume: Float = 1.0f
    @Volatile private var activeAccountId: String = ""
    @Volatile private var activeAccountOnly: Boolean = true

    private val mixerRunning = AtomicBoolean(false)
    private var mixerThread: Thread? = null
    private var voiceTrack: AudioTrack? = null
    private val voiceTrackLock = Any()
    private var lastAudioActiveMs = 0L
    private var lastActivityEmitMs = 0L
    private val lastEmittedSig = ConcurrentHashMap<String, String>()

    fun configureVoiceMixer(
        muted: Boolean? = null,
        volume: Double? = null,
        activeAccount: String? = null,
        onlyActiveAccount: Boolean? = null
    ) {
        if (muted != null) {
            voiceMuted = muted
            if (muted) stopVoiceTrack()
        }
        if (volume != null) {
            voiceVolume = volume.toFloat().coerceIn(0f, 1.5f)
        }
        if (activeAccount != null) {
            activeAccountId = activeAccount
        }
        if (onlyActiveAccount != null) {
            activeAccountOnly = onlyActiveAccount
        }
    }

    fun clearVoiceAccount(accountId: String) {
        val prefix = "$accountId|"
        val keys = audioChannels.keys.filter { it.startsWith(prefix) }
        for (k in keys) {
            audioChannels.remove(k)?.releaseCodecs()
        }
        lastEmittedSig.remove(accountId)
        onSpeakersActivity(accountId, emptyList())
        if (audioChannels.isEmpty()) {
            stopVoiceTrack()
        }
    }

    fun removeVoiceSpeaker(accountId: String, speakerKey: String) {
        val key = "$accountId|$speakerKey"
        audioChannels.remove(key)?.releaseCodecs()
    }

    /**
     * Feed one raw Adobe Connect FLV audio tag payload (first byte = soundFormat).
     * Returns codec name if decoded, or empty string.
     */
    fun feedAudioPacket(
        accountId: String,
        speakerKey: String,
        speakerName: String,
        payload: ByteArray
    ): String {
        if (payload.size < 2) return ""
        val mapKey = "$accountId|$speakerKey"
        val ch = audioChannels.computeIfAbsent(mapKey) {
            SpeakerAudioChannel(accountId, speakerKey, speakerName.ifBlank { "سخنران" })
        }
        if (speakerName.isNotBlank() && speakerName != "سخنران") {
            ch.speakerName = speakerName
        }

        val soundFormat = payload[0].toInt() and 0xFF
        val codecMask = soundFormat and 0xF0
        var channels = if ((soundFormat and 0x01) != 0) 2 else 1
        val bits = if ((soundFormat and 0x02) != 0) 16 else 8
        var rate = FLV_RATES[(soundFormat ushr 2) and 0x03]

        when (codecMask) {
            FLV_AUDIO_NELLYMOSER_16K -> { rate = 16000; channels = 1 }
            FLV_AUDIO_NELLYMOSER_8K -> { rate = 8000; channels = 1 }
            FLV_AUDIO_NELLYMOSER -> { channels = 1 }
            FLV_AUDIO_G711_ALAW, FLV_AUDIO_G711_ULAW -> { rate = 8000; channels = 1 }
        }

        val decoded24k: ShortArray = when (codecMask) {
            FLV_AUDIO_NELLYMOSER_16K, FLV_AUDIO_NELLYMOSER_8K, FLV_AUDIO_NELLYMOSER -> {
                ch.codecName = "nellymoser"
                val flt = synchronized(ch.lock) {
                    ch.nellymoser.decodePacket(payload, 1, payload.size - 1)
                }
                if (flt.isEmpty()) ShortArray(0) else resampleFloatTo24kS16(flt, rate)
            }
            FLV_AUDIO_G711_ALAW -> {
                ch.codecName = "alaw"
                val mono = ShortArray(payload.size - 1) { i -> decodeAlaw(payload[1 + i]) }
                resampleShortMonoTo24k(mono, rate)
            }
            FLV_AUDIO_G711_ULAW -> {
                ch.codecName = "ulaw"
                val mono = ShortArray(payload.size - 1) { i -> decodeUlaw(payload[1 + i]) }
                resampleShortMonoTo24k(mono, rate)
            }
            FLV_AUDIO_PCM_LE, FLV_AUDIO_PCM_BE -> {
                ch.codecName = "pcm"
                val mono = decodePcmToMono(payload, 1, bits, channels, codecMask == FLV_AUDIO_PCM_BE)
                resampleShortMonoTo24k(mono, rate)
            }
            FLV_AUDIO_MP3 -> {
                ch.codecName = "mp3"
                decodeWithMediaCodecAudio(ch, MediaFormat.MIMETYPE_AUDIO_MPEG, rate, channels, payload, 1, null)
            }
            FLV_AUDIO_AAC -> {
                ch.codecName = "aac"
                if (payload.size < 3) {
                    ShortArray(0)
                } else {
                    val pktType = payload[1].toInt() and 0xFF
                    if (pktType == 0) {
                        val asc = payload.copyOfRange(2, payload.size)
                        configureAacDecoder(ch, rate, channels, asc)
                        ShortArray(0)
                    } else if (pktType == 1) {
                        decodeWithMediaCodecAudio(ch, MediaFormat.MIMETYPE_AUDIO_AAC, rate, channels, payload, 2, null)
                    } else {
                        ShortArray(0)
                    }
                }
            }
            else -> ShortArray(0)
        }

        if (decoded24k.isEmpty()) return ""

        val rms = computeRms(decoded24k)
        ch.lastRms = max(rms, ch.lastRms * 0.5f)
        ch.lastRxMs = SystemClock.elapsedRealtime()

        val shouldPlay = !voiceMuted &&
            (!activeAccountOnly || activeAccountId.isEmpty() || activeAccountId == accountId)
        if (shouldPlay) {
            ch.pushSamples(decoded24k)
            ensureMixerThread()
        } else {
            ensureMixerThread()
        }
        return ch.codecName
    }

    private fun configureAacDecoder(ch: SpeakerAudioChannel, rate: Int, channels: Int, asc: ByteArray) {
        synchronized(ch.lock) {
            ch.releaseCodecs()
            try {
                val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
                val fmt = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, rate, channels)
                fmt.setByteBuffer("csd-0", ByteBuffer.wrap(asc))
                codec.configure(fmt, null, null, 0)
                codec.start()
                ch.mediaCodec = codec
                ch.mediaCodecMime = MediaFormat.MIMETYPE_AUDIO_AAC
                ch.mediaCodecRate = rate
                ch.mediaCodecChannels = channels
                ch.aacConfigured = true
            } catch (_: Throwable) {
                ch.mediaCodec = null
            }
        }
    }

    private fun decodeWithMediaCodecAudio(
        ch: SpeakerAudioChannel,
        mime: String,
        rate: Int,
        channels: Int,
        payload: ByteArray,
        offset: Int,
        csd0: ByteArray?
    ): ShortArray {
        val len = payload.size - offset
        if (len <= 0) return ShortArray(0)
        synchronized(ch.lock) {
            try {
                if (ch.mediaCodec == null || ch.mediaCodecMime != mime) {
                    if (mime == MediaFormat.MIMETYPE_AUDIO_AAC && !ch.aacConfigured && csd0 == null) {
                        return ShortArray(0)
                    }
                    ch.releaseCodecs()
                    val codec = MediaCodec.createDecoderByType(mime)
                    val fmt = MediaFormat.createAudioFormat(mime, rate, channels)
                    if (csd0 != null) fmt.setByteBuffer("csd-0", ByteBuffer.wrap(csd0))
                    codec.configure(fmt, null, null, 0)
                    codec.start()
                    ch.mediaCodec = codec
                    ch.mediaCodecMime = mime
                    ch.mediaCodecRate = rate
                    ch.mediaCodecChannels = channels
                }
                val codec = ch.mediaCodec ?: return ShortArray(0)
                val inIdx = codec.dequeueInputBuffer(4000)
                if (inIdx >= 0) {
                    val inBuf = codec.getInputBuffer(inIdx)
                    if (inBuf != null) {
                        inBuf.clear()
                        inBuf.put(payload, offset, len)
                        codec.queueInputBuffer(inIdx, 0, len, System.nanoTime() / 1000L, 0)
                    }
                }
                val info = MediaCodec.BufferInfo()
                val collected = ArrayList<ShortArray>()
                var outRate = ch.mediaCodecRate.coerceAtLeast(8000)
                var outCh = ch.mediaCodecChannels.coerceIn(1, 2)
                var guard = 0
                while (guard++ < 8) {
                    val outIdx = codec.dequeueOutputBuffer(info, 2500)
                    if (outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                        val ofmt = codec.outputFormat
                        if (ofmt.containsKey(MediaFormat.KEY_SAMPLE_RATE)) {
                            outRate = ofmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                            ch.mediaCodecRate = outRate
                        }
                        if (ofmt.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) {
                            outCh = ofmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                            ch.mediaCodecChannels = outCh
                        }
                    } else if (outIdx >= 0) {
                        val outBuf = codec.getOutputBuffer(outIdx)
                        if (outBuf != null && info.size > 0) {
                            outBuf.position(info.offset)
                            outBuf.limit(info.offset + info.size)
                            val nShorts = info.size / 2
                            val raw = ShortArray(nShorts)
                            outBuf.order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(raw)
                            val mono = if (outCh == 2) {
                                ShortArray(nShorts / 2) { i ->
                                    ((raw[i * 2].toInt() + raw[i * 2 + 1].toInt()) / 2).toShort()
                                }
                            } else {
                                raw
                            }
                            collected.add(resampleShortMonoTo24k(mono, outRate))
                        }
                        codec.releaseOutputBuffer(outIdx, false)
                    } else {
                        break
                    }
                }
                if (collected.isEmpty()) return ShortArray(0)
                val total = collected.sumOf { it.size }
                val merged = ShortArray(total)
                var pos = 0
                for (arr in collected) {
                    arr.copyInto(merged, pos)
                    pos += arr.size
                }
                return merged
            } catch (_: Throwable) {
                ch.releaseCodecs()
                return ShortArray(0)
            }
        }
    }

    private fun ensureMixerThread() {
        if (mixerRunning.compareAndSet(false, true)) {
            mixerThread = Thread({
                val mixBuf = FloatArray(MIX_FRAME_SAMPLES)
                val outPcm = ShortArray(MIX_FRAME_SAMPLES)
                while (mixerRunning.get()) {
                    val tickStart = SystemClock.elapsedRealtime()
                    mixBuf.fill(0f)
                    var anySamples = false
                    val now = tickStart

                    for ((key, ch) in audioChannels) {
                        val staleMs = now - ch.lastRxMs
                        if (staleMs > 6000 && ch.buffered == 0) {
                            audioChannels.remove(key)?.releaseCodecs()
                            continue
                        }
                        val allow = !voiceMuted &&
                            (!activeAccountOnly || activeAccountId.isEmpty() || activeAccountId == ch.accountId)
                        if (allow) {
                            val popped = ch.popSamples(mixBuf, MIX_FRAME_SAMPLES)
                            if (popped > 0) anySamples = true
                        }
                    }

                    if (anySamples && !voiceMuted) {
                        val vol = voiceVolume.coerceIn(0f, 1.5f)
                        var peak = 0f
                        for (i in 0 until MIX_FRAME_SAMPLES) {
                            val v = mixBuf[i] * vol
                            mixBuf[i] = v
                            val av = if (v < 0f) -v else v
                            if (av > peak) peak = av
                        }
                        val softClip = peak > 30000f
                        for (i in 0 until MIX_FRAME_SAMPLES) {
                            val s = if (softClip) {
                                (tanh((mixBuf[i] / 32768.0)) * 32000.0).toFloat()
                            } else {
                                mixBuf[i]
                            }
                            outPcm[i] = s.roundToInt().coerceIn(-32768, 32767).toShort()
                        }
                        writeMixedPcmToTrack(outPcm)
                        lastAudioActiveMs = now
                    } else if (voiceTrack != null && (now - lastAudioActiveMs) > 2800) {
                        stopVoiceTrack()
                    }

                    // Emit per-account live speaker activity (~4 Hz)
                    if (now - lastActivityEmitMs >= 240) {
                        lastActivityEmitMs = now
                        emitSpeakerActivity(now)
                    }

                    val elapsed = SystemClock.elapsedRealtime() - tickStart
                    val sleepMs = MIX_INTERVAL_MS - elapsed
                    if (sleepMs > 0) {
                        try {
                            Thread.sleep(sleepMs)
                        } catch (_: InterruptedException) {
                            break
                        }
                    }
                }
                stopVoiceTrack()
            }, "MKH-ClassVoiceMixer").apply {
                isDaemon = true
                start()
            }
        }
    }

    private fun emitSpeakerActivity(nowMs: Long) {
        val byAcc = HashMap<String, MutableList<Map<String, Any>>>()
        for (ch in audioChannels.values) {
            val speaking = (nowMs - ch.lastRxMs) < 700 && ch.lastRms > 0.025f
            val list = byAcc.getOrPut(ch.accountId) { ArrayList() }
            list.add(
                mapOf(
                    "key" to ch.speakerKey,
                    "name" to ch.speakerName,
                    "rms" to (if (speaking) ch.lastRms.toDouble() else 0.0),
                    "speaking" to speaking
                )
            )
        }
        val allAccs = HashSet<String>(byAcc.keys)
        allAccs.addAll(lastEmittedSig.keys)
        for (aid in allAccs) {
            val sp = byAcc[aid] ?: emptyList()
            val sig = sp.joinToString("|") { "${it["key"]}:${it["name"]}:${it["speaking"]}" }
            if (lastEmittedSig[aid] != sig) {
                if (sp.isEmpty()) {
                    lastEmittedSig.remove(aid)
                } else {
                    lastEmittedSig[aid] = sig
                }
                onSpeakersActivity(aid, sp)
            }
        }
    }

    private fun writeMixedPcmToTrack(pcm: ShortArray) {
        synchronized(voiceTrackLock) {
            if (voiceTrack == null) {
                val minBuf = AudioTrack.getMinBufferSize(
                    OUTPUT_SAMPLE_RATE,
                    AudioFormat.CHANNEL_OUT_MONO,
                    AudioFormat.ENCODING_PCM_16BIT
                )
                if (minBuf <= 0) return
                val bufBytes = max(minBuf * 3, 19200)
                val track = try {
                    AudioTrack.Builder()
                        .setAudioAttributes(
                            AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_MEDIA)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                .build()
                        )
                        .setAudioFormat(
                            AudioFormat.Builder()
                                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                                .setSampleRate(OUTPUT_SAMPLE_RATE)
                                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                                .build()
                        )
                        .setBufferSizeInBytes(bufBytes)
                        .setTransferMode(AudioTrack.MODE_STREAM)
                        .build()
                } catch (_: Throwable) {
                    null
                } ?: return
                track.play()
                voiceTrack = track
            }
            try {
                voiceTrack?.write(pcm, 0, pcm.size, AudioTrack.WRITE_NON_BLOCKING)
            } catch (_: Throwable) {
            }
        }
    }

    private fun stopVoiceTrack() {
        synchronized(voiceTrackLock) {
            val t = voiceTrack ?: return
            voiceTrack = null
            try {
                t.pause()
                t.flush()
                t.stop()
                t.release()
            } catch (_: Throwable) {
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. Live Screen Share Video Decoder (JPEG, Flash ScreenVideo v1/v2, H.264)
    // -------------------------------------------------------------------------
    private class VideoStreamState {
        val lock = Any()
        var lastEmitMs = 0L
        var svWidth = 0
        var svHeight = 0
        var svPixels: IntArray? = null
        var h264Codec: MediaCodec? = null
        var h264Configured = false
        var nalLenSize = 4

        fun release() {
            synchronized(lock) {
                try {
                    h264Codec?.stop()
                } catch (_: Throwable) {
                }
                try {
                    h264Codec?.release()
                } catch (_: Throwable) {
                }
                h264Codec = null
                h264Configured = false
                svPixels = null
            }
        }
    }

    private val videoStreams = ConcurrentHashMap<String, VideoStreamState>()

    fun closeVideoStream(streamKey: String) {
        videoStreams.remove(streamKey)?.release()
    }

    fun feedVideoPacket(streamKey: String, payload: ByteArray, maxWidth: Int = 1440): Map<String, Any> {
        if (payload.size < 2) return mapOf("ok" to false)
        val st = videoStreams.computeIfAbsent(streamKey) { VideoStreamState() }
        val fmt = payload[0].toInt() and 0xFF
        val codecId = fmt and 0x0F
        val now = SystemClock.elapsedRealtime()

        synchronized(st.lock) {
            when (codecId) {
                FLV_VIDEO_JPEG -> {
                    if (now - st.lastEmitMs < 240) return mapOf("ok" to false)
                    st.lastEmitMs = now
                    val jpg = payload.copyOfRange(1, payload.size)
                    return mapOf("ok" to true, "jpegBytes" to jpg, "width" to 0, "height" to 0, "codec" to "jpeg")
                }
                FLV_VIDEO_SCREEN_V1, FLV_VIDEO_SCREEN_V2 -> {
                    val bmp = decodeScreenVideo(st, payload, codecId == FLV_VIDEO_SCREEN_V2) ?: return mapOf("ok" to false)
                    if (now - st.lastEmitMs < 240 && st.lastEmitMs != 0L) {
                        bmp.recycle()
                        return mapOf("ok" to false)
                    }
                    st.lastEmitMs = now
                    val res = encodeBitmapJpeg(bmp, maxWidth, 84)
                    bmp.recycle()
                    return mapOf(
                        "ok" to true,
                        "jpegBytes" to res.first,
                        "width" to res.second,
                        "height" to res.third,
                        "codec" to (if (codecId == FLV_VIDEO_SCREEN_V2) "flashsv2" else "flashsv")
                    )
                }
                FLV_VIDEO_H264 -> {
                    if (payload.size < 5) return mapOf("ok" to false)
                    val avcType = payload[1].toInt() and 0xFF
                    if (avcType == 0) {
                        configureH264(st, payload.copyOfRange(5, payload.size))
                        return mapOf("ok" to false)
                    }
                    if (avcType != 1 || !st.h264Configured) return mapOf("ok" to false)
                    val jpgRes = decodeH264Frame(st, payload, 5, maxWidth, now) ?: return mapOf("ok" to false)
                    return jpgRes
                }
                else -> return mapOf("ok" to false)
            }
        }
    }

    private fun decodeScreenVideo(st: VideoStreamState, payload: ByteArray, isV2: Boolean): Bitmap? {
        if (payload.size < 5) return null
        val b0 = payload[1].toInt() and 0xFF
        val b1 = payload[2].toInt() and 0xFF
        val b2 = payload[3].toInt() and 0xFF
        val b3 = payload[4].toInt() and 0xFF
        val blockW = (((b0 ushr 4) and 0x0F) + 1) * 16
        val imgW = ((b0 and 0x0F) shl 8) or b1
        val blockH = (((b2 ushr 4) and 0x0F) + 1) * 16
        val imgH = ((b2 and 0x0F) shl 8) or b3
        if (imgW <= 0 || imgH <= 0 || imgW > 4096 || imgH > 4096) return null

        if (st.svPixels == null || st.svWidth != imgW || st.svHeight != imgH) {
            st.svWidth = imgW
            st.svHeight = imgH
            st.svPixels = IntArray(imgW * imgH) { Color.BLACK }
        }
        val pixels = st.svPixels ?: return null
        var pos = 5
        if (isV2) {
            if (pos >= payload.size) return null
            pos += 1 // ScreenVideo2 flags byte
        }

        val cols = (imgW + blockW - 1) / blockW
        val rows = (imgH + blockH - 1) / blockH
        val rawBuf = ByteArray(blockW * blockH * 3 + 64)
        var anyTile = false

        for (row in 0 until rows) {
            for (col in 0 until cols) {
                if (pos + 2 > payload.size) break
                val dataSize = ((payload[pos].toInt() and 0xFF) shl 8) or (payload[pos + 1].toInt() and 0xFF)
                pos += 2
                if (dataSize == 0) continue
                if (pos + dataSize > payload.size) break
                var tileOff = pos
                var tileLen = dataSize
                pos += dataSize
                if (isV2) {
                    if (tileLen < 1) continue
                    val flags = payload[tileOff].toInt() and 0xFF
                    tileOff += 1
                    tileLen -= 1
                    // Only standard zlib 24-bit BGR blocks (flags == 0) decoded directly
                    if ((flags and 0x07) != 0) continue
                }
                val inflater = Inflater()
                try {
                    inflater.setInput(payload, tileOff, tileLen)
                    val n = inflater.inflate(rawBuf)
                    val tw = min(blockW, imgW - col * blockW)
                    val th = min(blockH, imgH - row * blockH)
                    if (n >= tw * th * 3) {
                        anyTile = true
                        // ScreenVideo stores tiles bottom-to-top in BGR order
                        val baseY = imgH - 1 - row * blockH
                        val baseX = col * blockW
                        var src = 0
                        for (ty in 0 until th) {
                            val py = baseY - ty
                            if (py < 0 || py >= imgH) {
                                src += tw * 3
                                continue
                            }
                            val rowStart = py * imgW + baseX
                            for (tx in 0 until tw) {
                                val bb = rawBuf[src].toInt() and 0xFF
                                val gg = rawBuf[src + 1].toInt() and 0xFF
                                val rr = rawBuf[src + 2].toInt() and 0xFF
                                src += 3
                                pixels[rowStart + tx] = (0xFF shl 24) or (rr shl 16) or (gg shl 8) or bb
                            }
                        }
                    }
                } catch (_: Throwable) {
                } finally {
                    inflater.end()
                }
            }
        }
        if (!anyTile) return null
        val bmp = Bitmap.createBitmap(imgW, imgH, Bitmap.Config.ARGB_8888)
        bmp.setPixels(pixels, 0, imgW, 0, 0, imgW, imgH)
        return bmp
    }

    private fun configureH264(st: VideoStreamState, avcc: ByteArray) {
        if (avcc.size < 7) return
        st.release()
        try {
            st.nalLenSize = (avcc[4].toInt() and 0x03) + 1
            var pos = 5
            val numSps = avcc[pos++].toInt() and 0x1F
            val spsOut = ByteArrayOutputStream()
            for (i in 0 until numSps) {
                if (pos + 2 > avcc.size) break
                val l = ((avcc[pos].toInt() and 0xFF) shl 8) or (avcc[pos + 1].toInt() and 0xFF)
                pos += 2
                if (pos + l > avcc.size) break
                spsOut.write(byteArrayOf(0, 0, 0, 1))
                spsOut.write(avcc, pos, l)
                pos += l
            }
            val ppsOut = ByteArrayOutputStream()
            if (pos < avcc.size) {
                val numPps = avcc[pos++].toInt() and 0xFF
                for (i in 0 until numPps) {
                    if (pos + 2 > avcc.size) break
                    val l = ((avcc[pos].toInt() and 0xFF) shl 8) or (avcc[pos + 1].toInt() and 0xFF)
                    pos += 2
                    if (pos + l > avcc.size) break
                    ppsOut.write(byteArrayOf(0, 0, 0, 1))
                    ppsOut.write(avcc, pos, l)
                    pos += l
                }
            }
            val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
            val fmt = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, 1280, 720)
            if (spsOut.size() > 0) fmt.setByteBuffer("csd-0", ByteBuffer.wrap(spsOut.toByteArray()))
            if (ppsOut.size() > 0) fmt.setByteBuffer("csd-1", ByteBuffer.wrap(ppsOut.toByteArray()))
            codec.configure(fmt, null, null, 0)
            codec.start()
            st.h264Codec = codec
            st.h264Configured = true
        } catch (_: Throwable) {
            st.release()
        }
    }

    private fun decodeH264Frame(
        st: VideoStreamState,
        payload: ByteArray,
        offset: Int,
        maxWidth: Int,
        nowMs: Long
    ): Map<String, Any>? {
        val codec = st.h264Codec ?: return null
        try {
            // Convert AVCC NALs to Annex-B
            val annexB = ByteArrayOutputStream()
            var pos = offset
            val nLen = st.nalLenSize
            while (pos + nLen <= payload.size) {
                var sz = 0
                for (b in 0 until nLen) {
                    sz = (sz shl 8) or (payload[pos + b].toInt() and 0xFF)
                }
                pos += nLen
                if (sz <= 0 || pos + sz > payload.size) break
                annexB.write(byteArrayOf(0, 0, 0, 1))
                annexB.write(payload, pos, sz)
                pos += sz
            }
            val pkt = annexB.toByteArray()
            if (pkt.isEmpty()) return null

            val inIdx = codec.dequeueInputBuffer(4000)
            if (inIdx >= 0) {
                val inBuf = codec.getInputBuffer(inIdx)
                if (inBuf != null) {
                    inBuf.clear()
                    inBuf.put(pkt)
                    codec.queueInputBuffer(inIdx, 0, pkt.size, System.nanoTime() / 1000L, 0)
                }
            }

            val info = MediaCodec.BufferInfo()
            var result: Map<String, Any>? = null
            var guard = 0
            while (guard++ < 6) {
                val outIdx = codec.dequeueOutputBuffer(info, 3000)
                if (outIdx >= 0) {
                    val shouldEmit = (nowMs - st.lastEmitMs >= 250) || st.lastEmitMs == 0L
                    if (shouldEmit) {
                        val img = codec.getOutputImage(outIdx)
                        if (img != null) {
                            val nv21 = yuv420ToNv21(img)
                            val w = img.width
                            val h = img.height
                            img.close()
                            if (nv21 != null && w > 0 && h > 0) {
                                val yuv = YuvImage(nv21, ImageFormat.NV21, w, h, null)
                                val bos = ByteArrayOutputStream()
                                yuv.compressToJpeg(Rect(0, 0, w, h), 82, bos)
                                st.lastEmitMs = nowMs
                                result = mapOf(
                                    "ok" to true,
                                    "jpegBytes" to bos.toByteArray(),
                                    "width" to w,
                                    "height" to h,
                                    "codec" to "h264"
                                )
                            }
                        }
                    }
                    codec.releaseOutputBuffer(outIdx, false)
                } else {
                    break
                }
            }
            return result
        } catch (_: Throwable) {
            return null
        }
    }

    private fun yuv420ToNv21(image: android.media.Image): ByteArray? {
        val planes = image.planes
        if (planes.size < 3) return null
        val w = image.width
        val h = image.height
        val nv21 = ByteArray(w * h * 3 / 2)
        val yBuf = planes[0].buffer
        val uBuf = planes[1].buffer
        val vBuf = planes[2].buffer
        val yRowStride = planes[0].rowStride
        val yPixStride = planes[0].pixelStride
        var dst = 0
        for (row in 0 until h) {
            val rowOff = row * yRowStride
            for (col in 0 until w) {
                nv21[dst++] = yBuf.get(rowOff + col * yPixStride)
            }
        }
        val uvRowStride = planes[1].rowStride
        val uvPixStride = planes[1].pixelStride
        val vRowStride = planes[2].rowStride
        val vPixStride = planes[2].pixelStride
        val ch = h / 2
        val cw = w / 2
        for (row in 0 until ch) {
            val uRow = row * uvRowStride
            val vRow = row * vRowStride
            for (col in 0 until cw) {
                nv21[dst++] = vBuf.get(vRow + col * vPixStride)
                nv21[dst++] = uBuf.get(uRow + col * uvPixStride)
            }
        }
        return nv21
    }

    private fun encodeBitmapJpeg(bmp: Bitmap, maxWidth: Int, quality: Int): Triple<ByteArray, Int, Int> {
        var outBmp = bmp
        var w = bmp.width
        var h = bmp.height
        if (w > maxWidth && maxWidth > 0) {
            val nh = max(1, (h * (maxWidth.toFloat() / w.toFloat())).roundToInt())
            outBmp = Bitmap.createScaledBitmap(bmp, maxWidth, nh, true)
            w = outBmp.width
            h = outBmp.height
        }
        val bos = ByteArrayOutputStream()
        outBmp.compress(Bitmap.CompressFormat.JPEG, quality, bos)
        if (outBmp !== bmp) outBmp.recycle()
        return Triple(bos.toByteArray(), w, h)
    }

    // -------------------------------------------------------------------------
    // 4. Gallery Save & Share Sheet for Shared Class Images
    // -------------------------------------------------------------------------
    fun saveImageToGallery(bytes: ByteArray, fileName: String, mimeType: String): Map<String, Any> {
        if (bytes.isEmpty()) return mapOf("ok" to false, "error" to "تصویر خالی است")
        val cleanName = fileName.replace(Regex("[<>:\"/\\\\|?*\\r\\n\\t]+"), "_").ifBlank { "slide_${System.currentTimeMillis()}.png" }
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Images.Media.DISPLAY_NAME, cleanName)
                    put(MediaStore.Images.Media.MIME_TYPE, mimeType)
                    put(MediaStore.Images.Media.RELATIVE_PATH, "${Environment.DIRECTORY_PICTURES}/MaKeHazerim")
                    put(MediaStore.Images.Media.IS_PENDING, 1)
                }
                val resolver = context.contentResolver
                val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
                    ?: return mapOf("ok" to false, "error" to "ایجاد فایل در گالری ناموفق بود")
                resolver.openOutputStream(uri)?.use { it.write(bytes) }
                values.clear()
                values.put(MediaStore.Images.Media.IS_PENDING, 0)
                resolver.update(uri, values, null, null)
                mapOf("ok" to true, "path" to "Pictures/MaKeHazerim/$cleanName")
            } else {
                val dir = File(context.getExternalFilesDir(Environment.DIRECTORY_PICTURES), "MaKeHazerim").apply { mkdirs() }
                val out = File(dir, cleanName)
                FileOutputStream(out).use { it.write(bytes) }
                mapOf("ok" to true, "path" to out.absolutePath)
            }
        } catch (t: Throwable) {
            mapOf("ok" to false, "error" to (t.message ?: t.javaClass.simpleName))
        }
    }

    fun shareImageFile(bytes: ByteArray, fileName: String, mimeType: String): Boolean {
        if (bytes.isEmpty()) return false
        return try {
            val dir = File(context.cacheDir, "exports").apply { mkdirs() }
            val safe = fileName.replace(Regex("[<>:\"/\\\\|?*\\r\\n\\t]+"), "_").ifBlank { "class_image.png" }
            val f = File(dir, safe)
            FileOutputStream(f).use { it.write(bytes) }
            val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", f)
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = mimeType
                putExtra(Intent.EXTRA_STREAM, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            val chooser = Intent.createChooser(intent, "اشتراک‌گذاری تصویر کلاس").apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(chooser)
            true
        } catch (_: Throwable) {
            false
        }
    }

    // -------------------------------------------------------------------------
    // Audio Resampling & G.711 / PCM Helpers
    // -------------------------------------------------------------------------
    private fun resampleFloatTo24kS16(src: FloatArray, srcRate: Int): ShortArray {
        if (src.isEmpty() || srcRate <= 0) return ShortArray(0)
        if (srcRate == OUTPUT_SAMPLE_RATE) {
            return ShortArray(src.size) { i -> (src[i] * 32767f).roundToInt().coerceIn(-32768, 32767).toShort() }
        }
        val ratio = srcRate.toDouble() / OUTPUT_SAMPLE_RATE.toDouble()
        val outLen = max(1, (src.size / ratio).roundToInt())
        val out = ShortArray(outLen)
        val lastIdx = src.size - 1
        for (i in 0 until outLen) {
            val pos = i * ratio
            val i0 = pos.toInt().coerceIn(0, lastIdx)
            val i1 = min(i0 + 1, lastIdx)
            val frac = (pos - i0).toFloat()
            val v = src[i0] + (src[i1] - src[i0]) * frac
            out[i] = (v * 32767f).roundToInt().coerceIn(-32768, 32767).toShort()
        }
        return out
    }

    private fun resampleShortMonoTo24k(src: ShortArray, srcRate: Int): ShortArray {
        if (src.isEmpty() || srcRate <= 0) return ShortArray(0)
        if (srcRate == OUTPUT_SAMPLE_RATE) return src
        val ratio = srcRate.toDouble() / OUTPUT_SAMPLE_RATE.toDouble()
        val outLen = max(1, (src.size / ratio).roundToInt())
        val out = ShortArray(outLen)
        val lastIdx = src.size - 1
        for (i in 0 until outLen) {
            val pos = i * ratio
            val i0 = pos.toInt().coerceIn(0, lastIdx)
            val i1 = min(i0 + 1, lastIdx)
            val frac = (pos - i0).toFloat()
            val v = src[i0] + (src[i1] - src[i0]) * frac
            out[i] = v.roundToInt().coerceIn(-32768, 32767).toShort()
        }
        return out
    }

    private fun decodePcmToMono(data: ByteArray, offset: Int, bits: Int, channels: Int, bigEndian: Boolean): ShortArray {
        val rem = data.size - offset
        if (rem <= 0) return ShortArray(0)
        val bytesPerFrame = (bits / 8) * channels
        val frames = rem / max(1, bytesPerFrame)
        val out = ShortArray(frames)
        var pos = offset
        for (i in 0 until frames) {
            var acc = 0
            for (c in 0 until channels) {
                val sample = if (bits == 16 && pos + 1 < data.size) {
                    val b0 = data[pos].toInt() and 0xFF
                    val b1 = data[pos + 1].toInt() and 0xFF
                    pos += 2
                    (if (bigEndian) ((b0 shl 8) or b1) else ((b1 shl 8) or b0)).toShort().toInt()
                } else {
                    val u = data[pos++].toInt() and 0xFF
                    (u - 128) shl 8
                }
                acc += sample
            }
            out[i] = (acc / max(1, channels)).coerceIn(-32768, 32767).toShort()
        }
        return out
    }

    private fun decodeAlaw(aByte: Byte): Short {
        var v = (aByte.toInt() and 0xFF) xor 0x55
        var t = (v and 0x0F) shl 4
        val seg = (v and 0x70) ushr 4
        t = when (seg) {
            0 -> t + 8
            1 -> t + 0x108
            else -> (t + 0x108) shl (seg - 1)
        }
        return (if ((v and 0x80) != 0) t else -t).toShort()
    }

    private fun decodeUlaw(uByte: Byte): Short {
        val v = (uByte.toInt() and 0xFF).inv() and 0xFF
        var t = ((v and 0x0F) shl 3) + 0x84
        t = t shl ((v and 0x70) ushr 4)
        val out = if ((v and 0x80) != 0) 0x84 - t else t - 0x84
        return out.coerceIn(-32768, 32767).toShort()
    }

    private fun computeRms(pcm: ShortArray): Float {
        if (pcm.isEmpty()) return 0f
        var sumSq = 0.0
        for (s in pcm) {
            val f = s.toDouble()
            sumSq += f * f
        }
        val rms = sqrt(sumSq / pcm.size) / 32768.0
        return (rms * 3.5).toFloat().coerceIn(0f, 1f)
    }

    fun dispose() {
        mixerRunning.set(false)
        mixerThread?.interrupt()
        mixerThread = null
        stopVoiceTrack()
        for (ch in audioChannels.values) {
            ch.releaseCodecs()
        }
        audioChannels.clear()
        for (st in videoStreams.values) {
            st.release()
        }
        videoStreams.clear()
        synchronized(pdfLock) {
            for (id in openPdfs.keys.toList()) {
                closePdfLocked(id)
            }
        }
    }
}
