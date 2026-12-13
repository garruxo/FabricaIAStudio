package com.fabrica.genesisnode;

import android.content.Context;
import android.media.MediaCodecList;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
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
        Set<String> allowed = WorkerRole.current(context).engines;
        for (String engine : detected()) if (allowed.contains(engine)) array.put(engine);
        return array;
    }

    private java.util.List<String> detected() {
        java.util.List<String> found = new java.util.ArrayList<>();
        found.add("node_image");
        try {
            for (android.media.MediaCodecInfo codec : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                if (codec.isEncoder() && java.util.Arrays.asList(codec.getSupportedTypes()).contains("video/avc")) {
                    found.add("node_video");
                    break;
                }
            }
        } catch (RuntimeException ignored) {
            // The codec registry may be unavailable.
        }
        if (audioAvailable) found.add("node_audio");
        if (WorkerRole.current(context) == WorkerRole.IA && !models.available().isEmpty()) found.add("node_text");
        return found;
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
                case "node_video": LocalMedia.video(file, input.substring(0, Math.min(80, input.length()))); break;
                case "node_audio": synthesize(input, file); break;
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
        try {
            synthesize("", null);
        } catch (Exception ignored) {
            audioAvailable = false;
        }
    }

    private void synthesize(String input, File file) throws Exception {
        CountDownLatch init = new CountDownLatch(1);
        AtomicBoolean initialized = new AtomicBoolean();
        TextToSpeech tts = new TextToSpeech(context, status -> {
            initialized.set(status == TextToSpeech.SUCCESS);
            init.countDown();
        });
        try {
            if (!init.await(10, TimeUnit.SECONDS) || !initialized.get()) throw new IOException("Voz no disponible.");
            Set<Voice> voices = tts.getVoices();
            audioAvailable = false;
            if (voices != null) {
                for (Voice voice : voices) {
                    if (!voice.isNetworkConnectionRequired() && "es".equals(voice.getLocale().getLanguage())
                            && (voice.getFeatures() == null || !voice.getFeatures().contains("notInstalled"))
                            && tts.setVoice(voice) == TextToSpeech.SUCCESS) {
                        audioAvailable = true;
                        break;
                    }
                }
            }
            if (!audioAvailable) throw new IOException("Instala una voz española sin conexión en Android.");
            if (file == null) return;
            CountDownLatch done = new CountDownLatch(1);
            AtomicBoolean success = new AtomicBoolean();
            String id = file.getName();
            tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                @Override public void onStart(String value) {}
                @Override public void onDone(String value) { if (id.equals(value)) { success.set(true); done.countDown(); } }
                @Override public void onError(String value) { if (id.equals(value)) done.countDown(); }
                @Override public void onStop(String value, boolean interrupted) { if (id.equals(value)) done.countDown(); }
            });
            if (tts.synthesizeToFile(input, new Bundle(), file, id) != TextToSpeech.SUCCESS
                    || !done.await(55, TimeUnit.SECONDS) || !success.get() || file.length() <= 44)
                throw new IOException("La síntesis no produjo audio.");
        } finally {
            tts.stop();
            tts.shutdown();
        }
    }
}
