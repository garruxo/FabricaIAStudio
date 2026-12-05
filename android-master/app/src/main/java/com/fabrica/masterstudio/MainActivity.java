package com.fabrica.masterstudio;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final String PREFS = "master_studio";
    private static final String SERVER_KEY = "server_url";
    private static final String TOKEN_KEY = "api_token";
    private final int BG = Color.rgb(9, 15, 27);
    private final int PANEL = Color.rgb(17, 27, 44);
    private final int PANEL2 = Color.rgb(22, 36, 57);
    private final int TEXT = Color.rgb(238, 244, 252);
    private final int MUTED = Color.rgb(145, 163, 187);
    private final int ACCENT = Color.rgb(72, 150, 255);
    private final int GREEN = Color.rgb(66, 207, 151);
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private LinearLayout root, content, nav;
    private TextView connection, pageTitle;
    private String currentPage = "Inicio";
    private JSONObject lastStatus = new JSONObject();
    private JSONObject lastNetwork = new JSONObject();

    private SharedPreferences prefs() { return getSharedPreferences(PREFS, MODE_PRIVATE); }
    private String server() { return prefs().getString(SERVER_KEY, "").replaceAll("/+$", ""); }
    private String token() { return prefs().getString(TOKEN_KEY, ""); }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        buildShell();
        if (server().isEmpty()) showConnectionDialog(); else refreshAll();
    }

    private void buildShell() {
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(dp(20), dp(15), dp(18), dp(14));
        header.setBackgroundColor(PANEL);
        LinearLayout brand = new LinearLayout(this);
        brand.setOrientation(LinearLayout.VERTICAL);
        TextView eyebrow = text("CONTROL CENTRAL · LAN", 9, MUTED, true);
        TextView name = text("MASTER STUDIO AI", 18, TEXT, true);
        brand.addView(eyebrow); brand.addView(name);
        header.addView(brand, new LinearLayout.LayoutParams(0, -2, 1));
        connection = text("SIN CONECTAR", 10, MUTED, true);
        header.addView(connection);
        root.addView(header);

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(17), dp(18), dp(17), dp(24));
        scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));

        nav = new LinearLayout(this);
        nav.setGravity(Gravity.CENTER);
        nav.setPadding(dp(7), dp(8), dp(7), dp(8));
        nav.setBackgroundColor(PANEL);
        root.addView(nav);
        setContentView(root);
        renderPage();
    }

    private void renderPage() {
        content.removeAllViews();
        pageTitle = text(currentPage, 25, TEXT, true);
        content.addView(pageTitle);
        TextView subtitle = text("Tu estudio creativo, coordinado desde el móvil.", 13, MUTED, false);
        LinearLayout.LayoutParams sub = new LinearLayout.LayoutParams(-1, -2);
        sub.bottomMargin = dp(18);
        content.addView(subtitle, sub);
        if ("Inicio".equals(currentPage)) renderHome();
        else if ("Producción".equals(currentPage)) renderProduction();
        else if ("Nodos".equals(currentPage)) renderNodes();
        else renderSettings();
        renderNav();
    }

    private void renderNav() {
        nav.removeAllViews();
        String[] pages = {"Inicio", "Producción", "Nodos", "Ajustes"};
        for (String p : pages) {
            Button b = navButton(p, p.equals(currentPage));
            b.setOnClickListener(v -> { currentPage = p; renderPage(); if ("Nodos".equals(p)) refreshNetwork(); });
            nav.addView(b, new LinearLayout.LayoutParams(0, dp(48), 1));
        }
    }

    private void renderHome() {
        LinearLayout hero = card();
        TextView label = text("CENTRALITA", 10, MUTED, true);
        hero.addView(label);
        hero.addView(text("Todo bajo control.", 21, TEXT, true));
        hero.addView(text("Envía instrucciones al PC. La producción y los modelos se ejecutan en los equipos de la red.", 13, MUTED, false));
        LinearLayout stats = new LinearLayout(this);
        stats.setOrientation(LinearLayout.HORIZONTAL);
        stats.addView(statBox("SERVIDOR", value(lastStatus, "centralita", "—")), new LinearLayout.LayoutParams(0, -2, 1));
        stats.addView(statBox("RED / COLA", value(lastStatus, "redis", "—")), new LinearLayout.LayoutParams(0, -2, 1));
        stats.addView(statBox("NODOS", value(lastStatus, "nodos_conectados", "0")), new LinearLayout.LayoutParams(0, -2, 1));
        hero.addView(stats);
        content.addView(hero);

        LinearLayout order = card();
        order.addView(text("Nueva orden", 18, TEXT, true));
        order.addView(text("Describe qué quieres producir. MASTER enviará el trabajo al flujo de fábrica disponible.", 13, MUTED, false));
        EditText topic = new EditText(this);
        topic.setHint("Ej. Crear un vídeo sobre la historia de GTA VI");
        topic.setTextColor(TEXT); topic.setHintTextColor(MUTED);
        topic.setTextSize(14); topic.setMinLines(2); topic.setGravity(Gravity.TOP);
        topic.setPadding(dp(12), dp(12), dp(12), dp(12));
        topic.setBackground(round(PANEL2, 12));
        LinearLayout.LayoutParams ep = new LinearLayout.LayoutParams(-1, -2);
        ep.topMargin = dp(13); ep.bottomMargin = dp(12);
        order.addView(topic, ep);
        Button send = actionButton("ENVIAR A PRODUCCIÓN");
        send.setOnClickListener(v -> {
            String value = topic.getText().toString().trim();
            if (value.length() < 3) { message("Escribe una orden de al menos 3 caracteres."); return; }
            send.setEnabled(false); send.setText("ENVIANDO…");
            request("POST", "/crear-short-distribuido", "{\"tema\":" + JSONObject.quote(value) + "}", result -> {
                send.setEnabled(true); send.setText("ENVIAR A PRODUCCIÓN");
                message("Orden recibida por la centralita. ID: " + result.optString("job_id", "creado"));
                topic.setText(""); currentPage = "Producción"; renderPage();
            }, error -> { send.setEnabled(true); send.setText("ENVIAR A PRODUCCIÓN"); message(error); });
        });
        order.addView(send);
        content.addView(order);

        LinearLayout quick = card();
        quick.addView(text("Acceso rápido", 17, TEXT, true));
        Button nodes = secondaryButton("Ver nodos conectados");
        nodes.setOnClickListener(v -> { currentPage = "Nodos"; renderPage(); refreshNetwork(); });
        quick.addView(nodes);
        Button refresh = secondaryButton("Actualizar estado");
        refresh.setOnClickListener(v -> refreshAll());
        quick.addView(refresh);
        content.addView(quick);
    }

    private LinearLayout statBox(String title, String value) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(9), dp(10), dp(5), dp(8));
        box.setBackground(round(PANEL2, 10));
        TextView t = text(title, 8, MUTED, true);
        TextView v = text(value, 12, TEXT, true);
        box.addView(t); box.addView(v);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1);
        lp.setMargins(dp(3), dp(12), dp(3), 0);
        box.setLayoutParams(lp);
        return box;
    }

    private void renderProduction() {
        LinearLayout c = card();
        c.addView(text("Estado de producción", 18, TEXT, true));
        c.addView(text("La aplicación consulta el estado real de la centralita. Los trabajos nuevos aparecerán aquí al conectarse el flujo de órdenes.", 13, MUTED, false));
        Button refresh = actionButton("ACTUALIZAR");
        refresh.setOnClickListener(v -> refreshAll());
        c.addView(refresh);
        content.addView(c);
        LinearLayout info = card();
        info.addView(text("Conexión", 16, TEXT, true));
        info.addView(text("Servidor: " + (server().isEmpty() ? "No configurado" : server()), 12, MUTED, false));
        info.addView(text("Autenticación: " + (token().isEmpty() ? "Pendiente" : "Token guardado"), 12, MUTED, false));
        content.addView(info);
    }

    private void renderNodes() {
        LinearLayout c = card();
        c.addView(text("Red de colaboradores", 18, TEXT, true));
        c.addView(text("Equipos registrados y tareas asignadas en la LAN.", 13, MUTED, false));
        Button refresh = actionButton("ACTUALIZAR NODOS");
        refresh.setOnClickListener(v -> refreshNetwork());
        c.addView(refresh);
        content.addView(c);
        JSONArray nodes = lastNetwork.optJSONArray("nodes");
        if (nodes == null || nodes.length() == 0) {
            LinearLayout empty = card();
            empty.addView(text("Todavía no hay nodos visibles", 16, TEXT, true));
            empty.addView(text("Comprueba que los agentes estén iniciados y registrados en el servidor central.", 13, MUTED, false));
            content.addView(empty);
        } else {
            for (int i=0; i<nodes.length(); i++) {
                JSONObject n = nodes.optJSONObject(i); if (n == null) continue;
                LinearLayout item = card();
                String state = n.optString("status", "unknown").toUpperCase();
                item.addView(text(n.optString("name", "Nodo"), 16, TEXT, true));
                item.addView(text(state + "  ·  " + n.optString("role", "worker"), 11,
                    "ONLINE".equals(state) ? GREEN : MUTED, true));
                item.addView(text("Tareas activas: " + n.optString("active_tasks", "0"), 12, MUTED, false));
                JSONArray deps = n.optJSONArray("departments");
                if (deps != null) item.addView(text("Capacidades: " + deps.toString(), 12, MUTED, false));
                content.addView(item);
            }
        }
        JSONArray tasks = lastNetwork.optJSONArray("tasks");
        if (tasks != null && tasks.length() > 0) {
            LinearLayout c2 = card();
            c2.addView(text("Actividad reciente", 16, TEXT, true));
            for (int i=0; i<Math.min(tasks.length(), 8); i++) {
                JSONObject t = tasks.optJSONObject(i); if (t == null) continue;
                c2.addView(text(t.optString("kind", "tarea") + " · " + t.optString("status", "pendiente").toUpperCase(), 12, TEXT, true));
                c2.addView(text("Nodo: " + t.optString("node_name", "Sin asignar"), 11, MUTED, false));
            }
            content.addView(c2);
        }
    }

    private void renderSettings() {
        LinearLayout c = card();
        c.addView(text("Conexión con el PC", 18, TEXT, true));
        c.addView(text("El móvil y el servidor deben estar conectados a la misma Wi-Fi o LAN.", 13, MUTED, false));
        c.addView(text("Servidor: " + (server().isEmpty() ? "Sin configurar" : server()), 12, TEXT, false));
        c.addView(text("Token API: " + (token().isEmpty() ? "No configurado" : "Guardado en este dispositivo"), 12, MUTED, false));
        Button config = actionButton("CONFIGURAR SERVIDOR");
        config.setOnClickListener(v -> showConnectionDialog());
        c.addView(config);
        Button test = secondaryButton("Probar conexión");
        test.setOnClickListener(v -> refreshAll());
        c.addView(test);
        content.addView(c);
        LinearLayout note = card();
        note.addView(text("Arquitectura", 16, TEXT, true));
        note.addView(text("El móvil es el mando de MASTER STUDIO AI. El PC coordina la fábrica y los nodos realizan el trabajo. No se descargan modelos de IA en el teléfono.", 13, MUTED, false));
        content.addView(note);
    }

    private LinearLayout card() {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setPadding(dp(15), dp(15), dp(15), dp(15));
        c.setBackground(round(PANEL, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.bottomMargin = dp(13);
        c.setLayoutParams(lp);
        return c;
    }

    private Button navButton(String label, boolean selected) {
        Button b = new Button(this); b.setText(label); b.setAllCaps(false); b.setTextSize(10);
        b.setTextColor(selected ? Color.WHITE : MUTED);
        b.setBackground(round(selected ? ACCENT : PANEL, 12));
        return b;
    }
    private Button actionButton(String label) {
        Button b = new Button(this); b.setText(label); b.setAllCaps(false);
        b.setTextSize(12); b.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        b.setTextColor(Color.WHITE); b.setBackground(round(ACCENT, 12));
        return b;
    }
    private Button secondaryButton(String label) {
        Button b = new Button(this); b.setText(label); b.setAllCaps(false);
        b.setTextSize(12); b.setTextColor(TEXT); b.setBackground(round(PANEL2, 11));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.topMargin = dp(8); b.setLayoutParams(lp); return b;
    }
    private TextView text(String value, int size, int color, boolean bold) {
        TextView t = new TextView(this); t.setText(value); t.setTextSize(size); t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        t.setPadding(0, dp(2), 0, dp(3)); return t;
    }
    private GradientDrawable round(int color, int radius) {
        GradientDrawable d = new GradientDrawable(); d.setColor(color); d.setCornerRadius(dp(radius)); return d;
    }
    private int dp(int n) { return (int)(n * getResources().getDisplayMetrics().density + 0.5f); }
    private String value(JSONObject obj, String key, String fallback) {
        Object v = obj.opt(key); return v == null ? fallback : String.valueOf(v);
    }

    private void showConnectionDialog() {
        LinearLayout form = new LinearLayout(this); form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(18), dp(8), dp(18), dp(4));
        EditText url = new EditText(this); url.setSingleLine(true); url.setText(server());
        url.setHint("http://192.168.1.20:8080"); url.setTextColor(TEXT); url.setHintTextColor(MUTED);
        url.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        EditText apiToken = new EditText(this); apiToken.setSingleLine(true); apiToken.setText(token());
        apiToken.setHint("Token individual del dispositivo"); apiToken.setTextColor(TEXT); apiToken.setHintTextColor(MUTED);
        apiToken.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        form.addView(url); form.addView(apiToken);
        new AlertDialog.Builder(this).setTitle("Conectar con el PC central")
            .setMessage("Introduce la IP local del PC y el token individual que has creado para este móvil en el panel del PC.")
            .setView(form).setCancelable(false)
            .setPositiveButton("Guardar y conectar", (d,w) -> {
                String u = url.getText().toString().trim().replaceAll("/+$", "");
                String t = apiToken.getText().toString().trim();
                if (!(u.startsWith("http://") || u.startsWith("https://")) || t.isEmpty()) {
                    message("Necesitas una dirección http:// o https:// y el token de la centralita.");
                    showConnectionDialog(); return;
                }
                prefs().edit().putString(SERVER_KEY,u).putString(TOKEN_KEY,t).apply();
                ((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE))
                    .hideSoftInputFromWindow(apiToken.getWindowToken(),0);
                refreshAll();
            }).setNegativeButton("Cancelar", (d,w) -> {
                if (server().isEmpty()) message("Configura el servidor para utilizar la aplicación.");
            }).show();
    }

    private interface Success { void done(JSONObject data); }
    private interface Failure { void fail(String error); }
    private void request(String method, String path, String body, Success success, Failure failure) {
        final String base = server(), auth = token();
        io.execute(() -> {
            HttpURLConnection conn = null;
            try {
                if (base.isEmpty()) throw new Exception("Configura primero la dirección del PC.");
                conn = (HttpURLConnection)new URL(base + path).openConnection();
                conn.setRequestMethod(method); conn.setConnectTimeout(5000); conn.setReadTimeout(10000);
                conn.setRequestProperty("Accept", "application/json");
                if (!auth.isEmpty()) conn.setRequestProperty("Authorization", "Bearer " + auth);
                if (body != null) {
                    conn.setDoOutput(true); conn.setRequestProperty("Content-Type","application/json; charset=utf-8");
                    byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
                    try (OutputStream out = conn.getOutputStream()) { out.write(bytes); }
                }
                int code = conn.getResponseCode();
                InputStream stream = code >= 200 && code < 400 ? conn.getInputStream() : conn.getErrorStream();
                StringBuilder response = new StringBuilder();
                if (stream != null) try (BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                    String line; while ((line=reader.readLine())!=null) response.append(line);
                }
                JSONObject json = response.length() == 0 ? new JSONObject() : new JSONObject(response.toString());
                if (code < 200 || code >= 300) {
                    String detail = json.optString("detail", "HTTP " + code);
                    throw new Exception(detail + " (" + code + ")");
                }
                runOnUiThread(() -> success.done(json));
            } catch (Exception e) {
                String msg = e.getMessage() == null ? "No se pudo conectar con el servidor." : e.getMessage();
                runOnUiThread(() -> failure.fail(msg));
            } finally { if (conn != null) conn.disconnect(); }
        });
    }

    private void refreshAll() {
        connection.setText("CONECTANDO…");
        request("GET", "/api/estado", null, data -> {
            lastStatus = data; connection.setText("● ONLINE"); connection.setTextColor(GREEN);
            renderPage();
        }, error -> {
            connection.setText("● SIN CONEXIÓN"); connection.setTextColor(Color.rgb(255,130,130));
            if (currentPage.equals("Inicio")) renderPage();
            if (error.contains("401") || error.contains("503")) message("La centralita rechazó la conexión. Comprueba MASTER_API_TOKEN en el .env y en Ajustes.\n\n" + error);
            else message("No se pudo conectar con el PC. Comprueba IP, puerto 8080 y Wi-Fi.\n\n" + error);
        });
    }

    private void refreshNetwork() {
        request("GET", "/api/network", null, data -> { lastNetwork = data; if (currentPage.equals("Nodos")) renderPage(); },
            error -> message("No se pudo cargar la red: " + error));
    }

    private void message(String msg) {
        new AlertDialog.Builder(this).setMessage(msg).setPositiveButton("Aceptar", null).show();
    }

    @Override public void onBackPressed() {
        if (!"Inicio".equals(currentPage)) { currentPage = "Inicio"; renderPage(); }
        else super.onBackPressed();
    }
    @Override protected void onDestroy() { super.onDestroy(); io.shutdownNow(); }
}
