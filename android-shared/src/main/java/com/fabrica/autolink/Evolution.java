package com.fabrica.autolink;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.spec.X509EncodedKeySpec;
import java.util.Arrays;
import java.util.HashSet;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.BooleanSupplier;

import javax.net.ssl.HttpsURLConnection;

/** Package download and verification. Android itself performs installation. */
public final class Evolution implements AutoCloseable {
    public static final int INSTALL_REQUEST = 728;
    static final String APK = "genesis-evolution.apk";
    private final Activity activity;
    private final String component;
    private final SharedPreferences preferences;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final BooleanSupplier reserve;
    private final Runnable release;
    private volatile long lastCheck = -120000;
    private volatile boolean checking;
    private volatile Session connection;
    private volatile JSONObject status = new JSONObject();

    public Evolution(Activity activity, String component, BooleanSupplier reserve, Runnable release) {
        this.activity = activity;
        this.component = component;
        this.reserve = reserve;
        this.release = release;
        preferences = activity.getSharedPreferences("evolution", Activity.MODE_PRIVATE);
    }

    public boolean held() { return preferences.contains("job"); }

    public void connected(LanLink.Endpoint endpoint, String token) {
        if (endpoint == null || token == null || token.isEmpty()) return;
        connection = new Session(endpoint, token);
        if (!checking && SystemClock.elapsedRealtime() - lastCheck >= 60000) check(false);
    }

    public void open() {
        if (connection == null) {
            notice("Conecta con AutoLink para comprobar las versiones.");
            return;
        }
        check(true);
    }

