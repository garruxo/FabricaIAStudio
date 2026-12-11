package com.fabrica.masterstudio;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.provider.Settings;

import com.fabrica.autolink.Evolution;
import com.fabrica.autolink.LanLink;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/** Public release checks never send centralita or device credentials. */
final class GitHubUpdates implements AutoCloseable {
    private static final String REPO = "garruxo/FabricaIAStudio";
    private static final String APK = "genesis-master-release.apk";
    private static final long MAX_APK = 250L * 1024 * 1024;
    private static final Pattern TAG = Pattern.compile("genesis-master-v(0|[1-9][0-9]{0,2})\\.(0|[1-9][0-9]{0,2})\\.(0|[1-9][0-9]{0,2})");
    private final Activity activity;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final OkHttpClient http = new OkHttpClient.Builder().followRedirects(false)
        .connectTimeout(15, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build();
    private boolean busy;

    GitHubUpdates(Activity activity) { this.activity = activity; }

    @SuppressWarnings("deprecation")
    private long installedBuild() throws Exception {
        PackageInfo installed = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0);
        return android.os.Build.VERSION.SDK_INT >= 28 ? installed.getLongVersionCode() : installed.versionCode;
    }

    static long buildFor(String tag) {
        Matcher version = TAG.matcher(tag);
        if (!version.matches()) return -1;
        return Long.parseLong(version.group(1)) * 1000000L
            + Long.parseLong(version.group(2)) * 1000L + Long.parseLong(version.group(3));
    }

    void open() {
        if (busy) return;
        busy = true;
        io.execute(() -> {
            try {
                long installed = installedBuild();
                Release available = findRelease(installed);
                finish(() -> {
                    if (available == null) {
                        notice("No hay una versión MASTER de GitHub más reciente.");
                        return;
                    }
                    new AlertDialog.Builder(activity).setTitle(available.tag)
                        .setMessage("Publicada: " + available.date + "\nCódigo: " + available.build
                            + "\n\n" + available.notes + "\n\n" + available.url)
                        .setNegativeButton("Cerrar", null)
                        .setPositiveButton("Descargar y verificar", (dialog, button) -> download(available)).show();
                });
            } catch (Exception failure) { finish(() -> notice("No se pudo consultar GitHub. " + failure.getMessage())); }
        });
    }

    private Release findRelease(long installed) throws Exception {
        String endpoint = "https://api.github.com/repos/" + REPO + "/releases?per_page=30";
        try (Response response = http.newCall(new Request.Builder().url(endpoint)
                .header("Accept", "application/vnd.github+json").build()).execute()) {
            if (!response.isSuccessful() || response.body() == null) throw new IOException("HTTP " + response.code());
            JSONArray releases;
            try (InputStream input = response.body().byteStream()) {
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                byte[] buffer = new byte[8192];
                for (int count; (count = input.read(buffer)) != -1;) {
                    if (data.size() + count > 4 * 1024 * 1024) throw new IOException("Respuesta demasiado grande.");
                    data.write(buffer, 0, count);
                }
                releases = new JSONArray(new String(data.toByteArray(), StandardCharsets.UTF_8));
            }
            Release latest = null;
            for (int i = 0; i < releases.length(); i++) {
                JSONObject row = releases.getJSONObject(i);
                if (row.optBoolean("draft") || row.optBoolean("prerelease")) continue;
                String tag = row.optString("tag_name");
                long build = buildFor(tag);
                if (build <= installed || (latest != null && build <= latest.build)) continue;
                String url = "https://github.com/" + REPO + "/releases/download/" + tag + "/" + APK;
                JSONArray assets = row.optJSONArray("assets");
                for (int j = 0; assets != null && j < assets.length(); j++) {
                    JSONObject asset = assets.getJSONObject(j);
                    String hash = asset.optString("digest");
                    long size = asset.optLong("size");
                    if (!url.equals(asset.optString("browser_download_url")) || !hash.matches("sha256:[a-f0-9]{64}")
                            || size <= 0 || size > MAX_APK) continue;
                    String notes = row.optString("body", "");
                    latest = new Release(tag, build, row.optString("published_at"), notes.substring(0, Math.min(3000, notes.length())),
                        url, hash.substring(7), size);
                    break;
                }
            }
            return latest;
        }
    }

