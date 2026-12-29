package ir.makehazerim.app

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Handler
import android.os.Looper
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Pure-Kotlin Nellymoser Asao audio encoder (22050 Hz Mono -> 64 bytes per 256 samples)
 * producing native Adobe Connect HTML5 FLV audio tag payloads (0x6A + 64B blocks).
 *
 * Verified against FFmpeg/PyAV libavcodec nellymoser decoder (r = 0.999688).
 */
class NellymoserEncoder {
    companion object {
        const val TARGET_SAMPLE_RATE = 22050
        const val FLV_SOUND_FORMAT_NELLY_22K: Byte = 0x6A.toByte()
        const val NELLY_SAMPLES = 256
        const val NELLY_BLOCK_LEN = 64

        private const val NELLY_BANDS = 23
        private const val NELLY_BUF_LEN = 128
        private const val NELLY_FILL_LEN = 124
        private const val NELLY_HEADER_BITS = 116
        private const val NELLY_DETAIL_BITS = 198
        private const val NELLY_BIT_CAP = 6
        private const val NELLY_BASE_OFF = 4228
        private const val NELLY_BASE_SHIFT = 19
        private const val INV_LN2 = 1.4426950408889634

        private val BAND_SIZES = intArrayOf(
            2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 3, 4, 4, 5, 6, 6, 7, 8, 9, 10, 12, 14, 15
        )

        private val INIT_TABLE = intArrayOf(
            3134, 5342, 6870, 7792, 8569, 9185, 9744, 10191, 10631, 11061, 11434, 11770,
            12116, 12513, 12925, 13300, 13674, 14027, 14352, 14716, 15117, 15477, 15824,
            16157, 16513, 16804, 17090, 17401, 17679, 17948, 18238, 18520, 18764, 19078,
            19381, 19640, 19921, 20205, 20500, 20813, 21162, 21465, 21794, 22137, 22453,
            22756, 23067, 23350, 23636, 23926, 24227, 24521, 24819, 25107, 25414, 25730,
            26120, 26497, 26895, 27344, 27877, 28463, 29426, 31355
        )

        private val DELTA_TABLE = intArrayOf(
            -11725, -9420, -7910, -6801, -5948, -5233, -4599, -4039, -3507, -3030, -2596,
            -2170, -1774, -1383, -1016, -660, -329, -1, 337, 696, 1085, 1512, 1962, 2433,
            2968, 3569, 4314, 5279, 6622, 8154, 10076, 12975
        )

        private val DEQUANT_TABLE = floatArrayOf(
            0.0000000000f,
            -0.8472560048f, 0.7224709988f,
            -1.5247479677f, -0.4531480074f, 0.3753609955f, 1.4717899561f,
            -1.9822579622f, -1.1929379702f, -0.5829370022f, -0.0693780035f,
            0.3909569979f, 0.9069200158f, 1.4862740040f, 2.2215409279f,
            -2.3887870312f, -1.8067539930f, -1.4105420113f, -1.0773609877f,
            -0.7995010018f, -0.5558109879f, -0.3334020078f, -0.1324490011f,
            0.0568020009f, 0.2548770010f, 0.4773550034f, 0.7386850119f,
            1.0443060398f, 1.3954459429f, 1.8098750114f, 2.3918759823f,
            -2.3893830776f, -1.9884680510f, -1.7514040470f, -1.5643119812f,
            -1.3922129869f, -1.2164649963f, -1.0469499826f, -0.8905100226f,
            -0.7645580173f, -0.6454579830f, -0.5259280205f, -0.4059549868f,
            -0.3029719889f, -0.2096900046f, -0.1239869967f, -0.0479229987f,
            0.0257730000f, 0.1001340002f, 0.1737180054f, 0.2585540116f,
            0.3522900045f, 0.4569880068f, 0.5767750144f, 0.7003160119f,
            0.8425520062f, 1.0093879700f, 1.1821349859f, 1.3534560204f,
            1.5320819616f, 1.7332619429f, 1.9722349644f, 2.3978140354f,
            -2.5756309032f, -2.0573320389f, -1.8984919786f, -1.7727810144f,
            -1.6662600040f, -1.5742180347f, -1.4993319511f, -1.4316639900f,
            -1.3652280569f, -1.3000990152f, -1.2280930281f, -1.1588579416f,
            -1.0921250582f, -1.0135740042f, -0.9202849865f, -0.8287050128f,
            -0.7374889851f, -0.6447759867f, -0.5590940118f, -0.4857139885f,
            -0.4110319912f, -0.3459700048f, -0.2851159871f, -0.2341620028f,
            -0.1870580018f, -0.1442500055f, -0.1107169986f, -0.0739680007f,
            -0.0365610011f, -0.0073290002f, 0.0203610007f, 0.0479039997f,
            0.0751969963f, 0.0980999991f, 0.1220389977f, 0.1458999962f,
            0.1694349945f, 0.1970459968f, 0.2252430022f, 0.2556869984f,
            0.2870100141f, 0.3197099864f, 0.3525829911f, 0.3889069855f,
            0.4334920049f, 0.4769459963f, 0.5204820037f, 0.5644530058f,
            0.6122040153f, 0.6685929894f, 0.7341650128f, 0.8032159805f,
            0.8784040213f, 0.9566209912f, 1.0397069454f, 1.1293770075f,
            1.2211159468f, 1.3080279827f, 1.4024800062f, 1.5056819916f,
            1.6227730513f, 1.7724959850f, 1.9430880547f, 2.2903931141f
        )

        private val SINE_256: FloatArray = FloatArray(NELLY_SAMPLES) { i ->
            val idx = if (i < 128) i else (255 - i)
            sin((idx + 0.5) * PI / 256.0).toFloat()
        }

        // Precomputed 124 x 256 forward MDCT matrix scaled by -4096.0f (includes sine window!)
        private val MDCT_WIN_COS: Array<FloatArray> = Array(NELLY_FILL_LEN) { k ->
            FloatArray(NELLY_SAMPLES) { n ->
                (-4096.0 * SINE_256[n] * cos(PI / 128.0 * (n + 64.5) * (k + 0.5))).toFloat()
            }
        }
    }

