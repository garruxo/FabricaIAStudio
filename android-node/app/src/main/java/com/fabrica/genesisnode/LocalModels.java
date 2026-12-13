package com.fabrica.genesisnode;

import android.app.ActivityManager;
import android.content.Context;
import android.os.StatFs;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.function.Consumer;

final class LocalModels {
    static final String SMALL = "qwen2.5:0.5b";
    static final String MEDIUM = "qwen2.5:1.5b";
    static final String LARGE = "qwen2.5:3b";
    private final Context context;

    LocalModels(Context context) { this.context = context; }

    String recommended() {
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        if (manager == null) return "";
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        manager.getMemoryInfo(memory);
        long disk = new StatFs(context.getFilesDir().getAbsolutePath()).getAvailableBytes() / 1048576;
        if (memory.totalMem / 1048576 >= 11000 && memory.availMem / 1048576 >= 4500 && disk >= 4000) return LARGE;
        if (memory.availMem / 1048576 >= 3000 && disk >= 2400) return MEDIUM;
        if (memory.availMem / 1048576 >= 1400 && disk >= 1000) return SMALL;
        return "";
    }

    String available() {
        String recommended = recommended();
        if (recommended.isEmpty()) return "";
        try {
            JSONArray installed = request("GET", "/api/tags", null, 1500, null).getJSONArray("models");
            java.util.Set<String> names = new java.util.HashSet<>();
            for (int i = 0; i < installed.length(); i++) names.add(installed.getJSONObject(i).optString("name"));
            // El mayor modelo instalado que la RAM actual permite.
            String[] order = {LARGE, MEDIUM, SMALL};
            boolean fits = false;
            for (String model : order) {
                fits |= model.equals(recommended);
                if (fits && names.contains(model)) return model;
            }
            return "";
        } catch (Exception unavailable) {
            return "";
        }
    }

    void pull(String model, Consumer<String> progress) throws Exception {
        checkModel(model);
        request("POST", "/api/pull", new JSONObject().put("model", model).put("stream", true), 120000, progress);
    }

    void remove(String model) throws Exception {
        checkModel(model);
        request("DELETE", "/api/delete", new JSONObject().put("model", model), 5000, null);
    }

    String generate(String prompt) throws Exception {
        String model = available();
        if (model.isEmpty()) throw new IOException("Ollama local o un modelo compatible no está disponible.");
        JSONObject response = request("POST", "/api/generate", new JSONObject().put("model", model)
            .put("prompt", prompt).put("stream", false).put("keep_alive", 0)
            .put("options", new JSONObject().put("num_predict", 192).put("num_ctx", 1024).put("num_thread", 2)), 90000, null);
        return response.getString("response");
    }

    private void checkModel(String model) {
        if (!SMALL.equals(model) && !MEDIUM.equals(model) && !LARGE.equals(model)) throw new IllegalArgumentException("Modelo no admitido.");
    }

    private JSONObject request(String method, String path, JSONObject body, int timeout, Consumer<String> progress)
            throws Exception {
        URL url = new URL("http://127.0.0.1:11434" + path);
        HttpURLConnection connection = (HttpURLConnection) url.openConnection(java.net.Proxy.NO_PROXY);
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(1200);
            connection.setReadTimeout(timeout);
            connection.setRequestMethod(method);
            if (body != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type","application/json");
                try (java.io.OutputStream out = connection.getOutputStream()) {
                    out.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            if (connection.getResponseCode() >= 300) throw new IOException("Ollama no pudo ejecutar esta operación.");
            JSONObject last = new JSONObject();
            try (BufferedReader input = new BufferedReader(new InputStreamReader(connection.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = input.readLine()) != null) {
                    if (Thread.currentThread().isInterrupted()) throw new InterruptedException();
                    if (line.isEmpty()) continue;
                    last = new JSONObject(line);
                    if (last.has("error")) throw new IOException(last.optString("error"));
                    if (progress != null) {
                        String status = last.optString("status");
                        long total = last.optLong("total");
                        progress.accept(total > 0 ? status + " · " + last.optLong("completed") + " / " + total + " B" : status);
                    }
                }
            }
            return last;
        } finally {
            connection.disconnect();
        }
    }
}
