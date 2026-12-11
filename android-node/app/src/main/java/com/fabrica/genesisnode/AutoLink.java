package com.fabrica.genesisnode;

import android.app.AlertDialog;
import android.app.ActivityManager;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.TrafficStats;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.StatFs;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.widget.Button;
import android.widget.TextView;

import com.fabrica.autolink.LanLink;
import com.fabrica.autolink.PairingUi;
import com.fabrica.autolink.LanLink.Endpoint;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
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
    private final Context context;
    private final SharedPreferences preferences;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ScheduledExecutorService network = Executors.newSingleThreadScheduledExecutor();
    private final Button connectButton;
    private final TextView status;
    private final NodeEngines engines;
    private final com.fabrica.autolink.Evolution evolution;
    private final TextView activity;
    private final TextView resources;
    private final java.util.function.Consumer<String> previewStarted;
    private final java.util.function.Consumer<File> previewReady;
    private volatile boolean acceptsTasks;
    private String pendingTask;
    private String pendingFile;

    private ScheduledFuture<?> next;
    private volatile boolean active;
    private volatile int generation;
    private Endpoint endpoint;
    private byte[] secret;
    private boolean linked;
    private long cpuAt, cpuConsumed;
    private Double cpuPercent;

    AutoLink(Context context, Button connectButton, TextView status, NodeEngines engines, TextView activity, TextView resources, com.fabrica.autolink.Evolution evolution,
             java.util.function.Consumer<String> previewStarted, java.util.function.Consumer<File> previewReady) {
        this.context = context.getApplicationContext();
        this.preferences = context.getSharedPreferences("autolink", Context.MODE_PRIVATE);
        this.connectButton = connectButton;
        this.status = status;
        this.engines = engines;
        this.evolution = evolution;
        this.activity = activity;
        this.resources = resources;
        this.previewStarted = previewStarted;
        this.previewReady = previewReady;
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
        updateResources();
        if (preferences.contains("secret") || preferences.getBoolean("pairing_in_progress", false)) begin();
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

    void connect(Endpoint selected) {
        if (preferences.contains("secret")) return;
        if (selected != null) {
            SharedPreferences.Editor edit = preferences.edit().putString("pairing_address", PairingUi.address(selected))
                .putString("fingerprint", selected.fingerprint).putBoolean("pairing_in_progress", true);
            if (!selected.fingerprint.equals(preferences.getString("fingerprint", ""))) edit.remove("renew");
            edit.apply();
        }
        begin();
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
                secret = linked ? LanLink.unseal(preferences.getString("secret", "")) : PairingUi.identity(preferences);
            } catch (Exception error) {
                show(session, "No se pudo leer la vinculación. Pulsa Conectar para olvidarla.", true);
                return;
            }
            if (!linked) preferences.edit().putBoolean("pairing_in_progress", true).apply();
            String address = preferences.getString("pairing_address", "");
            endpoint = address.isEmpty() ? null : PairingUi.endpoint(address);
            attempt(session);
        }, 0, TimeUnit.SECONDS);
    }

    private boolean current(int session) {
        return active && session == generation;
    }

    private void attempt(int session) {
        if (!current(session)) return;
        try {
            if (endpoint == null) {
                String pin = preferences.getString("fingerprint", "");
                endpoint = LanLink.discover(pin);
            }
            String trustedFingerprint = preferences.getString("fingerprint", "");
            if (!trustedFingerprint.isEmpty() && !trustedFingerprint.equals(endpoint.fingerprint))
                throw new IOException("La identidad de la centralita no coincide con la vinculación guardada");
            JSONObject data = contact(endpoint, "");
            if (!current(session)) return;
            if ("offered".equals(data.getString("status"))) {
                preferences.edit().putString("fingerprint", endpoint.fingerprint)
                    .putString("pairing_address", PairingUi.address(endpoint)).apply();
                data = contact(endpoint, data.getString("challenge"));
            }
            if (!current(session)) return;
            String state = data.getString("status");
            String challenge = data.optString("challenge");
            if ("connected".equals(state) || "maintenance".equals(state)) {
                if (!linked) {
                    if (!preferences.edit().putString("secret", LanLink.seal(secret))
                            .putString("fingerprint", endpoint.fingerprint)
                            .putString("pairing_address", PairingUi.address(endpoint))
                            .remove("pairing_in_progress").remove("renew").commit()) {
                        throw new IOException("No se pudo guardar la vinculación");
                    }
                    linked = true;
                }
                if ("maintenance".equals(state)) {
                    show(session, "Vinculado. Autorización de producción pendiente en SENTINEL.", true);
                    schedule(session, 8);
                    return;
                }
                show(session, "● Conectado a la centralita", true);
                updateResources();
                evolution.connected(endpoint, LanLink.hex(secret));
                try {
                    exchangeWork(session);
                } catch (Exception failure) {
                    if (current(session)) work("Orden pendiente de confirmación o servicio de tareas no disponible.");
                }
                schedule(session, acceptsTasks ? 8 : 20);
            } else if ("pending".equals(state) && !linked) {
                preferences.edit().putString("fingerprint", endpoint.fingerprint)
                    .putString("pairing_address", PairingUi.address(endpoint)).remove("renew").apply();
                String code = challenge.isEmpty() ? confirmationCode(secret, endpoint.fingerprint)
                    : PairingUi.code(secret, endpoint.fingerprint, challenge, false);
                show(session, "Pendiente de aprobación · " + code
                    + (challenge.isEmpty() ? "" : " · " + PairingUi.time(data.optLong("remaining_ms"))), false);
                schedule(session, 2);
            } else if ("expired".equals(state) || "rejected".equals(state)) {
                preferences.edit().putString("renew", challenge).remove("pairing_in_progress").apply();
                show(session, "Solicitud " + ("expired".equals(state) ? "caducada" : "rechazada")
                    + ". Pulsa Conectar para renovar el código.", true);
            } else {
                preferences.edit().remove("pairing_in_progress").apply();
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

    void acceptTasks(boolean enabled) { acceptsTasks = enabled; }

    private void updateResources() {
        try {
            JSONObject data = telemetry();
            String thermal = android.os.Build.VERSION.SDK_INT >= 29
                ? (engines.thermalLimit() ? "Límite térmico activo" : "Límite térmico inactivo")
                : "Estado térmico no disponible";
            String summary = Runtime.getRuntime().availableProcessors() + " hilos CPU · CPU de la app " + metric(data, "app_cpu_percent", "%") + " · GPU no disponible"
                + "\nRAM libre " + metric(data, "ram_available_mb", " MiB") + " · disco " + metric(data, "disk_free_gb", " GiB")
                + "\nBatería " + metric(data, "battery_percent", "%") + " · " + metric(data, "battery_temperature_c", " °C")
                + "\nRed ↓ " + metric(data, "network_rx_bytes", " B") + "  ↑ " + metric(data, "network_tx_bytes", " B")
                + "\n" + thermal;
            ui.post(() -> { if (active) resources.setText(summary); });
        } catch (Exception ignored) {
            ui.post(() -> { if (active) resources.setText("Telemetría no disponible."); });
        }
    }

    private static String metric(JSONObject data, String key, String unit) {
        return data.has(key) ? data.optString(key) + unit : "No disponible";
    }

    private void work(String message) { ui.post(() -> { if (active) activity.setText(message); }); }

    private void exchangeWork(int session) throws Exception {
        if (pendingFile != null) {
            try {
                json("POST", "/tasks/" + pendingTask + "/complete", new JSONObject().put("file_id", pendingFile));
                work("Resultado confirmado por GENESIS.");
            } catch (ApiError error) {
                if (error.code != 409) throw error;
                work("La asignación del resultado ya no está disponible.");
            }
            pendingFile = pendingTask = null;
        }
        org.json.JSONArray capabilities = engines.capabilities(acceptsTasks && !evolution.held());
        JSONObject profile = json("POST", "/profile", new JSONObject().put("capabilities", capabilities));
        if (capabilities.length() == 0) return;
        if (!engines.reserve()) return;
        try {
            if (!current(session) || !acceptsTasks || evolution.held()) return;
            JSONObject task = json("GET", "/tasks/next", null).optJSONObject("task");
            if (task == null) {
                work("Disponible · " + profile.optJSONArray("departments"));
                return;
            }
            String id = task.getString("task_id");
            File result = null;
            boolean computed = false;
            try {
                String kind = task.getString("kind");
                work("Procesando " + kind);
                ui.post(() -> previewStarted.accept(kind + " · " + id + "\nAún no hay un avance disponible"));
                result = engines.execute(kind, task.getJSONObject("payload").getString("instruction"));
                cachePreview(result);
                computed = true;
                if (!current(session)) return;
                pendingFile = upload(id, result, session);
                pendingTask = id;
                json("POST", "/tasks/" + id + "/complete", new JSONObject().put("file_id", pendingFile));
                pendingFile = pendingTask = null;
                work("Resultado confirmado por GENESIS.");
            } catch (Exception failure) {
                if (!computed && current(session)) json("POST", "/tasks/" + id + "/fail", null);
                throw failure;
            } finally {
                if (result != null) result.delete();
            }
        } finally {
            engines.release();
        }
    }

    private void cachePreview(File result) {
        File cached = null;
        try {
            String name = result.getName();
            cached = File.createTempFile("genesis-node-preview-", name.substring(name.lastIndexOf('.')), context.getCacheDir());
            java.nio.file.Files.copy(result.toPath(), cached.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            File ready = cached;
            ui.post(() -> previewReady.accept(ready));
        } catch (java.io.IOException | RuntimeException error) {
            if (cached != null) cached.delete();
        }
    }

    private HttpsURLConnection agent(String method, String path) throws Exception {
        HttpsURLConnection connection = LanLink.open(endpoint, "/api/node/v2" + path);
        connection.setRequestMethod(method);
        connection.setRequestProperty("Authorization", "Bearer " + LanLink.hex(secret));
        connection.setReadTimeout(15000);
        return connection;
    }

    private JSONObject json(String method, String path, JSONObject body) throws Exception {
        HttpsURLConnection connection = agent(method, path);
        try {
            if (body != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                try (OutputStream out = connection.getOutputStream()) {
                    out.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            return response(connection);
        } finally {
            connection.disconnect();
        }
    }

    private static JSONObject response(HttpsURLConnection connection) throws Exception {
        int code = connection.getResponseCode();
        if (code >= 300) throw new ApiError(code);
        try (InputStream input = connection.getInputStream()) {
            ByteArrayOutputStream data = new ByteArrayOutputStream();
            byte[] chunk = new byte[2048];
            for (int count; (count = input.read(chunk)) != -1;) {
                if (data.size() + count > 32768) throw new IOException("Respuesta demasiado larga.");
                data.write(chunk, 0, count);
            }
            return new JSONObject(new String(data.toByteArray(), StandardCharsets.UTF_8));
        }
    }

    private String upload(String id, File file, int session) throws Exception {
        HttpsURLConnection connection = agent("PUT", "/tasks/" + id + "/file?filename=" + file.getName());
        connection.setDoOutput(true);
        connection.setFixedLengthStreamingMode(file.length());
        connection.setRequestProperty("Content-Type","application/octet-stream");
        try {
            try (InputStream input = new FileInputStream(file); OutputStream out = connection.getOutputStream()) {
                copyWithProgress(input, out, file.length(), "Enviando", session, null);
            }
            return response(connection).getString("file_id");
        } finally {
            connection.disconnect();
        }
    }

    void download(Uri destination) {
        int session = generation;
        network.execute(() -> {
            if (!current(session) || !linked || endpoint == null) {
                work("Vincula NODE antes de descargar MASTER.");
                return;
            }
            File staging = null;
            HttpsURLConnection connection = null;
            try {
                connection = agent("GET", "/master-apk");
                int code = connection.getResponseCode();
                if (code != 200) throw new ApiError(code);
                String expected = connection.getHeaderField("X-APK-SHA256");
                if (expected == null || !expected.matches("[0-9a-f]{64}")) throw new IOException("Falta la huella del APK.");
                staging = File.createTempFile("master", ".apk", context.getCacheDir());
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                try (InputStream input = connection.getInputStream(); OutputStream out = new FileOutputStream(staging)) {
                    copyWithProgress(input, out, connection.getContentLengthLong(), "Recibiendo APK", session, digest);
                }
                if (!expected.equals(LanLink.hex(digest.digest()))) throw new IOException("La huella del APK no coincide.");
                try (InputStream input = new FileInputStream(staging);
                     OutputStream out = context.getContentResolver().openOutputStream(destination, "w")) {
                    if (out == null) throw new IOException("No se pudo guardar el archivo.");
                    copyWithProgress(input, out, staging.length(), "Guardando APK", session, null);
                }
                work("APK de MASTER verificado y guardado.");
            } catch (Exception failure) {
                work(failure instanceof ApiError && ((ApiError)failure).code == 404
                    ? "El administrador aún no publicó un APK autorizado." : "No se pudo descargar el APK de MASTER.");
            } finally {
                if (staging != null) staging.delete();
                if (connection != null) connection.disconnect();
            }
        });
    }

    private void copyWithProgress(InputStream input, OutputStream output, long size, String label,
                                  int session, MessageDigest digest) throws Exception {
        byte[] buffer = new byte[65536];
        long moved = 0, last = 0;
        for (int count; (count = input.read(buffer)) != -1;) {
            if (!current(session)) throw new InterruptedException();
            output.write(buffer, 0, count);
            if (digest != null) digest.update(buffer, 0, count);
            moved += count;
            long now = SystemClock.elapsedRealtime();
            if (now - last >= 300 || moved == size) {
                work(label + " · " + moved + (size > 0 ? " / " + size : "") + " B");
                last = now;
            }
        }
        if (size >= 0 && moved != size) throw new IOException("Transferencia incompleta.");
    }

    private static final class ApiError extends IOException {
        final int code;
        ApiError(int code) { super("HTTP " + code); this.code = code; }
    }

    private synchronized JSONObject telemetry() throws Exception {
        JSONObject data = new JSONObject();
        long now = SystemClock.elapsedRealtime();
        long consumed = android.os.Process.getElapsedCpuTime();
        if (cpuAt != 0 && now - cpuAt >= 1000) {
            cpuPercent = Math.min(100.0, 100.0 * (consumed - cpuConsumed)
                / ((now - cpuAt) * Runtime.getRuntime().availableProcessors()));
        }
        if (cpuAt == 0 || now - cpuAt >= 1000) {
            cpuAt = now;
            cpuConsumed = consumed;
        }
        if (cpuPercent != null) data.put("app_cpu_percent", cpuPercent);
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        if (manager != null) {
            ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
            manager.getMemoryInfo(memory);
            data.put("ram_available_mb", memory.availMem / 1048576);
            data.put("ram_used_mb", (memory.totalMem - memory.availMem) / 1048576);
        }
        StatFs disk = new StatFs(context.getFilesDir().getAbsolutePath());
        data.put("disk_free_gb", disk.getAvailableBytes() / 1073741824.0);
        Intent battery = context.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (battery != null) {
            int level = battery.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = battery.getIntExtra(BatteryManager.EXTRA_SCALE, 0);
            if (level >= 0 && scale > 0) data.put("battery_percent", 100.0 * level / scale);
            if (battery.hasExtra(BatteryManager.EXTRA_TEMPERATURE)) {
                data.put("battery_temperature_c", battery.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0);
            }
        }
        long received = TrafficStats.getTotalRxBytes();
        long sent = TrafficStats.getTotalTxBytes();
        if (received >= 0) data.put("network_rx_bytes", received);
        if (sent >= 0) data.put("network_tx_bytes", sent);
        return data;
    }

    private JSONObject contact(Endpoint endpoint, String activation) throws Exception {
        HttpsURLConnection connection = LanLink.open(endpoint, "/api/autolink/connect");
        connection.setRequestMethod("POST");
        connection.setRequestProperty("Authorization", "Bearer " + LanLink.hex(secret));
        connection.setRequestProperty("Content-Type", "application/json");
        connection.setDoOutput(true);
        String model = "Android · " + Build.MODEL;
        JSONObject payload = new JSONObject().put("name", model.substring(0, Math.min(model.length(), 80)))
            .put("enroll", !linked).put("telemetry", linked ? telemetry() : new JSONObject()).put("protocol", 3);
        if (!activation.isEmpty()) payload.put("activate", activation);
        else if (!linked) {
            String renewal = preferences.getString("renew", "");
            if (!renewal.isEmpty()) payload.put("renew", renewal);
        }
        byte[] body = payload.toString().getBytes(StandardCharsets.UTF_8);
        connection.setFixedLengthStreamingMode(body.length);
        try {
            try (java.io.OutputStream output = connection.getOutputStream()) {
                output.write(body);
            }
            int code = connection.getResponseCode();
            if (code == 403 && linked) return new JSONObject().put("status", "revoked");
            if (code != 200) throw new IOException("HTTP " + code);
            try (InputStream input = connection.getInputStream()) {
                ByteArrayOutputStream response = new ByteArrayOutputStream();
                byte[] buffer = new byte[512];
                for (int count; (count = input.read(buffer)) != -1;) {
                    if (response.size() + count > 2048) throw new IOException("Respuesta demasiado larga");
                    response.write(buffer, 0, count);
                }
                return new JSONObject(new String(response.toByteArray(), StandardCharsets.UTF_8));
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
