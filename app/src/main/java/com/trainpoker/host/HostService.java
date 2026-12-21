package com.trainpoker.host;

import android.app.*;
import android.content.Intent;
import android.os.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class HostService extends Service {
    static final String CHANNEL = "poker-host";
    static final String STOP = "com.trainpoker.host.STOP";
    static final int NOTIFICATION_ID = 8765;
    static final ExecutorService ENGINE = Executors.newSingleThreadExecutor();
    static volatile String status = "Stopped", code = "", error = "";
    private volatile boolean destroyed;
    private boolean started;
    private PowerManager.WakeLock lock;

    @Override public IBinder onBind(Intent intent) { return null; }
    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && STOP.equals(intent.getAction())) {
            stopSelf(); return START_NOT_STICKY;
        }
        if (started) return START_NOT_STICKY;
        started = true;
        status = "Starting"; code = ""; error = "";
        if (Build.VERSION.SDK_INT >= 26) {
            getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL, "Poker hosting", NotificationManager.IMPORTANCE_LOW));
        }
        try {
            startForeground(NOTIFICATION_ID, notification("Starting local game…"));
            lock = getSystemService(PowerManager.class).newWakeLock(
                PowerManager.PARTIAL_WAKE_LOCK, "TrainPoker:Hosting");
            lock.setReferenceCounted(false);
            lock.acquire();
        } catch (RuntimeException e) {
            error = "Android could not start background hosting: " + e.getClass().getSimpleName();
            status = "Error"; stopSelf(); return START_NOT_STICKY;
        }
        ENGINE.execute(() -> {
            if (destroyed) return;
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                String tableCode = Python.getInstance().getModule("engine_bridge")
                    .callAttr("start", getFilesDir().getAbsolutePath(), 8765).toString();
                if (!destroyed) {
                    code = tableCode; status = "Hosting";
                    getSystemService(NotificationManager.class).notify(NOTIFICATION_ID,
                        notification("Local table is running • virtual chips"));
                }
            } catch (Exception e) {
                if (!destroyed) {
                    error = "Cannot host. Stop any old Termux server on port 8765 and retry. " + e.getClass().getSimpleName();
                    status = "Error"; stopSelf();
                }
            }
        });
        return START_NOT_STICKY;
    }

    private Notification notification(String message) {
        PendingIntent open = PendingIntent.getActivity(this, 1,
            new Intent(this, MainActivity.class), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 2,
            new Intent(this, HostService.class).setAction(STOP), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        return b.setContentTitle("Train Poker").setContentText(message)
            .setSmallIcon(R.drawable.ic_poker).setContentIntent(open).setOngoing(true)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, "Stop hosting", stop).build();
    }

    @Override public void onDestroy() {
        destroyed = true;
        if (!"Error".equals(status)) status = "Stopping";
        ENGINE.execute(() -> {
            try {
                if (Python.isStarted()) Python.getInstance().getModule("engine_bridge").callAttr("stop");
            } catch (Exception e) {
                error = "Could not stop cleanly; reopen the app."; status = "Error";
            } finally {
                if (lock != null && lock.isHeld()) lock.release();
                if ("Stopping".equals(status)) status = "Stopped";
                if (!"Starting".equals(status)) code = "";
            }
        });
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
