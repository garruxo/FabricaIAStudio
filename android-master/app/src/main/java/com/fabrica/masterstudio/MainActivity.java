package com.fabrica.masterstudio;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.Spinner;
import android.widget.ArrayAdapter;
import android.widget.Switch;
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

import com.fabrica.autolink.LanLink;
import com.fabrica.autolink.LanLink.Endpoint;

public class MainActivity extends Activity {
    private static final String PREFS = "master_studio";
    private static final String SERVER_KEY = "server_url";
    private static final String TOKEN_KEY = "api_token";
    private final int BG = Color.rgb(7, 9, 16);
    private final int PANEL = Color.rgb(10, 22, 43);
    private final int PANEL2 = Color.rgb(22, 36, 57);
    private final int TEXT = Color.rgb(238, 244, 252);
    private static final int MUTED = Color.rgb(145, 163, 187);
    private final int ACCENT = Color.rgb(104, 85, 180);
    private static final int GREEN = Color.rgb(66, 207, 151);
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private LinearLayout root, content, nav;
    private TextView connection, pageTitle;
    private String currentPage = "Inicio";
    private JSONObject lastStatus = new JSONObject();
    private JSONObject lastNetwork = new JSONObject();
    private JSONArray aiNodes = new JSONArray();
    private boolean queuePaused = false;
    private SynapseLive synapse;
    private JSONObject liveTopology = new JSONObject();
    private JSONArray activeTransfers = new JSONArray();
    private JSONArray transferHistory = new JSONArray();
    private JSONArray productionHistory = new JSONArray();
    private final java.util.Set<String> shownResults = new java.util.HashSet<>();
    private boolean productionBaseline;
    private TextView synapseStatus;
    private boolean synapseConnected;
    private String synapseLabel = "SYNAPSE · Conectando";
    private NeuralMap neuralMap;
    private NeuralMap homeMap;
    private final android.os.Handler live = new android.os.Handler(android.os.Looper.getMainLooper());
    private boolean polling = false;
    private AlertDialog pairingDialog;
    private MasterLink masterLink;
    private com.fabrica.autolink.Evolution evolution;
    private GitHubUpdates githubUpdates;
    private LocalStudio localStudio;
    private ProductionOrders productionOrders;
    private String linkStatus = "Pulsa Conectar para vincular MASTER.";
    private TextView enrollmentStatus;
    private Button connectButton;
    private boolean reconnectPending = false;
    private final Runnable tick = new Runnable() {
        public void run() {
            if (polling) evolution.connected(masterLink.endpoint(), masterLink.token());
            if (polling && !server().isEmpty() && !token().isEmpty() && !reconnectPending) {
                reconnectPending = true;
                request("GET", "/api/estado", null, data -> {
                    reconnectPending = false;
                    lastStatus = data;
                    connection.setText("● ONLINE");
                    connection.setTextColor(GREEN);
                    if (polling && ("Nodos".equals(currentPage) || "Inicio".equals(currentPage))) {
                        request("GET", "/api/network", null, network -> {
                            lastNetwork = network;
                            if (neuralMap == homeMap && homeMap != null && !synapseConnected) homeMap.setData(network.optJSONArray("nodes"));
                            else if (neuralMap != null && !synapseConnected) neuralMap.setData(network.optJSONArray("nodes"));
                        }, error -> {});
                        if ("Inicio".equals(currentPage)) loadSelectedNodeTasks();
                    }
                }, error -> {
                    reconnectPending = false;
                    connection.setText(error.endsWith("(401)") || error.endsWith("(403)") ? "● REVISAR AUTORIZACIÓN" : "● RECONECTANDO");
                    connection.setTextColor(Color.rgb(255,130,130));

                });
            }
            if (polling) live.postDelayed(this, 10000);
        }
    };
    @Override protected void onStart(){
        super.onStart();
        masterLink.start();
        evolution.connected(masterLink.endpoint(), masterLink.token());
        polling = true;
        syncSynapse();
        live.postDelayed(tick, 1000);
    }
    @Override protected void onStop(){
        if (pairingDialog != null) pairingDialog.dismiss();
        masterLink.stop();
        polling = false;
        syncSynapse();
        live.removeCallbacks(tick);
        super.onStop();
    }

    private SharedPreferences prefs() { return getSharedPreferences(PREFS, MODE_PRIVATE); }
    private String legacyServer() { return prefs().getString(SERVER_KEY, "").replaceAll("/+$", ""); }
    private String legacyToken() { return prefs().getString(TOKEN_KEY, ""); }
    private boolean legacyConfigured() { return !legacyServer().isEmpty() && !legacyToken().isEmpty(); }
    private String server() {
        if (!masterLink.hasCredential()) return legacyServer();
        Endpoint endpoint = masterLink.endpoint();
        return endpoint == null ? "" : "https://" + endpoint.host + ":" + endpoint.port;
    }
    private String token() { return masterLink.hasCredential() ? masterLink.token() : legacyToken(); }

    private void updateLink(String state, boolean searching) {
        linkStatus = state;
        evolution.connected(masterLink.endpoint(), masterLink.token());
        syncSynapse();
        if (enrollmentStatus != null && connectButton != null
                && (searching || !masterLink.hasCredential())) {
            enrollmentStatus.setText(state);
            connectButton.setEnabled(!searching);
            return;
        }
        if (masterLink.endpoint() != null) {
            connection.setText(state);
            connection.setTextColor(GREEN);
            refreshAll();
        } else {
            connection.setText(state);
            connection.setTextColor(MUTED);
            if (!masterLink.hasCredential()) renderPage();
        }
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        synapse = new SynapseLive(new SynapseLive.Listener() {
            @Override public void data(JSONObject update) { updateSynapse(update); }
            @Override public void status(String state, boolean connected) { showSynapseStatus(state, connected); }
        });
        evolution = new com.fabrica.autolink.Evolution(this, "master", () -> true, () -> {});
        githubUpdates = new GitHubUpdates(this);
        masterLink = new MasterLink(this, this::updateLink);
        localStudio = new LocalStudio(this, this::openStoredPreview);
        productionOrders = new ProductionOrders(this, masterLink::endpoint, masterLink::token, this::openStoredPreview);
        buildShell();
        openSharedOrder(getIntent());
        if (legacyConfigured() && !masterLink.hasCredential()) refreshAll();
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
        TextView eyebrow = text("GENESIS · DIRECTOR OS", 9, MUTED, true);
        TextView name = text("MASTER STUDIO AI", 18, TEXT, true);
        brand.addView(eyebrow); brand.addView(name);
        brand.setContentDescription("Abrir módulos de MASTER");
        brand.setOnClickListener(v -> {
            if (!masterLink.hasCredential() && !legacyConfigured()) return;
            String[] pages = {"Inicio", "Nodos", "Producción", "Cinema Studio", "Creative Vault",
                "Production Flow", "Synapse Council", "IA", "IMPACT", "Ajustes"};
            new AlertDialog.Builder(this).setTitle("GENESIS MASTER")
                .setItems(pages, (d, index) -> openStudioPage(pages[index])).show();
        });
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
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        root.requestApplyInsets();
        renderPage();
    }

    private void renderPage() {
        content.removeAllViews();
        homeDetails = null;
        homeTelemetry = null;
        homeProduction = null;
        neuralMap = null;
        synapseStatus = null;
        enrollmentStatus = null;
        connectButton = null;
        if ((!legacyConfigured() || masterLink.searching()) && !masterLink.hasCredential()) {
            renderEnrollment();
            syncSynapse();
            return;
        }
        nav.setVisibility(View.VISIBLE);
        if ("Inicio".equals(currentPage)) {
            renderHome();
            syncSynapse();
            return;
        }
        pageTitle = text(currentPage, 25, TEXT, true);
        content.addView(pageTitle);
        TextView subtitle = text("Tu estudio creativo, coordinado desde el móvil.", 13, MUTED, false);
        LinearLayout.LayoutParams sub = new LinearLayout.LayoutParams(-1, -2);
        sub.bottomMargin = dp(18);
        content.addView(subtitle, sub);
        if ("Inicio".equals(currentPage)) renderHome();
        else if ("Producción".equals(currentPage)) renderProduction();
        else if ("Nodos".equals(currentPage)) renderNodes();
        else if ("IA".equals(currentPage)) renderAI();
        else if ("Cinema Studio".equals(currentPage)) renderCinemaStudio();
        else if ("Creative Vault".equals(currentPage)) renderCreativeVault();
        else if ("Production Flow".equals(currentPage)) renderProductionFlow();
        else if ("Synapse Council".equals(currentPage)) renderCouncilHub();
        else if ("IMPACT".equals(currentPage)) renderImpact();
        else renderSettings();
        renderNav();
        syncSynapse();
    }

    private void renderEnrollment() {
        nav.setVisibility(View.GONE);
        LinearLayout panel = card();
        panel.addView(text("Vincular MASTER", 24, TEXT, true));
        enrollmentStatus = text(linkStatus, 15, MUTED, false);
        panel.addView(enrollmentStatus);
        connectButton = actionButton("Conectar");
        connectButton.setEnabled(!masterLink.searching());
        connectButton.setOnClickListener(v -> masterLink.connect());
        panel.addView(connectButton);
        TextView methods = text("Escanear QR o usar IP", 15, ACCENT, true);
        methods.setOnClickListener(v -> com.fabrica.autolink.PairingUi.methods(this, masterLink::connect, masterLink::connect));
        panel.addView(methods);
        content.addView(panel);
    }

    private void renderNav() {
        nav.removeAllViews();
        String[] pages = {"Inicio", "Producción", "Nodos", "IA", "IMPACT", "Ajustes"};
        for (String p : pages) {
            Button b = navButton(p, p.equals(currentPage));
            b.setOnClickListener(v -> { currentPage = p; renderPage(); if ("Nodos".equals(p) || "Producción".equals(p)) refreshNetwork(); if ("Producción".equals(p)) loadQueueState(); });
            nav.addView(b, new LinearLayout.LayoutParams(0, dp(48), 1));
        }
    }

    private void openStudioPage(String page) {
        currentPage = page;
        renderPage();
        if ("Production Flow".equals(page)) refreshNetwork();
    }

    private void openOrchestra() {
        request("GET", "/api/orchestra/plans", null, data -> {
            JSONArray plans = data.optJSONArray("plans");
            int count = plans == null ? 0 : plans.length();
            String[] labels = new String[count];
            for (int i = 0; i < count; i++) {
                JSONObject plan = plans.optJSONObject(i);
                labels[i] = plan.optString("objective") + " · " + plan.optString("state");
            }
            new AlertDialog.Builder(this).setTitle("Orquesta de agentes")
                .setItems(labels, (dialog, index) -> showOrchestraPlan(plans.optJSONObject(index)))
                .setNeutralButton("Actualizar", (dialog, button) -> openOrchestra())
                .setNegativeButton("Cerrar", null)
                .setPositiveButton("Nuevo objetivo", (dialog, button) -> {
                    EditText objective = new EditText(this);
                    objective.setHint("Describe la producción");
                    new AlertDialog.Builder(this).setTitle("Objetivo editorial").setView(objective)
                        .setNegativeButton("Cancelar", null)
                        .setPositiveButton("Asignar", (entry, key) -> {
                            JSONObject body = new JSONObject();
                            try { body.put("objective", objective.getText().toString()); }
                            catch (org.json.JSONException invalid) { return; }
                            request("POST", "/api/orchestra/plans", body.toString(), result -> openOrchestra(), this::message);
                        }).show();
                }).show();
        }, this::message);
    }

    private void showOrchestraPlan(JSONObject plan) {
        StringBuilder text = new StringBuilder(plan.optString("objective"));
        JSONArray steps = plan.optJSONArray("steps");
        if (steps != null) for (int i = 0; i < steps.length(); i++) {
            JSONObject step = steps.optJSONObject(i);
            if (step == null) continue;
            text.append("\n\n").append(step.optString("agent")).append(" · ").append(step.optString("status"));
            JSONObject result = step.optJSONObject("result");
            if (result != null) text.append("\n").append(result.optString("output"));
            String error = firstField(step, "error");
            if (!error.isEmpty()) text.append("\n").append(error);
        }
        AlertDialog.Builder dialog = new AlertDialog.Builder(this).setTitle("Plan editorial")
            .setMessage(text.toString()).setNegativeButton("Volver", (d, w) -> openOrchestra());
        if ("review".equals(plan.optString("state"))) {
            dialog.setPositiveButton("Aprobar plan", (d, w) ->
                request("POST", "/api/orchestra/plans/" + plan.optString("id") + "/approve", "{}",
                        result -> openOrchestra(), this::message));
        }
        dialog.show();
    }