    private Response fetchApk(String initial) throws IOException {
        HttpUrl url = HttpUrl.get(initial);
        for (int i = 0; i < 4; i++) {
            if (!url.isHttps() || url.port() != 443 || !url.username().isEmpty() || !url.password().isEmpty()
                    || !(url.host().equals("github.com") || url.host().equals("release-assets.githubusercontent.com")
                        || url.host().equals("objects.githubusercontent.com"))) throw new IOException("Destino de descarga no autorizado.");
            Response response = http.newCall(new Request.Builder().url(url).build()).execute();
            if (!response.isRedirect()) return response;
            String location = response.header("Location");
            response.close();
            url = location == null ? null : url.resolve(location);
            if (url == null) break;
        }
        throw new IOException("Redirección de GitHub no válida.");
    }

    private void download(Release release) {
        if (busy) return;
        busy = true;
        io.execute(() -> {
            File temporary = null;
            try {
                temporary = File.createTempFile("master-release-", ".apk", activity.getCacheDir());
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                long moved = 0;
                try (Response response = fetchApk(release.url)) {
                    if (!response.isSuccessful() || response.body() == null) throw new IOException("HTTP " + response.code());
                    try (InputStream input = response.body().byteStream(); FileOutputStream output = new FileOutputStream(temporary)) {
                        byte[] buffer = new byte[65536];
                        for (int count; (count = input.read(buffer)) != -1;) {
                            if (Thread.currentThread().isInterrupted()) throw new IOException("Descarga cancelada.");
                            moved += count;
                            if (moved > release.size) throw new IOException("Tamaño inesperado.");
                            digest.update(buffer, 0, count);
                            output.write(buffer, 0, count);
                        }
                    }
                }
                if (moved != release.size || !release.hash.equals(LanLink.hex(digest.digest())))
                    throw new IOException("La suma SHA-256 no coincide.");
                if (release.build <= installedBuild()) throw new IOException("El paquete ya no es una actualización.");
                Evolution.verifyApk(activity, temporary, release.build);
                if (!temporary.renameTo(new File(activity.getCacheDir(), APK))) throw new IOException("No se pudo guardar el APK.");
                finish(() -> promptInstall(release));
            } catch (Exception failure) { finish(() -> notice("Actualización rechazada. " + failure.getMessage())); }
            finally { if (temporary != null) temporary.delete(); }
        });
    }

    private void promptInstall(Release release) {
        new AlertDialog.Builder(activity).setTitle(release.tag)
            .setMessage("APK verificada. Android solicitará confirmación para actualizar.")
            .setNegativeButton("Cerrar", null).setPositiveButton("Abrir instalador", (dialog, which) -> {
                if (!activity.getPackageManager().canRequestPackageInstalls()) {
                    new AlertDialog.Builder(activity).setMessage("Autoriza a MASTER a abrir APK en Ajustes. Vuelve y pulsa Abrir instalador.")
                        .setNegativeButton("Cerrar", null)
                        .setPositiveButton("Ajustes", (d, w) -> {
                            try {
                                activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                    Uri.parse("package:" + activity.getPackageName())));
                                promptInstall(release);
                            } catch (RuntimeException unavailable) { notice("Android no pudo abrir estos ajustes."); }
                        }).show();
                    return;
                }
                try {
                    Uri uri = Uri.parse("content://" + activity.getPackageName() + ".evolution/github-master");
                    activity.startActivity(new Intent(Intent.ACTION_INSTALL_PACKAGE)
                        .setDataAndType(uri, "application/vnd.android.package-archive")
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
                } catch (RuntimeException unavailable) { notice("Android no pudo abrir el instalador."); }
            }).show();
    }

    private void finish(Runnable action) {
        activity.runOnUiThread(() -> {
            busy = false;
            if (!activity.isFinishing() && !activity.isDestroyed()) action.run();
        });
    }

    private void notice(String message) {
        new AlertDialog.Builder(activity).setMessage(message).setPositiveButton("Cerrar", null).show();
    }

    @Override public void close() {
        http.dispatcher().cancelAll();
        io.shutdownNow();
    }

    private static final class Release {
        final String tag, date, notes, url, hash;
        final long build, size;

        Release(String tag, long build, String date, String notes, String url, String hash, long size) {
            this.tag = tag;
            this.build = build;
            this.date = date;
            this.notes = notes;
            this.url = url;
            this.hash = hash;
            this.size = size;
        }
    }
}
