package com.fabrica.masterstudio;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;

import com.fabrica.autolink.LanLink;
import com.fabrica.autolink.LanLink.Endpoint;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;

final class MasterLink {
    interface Listener {
        void updated(String status, boolean searching);
    }

    private final SharedPreferences preferences;
    private final Listener listener;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Runnable tick = this::attempt;
    private boolean active;
    private int generation;
    private byte[] enrollmentSecret;
    private long deadline;
    private String pendingPin = "";
    private String confirmationCode = "";
    private String expectedServerProof = "";
    private Endpoint candidate;
    private Endpoint connectedEndpoint;
    private String token = "";

    MasterLink(Context context, Listener listener) {
        this.preferences = context.getSharedPreferences("master_autolink", Context.MODE_PRIVATE);
        this.listener = listener;
    }

    boolean hasCredential() {
        return preferences.contains("credential");
    }

    boolean searching() {
        return enrollmentSecret != null;
    }

    void start() {
        active = true;
        if (hasCredential() || searching()) schedule(0);
    }

    void stop() {
        active = false;
        generation++;
        ui.removeCallbacks(tick);
    }

    void close() {
        stop();
        io.shutdownNow();
    }

    void connect() {
        if (searching()) return;
        enrollmentSecret = LanLink.randomBytes(32);
        deadline = SystemClock.elapsedRealtime() + 300_000;
        listener.updated("Buscando la centralita en la LAN…", true);
        schedule(0);
    }

    void forget() {
        generation++;
        ui.removeCallbacks(tick);
        preferences.edit().remove("credential").apply();
        token = "";
        connectedEndpoint = null;
        clearRequest();
        listener.updated("Pulsa Conectar para vincular MASTER.", false);
    }

    private void clearRequest() {
        enrollmentSecret = null;
        pendingPin = "";
        confirmationCode = "";
        expectedServerProof = "";
        candidate = null;
    }

    Endpoint endpoint() {
        return connectedEndpoint;
    }

    String token() {
        return token;
    }

    private void schedule(long delay) {
        ui.removeCallbacks(tick);
        if (active) ui.postDelayed(tick, delay);
    }

    private boolean current(int attempt) {
        return active && attempt == generation;
    }

    private void attempt() {
        if (!active) return;
        int session = generation;
        String saved = preferences.getString("credential", "");
        if (!saved.isEmpty()) {
            Endpoint last = connectedEndpoint;
            io.execute(() -> reconnect(session, saved, last));
            return;
        }
        if (!searching()) return;
        if (SystemClock.elapsedRealtime() >= deadline) {
            clearRequest();
            listener.updated("La solicitud caducó. Pulsa Conectar para intentarlo de nuevo.", false);
            return;
        }
        Endpoint previous = candidate;
        String pin = pendingPin, proof = expectedServerProof;
        byte[] secret = enrollmentSecret;
        io.execute(() -> enroll(session, previous, pin, proof, secret));
    }

    private void reconnect(int session, String saved, Endpoint last) {
        try {
            JSONObject credentials = new JSONObject(new String(LanLink.unseal(saved), StandardCharsets.UTF_8));
            String pin = credentials.getString("pin");
            String credential = credentials.getString("token");
            Endpoint endpoint = last == null ? LanLink.discover(pin) : last;
            JSONObject identity = exchange(endpoint, "/master/api/session", credential, null);
            if (!"master".equals(identity.getString("role"))) throw new IOException("Rol inválido");
            ui.post(() -> {
                if (!current(session)) return;
                boolean changed = connectedEndpoint != endpoint;
                connectedEndpoint = endpoint;
                token = credential;
                if (changed) listener.updated("● CONECTADO", false);
                schedule(10_000);
            });
        } catch (Rejected denied) {
            ui.post(() -> {
                if (!current(session)) return;
                connectedEndpoint = null;
                token = "";
                listener.updated("Autorización revocada. Puedes olvidar la vinculación en Ajustes.", false);
            });
        } catch (Exception unavailable) {
            ui.post(() -> {
                if (!current(session)) return;
                connectedEndpoint = null;
                token = "";
                listener.updated("Reconectando con la centralita…", false);
                schedule(5000);
            });
        }
    }