    private void renderCinemaStudio() {
        LinearLayout panel = card();
        panel.addView(text("CINEMA STUDIO", 22, TEXT, true));
        panel.addView(text("Preproducción, guion, audio y render: la ejecución sigue en la fábrica y sus nodos.", 13, MUTED, false));
        Button order = actionButton("Crear una producción");
        order.setOnClickListener(v -> createDistributedShort());
        panel.addView(order);
        Button orchestra = secondaryButton("Orquesta de agentes");
        orchestra.setOnClickListener(v -> openOrchestra());
        panel.addView(orchestra);
        Button nodes = secondaryButton("Seleccionar nodos y departamentos");
        nodes.setOnClickListener(v -> openStudioPage("Nodos"));
        panel.addView(nodes);
        Button ai = secondaryButton("Configurar motores de IA");
        ai.setOnClickListener(v -> openStudioPage("IA"));
        panel.addView(ai);
        content.addView(panel);
    }

    private void createDistributedShort() {
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(18), dp(12), dp(18), dp(12));
        EditText topic = new EditText(this);
        topic.setHint("Tema y encargo del vídeo");
        topic.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(500)});
        form.addView(topic);
        android.widget.CheckBox review = new android.widget.CheckBox(this);
        review.setText("Solicitar mi aprobación antes del render");
        review.setChecked(true);
        form.addView(review);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Orden de producción")
            .setView(form).setNegativeButton("Cancelar", null).setPositiveButton("Enviar", null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String title = topic.getText().toString().trim();
            if (title.length() < 3) { topic.setError("Describe el encargo"); return; }
            JSONObject body = new JSONObject();
            try {
                body.put("tema", title);
                body.put("require_master_review", review.isChecked());
            } catch (org.json.JSONException invalid) { return; }
            dialog.dismiss();
            request("POST", "/crear-short-distribuido", body.toString(),
                result -> { openStudioPage("Production Flow"); message("Orden registrada · " + result.optString("workflow_id")); },
                this::message);
        });
    }

    private void renderCreativeVault() {
        LinearLayout panel = card();
        panel.addView(text("CREATIVE VAULT", 22, TEXT, true));
        panel.addView(text("Bloc privado de ideas en este móvil. No se envían a la fábrica hasta que tú lo decidas.", 13, MUTED, false));
        EditText idea = new EditText(this);
        idea.setHint("Idea, título, escena o instrucciones de producción");
        idea.setTextColor(TEXT);
        idea.setHintTextColor(MUTED);
        idea.setMinLines(3);
        idea.setText(prefs().getString("creative_vault_draft", ""));
        panel.addView(idea);
        Button save = actionButton("Guardar borrador en el móvil");
        save.setOnClickListener(v -> {
            boolean ok = prefs().edit().putString("creative_vault_draft", idea.getText().toString()).commit();
            message(ok ? "Borrador guardado en este dispositivo" : "No se pudo guardar el borrador");
        });
        panel.addView(save);
        Button production = secondaryButton("Abrir estudio de producción");
        production.setOnClickListener(v -> openStudioPage("Cinema Studio"));
        panel.addView(production);
        content.addView(panel);
    }

    private void renderProductionFlow() {
        LinearLayout panel = card();
        panel.addView(text("PRODUCTION FLOW", 22, TEXT, true));
        panel.addView(text("Seguimiento de tareas y estados reales comunicados por la centralita.", 13, MUTED, false));
        Button refresh = actionButton("Actualizar flujo");
        refresh.setOnClickListener(v -> refreshNetwork());
        panel.addView(refresh);
        JSONArray tasks = lastNetwork.optJSONArray("tasks");
        if (tasks == null || tasks.length() == 0) {
            panel.addView(text("No hay tareas registradas todavía.", 13, MUTED, false));
        } else {
            for (int i = 0; i < Math.min(tasks.length(), 20); i++) {
                JSONObject task = tasks.optJSONObject(i);
                if (task == null) continue;
                panel.addView(text(task.optString("kind", "Tarea") + " · " +
                    task.optString("status", "sin estado"), 14, TEXT, true));
                panel.addView(text("Nodo: " + task.optString("node_name", "Pendiente"), 12, MUTED, false));
            }
        }
        Button queue = secondaryButton("Gestionar cola y reintentos");
        queue.setOnClickListener(v -> openStudioPage("Producción"));
        panel.addView(queue);
        content.addView(panel);
    }

    private void renderCouncilHub() {
        LinearLayout panel = card();
        panel.addView(text("SYNAPSE COUNCIL", 22, TEXT, true));
        panel.addView(text("Coordinación de agentes y decisiones supervisadas. El panel IMPACT contiene las herramientas de consejo disponibles.", 13, MUTED, false));
        Button impact = actionButton("Abrir consejo IMPACT");
        impact.setOnClickListener(v -> openStudioPage("IMPACT"));
        panel.addView(impact);
        Button nodes = secondaryButton("Ver agentes y nodos");
        nodes.setOnClickListener(v -> openStudioPage("Nodos"));
        panel.addView(nodes);
        content.addView(panel);
    }

    // HOME: node-first workspace. Tapping a node expands its work inside the same card.
    private String expandedHomeNode = null;
    private JSONArray homeTasks = new JSONArray();
    private String currentWorkId = "";
    private boolean showRecentWork;
    private boolean homeTasksLoading = false;
    private LinearLayout homeDetails;
    private LinearLayout homeTelemetry;
    private LinearLayout homeProduction;
    private final java.util.Map<String, CpuHistory> cpuHistory = new java.util.HashMap<>();
    private String homeTaskError = "";

    private void loadHomeData() {
        request("GET", "/api/network", null, data -> {
            lastNetwork = data;
            if ("Inicio".equals(currentPage)) renderPage();
        }, error -> {
            if ("Inicio".equals(currentPage)) message("No se pudieron cargar los nodos: " + error);
        });
        loadSelectedNodeTasks();
    }

    private void loadSelectedNodeTasks() {
        String node = expandedHomeNode;
        if (node == null || "genesis-central".equals(node) || "genesis-factory".equals(node) || homeTasksLoading) return;
        homeTasksLoading = true;
        request("GET", "/api/cluster/work/tasks?limit=100&node_id=" + android.net.Uri.encode(node), null, data -> {
            homeTasksLoading = false;
            if (!node.equals(expandedHomeNode)) {
                if ("Inicio".equals(currentPage)) loadSelectedNodeTasks();
                return;
            }
            JSONArray tasks = data.optJSONArray("tasks");
            if (tasks == null) tasks = new JSONArray();
            boolean changed = !homeTaskError.isEmpty() || !homeTasks.toString().equals(tasks.toString());
            homeTasks = tasks;
            homeTaskError = "";
            if (changed && "Inicio".equals(currentPage)) renderHomeDetails();
        }, error -> {
            homeTasksLoading = false;
            if (!"Inicio".equals(currentPage)) return;
            if (!node.equals(expandedHomeNode)) loadSelectedNodeTasks();
            else if (!error.equals(homeTaskError)) {
                homeTaskError = error;
                renderHomeDetails();
            }
        });
    }

    private String firstField(JSONObject object, String... names) {
        if (object == null) return "";
        for (String name : names) {
            String value = object.optString(name, "").trim();
            if (!value.isEmpty() && !"null".equals(value)) return value;
        }
        return "";
    }

    private void showNodeText(LinearLayout card, String title, String value) {
        if (value == null || value.trim().isEmpty()) return;
        card.addView(text(title, 12, GREEN, true));
        TextView body = text(value.length() > 9000 ? value.substring(0, 9000) + "…" : value, 13, TEXT, false);
        body.setTextIsSelectable(true);
        card.addView(body);
    }

    private void showStoredArtifact(LinearLayout panel, String taskId, JSONObject result) {
        JSONObject artifact = result == null ? null : result.optJSONObject("artifact");
        if (artifact == null || !taskId.matches("[0-9a-f-]{36}")) return;
        String name = artifact.optString("filename");
        String hash = artifact.optString("sha256");
        long size = artifact.optLong("size", -1);
        showNodeText(panel, "ARCHIVO", name);
        String extension = name.toLowerCase(java.util.Locale.ROOT).replaceFirst("^.*\\.", "");
        if (!extension.matches("png|jpg|jpeg|webp|wav|m4a|mp3|mp4|txt") || !hash.matches("[a-f0-9]{64}")
                || size <= 0 || size > 512L * 1024 * 1024 || masterLink.endpoint() == null) return;
        Button preview = secondaryButton("Previsualizar " + name);
        preview.setOnClickListener(v -> {
            preview.setEnabled(false);
            Endpoint endpoint = masterLink.endpoint();
            String credential = masterLink.token();
            io.execute(() -> {
                java.io.File file = null;
                try {
                    file = java.io.File.createTempFile("genesis-preview-", "." + extension, getCacheDir());
                    java.security.MessageDigest digest = java.security.MessageDigest.getInstance("SHA-256");
                    HttpURLConnection connection = LanLink.open(endpoint, "/master/api/cluster/work/tasks/" + taskId + "/artifact");
                    connection.setRequestProperty("Authorization", "Bearer " + credential);
                    try {
                        try (InputStream input = connection.getInputStream(); OutputStream output = new java.io.FileOutputStream(file)) {
                            byte[] buffer = new byte[65536];
                            long bytes = 0;
                            for (int count; (count = input.read(buffer)) != -1;) {
                                if ((bytes += count) > size) throw new java.io.IOException("Tamaño inesperado");
                                digest.update(buffer, 0, count);
                                output.write(buffer, 0, count);
                            }
                            if (bytes != size || !hash.equals(LanLink.hex(digest.digest())))
                                throw new java.io.IOException("Integridad incorrecta");
                        }
                    } finally { connection.disconnect(); }
                    java.io.File verified = file;
                    runOnUiThread(() -> {
                        preview.setEnabled(true);
                        if (!polling || !preview.isAttachedToWindow()) { verified.delete(); return; }
                        openStoredPreview(name, extension, verified);
                    });
                } catch (Exception failure) {
                    if (file != null) file.delete();
                    runOnUiThread(() -> { preview.setEnabled(true); if (polling) message("No se pudo verificar el archivo."); });
                }
            });
        });
        panel.addView(preview);
    }

    private void openStoredPreview(String name, String extension, java.io.File file) {
        View view;
        android.widget.VideoView player = new android.widget.VideoView(this);
        LinearLayout media = new LinearLayout(this);
        media.setOrientation(LinearLayout.VERTICAL);
        if ("txt".equals(extension)) {
            try (InputStream input = new java.io.FileInputStream(file)) {
                byte[] sample = new byte[16000];
                int read = input.read(sample);
                TextView document = text(read < 0 ? "" : new String(sample, 0, read, StandardCharsets.UTF_8), 14, TEXT, false);
                document.setTextIsSelectable(true);
                android.widget.ScrollView scroll = new android.widget.ScrollView(this);
                scroll.addView(document);
                view = scroll;
            } catch (java.io.IOException error) { file.delete(); return; }
        } else if (extension.matches("png|jpg|jpeg|webp")) {
            android.graphics.BitmapFactory.Options options = new android.graphics.BitmapFactory.Options();
            options.inJustDecodeBounds = true;
            android.graphics.BitmapFactory.decodeFile(file.getPath(), options);
            options.inSampleSize = 1;
            while (Math.max(options.outWidth, options.outHeight) / options.inSampleSize > 2048) options.inSampleSize *= 2;
            options.inJustDecodeBounds = false;
            android.widget.ImageView image = new android.widget.ImageView(this);
            image.setAdjustViewBounds(true);
            android.graphics.Bitmap bitmap = android.graphics.BitmapFactory.decodeFile(file.getPath(), options);
            if (bitmap == null) { file.delete(); message("Android no pudo abrir esta imagen."); return; }
            image.setImageBitmap(bitmap);
            android.view.ScaleGestureDetector scale = new android.view.ScaleGestureDetector(this,
                new android.view.ScaleGestureDetector.SimpleOnScaleGestureListener() {
                    @Override public boolean onScale(android.view.ScaleGestureDetector detector) {
                        float zoom = Math.max(1, Math.min(4, image.getScaleX() * detector.getScaleFactor()));
                        image.setScaleX(zoom);
                        image.setScaleY(zoom);
                        return true;
                    }
                });
            image.setOnTouchListener((v, event) -> { scale.onTouchEvent(event); return true; });
            view = image;
        } else {
            android.widget.MediaController controls = new android.widget.MediaController(this);
            player.setMediaController(controls);
            player.setVideoPath(file.getPath());
            boolean video = extension.matches("mp4|mov|webm");
            TextView details = text("Duración: No disponible", 12, MUTED, false);
            media.addView(details);
            media.addView(player, new LinearLayout.LayoutParams(-1, dp(video ? 220 : 1)));
            Button play = secondaryButton("Reproducir");
            play.setOnClickListener(v -> {
                if (player.isPlaying()) { player.pause(); play.setText("Reproducir"); }
                else { player.start(); play.setText("Pausar"); }
            });
            media.addView(play);
            player.setOnPreparedListener(ready -> {
                String duration = android.text.format.DateUtils.formatElapsedTime(ready.getDuration() / 1000L);
                details.setText("Duración: " + duration + (video
                    ? " · " + ready.getVideoWidth() + " × " + ready.getVideoHeight() : ""));
                if (video) player.seekTo(1);
            });
            player.setOnCompletionListener(ready -> play.setText("Reproducir"));
            player.setOnErrorListener((failed, what, extra) -> {
                play.setEnabled(false);
                details.setText("Formato no reproducible en este dispositivo.");
                return true;
            });
            view = media;
        }
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(name).setView(view)
            .setPositiveButton("Cerrar", null).create();
        dialog.setOnDismissListener(d -> { player.stopPlayback(); file.delete(); });
        dialog.show();
    }

    private void openTaskCouncil(String taskId) {
        if (!taskId.matches("[0-9a-f-]{36}")) return;
        String task = "/api/cluster/work/tasks/" + taskId;
        request("GET", task + "/council", null, data -> {
            StringBuilder details = new StringBuilder("Evaluaciones recibidas: ");
            JSONArray votes = data.optJSONArray("votes");
            details.append(votes == null ? 0 : votes.length()).append(" / ").append(data.optInt("assigned"));
            if (votes != null) for (int i = 0; i < votes.length(); i++) {
                JSONObject vote = votes.optJSONObject(i);
                if (vote != null) details.append("\n\n").append(vote.optString("node_id")).append(" · ")
                    .append(vote.optString("verdict")).append("\n").append(vote.optString("evidence"));
            }
            if (!data.isNull("recommendation")) details.append("\n\nRecomendación: ").append(data.optString("recommendation"));
            if (data.optBoolean("disagreement")) details.append("\n\nLos revisores discrepan.");
            new AlertDialog.Builder(this).setTitle("SYNAPSE COUNCIL")
                .setMessage(details.toString())
                .setNegativeButton("Cerrar", null)
                .setPositiveButton("Solicitar revisión interna", (d, w) ->
                    request("POST", task + "/prerender", "{\"reviewer\":\"none\"}", policy ->
                        request("POST", task + "/council", "{}", queued -> openTaskCouncil(taskId), this::message),
                        this::message)).show();
        }, this::message);
    }

    private void submitHomeReview(String taskId, String decision, String feedback) {
        JSONObject body = new JSONObject();
        try { body.put("decision", decision); body.put("feedback", feedback); }
        catch (Exception ignored) { return; }
        request("POST", "/api/cluster/work/tasks/" + taskId + "/review", body.toString(),
            result -> { message("Decisión guardada."); loadHomeData(); },
            error -> message("No se pudo guardar la decisión: " + error));
    }

    private void promptHomeReview(String taskId, String decision) {
        EditText reason = new EditText(this);
        reason.setHint("Indica el error y cómo corregirlo");
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle("revise".equals(decision) ? "Solicitar revisión" : "Rechazar resultado")
            .setView(reason)
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("Guardar", (dialog, which) -> {
                String feedback = reason.getText().toString().trim();
                if (feedback.isEmpty()) { message("Debes indicar el motivo para que el nodo pueda aprender."); return; }
                submitHomeReview(taskId, decision, feedback);
            }).show();
    }

    private static final String[] ORDER_LABELS = {
        "Vídeo · fábrica distribuida", "Guion o texto · Ollama del nodo",
        "Audio · voz WAV", "Imagen · tarjeta PNG", "Vídeo · tarjeta MP4", "Personaje 3D"
    };
    private static final String[] NODE_ENGINES = {"", "node_text", "node_audio", "node_image", "node_video", ""};
    private String orderDraft = "";

    private int suggestedOrder(String instruction) {
        String words = java.text.Normalizer.normalize(instruction.toLowerCase(java.util.Locale.ROOT),
            java.text.Normalizer.Form.NFD).replaceAll("\\p{M}+", "");
        if (words.matches("(?s).*\\b(3d|modelado)\\b.*")) return 5;
        if (words.matches("(?s).*\\b(video|render|renderizado)\\b.*")) return 0;
        if (words.matches("(?s).*\\b(imagen|ilustracion|foto)\\b.*")) return 3;
        if (words.matches("(?s).*\\b(audio|voz|locucion)\\b.*")) return 2;
        if (words.matches("(?s).*\\b(guion|texto|articulo|redacta|escribe)\\b.*")) return 1;
        return -1;
    }

    private void planOrder(String instruction) {
        if (instruction.length() < 3) { message("Escribe una orden de al menos tres caracteres."); return; }
        new AlertDialog.Builder(this).setTitle("Confirma el tipo de encargo")
            .setSingleChoiceItems(ORDER_LABELS, suggestedOrder(instruction), (dialog, choice) -> {
                dialog.dismiss();
                if (choice == 5) { message("La centralita no anuncia un motor de personajes 3D."); return; }
                if (choice == 0) { confirmVideoOrder(instruction); return; }
                request("GET", "/api/network", null, network -> chooseOrderNode(instruction, choice, network), this::message);
            }).setNegativeButton("Cancelar", null).show();
    }

    private void confirmVideoOrder(String instruction) {
        if (instruction.length() > 500) { message("La fábrica admite órdenes de vídeo de hasta 500 caracteres."); return; }
        new AlertDialog.Builder(this).setTitle(ORDER_LABELS[0])
            .setMessage(instruction + "\n\nLa centralita asignará guion, audio, recursos y render. Se solicitará tu revisión antes de continuar con el montaje.")
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("Autorizar orden", (dialog, which) -> {
                try {
                    String body = new JSONObject().put("tema", instruction).put("require_master_review", true).toString();
                    request("POST", "/crear-short-distribuido", body, result -> {
                        orderDraft = "";
                        openStudioPage("Production Flow");
                        message("Orden registrada · " + result.optString("workflow_id") + "\n" + result.optString("status"));
                    }, this::message);
                } catch (org.json.JSONException invalid) { message("No se pudo preparar la orden."); }
            }).show();
    }

    private boolean includes(JSONArray values, String expected) {
        for (int i = 0; values != null && i < values.length(); i++) if (expected.equals(values.optString(i))) return true;
        return false;
    }

    private java.util.List<JSONObject> eligibleOrderNodes(JSONObject network, String engine) {
        JSONArray nodes = network.optJSONArray("nodes");
        String department = "node_text".equals(engine) ? "script" : "audio";
        java.util.List<JSONObject> eligible = new java.util.ArrayList<>();
        for (int i = 0; nodes != null && i < nodes.length(); i++) {
            JSONObject node = nodes.optJSONObject(i);
            if (node != null && node.optString("id").startsWith("android-") && "online".equals(node.optString("status"))
                    && includes(node.optJSONArray("capabilities"), engine)
                    && includes(node.optJSONArray("departments"), department)) eligible.add(node);
        }
        return eligible;
    }

    private void chooseOrderNode(String instruction, int choice, JSONObject network) {
        if (!masterLink.hasCredential()) { message("Vincula MASTER con AutoLink para enviar órdenes al nodo."); return; }
        String engine = NODE_ENGINES[choice];
        java.util.List<JSONObject> eligible = eligibleOrderNodes(network, engine);
        if (eligible.isEmpty()) { message("Sin nodos Android conectados y autorizados para " + ORDER_LABELS[choice] + "."); return; }
        String[] names = new String[eligible.size()];
        for (int i = 0; i < names.length; i++) names[i] = eligible.get(i).optString("name");
        new AlertDialog.Builder(this).setTitle("Elige el nodo para " + ORDER_LABELS[choice])
            .setItems(names, (dialog, index) -> confirmNodeOrder(instruction, choice, eligible.get(index)))
            .setNegativeButton("Cancelar", null).show();
    }

    private void editQueuedOrder(JSONObject task) {
        request("GET", "/api/network", null, network -> {
            java.util.List<JSONObject> nodes = eligibleOrderNodes(network, task.optString("kind"));
            if (nodes.isEmpty()) { message("No hay nodos compatibles conectados."); return; }
            LinearLayout form = new LinearLayout(this);
            form.setOrientation(LinearLayout.VERTICAL);
            form.setPadding(dp(18), 0, dp(18), 0);
            EditText instruction = new EditText(this);
            JSONObject payload = task.optJSONObject("payload");
            instruction.setText(firstField(payload, "instruction"));
            instruction.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(1500)});
            form.addView(instruction);
            form.addView(text("Nodo de destino", 13, TEXT, false));
            Spinner target = new Spinner(this);
            ArrayAdapter<String> names = new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item);
            String currentNode = firstField(payload, "target_node_id");
            int selected = 0;
            for (int i = 0; i < nodes.size(); i++) {
                JSONObject node = nodes.get(i);
                names.add(node.optString("name"));
                if (currentNode.equals(node.optString("id"))) selected = i;
            }
            target.setAdapter(names);
            target.setSelection(selected);
            form.addView(target);
            form.addView(text("Prioridad · 1 es la más alta", 13, TEXT, false));
            Spinner priority = new Spinner(this);
            ArrayAdapter<Integer> priorities = new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item);
            for (int number = 1; number <= 10; number++) priorities.add(number);
            priority.setAdapter(priorities);
            priority.setSelection(payload == null ? 4 : Math.max(0, Math.min(9, payload.optInt("_priority", 5) - 1)));
            form.addView(priority);
            AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Editar orden en cola")
                .setView(form).setNegativeButton("Cancelar", null).setPositiveButton("Guardar", null).create();
            dialog.show();
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                String prompt = instruction.getText().toString().trim();
                if (prompt.isEmpty()) { instruction.setError("Escribe una instrucción"); return; }
                try {
                    String destination = nodes.get(target.getSelectedItemPosition()).optString("id");
                    JSONObject body = new JSONObject().put("instruction", prompt).put("node_id", destination)
                        .put("priority", priority.getSelectedItemPosition() + 1);
                    dialog.dismiss();
                    request("PUT", "/api/cluster/work/orders/" + task.optString("id"), body.toString(), result -> {
                        if ("Inicio".equals(currentPage)) {
                            expandedHomeNode = result.optString("node_id");
                            homeTasks = new JSONArray();
                            renderHomeDetails();
                            loadSelectedNodeTasks();
                        }
                    }, this::message);
                } catch (org.json.JSONException invalid) { message("No se pudo preparar la edición."); }
            });
        }, this::message);
    }

    private void confirmNodeOrder(String instruction, int choice, JSONObject node) {
        String id = node.optString("id");
        new AlertDialog.Builder(this).setTitle("Autorizar encargo")
            .setMessage(ORDER_LABELS[choice] + " → " + node.optString("name") + "\n\n" + instruction)
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("Enviar", (dialog, which) -> {
                try {
                    JSONObject body = new JSONObject().put("kind", NODE_ENGINES[choice])
                        .put("node_id", id).put("instruction", instruction);
                    request("POST", "/api/cluster/work/orders", body.toString(), result -> {
                        orderDraft = "";
                        if ("Inicio".equals(currentPage)) {
                            expandedHomeNode = id;
                            homeTasks = new JSONArray();
                            homeTaskError = "";
                            renderPage();
                            loadSelectedNodeTasks();
                        }
                        message("Tarea " + result.optString("task_id") + " · " + result.optString("status"));
                    }, this::message);
                } catch (org.json.JSONException invalid) { message("No se pudo preparar la orden."); }
            }).show();
    }

    private void renderHome() {
        nav.setVisibility(View.GONE);
        // Acceso directo a órdenes: no ocultar el control de producción tras otros módulos.
        LinearLayout commandPanel = card();
        commandPanel.addView(text("CENTRO DE ÓRDENES · MASTER", 19, TEXT, true));
        Button multimodal = actionButton("CENTRO DE PRODUCCIÓN — ÓRDENES MASTER");
        multimodal.setOnClickListener(v -> productionOrders.open());
        commandPanel.addView(multimodal);
        Button localMedia = secondaryButton("Motores de este MASTER");
        localMedia.setOnClickListener(v -> localStudio.open());
        commandPanel.addView(localMedia);
        EditText order = new EditText(this);
        order.setTextColor(TEXT);
        order.setHintTextColor(MUTED);
        order.setHint("Escribe una orden de producción");
        order.setText(orderDraft);
        order.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(1500)});
        order.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence value, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence value, int start, int before, int count) { orderDraft = value.toString(); }
            @Override public void afterTextChanged(android.text.Editable value) {}
        });
        commandPanel.addView(order);
        Button sendOrder = actionButton("PREPARAR ORDEN");
        sendOrder.setOnClickListener(v -> planOrder(orderDraft.trim()));
        commandPanel.addView(sendOrder);
        Button orchestraOrder = secondaryButton("NUEVO OBJETIVO PARA AGENTES");
        orchestraOrder.setOnClickListener(v -> openOrchestra());
        commandPanel.addView(orchestraOrder);
        Button productionStatus = secondaryButton("VER ESTADO DE PRODUCCIÓN");
        productionStatus.setOnClickListener(v -> { openStudioPage("Production Flow"); refreshNetwork(); });
        commandPanel.addView(productionStatus);
        content.addView(commandPanel);
        JSONArray nodes = synapseConnected ? liveTopology.optJSONArray("nodes") : null;
        if (nodes == null) nodes = lastNetwork.optJSONArray("nodes");
        if (homeMap == null) {
            homeMap = new NeuralMap(this);
            homeMap.setListener((id, transfer) -> {
                if (transfer != null) { showTransfer(transfer); return; }
                expandedHomeNode = id.equals(expandedHomeNode) ? null : id;
                homeTasks = new JSONArray();
                homeTaskError = "";
                renderHomeDetails();
                loadSelectedNodeTasks();
            });
        }
        neuralMap = homeMap;
        homeMap.setData(nodes);
        homeMap.setConnected(synapseConnected);
        homeMap.transfers(activeTransfers, transferHistory);
        content.addView(homeMap, new LinearLayout.LayoutParams(-1, dp(365)));
        homeDetails = new LinearLayout(this);
        homeDetails.setOrientation(LinearLayout.VERTICAL);
        content.addView(homeDetails);
        renderHomeDetails();
    }

    private JSONObject cachedNode(String id) {
        JSONObject latest = liveNode(id);
        if (synapseConnected && latest != null) return latest;
        JSONArray nodes = lastNetwork.optJSONArray("nodes");
        for (int i = 0; nodes != null && i < nodes.length(); i++) {
            JSONObject node = nodes.optJSONObject(i);
            if (node != null && id.equals(node.optString("id"))) return node;
        }
        return latest;
    }

    private void renderHomeDetails() {
        if (homeDetails == null) return;
        homeDetails.removeAllViews();
        homeTelemetry = null;
        homeProduction = null;
        String id = expandedHomeNode;
        if (id == null) return;
        JSONObject node = cachedNode(id);
        LinearLayout nodeCard = card();
        nodeCard.addView(text(node == null ? entityName(id) : node.optString("name", id), 19, TEXT, true));
        homeTelemetry = new LinearLayout(this);
        homeTelemetry.setOrientation(LinearLayout.VERTICAL);
        nodeCard.addView(homeTelemetry);
        homeProduction = new LinearLayout(this);
        homeProduction.setOrientation(LinearLayout.VERTICAL);
        nodeCard.addView(homeProduction);
        renderHomeTelemetry();
        renderHomeProduction();
        if (!homeTaskError.isEmpty()) showNodeText(nodeCard, "ERROR AL CONSULTAR TAREAS", homeTaskError);
        java.util.List<JSONObject> running = new java.util.ArrayList<>();
        for (int i = 0; i < homeTasks.length(); i++) {
            JSONObject task = homeTasks.optJSONObject(i);
            if (task != null && id.equals(task.optString("assigned_node")) && "running".equals(task.optString("status")))
                running.add(task);
        }
        if (!running.isEmpty()) {
            JSONObject selected = running.get(0);
            for (JSONObject task : running)
                if (currentWorkId.equals(task.optString("id"))) selected = task;
            currentWorkId = selected.optString("id");
            nodeCard.addView(text("TRABAJO ACTUAL", 15, TEXT, true));
            if (running.size() > 1) {
                Button choose = secondaryButton("Cambiar tarea activa");
                choose.setOnClickListener(v -> {
                    String[] labels = new String[running.size()];
                    for (int i = 0; i < labels.length; i++) {
                        JSONObject task = running.get(i);
                        labels[i] = task.optString("kind") + " · " + task.optString("id");
                    }
                    new AlertDialog.Builder(this).setTitle("Tareas activas").setItems(labels, (dialog, index) -> {
                        currentWorkId = running.get(index).optString("id");
                        renderHomeDetails();
                    }).setNegativeButton("Cerrar", null).show();
                });
                nodeCard.addView(choose);
            }
        }
        Button recent = secondaryButton(showRecentWork ? "Ocultar resultados recientes" : "Resultados recientes");
        recent.setOnClickListener(v -> { showRecentWork = !showRecentWork; renderHomeDetails(); });
        nodeCard.addView(recent);
        int shown = 0;
        for (int t = 0; t < homeTasks.length(); t++) {
            JSONObject task = homeTasks.optJSONObject(t);
            if (task == null) continue;
            String owner = firstField(task, "assigned_node", "node_id", "worker_id");
            JSONObject payload = task.optJSONObject("payload");
            if (!id.equals(owner) && !id.equals(firstField(payload, "target_node_id"))) continue;
            String state = task.optString("status");
            if ("running".equals(state)) {
                if (!currentWorkId.equals(task.optString("id"))) continue;
            } else if (!"queued".equals(state) && !showRecentWork) continue;
            shown++;
            nodeCard.addView(text("TAREA · " + firstField(task, "kind", "type", "department")
                + " · " + task.optString("status", ""), 12, GREEN, true));
            JSONObject result = task.optJSONObject("result");
            showNodeText(nodeCard, "ENCARGO", firstField(payload, "title", "instructions", "instruction"));
            showNodeText(nodeCard, "RESULTADO", firstField(result, "output", "text"));
            showNodeText(nodeCard, "ERROR", firstField(task, "error"));
            showNodeText(nodeCard, "MOTOR", firstField(payload, "engine", "tool", "ai_model"));
            showNodeText(nodeCard, "PROGRESO", task.isNull("progress") ? "No disponible" : task.optString("progress"));
            showStoredArtifact(nodeCard, task.optString("id"), result);
            if ("running".equals(state) && (result == null || (result.optJSONObject("artifact") == null
                    && firstField(result, "output", "text").isEmpty())))
                nodeCard.addView(text("Aún no hay un avance disponible", 12, MUTED, false));
            long updated = task.optLong("updated_at");
            if (updated > 0) showNodeText(nodeCard, "ÚLTIMA ACTUALIZACIÓN",
                java.text.DateFormat.getDateTimeInstance().format(new java.util.Date(updated * 1000L)));
            showNodeText(nodeCard, "REVISIÓN DE", firstField(task, "revision_of"));
            showNodeText(nodeCard, "OBSERVACIONES", firstField(task, "master_feedback"));
            String taskStatus = task.optString("status");
            String taskId = task.optString("id");
            if (taskId.matches("[0-9a-f-]{36}")) {
                if (masterLink.hasCredential() && "queued".equals(taskStatus)
                        && java.util.Arrays.asList(NODE_ENGINES).contains(task.optString("kind", "unknown"))
                        && !task.optString("kind").isEmpty()) {
                    Button edit = secondaryButton("Cambiar instrucciones, nodo o prioridad");
                    edit.setOnClickListener(v -> editQueuedOrder(task));
                    nodeCard.addView(edit);
                }
                if ("queued".equals(taskStatus) || "failed".equals(taskStatus)) {
                    boolean queued = "queued".equals(taskStatus);
                    String label = queued ? "Cancelar tarea en cola" : "Reintentar tarea";
                    Button control = secondaryButton(label);
                    control.setOnClickListener(v -> new AlertDialog.Builder(this).setTitle(label)
                        .setMessage(taskId).setNegativeButton("Volver", null)
                        .setPositiveButton("Confirmar", (dialog, which) -> request("POST",
                            "/api/production/tasks/" + taskId + (queued ? "/cancel" : "/retry"),
                            "{}", resultState -> loadSelectedNodeTasks(), this::message)).show());
                    nodeCard.addView(control);
                } else if ("running".equals(taskStatus)) {
                    nodeCard.addView(text("Este motor no admite pausa individual ni límites de recursos desde MASTER.", 12, MUTED, false));
                }
            }
            if ("completed".equals(taskStatus)) {
                if (task.optString("kind").matches("script|text")) {
                    Button council = secondaryButton("Consejo de revisión");
                    council.setOnClickListener(v -> openTaskCouncil(taskId));
                    nodeCard.addView(council);
                }
                String decision = task.optString("master_decision", "");
                if ("null".equals(decision)) decision = "";
                if (!decision.isEmpty()) {
                    nodeCard.addView(text("DECISIÓN MASTER: " + decision.toUpperCase(java.util.Locale.ROOT), 12, GREEN, true));
                } else if (!taskId.isEmpty()) {
                    nodeCard.addView(text("RESULTADO PENDIENTE DE TU APROBACIÓN", 12, GREEN, true));
                    Button approve = actionButton("APROBAR");
                    approve.setOnClickListener(v -> submitHomeReview(taskId, "approved", ""));
                    nodeCard.addView(approve);
                    Button revise = secondaryButton("SOLICITAR REVISIÓN");
                    revise.setOnClickListener(v -> promptHomeReview(taskId, "revise"));
                    nodeCard.addView(revise);
                    Button reject = secondaryButton("RECHAZAR");
                    reject.setOnClickListener(v -> promptHomeReview(taskId, "rejected"));
                    nodeCard.addView(reject);
                }
            }
            if (shown >= 12) break;
        }
        if (shown == 0 && node != null && homeTaskError.isEmpty())
            nodeCard.addView(text("Sin tareas recibidas para este nodo.", 12, MUTED, false));
        Button close = secondaryButton("Cerrar información");
        close.setOnClickListener(v -> { expandedHomeNode = null; renderHomeDetails(); });
        nodeCard.addView(close);
        homeDetails.addView(nodeCard);
    }

    private void renderHomeProduction() {
        if (homeProduction == null || expandedHomeNode == null) return;
        homeProduction.removeAllViews();
        JSONArray workflows = liveTopology.optJSONArray("workflows");
        JSONArray tasks = liveTopology.optJSONArray("tasks");
        String[] keys = {"script_task_id", "audio_task_id", "assets_task_id", "render_task_id"};
        String[] labels = {"Guion", "Audio", "Recursos", "Render"};
        for (int w = 0, shown = 0; workflows != null && w < workflows.length() && shown < 3; w++) {
            JSONObject workflow = workflows.optJSONObject(w);
            if (workflow == null) continue;
            JSONObject[] stages = new JSONObject[keys.length];
            boolean related = "genesis-central".equals(expandedHomeNode) || "genesis-factory".equals(expandedHomeNode);
            for (int k = 0; k < keys.length; k++) {
                String taskId = firstField(workflow, keys[k]);
                if (taskId.isEmpty()) continue;
                for (int i = 0; tasks != null && i < tasks.length(); i++) {
                    JSONObject task = tasks.optJSONObject(i);
                    if (task != null && taskId.equals(task.optString("id"))) {
                        stages[k] = task;
                        related |= expandedHomeNode.equals(task.optString("node_id"));
                        break;
                    }
                }
            }
            if (!related) continue;
            shown++;
            TextView title = text(workflow.optString("stage", "No disponible") + " · "
                + workflow.optString("status", "No disponible"), 13, GREEN, true);
            title.setPadding(0, dp(12), 0, dp(4));
            homeProduction.addView(title);
            for (int i = 0; i < labels.length; i++) {
                JSONObject task = stages[i];
                String state = task == null ? "No disponible" : task.optString("status", "No disponible");
                String worker = firstField(task, "node_name");
                String row = (i == 0 ? "" : "↓  ") + labels[i] + " · " + state;
                if (!worker.isEmpty()) row += " · " + worker;
                homeProduction.addView(text(row, 13, "running".equals(state) ? GREEN : TEXT, false));
            }
        }
    }

    private void renderHomeTelemetry() {
        if (homeTelemetry == null || expandedHomeNode == null) return;
        homeTelemetry.removeAllViews();
        String id = expandedHomeNode;
        JSONObject node = cachedNode(id);
        JSONObject metadata = node == null ? null : node.optJSONObject("metadata");
        JSONObject metrics = node == null ? null : node.optJSONObject("telemetry");
        if (metrics == null && metadata != null) metrics = metadata.optJSONObject("telemetry");
        if ("genesis-central".equals(id)) metrics = liveTopology.optJSONObject("central_telemetry");
        if (!synapseConnected) homeTelemetry.addView(text("Telemetría en directo sin conexión", 12, MUTED, false));
        if (node != null) {
            String state = "online".equals(node.optString("status"))
                ? (node.optInt("active_tasks") > 0 ? "Trabajando" : "Conectado") : node.optString("status");
            homeTelemetry.addView(text(state + " · " + node.optString("role", "No disponible"), 13, GREEN, true));
            double seen = node.optDouble("last_seen");
            String when = Double.isFinite(seen) && seen > 0
                ? java.text.DateFormat.getDateTimeInstance().format(new java.util.Date((long) (seen * 1000)))
                : "No disponible";
            homeTelemetry.addView(text("Última comunicación · " + when, 12, MUTED, false));
        }
        LinearLayout compute = new LinearLayout(this);
        compute.addView(statBox("CPU", metric(metrics, "cpu_percent", "%")));
        compute.addView(statBox("GPU", metric(metrics, "gpu_percent", "%")));
        compute.addView(statBox("VRAM", metric(metrics, "vram_mb", "MiB")));
        homeTelemetry.addView(compute);
        LinearLayout memory = new LinearLayout(this);
        memory.addView(statBox("RAM USADA", metric(metrics, "ram_used_mb", "MiB")));
        memory.addView(statBox("RAM DISPONIBLE", metric(metrics, "ram_available_mb", "MiB")));
        memory.addView(statBox("TEMPERATURA", metric(metrics, "cpu_temperature_c", "°C")));
        homeTelemetry.addView(memory);
        CpuHistory samples = cpuHistory.get(id);
        if (samples != null && samples.points.size() > 0) {
            homeTelemetry.addView(text("CPU · muestra de las últimas lecturas", 12, MUTED, false));
            homeTelemetry.addView(new CpuChart(this, samples.points), new LinearLayout.LayoutParams(-1, dp(60)));
        }
    }

    private void recordCpu(String id, JSONObject metrics, double time) {
        if (metrics == null || !Double.isFinite(time)) return;
        double cpu = metrics.optDouble("cpu_percent");
        if (!Double.isFinite(cpu) || cpu < 0 || cpu > 100) return;
        CpuHistory history = cpuHistory.computeIfAbsent(id, key -> new CpuHistory());
        if (time <= history.lastSeen) return;
        history.lastSeen = time;
        if (history.points.size() == 30) history.points.removeFirst();
        history.points.addLast((float) cpu);
    }

    private static final class CpuHistory {
        double lastSeen;
        final java.util.ArrayDeque<Float> points = new java.util.ArrayDeque<>();
    }

    private static final class CpuChart extends View {
        private final Float[] points;
        private final android.graphics.Paint paint = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);

        CpuChart(android.content.Context context, java.util.ArrayDeque<Float> points) {
            super(context);
            this.points = points.toArray(new Float[0]);
            setContentDescription("Historial de CPU: " + java.util.Arrays.toString(this.points));
        }

        @Override protected void onDraw(android.graphics.Canvas canvas) {
            paint.setColor(MUTED);
            paint.setStrokeWidth(1);
            for (float line : new float[]{.1f, .5f, .9f})
                canvas.drawLine(0, getHeight() * line, getWidth(), getHeight() * line, paint);
            paint.setColor(GREEN);
            paint.setStrokeWidth(3);
            float lastX = 0, lastY = 0;
            for (int i = 0; i < points.length; i++) {
                float x = 4 + (getWidth() - 8) * (points.length == 1 ? .5f : (float) i / (points.length - 1));
                float y = getHeight() * (.9f - .8f * points[i] / 100);
                if (i > 0) canvas.drawLine(lastX, lastY, x, y, paint);
                canvas.drawCircle(x, y, 3, paint);
                lastX = x;
                lastY = y;
            }
        }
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
        c.addView(text("MASTER puede pausar la entrada de nuevas tareas, consultar la actividad, cancelar trabajos aún en cola y reintentar tareas fallidas.", 13, MUTED, false));
        Button refresh = actionButton("ACTUALIZAR ACTIVIDAD");
        refresh.setOnClickListener(v -> { refreshAll(); refreshNetwork(); loadQueueState(); });
        c.addView(refresh);
        Button queue = secondaryButton(queuePaused ? "REANUDAR PRODUCCIÓN" : "PAUSAR NUEVAS TAREAS");
        queue.setOnClickListener(v -> {
            JSONObject body = new JSONObject();
            try { body.put("paused", !queuePaused); } catch (Exception ignored) {}
            request("PUT", "/api/production/queue", body.toString(), result -> {
                queuePaused = result.optBoolean("paused");
                renderPage();
            }, error -> message(error));
        });
        c.addView(queue);
        c.addView(text(queuePaused ? "COLA PAUSADA · Las tareas ya iniciadas continúan." : "COLA ACTIVA · Los nodos pueden recibir nuevos trabajos.", 11, queuePaused ? Color.rgb(255,190,90) : GREEN, true));
        content.addView(c);

        LinearLayout info = card();
        info.addView(text("Conexión", 16, TEXT, true));
        info.addView(text("Servidor: " + (server().isEmpty() ? "No configurado" : server()), 12, MUTED, false));
        info.addView(text("Autenticación: " + (token().isEmpty() ? "Pendiente" : "Token MASTER guardado"), 12, MUTED, false));
        content.addView(info);

        LinearLayout activity = card();
        activity.addView(text("Actividad de la fábrica", 17, TEXT, true));
        JSONArray tasks = lastNetwork.optJSONArray("tasks");
        if (tasks == null || tasks.length() == 0) {
            activity.addView(text("No hay tareas recientes. Actualiza la actividad o envía una nueva orden.", 12, MUTED, false));
        } else {
            for (int i=0; i<Math.min(tasks.length(), 15); i++) {
                JSONObject task = tasks.optJSONObject(i); if (task == null) continue;
                String taskId = task.optString("id", "");
                String state = task.optString("status", "queued").toLowerCase();
                activity.addView(text(task.optString("kind", "tarea").toUpperCase() + " · " + state.toUpperCase(), 12, TEXT, true));
                activity.addView(text("Nodo: " + task.optString("node_name", "Sin asignar") + " · " + taskId, 10, MUTED, false));
                if ("queued".equals(state) || "failed".equals(state)) {
                    Button action = secondaryButton("queued".equals(state) ? "Cancelar tarea" : "Reintentar tarea");
                    action.setOnClickListener(v -> request("POST", "/api/production/tasks/" + taskId + ( "queued".equals(state) ? "/cancel" : "/retry"), "{}", result -> {
                        message("Estado actualizado: " + result.optString("status"));
                        refreshNetwork();
                    }, error -> message(error)));
                    activity.addView(action);
                }
            }
        }
        content.addView(activity);
    }

    private void loadQueueState() {
        request("GET", "/api/production/queue", null, data -> {
            queuePaused = data.optBoolean("paused");
            if (currentPage.equals("Producción")) renderPage();
        }, error -> message("No se pudo consultar la cola: " + error));
    }

    private void renderNodes() {
        LinearLayout c = card();
        c.addView(text("NEURAL LIVE NETWORK", 21, TEXT, true));
        synapseStatus = text(synapseLabel, 13, MUTED, false);
        c.addView(synapseStatus);
        neuralMap = new NeuralMap(this);
        neuralMap.setListener((id, transfer) -> {
            if (transfer == null) showLiveEntity(id);
            else showTransfer(transfer);
        });
        JSONArray devices = liveTopology.optJSONArray("nodes");
        neuralMap.setData(devices == null ? lastNetwork.optJSONArray("nodes") : devices);
        neuralMap.setConnected(synapseConnected);
        neuralMap.transfers(activeTransfers, transferHistory);
        c.addView(neuralMap, new LinearLayout.LayoutParams(-1, dp(365)));
        c.addView(text("Pellizca para ampliar. Arrastra el mapa y toca un nodo o pulso para ver su ficha.", 12, MUTED, false));
        Button history = secondaryButton("Transferencias");
        history.setOnClickListener(v -> showTransfers());
        c.addView(history);
        Button production = secondaryButton("Historial de producción");
        production.setOnClickListener(v -> showProductionHistory());
        c.addView(production);
        Button performance = secondaryButton("COMPARAR RENDIMIENTO"); performance.setOnClickListener(v -> showPerformance()); c.addView(performance);
        c.addView(text("Equipos registrados y tareas asignadas en la LAN.", 13, MUTED, false));
        Button refresh = actionButton("ACTUALIZAR NODOS");
        refresh.setOnClickListener(v -> refreshNetwork());
        c.addView(refresh);
        Button autoLink = actionButton("APROBAR NUEVOS NODOS");
        autoLink.setOnClickListener(v -> showAutoLinkRequests());
        c.addView(autoLink);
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
                if (deps != null) item.addView(text("Departamentos: " + deps.toString(), 12, MUTED, false));
                Button roles = secondaryButton("Administrar departamentos"); roles.setOnClickListener(v -> editDepartments(n)); item.addView(roles);
                JSONObject metadata = n.optJSONObject("metadata");
                if (metadata != null && metadata.optBoolean("autolink")) {
                    Button revoke = secondaryButton("Revocar AutoLink");
                    revoke.setOnClickListener(v -> new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
                        .setMessage("¿Revocar la vinculación de " + n.optString("name") + "?")
                        .setNegativeButton("Cancelar", null)
                        .setPositiveButton("Revocar", (dialog, which) ->
                            request("DELETE", "/api/autolink/nodes/" + n.optString("id"), null,
                                result -> refreshNetwork(), error -> message(error)))
                        .show());
                    item.addView(revoke);
                }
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


    private void syncSynapse() {
        if (synapse == null || masterLink == null) return;
        Endpoint endpoint = masterLink.endpoint();
        if (polling && "Nodos".equals(currentPage) && endpoint != null && !masterLink.token().isEmpty()) {
            synapse.start(endpoint, masterLink.token());
        } else {
            synapse.stop();
            showSynapseStatus(masterLink.hasCredential() ? "SYNAPSE · Sin conexión" :
                "Vincula MASTER con AutoLink en Ajustes para activar SYNAPSE.", false);
        }
    }

    private void showSynapseStatus(String status, boolean connected) {
        synapseLabel = status;
        synapseConnected = connected;
        if (!connected) activeTransfers = new JSONArray();
        if (synapseStatus != null) synapseStatus.setText(status);
        if (neuralMap != null) neuralMap.setConnected(connected);
        if ("Inicio".equals(currentPage)) renderHomeTelemetry();
    }

    private void updateSynapse(JSONObject update) {
        if ("topology".equals(update.optString("type"))) {
            liveTopology = update;
            JSONArray nodes = update.optJSONArray("nodes");
            if (neuralMap != null) neuralMap.setData(nodes);
            recordCpu("genesis-central", update.optJSONObject("central_telemetry"), android.os.SystemClock.elapsedRealtime());
            for (int i = 0; nodes != null && i < nodes.length(); i++) {
                JSONObject node = nodes.optJSONObject(i);
                if (node != null && "online".equals(node.optString("status")))
                    recordCpu(node.optString("id"), node.optJSONObject("telemetry"), node.optDouble("last_seen"));
            }
            if ("Inicio".equals(currentPage)) {
                renderHomeTelemetry();
                renderHomeProduction();
            }
        } else if ("snapshot".equals(update.optString("type"))) {
            if (update.has("active")) activeTransfers = update.optJSONArray("active");
            if (update.has("history")) transferHistory = update.optJSONArray("history");
            if (update.has("production")) updateProductionStatus(update.optJSONArray("production"));
            if (neuralMap != null) neuralMap.transfers(update.optJSONArray("active"), update.optJSONArray("history"));
        }
    }

    private void updateProductionStatus(JSONArray rows) {
        if (rows == null) return;
        productionHistory = rows;
        boolean newResult = false;
        java.util.Set<String> visible = new java.util.HashSet<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject item = rows.optJSONObject(i);
            if (item != null && "processed".equals(item.optString("state"))) {
                String task = item.optString("task_id");
                if (!task.isEmpty()) {
                    visible.add(task);
                    newResult |= !shownResults.contains(task);
                }
            }
        }
        shownResults.clear();
        shownResults.addAll(visible);
        if (productionBaseline && newResult && polling) {
            android.widget.Toast.makeText(this, "Nuevo resultado de producción disponible", android.widget.Toast.LENGTH_SHORT).show();
            if ("Inicio".equals(currentPage)) loadSelectedNodeTasks();
        }
        productionBaseline = true;
    }

    private String entityName(String id) {
        if ("genesis-central".equals(id)) return "GENESIS CENTRAL";
        if ("genesis-factory".equals(id)) return "FÁBRICA IA";
        if ("production-client".equals(id)) return "Cliente web";
        JSONObject node = liveNode(id);
        return node == null ? id : node.optString("name", id);
    }

    private JSONObject liveNode(String id) {
        JSONArray nodes = liveTopology.optJSONArray("nodes");
        if (nodes == null) return null;
        for (int i = 0; i < nodes.length(); i++) {
            JSONObject node = nodes.optJSONObject(i);
            if (node != null && id.equals(node.optString("id"))) return node;
        }
        return null;
    }

    private String metric(JSONObject device, String name, String unit) {
        return device == null || device.isNull(name) ? "No disponible" : device.optString(name) + " " + unit;
    }

    private void showLiveEntity(String id) {
        JSONObject node = liveNode(id);
        JSONObject metrics = node == null ? null : node.optJSONObject("telemetry");
        if ("genesis-central".equals(id)) metrics = liveTopology.optJSONObject("central_telemetry");
        StringBuilder text = new StringBuilder();
        if (!synapseConnected) text.append("Última información recibida\n\n");
        text.append("CPU: ").append(metric(metrics, "cpu_percent", "%"))
            .append("\nCPU de la app: ").append(metric(metrics, "app_cpu_percent", "%"))
            .append("\nGPU: ").append(metric(metrics, "gpu_percent", "%"))
            .append("\nRAM disponible: ").append(metric(metrics, "ram_available_mb", "MiB"))
            .append("\nAlmacenamiento libre: ").append(metric(metrics, "disk_free_gb", "GiB"))
            .append("\nTemperatura CPU: ").append(metric(metrics, "cpu_temperature_c", "°C"))
            .append("\nTemperatura batería: ").append(metric(metrics, "battery_temperature_c", "°C"))
            .append("\nBatería: ").append(metric(metrics, "battery_percent", "%"))
            .append("\nRed recibida: ").append(metric(metrics, "network_rx_bytes", "B"))
            .append("\nRed enviada: ").append(metric(metrics, "network_tx_bytes", "B"));
        if (node != null) {
            text.append("\n\nEstado: ").append(node.optString("status"))
                .append("\nDepartamentos: ").append(node.optJSONArray("departments"))
                .append("\nTareas activas: ").append(node.optInt("active_tasks"));
            JSONObject performance = liveTopology.optJSONObject("performance");
            JSONObject stats = performance == null ? null : performance.optJSONObject(id);
            if (stats != null) text.append("\nTareas completadas: ").append(stats.optInt("completed"))
                .append("\nTiempo medio desde la creación: ")
                .append(String.format(java.util.Locale.getDefault(), "%.1f s", stats.optDouble("mean_elapsed_seconds")));
            JSONArray tasks = liveTopology.optJSONArray("tasks");
            for (int i = 0; tasks != null && i < tasks.length(); i++) {
                JSONObject task = tasks.optJSONObject(i);
                if (task != null && id.equals(task.optString("node_id"))) {
                    text.append("\n").append(task.optString("kind")).append(" · ").append(task.optString("status"));
                }
            }
        }
        new AlertDialog.Builder(this).setTitle(entityName(id)).setMessage(text).setPositiveButton("Cerrar", null).show();
    }

    private String bytes(long value) {
        return android.text.format.Formatter.formatShortFileSize(this, value);
    }

    private void showTransfer(JSONObject transfer) {
        long total = transfer.optLong("total"), moved = transfer.optLong("bytes");
        float progress = NeuralMap.progress(moved, total);
        String now = progress < 0 ? "Tamaño total no disponible" : Math.round(100 * progress) + "% de " + bytes(total);
        String description = entityName(transfer.optString("origin")) + " → " + entityName(transfer.optString("destination"))
            + "\n" + bytes(moved) + " transferidos · " + now
            + "\nVelocidad medida: " + bytes(transfer.optLong("rate")) + "/s"
            + "\nTipo: " + transfer.optString("kind")
            + "\nEstado: " + transferState(transfer.optString("state"))
            + "\nTransporte: " + ("local".equals(transfer.optString("transport")) ? "Copia local" : transfer.optString("transport", "HTTP").toUpperCase(java.util.Locale.ROOT))
            + "\nTarea: " + transfer.optString("task_id", "No disponible");
        new AlertDialog.Builder(this).setTitle(transfer.optString("name")).setMessage(description)
            .setPositiveButton("Cerrar", null).show();
    }

    private static String transferState(String state) {
        switch (state) {
            case "started": return "Iniciada";
            case "progress": return "En curso";
            case "complete": return "Finalizada";
            case "cancelled": return "Cancelada";
            case "interrupted": return "Interrumpida";
            default: return "Error";
        }
    }

    private void showTransfers() {
        JSONArray active = activeTransfers;
        JSONArray history = transferHistory;
        int count = active.length() + history.length();
        if (count == 0) { message("Todavía no hay transferencias registradas."); return; }
        CharSequence[] labels = new CharSequence[count];
        JSONObject[] entries = new JSONObject[count];
        for (int i = 0; i < count; i++) {
            JSONObject entry = i < active.length() ? active.optJSONObject(i) : history.optJSONObject(i - active.length());
            entries[i] = entry;
            android.text.SpannableString label = new android.text.SpannableString(
                transferState(entry.optString("state")) + " · " + entry.optString("name"));
            label.setSpan(new android.text.style.ForegroundColorSpan(NeuralMap.color(
                "error".equals(entry.optString("state")) ? "error" : entry.optString("kind"))),
                0, label.length(), 0);
            labels[i] = label;
        }
        new AlertDialog.Builder(this).setTitle("Transferencias de SYNAPSE")
            .setItems(labels, (dialog, index) -> showTransfer(entries[index])).setNegativeButton("Cerrar", null).show();
    }

    private void showProductionHistory() {
        StringBuilder text = new StringBuilder();
        JSONArray workflows = liveTopology.optJSONArray("workflows");
        for (int i = 0; workflows != null && i < Math.min(20, workflows.length()); i++) {
            JSONObject workflow = workflows.optJSONObject(i);
            if (workflow != null) text.append(workflow.optString("stage")).append(" · ")
                .append(workflow.optString("status")).append(" · ").append(workflow.optString("id")).append("\n");
        }
        for (int i = 0; i < Math.min(30, productionHistory.length()); i++) {
            JSONObject stage = productionHistory.optJSONObject(i);
            if (stage != null) text.append(stage.optString("stage")).append(" · ")
                .append(stage.optString("state")).append(" · ").append(stage.optString("task_id")).append("\n");
        }
        new AlertDialog.Builder(this).setTitle("Historial de producción")
            .setMessage(text.length() == 0 ? "Todavía no hay trabajos registrados." : text)
            .setPositiveButton("Cerrar", null).show();
    }

    private void showAutoLinkRequests() {
        if (masterLink.hasCredential()) {
            showMobilePairing();
            return;
        }
        request("GET", "/api/autolink/requests", null, data -> {
            JSONArray requests = data.optJSONArray("requests");
            if (requests == null || requests.length() == 0) {
                message("No hay solicitudes pendientes. Pulsa Conectar en el dispositivo NODE.");
                return;
            }
            String[] labels = new String[requests.length()];
            for (int i = 0; i < labels.length; i++) {
                JSONObject node = requests.optJSONObject(i);
                labels[i] = node.optString("name") + " · " + node.optString("code");
            }
            new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
                .setTitle("Solicitudes AutoLink")
                .setItems(labels, (dialog, index) -> {
                    JSONObject node = requests.optJSONObject(index);
                    new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
                        .setTitle("Aprobar " + node.optString("name"))
                        .setMessage("Comprueba que NODE muestra este mismo código: " + node.optString("code"))
                        .setNegativeButton("Cancelar", null)
                        .setPositiveButton("El código coincide", (confirm, which) ->
                            request("POST", "/api/autolink/requests/" + node.optString("id") + "/approve",
                                null, result -> refreshNetwork(), error -> message(error)))
                        .show();
                }).setNegativeButton("Cerrar", null).show();
        }, error -> message("No se pudieron cargar las solicitudes: " + error));
    }

    private static final String MOBILE_PAIRING = "/api/autolink/mobile/nodes";

    private void showMobilePairing() {
        LinearLayout rows = new LinearLayout(this);
        rows.setOrientation(LinearLayout.VERTICAL);
        rows.setPadding(dp(18), dp(12), dp(18), dp(12));
        ScrollView scroll = new ScrollView(this);
        scroll.addView(rows);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("Solicitudes AutoLink de NODE")
            .setView(scroll).setNegativeButton("Cerrar", null).create();
        pairingDialog = dialog;
        Runnable refresh = new Runnable() {
            @Override public void run() {
                if (!dialog.isShowing()) return;
                request("GET", MOBILE_PAIRING, null, result -> {
                    if (!dialog.isShowing()) return;
                    rows.removeAllViews();
                    JSONArray entries = result.optJSONArray("requests");
                    if (entries == null || entries.length() == 0) rows.addView(text("Sin solicitudes pendientes", 15, MUTED, false));
                    if (entries != null) for (int i = 0; i < entries.length(); i++) {
                        JSONObject node = entries.optJSONObject(i);
                        if (node == null) continue;
                        Button row = actionButton(node.optString("name") + " · "
                            + com.fabrica.autolink.PairingUi.time(node.optLong("remaining_ms")));
                        row.setOnClickListener(v -> {
                            dialog.dismiss();
                            confirmMobilePairing(node);
                        });
                        rows.addView(row);
                    }
                    live.postDelayed(this, 2000);
                }, error -> {
                    if (!dialog.isShowing()) return;
                    rows.removeAllViews();
                    rows.addView(text(error, 15, MUTED, false));
                    live.postDelayed(this, 2000);
                });
            }
        };
        dialog.setOnDismissListener(d -> {
            live.removeCallbacks(refresh);
            if (pairingDialog == dialog) pairingDialog = null;
        });
        dialog.show();
        refresh.run();
    }

    private void confirmMobilePairing(JSONObject node) {
        String id = node.optString("id"), challenge = node.optString("challenge");
        if (!id.matches("android-[0-9a-f]{32}") || !challenge.matches("[0-9a-f]{32}")) return;
        EditText code = new EditText(this);
        code.setHint("Código de 8 cifras que muestra NODE");
        code.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        code.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(8)});
        AlertDialog review = new AlertDialog.Builder(this).setTitle(node.optString("name"))
            .setView(code).setNegativeButton("Volver", (d, w) -> showMobilePairing())
            .setNeutralButton("Rechazar", (d, w) -> sendMobilePairing(id, challenge, null))
            .setPositiveButton("Autorizar NODE", null).create();
        pairingDialog = review;
        review.setOnDismissListener(d -> { if (pairingDialog == review) pairingDialog = null; });
        review.show();
        review.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String entered = code.getText().toString();
            if (!entered.matches("[0-9]{8}")) {
                code.setError("Introduce las ocho cifras");
                return;
            }
            review.dismiss();
            sendMobilePairing(id, challenge, entered);
        });
    }

    private void sendMobilePairing(String id, String challenge, String code) {
        JSONObject body = new JSONObject();
        try {
            body.put("challenge", challenge);
            if (code != null) body.put("code", code);
        } catch (org.json.JSONException invalid) { return; }
        request("POST", MOBILE_PAIRING + "/" + id + (code == null ? "/reject" : "/approve"),
            body.toString(), result -> { if (polling) showMobilePairing(); },
            error -> { if (polling) message(error); });
    }

    private void editDepartments(JSONObject node) {
        String id=node.optString("id",node.optString("node_id",""));
        if(!id.matches("[A-Za-z0-9_-]+")) {message("Identificador de nodo no disponible.");return;}
        request("GET","/api/cluster/departments",null,data->{
            JSONArray options=data.optJSONArray("departments"); if(options==null||options.length()==0){message("Sin departamentos disponibles.");return;}
            JSONArray assigned=node.optJSONArray("departments"); JSONArray registered=data.optJSONArray("nodes");
            if(registered!=null) for(int i=0;i<registered.length();i++){JSONObject n=registered.optJSONObject(i);if(n!=null&&id.equals(n.optString("id",n.optString("node_id"))))assigned=n.optJSONArray("departments");}
            String[] ids=new String[options.length()], labels=new String[options.length()]; boolean[] checked=new boolean[options.length()];
            for(int i=0;i<options.length();i++){JSONObject o=options.optJSONObject(i);if(o==null)return;ids[i]=o.optString("id");labels[i]=o.optString("label",ids[i]);if(assigned!=null)for(int j=0;j<assigned.length();j++)if(ids[i].equals(assigned.optString(j)))checked[i]=true;}
            new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Departamentos · "+node.optString("name")).setMultiChoiceItems(labels,checked,(d,i,b)->checked[i]=b).setNegativeButton("Cancelar",null).setPositiveButton("Aplicar",(d,w)->{
                JSONArray selected=new JSONArray();for(int i=0;i<ids.length;i++)if(checked[i])selected.put(ids[i]); JSONObject body=new JSONObject();try{body.put("departments",selected);}catch(Exception e){return;}
                request("PUT","/api/cluster/nodes/"+id+"/departments",body.toString(),result->{message("Asignación confirmada por la centralita.");refreshNetwork();},error->message(error));
            }).show();
        },error->message(error));
    }
    private void showPerformance(){
        request("GET","/api/intelligence/overview",null,data->{
            LinearLayout panel=new LinearLayout(this);panel.setOrientation(1);panel.setPadding(dp(18),dp(10),dp(18),dp(10));
            JSONArray nodes=data.optJSONArray("nodes");
            if(nodes==null||nodes.length()==0)panel.addView(text("Sin perfiles registrados.",14,MUTED,false));
            else for(int i=0;i<nodes.length();i++){JSONObject n=nodes.optJSONObject(i);if(n==null)continue;panel.addView(text(n.optString("name"),16,TEXT,true));JSONObject hw=n.optJSONObject("hardware");if(hw==null||hw.length()==0){panel.addView(text("Sin mediciones publicadas",12,MUTED,false));continue;}
                int total=hw.optInt("ram_total_mb",0),free=hw.optInt("ram_available_mb",0);panel.addView(text("RAM disponible: "+free+" / "+total+" MB",12,MUTED,false));
                if(total>0){android.widget.ProgressBar bar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);bar.setMax(total);bar.setProgress(Math.min(total,free));panel.addView(bar);}
                panel.addView(text("CPU: "+hw.optInt("cpu_cores")+" núcleos · carga "+hw.optDouble("load_percent",0)+"% · "+hw.optString("gpu_name","GPU sin identificar"),12,MUTED,false));
            }
            Button recommend=secondaryButton("Consultar recomendación por tarea");recommend.setOnClickListener(v->chooseRecommendation());panel.addView(recommend);
            ScrollView scroll=new ScrollView(this);scroll.addView(panel);new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Telemetría publicada").setView(scroll).setPositiveButton("Cerrar",null).show();
        },error->message(error));
    }
    private void chooseRecommendation(){
        request("GET","/api/intelligence/task-types",null,data->{JSONArray a=data.optJSONArray("tasks");if(a==null||a.length()==0){message("Sin tipos de tarea.");return;}String[] ids=new String[a.length()];for(int i=0;i<a.length();i++){JSONObject o=a.optJSONObject(i);ids[i]=o==null?"":o.optString("id");}
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Tipo de tarea").setItems(ids,(d,i)->{if(!ids[i].matches("[a-z_]+"))return;request("GET","/api/intelligence/recommend?kind="+ids[i],null,result->{JSONArray candidates=result.optJSONArray("candidates");StringBuilder out=new StringBuilder("Puntuación del planificador (no porcentaje de velocidad)\n\n");if(candidates!=null)for(int j=0;j<candidates.length();j++){JSONObject n=candidates.optJSONObject(j);if(n!=null)out.append(n.optString("name")).append(" · ").append(n.optDouble("score")).append("\n").append(n.optString("reasons")).append("\n\n");}message(out.toString());},error->message(error));}).show();
        },error->message(error));
    }

    private void renderAI() {
        LinearLayout local = card();
        local.addView(text("Modelos locales · Ollama", 18, TEXT, true));
        local.addView(text("Descarga uno o varios modelos en un nodo compatible. MASTER comprueba memoria y espacio; los modelos no se descargan en el servidor central salvo que elijas ese nodo.", 13, MUTED, false));
        Button setup = actionButton("INSTALAR / INICIAR OLLAMA EN UN NODO");
        setup.setOnClickListener(v -> setupOllamaOnNode());
        local.addView(setup);
        Button download = secondaryButton("DESCARGAR UNO O VARIOS MODELOS");
        download.setOnClickListener(v -> chooseAiNode(true));
        local.addView(download);
        Button active = secondaryButton("ELEGIR MODELO ACTIVO");
        active.setOnClickListener(v -> chooseAiNode(false));
        local.addView(active);
        content.addView(local);

    }

    private void setupOllamaOnNode() {
        request("GET", "/api/ai/nodes", null, data -> {
            JSONArray nodes = data.optJSONArray("nodes");
            if (nodes == null || nodes.length() == 0) { message("No hay nodos registrados."); return; }
            java.util.ArrayList<JSONObject> eligible = new java.util.ArrayList<>();
            java.util.ArrayList<String> labels = new java.util.ArrayList<>();
            for (int i=0; i<nodes.length(); i++) {
                JSONObject node = nodes.optJSONObject(i);
                if (node == null) continue;
                eligible.add(node);
                labels.add(node.optString("name", "Nodo") + " · " +
                    (node.optBoolean("ollama_binary") ? "Iniciar Ollama" : "Instalar Ollama"));
            }
            new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Preparar motor IA en")
                .setItems(labels.toArray(new String[0]), (dialog, which) -> {
                    JSONObject node = eligible.get(which);
                    JSONObject body = new JSONObject();
                    try { body.put("action", node.optBoolean("ollama_binary") ? "start_ollama" : "install_ollama"); }
                    catch (Exception ignored) {}
                    request("POST", "/api/ai/nodes/" + node.optString("node_id") + "/ollama", body.toString(),
                        result -> message("Preparación enviada a " + node.optString("name") + ". Tarea: " + result.optString("task_id")),
                        error -> message(error));
                }).setNegativeButton("Cancelar", null).show();
        }, error -> message(error));
    }

    private void chooseAiNode(boolean install) {
        request("GET", "/api/ai/nodes", null, data -> {
            aiNodes = data.optJSONArray("nodes") == null ? new JSONArray() : data.optJSONArray("nodes");
            if (aiNodes.length() == 0) { message("No hay nodos registrados."); return; }
            String[] labels = new String[aiNodes.length()];
            for (int i = 0; i < aiNodes.length(); i++) {
                JSONObject node = aiNodes.optJSONObject(i);
                labels[i] = node.optString("name", "Nodo") + " · " +
                    (node.optBoolean("ollama_available") ? "Ollama listo" : "Ollama no disponible");
            }
            new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Selecciona el nodo")
                .setItems(labels, (dialog, which) -> {
                    JSONObject node = aiNodes.optJSONObject(which);
                    if (install) chooseModelsToInstall(node); else chooseActiveModel(node);
                }).setNegativeButton("Cancelar", null).show();
        }, error -> message(error));
    }

    private void chooseModelsToInstall(JSONObject node) {
        if (!node.optBoolean("ollama_available")) { message("Este nodo no tiene Ollama iniciado."); return; }
        JSONArray options = node.optJSONArray("model_options");
        JSONArray installed = node.optJSONArray("installed_models");
        if (options == null || options.length() == 0) { message("No hay modelos compatibles con este hardware."); return; }
        java.util.ArrayList<String> names = new java.util.ArrayList<>();
        java.util.ArrayList<String> labels = new java.util.ArrayList<>();
        for (int i=0; i<options.length(); i++) {
            JSONObject item = options.optJSONObject(i);
            String name = item.optString("name", "");
            boolean exists = false;
            if (installed != null) for (int j=0; j<installed.length(); j++) if (name.equals(installed.optString(j))) exists = true;
            if (!exists) { names.add(name); labels.add(name + " · RAM " + item.optInt("ram_mb") + " MB · disco " + item.optDouble("disk_gb") + " GB"); }
        }
        if (names.isEmpty()) { message("Todos los modelos compatibles ya están instalados."); return; }
        String[] choices = labels.toArray(new String[0]);
        boolean[] checked = new boolean[choices.length];
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Modelos para " + node.optString("name"))
            .setMultiChoiceItems(choices, checked, (dialog, which, selected) -> checked[which] = selected)
            .setPositiveButton("Descargar seleccionados", (dialog, which) -> {
                JSONArray models = new JSONArray();
                for (int i=0; i<checked.length; i++) if (checked[i]) models.put(names.get(i));
                if (models.length() == 0) { message("No has seleccionado modelos."); return; }
                JSONObject body = new JSONObject();
                try { body.put("models", models); } catch (Exception ignored) {}
                request("POST", "/api/ai/nodes/" + node.optString("node_id") + "/models", body.toString(),
                    result -> message("Descarga enviada a " + node.optString("name") + ". Tarea: " + result.optString("task_id")),
                    error -> message("No se pudo iniciar la descarga: " + error));
            }).setNegativeButton("Cancelar", null).show();
    }

    private void chooseActiveModel(JSONObject node) {
        JSONArray installed = node.optJSONArray("installed_models");
        if (installed == null || installed.length() == 0) { message("Este nodo todavía no tiene modelos instalados."); return; }
        String[] models = new String[installed.length()];
        for (int i=0; i<installed.length(); i++) models[i] = installed.optString(i);
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Modelo activo · " + node.optString("name"))
            .setItems(models, (dialog, which) -> {
                JSONObject body = new JSONObject();
                try { body.put("model", models[which]); } catch (Exception ignored) {}
                request("POST", "/api/ai/nodes/" + node.optString("node_id") + "/select-model", body.toString(),
                    result -> message("Modelo activo solicitado: " + models[which]), error -> message(error));
            }).setNegativeButton("Cancelar", null).show();
    }

    private void renderImpact() {
        LinearLayout hero = card();
        hero.addView(text("IMPACT / SOCIAL INTELLIGENCE", 11, MUTED, true));
        hero.addView(text("Centro editorial", 24, TEXT, true));
        hero.addView(text("Prepara contenido y revisa tus publicaciones antes de compartirlas. Los borradores se guardan en este móvil.", 13, MUTED, false));
        content.addView(hero);
        LinearLayout form = card();
        Spinner platform = new Spinner(this);
        platform.setAdapter(new ArrayAdapter<String>(this, android.R.layout.simple_spinner_dropdown_item, new String[]{"YouTube","TikTok","Instagram","Facebook"}));
        form.addView(platform);
        EditText title = new EditText(this); title.setHint("Título"); title.setTextColor(TEXT); title.setHintTextColor(MUTED); form.addView(title);
        EditText description = new EditText(this); description.setHint("Descripción y hashtags"); description.setTextColor(TEXT); description.setHintTextColor(MUTED); description.setMinLines(3); form.addView(description);
        EditText date = new EditText(this); date.setHint("Fecha editorial (AAAA-MM-DD)"); date.setTextColor(TEXT); date.setHintTextColor(MUTED); form.addView(date);

        EditText brief = new EditText(this); brief.setHint("Tema y contenido real del vídeo"); brief.setTextColor(TEXT); brief.setHintTextColor(MUTED); brief.setMinLines(2); form.addView(brief);
        Spinner agent = new Spinner(this);
        String[] agentIds={"titles","description","hashtags","strategy"};
        agent.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"SEO · Títulos","Copywriter · Descripciones","Etiquetas · Hashtags","Director · Estrategia"}));
        form.addView(agent);
        form.addView(text("Motor editorial local · Ollama",13,GREEN,true));
        Button generate=secondaryButton("GENERAR PROPUESTA IA");
        generate.setOnClickListener(v->{
            String topic=brief.getText().toString().trim();
            if(topic.length()<3||topic.length()>1000){message("Introduce un tema de 3 a 1000 caracteres.");return;}
            JSONObject body=new JSONObject();
            try{body.put("topic",topic);body.put("platform",platform.getSelectedItem().toString());body.put("agent",agentIds[agent.getSelectedItemPosition()]);body.put("engine","ollama");}catch(Exception e){return;}
            generate.setEnabled(false);generate.setText("GENERANDO…");
            request("POST","/api/impact/generate",body.toString(),result->{
                generate.setEnabled(true);generate.setText("GENERAR PROPUESTA IA");
                if(!"IMPACT".equals(currentPage)||!form.isAttachedToWindow())return;
                String draft=result.optString("draft");
                new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert)
                    .setTitle("Propuesta IA · "+result.optString("source","motor")+" · Revisar").setMessage(draft)
                    .setNegativeButton("Cerrar",null)
                    .setPositiveButton("Añadir a descripción",(d,w)->description.append((description.length()>0?"\n\n":"")+draft)).show();
            },error->{generate.setEnabled(true);generate.setText("GENERAR PROPUESTA IA");message(error);});
        });
        form.addView(generate);
        Button council=secondaryButton("CONVOCAR CONSEJO EDITORIAL");
        council.setOnClickListener(v->{
            String topic=brief.getText().toString().trim();
            if(topic.length()<3||topic.length()>1000){message("Introduce un tema de 3 a 1000 caracteres.");return;}
            new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert)
                .setTitle("Consejo editorial")
                .setMessage("El motor local preparará una propuesta editorial para revisión.")
                .setNegativeButton("Cancelar",null).setPositiveButton("Autorizar",(d,w)->{
                    JSONObject body=new JSONObject();
                    try{body.put("topic",topic);body.put("platform",platform.getSelectedItem().toString());body.put("agent",agentIds[agent.getSelectedItemPosition()]);}catch(Exception e){return;}
                    council.setEnabled(false);council.setText("CONSEJO DELIBERANDO…");
                    request("POST","/api/impact/council/live",body.toString(),result->{
                        String id=result.optString("job_id");
                        if(!id.matches("[a-f0-9-]{36}")){council.setEnabled(true);message("Sesión inválida.");return;}
                        prefs().edit().putString("impact_live_id",id).apply();
                        council.setEnabled(true);council.setText("CONVOCAR CONSEJO EDITORIAL");
                        showCouncilLive(id,description);
                    },error->{council.setEnabled(true);council.setText("CONVOCAR CONSEJO EDITORIAL");message(error);});
                }).show();
        });
        form.addView(council);
        Button resume=secondaryButton("ABRIR COUNCIL LIVE");
        resume.setOnClickListener(v->{String id=prefs().getString("impact_live_id","");if(id.isEmpty())message("Todavía no hay sesión.");else showCouncilLive(id,description);});
        form.addView(resume);


        Button save = actionButton("GUARDAR BORRADOR");
        save.setOnClickListener(v -> {
            String name=title.getText().toString().trim();
            if(name.isEmpty()){message("Introduce un título.");return;}
            String day=date.getText().toString().trim();
            if(!day.isEmpty())try{java.time.LocalDate.parse(day);}catch(Exception e){message("Fecha inválida. Usa AAAA-MM-DD.");return;}
            try {
                JSONArray drafts=new JSONArray(prefs().getString("impact_drafts","[]"));
                JSONObject item=new JSONObject();
                item.put("id",java.util.UUID.randomUUID().toString());
                item.put("platform",platform.getSelectedItem().toString());
                item.put("title",name); item.put("description",description.getText().toString());
                item.put("date",day); item.put("reviewed",false);
                drafts.put(item); prefs().edit().putString("impact_drafts",drafts.toString()).apply(); renderPage();
            } catch(Exception e){message("No se pudo guardar el borrador.");}
        });
        form.addView(save); content.addView(form);
        try {
            JSONArray drafts=new JSONArray(prefs().getString("impact_drafts","[]"));
            for(int i=drafts.length()-1;i>=0;i--){
                JSONObject item=drafts.getJSONObject(i); final int index=i;
                LinearLayout entry=card();
                entry.addView(text(item.optString("platform")+" / "+(item.optBoolean("reviewed")?"REVISADO":"BORRADOR"),11,MUTED,true));
                entry.addView(text(item.optString("title"),18,TEXT,true));
                entry.addView(text(item.optString("description"),13,TEXT,false));
                entry.addView(text(item.optString("date"),12,MUTED,false));
                Button review=secondaryButton(item.optBoolean("reviewed")?"Volver a borrador":"Marcar revisado");
                review.setOnClickListener(v->{try{item.put("reviewed",!item.optBoolean("reviewed"));prefs().edit().putString("impact_drafts",drafts.toString()).apply();renderPage();}catch(Exception e){message("No se pudo actualizar.");}});
                entry.addView(review);
                Button copy=secondaryButton("Copiar texto editorial");
                copy.setOnClickListener(v->{android.content.ClipboardManager clipboard=(android.content.ClipboardManager)getSystemService(Context.CLIPBOARD_SERVICE);clipboard.setPrimaryClip(android.content.ClipData.newPlainText("IMPACT",item.optString("title")+"\n"+item.optString("description")));message("Texto copiado.");});
                entry.addView(copy);
                Button remove=secondaryButton("Eliminar borrador");
                remove.setOnClickListener(v->new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert).setMessage("¿Eliminar este borrador?").setNegativeButton("Cancelar",null).setPositiveButton("Eliminar",(d,w)->{drafts.remove(index);prefs().edit().putString("impact_drafts",drafts.toString()).apply();renderPage();}).show());
                entry.addView(remove);content.addView(entry);
            }
        }catch(Exception e){message("No se pudieron leer los borradores.");}
        LinearLayout status=card();
        status.addView(text("Conexiones sociales",18,TEXT,true));
        status.addView(text("Agentes editoriales Ollama, Gemini y Claude con servidor actualizado y motores configurados. OAuth, publicación directa y estadísticas pendientes. No hay cuentas conectadas.",13,MUTED,false));
        content.addView(status);
    }


    private void showCouncilLive(String id, EditText description){
        if(isFinishing()||isDestroyed())return;
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(18),dp(12),dp(18),dp(12));
        TextView state=text("Conectando con el consejo…",16,TEXT,true);panel.addView(state);
        LinearLayout events=new LinearLayout(this);events.setOrientation(LinearLayout.VERTICAL);panel.addView(events);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        AlertDialog dialog=new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert).setTitle("COUNCIL LIVE").setView(scroll).setNegativeButton("Cerrar",null).create();
        dialog.show();
        Runnable poll=new Runnable(){public void run(){
            if(!dialog.isShowing()||isFinishing()||isDestroyed())return;
            request("GET","/api/impact/council/live/"+id,null,data->{
                if(!dialog.isShowing())return;
                String status=data.optString("status");
                state.setText("running".equals(status)?"DELIBERACIÓN EN CURSO":"finished".equals(status)?"DELIBERACIÓN FINALIZADA":"SESIÓN FALLIDA");
                events.removeAllViews();
                JSONArray timeline=data.optJSONArray("events");
                if(timeline!=null)for(int i=0;i<timeline.length();i++){
                    JSONObject event=timeline.optJSONObject(i);if(event==null)continue;
                    String stage=event.optString("stage");
                    String label=stage.equals("generating")?"Generando propuesta":stage.equals("proposed")?"Propuesta recibida":stage.equals("evaluating")?"Evaluando alternativas":stage.equals("voted")?"Voto registrado":stage.equals("invalid_vote")?"Voto inválido":"Motor no disponible";
                    events.addView(text(event.optString("engine").toUpperCase(java.util.Locale.ROOT)+" · "+label,13,TEXT,true));
                    if(stage.equals("proposed")||stage.equals("voted"))events.addView(text(event.optString("value"),12,MUTED,false));
                }
                JSONObject result=data.optJSONObject("result");
                if(result!=null){
                    String winner="local_fallback".equals(result.optString("status"))?"Ollama · propuesta local":result.isNull("winner")?"Sin mayoría":result.optString("winner");
                    events.addView(text("RESULTADO · "+winner,17,GREEN,true));
                    JSONObject proposals=result.optJSONObject("proposals");
                    if(proposals!=null)for(String engine:new String[]{"ollama","gemini","anthropic"})if(proposals.has(engine)){
                        Button use=secondaryButton("Revisar "+engine);
                        use.setOnClickListener(v->new AlertDialog.Builder(MainActivity.this,android.R.style.Theme_Material_Dialog_Alert).setTitle(engine).setMessage(proposals.optString(engine)).setNegativeButton("Cerrar",null).setPositiveButton("Añadir a descripción",(d,w)->{if(description.isAttachedToWindow())description.append((description.length()>0?"\n\n":"")+proposals.optString(engine));}).show());
                        events.addView(use);
                    }
                }
                if("running".equals(status))live.postDelayed(this,2000);
            },error->{if(dialog.isShowing()){state.setText("Sin actualización · "+error);live.postDelayed(this,5000);}});
        }};
        dialog.setOnDismissListener(d->live.removeCallbacks(poll));poll.run();
    }

    private void renderSettings() {
        LinearLayout c = card();
        c.addView(text("Conexión con el PC", 18, TEXT, true));
        c.addView(text("El móvil y el servidor deben estar conectados a la misma Wi-Fi o LAN.", 13, MUTED, false));
        c.addView(text("Servidor: " + (server().isEmpty() ? "Sin configurar" : server()), 12, TEXT, false));
        c.addView(text("Token API: " + (token().isEmpty() ? "No configurado" : "Guardado en este dispositivo"), 12, MUTED, false));
        if (masterLink.hasCredential() || legacyConfigured()) {
            Button forget = secondaryButton("Olvidar vinculación");
            forget.setOnClickListener(v -> new AlertDialog.Builder(this)
                .setTitle("Restablecer vinculación del móvil")
                .setMessage("Se borrarán solo las credenciales de este móvil y se creará una identidad nueva al conectar. Para invalidar el acceso anterior, revoca también este MASTER desde Kali. La nueva conexión requerirá aprobación.")
                .setNegativeButton("Cancelar", null)
                .setPositiveButton("Restablecer", (dialog, which) -> {
                    prefs().edit().remove(SERVER_KEY).remove(TOKEN_KEY).apply();
                    masterLink.forget();
                    currentPage = "Inicio";
                    renderPage();
                })
                .show());
            c.addView(forget);
        }
        if (!masterLink.hasCredential() && legacyConfigured()) {
            Button connect = actionButton("Conectar con AutoLink");
            connect.setOnClickListener(v -> {
                masterLink.connect();
                renderPage();
            });
            c.addView(connect);
        }
        Button upgrades = secondaryButton("Buscar actualizaciones");
        upgrades.setOnClickListener(v -> githubUpdates.open());
        c.addView(upgrades);
        Button kaliUpgrades = secondaryButton("Actualizaciones autorizadas desde Kali");
        kaliUpgrades.setOnClickListener(v -> evolution.open());
        c.addView(kaliUpgrades);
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

    private interface Success { void done(JSONObject data); }
    private interface Failure { void fail(String error); }
    private void request(String method, String path, String body, Success success, Failure failure) {
        final String base = server(), auth = token();
        final boolean autoLinked = masterLink.hasCredential();
        final Endpoint endpoint = masterLink.endpoint();
        io.execute(() -> {
            HttpURLConnection conn = null;
            try {
                if (base.isEmpty()) throw new Exception("Configura primero la dirección del PC.");
                if (!autoLinked && !base.startsWith("https://"))
                    throw new Exception("La conexión antigua por HTTP está deshabilitada. Vincula MASTER mediante AutoLink HTTPS.");
                conn = autoLinked ? LanLink.open(endpoint, "/master" + path)
                    : (HttpURLConnection)new URL(base + path).openConnection();
                conn.setInstanceFollowRedirects(false); conn.setRequestMethod(method); conn.setConnectTimeout(10000); conn.setReadTimeout(path.equals("/api/impact/council") ? 420000 : path.equals("/api/impact/generate") ? 210000 : 20000);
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
                runOnUiThread(() -> { if (!isFinishing() && !isDestroyed()) success.done(json); });
            } catch (Exception e) {
                String msg = e.getMessage() == null ? "No se pudo conectar con el servidor." : e.getMessage();
                runOnUiThread(() -> { if (!isFinishing() && !isDestroyed()) failure.fail(msg); });
            } finally { if (conn != null) conn.disconnect(); }
        });
    }

    private void refreshAll() {
        connection.setText("CONECTANDO…");
        request("GET", "/api/estado", null, data -> {
            lastStatus = data; connection.setText("● ONLINE"); connection.setTextColor(GREEN);
            renderPage();
            if ("Inicio".equals(currentPage)) loadHomeData();
        }, error -> {
            connection.setText("● SIN CONEXIÓN"); connection.setTextColor(Color.rgb(255,130,130));
            if (currentPage.equals("Inicio")) renderPage();
            if (masterLink.hasCredential()) return;
            if (error.contains("401") || error.contains("403") || error.contains("503")) message("La centralita rechazó la conexión. Comprueba que este móvil tenga un token individual con rol MASTER, que la IP coincida y que el token siga autorizado.\n\n" + error);
            else message("No se pudo conectar con el PC. Comprueba IP, puerto 8080 y Wi-Fi.\n\n" + error);
        });
    }

    private void refreshNetwork() {
        request("GET", "/api/network", null, data -> { lastNetwork = data; if (currentPage.equals("Nodos") || currentPage.equals("Producción") || currentPage.equals("Inicio") || currentPage.equals("Production Flow")) renderPage(); },
            error -> message("No se pudo cargar la red: " + error));
    }

    private void message(String msg) {
        if (isFinishing() || isDestroyed()) return;
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setMessage(msg).setPositiveButton("Aceptar", null).show();
    }

    @Override public void onBackPressed() {
        if (!"Inicio".equals(currentPage)) { currentPage = "Inicio"; renderPage(); }
        else if (expandedHomeNode != null) { expandedHomeNode = null; renderPage(); }
        else super.onBackPressed();
    }
    private void openSharedOrder(android.content.Intent intent) {
        if (intent != null && (android.content.Intent.ACTION_SEND.equals(intent.getAction())
                || android.content.Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction()))) {
            productionOrders.receive(intent);
            setIntent(new android.content.Intent(this, MainActivity.class));
        }
    }

    @Override protected void onNewIntent(android.content.Intent intent) {
        super.onNewIntent(intent);
        openSharedOrder(intent);
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, android.content.Intent result) {
        super.onActivityResult(requestCode, resultCode, result);
        if (requestCode == LocalStudio.EXPORT) {
            localStudio.export(resultCode == RESULT_OK && result != null ? result.getData() : null);
            return;
        }
        if (requestCode == ProductionOrders.PICK && resultCode == RESULT_OK) {
            productionOrders.receive(result);
            return;
        }
        if (com.fabrica.autolink.PairingUi.result(this, requestCode, resultCode, result, masterLink::connect)) return;
        if (requestCode == com.fabrica.autolink.Evolution.INSTALL_REQUEST) evolution.installResult(resultCode, RESULT_OK);
    }

    @Override protected void onDestroy() { synapse.stop(); evolution.close(); localStudio.close(); productionOrders.close(); githubUpdates.close(); masterLink.close(); super.onDestroy(); io.shutdownNow(); }
}
