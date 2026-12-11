package com.fabrica.masterstudio;

import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import com.fabrica.autolink.LanLink;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Supplier;

final class ProductionOrders implements AutoCloseable {
    static final int PICK = 731;
    private static final String BASE = "/master/api/production/orders";
    private static final long LIMIT = 128L * 1024 * 1024;
    private static final String[] LABELS = {"Guion", "Imagen", "Vídeo", "Audio · Locución", "Animación", "Personaje 3D", "Producción audiovisual"};
    private static final String[] KINDS = {"script", "image", "video", "audio", "animation", "character3d", "production"};

    interface Preview { void open(String name, String extension, File file); }
    interface Work { JSONObject run() throws Exception; }
    interface Done { void result(JSONObject value); }

    private final MainActivity activity;
    private final Supplier<LanLink.Endpoint> endpoint;
    private final Supplier<String> token;
    private final Preview preview;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final List<Uri> pending = new ArrayList<>();
    private AlertDialog dialog;
    private EditText instructions;
    private Spinner kind;
    private TextView status, report;
    private LinearLayout fileList;
    private ProgressBar meter;
    private JSONObject order;
    private boolean busy;
    private String draft = "";
    private int draftKind;

    ProductionOrders(MainActivity activity, Supplier<LanLink.Endpoint> endpoint, Supplier<String> token, Preview preview) {
        this.activity = activity;
        this.endpoint = endpoint;
        this.token = token;
        this.preview = preview;
    }

