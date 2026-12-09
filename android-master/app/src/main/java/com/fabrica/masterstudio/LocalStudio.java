package com.fabrica.masterstudio;

import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.PowerManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.fabrica.media.LocalMedia;
import com.fabrica.media.LocalVoice;

import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Local, explicitly requested exports. MASTER keeps its central operator role. */
final class LocalStudio implements AutoCloseable {
    static final int EXPORT = 739;

    interface Preview {
        void open(String name, String extension, File file);
    }

    private final MainActivity activity;
    private final Preview preview;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private AlertDialog dialog;
    private TextView status;
    private Button show, save;
    private File result;
    private File pendingExport;
    private boolean busy;

    LocalStudio(MainActivity activity, Preview preview) {
        this.activity = activity;
        this.preview = preview;
    }

    void open() {
        if (dialog != null && dialog.isShowing()) return;
        LinearLayout form = new LinearLayout(activity);
        form.setOrientation(LinearLayout.VERTICAL);
        int padding = (int) (18 * activity.getResources().getDisplayMetrics().density);
        form.setPadding(padding, 0, padding, 0);
        EditText text = new EditText(activity);
        text.setHint("Título de la tarjeta o texto para locución");
        text.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(1500)});
        form.addView(text);
        button(form, "Render gráfico · Tarjeta PNG", () -> generate("png", text.getText().toString()));
        button(form, "Vídeo · Tarjeta animada MP4", () -> generate("mp4", text.getText().toString()))
            .setEnabled(LocalMedia.videoAvailable());
        button(form, "Sonido · Locución WAV", () -> generate("wav", text.getText().toString()));
        status = new TextView(activity);
        status.setText(result == null ? "Selecciona un motor." : "Resultado listo para revisar o guardar.");
        form.addView(status);
        show = button(form, "Previsualizar", this::show);
        save = button(form, "Guardar archivo", this::save);
        syncButtons();
        dialog = new AlertDialog.Builder(activity).setTitle("Motores de este MASTER")
            .setView(form).setNegativeButton("Cerrar", null).show();
    }

    private Button button(LinearLayout form, String label, Runnable action) {
        Button button = new Button(activity);
        button.setText(label);
        button.setOnClickListener(v -> action.run());
        form.addView(button);
        return button;
    }

    private void syncButtons() {
        boolean ready = !busy && result != null;
        show.setEnabled(ready);
        save.setEnabled(ready && pendingExport == null);
    }

    private boolean thermalLimit() {
        if (Build.VERSION.SDK_INT < 29) return false;
        PowerManager manager = activity.getSystemService(PowerManager.class);
        return manager != null && manager.getCurrentThermalStatus() >= PowerManager.THERMAL_STATUS_MODERATE;
    }

    private void generate(String extension, String input) {
        if (busy || pendingExport != null) return;
        String content = input.trim();
        if (content.isEmpty()) { status.setText("Escribe un título o texto para la locución."); return; }
        if (thermalLimit()) { status.setText("El dispositivo necesita enfriarse."); return; }
        busy = true;
        syncButtons();
        status.setText("Procesando · aún no hay un avance disponible.");
        worker.execute(() -> {
            File output = null;
            try {
                output = File.createTempFile("genesis-master-", "." + extension, activity.getCacheDir());
                String title = content.substring(0, Math.min(80, content.length()));
                switch (extension) {
                    case "png": LocalMedia.image(output, title); break;
                    case "mp4": LocalMedia.video(output, title, this::thermalLimit); break;
                    case "wav": LocalVoice.synthesize(activity.getApplicationContext(), content, output); break;
                    default: throw new IOException("Formato no disponible.");
                }
                if (output.length() == 0) throw new IOException("El motor no produjo un archivo.");
                File generated = output;
                activity.runOnUiThread(() -> {
                    if (activity.isDestroyed()) { generated.delete(); return; }
                    if (result != null) result.delete();
                    result = generated;
                    complete("Resultado listo · " + extension.toUpperCase(java.util.Locale.ROOT));
                });
            } catch (Exception failure) {
                if (output != null) output.delete();
                activity.runOnUiThread(() -> complete(failure.getMessage()));
            }
        });
    }

    private void complete(String message) {
        if (activity.isDestroyed()) return;
        busy = false;
        status.setText(message);
        syncButtons();
    }

    private String extension(File file) {
        String name = file.getName();
        return name.substring(name.lastIndexOf('.') + 1);
    }

    private void show() {
        if (busy || result == null) return;
        File original = result;
        String extension = extension(original);
        busy = true;
        syncButtons();
        worker.execute(() -> {
            File copy = null;
            try {
                copy = File.createTempFile("genesis-media-preview-", "." + extension, activity.getCacheDir());
                Files.copy(original.toPath(), copy.toPath(), StandardCopyOption.REPLACE_EXISTING);
                File ready = copy;
                activity.runOnUiThread(() -> {
                    if (activity.isDestroyed() || !dialog.isShowing()) { ready.delete(); complete("Resultado listo."); return; }
                    complete("Resultado listo.");
                    preview.open("Resultado " + extension.toUpperCase(java.util.Locale.ROOT), extension, ready);
                });
            } catch (IOException failure) {
                if (copy != null) copy.delete();
                activity.runOnUiThread(() -> complete("No se pudo abrir la previsualización."));
            }
        });
    }

    private void save() {
        if (busy || result == null || pendingExport != null) return;
        String extension = extension(result);
        String media = "png".equals(extension) ? "image/png" : "mp4".equals(extension) ? "video/mp4" : "audio/wav";
        pendingExport = result;
        syncButtons();
        try {
            activity.startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(media)
                .addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE, "genesis." + extension), EXPORT);
        } catch (android.content.ActivityNotFoundException failure) {
            pendingExport = null;
            complete("Android no ofrece un selector para guardar el archivo.");
        }
    }

    void export(Uri destination) {
        File source = pendingExport;
        pendingExport = null;
        if (source == null || destination == null) { syncButtons(); return; }
        busy = true;
        syncButtons();
        worker.execute(() -> {
            try (OutputStream output = activity.getContentResolver().openOutputStream(destination)) {
                if (output == null) throw new IOException("El destino no está disponible.");
                Files.copy(source.toPath(), output);
                activity.runOnUiThread(() -> complete("Archivo guardado. Puedes adjuntarlo a una orden."));
            } catch (IOException | RuntimeException failure) {
                activity.runOnUiThread(() -> complete("No se pudo guardar el archivo. " + failure.getMessage()));
            }
        });
    }

    @Override public void close() {
        worker.shutdownNow();
        if (result != null) result.delete();
    }
}
