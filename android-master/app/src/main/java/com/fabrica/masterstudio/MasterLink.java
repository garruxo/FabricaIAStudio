package com.fabrica.masterstudio;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import com.fabrica.autolink.PairingUi;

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
    private volatile boolean active;
    private volatile int generation;
    private byte[] enrollmentSecret;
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
        else if (preferences.getBoolean("pairing_in_progress", false)) connect(null);
    }

    void stop() {
        active = false;
        generation++;
        ui.removeCallbacks(tick);
        connectedEndpoint = null;
        token = "";
    }

    void close() {
        stop();
        io.shutdownNow();
    }

    void connect() { connect(null); }

    void connect(Endpoint selected) {
        if (hasCredential() || (searching() && selected == null)) return;
        try {
            enrollmentSecret = PairingUi.identity(preferences);
            if (selected != null) {
                generation++;
                if (!selected.fingerprint.equals(preferences.getString("pairing_pin", ""))) {
                    preferences.edit().remove("pairing_proof").remove("renew").apply();
                }
                preferences.edit().putString("pairing_address", PairingUi.address(selected))
                    .putString("pairing_pin", selected.fingerprint).apply();
            }
            String address = preferences.getString("pairing_address", "");
            candidate = address.isEmpty() ? null : PairingUi.endpoint(address);
            pendingPin = preferences.getString("pairing_pin", "");
            expectedServerProof = preferences.getString("pairing_proof", "");
            preferences.edit().putBoolean("pairing_in_progress", true).apply();
            listener.updated("Buscando la centralita en la LAN…", true);
            schedule(0);
        } catch (Exception failure) {
            clearRequest();
            listener.updated("No se pudo leer la identidad de AutoLink.", false);
        }
    }

    void forget() {
        generation++;
        ui.removeCallbacks(tick);
        preferences.edit().clear().apply();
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
            String address = preferences.getString("last_address", "");
            Endpoint endpoint = last;
            if (endpoint == null && !address.isEmpty()) {
                Endpoint cached = PairingUi.endpoint(address);
                if (pin.equals(cached.fingerprint)) {
                    try {
                        exchange(cached, "/master/api/session", credential, null);
                        endpoint = cached;
                    } catch (Rejected denied) {
                        throw denied;
                    } catch (Exception unavailable) {
                        // Discover again if CENTRAL changed its address.
                    }
                }
            }
            if (endpoint == null) endpoint = LanLink.discover(pin);
            if (!pin.equals(endpoint.fingerprint)) throw new IOException("Identidad de centralita incorrecta");
            Endpoint verified = endpoint;
            JSONObject identity = exchange(endpoint, "/master/api/session", credential, null);
            if (!"master".equals(identity.getString("role"))) throw new IOException("Rol inválido");
            ui.post(() -> {
                if (!current(session)) return;
                boolean changed = connectedEndpoint != verified;
                connectedEndpoint = verified;
                token = credential;
                preferences.edit().putString("last_address", PairingUi.address(verified)).apply();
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
            Endpoint endpoint = previous;
            if (endpoint == null) {
                try {
                    endpoint = LanLink.discover(pin);
                } catch (IOException unavailable) {
                    endpoint = PairingUi.endpoint(preferences.getString("pairing_address", ""));
                }
            }
            enrollAt(session, endpoint, expectedProof, secret);
        } catch (Rejected denied) {
            ui.post(() -> {
                if (!current(session)) return;
                clearRequest();
                preferences.edit().remove("pairing_in_progress").apply();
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

    private void enrollAt(int session, Endpoint endpoint, String expectedProof, byte[] secret) throws Exception {
        String name = "MASTER · " + Build.MODEL;
        JSONObject body = new JSONObject().put("name", name.substring(0, Math.min(80, name.length())))
                .put("protocol", 3);
        String renewal = preferences.getString("renew", "");
        if (!renewal.isEmpty()) body.put("renew", renewal);
        JSONObject data = exchange(endpoint, "/api/autolink/master/connect", LanLink.hex(secret), body);
        if (!current(session)) return;
        if ("offered".equals(data.getString("status"))) {
            preferences.edit().putString("pairing_pin", endpoint.fingerprint)
                .putString("pairing_address", PairingUi.address(endpoint))
                .putString("pairing_proof", data.getString("approval_commitment")).commit();
            body.remove("renew");
            body.put("activate", data.getString("challenge"));
            data = exchange(endpoint, "/api/autolink/master/connect", LanLink.hex(secret), body);
        }
        String state = data.getString("status");
        String challenge = data.optString("challenge");
        if ("expired".equals(state) || "rejected".equals(state)) {
            ui.post(() -> {
                if (!current(session)) return;
                preferences.edit().putString("renew", challenge).remove("pairing_in_progress").apply();
                clearRequest();
                listener.updated("Solicitud " + ("expired".equals(state) ? "caducada" : "rechazada")
                    + ". Pulsa Conectar para renovar el código.", false);
            });
            return;
        }
        if ("pending".equals(state)) {
            String code = challenge.isEmpty() ? confirmationCode(secret, endpoint.fingerprint)
                : PairingUi.code(secret, endpoint.fingerprint, challenge, true);
            String proof = data.getString("approval_commitment");
            long remaining = data.optLong("remaining_ms");
            ui.post(() -> {
                if (!current(session)) return;
                preferences.edit().putString("pairing_pin", endpoint.fingerprint)
                    .putString("pairing_address", PairingUi.address(endpoint))
                    .putString("pairing_proof", proof).remove("renew").apply();
                candidate = endpoint;
                pendingPin = endpoint.fingerprint;
                confirmationCode = code;
                expectedServerProof = proof;
                listener.updated("Autoriza MASTER en Kali con el código " + code
                    + (challenge.isEmpty() ? "" : " · " + PairingUi.time(remaining)), true);
                schedule(2000);
            });
            return;
        }
        if (expectedProof.isEmpty()) expectedProof = preferences.getString("pairing_proof", "");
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
            if (!preferences.edit().putString("credential", encrypted)
                    .putString("last_address", PairingUi.address(endpoint)).remove("pairing_in_progress").commit()) {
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
