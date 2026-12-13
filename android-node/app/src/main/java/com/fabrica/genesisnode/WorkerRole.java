package com.fabrica.genesisnode;

import android.app.ActivityManager;
import android.content.Context;
import android.content.SharedPreferences;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

/** Rol del obrero según la RAM total del móvil; el usuario puede fijarlo a mano. */
enum WorkerRole {
    IA("IA ligera", "Modelos de 1B a 3B: guiones, títulos y resúmenes.",
        "node_text", "node_audio", "node_image", "node_video"),
    VOZ("Voz y vídeo", "Voces TTS y tarjetas animadas, sin modelos de IA.",
        "node_audio", "node_image", "node_video"),
    SIMPLE("Tareas simples", "Tarjetas de imagen y trabajos ligeros.",
        "node_image");

    static final String AUTO = "auto";
    private static final String PREFS = "worker_role";
    final String label;
    final String detail;
    final Set<String> engines;

    WorkerRole(String label, String detail, String... engines) {
        this.label = label;
        this.detail = detail;
        this.engines = Collections.unmodifiableSet(new HashSet<>(Arrays.asList(engines)));
    }

    /** Android informa menos RAM de la anunciada: un móvil de 8 GB da unos 7,3 GB. */
    static WorkerRole forRamMb(long totalMb) {
        if (totalMb >= 7000) return IA;
        if (totalMb >= 5000) return VOZ;
        return SIMPLE;
    }

    static long totalRamMb(Context context) {
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        if (manager == null) return 0;
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        manager.getMemoryInfo(memory);
        return memory.totalMem / 1048576;
    }

    /** Valor guardado: "auto" o el nombre de un rol. */
    static String choice(Context context) {
        return prefs(context).getString("role", AUTO);
    }

    static void choose(Context context, String value) {
        prefs(context).edit().putString("role", value).apply();
    }

    static WorkerRole current(Context context) {
        String value = choice(context);
        if (!AUTO.equals(value)) {
            try { return valueOf(value); } catch (IllegalArgumentException ignored) { /* vuelve a auto */ }
        }
        return forRamMb(totalRamMb(context));
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
