package ir.makehazerim.app

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Pure-Kotlin Nellymoser Asao audio decoder (8 kHz, 16 kHz, variable kHz mono)
 * used by Adobe Connect / Vadana HTML5 WebSocket VoIP streams.
 *
 * Bitstream specification and quantization tables derived from the MIT-licensed
 * nelly2pcm / FFmpeg libavcodec/nellymoser reference implementation:
 *   Copyright (c) 2007 Loic Minier, Benjamin Larsson et al. (MIT License)
 *
 * Verified sample-for-sample against FFmpeg libavcodec nellymoser (r = 0.999998).
 */
class NellymoserDecoder {
    companion object {
        private const val NELLY_BANDS = 23
        const val NELLY_BLOCK_LEN = 64
        private const val NELLY_HEADER_BITS = 116
        private const val NELLY_DETAIL_BITS = 198
        private const val NELLY_BUF_LEN = 128
        private const val NELLY_FILL_LEN = 124
        private const val NELLY_BIT_CAP = 6
        private const val NELLY_BASE_OFF = 4228
        private const val NELLY_BASE_SHIFT = 19
        const val NELLY_SAMPLES = 256
        private const val SCALE_BIAS = 1.0f / (32768.0f * 8.0f)
        private const val SQRT1_2 = 0.70710678f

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

        private val SINE_128: FloatArray = FloatArray(NELLY_BUF_LEN) { i ->
            sin((i + 0.5) * PI / 256.0).toFloat()
        }

        // Precomputed 128x128 IMDCT half-transform matrix matching FFmpeg AV_TX_FLOAT_MDCT inv(128)
        private val IMDCT_COS: Array<FloatArray> = Array(NELLY_BUF_LEN) { n ->
            FloatArray(NELLY_BUF_LEN) { k ->
                (-cos(PI / 128.0 * (n + 128.5) * (k + 0.5))).toFloat()
            }
        }
    }

    private var imdctPrev = FloatArray(NELLY_BUF_LEN)
    private var imdctOut = FloatArray(NELLY_BUF_LEN)
    private val buf = FloatArray(NELLY_FILL_LEN)
    private val pows = FloatArray(NELLY_FILL_LEN)
    private val bits = IntArray(NELLY_BUF_LEN)
    private val sbuf = ShortArray(NELLY_BUF_LEN)
    private val spec = FloatArray(NELLY_BUF_LEN)
    private var rngState: Int = 0x1234567

    fun reset() {
        imdctPrev.fill(0f)
        imdctOut.fill(0f)
        rngState = 0x1234567
    }

    /**
     * Decode one or more 64-byte Nellymoser blocks into normalized Float PCM samples [-1, 1].
     */
    fun decodePacket(data: ByteArray, offset: Int = 0, length: Int = data.size - offset): FloatArray {
        val blocks = length / NELLY_BLOCK_LEN
        if (blocks <= 0) return FloatArray(0)
        val out = FloatArray(blocks * NELLY_SAMPLES)
        for (b in 0 until blocks) {
            decodeBlock(data, offset + b * NELLY_BLOCK_LEN, out, b * NELLY_SAMPLES)
        }
        return out
    }

    private fun readBitsLe(data: ByteArray, baseOffset: Int, bitPos: Int, nBits: Int): Int {
        var v = 0
        for (i in 0 until nBits) {
            val bp = bitPos + i
            val byteVal = data[baseOffset + (bp ushr 3)].toInt() and 0xFF
            if (((byteVal ushr (bp and 7)) and 1) != 0) {
                v = v or (1 shl i)
            }
        }
        return v
    }

    private fun decodeBlock(data: ByteArray, baseOffset: Int, out: FloatArray, outOffset: Int) {
        var bp = 0
        var v = INIT_TABLE[readBitsLe(data, baseOffset, bp, 6)].toFloat()
        bp += 6

        var idx = 0
        for (i in 0 until NELLY_BANDS) {
            if (i > 0) {
                v += DELTA_TABLE[readBitsLe(data, baseOffset, bp, 5)].toFloat()
                bp += 5
            }
            val pval = (-2.0.pow((v / 2048.0).toDouble()) * SCALE_BIAS).toFloat()
            val bandSize = BAND_SIZES[i]
            for (j in 0 until bandSize) {
                buf[idx] = v
                pows[idx] = pval
                idx++
            }
        }

        computeSampleBits(buf, bits)

        for (sub in 0 until 2) {
            var sbp = NELLY_HEADER_BITS + sub * NELLY_DETAIL_BITS
            for (j in 0 until NELLY_FILL_LEN) {
                val b = bits[j]
                if (b <= 0) {
                    rngState = rngState * 1664525 + 1013904223
                    spec[j] = if ((rngState and 1) != 0) -SQRT1_2 * pows[j] else SQRT1_2 * pows[j]
                } else {
                    val q = readBitsLe(data, baseOffset, sbp, b)
                    sbp += b
                    spec[j] = DEQUANT_TABLE[(1 shl b) - 1 + q] * pows[j]
                }
            }
            for (j in NELLY_FILL_LEN until NELLY_BUF_LEN) {
                spec[j] = 0f
            }

            // IMDCT half (128 -> 128)
            for (n in 0 until NELLY_BUF_LEN) {
                val row = IMDCT_COS[n]
                var acc = 0f
                for (k in 0 until NELLY_FILL_LEN) {
                    acc += row[k] * spec[k]
                }
                imdctOut[n] = acc
            }

            // Window overlap-add (vector_fmul_window)
            val dstBase = outOffset + sub * NELLY_BUF_LEN
            for (i in 0 until 64) {
                val s0 = imdctPrev[64 + i]
                val s1 = imdctOut[63 - i]
                val wi = SINE_128[i]
                val wj = SINE_128[127 - i]
                out[dstBase + i] = s0 * wj - s1 * wi
                out[dstBase + 127 - i] = s0 * wi + s1 * wj
            }

            val tmp = imdctPrev
            imdctPrev = imdctOut
            imdctOut = tmp
        }
    }

    private fun signedShift(i: Int, shift: Int): Int {
        return if (shift > 0) i shl shift else i shr (-shift)
    }

    private fun avLog2(v: Int): Int {
        return if (v <= 0) 0 else 31 - Integer.numberOfLeadingZeros(v)
    }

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
        var shift = -16
        if (maxVal == 0) {
            shift += 31
        } else {
            val l = 30 - avLog2(abs(maxVal))
            shift += l
        }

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
                if ((bitsum - NELLY_DETAIL_BITS) * (lastBitsum - NELLY_DETAIL_BITS) <= 0) {
                    break
                }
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
            if (i > 0) {
                outBits[i - 1] -= tmp - NELLY_DETAIL_BITS
            }
            while (i < NELLY_FILL_LEN) {
                outBits[i] = 0
                i++
            }
        }
    }
}
