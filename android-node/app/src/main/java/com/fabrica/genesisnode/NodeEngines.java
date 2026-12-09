package com.fabrica.genesisnode;

import android.content.Context;
import com.fabrica.media.LocalMedia;
import com.fabrica.media.LocalVoice;
import android.os.Build;
import android.os.PowerManager;

import org.json.JSONArray;

import java.io.File;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;

final class NodeEngines {
    private final Context context;
    private final File output;
    private final AtomicBoolean reserved = new AtomicBoolean();
    final LocalModels models;
    private volatile boolean audioAvailable;

    NodeEngines(Context context) {
        this.context = context.getApplicationContext();
        this.output = new File(context.getFilesDir(), "media");
        output.mkdirs();
        models = new LocalModels(context);
    }

    boolean reserve() { return reserved.compareAndSet(false, true); }
    void release() { reserved.set(false); }

    boolean thermalLimit() {
        if (Build.VERSION.SDK_INT < 29) return false;
        PowerManager manager = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
        return manager != null && manager.getCurrentThermalStatus() >= PowerManager.THERMAL_STATUS_MODERATE;
    }

    JSONArray capabilities(boolean enabled) {
        JSONArray array = new JSONArray();
        if (!enabled || thermalLimit() || reserved.get()) return array;
        array.put("node_image");
        if (LocalMedia.videoAvailable()) array.put("node_video");
        if (audioAvailable) array.put("node_audio");
        if (!models.available().isEmpty()) array.put("node_text");
        return array;
    }

    File execute(String kind, String input) throws Exception {
        if (thermalLimit()) throw new IOException("Temperatura elevada. Motor en pausa.");
        if (input.trim().isEmpty()) throw new IOException("Introduce contenido para la tarea.");
        String id = UUID.randomUUID().toString();
        File file;
        switch (kind) {
            case "node_image": file = new File(output, id + ".png"); break;
            case "node_video": file = new File(output, id + ".mp4"); break;
            case "node_audio": file = new File(output, id + ".wav"); break;
            case "node_text": file = new File(output, id + ".txt"); break;
            default: throw new IOException("Motor desconocido.");
        }
        try {
            switch (kind) {
                case "node_image": LocalMedia.image(file, input.substring(0, Math.min(80, input.length()))); break;
                case "node_video": LocalMedia.video(file, input.substring(0, Math.min(80, input.length())), this::thermalLimit); break;
                case "node_audio": LocalVoice.synthesize(context, input, file); break;
                default:
                    try (OutputStreamWriter writer = new OutputStreamWriter(new FileOutputStream(file), StandardCharsets.UTF_8)) {
                        writer.write(models.generate(input));
                    }
            }
            if (file.length() == 0) throw new IOException("El motor no produjo un resultado.");
            return file;
        } catch (Exception failure) {
            file.delete();
            throw failure;
        }
    }

    void probeAudio() {
        audioAvailable = LocalVoice.available(context);
    }
}