    private val prevHalf = FloatArray(NELLY_BUF_LEN)
    private val winBuf = FloatArray(NELLY_SAMPLES)
    private val mdct0 = FloatArray(NELLY_FILL_LEN)
    private val mdct1 = FloatArray(NELLY_FILL_LEN)
    private val exps = IntArray(NELLY_BANDS)
    private val bandV = IntArray(NELLY_BANDS)
    private val inBuf = FloatArray(NELLY_FILL_LEN)
    private val invPows = FloatArray(NELLY_FILL_LEN)
    private val bits = IntArray(NELLY_FILL_LEN)
    private val sbuf = ShortArray(NELLY_FILL_LEN)

    fun reset() {
        prevHalf.fill(0f)
    }

    /**
     * Encode 256 mono Float samples in [-1.0, 1.0] (22050 Hz) into 64 bytes at [dstOffset].
     */
    fun encodeBlock(samples256: FloatArray, srcOffset: Int, dst: ByteArray, dstOffset: Int) {
        // Subframe 0: [prevHalf (128) | samples[0..127]]
        System.arraycopy(prevHalf, 0, winBuf, 0, NELLY_BUF_LEN)
        System.arraycopy(samples256, srcOffset, winBuf, NELLY_BUF_LEN, NELLY_BUF_LEN)
        computeMdct(winBuf, mdct0)

        // Subframe 1: samples[0..255]
        System.arraycopy(samples256, srcOffset, winBuf, 0, NELLY_SAMPLES)
        computeMdct(winBuf, mdct1)

        // Save trailing 128 samples for next block's overlap
        System.arraycopy(samples256, srcOffset + NELLY_BUF_LEN, prevHalf, 0, NELLY_BUF_LEN)

        // Band power exponents
        var idx = 0
        for (bi in 0 until NELLY_BANDS) {
            val bsz = BAND_SIZES[bi]
            var pwr = 0.0
            for (j in 0 until bsz) {
                val c0 = mdct0[idx + j].toDouble()
                val c1 = mdct1[idx + j].toDouble()
                pwr += c0 * c0 + c1 * c1
            }
            pwr /= (2.0 * bsz)
            val safePwr = if (pwr > 1.0) pwr else 1.0
            exps[bi] = (1024.0 * ln(safePwr) * INV_LN2).roundToInt()
            idx += bsz
        }

        // Clear output 64 bytes
        for (i in 0 until NELLY_BLOCK_LEN) dst[dstOffset + i] = 0

        // Quantize band 0 (6 bits) & bands 1..22 (5 bits each)
        var bp = 0
        val b0 = nearestIndex(INIT_TABLE, exps[0])
        bp = writeBitsLe(dst, dstOffset, bp, b0, 6)
        var curV = INIT_TABLE[b0]
        bandV[0] = curV
        for (bi in 1 until NELLY_BANDS) {
            val di = nearestIndex(DELTA_TABLE, exps[bi] - curV)
            bp = writeBitsLe(dst, dstOffset, bp, di, 5)
            curV += DELTA_TABLE[di]
            bandV[bi] = curV
        }

        // Build per-bin exponent & inverse scale tables
        idx = 0
        for (bi in 0 until NELLY_BANDS) {
            val v = bandV[bi]
            val invPv = (1.0 / 2.0.pow(v / 2048.0)).toFloat()
            val bsz = BAND_SIZES[bi]
            for (j in 0 until bsz) {
                inBuf[idx] = v.toFloat()
                invPows[idx] = invPv
                idx++
            }
        }

        computeSampleBits(inBuf, bits)

        // Quantize spectral bins for both subframes
        for (sub in 0 until 2) {
            val spec = if (sub == 0) mdct0 else mdct1
            var sbp = NELLY_HEADER_BITS + sub * NELLY_DETAIL_BITS
            for (j in 0 until NELLY_FILL_LEN) {
                val b = bits[j]
                if (b <= 0) continue
                val target = spec[j] * invPows[j]
                val base = (1 shl b) - 1
                val cnt = 1 shl b
                var bestQ = 0
                var bestErr = abs(DEQUANT_TABLE[base] - target)
                for (q in 1 until cnt) {
                    val err = abs(DEQUANT_TABLE[base + q] - target)
                    if (err < bestErr) {
                        bestErr = err
                        bestQ = q
                    }
                }
                sbp = writeBitsLe(dst, dstOffset, sbp, bestQ, b)
            }
        }
    }

