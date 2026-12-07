package com.fabrica.genesisnode;

import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.widget.Button;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Collections;
import java.util.Locale;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.ScheduledFuture;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

final class AutoLink {
    private static final String QUERY = "GENESIS_AUTOLINK_2";
    private static final int DISCOVERY_PORT = 38421;
    private static final SecureRandom RANDOM = new SecureRandom();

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
                secret = linked ? readSecret() : randomBytes(32);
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
                endpoint = discover(pin);
            }
            String state = contact(endpoint);
            if (!current(session)) return;
            if ("connected".equals(state)) {
                if (!linked) {
                    if (!preferences.edit().putString("secret", protectSecret(secret))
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
                endpoint = discover(pin);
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

    private static Endpoint discover(String pin) throws IOException {
        byte[] prefix = QUERY.getBytes(StandardCharsets.US_ASCII);
        byte[] challenge = Arrays.copyOf(prefix, prefix.length + 16);
        System.arraycopy(randomBytes(16), 0, challenge, prefix.length, 16);
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.setBroadcast(true);
            for (NetworkInterface network : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                for (InterfaceAddress address : network.getInterfaceAddresses()) {
                    InetAddress broadcast = address.getBroadcast();
                    if (broadcast != null) sendDiscovery(socket, challenge, broadcast);
                }
            }
            sendDiscovery(socket, challenge, InetAddress.getByName("255.255.255.255"));
            long until = SystemClock.elapsedRealtime() + 1800;
            while (SystemClock.elapsedRealtime() < until) {
                socket.setSoTimeout((int) Math.max(1, until - SystemClock.elapsedRealtime()));
                DatagramPacket reply = new DatagramPacket(new byte[128], 128);
                socket.receive(reply);
                byte[] bytes = reply.getData();
                if (reply.getPort() != DISCOVERY_PORT || reply.getLength() <= challenge.length ||
                        !Arrays.equals(challenge, Arrays.copyOf(bytes, challenge.length))) continue;
                String[] fields = new String(bytes, challenge.length,
                        reply.getLength() - challenge.length, StandardCharsets.US_ASCII).split(" ");
                if (fields.length != 2 || !fields[0].matches("[0-9]{1,5}") ||
                        !fields[1].matches("[0-9a-f]{64}") || (!pin.isEmpty() && !pin.equals(fields[1]))) continue;
                int port = Integer.parseInt(fields[0]);
                if (port > 0 && port <= 65535) return new Endpoint(reply.getAddress().getHostAddress(), port, fields[1]);
            }
        }
        throw new SocketTimeoutException("Centralita no encontrada");
    }

    private static void sendDiscovery(DatagramSocket socket, byte[] challenge, InetAddress address) {
        try {
            socket.send(new DatagramPacket(challenge, challenge.length, address, DISCOVERY_PORT));
        } catch (IOException ignored) {
            // Some interfaces block broadcast. Continue with the remaining interfaces.
        }
    }

    private String contact(Endpoint endpoint) throws Exception {
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(null, new TrustManager[]{new X509TrustManager() {
            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }

            @Override public void checkClientTrusted(X509Certificate[] chain, String authType)
                    throws CertificateException {
                throw new CertificateException("Certificado de cliente inesperado");
            }

            @Override public void checkServerTrusted(X509Certificate[] chain, String authType)
                    throws CertificateException {
                try {
                    if (chain.length > 0 && endpoint.fingerprint.equals(hex(hash(chain[0].getEncoded())))) {
                        chain[0].checkValidity();
                        return;
                    }
                    throw new CertificateException("La identidad de la centralita ha cambiado");
                } catch (java.security.GeneralSecurityException error) {
                    throw new CertificateException(error);
                }
            }
        }}, null);
        URL url = new URL("https", endpoint.host, endpoint.port, "/api/autolink/connect");
        HttpsURLConnection connection = (HttpsURLConnection) url.openConnection();
        connection.setSSLSocketFactory(tls.getSocketFactory());
        // The TLS trust manager verifies the exact certificate, including after a DHCP address change.
        connection.setHostnameVerifier((host, session) -> endpoint.host.equals(host));
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(2500);
        connection.setReadTimeout(3500);
        connection.setRequestMethod("POST");
        connection.setRequestProperty("Authorization", "Bearer " + hex(secret));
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

    private static SecretKey storageKey() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        String alias = "genesis-autolink";
        SecretKey existing = (SecretKey) store.getKey(alias, null);
        if (existing != null) return existing;
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(alias,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build());
        return generator.generateKey();
    }

    private static String protectSecret(byte[] secret) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, storageKey());
        return Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP) + "." +
                Base64.encodeToString(cipher.doFinal(secret), Base64.NO_WRAP);
    }

    private byte[] readSecret() throws Exception {
        String[] parts = preferences.getString("secret", "").split("[.]");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, storageKey(),
                new GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)));
        return cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP));
    }

    private static String confirmationCode(byte[] secret, String fingerprint) throws Exception {
        byte[] material = Arrays.copyOf(secret, 64);
        System.arraycopy(unhex(fingerprint), 0, material, 32, 32);
        long value = java.nio.ByteBuffer.wrap(hash(material)).getInt() & 0xffffffffL;
        return String.format(Locale.ROOT, "%08d", value % 100_000_000);
    }

    private static byte[] hash(byte[] value) throws java.security.NoSuchAlgorithmException {
        return MessageDigest.getInstance("SHA-256").digest(value);
    }

    private static byte[] randomBytes(int size) {
        byte[] bytes = new byte[size];
        RANDOM.nextBytes(bytes);
        return bytes;
    }

    private static String hex(byte[] value) {
        StringBuilder text = new StringBuilder(value.length * 2);
        for (byte item : value) {
            text.append(Character.forDigit((item & 255) >>> 4, 16));
            text.append(Character.forDigit(item & 15, 16));
        }
        return text.toString();
    }

    private static byte[] unhex(String value) {
        byte[] bytes = new byte[value.length() / 2];
        for (int i = 0; i < bytes.length; i++) {
            bytes[i] = (byte) Integer.parseInt(value.substring(2 * i, 2 * i + 2), 16);
        }
        return bytes;
    }

    private static final class Endpoint {
        final String host;
        final int port;
        final String fingerprint;

        Endpoint(String host, int port, String fingerprint) {
            this.host = host;
            this.port = port;
            this.fingerprint = fingerprint;
        }
    }
}
