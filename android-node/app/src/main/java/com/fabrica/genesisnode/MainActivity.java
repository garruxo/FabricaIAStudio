package com.fabrica.genesisnode;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final int EXPORT_MASTER = 17;
    private static final int CYAN = 0xff71f5ea;
    private static final int TEXT = 0xffe6f4ff;
    private static final int MUTED = 0xffa4bad2;
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private NodeEngines engines;
    private AutoLink autoLink;
    private com.fabrica.autolink.Evolution evolution;
    private TextView status;
    private TextView roleLabel;
    private android.net.Uri exportDestination;

    // La conexión ya no se corta al apagar la pantalla o salir de la app: un servicio en primer plano
    // mantiene el proceso, la CPU y el Wi-Fi despiertos. Solo se cierra si se destruye la app.
    @Override protected void onStart() { super.onStart(); autoLink.start(); keepAlive(); }
    @Override protected void onDestroy() { autoLink.close(); evolution.close(); executor.shutdownNow(); KeepAliveService.stop(this); super.onDestroy(); }

    private void keepAlive() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 41);
        }
        KeepAliveService.start(this);
        android.os.PowerManager power = (android.os.PowerManager) getSystemService(POWER_SERVICE);
        if (power != null && !power.isIgnoringBatteryOptimizations(getPackageName()) && !askedBattery) {
            askedBattery = true;
            try {
                startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    android.net.Uri.parse("package:" + getPackageName())));
            } catch (android.content.ActivityNotFoundException ignored) {
                startActivity(new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            }
        }
    }

    /** La exención de ahorro de batería se pide una sola vez por arranque de la app. */
    private static boolean askedBattery;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        engines = new NodeEngines(this);
        evolution = new com.fabrica.autolink.Evolution(this, "node", engines::reserve, engines::release);
        executor.execute(engines::probeAudio);
        ScrollView scroll = new ScrollView(this);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{0xff111a33, 0xff050b16}));
        panel.setPadding(dp(20),dp(25),dp(20),dp(24));
        panel.setOnApplyWindowInsetsListener((view,insets)->{
            view.setPadding(dp(20),dp(25)+insets.getSystemWindowInsetTop(),dp(20),dp(24)+insets.getSystemWindowInsetBottom());
            return insets;
        });
        scroll.addView(panel);
        setContentView(scroll);

        panel.addView(label("GENESIS NODE", 33, TEXT, true));
        panel.addView(label("NEURAL AGENT · " + Build.MODEL, 15, CYAN, true));

        LinearLayout roleCard = card(panel, "Rol del obrero");
        roleLabel = label("", 15, CYAN, false);
        roleCard.addView(roleLabel);
        button(roleCard, "Cambiar rol").setOnClickListener(v -> chooseRole());
        showRole();

        LinearLayout connection = card(panel, "Vinculación y órdenes");
        TextView link = label("Sin vincular", 15, MUTED, false);
        connection.addView(link);
        Button connect = button(connection, "Conectar");
        Switch accept = new Switch(this);
        accept.setText("Aceptar tareas de la centralita");
        accept.setTextColor(TEXT);
        connection.addView(accept);
        TextView activity = label("Tareas remotas desactivadas", 14, MUTED, false);
        connection.addView(activity);
        button(connection, "Descargar GENESIS MASTER").setOnClickListener(v -> {
            Intent save = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("application/vnd.android.package-archive").putExtra(Intent.EXTRA_TITLE,"genesis-master.apk");
            startActivityForResult(save, EXPORT_MASTER);
        });

        LinearLayout hardware = card(panel, "Recursos");
        TextView resources = label("Midiendo recursos locales…", 14, MUTED, false);
        hardware.addView(resources);
        autoLink = new AutoLink(this, connect, link, engines, activity, resources, evolution);
        button(connection, "Descubrir, escanear QR o usar IP").setOnClickListener(v ->
            com.fabrica.autolink.PairingUi.methods(this, () -> autoLink.connect(null), autoLink::connect));
        button(connection, "EVOLUTION").setOnClickListener(v -> evolution.open());
        boolean enabled = getPreferences(MODE_PRIVATE).getBoolean("accept_tasks", false);
        accept.setChecked(enabled);
        autoLink.acceptTasks(enabled);
        if (enabled) activity.setText("Esperando tareas autorizadas.");
        accept.setOnCheckedChangeListener((view, checked) -> {
            getPreferences(MODE_PRIVATE).edit().putBoolean("accept_tasks", checked).apply();
            autoLink.acceptTasks(checked);
            activity.setText(checked ? "Esperando tareas autorizadas." : "Tareas remotas desactivadas.");
        });

        LinearLayout work = card(panel, "Motores locales");
        EditText input = new EditText(this);
        input.setHint("Texto, título o instrucción");
        input.setTextColor(TEXT);
        input.setHintTextColor(MUTED);
        input.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(1500)});
        work.addView(input);
        status = label("", 14, CYAN, false);
        work.addView(status);
        button(work,"VISION · Tarjeta PNG").setOnClickListener(v -> runEngine("node_image", input.getText().toString()));
        button(work,"CINEMA · Tarjeta animada MP4").setOnClickListener(v -> runEngine("node_video", input.getText().toString()));
        button(work,"SOUND · Voz WAV").setOnClickListener(v -> runEngine("node_audio", input.getText().toString()));
        button(work,"Texto · Ollama local").setOnClickListener(v -> runEngine("node_text", input.getText().toString()));
        button(work,"Gestionar modelos IA").setOnClickListener(v -> showModels());
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent result) {
        super.onActivityResult(requestCode, resultCode, result);
        if (com.fabrica.autolink.PairingUi.result(this, requestCode, resultCode, result, autoLink::connect)) return;
        if (requestCode == com.fabrica.autolink.Evolution.INSTALL_REQUEST) evolution.installResult(resultCode, RESULT_OK);
        if (requestCode == EXPORT_MASTER && resultCode == RESULT_OK && result != null && result.getData() != null)
            exportDestination = result.getData();
    }

    @Override protected void onPostResume() {
        super.onPostResume();
        if (exportDestination != null) {
            autoLink.download(exportDestination);
            exportDestination = null;
        }
    }

    private void update(String message) {
        runOnUiThread(() -> { if (!isDestroyed()) status.setText(message); });
    }

    private void runEngine(String kind, String input) {
        if (evolution.held()) { update("EVOLUTION mantiene el nodo en mantenimiento."); return; }
        if (!engines.reserve()) { update("Otro motor está en uso."); return; }
        update("Procesando…");
        executor.execute(() -> {
            try {
                File file = engines.execute(kind, input);
                update("Archivo guardado en la app · " + file.getName() + " · " + file.length() + " B");
            } catch (Exception failure) {
                update(failure.getMessage());
            } finally { engines.release(); }
        });
    }

    private void showRole() {
        long ram = WorkerRole.totalRamMb(this);
        WorkerRole role = WorkerRole.current(this);
        boolean auto = WorkerRole.AUTO.equals(WorkerRole.choice(this));
        roleLabel.setText(String.format(java.util.Locale.ROOT, "%s%s\n%s\nRAM total %.1f GB · recomendado: %s",
            role.label, auto ? " (automático)" : " (manual)", role.detail, ram / 1024.0, WorkerRole.forRamMb(ram).label));
    }

    private void chooseRole() {
        WorkerRole[] roles = WorkerRole.values();
        String[] names = new String[roles.length + 1];
        names[0] = "Automático según RAM";
        for (int i = 0; i < roles.length; i++) names[i + 1] = roles[i].label + " · " + roles[i].detail;
        new AlertDialog.Builder(this).setTitle("Rol del obrero")
            .setItems(names, (dialog, index) -> {
                WorkerRole.choose(this, index == 0 ? WorkerRole.AUTO : roles[index - 1].name());
                showRole();
            }).setNegativeButton("Cerrar", null).show();
    }

    private void showModels() {
        String model = engines.models.recommended();
        new AlertDialog.Builder(this).setTitle("Modelos en el dispositivo")
            .setMessage(model.isEmpty() ? "RAM o espacio insuficiente para el catálogo admitido."
                : "Compatible según RAM y espacio libre: " + model + ". Necesita Ollama en 127.0.0.1. La descarga puede usar Internet.")
            .setNegativeButton("Cerrar", null)
            .setNeutralButton("Eliminar modelo", (dialog,which)->new AlertDialog.Builder(this)
                .setTitle("Eliminar del motor local")
                .setItems(new String[]{LocalModels.SMALL,LocalModels.MEDIUM,LocalModels.LARGE}, (choice,index)->
                    manage(new String[]{LocalModels.SMALL,LocalModels.MEDIUM,LocalModels.LARGE}[index], false)).show())
            .setPositiveButton("Autorizar descarga", (dialog,which)->{
                if (!model.isEmpty()) manage(model, true);
            }).show();
    }

    private void manage(String model, boolean download) {
        if (evolution.held()) { update("EVOLUTION mantiene el nodo en mantenimiento."); return; }
        if (!engines.reserve()) { update("Otro motor está en uso."); return; }
        executor.execute(() -> {
            try {
                if (engines.thermalLimit()) { update("Temperatura elevada. Operación en pausa."); return; }
                if (download) engines.models.pull(model, this::update);
                else engines.models.remove(model);
                update(download ? "Modelo disponible · " + model : "Modelo eliminado · " + model);
            } catch (Exception failure) { update("Ollama local · " + failure.getMessage()); }
            finally { engines.release(); }
        });
    }

    private LinearLayout card(LinearLayout root, String title) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(16),dp(14),dp(16),dp(14));
        GradientDrawable surface = new GradientDrawable();
        surface.setColor(0xff102035);
        surface.setCornerRadius(dp(18));
        surface.setStroke(dp(1),0xff26495f);
        card.setBackground(surface);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1,-2);
        params.topMargin=dp(14);
        root.addView(card,params);
        card.addView(label(title,19,TEXT,true));
        return card;
    }

    private TextView label(String value, int size, int color, boolean bold) {
        TextView view=new TextView(this);
        view.setText(value); view.setTextSize(size); view.setTextColor(color);
        view.setPadding(0,dp(5),0,dp(5));
        if (bold) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }

    private Button button(LinearLayout root, String label) {
        Button button = new Button(this);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextColor(CYAN);
        root.addView(button);
        return button;
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}