    private fun computeMdct(x: FloatArray, out: FloatArray) {
        for (k in 0 until NELLY_FILL_LEN) {
            val row = MDCT_WIN_COS[k]
            var acc = 0f
            for (n in 0 until NELLY_SAMPLES) {
                acc += row[n] * x[n]
            }
            out[k] = acc
        }
    }

    private fun nearestIndex(table: IntArray, value: Int): Int {
        var lo = 0
        var hi = table.size - 1
        if (value <= table[0]) return 0
        if (value >= table[hi]) return hi
        while (lo <= hi) {
            val mid = (lo + hi) ushr 1
            val mv = table[mid]
            if (mv == value) return mid
            if (mv < value) lo = mid + 1 else hi = mid - 1
        }
        return if (abs(table[lo] - value) < abs(table[hi] - value)) lo else hi
    }

    private fun writeBitsLe(dst: ByteArray, baseOffset: Int, bitPos: Int, value: Int, nBits: Int): Int {
        for (i in 0 until nBits) {
            if (((value ushr i) and 1) != 0) {
                val bp = bitPos + i
                val byteIdx = baseOffset + (bp ushr 3)
                dst[byteIdx] = (dst[byteIdx].toInt() or (1 shl (bp and 7))).toByte()
            }
        }
        return bitPos + nBits
    }

    private fun signedShift(i: Int, shift: Int): Int = if (shift > 0) i shl shift else i shr (-shift)
    private fun avLog2(v: Int): Int = if (v <= 0) 0 else 31 - Integer.numberOfLeadingZeros(v)

    private fun sumBits(shift: Int, off: Int): Int {
        var ret = 0
        for (i in 0 until NELLY_FILL_LEN) {
            var b = sbuf[i].toInt() - off
            b = ((b shr (shift - 1)) + 1) shr 1
            ret += b.coerceIn(0, NELLY_BIT_CAP)
        }
        return ret
    }

