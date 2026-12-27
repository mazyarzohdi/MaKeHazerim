package ir.makehazerim.app

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Handler
import android.os.Looper
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

class AudioBridge(
    private val context: Context,
    private val onMicChunk: (ByteArray) -> Unit
) {
    private val mainHandler = Handler(Looper.getMainLooper())

    // Microphone 16kHz PCM16 mono
    private val recording = AtomicBoolean(false)
    private var micThread: Thread? = null
    private var audioRecord: AudioRecord? = null
    private var echoCanceler: AcousticEchoCanceler? = null
    private var noiseSuppressor: NoiseSuppressor? = null

    // Playback 24kHz PCM16 mono with non-blocking ring queue
    private val playing = AtomicBoolean(false)
    private var playThread: Thread? = null
    private var audioTrack: AudioTrack? = null
    private val pcmQueue = LinkedBlockingQueue<ByteArray>(220)
    private val trackLock = Any()

    @SuppressLint("MissingPermission")
    fun startMicCapture(): Boolean {
        if (recording.get()) return true
        val sampleRate = 16000
        val minBuf = AudioRecord.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        )
        if (minBuf <= 0) return false
        val bufSize = maxOf(minBuf * 2, 6400)
        val rec = try {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                sampleRate,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                bufSize
            )
        } catch (_: Throwable) {
            null
        } ?: return false

        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            try {
                rec.release()
            } catch (_: Throwable) {
            }
            return false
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

        audioRecord = rec
        recording.set(true)
        rec.startRecording()

        micThread = Thread({
            // 100ms chunks at 16kHz 16-bit mono = 3200 bytes
            val chunk = ByteArray(3200)
            while (recording.get()) {
                val n = try {
                    rec.read(chunk, 0, chunk.size)
                } catch (_: Throwable) {
                    -1
                }
                if (n > 0) {
                    val copy = chunk.copyOf(n)
                    mainHandler.post {
                        if (recording.get()) {
                            onMicChunk(copy)
                        }
                    }
                } else if (n < 0) {
                    break
                }
            }
        }, "MKH-MicCapture").apply {
            isDaemon = true
            start()
        }
        return true
    }

    fun stopMicCapture() {
        recording.set(false)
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
        micThread = null
    }

    fun initPlayback(sampleRate: Int = 24000): Boolean {
        if (playing.get()) return true
        val minBuf = AudioTrack.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        )
        if (minBuf <= 0) return false
        val bufSize = maxOf(minBuf * 3, 24000)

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
                        .setSampleRate(sampleRate)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .build()
                )
                .setBufferSizeInBytes(bufSize)
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build()
        } catch (_: Throwable) {
            null
        } ?: return false

        synchronized(trackLock) {
            audioTrack = track
            pcmQueue.clear()
            playing.set(true)
            track.play()
        }

        playThread = Thread({
            while (playing.get()) {
                val data = try {
                    pcmQueue.poll(60, TimeUnit.MILLISECONDS)
                } catch (_: InterruptedException) {
                    null
                }
                if (data != null && playing.get()) {
                    synchronized(trackLock) {
                        val t = audioTrack
                        if (t != null && t.playState == AudioTrack.PLAYSTATE_PLAYING) {
                            try {
                                t.write(data, 0, data.size)
                            } catch (_: Throwable) {
                            }
                        }
                    }
                }
            }
        }, "MKH-AudioPlay").apply {
            isDaemon = true
            start()
        }
        return true
    }

    fun writePcm(bytes: ByteArray) {
        if (!playing.get()) {
            initPlayback(24000)
        }
        if (bytes.isEmpty()) return
        if (!pcmQueue.offer(bytes)) {
            pcmQueue.poll()
            pcmQueue.offer(bytes)
        }
    }

    fun flushPlayback() {
        pcmQueue.clear()
        synchronized(trackLock) {
            val t = audioTrack ?: return
            try {
                if (t.playState == AudioTrack.PLAYSTATE_PLAYING) {
                    t.pause()
                    t.flush()
                    t.play()
                }
            } catch (_: Throwable) {
            }
        }
    }

    fun stopPlayback() {
        playing.set(false)
        pcmQueue.clear()
        synchronized(trackLock) {
            try {
                audioTrack?.pause()
                audioTrack?.flush()
                audioTrack?.stop()
                audioTrack?.release()
            } catch (_: Throwable) {
            }
            audioTrack = null
        }
        playThread = null
    }

    fun setSpeakerphone(enabled: Boolean) {
        try {
            val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
            @Suppress("DEPRECATION")
            am.isSpeakerphoneOn = enabled
        } catch (_: Throwable) {
        }
    }

    fun dispose() {
        stopMicCapture()
        stopPlayback()
    }
}
