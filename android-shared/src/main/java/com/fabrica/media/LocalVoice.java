package com.fabrica.media;

import android.content.Context;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;

import java.io.File;
import java.io.IOException;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

public final class LocalVoice {
    private LocalVoice() {}

    public static boolean available(Context context) {
        try {
            synthesize(context, "", null);
            return true;
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
            return false;
        } catch (Exception unavailable) {
            return false;
        }
    }

    public static void synthesize(Context context, String input, File file) throws Exception {
        CountDownLatch init = new CountDownLatch(1);
        AtomicBoolean initialized = new AtomicBoolean();
        TextToSpeech tts = new TextToSpeech(context, status -> {
            initialized.set(status == TextToSpeech.SUCCESS);
            init.countDown();
        });
        try {
            if (!init.await(10, TimeUnit.SECONDS) || !initialized.get()) throw new IOException("Voz no disponible.");
            Set<Voice> voices = tts.getVoices();
            boolean audioAvailable = false;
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