    private fun computeSampleBits(inBuf: FloatArray, outBits: IntArray) {
        var maxVal = 0
        for (i in 0 until NELLY_FILL_LEN) {
            val iv = inBuf[i].toInt()
            if (iv > maxVal) maxVal = iv
        }
        var shift = -16 + if (maxVal == 0) 31 else (30 - avLog2(abs(maxVal)))
        var sum = 0
        for (i in 0 until NELLY_FILL_LEN) {
            var sv = signedShift(inBuf[i].toInt(), shift).toShort().toInt()
            sv = (3 * sv) shr 2
            sbuf[i] = sv.toShort()
            sum += sv
        }
        shift += 11
        val shiftSaved = shift
        sum -= NELLY_DETAIL_BITS shl shift
        if (sum == 0) {
            shift += 31
        } else {
            val l = 30 - avLog2(abs(sum))
            sum = sum shl l
            shift += l
        }
        var smallOff = (NELLY_BASE_OFF * (sum shr 16)) shr 15
        shift = shiftSaved - (NELLY_BASE_SHIFT + shift - 31)
        smallOff = signedShift(smallOff, shift)
        var bitsum = sumBits(shiftSaved, smallOff)

        if (bitsum != NELLY_DETAIL_BITS) {
            var off = bitsum - NELLY_DETAIL_BITS
            var sh = 0
            while (abs(off) <= 16383) {
                off *= 2
                sh++
            }
            off = (off * NELLY_BASE_OFF) shr 15
            off = signedShift(off, shiftSaved - (NELLY_BASE_SHIFT + sh - 15))
            var lastOff = smallOff
            var lastBitsum = bitsum
            var j = 1
            while (j < 20) {
                lastOff = smallOff
                smallOff += off
                lastBitsum = bitsum
                bitsum = sumBits(shiftSaved, smallOff)
                if ((bitsum - NELLY_DETAIL_BITS) * (lastBitsum - NELLY_DETAIL_BITS) <= 0) break
                j++
            }
            var bigOff: Int
            var bigBitsum: Int
            var smallBitsum: Int
            if (bitsum > NELLY_DETAIL_BITS) {
                bigOff = smallOff
                smallOff = lastOff
                bigBitsum = bitsum
                smallBitsum = lastBitsum
            } else {
                bigOff = lastOff
                bigBitsum = lastBitsum
                smallBitsum = bitsum
            }
            while (bitsum != NELLY_DETAIL_BITS && j <= 19) {
                off = (bigOff + smallOff) shr 1
                bitsum = sumBits(shiftSaved, off)
                if (bitsum > NELLY_DETAIL_BITS) {
                    bigOff = off
                    bigBitsum = bitsum
                } else {
                    smallOff = off
                    smallBitsum = bitsum
                }
                j++
            }
            if (abs(bigBitsum - NELLY_DETAIL_BITS) >= abs(smallBitsum - NELLY_DETAIL_BITS)) {
                bitsum = smallBitsum
            } else {
                smallOff = bigOff
                bitsum = bigBitsum
            }
        }

        for (i in 0 until NELLY_FILL_LEN) {
            var tmp = sbuf[i].toInt() - smallOff
            tmp = ((tmp shr (shiftSaved - 1)) + 1) shr 1
            outBits[i] = tmp.coerceIn(0, NELLY_BIT_CAP)
        }
        if (bitsum > NELLY_DETAIL_BITS) {
            var tmp = 0
            var i = 0
            while (tmp < NELLY_DETAIL_BITS && i < NELLY_FILL_LEN) {
                tmp += outBits[i]
                i++
            }
            if (i > 0) outBits[i - 1] -= tmp - NELLY_DETAIL_BITS
            while (i < NELLY_FILL_LEN) {
                outBits[i] = 0
                i++
            }
        }
    }
}

/**
 * Native Android live microphone capturer & Nellymoser 22050 Hz FLV encoder for Adobe Connect VoIP.
 */