    void open() {
        if (dialog != null && dialog.isShowing()) { update(); return; }
        ScrollView scroll = new ScrollView(activity);
        LinearLayout form = new LinearLayout(activity);
        form.setOrientation(LinearLayout.VERTICAL);
        int inset = (int) (16 * activity.getResources().getDisplayMetrics().density);
        form.setPadding(inset, inset, inset, inset);
        scroll.addView(form);
        kind = new Spinner(activity);
        kind.setAdapter(new ArrayAdapter<>(activity, android.R.layout.simple_spinner_dropdown_item, LABELS));
        kind.setSelection(draftKind);
        form.addView(kind);
        instructions = new EditText(activity);
        instructions.setHint("Instrucciones de producción");
        instructions.setMinLines(4);
        instructions.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(12000)});
        instructions.setText(draft);
        form.addView(instructions);
        button(form, "Pegar", () -> instructions.onTextContextMenuItem(android.R.id.paste));
        button(form, "Adjuntar archivos", this::pick);
        if (android.os.Build.VERSION.SDK_INT >= 33)
            button(form, "Elegir fotos y vídeos", this::pickVisual);
        button(form, "Órdenes compartidas", this::list);
        button(form, "Nuevo borrador", () -> {
            if (busy) return;
            order = null;
            pending.clear();
            instructions.setText("");
            update();
        });
        fileList = new LinearLayout(activity);
        fileList.setOrientation(LinearLayout.VERTICAL);
        form.addView(fileList);
        button(form, "Guardar borrador", () -> operate(""));
        button(form, "Analizar referencias", () -> operate("/analyze"));
        button(form, "Preparar producción", () -> operate("/plan"));
        button(form, "Enviar orden", () -> confirm("/send", "Enviar el plan a producción"));
        button(form, "Consultar progreso", () -> {
            if (order != null) {
                String path = "/" + order.optString("id");
                run(() -> request("GET", path, null), this::display);
            } else list();
        });
        button(form, "Cancelar orden", () -> confirm("/cancel", "Cancelar esta orden"));
        button(form, "Aprobar resultado", () -> confirm("/approve", "Aprobar el resultado"));
        meter = new ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal);
        form.addView(meter);
        status = new TextView(activity);
        status.setTextIsSelectable(true);
        form.addView(status);
        report = new TextView(activity);
        report.setTextIsSelectable(true);
        form.addView(report);
        dialog = new AlertDialog.Builder(activity).setTitle("CENTRO DE PRODUCCIÓN — ÓRDENES MASTER")
            .setView(scroll).setNegativeButton("Cerrar", null).create();
        dialog.setOnDismissListener(d -> {
            if (order == null) {
                draft = instructions.getText().toString();
                draftKind = kind.getSelectedItemPosition();
            }
        });
        update();
        dialog.show();
    }

    private void button(LinearLayout parent, String label, Runnable action) {
        Button button = new Button(activity);
        button.setText(label);
        button.setOnClickListener(v -> action.run());
        parent.addView(button);
    }

    private void pick() {
        if (busy || (order != null && !"draft".equals(order.optString("state")))) return;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*")
            .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"image/*", "video/*", "audio/*", "text/plain"});
        activity.startActivityForResult(intent, PICK);
    }

    private void pickVisual() {
        if (busy || (order != null && !"draft".equals(order.optString("state")))) return;
        Intent picker = new Intent(android.provider.MediaStore.ACTION_PICK_IMAGES)
            .putExtra(android.provider.MediaStore.EXTRA_PICK_IMAGES_MAX, 12);
        try { activity.startActivityForResult(picker, PICK); }
        catch (android.content.ActivityNotFoundException unavailable) { pick(); }
    }

    void receive(Intent intent) {
        if (intent == null) return;
        String action = intent.getAction();
        boolean shared = Intent.ACTION_SEND.equals(action) || Intent.ACTION_SEND_MULTIPLE.equals(action);
        List<Uri> files = documents(intent);
        if (busy) {
            status.setText("Espera a que termine la operación en curso y vuelve a compartir.");
            return;
        }
        if (shared) {
            if (order != null) {
                pending.clear();
                if (instructions != null) instructions.setText("");
                draft = "";
            }
            order = null;
        }
        for (Uri uri : files) {
            if (!pending.contains(uri) && pending.size() < 12) pending.add(uri);
        }
        open();
    }

    static List<Uri> documents(Intent intent) {
        String action = intent.getAction();
        List<Uri> files = new ArrayList<>();
        ClipData clip = intent.getClipData();
        if (clip != null) for (int i = 0; i < clip.getItemCount(); i++) files.add(clip.getItemAt(i).getUri());
        if (Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            ArrayList<Uri> extras = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (extras != null) files.addAll(extras);
        } else if (Intent.ACTION_SEND.equals(action)) files.add(intent.getParcelableExtra(Intent.EXTRA_STREAM));
        else files.add(intent.getData());
        List<Uri> granted = new ArrayList<>();
        for (Uri uri : files) {
            if (uri != null && "content".equals(uri.getScheme()) && !granted.contains(uri) && granted.size() < 12)
                granted.add(uri);
        }
        return granted;
    }

    private String name(Uri uri) {
        try (Cursor cursor = activity.getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst() && cursor.getString(0) != null) return cursor.getString(0);
        } catch (RuntimeException ignored) { }
        return "Referencia sin nombre";
    }

    private void localPreview(Uri uri, LinearLayout row) {
        android.widget.ImageView thumbnail = new android.widget.ImageView(activity);
        TextView metadata = new TextView(activity);
        row.addView(metadata);
        if (android.os.Build.VERSION.SDK_INT >= 29) row.addView(thumbnail);
        io.execute(() -> {
            String type = activity.getContentResolver().getType(uri);
            long size = -1;
            try (Cursor cursor = activity.getContentResolver().query(uri, new String[]{OpenableColumns.SIZE}, null, null, null)) {
                if (cursor != null && cursor.moveToFirst() && !cursor.isNull(0)) size = cursor.getLong(0);
            } catch (RuntimeException ignored) { }
            String label = (type == null ? "" : type + " · ") + (size < 0 ? "Tamaño no disponible" : size + " B");
            activity.runOnUiThread(() -> metadata.setText(label));
            if (android.os.Build.VERSION.SDK_INT >= 29 && type != null && (type.startsWith("image/") || type.startsWith("video/"))) {
                try {
                    android.graphics.Bitmap image = activity.getContentResolver().loadThumbnail(uri,
                        new android.util.Size(180, 120), null);
                    activity.runOnUiThread(() -> {
                        if (thumbnail.isAttachedToWindow()) thumbnail.setImageBitmap(image);
                    });
                } catch (IOException | RuntimeException ignored) { }
            }
        });
    }

    private void list() {
        run(() -> request("GET", "", null), value -> {
            JSONArray rows = value.optJSONArray("orders");
            String[] labels = new String[rows == null ? 0 : rows.length()];
            for (int i = 0; i < labels.length; i++) {
                JSONObject row = rows.optJSONObject(i);
                labels[i] = row.optString("state") + " · " + row.optString("instruction");
            }
            if (labels.length == 0) { status.setText("Sin órdenes compartidas."); return; }
            new AlertDialog.Builder(activity).setTitle("Órdenes compartidas").setItems(labels, (window, index) ->
                run(() -> request("GET", "/" + rows.optJSONObject(index).optString("id"), null), row -> {
                    pending.clear();
                    display(row);
                })).setNegativeButton("Cerrar", null).show();
        });
    }

    private void confirm(String action, String label) {
        if (order == null || busy) return;
        if ("/send".equals(action) && !"planned".equals(order.optString("state"))) {
            status.setText("Prepara y revisa el plan primero.");
            return;
        }
        new AlertDialog.Builder(activity).setTitle(label).setMessage(order.optString("id"))
            .setNegativeButton("Volver", null).setPositiveButton("Confirmar", (d, w) -> operate(action)).show();
    }

    private void operate(String action) {
        if (busy) return;
        String text = instructions.getText().toString().trim();
        if (order == null && text.length() < 3) { instructions.setError("Describe la orden"); return; }
        String type = KINDS[kind.getSelectedItemPosition()];
        JSONObject saved = order;
        List<Uri> files = new ArrayList<>(pending);
        run(() -> {
            JSONObject row = saved != null ? saved : request("POST", "", new JSONObject().put("kind", type).put("instruction", text));
            activity.runOnUiThread(() -> display(row));
            String key = "/" + row.getString("id");
            try {
                for (Uri uri : files) {
                    upload(key, uri);
                    activity.runOnUiThread(() -> pending.remove(uri));
                }
                return action.isEmpty() ? request("GET", key, null) : request("POST", key + action, new JSONObject());
            } catch (Exception failure) {
                JSONObject latest = request("GET", key, null);
                return latest.put("client_error", failure.getMessage());
            }
        }, this::display);
    }

    private void display(JSONObject value) {
        order = value;
        update();
    }

    private void update() {
        if (fileList == null) return;
        fileList.removeAllViews();
        for (Uri uri : new ArrayList<>(pending)) {
            TextView filename = new TextView(activity);
            filename.setText(name(uri));
            fileList.addView(filename);
            localPreview(uri, fileList);
            button(fileList, "Abrir original", () -> {
                try {
                    activity.startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri, activity.getContentResolver().getType(uri))
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
                } catch (RuntimeException error) { status.setText("No hay un visor disponible para este archivo."); }
            });
            button(fileList, "Quitar", () -> { if (!busy) { pending.remove(uri); update(); } });
        }
        instructions.setEnabled(order == null);
        kind.setEnabled(order == null);
        if (order == null) { status.setText(""); report.setText(""); return; }
        instructions.setText(order.optString("instruction"));
        for (int i = 0; i < KINDS.length; i++) if (KINDS[i].equals(order.optString("kind"))) kind.setSelection(i);
        JSONArray refs = order.optJSONArray("references");
        String orderId = order.optString("id");
        for (int i = 0; refs != null && i < refs.length(); i++) {
            JSONObject ref = refs.optJSONObject(i);
            if (ref != null) button(fileList, ref.optString("name") + " · " + ref.optLong("size") + " B · " + ref.optString("media_type"),
                () -> openVerified("/" + orderId + "/references/" + ref.optString("id"), ref, "name"));
        }
        JSONObject task = order.optJSONObject("task");
        JSONObject result = task == null ? null : task.optJSONObject("result");
        JSONObject artifact = result == null ? null : result.optJSONObject("artifact");
        if (artifact != null && "completed".equals(task.optString("status")))
            button(fileList, "Abrir resultado · " + artifact.optString("filename"),
                () -> openVerified("/" + orderId + "/result", artifact, "filename"));
        String error = order.optString("client_error");
        status.setText(orderId + " · " + order.optString("state") + (error.isEmpty() ? "" : "\n" + error));
        report.setText("Nodo: " + order.optString("node_id", "No disponible") + "\n"
            + "Análisis: " + order.optString("analysis", "No disponible")
            + (task == null ? "" : "\nTarea: " + task.optString("id") + " · " + task.optString("status")
                + "\nResultado: " + task.optString("result", "No disponible") + "\nError: " + task.optString("error", "")));
    }

    private HttpURLConnection connect(String method, String path) throws Exception {
        LanLink.Endpoint peer = endpoint.get();
        if (peer == null) throw new IOException("Vincula MASTER con la centralita mediante AutoLink.");
        HttpURLConnection conn = LanLink.open(peer, BASE + path);
        conn.setRequestMethod(method);
        conn.setRequestProperty("Authorization", "Bearer " + token.get());
        conn.setReadTimeout(path.endsWith("/analyze") ? 1_200_000 : 60_000);
        return conn;
    }

    private JSONObject json(HttpURLConnection conn) throws Exception {
        int code = conn.getResponseCode();
        InputStream source = code < 400 ? conn.getInputStream() : conn.getErrorStream();
        try (InputStream input = source; ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            if (input == null) throw new IOException("HTTP " + code);
            byte[] buffer = new byte[8192];
            for (int count; (count = input.read(buffer)) != -1;) {
                if (bytes.size() + count > 4 * 1024 * 1024) throw new IOException("Respuesta demasiado grande.");
                bytes.write(buffer, 0, count);
            }
            JSONObject value = new JSONObject(new String(bytes.toByteArray(), StandardCharsets.UTF_8));
            if (code >= 400) throw new IOException(value.optString("detail", "HTTP " + code));
            return value;
        }
    }

    private JSONObject request(String verb, String path, JSONObject body) throws Exception {
        HttpURLConnection conn = connect(verb, path);
        try {
            if (body != null) {
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                try (java.io.OutputStream output = conn.getOutputStream()) {
                    output.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            return json(conn);
        } finally { conn.disconnect(); }
    }

    private void upload(String key, Uri uri) throws Exception {
        String filename = name(uri);
        File file = File.createTempFile("genesis-reference-", ".part", activity.getCacheDir());
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (InputStream input = activity.getContentResolver().openInputStream(uri);
                 FileOutputStream target = new FileOutputStream(file)) {
                if (input == null) throw new IOException("No se pudo leer " + filename);
                copy(input, target, digest, LIMIT, false);
            }
            String hash = LanLink.hex(digest.digest());
            long size = file.length();
            HttpURLConnection conn = connect("PUT", key + "/references?name=" + Uri.encode(filename));
            try {
                conn.setDoOutput(true);
                conn.setRequestProperty("X-Reference-SHA256", hash);
                conn.setFixedLengthStreamingMode(size);
                try (InputStream input = new java.io.FileInputStream(file); java.io.OutputStream output = conn.getOutputStream()) {
                    copy(input, output, null, size, true);
                }
                JSONObject result = json(conn);
                if (!hash.equals(result.optString("sha256")) || size != result.optLong("size"))
                    throw new IOException("La centralita no confirmó la integridad del archivo.");
            } finally { conn.disconnect(); }
        } finally { file.delete(); }
    }

    private long copy(InputStream input, java.io.OutputStream output, MessageDigest digest, long limit, boolean progress)
            throws IOException {
        byte[] buffer = new byte[65536];
        long moved = 0;
        int previous = -1;
        for (int count; (count = input.read(buffer)) != -1;) {
            if (Thread.currentThread().isInterrupted() || (moved += count) > limit) throw new IOException("Transferencia interrumpida o archivo demasiado grande.");
            if (digest != null) digest.update(buffer, 0, count);
            output.write(buffer, 0, count);
            int percent = (int) (100 * moved / Math.max(1, limit));
            if (progress && percent != previous) {
                activity.runOnUiThread(() -> { if (meter != null) meter.setProgress(percent); });
                previous = percent;
            }
        }
        return moved;
    }

    private void openVerified(String path, JSONObject ref, String nameKey) {
        String name = ref.optString(nameKey);
        String extension = name.toLowerCase(Locale.ROOT).replaceFirst("^.*\\.", "");
        if (!extension.matches("png|jpg|jpeg|webp|mp4|mov|webm|wav|mp3|m4a|txt")) return;
        run(() -> {
            HttpURLConnection conn = connect("GET", path);
            File file = File.createTempFile("genesis-preview-", "." + extension, activity.getCacheDir());
            try {
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                long size = ref.getLong("size");
                try (InputStream input = conn.getInputStream(); FileOutputStream output = new FileOutputStream(file)) {
                    if (copy(input, output, digest, Math.min(LIMIT, size), true) != size
                            || !ref.getString("sha256").equals(LanLink.hex(digest.digest())))
                        throw new IOException("SHA-256 o tamaño incorrecto.");
                }
                return new JSONObject().put("file", file.getAbsolutePath());
            } catch (Exception error) {
                file.delete();
                throw error;
            } finally { conn.disconnect(); }
        }, result -> preview.open(name, extension, new File(result.optString("file"))));
    }

    private void run(Work work, Done done) {
        if (busy) return;
        if (endpoint.get() == null) { status.setText("Vincula MASTER con AutoLink para acceder a las órdenes."); return; }
        busy = true;
        status.setText("Consultando la centralita…");
        meter.setProgress(0);
        io.execute(() -> {
            try {
                JSONObject value = work.run();
                activity.runOnUiThread(() -> finish(() -> done.result(value)));
            } catch (Exception error) {
                activity.runOnUiThread(() -> finish(() -> status.setText(error.getMessage())));
            }
        });
    }

    private void finish(Runnable action) {
        busy = false;
        if (!activity.isFinishing() && !activity.isDestroyed()) action.run();
    }

    @Override public void close() { io.shutdownNow(); }
}
