package com.fabrica.masterstudio;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PathMeasure;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;

public final class NeuralMap extends View {
    private static final String CENTRAL = "genesis-central";
    private static final String FACTORY = "genesis-factory";
    private static final int CYAN = 0xff5ceaff;
    private static final int VIOLET = 0xffb99cff;
    private static final int SILVER = 0xffd5efff;
    private static final float WIDTH = 480;
    private static final float HEIGHT = 460;
    private final Paint ink = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Shader background = new LinearGradient(0, 0, 480, 460,
        new int[]{0xff060819, 0xff10243d, 0xff0a1026}, null, Shader.TileMode.CLAMP);
    private final float[] position = new float[2];
    private final Map<String, Entity> entities = new LinkedHashMap<>();
    private final Map<String, Channel> channels = new HashMap<>();
    private final Map<String, JSONObject> active = new LinkedHashMap<>();
    private JSONArray history = new JSONArray();
    private Listener listener;
    private final GestureDetector gesture;
    private final ScaleGestureDetector scale;
    private float zoom = 1, panX, panY;
    private boolean stale = true;
    private boolean nodesOnly;
    private String selected = "";
    private long animationStart = android.os.SystemClock.uptimeMillis();

    interface Listener {
        void selected(String id, JSONObject transfer);
    }