    private void check(boolean interactive) {
        if (checking) {
            if (interactive) notice("EVOLUTION ya está comprobando una versión.");
            return;
        }
        Session session = connection;
        if (session == null) return;
        checking = true;
        lastCheck = SystemClock.elapsedRealtime();
        io.execute(() -> {
            try {
                long installed = version(activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0));
                if (held() && installed >= preferences.getLong("build", Long.MAX_VALUE)) clear();
                JSONObject profile = new JSONObject().put("os", "android").put("arch", "any").put("build", installed);
                status = json(session, "POST", "/devices/" + component + "/self/check", profile);
                JSONObject available = status.optJSONObject("available");
                if (!interactive && available != null) {
                    String tag = available.optString("tag");
                    if (!tag.isEmpty() && !tag.equals(preferences.getString("notified_tag", ""))) {
                        preferences.edit().putString("notified_tag", tag).apply();
                        activity.runOnUiThread(() -> {
                            if (!activity.isFinishing() && !activity.isDestroyed()) {
                                android.widget.Toast.makeText(activity, "Actualización disponible: " + tag,
                                    android.widget.Toast.LENGTH_LONG).show();
                            }
                        });
                    }
                }
                JSONObject job = status.optJSONObject("job");
                if (held() && (job == null || !job.optString("id").equals(preferences.getString("job", "")))) clear();
                if (!interactive && job != null && !held() && !"manual".equals(status.optString("mode"))) {
                    prepare(session, job);
                }
                if (interactive) showOptions(status);
            } catch (Exception failure) {
                if (interactive) notice(failure.getMessage());
            } finally { checking = false; }
        });
    }

    private void showOptions(JSONObject current) {
        activity.runOnUiThread(() -> {
            if (activity.isFinishing() || activity.isDestroyed()) return;
            AlertDialog.Builder dialog = new AlertDialog.Builder(activity).setTitle("GENESIS EVOLUTION");
            JSONObject available = current.optJSONObject("available"), job = current.optJSONObject("job");
            String id = preferences.getString("job", "");
            boolean ready = preferences.getBoolean("ready", false) && new File(activity.getFilesDir(), APK).isFile();
            if (!id.isEmpty()) {
                dialog.setMessage(ready ? "Paquete verificado. Android solicitará confirmación para instalarlo."
                    : "Hay una actualización en preparación o pendiente de recuperación.")
                    .setNeutralButton("Cancelar actualización", (view, which) -> cancel(id));
                if (ready) dialog.setPositiveButton("Abrir instalador de Android", (view, which) -> install(id));
                else if (job != null && !checking) {
                    dialog.setPositiveButton("Reintentar descarga", (view, which) -> stageInteractively(job));
                }
            } else if (job != null) {
                dialog.setMessage("Versión autorizada " + job.optString("tag") + ".")
                    .setPositiveButton("Descargar", (view, which) -> stageInteractively(job));
            } else {
                dialog.setMessage(available == null ? "No hay una versión más reciente compatible."
                    : "Disponible " + available.optString("tag") + ". Pendiente de autorización en CENTRAL.");
            }
            dialog.setNegativeButton("Cerrar", null).show();
        });
    }

    private void stageInteractively(JSONObject job) {
        Session session = connection;
        io.execute(() -> {
            try {
                prepare(session, job);
                showOptions(status);
            } catch (Exception failure) { notice(failure.getMessage()); }
        });
    }

    private void prepare(Session session, JSONObject job) throws Exception {
        if (!reserve.getAsBoolean()) throw new IOException("Espera a que termine el motor de producción.");
        String id = job.getString("id");
        File temporary = new File(activity.getFilesDir(), "genesis-evolution.part.apk");
        try {
            JSONObject envelope = json(session, "GET", "/jobs/" + id + "/manifest", null);
            JSONObject packageInfo = verify(envelope);
            long build = packageInfo.getLong("build");
            if (build <= version(activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0))) {
                throw new IOException("El paquete no es posterior a la versión instalada.");
            }
            if (!preferences.edit().putString("job", id).putLong("build", build).putBoolean("ready", false).commit()) {
                throw new IOException("No se pudo guardar la reserva de actualización.");
            }
            HttpsURLConnection download = open(session, "GET", "/jobs/" + id + "/package");
            try {
                if (download.getResponseCode() != 200) throw new IOException("CENTRAL aún no permite la descarga.");
                long total = packageInfo.getLong("size"), moved = 0;
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                try (InputStream input = download.getInputStream(); FileOutputStream output = new FileOutputStream(temporary)) {
                    byte[] buffer = new byte[65536];
                    for (int count; (count = input.read(buffer)) != -1;) {
                        if (Thread.currentThread().isInterrupted()) throw new InterruptedException();
                        moved += count;
                        if (moved > total) throw new IOException("El APK supera el tamaño firmado.");
                        output.write(buffer, 0, count);
                        digest.update(buffer, 0, count);
                    }
                    output.getFD().sync();
                }
                if (moved != total || !LanLink.hex(digest.digest()).equals(packageInfo.getString("sha256")))
                    throw new IOException("El APK no coincide con la huella firmada.");
            } finally { download.disconnect(); }
            verifyApk(temporary, build);
            File target = new File(activity.getFilesDir(), APK);
            if (!temporary.renameTo(target)) throw new IOException("No se pudo guardar el APK verificado.");
            state(session, id, "prepared");
            preferences.edit().putBoolean("ready", true).commit();
        } catch (Exception failure) {
            if (held() && id.equals(preferences.getString("job",""))) {
                try { state(session, id, "cancelled"); clear(); }
                catch (Exception ignored) { /* Keep the hold until CENTRAL acknowledges cancellation. */ }
            }
            throw failure;
        } finally {
            temporary.delete();
            release.run();
        }
    }

    private JSONObject verify(JSONObject envelope) throws Exception {
        byte[] raw = Base64.decode(envelope.getString("payload"), Base64.DEFAULT);
        byte[] signature = Base64.decode(envelope.getString("signature"), Base64.DEFAULT);
        byte[] key;
        try (InputStream source = activity.getAssets().open("evolution-public.pem")) {
            String pem = new String(read(source, 8192), StandardCharsets.US_ASCII)
                .replace("-----BEGIN PUBLIC KEY-----", "").replace("-----END PUBLIC KEY-----", "");
            key = Base64.decode(pem, Base64.DEFAULT);
        }
        java.security.Signature verifier = java.security.Signature.getInstance("SHA256withRSA");
        verifier.initVerify(KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(key)));
        verifier.update(raw);
        if (!verifier.verify(signature)) throw new IOException("Firma del manifiesto no válida.");
        JSONObject manifest = new JSONObject(new String(raw, StandardCharsets.UTF_8));
        if (manifest.getInt("schema") != 1 || !"stable".equals(manifest.getString("channel")))
            throw new IOException("Canal de actualización no válido.");
        JSONArray packages = manifest.getJSONArray("packages");
        for (int i = 0; i < packages.length(); i++) {
            JSONObject candidate = packages.getJSONObject(i);
            if (component.equals(candidate.getString("component")) && "android".equals(candidate.getString("os"))
                    && "any".equals(candidate.getString("arch"))
                    && envelope.getString("file").equals(candidate.getString("file"))) return candidate;
        }
        throw new IOException("El paquete no coincide con esta aplicación.");
    }

    private void verifyApk(File path, long build) throws Exception {
        verifyApk(activity, path, build);
    }

    @SuppressWarnings("deprecation")
    public static void verifyApk(Activity activity, File path, long build) throws Exception {
        PackageManager manager = activity.getPackageManager();
        PackageInfo installed = manager.getPackageInfo(activity.getPackageName(), PackageManager.GET_SIGNATURES);
        PackageInfo candidate = manager.getPackageArchiveInfo(path.getAbsolutePath(), PackageManager.GET_SIGNATURES);
        if (candidate == null || !activity.getPackageName().equals(candidate.packageName) || version(candidate) != build
                || installed.signatures == null || installed.signatures.length == 0 || candidate.signatures == null
                || !new HashSet<Signature>(Arrays.asList(installed.signatures))
                    .equals(new HashSet<Signature>(Arrays.asList(candidate.signatures)))) {
            throw new IOException("El APK no tiene la identidad, versión o firma de la app instalada.");
        }
    }

    private static long version(PackageInfo pack) {
        return Build.VERSION.SDK_INT >= 28 ? pack.getLongVersionCode() : pack.versionCode;
    }

    private void install(String id) {
        Session session = connection;
        io.execute(() -> {
            try {
                File file = new File(activity.getFilesDir(), APK);
                verifyApk(file, preferences.getLong("build", 0));
                state(session, id, "applying");
                activity.runOnUiThread(() -> {
                    if (activity.isDestroyed() || activity.isFinishing()) return;
                    try {
                        Uri packageUri = Uri.parse("content://" + activity.getPackageName() + ".evolution/package");
                        Intent intent = new Intent(Intent.ACTION_INSTALL_PACKAGE).setDataAndType(packageUri, "application/vnd.android.package-archive")
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                            .putExtra(Intent.EXTRA_RETURN_RESULT, true);
                        activity.startActivityForResult(intent, INSTALL_REQUEST);
                    } catch (RuntimeException unavailable) {
                        notice("Android no pudo abrir el instalador.");
                        cancel(id);
                    }
                });
            } catch (Exception failure) { notice(failure.getMessage()); }
        });
    }

    public void installResult(int result, int completed) {
        if (result != completed && held()) cancel(preferences.getString("job", ""));
    }

    private void cancel(String id) {
        Session session = connection;
        io.execute(() -> {
            try { state(session, id, "cancelled"); clear(); }
            catch (Exception failure) { notice("CENTRAL no confirmó la cancelación."); }
        });
    }

    private void clear() {
        preferences.edit().clear().commit();
        new File(activity.getFilesDir(), APK).delete();
    }

    private void state(Session session, String id, String state) throws Exception {
        json(session, "POST", "/jobs/" + id + "/state", new JSONObject().put("state", state));
    }

    private HttpsURLConnection open(Session session, String method, String path) throws Exception {
        if (session == null) throw new IOException("AutoLink no está conectado.");
        HttpsURLConnection connection = LanLink.open(session.endpoint, "/api/evolution" + path);
        connection.setRequestMethod(method);
        connection.setRequestProperty("Authorization", "Bearer " + session.token);
        connection.setReadTimeout(60000);
        return connection;
    }

    private JSONObject json(Session session, String method, String path, JSONObject body) throws Exception {
        HttpsURLConnection connection = open(session, method, path);
        try {
            if (body != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type","application/json");
                try (java.io.OutputStream output = connection.getOutputStream()) {
                    output.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int code = connection.getResponseCode();
            if (code != 200) throw new IOException("EVOLUTION devolvió HTTP " + code + ".");
            try (InputStream data = connection.getInputStream()) {
                return new JSONObject(new String(read(data, 800000), StandardCharsets.UTF_8));
            }
        } finally { connection.disconnect(); }
    }

    private static byte[] read(InputStream source, int limit) throws IOException {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] chunk = new byte[8192];
        for (int count; (count = source.read(chunk)) != -1;) {
            if (buffer.size() + count > limit) throw new IOException("Respuesta demasiado grande.");
            buffer.write(chunk, 0, count);
        }
        return buffer.toByteArray();
    }

    private void notice(String message) {
        activity.runOnUiThread(() -> {
            if (!activity.isFinishing() && !activity.isDestroyed()) {
                new AlertDialog.Builder(activity).setTitle("GENESIS EVOLUTION")
                    .setMessage(message).setPositiveButton("Cerrar", null).show();
            }
        });
    }

    @Override public void close() { io.shutdownNow(); }

    private static final class Session {
        final LanLink.Endpoint endpoint;
        final String token;
        Session(LanLink.Endpoint endpoint, String token) { this.endpoint = endpoint; this.token = token; }
    }
}
