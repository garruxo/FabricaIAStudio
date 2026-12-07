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

public class MainActivity extends Activity {
    private static final String PREFS = "master_studio";
    private static final String SERVER_KEY = "server_url";
    private static final String TOKEN_KEY = "api_token";
    private final int BG = Color.rgb(7, 9, 16);
    private final int PANEL = Color.rgb(10, 22, 43);
    private final int PANEL2 = Color.rgb(22, 36, 57);
    private final int TEXT = Color.rgb(238, 244, 252);
    private final int MUTED = Color.rgb(145, 163, 187);
    private final int ACCENT = Color.rgb(104, 85, 180);
    private final int GREEN = Color.rgb(66, 207, 151);
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private LinearLayout root, content, nav;
    private TextView connection, pageTitle;
    private String currentPage = "Inicio";
    private JSONObject lastStatus = new JSONObject();
    private JSONObject lastNetwork = new JSONObject();
    private JSONArray aiNodes = new JSONArray();
    private String cloudModel = "";
    private boolean queuePaused = false;
    private NeuralMap neuralMap;
    private final android.os.Handler live = new android.os.Handler(android.os.Looper.getMainLooper());
    private boolean polling = false;
    private final Runnable tick = new Runnable() { public void run() { if (polling && "Nodos".equals(currentPage) && !server().isEmpty()) request("GET", "/api/network", null, data -> { lastNetwork=data; if (neuralMap!=null) neuralMap.setData(data.optJSONArray("nodes")); }, error -> { if(neuralMap!=null) neuralMap.setStale(); }); if(polling) live.postDelayed(this, 10000); } };
    @Override protected void onStart(){super.onStart(); polling=true; live.postDelayed(tick,10000);}
    @Override protected void onStop(){polling=false; live.removeCallbacks(tick); super.onStop();}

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
        TextView eyebrow = text("GENESIS · DIRECTOR OS", 9, MUTED, true);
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
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        root.requestApplyInsets();
        renderPage();
    }

    private void renderPage() {
        content.removeAllViews();
        neuralMap = null;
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
        else if ("IMPACT".equals(currentPage)) renderImpact();
        else renderSettings();
        renderNav();
    }

    private void renderNav() {
        nav.removeAllViews();
        String[] pages = {"Inicio", "Producción", "Nodos", "IA", "IMPACT", "Ajustes"};
        for (String p : pages) {
            Button b = navButton(p, p.equals(currentPage));
            b.setOnClickListener(v -> { currentPage = p; renderPage(); if ("Nodos".equals(p) || "Producción".equals(p)) refreshNetwork(); if ("Producción".equals(p)) loadQueueState(); if ("IA".equals(p)) loadCloudModel(); });
            nav.addView(b, new LinearLayout.LayoutParams(0, dp(48), 1));
        }
    }

    private void renderHome() {
        LinearLayout hero = card();
        TextView label = text("CENTRALITA", 10, MUTED, true);
        hero.addView(label);
        hero.addView(text("Centro de dirección", 21, TEXT, true));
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
        Spinner aiProvider = new Spinner(this);
        String[] providerLabels = {"IA local · Ollama en los nodos", "IA cloud · proveedor configurado"};
        aiProvider.setAdapter(new ArrayAdapter<String>(this, android.R.layout.simple_spinner_dropdown_item, providerLabels));
        LinearLayout.LayoutParams providerParams = new LinearLayout.LayoutParams(-1, -2);
        providerParams.bottomMargin = dp(12);
        order.addView(aiProvider, providerParams);
        Button send = actionButton("ENVIAR A PRODUCCIÓN");
        send.setOnClickListener(v -> {
            String value = topic.getText().toString().trim();
            if (value.length() < 3) { message("Escribe una orden de al menos 3 caracteres."); return; }
            boolean useCloud = aiProvider.getSelectedItemPosition() == 1;
            if (useCloud && cloudModel.isEmpty()) { message("Configura primero la IA cloud desde la pestaña IA."); return; }
            send.setEnabled(false); send.setText("ENVIANDO…");
            JSONObject orderBody = new JSONObject();
            try { orderBody.put("tema", value); orderBody.put("ai_provider", useCloud ? "cloud" : "local");
                  orderBody.put("ai_model", useCloud ? cloudModel : ""); }
            catch (Exception ignored) {}
            request("POST", "/crear-short-distribuido", orderBody.toString(), result -> {
                send.setEnabled(true); send.setText("ENVIAR A PRODUCCIÓN");
                message("Orden recibida por la centralita. ID: " + result.optString("workflow_id", result.optString("job_id", "creado")));
                topic.setText(""); currentPage = "Producción"; renderPage(); refreshNetwork(); loadQueueState();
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
        c.addView(text("NEURAL NETWORK / Topología", 18, TEXT, true));
        neuralMap = new NeuralMap(this); neuralMap.setData(lastNetwork.optJSONArray("nodes")); c.addView(neuralMap, new LinearLayout.LayoutParams(-1, dp(360)));
        c.addView(text("Pulsa un nodo en la lista para administrar departamentos. Las conexiones representan estado lógico, no tráfico medido.", 12, MUTED, false));
        Button performance = secondaryButton("COMPARAR RENDIMIENTO"); performance.setOnClickListener(v -> showPerformance()); c.addView(performance);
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
                if (deps != null) item.addView(text("Departamentos: " + deps.toString(), 12, MUTED, false));
                Button roles = secondaryButton("Administrar departamentos"); roles.setOnClickListener(v -> editDepartments(n)); item.addView(roles);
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

        LinearLayout bridge = card();
        bridge.addView(text("GENESIS ACCOUNT BRIDGE", 18, TEXT, true));
        bridge.addView(text("ZERO API COST · Acceso oficial asistido. No se realizan llamadas API externas.", 13, GREEN, true));
        Button open = actionButton("ABRIR ACCOUNT BRIDGE");
        open.setOnClickListener(v -> showAccountBridge("", null));
        bridge.addView(open);
        content.addView(bridge);
    }

    private void loadCloudModel() {
        cloudModel = ""; // Centralita and distributed tasks are local-only.
    }

    private void showAccountBridge(String initialPrompt, EditText destination) {
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(16),dp(8),dp(16),dp(8));
        panel.addView(text("Acceso oficial manual. Revisa el texto antes de compartirlo. No incluyas secretos ni datos privados.",13,TEXT,false));
        EditText prompt = new EditText(this);
        prompt.setHint("Consulta para el asistente");
        prompt.setText(initialPrompt);
        prompt.setMinLines(3);
        panel.addView(prompt);
        Button copy = secondaryButton("COPIAR CONSULTA");
        copy.setOnClickListener(v -> {
            android.content.ClipboardManager clipboard = (android.content.ClipboardManager)getSystemService(Context.CLIPBOARD_SERVICE);
            clipboard.setPrimaryClip(android.content.ClipData.newPlainText("GENESIS consulta",prompt.getText().toString()));
            message("Consulta copiada. Puedes pegarla en el servicio oficial.");
        });
        panel.addView(copy);
        String[] names = {"ChatGPT","Gemini","Claude"};
        String[] urls = {"https://chatgpt.com/","https://gemini.google.com/","https://claude.ai/"};
        for(int i=0;i<names.length;i++){
            final String url=urls[i];
            Button launch=secondaryButton("Abrir "+names[i]);
            launch.setOnClickListener(v -> {
                try { startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW,android.net.Uri.parse(url))); }
                catch(android.content.ActivityNotFoundException e){message("No hay navegador disponible.");}
            });
            panel.addView(launch);
        }
        Spinner source = new Spinner(this);
        source.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,names));
        panel.addView(source);
        EditText response = new EditText(this);
        response.setHint("Pega aquí la respuesta recibida");
        response.setMinLines(4);
        panel.addView(response);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(panel);
        AlertDialog dialog = new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert)
            .setTitle("ACCOUNT BRIDGE · ZERO API COST").setView(scroll)
            .setNegativeButton("Cerrar",null).setPositiveButton("Importar borrador",null).create();
        dialog.setOnShowListener(v -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(w -> {
            String answer=response.getText().toString().trim();
            if(answer.isEmpty()||answer.length()>20000){message("Introduce una respuesta de 1 a 20000 caracteres.");return;}
            String draft="["+source.getSelectedItem()+" · importación manual, pendiente de revisión]\n"+answer;
            if(destination!=null && destination.isAttachedToWindow()) destination.append("\n\n"+draft);
            else {
                prefs().edit().putString("account_bridge_draft",draft).apply();
                message("Borrador guardado en MASTER.");
            }
            dialog.dismiss();
        }));
        response.setText(destination==null?prefs().getString("account_bridge_draft",""):"");
        dialog.show();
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

    private void editCloudAI() {
        request("GET", "/api/ai/cloud", null, config -> showCloudDialog(config), error -> message(error));
    }

    private void showCloudDialog(JSONObject config) {
        LinearLayout form = new LinearLayout(this); form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(dp(18), dp(6), dp(18), dp(4));
        Spinner provider = new Spinner(this);
        String[] providers = {"OpenAI · GPT", "Anthropic · Claude", "Google · Gemini", "Otro compatible con OpenAI"};
        String[] providerIds = {"openai", "anthropic", "gemini", "openai_compatible"};
        provider.setAdapter(new ArrayAdapter<String>(this, android.R.layout.simple_spinner_dropdown_item, providers));
        String currentProvider = config.optString("provider", "openai_compatible");
        for (int i=0; i<providerIds.length; i++) if (providerIds[i].equals(currentProvider)) provider.setSelection(i);
        EditText base = new EditText(this); base.setSingleLine(true);
        base.setText(config.optString("base_url", "https://api.openai.com/v1"));
        base.setHint("URL HTTPS del proveedor compatible"); base.setTextColor(TEXT); base.setHintTextColor(MUTED);
        EditText model = new EditText(this); model.setSingleLine(true); model.setText(config.optString("model", ""));
        model.setHint("Identificador exacto del modelo"); model.setTextColor(TEXT); model.setHintTextColor(MUTED);
        EditText key = new EditText(this); key.setSingleLine(true); key.setHint(config.optBoolean("api_key_configured") ? "Clave guardada; vacío conserva la actual" : "Clave API");
        key.setTextColor(TEXT); key.setHintTextColor(MUTED); key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        Switch enabled = new Switch(this); enabled.setText("Activar proveedor cloud"); enabled.setTextColor(TEXT); enabled.setChecked(config.optBoolean("enabled"));
        form.addView(text("Proveedor", 12, MUTED, true)); form.addView(provider);
        form.addView(text("URL base HTTPS (automática en los proveedores principales)", 12, MUTED, true)); form.addView(base);
        form.addView(text("Modelo exacto", 12, MUTED, true)); form.addView(model);
        form.addView(text("Clave API", 12, MUTED, true)); form.addView(key); form.addView(enabled);
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Configurar IA cloud").setView(form)
            .setPositiveButton("Guardar", (dialog, which) -> {
                JSONObject body = new JSONObject();
                String selected = providerIds[provider.getSelectedItemPosition()];
                String url = base.getText().toString().trim();
                if ("openai".equals(selected)) url = "https://api.openai.com/v1";
                else if ("anthropic".equals(selected)) url = "https://api.anthropic.com";
                else if ("gemini".equals(selected)) url = "https://generativelanguage.googleapis.com/v1beta";
                try { body.put("provider", selected); body.put("base_url", url); body.put("model", model.getText().toString().trim());
                      body.put("api_key", key.getText().toString()); body.put("enabled", enabled.isChecked()); }
                catch (Exception ignored) {}
                request("PUT", "/api/ai/cloud", body.toString(), result -> {
                    cloudModel = result.optBoolean("enabled") ? result.optString("model", "") : "";
                    message("Configuración de " + selected + " guardada en el servidor MASTER.");
                    if (currentPage.equals("IA")) renderPage();
                }, error -> message("No se pudo guardar: " + error));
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
        Spinner engine = new Spinner(this);
        String[] engineIds={"ollama"};
        engine.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"Ollama · Local"}));
        form.addView(engine);
        TextView costStatus=text("ZERO API COST · Consultando política del servidor",13,GREEN,true);
        form.addView(costStatus);
        engine.setEnabled(false);
        request("GET","/api/genesis/cost-policy",null,policy->{boolean zero=policy.optBoolean("zero_api_cost",true);costStatus.setText(zero?"ZERO API COST · Ollama protegido":"API EXTERNAS · Permitidas por administrador");engine.setEnabled(!zero);if(zero)engine.setSelection(0);},error->{costStatus.setText("Política no verificada · Solo Ollama");engine.setSelection(0);});
        form.addView(text("Los motores externos envían el tema al proveedor y pueden generar costes. No incluyas datos privados.",12,MUTED,false));
        Button generate=secondaryButton("GENERAR PROPUESTA IA");
        generate.setOnClickListener(v->{
            String topic=brief.getText().toString().trim();
            if(topic.length()<3||topic.length()>1000){message("Introduce un tema de 3 a 1000 caracteres.");return;}
            JSONObject body=new JSONObject();
            try{body.put("topic",topic);body.put("platform",platform.getSelectedItem().toString());body.put("agent",agentIds[agent.getSelectedItemPosition()]);body.put("engine",engineIds[engine.getSelectedItemPosition()]);}catch(Exception e){return;}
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
        Button external=secondaryButton("ACCOUNT BRIDGE · CONSULTA ASISTIDA");
        external.setOnClickListener(v->showAccountBridge(brief.getText().toString(),description));
        form.addView(external);

        Button council=secondaryButton("CONVOCAR CONSEJO EDITORIAL");
        council.setOnClickListener(v->{
            String topic=brief.getText().toString().trim();
            if(topic.length()<3||topic.length()>1000){message("Introduce un tema de 3 a 1000 caracteres.");return;}
            new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert)
                .setTitle("Consejo editorial")
                .setMessage("Con ZERO API COST activo solo se utilizará Ollama. Si el administrador permite API externas, el tema y las propuestas podrán enviarse a Gemini y Claude (hasta seis consultas de IA, con posibles costes). No incluyas datos privados.")
                .setNegativeButton("Cancelar",null).setPositiveButton("Autorizar",(d,w)->{
                    JSONObject body=new JSONObject();
                    try{body.put("topic",topic);body.put("platform",platform.getSelectedItem().toString());body.put("agent",agentIds[agent.getSelectedItemPosition()]);body.put("cloud_consent",true);}catch(Exception e){return;}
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
                    String winner="local_fallback".equals(result.optString("status"))?"Ollama · ZERO API COST (sin votación)":result.isNull("winner")?"Sin mayoría":result.optString("winner");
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
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setTitle("Conectar con el PC central")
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
                conn.setInstanceFollowRedirects(false); conn.setRequestMethod(method); conn.setConnectTimeout(10000); conn.setReadTimeout(path.equals("/api/impact/council") ? 420000 : path.equals("/api/impact/generate") ? 210000 : (path.contains("/cloud/test") ? 180000 : 20000));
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
            loadCloudModel();
            renderPage();
        }, error -> {
            connection.setText("● SIN CONEXIÓN"); connection.setTextColor(Color.rgb(255,130,130));
            if (currentPage.equals("Inicio")) renderPage();
            if (error.contains("401") || error.contains("403") || error.contains("503")) message("La centralita rechazó la conexión. Comprueba que este móvil tenga un token individual con rol MASTER, que la IP coincida y que el token siga autorizado.\n\n" + error);
            else message("No se pudo conectar con el PC. Comprueba IP, puerto 8080 y Wi-Fi.\n\n" + error);
        });
    }

    private void refreshNetwork() {
        request("GET", "/api/network", null, data -> { lastNetwork = data; if (currentPage.equals("Nodos") || currentPage.equals("Producción")) renderPage(); },
            error -> message("No se pudo cargar la red: " + error));
    }

    private void message(String msg) {
        if (isFinishing() || isDestroyed()) return;
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert).setMessage(msg).setPositiveButton("Aceptar", null).show();
    }

    @Override public void onBackPressed() {
        if (!"Inicio".equals(currentPage)) { currentPage = "Inicio"; renderPage(); }
        else super.onBackPressed();
    }
    @Override protected void onDestroy() { super.onDestroy(); io.shutdownNow(); }
}
