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
    private LinearLayout currentWork;
    private android.widget.VideoView playing;
    private File remotePreview;
    private android.net.Uri exportDestination;

    @Override protected void onStart() { super.onStart(); autoLink.start(); }
    @Override protected void onStop() {
        if (playing != null) playing.pause();
        autoLink.stop();
        super.onStop();
    }
    @Override protected void onDestroy() {
        autoLink.close();
        evolution.close();
        executor.shutdownNow();
        if (playing != null) playing.stopPlayback();
        if (remotePreview != null) remotePreview.delete();
        super.onDestroy();
    }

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
        autoLink = new AutoLink(this, connect, link, engines, activity, resources, evolution,
            message -> { if (!isDestroyed()) beginPreview(message); }, file -> {
                if (isDestroyed()) { file.delete(); return; }
                showLocalResult(file);
                if (remotePreview != null) remotePreview.delete();
                remotePreview = file;
            });
        button(connection, "Descubrir, escanear QR o usar IP").setOnClickListener(v ->
            com.fabrica.autolink.PairingUi.methods(this, () -> autoLink.connect(null), autoLink::connect));
        button(connection, "Buscar actualizaciones").setOnClickListener(v -> evolution.open());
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
        currentWork = card(panel, "Trabajo actual");
        currentWork.setVisibility(android.view.View.GONE);
        status = label("", 14, CYAN, false);
        work.addView(status);
        button(work,"VISION · Tarjeta PNG").setOnClickListener(v -> runEngine("node_image", input.getText().toString()));
        button(work,"CINEMA · Tarjeta animada MP4").setOnClickListener(v -> runEngine("node_video", input.getText().toString()));
        button(work,"SOUND · Voz WAV").setOnClickListener(v -> runEngine("node_audio", input.getText().toString()));
        button(work,"Texto · Ollama local").setOnClickListener(v -> runEngine("node_text", input.getText().toString()));
        button(work,"Gestionar modelos IA").setOnClickListener(v -> showModels());
        button(work,"Comprobar Ollama local").setOnClickListener(v -> executor.execute(() -> {
            try { update(engines.models.status()); }
            catch (Exception failure) { update(failure.getMessage()); }
        }));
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
        beginPreview("Aún no hay un avance disponible");
        update("Procesando…");
        executor.execute(() -> {
            try {
                File file = engines.execute(kind, input);
                runOnUiThread(() -> { if (!isDestroyed()) showLocalResult(file); });
                update("Archivo guardado en la app · " + file.getName() + " · " + file.length() + " B");
            } catch (Exception failure) {
                runOnUiThread(() -> { if (!isDestroyed()) beginPreview("La tarea terminó con un error."); });
                update(failure.getMessage());
            } finally { engines.release(); }
        });
    }

    private void beginPreview(String message) {
        if (playing != null) { playing.stopPlayback(); playing = null; }
        while (currentWork.getChildCount() > 1) currentWork.removeViewAt(1);
        currentWork.addView(label(message, 14, TEXT, false));
        currentWork.setVisibility(android.view.View.VISIBLE);
    }

    private void showLocalResult(File file) {
        beginPreview("Último resultado disponible · " + file.getName());
        String name = file.getName();
        if (name.endsWith(".png")) {
            android.graphics.Bitmap image = android.graphics.BitmapFactory.decodeFile(file.getPath());
            if (image == null) { update("No se pudo abrir la imagen."); return; }
            android.widget.ImageView view = new android.widget.ImageView(this);
            view.setAdjustViewBounds(true);
            view.setImageBitmap(image);
            currentWork.addView(view);
        } else if (name.endsWith(".txt")) {
            try (java.io.InputStream input = new java.io.FileInputStream(file)) {
                java.io.ByteArrayOutputStream text = new java.io.ByteArrayOutputStream();
                byte[] buffer = new byte[2048];
                for (int count; text.size() < 16384 && (count = input.read(buffer)) != -1;)
                    text.write(buffer, 0, count);
                TextView view = label(new String(text.toByteArray(), java.nio.charset.StandardCharsets.UTF_8), 14, TEXT, false);
                view.setTextIsSelectable(true);
                currentWork.addView(view);
            } catch (java.io.IOException error) { update("No se pudo leer el texto."); }
        } else if (name.endsWith(".wav") || name.endsWith(".mp4")) {
            android.widget.VideoView player = new android.widget.VideoView(this);
            playing = player;
            currentWork.addView(player, new LinearLayout.LayoutParams(-1, dp(name.endsWith(".mp4") ? 180 : 1)));
            player.setVideoPath(file.getPath());
            Button play = button(currentWork, "Reproducir");
            play.setOnClickListener(v -> {
                if (player.isPlaying()) { player.pause(); play.setText("Reproducir"); }
                else { player.start(); play.setText("Pausar"); }
            });
            player.setOnCompletionListener(ready -> play.setText("Reproducir"));
            player.setOnErrorListener((failed, what, extra) -> {
                play.setEnabled(false);
                update("No se pudo reproducir este archivo.");
                return true;
            });
        }
    }

    private void showModels() {
        String model = engines.models.recommended();
        new AlertDialog.Builder(this).setTitle("Modelos en el dispositivo")
            .setMessage(model.isEmpty() ? "RAM o espacio insuficiente para el catálogo admitido."
                : "Compatible según RAM y espacio libre: " + model + ". Necesita un servicio Ollama activo en este Android. Este botón descarga el modelo. Puede usar Internet.")
            .setNegativeButton("Cerrar", null)
            .setNeutralButton("Eliminar modelo", (dialog,which)->new AlertDialog.Builder(this)
                .setTitle("Eliminar del motor local")
                .setItems(new String[]{LocalModels.SMALL,LocalModels.MEDIUM}, (choice,index)->
                    manage(index==0 ? LocalModels.SMALL : LocalModels.MEDIUM, false)).show())
            .setPositiveButton("Descargar modelo", (dialog,which)->{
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
