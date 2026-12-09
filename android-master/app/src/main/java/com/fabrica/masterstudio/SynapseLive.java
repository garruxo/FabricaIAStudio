package com.fabrica.masterstudio;

import android.os.Handler;
import android.os.Looper;

import com.fabrica.autolink.LanLink;
import com.fabrica.autolink.LanLink.Endpoint;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.concurrent.TimeUnit;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;

final class SynapseLive {
    interface Listener {
        void data(JSONObject update);
        void status(String text, boolean connected);
    }

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Listener listener;
    private final Runnable reconnect = this::open;
    private OkHttpClient client;
    private WebSocket socket;
    private Endpoint endpoint;
    private String credential;
    private int retry;
    private static final int MAX_UPDATE_CHARS = 1024 * 1024;

    SynapseLive(Listener listener) {
        this.listener = listener;
    }

    void start(Endpoint endpoint, String credential) {
        if (endpoint == null || credential == null || credential.isEmpty()) { stop(); return; }
        if (this.endpoint != null && socket != null && endpoint.host.equals(this.endpoint.host)
                && endpoint.port == this.endpoint.port && endpoint.fingerprint.equals(this.endpoint.fingerprint)
                && credential.equals(this.credential)) return;
        stop();
        this.endpoint = endpoint;
        this.credential = credential;
        open();
    }

    void stop() {
        ui.removeCallbacks(reconnect);
        if (socket != null) socket.cancel();
        if (client != null) {
            client.connectionPool().evictAll();
            client.dispatcher().executorService().shutdown();
        }
        client = null;
        socket = null;
        endpoint = null;
        credential = null;
        retry = 0;
    }

    private void open() {
        if (endpoint == null || socket != null) return;
        listener.status("SYNAPSE · Conectando", false);
        try {
            if (client == null) {
                Endpoint selected = endpoint;
                X509TrustManager trust = LanLink.trustManager(selected);
                SSLContext ssl = SSLContext.getInstance("TLS");
                ssl.init(null, new TrustManager[]{trust}, null);
                client = new OkHttpClient.Builder().sslSocketFactory(ssl.getSocketFactory(), trust)
                    .hostnameVerifier((host, session) -> selected.host.equals(host))
                    .followRedirects(false).followSslRedirects(false)
                    .connectTimeout(5, TimeUnit.SECONDS).pingInterval(20, TimeUnit.SECONDS).build();
            }
            Request request = new Request.Builder()
                .url("wss://" + endpoint.host + ":" + endpoint.port + "/api/synapse/live")
                .header("Authorization", "Bearer " + credential).build();
            socket = client.newWebSocket(request, new WebSocketListener() {
                @Override public void onOpen(WebSocket source, Response response) {
                    ui.post(() -> {
                        if (socket != source) return;
                        retry = 0;
                        listener.status("SYNAPSE · En directo", true);
                    });
                }

                @Override public void onMessage(WebSocket source, String text) {
                    if (text.length() > MAX_UPDATE_CHARS) {
                        source.cancel();
                        failed(source, false);
                        return;
                    }
                    try {
                        JSONObject update = new JSONObject(text);
                        ui.post(() -> { if (socket == source) listener.data(update); });
                    } catch (JSONException ignored) {
                        // Ignore messages outside the SYNAPSE protocol.
                    }
                }

                @Override public void onClosing(WebSocket source, int code, String reason) {
                    source.close(code, null);
                    failed(source, code == 1008);
                }

                @Override public void onFailure(WebSocket source, Throwable error, Response response) {
                    failed(source, response != null && (response.code() == 401 || response.code() == 403));
                }
            });
        } catch (Exception failure) {
            failed(null, false);
        }
    }

    private void failed(WebSocket source, boolean denied) {
        ui.post(() -> {
            if (socket != source || endpoint == null) return;
            socket = null;
            listener.status(denied ? "SYNAPSE · Autorización requerida" : "SYNAPSE · Reconectando", false);
            if (!denied) ui.postDelayed(reconnect, Math.min(30000, 1000L << Math.min(retry++, 5)));
        });
    }
}