    private void enroll(int session, Endpoint previous, String pin, String expectedProof, byte[] secret) {
        try {
            Endpoint endpoint = previous == null ? LanLink.discover(pin) : previous;
            String name = "MASTER · " + Build.MODEL;
            JSONObject data = exchange(endpoint, "/api/autolink/master/connect", LanLink.hex(secret),
                    new JSONObject().put("name", name.substring(0, Math.min(80, name.length()))));
            if ("pending".equals(data.getString("status"))) {
                String code = confirmationCode(secret, endpoint.fingerprint);
                String proof = data.getString("approval_commitment");
                ui.post(() -> {
                    if (!current(session)) return;
                    candidate = endpoint;
                    pendingPin = endpoint.fingerprint;
                    confirmationCode = code;
                    expectedServerProof = proof;
                    listener.updated("En el panel de Kali, autoriza MASTER con el código " + code, true);
                    schedule(2500);
                });
                return;
            }
            String proof = data.getString("approval_proof");
            if (expectedProof.isEmpty() || !expectedProof.equals(LanLink.hex(LanLink.hash(LanLink.unhex(proof))))) {
                throw new IOException("La aprobación no corresponde a esta solicitud");
            }
            String issuedToken = data.getString("token");
            JSONObject identity = exchange(endpoint, "/master/api/session", issuedToken, null);
            if (!"master".equals(identity.getString("role"))) throw new IOException("Rol inválido");
            byte[] credentials = new JSONObject().put("pin", endpoint.fingerprint).put("token", issuedToken)
                    .toString().getBytes(StandardCharsets.UTF_8);
            String encrypted = LanLink.seal(credentials);
            ui.post(() -> {
                if (!current(session)) return;
                if (!preferences.edit().putString("credential", encrypted).commit()) {
                    listener.updated("No se pudo guardar la credencial. Reintentando…", true);
                    schedule(3000);
                    return;
                }
                clearRequest();
                connectedEndpoint = endpoint;
                token = issuedToken;
                listener.updated("● CONECTADO", false);
                schedule(10_000);
            });
        } catch (Rejected denied) {
            ui.post(() -> {
                if (!current(session)) return;
                clearRequest();
                listener.updated("La solicitud fue rechazada. Pulsa Conectar para volver a intentarlo.", false);
            });
        } catch (Exception unavailable) {
            ui.post(() -> {
                if (!current(session)) return;
                candidate = null;
                listener.updated(confirmationCode.isEmpty() ? "Buscando la centralita en la LAN…" :
                        "Reconectando. Código para el panel de Kali: " + confirmationCode, true);
                schedule(3500);
            });
        }
    }

    static String confirmationCode(byte[] secret, String fingerprint) throws Exception {
        byte[] prefix = "MASTER:".getBytes(StandardCharsets.US_ASCII);
        ByteBuffer material = ByteBuffer.allocate(prefix.length + 64);
        material.put(prefix).put(secret).put(LanLink.unhex(fingerprint));
        long number = Integer.toUnsignedLong(ByteBuffer.wrap(LanLink.hash(material.array())).getInt());
        return String.format(Locale.ROOT, "%08d", number % 100_000_000);
    }

    private static JSONObject exchange(Endpoint endpoint, String path, String token, JSONObject body)
            throws Exception {
        HttpsURLConnection connection = LanLink.open(endpoint, path);
        try {
            connection.setRequestProperty("Authorization", "Bearer " + token);
            connection.setRequestProperty("Accept", "application/json");
            if (body != null) {
                connection.setRequestMethod("POST");
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                connection.setFixedLengthStreamingMode(bytes.length);
                try (OutputStream output = connection.getOutputStream()) {
                    output.write(bytes);
                }
            }
            int code = connection.getResponseCode();
            if (code == 401 || code == 403) throw new Rejected();
            if (code != 200) throw new IOException("HTTP " + code);
            try (InputStream input = connection.getInputStream()) {
                ByteArrayOutputStream buffer = new ByteArrayOutputStream();
                byte[] chunk = new byte[512];
                for (int count; (count = input.read(chunk)) != -1;) {
                    if (buffer.size() + count > 4096) throw new IOException("Respuesta demasiado larga");
                    buffer.write(chunk, 0, count);
                }
                return new JSONObject(new String(buffer.toByteArray(), StandardCharsets.UTF_8));
            }
        } finally {
            connection.disconnect();
        }
    }

    private static final class Rejected extends IOException {}
}
