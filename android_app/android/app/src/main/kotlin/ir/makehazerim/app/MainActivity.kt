package ir.makehazerim.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.concurrent.Executors

class MainActivity : FlutterActivity() {
    companion object {
        private const val METHOD_CHANNEL = "ir.makehazerim.app/platform"
        private const val MIC_EVENT_CHANNEL = "ir.makehazerim.app/mic_stream"
        private const val CLASS_MIC_EVENT_CHANNEL = "ir.makehazerim.app/class_mic_stream"
        private const val NATIVE_EVENT_CHANNEL = "ir.makehazerim.app/native_events"
        private const val REQ_CODE_NOTIF = 9101
        private const val REQ_CODE_MIC = 9102

        @Volatile
        private var nativeEventSink: EventChannel.EventSink? = null
        private val mainHandler = Handler(Looper.getMainLooper())

        fun emitNativeEvent(event: Map<String, Any>) {
            mainHandler.post {
                try {
                    nativeEventSink?.success(event)
                } catch (_: Throwable) {
                }
            }
        }
    }

    private lateinit var vault: SecureVault
    private lateinit var vpnInspector: NetworkVpnInspector
    private lateinit var directBypassProxy: DirectBypassProxy
    private lateinit var audioBridge: AudioBridge
    private lateinit var classMediaBridge: ClassMediaBridge
    private lateinit var classMicPublisher: ClassMicPublisher
    private val mediaPdfExecutor = Executors.newSingleThreadExecutor()
    private val mediaStreamExecutor = Executors.newSingleThreadExecutor()
    private var micEventSink: EventChannel.EventSink? = null
    private var classMicEventSink: EventChannel.EventSink? = null
    private var pendingPermResult: MethodChannel.Result? = null
    private var pendingPermCode: Int = 0

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        vault = SecureVault(applicationContext)
        vpnInspector = NetworkVpnInspector(applicationContext)
        directBypassProxy = DirectBypassProxy(applicationContext).also { it.start() }
        audioBridge = AudioBridge(applicationContext) { chunk ->
            try {
                micEventSink?.success(chunk)
            } catch (_: Throwable) {
            }
        }
        classMediaBridge = ClassMediaBridge(applicationContext) { accountId, speakers ->
            emitNativeEvent(
                mapOf(
                    "event" to "class_voice_speakers",
                    "accountId" to accountId,
                    "speakers" to speakers
                )
            )
        }
        classMicPublisher = ClassMicPublisher { accountId, flvPayload, rms ->
            try {
                classMicEventSink?.success(
                    mapOf(
                        "accountId" to accountId,
                        "flvPayload" to flvPayload,
                        "rms" to rms
                    )
                )
            } catch (_: Throwable) {
            }
        }

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, CLASS_MIC_EVENT_CHANNEL).setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    classMicEventSink = events
                }

                override fun onCancel(arguments: Any?) {
                    classMicEventSink = null
                }
            }
        )

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, MIC_EVENT_CHANNEL).setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    micEventSink = events
                }

                override fun onCancel(arguments: Any?) {
                    micEventSink = null
                }
            }
        )

        EventChannel(flutterEngine.dartExecutor.binaryMessenger, NATIVE_EVENT_CHANNEL).setStreamHandler(
            object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                    nativeEventSink = events
                }

                override fun onCancel(arguments: Any?) {
                    nativeEventSink = null
                }
            }
        )

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, METHOD_CHANNEL)
            .setMethodCallHandler { call, result ->
                handleMethodCall(call, result)
            }
    }

    private fun handleMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "getAppDataDir" -> result.success(filesDir.absolutePath)

            "getPermissionsStatus" -> result.success(buildPermissionsStatus())

            "requestBatteryOptimization" -> {
                requestBatteryOptimization()
                result.success(true)
            }

            "requestNotifications" -> {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    val granted = ContextCompat.checkSelfPermission(
                        this,
                        Manifest.permission.POST_NOTIFICATIONS
                    ) == PackageManager.PERMISSION_GRANTED
                    if (granted) {
                        result.success(true)
                    } else {
                        pendingPermResult = result
                        pendingPermCode = REQ_CODE_NOTIF
                        ActivityCompat.requestPermissions(
                            this,
                            arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                            REQ_CODE_NOTIF
                        )
                    }
                } else {
                    result.success(true)
                }
            }

            "requestExactAlarm" -> {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
                    if (am.canScheduleExactAlarms()) {
                        result.success(true)
                    } else {
                        try {
                            val intent = Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM).apply {
                                data = Uri.parse("package:$packageName")
                            }
                            startActivity(intent)
                        } catch (_: Throwable) {
                            openAppSettings()
                        }
                        result.success(false)
                    }
                } else {
                    result.success(true)
                }
            }

            "requestMicrophone" -> {
                val granted = ContextCompat.checkSelfPermission(
                    this,
                    Manifest.permission.RECORD_AUDIO
                ) == PackageManager.PERMISSION_GRANTED
                if (granted) {
                    result.success(true)
                } else {
                    pendingPermResult = result
                    pendingPermCode = REQ_CODE_MIC
                    ActivityCompat.requestPermissions(
                        this,
                        arrayOf(Manifest.permission.RECORD_AUDIO),
                        REQ_CODE_MIC
                    )
                }
            }

            "openOemAutostartSettings" -> {
                result.success(openOemAutostartScreen())
            }

            "openAppSettings" -> {
                openAppSettings()
                result.success(true)
            }

            "setBootAutomationFlag" -> {
                val enabled = call.argument<Boolean>("enabled") ?: false
                getSharedPreferences("makehazerim_boot", Context.MODE_PRIVATE)
                    .edit()
                    .putBoolean("automation_enabled", enabled)
                    .apply()
                result.success(true)
            }

            "startForegroundService" -> {
                val title = call.argument<String>("title") ?: "ما که حاضریم — فعال در پس‌زمینه"
                val text = call.argument<String>("text") ?: "اتصال کلاس و ربات در پس‌زمینه فعال هستند."
                val withMic = call.argument<Boolean>("withMic") ?: false
                val intent = Intent(this, BackgroundClassService::class.java).apply {
                    action = BackgroundClassService.ACTION_START
                    putExtra(BackgroundClassService.EXTRA_TITLE, title)
                    putExtra(BackgroundClassService.EXTRA_TEXT, text)
                    putExtra(BackgroundClassService.EXTRA_WITH_MIC, withMic)
                }
                try {
                    ContextCompat.startForegroundService(this, intent)
                    result.success(true)
                } catch (e: Throwable) {
                    result.success(false)
                }
            }

            "stopForegroundService" -> {
                val intent = Intent(this, BackgroundClassService::class.java).apply {
                    action = BackgroundClassService.ACTION_STOP
                }
                try {
                    startService(intent)
                } catch (_: Throwable) {
                }
                result.success(true)
            }

            "scheduleExactAlarm" -> {
                val alarmId = call.argument<Int>("alarmId") ?: 1
                val triggerAtMs = (call.argument<Number>("triggerAtMs") ?: 0L).toLong()
                val title = call.argument<String>("title") ?: "ورود خودکار به کلاس"
                val body = call.argument<String>("body") ?: "زمان شروع کلاس فرا رسید."
                result.success(scheduleExactAlarm(alarmId, triggerAtMs, title, body))
            }

            "cancelExactAlarm" -> {
                val alarmId = call.argument<Int>("alarmId") ?: 1
                cancelExactAlarm(alarmId)
                result.success(true)
            }

            "showNotification" -> {
                val id = call.argument<Int>("id") ?: 6001
                val title = call.argument<String>("title") ?: "ما که حاضریم"
                val body = call.argument<String>("body") ?: ""
                showLocalNotification(id, title, body)
                result.success(true)
            }

            "playNotificationTone" -> {
                try {
                    val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
                    val r = RingtoneManager.getRingtone(applicationContext, uri)
                    r?.play()
                } catch (_: Throwable) {
                }
                result.success(true)
            }

            "getNetworkVpnStatus" -> result.success(vpnInspector.inspect())

            "getDirectBypassConfig" -> result.success(directBypassProxy.getConfig())

            "probeDirectBypass" -> {
                val targetHost = call.argument<String>("host") ?: "vadamap.ec.iau.ir"
                val targetPort = call.argument<Int>("port") ?: 443
                mediaPdfExecutor.execute {
                    val res = directBypassProxy.probeBypass(targetHost, targetPort)
                    mainHandler.post { result.success(res) }
                }
            }

            "openVpnSettings" -> {
                try {
                    startActivity(Intent(Settings.ACTION_VPN_SETTINGS))
                    result.success(true)
                } catch (_: Throwable) {
                    openAppSettings()
                    result.success(false)
                }
            }

            "secureWrite" -> {
                val key = call.argument<String>("key") ?: ""
                val value = call.argument<String>("value") ?: ""
                if (key.isNotBlank()) vault.write(key, value)
                result.success(true)
            }

            "secureRead" -> {
                val key = call.argument<String>("key") ?: ""
                result.success(if (key.isNotBlank()) vault.read(key) else "")
            }

            "secureDelete" -> {
                val key = call.argument<String>("key") ?: ""
                if (key.isNotBlank()) vault.delete(key)
                result.success(true)
            }

            "startMicCapture" -> result.success(audioBridge.startMicCapture())
            "stopMicCapture" -> {
                audioBridge.stopMicCapture()
                result.success(true)
            }
            "initAudioPlayback" -> {
                val rate = call.argument<Int>("sampleRate") ?: 24000
                result.success(audioBridge.initPlayback(rate))
            }
            "writeAudioPcm" -> {
                val bytes = call.argument<ByteArray>("pcm")
                if (bytes != null) audioBridge.writePcm(bytes)
                result.success(true)
            }
            "flushAudioPlayback" -> {
                audioBridge.flushPlayback()
                result.success(true)
            }
            "stopAudioPlayback" -> {
                audioBridge.stopPlayback()
                result.success(true)
            }
            "setSpeakerphone" -> {
                val enabled = call.argument<Boolean>("enabled") ?: true
                audioBridge.setSpeakerphone(enabled)
                result.success(true)
            }

            "shareTextFile" -> {
                val fileName = call.argument<String>("fileName") ?: "report.txt"
                val content = call.argument<String>("content") ?: ""
                val mimeType = call.argument<String>("mimeType") ?: "text/plain"
                result.success(shareTextFile(fileName, content, mimeType))
            }

            "openUrl" -> {
                val url = call.argument<String>("url") ?: ""
                if (url.isNotBlank()) {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        result.success(true)
                    } catch (_: Throwable) {
                        result.success(false)
                    }
                } else {
                    result.success(false)
                }
            }

            // ---- Shared Class Media (PDF, Live VoIP Voice, Live Screen Share, Gallery) ----
            "openPdfDocument" -> {
                val docId = call.argument<String>("docId") ?: ""
                val bytes = call.argument<ByteArray>("bytes") ?: ByteArray(0)
                mediaPdfExecutor.execute {
                    val res = classMediaBridge.openPdf(docId, bytes)
                    mainHandler.post { result.success(res) }
                }
            }

            "renderPdfPage" -> {
                val docId = call.argument<String>("docId") ?: ""
                val pageNum = call.argument<Int>("pageNum") ?: 1
                val maxWidth = call.argument<Int>("maxWidth") ?: 1440
                mediaPdfExecutor.execute {
                    val res = classMediaBridge.renderPdfPage(docId, pageNum, maxWidth)
                    mainHandler.post { result.success(res) }
                }
            }

            "closePdfDocument" -> {
                val docId = call.argument<String>("docId") ?: ""
                mediaPdfExecutor.execute {
                    classMediaBridge.closePdf(docId)
                    mainHandler.post { result.success(true) }
                }
            }

            "configureClassVoice" -> {
                val muted = call.argument<Boolean>("muted")
                val volume = call.argument<Double>("volume")
                val activeAccount = call.argument<String>("activeAccountId")
                val onlyActive = call.argument<Boolean>("activeAccountOnly")
                classMediaBridge.configureVoiceMixer(muted, volume, activeAccount, onlyActive)
                result.success(true)
            }

            "feedClassAudioPacket" -> {
                val accountId = call.argument<String>("accountId") ?: ""
                val speakerKey = call.argument<String>("speakerKey") ?: ""
                val speakerName = call.argument<String>("speakerName") ?: "سخنران"
                val payload = call.argument<ByteArray>("payload") ?: ByteArray(0)
                mediaStreamExecutor.execute {
                    val codec = classMediaBridge.feedAudioPacket(accountId, speakerKey, speakerName, payload)
                    mainHandler.post { result.success(codec) }
                }
            }

            "removeClassVoiceSpeaker" -> {
                val accountId = call.argument<String>("accountId") ?: ""
                val speakerKey = call.argument<String>("speakerKey") ?: ""
                classMediaBridge.removeVoiceSpeaker(accountId, speakerKey)
                result.success(true)
            }

            "clearClassVoiceAccount" -> {
                val accountId = call.argument<String>("accountId") ?: ""
                classMediaBridge.clearVoiceAccount(accountId)
                result.success(true)
            }

            "startClassMicPublish" -> {
                val accountId = call.argument<String>("accountId") ?: ""
                val muted = call.argument<Boolean>("muted") ?: false
                result.success(classMicPublisher.start(accountId, muted))
            }

            "setClassMicMuted" -> {
                val muted = call.argument<Boolean>("muted") ?: false
                classMicPublisher.setMuted(muted)
                result.success(true)
            }

            "stopClassMicPublish" -> {
                classMicPublisher.stop()
                result.success(true)
            }

            "feedClassVideoPacket" -> {
                val streamKey = call.argument<String>("streamKey") ?: ""
                val payload = call.argument<ByteArray>("payload") ?: ByteArray(0)
                val maxWidth = call.argument<Int>("maxWidth") ?: 1440
                mediaStreamExecutor.execute {
                    val res = classMediaBridge.feedVideoPacket(streamKey, payload, maxWidth)
                    mainHandler.post { result.success(res) }
                }
            }

            "closeClassVideoStream" -> {
                val streamKey = call.argument<String>("streamKey") ?: ""
                mediaStreamExecutor.execute {
                    classMediaBridge.closeVideoStream(streamKey)
                    mainHandler.post { result.success(true) }
                }
            }

            "saveImageToGallery" -> {
                val bytes = call.argument<ByteArray>("bytes") ?: ByteArray(0)
                val fileName = call.argument<String>("fileName") ?: "class_slide.png"
                val mimeType = call.argument<String>("mimeType") ?: "image/png"
                mediaPdfExecutor.execute {
                    val res = classMediaBridge.saveImageToGallery(bytes, fileName, mimeType)
                    mainHandler.post { result.success(res) }
                }
            }

            "shareImageFile" -> {
                val bytes = call.argument<ByteArray>("bytes") ?: ByteArray(0)
                val fileName = call.argument<String>("fileName") ?: "class_slide.png"
                val mimeType = call.argument<String>("mimeType") ?: "image/png"
                result.success(classMediaBridge.shareImageFile(bytes, fileName, mimeType))
            }

            else -> result.notImplemented()
        }
    }

    private fun buildPermissionsStatus(): Map<String, Any> {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        val batteryIgnored = pm.isIgnoringBatteryOptimizations(packageName)

        val notifGranted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }

        val exactAlarmGranted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
            am.canScheduleExactAlarms()
        } else {
            true
        }

        val micGranted = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED

        val manufacturer = (Build.MANUFACTURER ?: "").trim()
        val hasOemAutostart = findOemAutostartIntent() != null

        return mapOf(
            "batteryOptimizationIgnored" to batteryIgnored,
            "notificationsGranted" to notifGranted,
            "exactAlarmGranted" to exactAlarmGranted,
            "microphoneGranted" to micGranted,
            "foregroundServiceRunning" to BackgroundClassService.isRunning,
            "androidSdkInt" to Build.VERSION.SDK_INT,
            "manufacturer" to manufacturer,
            "hasOemAutostartScreen" to hasOemAutostart
        )
    }

    @SuppressLint("BatteryLife")
    private fun requestBatteryOptimization() {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        if (!pm.isIgnoringBatteryOptimizations(packageName)) {
            try {
                val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                    data = Uri.parse("package:$packageName")
                }
                startActivity(intent)
                return
            } catch (_: Throwable) {
            }
        }
        try {
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        } catch (_: Throwable) {
            openAppSettings()
        }
    }

    private fun openAppSettings() {
        try {
            val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                data = Uri.parse("package:$packageName")
            }
            startActivity(intent)
        } catch (_: Throwable) {
        }
    }

    private fun findOemAutostartIntent(): Intent? {
        val candidates = listOf(
            ComponentName("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity"),
            ComponentName("com.samsung.android.lool", "com.samsung.android.sm.battery.ui.BatteryActivity"),
            ComponentName("com.samsung.android.sm", "com.samsung.android.sm.battery.ui.BatteryActivity"),
            ComponentName("com.huawei.systemmanager", "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity"),
            ComponentName("com.huawei.systemmanager", "com.huawei.systemmanager.optimize.process.ProtectActivity"),
            ComponentName("com.coloros.safecenter", "com.coloros.safecenter.permission.startup.StartupAppListActivity"),
            ComponentName("com.oppo.safe", "com.oppo.safe.permission.startup.StartupAppListActivity"),
            ComponentName("com.iqoo.secure", "com.iqoo.secure.ui.phoneoptimize.AddWhiteListActivity"),
            ComponentName("com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.BgStartUpManagerActivity"),
            ComponentName("com.asus.mobilemanager", "com.asus.mobilemanager.entry.FunctionActivity")
        )
        for (cn in candidates) {
            val intent = Intent().setComponent(cn)
            val resolved = packageManager.resolveActivity(intent, PackageManager.MATCH_DEFAULT_ONLY)
            if (resolved != null) return intent
        }
        return null
    }

    private fun openOemAutostartScreen(): Boolean {
        val intent = findOemAutostartIntent()
        if (intent != null) {
            return try {
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                startActivity(intent)
                true
            } catch (_: Throwable) {
                openAppSettings()
                false
            }
        }
        openAppSettings()
        return false
    }

    private fun scheduleExactAlarm(alarmId: Int, triggerAtMs: Long, title: String, body: String): Boolean {
        if (triggerAtMs <= System.currentTimeMillis()) return false
        val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(this, ClassAlarmReceiver::class.java).apply {
            action = ClassAlarmReceiver.ACTION_CLASS_ALARM
            putExtra("alarmId", alarmId)
            putExtra("title", title)
            putExtra("body", body)
        }
        val pi = PendingIntent.getBroadcast(
            this,
            alarmId,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !am.canScheduleExactAlarms()) {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMs, pi)
            } else {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAtMs, pi)
            }
            true
        } catch (_: Throwable) {
            false
        }
    }

    private fun cancelExactAlarm(alarmId: Int) {
        val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(this, ClassAlarmReceiver::class.java).apply {
            action = ClassAlarmReceiver.ACTION_CLASS_ALARM
        }
        val pi = PendingIntent.getBroadcast(
            this,
            alarmId,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        try {
            am.cancel(pi)
        } catch (_: Throwable) {
        }
    }

    private fun showLocalNotification(id: Int, title: String, body: String) {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                ClassAlarmReceiver.ALERT_CHANNEL_ID,
                "اعلان‌های کلاس و پیام‌ها",
                NotificationManager.IMPORTANCE_HIGH
            )
            nm.createNotificationChannel(ch)
        }
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pi = PendingIntent.getActivity(
            this,
            id,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notif = NotificationCompat.Builder(this, ClassAlarmReceiver.ALERT_CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(title)
            .setContentText(body)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setContentIntent(pi)
            .build()
        try {
            nm.notify(id, notif)
        } catch (_: SecurityException) {
        }
    }

    private fun shareTextFile(fileName: String, content: String, mimeType: String): Boolean {
        return try {
            val dir = File(cacheDir, "exports").apply { mkdirs() }
            val safeName = fileName.replace(Regex("[^a-zA-Z0-9._-]"), "_")
            val file = File(dir, safeName)
            file.writeText(content, Charsets.UTF_8)
            val uri = FileProvider.getUriForFile(this, "$packageName.fileprovider", file)
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = mimeType
                putExtra(Intent.EXTRA_STREAM, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(intent, "اشتراک‌گذاری گزارش"))
            true
        } catch (_: Throwable) {
            false
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == pendingPermCode && pendingPermResult != null) {
            val granted = grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED
            pendingPermResult?.success(granted)
            pendingPermResult = null
            pendingPermCode = 0
        }
    }

    override fun onDestroy() {
        if (::directBypassProxy.isInitialized) {
            directBypassProxy.dispose()
        }
        audioBridge.dispose()
        if (::classMicPublisher.isInitialized) {
            classMicPublisher.stop()
        }
        if (::classMediaBridge.isInitialized) {
            classMediaBridge.dispose()
        }
        mediaPdfExecutor.shutdownNow()
        mediaStreamExecutor.shutdownNow()
        super.onDestroy()
    }
}
