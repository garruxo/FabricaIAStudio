package com.fabrica.autolink;

import android.os.SystemClock;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.io.IOException;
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

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

public final class LanLink {
    private static final String QUERY = "GENESIS_AUTOLINK_2";
    private static final int DISCOVERY_PORT = 38421;
    private static final SecureRandom RANDOM = new SecureRandom();

    private LanLink() {}

    public static Endpoint discover(String pin) throws IOException {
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

    public static X509TrustManager trustManager(Endpoint endpoint) {
        return new X509TrustManager() {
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
        };
    }

    public static HttpsURLConnection open(Endpoint endpoint, String path) throws Exception {
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(null, new TrustManager[]{trustManager(endpoint)}, null);
        URL url = new URL("https", endpoint.host, endpoint.port, path);
        HttpsURLConnection connection = (HttpsURLConnection) url.openConnection();
        connection.setSSLSocketFactory(tls.getSocketFactory());
        // The TLS trust manager verifies the exact certificate, including after a DHCP address change.
        connection.setHostnameVerifier((host, session) -> endpoint.host.equals(host));
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(2500);
        connection.setReadTimeout(3500);
        return connection;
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

    public static String seal(byte[] secret) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, storageKey());
        return Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP) + "." +
                Base64.encodeToString(cipher.doFinal(secret), Base64.NO_WRAP);
    }

    public static byte[] unseal(String encrypted) throws Exception {
        String[] parts = encrypted.split("[.]");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, storageKey(),
                new GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)));
        return cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP));
    }

    public static byte[] hash(byte[] value) throws java.security.NoSuchAlgorithmException {
        return MessageDigest.getInstance("SHA-256").digest(value);
    }

    public static byte[] randomBytes(int size) {
        byte[] bytes = new byte[size];
        RANDOM.nextBytes(bytes);
        return bytes;
    }

    public static String hex(byte[] value) {
        StringBuilder text = new StringBuilder(value.length * 2);
        for (byte item : value) {
            text.append(Character.forDigit((item & 255) >>> 4, 16));
            text.append(Character.forDigit(item & 15, 16));
        }
        return text.toString();
    }

    public static byte[] unhex(String value) {
        byte[] bytes = new byte[value.length() / 2];
        for (int i = 0; i < bytes.length; i++) {
            bytes[i] = (byte) Integer.parseInt(value.substring(2 * i, 2 * i + 2), 16);
        }
        return bytes;
    }

    public static final class Endpoint {
        public final String host;
        public final int port;
        public final String fingerprint;

        Endpoint(String host, int port, String fingerprint) {
            this.host = host;
            this.port = port;
            this.fingerprint = fingerprint;
        }
    }
}
