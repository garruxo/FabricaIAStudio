package com.fabrica.autolink;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;

import java.net.URI;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.function.Consumer;

public final class PairingUi {
    private PairingUi() {}

    public static void methods(Activity context, Runnable discovery, Consumer<LanLink.Endpoint> connect) {
        new AlertDialog.Builder(context).setTitle("Vincular con AutoLink")
            .setItems(new String[]{"Descubrir en la LAN","Escanear QR de Kali","Dirección IP manual"}, (dialog, selected) -> {
                if (selected == 0) discovery.run();
                if (selected == 1) new IntentIntegrator(context).setDesiredBarcodeFormats(IntentIntegrator.QR_CODE)
                    .setPrompt("Escanea el código QR de Neural Core").setBeepEnabled(false).initiateScan();
                if (selected == 2) manual(context, connect);
            }).show();
    }

    private static void manual(Activity context, Consumer<LanLink.Endpoint> connect) {
        LinearLayout form = new LinearLayout(context);
        form.setOrientation(LinearLayout.VERTICAL);
        EditText address = new EditText(context), pin = new EditText(context);
        address.setHint("192.168.1.20:8443");
        pin.setHint("Huella SHA-256 mostrada en Kali");
        form.addView(address);
        form.addView(pin);
        new AlertDialog.Builder(context).setTitle("Dirección de CENTRAL").setView(form)
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("Conectar", (dialog, which) -> {
                String host = address.getText().toString().trim();
                accept(context, "https://" + host + "#" + pin.getText().toString().trim(), connect);
            }).show();
    }

    public static boolean result(Activity context, int request, int code, Intent data, Consumer<LanLink.Endpoint> connect) {
        IntentResult value = IntentIntegrator.parseActivityResult(request, code, data);
        if (value == null) return false;
        if (value.getContents() != null) accept(context, value.getContents(), connect);
        return true;
    }

    private static void accept(Activity context, String input, Consumer<LanLink.Endpoint> connect) {
        LanLink.Endpoint endpoint;
        try {
            endpoint = endpoint(input);
        } catch (Exception failure) {
            Toast.makeText(context, "Dirección o huella de CENTRAL no válida", Toast.LENGTH_LONG).show();
            return;
        }
        connect.accept(endpoint);
    }

    public static LanLink.Endpoint endpoint(String value) {
        URI uri = URI.create(value);
        int port = uri.getPort() < 0 ? 8443 : uri.getPort();
        if (!"https".equals(uri.getScheme()) || uri.getRawUserInfo() != null || uri.getRawQuery() != null
                || !uri.getRawPath().isEmpty() || uri.getHost() == null || uri.getFragment() == null
                || !uri.getFragment().matches("[a-fA-F0-9]{64}") || port < 1 || port > 65535)
            throw new IllegalArgumentException("Dirección no válida");
        return new LanLink.Endpoint(uri.getHost(), port, uri.getFragment().toLowerCase(Locale.ROOT));
    }

    public static String address(LanLink.Endpoint endpoint) {
        return "https://" + endpoint.host + ":" + endpoint.port + "#" + endpoint.fingerprint;
    }

    public static byte[] identity(SharedPreferences preferences) throws Exception {
        String stored = preferences.getString("pairing_identity", "");
        if (!stored.isEmpty()) return LanLink.unseal(stored);
        byte[] value = LanLink.randomBytes(32);
        if (!preferences.edit().putString("pairing_identity", LanLink.seal(value)).commit())
            throw new IllegalStateException("No se pudo guardar la identidad");
        return value;
    }

    public static String code(byte[] secret, String fingerprint, String nonce, boolean master) throws Exception {
        byte[] prefix = master ? "MASTER:".getBytes(StandardCharsets.US_ASCII) : new byte[0];
        ByteBuffer bytes = ByteBuffer.allocate(prefix.length + 80);
        bytes.put(prefix).put(secret).put(LanLink.unhex(fingerprint)).put(LanLink.unhex(nonce));
        long value = Integer.toUnsignedLong(ByteBuffer.wrap(LanLink.hash(bytes.array())).getInt());
        return String.format(Locale.ROOT, "%08d", value % 100_000_000);
    }

    public static String time(long millis) {
        long seconds = Math.max(0, (millis + 999) / 1000);
        return String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60);
    }
}