    public NeuralMap(Context context) {
        super(context);
        setContentDescription("NEURAL LIVE NETWORK. Pellizca para ampliar y toca un nodo o pulso.");
        scale = new ScaleGestureDetector(context, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override public boolean onScale(ScaleGestureDetector detector) {
                float old = zoom;
                zoom = Math.max(.7f, Math.min(4f, zoom * detector.getScaleFactor()));
                panX = detector.getFocusX() - (detector.getFocusX() - panX) * zoom / old;
                panY = detector.getFocusY() - (detector.getFocusY() - panY) * zoom / old;
                invalidate();
                return true;
            }
        });
        gesture = new GestureDetector(context, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent event) { return true; }
            @Override public boolean onScroll(MotionEvent down, MotionEvent move, float dx, float dy) {
                if (!scale.isInProgress()) {
                    panX -= dx;
                    panY -= dy;
                    invalidate();
                }
                return true;
            }
            @Override public boolean onDoubleTap(MotionEvent event) {
                zoom = 1;
                panX = panY = 0;
                invalidate();
                return true;
            }
            @Override public boolean onSingleTapConfirmed(MotionEvent event) {
                selectAt((event.getX() - panX) / drawingScale(), (event.getY() - panY) / drawingScale());
                performClick();
                return true;
            }
        });
        setData(null);
    }

    void setListener(Listener listener) { this.listener = listener; }

    void setNodesOnly() { nodesOnly = true; }

    public void setData(JSONArray nodes) {
        entities.clear();
        if (!nodesOnly) {
            entities.put(CENTRAL, new Entity("GENESIS CENTRAL", 240, 218, CYAN, 32));
            entities.put(FACTORY, new Entity("FÁBRICA IA", 240, 383, VIOLET, 23));
        }
        int count = nodes == null ? 0 : nodes.length();
        for (int i = 0; i < count; i++) {
            JSONObject node = nodes.optJSONObject(i);
            if (node == null) continue;
            int ring = i / 12;
            double angle = -Math.PI / 2 + i % 12 * 2 * Math.PI / Math.min(12, count - ring * 12);
            float x = 240 + (float) Math.cos(angle) * (158 + ring * 75);
            float y = 206 + (float) Math.sin(angle) * (140 + ring * 74);
            entities.put(node.optString("id"), new Entity(node.optString("name", "Nodo"), x, y,
                "offline".equals(node.optString("status")) ? 0xff8094ad : 0xff5cf8c9, 12));
        }
        rebuildChannels();
        invalidate();
    }

    void transfers(JSONArray running, JSONArray completed) {
        if (running != null) {
            active.clear();
            for (int i = 0; i < running.length(); i++) {
                JSONObject transfer = running.optJSONObject(i);
                if (transfer != null) active.put(transfer.optString("id"), transfer);
            }
        }
        if (completed != null) history = completed;
        rebuildChannels();
        invalidate();
    }

    void setConnected(boolean connected) {
        stale = !connected;
        if (stale) active.clear();
        rebuildChannels();
        invalidate();
    }

    public void setStale() { setConnected(false); }

    private void rebuildChannels() {
        boolean external = false;
        for (JSONObject transfer : active.values()) external |= "production-client".equals(transfer.optString("destination"));
        for (int i = 0; i < history.length(); i++) {
            JSONObject entry = history.optJSONObject(i);
            external |= entry != null && "production-client".equals(entry.optString("destination"));
        }
        if (external && !nodesOnly) entities.put("production-client", new Entity("CLIENTE WEB", 394, 402, 0xff93adff, 12));
        else entities.remove("production-client");
        channels.clear();
        // Hilos estructurales: siempre visibles, incluso sin transferencias.
        if (!nodesOnly) {
            Entity center = entities.get(CENTRAL), factory = entities.get(FACTORY);
            if (center != null && factory != null) channels.put(CENTRAL + ":" + FACTORY, new Channel(center, factory));
            for (Map.Entry<String, Entity> node : entities.entrySet()) {
                if (!CENTRAL.equals(node.getKey()) && !FACTORY.equals(node.getKey()))
                    channels.put(node.getKey() + ":" + CENTRAL, new Channel(node.getValue(), center));
            }
        }
        for (int i = 0; i < history.length(); i++) addChannel(history.optJSONObject(i));
        for (JSONObject transfer : active.values()) addChannel(transfer);
    }

    private void addChannel(JSONObject entry) {
        if (entry == null) return;
        String from = entry.optString("origin"), to = entry.optString("destination");
        Entity start = entities.get(from), end = entities.get(to);
        if (start == null || end == null || start == end) return;
        channels.computeIfAbsent(from + ":" + to, key -> new Channel(start, end));
    }

    static float progress(long bytes, long total) {
        return total <= 0 ? -1 : Math.max(0, Math.min(1, (float) bytes / total));
    }

    private boolean position(JSONObject transfer) {
        Channel path = channels.get(transfer.optString("origin") + ":" + transfer.optString("destination"));
        float progress = progress(transfer.optLong("bytes"), transfer.optLong("total"));
        return path != null && progress > 0 && path.measure.getPosTan(path.measure.getLength() * progress, position, null);
    }

    private float drawingScale() { return Math.max(.01f, Math.min(getWidth() / WIDTH, getHeight() / HEIGHT) * zoom); }

    private void selectAt(float x, float y) {
        if (listener == null) return;
        for (JSONObject transfer : active.values()) {
            if (position(transfer) && Math.hypot(x - position[0], y - position[1]) < 15) {
                listener.selected("", transfer);
                return;
            }
        }
        for (Map.Entry<String, Entity> entry : entities.entrySet()) {
            Entity node = entry.getValue();
            if (Math.hypot(x - node.x, y - node.y) < node.radius + 12) {
                selected = entry.getKey();
                invalidate();
                listener.selected(selected, null);
                return;
            }
        }
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        if (getParent() != null && event.getActionMasked() == MotionEvent.ACTION_DOWN)
            getParent().requestDisallowInterceptTouchEvent(true);
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN && getParent() != null) {
            getParent().requestDisallowInterceptTouchEvent(true);
        }
        scale.onTouchEvent(event);
        gesture.onTouchEvent(event);
        return true;
    }

    @Override public boolean performClick() { return super.performClick(); }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        canvas.drawColor(0xff080e20);
        canvas.save();
        canvas.translate(panX, panY);
        float factor = drawingScale();
        canvas.scale(factor, factor);
        ink.setShader(background);
        canvas.drawRoundRect(0, 0, WIDTH, HEIGHT, 20, 20, ink);
        ink.setShader(null);
        ink.setColor(0x244fb8ef);
        ink.setStrokeWidth(1);
        for (int i = 0; i < 10; i++) canvas.drawLine(18, 245 + i * 19, 462, 245 + i * 19, ink);
        for (int i = -7; i <= 7; i++) canvas.drawLine(240 + i * 12, 208, 240 + i * 39, 460, ink);
        float phase = ((android.os.SystemClock.uptimeMillis() - animationStart) % 4000L) / 4000f;
        ink.setStyle(Paint.Style.STROKE);
        for (Channel path : channels.values()) {
            ink.setStrokeWidth(7);
            ink.setColor(0x172bdaff);
            canvas.drawPath(path.path, ink);
            ink.setStrokeWidth(1.4f);
            ink.setColor(0x9466c8ed);
            canvas.drawPath(path.path, ink);
            // Pulso holográfico por cada enlace físico/lógico conocido.
            if (!stale && path.measure.getPosTan(path.measure.getLength() * phase, position, null)) {
                ink.setStyle(Paint.Style.FILL);
                ink.setColor(0x885ceaff);
                canvas.drawCircle(position[0], position[1], 5.5f, ink);
                ink.setColor(0xffe8ffff);
                canvas.drawCircle(position[0], position[1], 2.2f, ink);
                ink.setStyle(Paint.Style.STROKE);
            }
        }
        ink.setStyle(Paint.Style.FILL);
        for (Map.Entry<String, Entity> entry : entities.entrySet()) drawEntity(canvas, entry.getKey(), entry.getValue());
        for (JSONObject transfer : active.values()) {
            if (!stale && position(transfer)) {
                ink.setColor(color(transfer.optString("kind")));
                canvas.drawCircle(position[0], position[1], 6, ink);
                ink.setColor(Color.WHITE);
                canvas.drawCircle(position[0], position[1], 2.4f, ink);
            }
        }
        label(canvas, stale ? "SYNAPSE SIN SEÑAL" : active.isEmpty() ? "SIN TRANSFERENCIAS ACTIVAS" : active.size() + " TRANSFERENCIAS ACTIVAS",
            240, 26, 12, SILVER);
        canvas.restore();
        if (getWindowVisibility() == VISIBLE && isShown()) postInvalidateDelayed(45);
    }

    private void drawEntity(Canvas canvas, String id, Entity node) {
        float x = node.x, y = node.y, r = node.radius;
        ink.setShader(node.glow);
        canvas.drawCircle(x, y, r * 2.5f, ink);
        ink.setShader(null);
        ink.setColor(node.color);
        ink.setStyle(Paint.Style.STROKE);
        ink.setStrokeWidth(id.equals(selected) ? 3f : 1.4f);
        canvas.drawCircle(x, y, r * 1.25f, ink);
        if (CENTRAL.equals(id)) {
            canvas.drawOval(x - 49, y - 18, x + 49, y + 18, ink);
            canvas.drawArc(x - 55, y - 55, x + 55, y + 55, 210, 115, false, ink);
            canvas.drawArc(x - 55, y - 55, x + 55, y + 55, 30, 115, false, ink);
        } else if (FACTORY.equals(id)) {
            canvas.drawRoundRect(x - r, y - r, x + r, y + r, 5, 5, ink);
        }
        ink.setStyle(Paint.Style.FILL);
        if (!CENTRAL.equals(id) && !FACTORY.equals(id)) {
            // Figura holográfica en miniatura: cabeza, torso, brazos y piernas.
            float bob = (float) Math.sin((android.os.SystemClock.uptimeMillis() - animationStart) / 580.0 + x) * 1.4f;
            ink.setColor(node.color);
            canvas.drawCircle(x, y - 5 + bob, 3.2f, ink);
            ink.setStyle(Paint.Style.STROKE);
            ink.setStrokeWidth(1.7f);
            canvas.drawLine(x, y - 1 + bob, x, y + 7 + bob, ink);
            canvas.drawLine(x - 5, y + 1 + bob, x + 5, y + 1 + bob, ink);
            canvas.drawLine(x, y + 7 + bob, x - 4, y + 11 + bob, ink);
            canvas.drawLine(x, y + 7 + bob, x + 4, y + 11 + bob, ink);
            ink.setStyle(Paint.Style.FILL);
        } else {
            canvas.drawCircle(x, y, r * .52f, ink);
            ink.setColor(0xffedffff);
            canvas.drawCircle(x, y, r * .16f, ink);
        }
        String label = node.name.length() > 19 ? node.name.substring(0, 18) + "…" : node.name;
        label(canvas, label, x, y + r * 1.35f + 13, r > 20 ? 13 : 10, SILVER);
    }

    private void label(Canvas canvas, String text, float x, float y, float size, int color) {
        ink.setTextAlign(Paint.Align.CENTER);
        ink.setTextSize(size);
        ink.setColor(color);
        canvas.drawText(text, x, y, ink);
    }

    static int color(String kind) {
        switch (kind) {
            case "video": return 0xff93aeff;
            case "image": return 0xffff9be1;
            case "audio": return 0xff73ffbb;
            case "script": return 0xffffe090;
            case "order": return 0xffd3a5ff;
            case "error": return 0xffff777f;
            default: return CYAN;
        }
    }

    private static final class Entity {
        final String name;
        final float x, y, radius;
        final int color;
        final Shader glow;

        Entity(String name, float x, float y, int color, float radius) {
            this.name = name;
            this.x = x;
            this.y = y;
            this.color = color;
            this.radius = radius;
            glow = new RadialGradient(x, y, radius * 2.5f, new int[]{color & 0x66ffffff, 0},
                null, Shader.TileMode.CLAMP);
        }
    }

    private static final class Channel {
        final Path path = new Path();
        final PathMeasure measure;

        Channel(Entity start, Entity end) {
            path.moveTo(start.x, start.y);
            float bend = 36;
            path.cubicTo(start.x + bend, (start.y + end.y) / 2, end.x - bend,
                (start.y + end.y) / 2, end.x, end.y);
            measure = new PathMeasure(path, false);
        }
    }
}
