package com.fabrica.genesisnode;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

/**
 * Mantiene vivo el nodo con la pantalla apagada: servicio en primer plano con notificación fija,
 * CPU despierta (wake lock parcial) y Wi-Fi sin modo de ahorro. El bucle de conexión y tareas
 * sigue en AutoLink; este servicio solo evita que Android congele el proceso.
 */
public final class KeepAliveService extends Service {
    private static final String CHANNEL = "genesis_node_online";
    private static final int NOTIFICATION_ID = 38421;
    private PowerManager.WakeLock cpu;
    private WifiManager.WifiLock wifi;

    static void start(Context context) {
        Intent intent = new Intent(context, KeepAliveService.class);
        if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent); else context.startService(intent);
    }

    static void stop(Context context) {
        context.stopService(new Intent(context, KeepAliveService.class));
    }

    @Override public void onCreate() {
        super.onCreate();
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26 && manager != null) {
            NotificationChannel channel = new NotificationChannel(CHANNEL, "Nodo conectado", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("Mantiene el nodo conectado a GENESIS con la pantalla apagada.");
            manager.createNotificationChannel(channel);
        }
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        Notification notification = builder.setContentTitle("GENESIS NODE activo")
            .setContentText("Conectado a la centralita y listo para tareas, también con la pantalla apagada.")
            .setSmallIcon(android.R.drawable.stat_sys_upload_done)
            .setOngoing(true).setContentIntent(open).build();
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
        PowerManager power = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (power != null) {
            cpu = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "genesisnode:online");
            cpu.setReferenceCounted(false);
            cpu.acquire();
        }
        WifiManager wifiManager = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        if (wifiManager != null) {
            int mode = Build.VERSION.SDK_INT >= 29 ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
            wifi = wifiManager.createWifiLock(mode, "genesisnode:online");
            wifi.setReferenceCounted(false);
            wifi.acquire();
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) { return START_STICKY; }

    @Override public void onDestroy() {
        if (wifi != null && wifi.isHeld()) wifi.release();
        if (cpu != null && cpu.isHeld()) cpu.release();
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) { return null; }
}
