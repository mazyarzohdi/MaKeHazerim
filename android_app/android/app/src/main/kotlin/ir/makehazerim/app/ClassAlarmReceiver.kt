package ir.makehazerim.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat

class ClassAlarmReceiver : BroadcastReceiver() {
    companion object {
        const val ACTION_CLASS_ALARM = "ir.makehazerim.app.CLASS_ALARM"
        const val ALERT_CHANNEL_ID = "makehazerim_alerts_channel"
    }

    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action ?: return
        when (action) {
            ACTION_CLASS_ALARM -> {
                val alarmId = intent.getIntExtra("alarmId", 0)
                val title = intent.getStringExtra("title") ?: "زمان ورود به کلاس فرا رسید"
                val body = intent.getStringExtra("body") ?: "ما که حاضریم آماده اتصال خودکار است."
                // Ensure Foreground Service stays active to prevent Doze from freezing auto-join
                try {
                    val svcIntent = Intent(context, BackgroundClassService::class.java).apply {
                        this.action = BackgroundClassService.ACTION_START
                        putExtra(BackgroundClassService.EXTRA_TITLE, title)
                        putExtra(BackgroundClassService.EXTRA_TEXT, body)
                    }
                    ContextCompat.startForegroundService(context, svcIntent)
                } catch (_: Throwable) {
                }
                showAlertNotification(context, 5000 + alarmId, title, body)
                MainActivity.emitNativeEvent(
                    mapOf(
                        "event" to "exact_alarm_fired",
                        "alarmId" to alarmId,
                        "title" to title,
                        "body" to body
                    )
                )
            }
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> {
                val prefs = context.getSharedPreferences("makehazerim_boot", Context.MODE_PRIVATE)
                val autoStartEnabled = prefs.getBoolean("automation_enabled", false)
                if (autoStartEnabled) {
                    showAlertNotification(
                        context,
                        5999,
                        "اتوماسیون «ما که حاضریم» آماده بازیابی است",
                        "برای ادامه پایش خودکار کلاس‌های وادانا پس از ریستارت، برنامه را باز کنید."
                    )
                }
            }
        }
    }

    private fun showAlertNotification(context: Context, id: Int, title: String, body: String) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                ALERT_CHANNEL_ID,
                "اعلان‌های کلاس و پیام‌ها",
                NotificationManager.IMPORTANCE_HIGH
            ).apply {
                description = "اعلان زمان کلاس‌ها، پیام‌های جدید و وضعیت ربات"
            }
            nm.createNotificationChannel(ch)
        }
        val openIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pi = PendingIntent.getActivity(
            context,
            id,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notif = NotificationCompat.Builder(context, ALERT_CHANNEL_ID)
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
}
