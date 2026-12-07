package com.fabrica.genesisnode;

import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.widget.Button;
import android.widget.TextView;

import com.fabrica.autolink.LanLink;
import com.fabrica.autolink.LanLink.Endpoint;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.ScheduledFuture;

import javax.net.ssl.HttpsURLConnection;

final class AutoLink {
    private final SharedPreferences preferences;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ScheduledExecutorService network = Executors.newSingleThreadScheduledExecutor();
    private final Button connectButton;
    private final TextView status;

    private ScheduledFuture<?> next;
    private volatile boolean active;
    private volatile int generation;
    private Endpoint endpoint;
    private byte[] secret;
    private long deadline;
    private boolean linked;

    AutoLink(Context context, Button connectButton, TextView status) {
        this.preferences = context.getSharedPreferences("autolink", Context.MODE_PRIVATE);
        this.connectButton = connectButton;
        this.status = status;
        connectButton.setOnClickListener(view -> {
            if (!preferences.contains("secret")) {
                begin();
                return;
            }
            new AlertDialog.Builder(context).setTitle("AutoLink")
                .setItems(new String[]{"Reintentar conexión", "Olvidar vinculación"},
                    (dialog, option) -> {
                        if (option == 1) preferences.edit().clear().apply();
                        begin();
                    }).show();
        });
    }

    void start() {
        active = true;
        if (preferences.contains("secret")) begin();
    }

    void stop() {
        active = false;
        generation++;
        if (next != null) next.cancel(true);
        connectButton.setEnabled(true);
    }

    void close() {
        stop();
        network.shutdownNow();
    }

    private void begin() {
        if (!active) return;
        int session = ++generation;
        if (next != null) next.cancel(true);
        connectButton.setEnabled(false);
        status.setText("Buscando la centralita en la LAN…");
        next = network.schedule(() -> {
            if (!current(session)) return;
            linked = preferences.contains("secret");
            try {
                secret = linked ? LanLink.unseal(preferences.getString("secret", "")) : LanLink.randomBytes(32);
            } catch (Exception error) {
                show(session, "No se pudo leer la vinculación. Pulsa Conectar para olvidarla.", true);
                return;
            }
            endpoint = null;
            deadline = SystemClock.elapsedRealtime() + TimeUnit.MINUTES.toMillis(5);
            attempt(session);
        }, 0, TimeUnit.SECONDS);
    }

    private boolean current(int session) {
        return active && session == generation;
    }

    private void attempt(int session) {
        if (!current(session)) return;
        if (!linked && SystemClock.elapsedRealtime() >= deadline) {
            show(session, "La solicitud ha caducado. Pulsa Conectar para intentarlo de nuevo.", true);
            return;
        }
        try {
            if (endpoint == null) {
                String pin = preferences.getString("fingerprint", "");
                endpoint = LanLink.discover(pin);
            }
            String state = contact(endpoint);
            if (!current(session)) return;
            if ("connected".equals(state)) {
                if (!linked) {
                    if (!preferences.edit().putString("secret", LanLink.seal(secret))
                            .putString("fingerprint", endpoint.fingerprint).commit()) {
                        throw new IOException("No se pudo guardar la vinculación");
                    }
                    linked = true;
                }
                show(session, "● Conectado a la centralita", true);
                schedule(session, 20);
            } else if ("pending".equals(state) && !linked) {
                show(session, "Pendiente de aprobación. Comprueba en MASTER el código " +
                        confirmationCode(secret, endpoint.fingerprint), false);
                schedule(session, 3);
            } else {
                show(session, "Vinculación desconocida o revocada. Pulsa Conectar para olvidarla.", true);
            }
        } catch (Exception failure) {
            if (!current(session)) return;
            // Keep the selected pin while a request is pending.
            try {
                String pin = endpoint == null ? preferences.getString("fingerprint", "") : endpoint.fingerprint;
                endpoint = LanLink.discover(pin);
            } catch (IOException ignored) {
                // Retry using the last known address or discover again if none was found.
            }
            show(session, "Centralita no disponible. Reintentando…", true);
            schedule(session, 8);
        }
    }

    private void schedule(int session, int seconds) {
        ui.post(() -> {
            if (current(session)) next = network.schedule(() -> attempt(session), seconds, TimeUnit.SECONDS);
        });
    }

    private void show(int session, String message, boolean enabled) {
        ui.post(() -> {
            if (!current(session)) return;
            status.setText(message);
            connectButton.setEnabled(enabled);
        });
    }

    private String contact(Endpoint endpoint) throws Exception {
        HttpsURLConnection connection = LanLink.open(endpoint, "/api/autolink/connect");
        connection.setRequestMethod("POST");
        connection.setRequestProperty("Authorization", "Bearer " + LanLink.hex(secret));
        connection.setRequestProperty("Content-Type", "application/json");
        connection.setDoOutput(true);
        String model = "Android · " + Build.MODEL;
        byte[] body = new JSONObject().put("name", model.substring(0, Math.min(model.length(), 80))).put("enroll", !linked)
                .toString().getBytes(StandardCharsets.UTF_8);
        connection.setFixedLengthStreamingMode(body.length);
        try {
            try (java.io.OutputStream output = connection.getOutputStream()) {
                output.write(body);
            }
            int code = connection.getResponseCode();
            if (code == 403 && linked) return "revoked";
            if (code != 200) throw new IOException("HTTP " + code);
            try (InputStream input = connection.getInputStream()) {
                ByteArrayOutputStream response = new ByteArrayOutputStream();
                byte[] buffer = new byte[512];
                for (int count; (count = input.read(buffer)) != -1;) {
                    if (response.size() + count > 2048) throw new IOException("Respuesta demasiado larga");
                    response.write(buffer, 0, count);
                }
                return new JSONObject(new String(response.toByteArray(), StandardCharsets.UTF_8)).getString("status");
            }
        } finally {
            connection.disconnect();
        }
    }

    private static String confirmationCode(byte[] secret, String fingerprint) throws Exception {
        byte[] material = Arrays.copyOf(secret, 64);
        System.arraycopy(LanLink.unhex(fingerprint), 0, material, 32, 32);
        long value = java.nio.ByteBuffer.wrap(LanLink.hash(material)).getInt() & 0xffffffffL;
        return String.format(Locale.ROOT, "%08d", value % 100_000_000);
    }

}