class ClassMicPublisher(
    private val onEncodedPacket: (String, ByteArray, Double) -> Unit
) {
    private val mainHandler = Handler(Looper.getMainLooper())
    private val capturing = AtomicBoolean(false)
    @Volatile private var muted: Boolean = false
    @Volatile private var accountId: String = ""
    private var audioRecord: AudioRecord? = null
    private var echoCanceler: AcousticEchoCanceler? = null
    private var noiseSuppressor: NoiseSuppressor? = null
    private var captureThread: Thread? = null

    fun setMuted(flag: Boolean) {
        muted = flag
    }

    @SuppressLint("MissingPermission")
    fun start(accId: String, initiallyMuted: Boolean = false): Map<String, Any> {
        if (capturing.get() && accountId == accId) {
            muted = initiallyMuted
            return mapOf("ok" to true)
        }
        stop()

        val ratesToTry = intArrayOf(22050, 16000, 44100, 48000)
        var pickedRate = 0
        var rec: AudioRecord? = null
        for (sr in ratesToTry) {
            val minBuf = AudioRecord.getMinBufferSize(
                sr,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            )
            if (minBuf <= 0) continue
            val bufSize = max(minBuf * 2, sr / 5 * 2) // ~200ms
            val candidate = try {
                AudioRecord(
                    MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                    sr,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufSize
                )
            } catch (_: Throwable) {
                null
            }
            if (candidate != null && candidate.state == AudioRecord.STATE_INITIALIZED) {
                rec = candidate
                pickedRate = sr
                break
            }
            try {
                candidate?.release()
            } catch (_: Throwable) {
            }
        }

        if (rec == null || pickedRate <= 0) {
            return mapOf(
                "ok" to false,
                "error" to "دسترسی به میکروفون گوشی ممکن نشد. مجوز میکروفون را بررسی کنید."
            )
        }

        try {
            if (AcousticEchoCanceler.isAvailable()) {
                echoCanceler = AcousticEchoCanceler.create(rec.audioSessionId)?.apply { enabled = true }
            }
            if (NoiseSuppressor.isAvailable()) {
                noiseSuppressor = NoiseSuppressor.create(rec.audioSessionId)?.apply { enabled = true }
            }
        } catch (_: Throwable) {
        }

        accountId = accId
        muted = initiallyMuted
        audioRecord = rec
        capturing.set(true)
        rec.startRecording()

        val encoder = NellymoserEncoder()
        captureThread = Thread({
            val readShorts = ShortArray(max(512, pickedRate / 25)) // ~40ms
            val fifo = FloatArray(4096)
            var fifoLen = 0
            val blocksPerPkt = 2 // 512 samples @ 22050 Hz (~23.2ms)
            val neededSamples = NellymoserEncoder.NELLY_SAMPLES * blocksPerPkt

            while (capturing.get()) {
                val n = try {
                    rec.read(readShorts, 0, readShorts.size)
                } catch (_: Throwable) {
                    -1
                }
                if (n <= 0) {
                    if (n < 0) break
                    continue
                }
                if (muted) {
                    fifoLen = 0
                    continue
                }

                // Convert & resample to 22050 Hz Float [-1, 1]
                val resampled = if (pickedRate == NellymoserEncoder.TARGET_SAMPLE_RATE) {
                    FloatArray(n) { i -> readShorts[i].toFloat() / 32768f }
                } else {
                    val ratio = pickedRate.toDouble() / NellymoserEncoder.TARGET_SAMPLE_RATE.toDouble()
                    val outLen = max(1, (n / ratio).roundToInt())
                    val lastIdx = n - 1
                    FloatArray(outLen) { i ->
                        val pos = i * ratio
                        val i0 = pos.toInt().coerceIn(0, lastIdx)
                        val i1 = min(i0 + 1, lastIdx)
                        val frac = (pos - i0).toFloat()
                        val v = readShorts[i0] + (readShorts[i1] - readShorts[i0]) * frac
                        v / 32768f
                    }
                }

                var srcPos = 0
                while (srcPos < resampled.size && capturing.get()) {
                    val space = fifo.size - fifoLen
                    val toCopy = min(space, resampled.size - srcPos)
                    System.arraycopy(resampled, srcPos, fifo, fifoLen, toCopy)
                    fifoLen += toCopy
                    srcPos += toCopy

                    while (fifoLen >= neededSamples && capturing.get() && !muted) {
                        var sumSq = 0.0
                        for (i in 0 until neededSamples) {
                            val v = fifo[i].toDouble()
                            sumSq += v * v
                        }
                        val rms = (sqrt(sumSq / neededSamples) * 3.8).coerceIn(0.0, 1.0)

                        val flvPkt = ByteArray(1 + NellymoserEncoder.NELLY_BLOCK_LEN * blocksPerPkt)
                        flvPkt[0] = NellymoserEncoder.FLV_SOUND_FORMAT_NELLY_22K
                        for (b in 0 until blocksPerPkt) {
                            encoder.encodeBlock(
                                fifo,
                                b * NellymoserEncoder.NELLY_SAMPLES,
                                flvPkt,
                                1 + b * NellymoserEncoder.NELLY_BLOCK_LEN
                            )
                        }
                        val rem = fifoLen - neededSamples
                        if (rem > 0) {
                            System.arraycopy(fifo, neededSamples, fifo, 0, rem)
                        }
                        fifoLen = rem

                        val aid = accountId
                        mainHandler.post {
                            if (capturing.get() && !muted) {
                                onEncodedPacket(aid, flvPkt, rms)
                            }
                        }
                    }
                }
            }
        }, "MKH-ClassMicPub").apply {
            isDaemon = true
            start()
        }

        return mapOf("ok" to true)
    }

    fun stop() {
        capturing.set(false)
        accountId = ""
        try {
            audioRecord?.stop()
        } catch (_: Throwable) {
        }
        try {
            echoCanceler?.release()
        } catch (_: Throwable) {
        }
        try {
            noiseSuppressor?.release()
        } catch (_: Throwable) {
        }
        try {
            audioRecord?.release()
        } catch (_: Throwable) {
        }
        echoCanceler = null
        noiseSuppressor = null
        audioRecord = null
        captureThread = null
    }
}
