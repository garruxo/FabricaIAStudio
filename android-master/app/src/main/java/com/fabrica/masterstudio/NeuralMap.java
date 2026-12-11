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
import android.view.MotionEvent;
import android.view.ViewConfiguration;
import android.content.SharedPreferences;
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
    private final SharedPreferences layout;
    private final int touchSlop;
    private String touchedNode;
    private int pointer = MotionEvent.INVALID_POINTER_ID;
    private float downX, downY, startX, startY;
    private boolean moved;
    private boolean stale = true;
    private String selected = "";

    interface Listener {
        void selected(String id, JSONObject transfer);
    }

    public NeuralMap(Context context) {
        super(context);
        setContentDescription("Mapa de GÉNESIS. Toca un nodo para verlo o arrástralo para moverlo.");
        layout = context.getSharedPreferences("genesis_neural_layout", Context.MODE_PRIVATE);
        touchSlop = ViewConfiguration.get(context).getScaledTouchSlop();
        setClickable(true);
        setData(null);
    }

    void setListener(Listener listener) { this.listener = listener; }

    public void setData(JSONArray nodes) {
        Map<String, Entity> previous = new HashMap<>(entities);
        entities.clear();
        entities.put(CENTRAL, new Entity("GENESIS CENTRAL", 240, 218, CYAN, 32));
        entities.put(FACTORY, new Entity("FÁBRICA IA", 240, 383, VIOLET, 23));
        int count = nodes == null ? 0 : nodes.length();
        for (int i = 0; i < count; i++) {
            JSONObject node = nodes.optJSONObject(i);
            if (node == null) continue;
            String id = node.optString("id");
            if (id.isEmpty() || CENTRAL.equals(id) || FACTORY.equals(id) || "production-client".equals(id)) continue;
            int ring = i / 12;
            double angle = -Math.PI / 2 + i % 12 * 2 * Math.PI / Math.min(12, count - ring * 12);
            float x = 240 + (float) Math.cos(angle) * Math.max(50, 165 - ring * 24);
            float y = 206 + (float) Math.sin(angle) * Math.max(46, 140 - ring * 22);
            Entity old = previous.get(id);
            if (old != null) {
                x = old.x;
                y = old.y;
            } else {
                x = layout.getFloat(id + ":x", x);
                y = layout.getFloat(id + ":y", y);
            }
            String status = node.optString("status");
            int tint;
            if ("error".equals(status)) tint = 0xffff777f;
            else if (!"online".equals(status)) tint = 0xff8094ad;
            else if (node.optInt("active_tasks") > 0) tint = VIOLET;
            else tint = 0xff5cf8c9;
            Entity entity = new Entity(node.optString("name", "Nodo"), x, y, tint, 12);
            entity.role = node.optString("role");
            entities.put(id, entity);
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
        if (external) entities.put("production-client", new Entity("CLIENTE WEB", 394, 402, 0xff93adff, 12));
        else entities.remove("production-client");
        channels.clear();
        // Hilos estructurales: siempre visibles, incluso sin transferencias.
        Entity center = entities.get(CENTRAL), factory = entities.get(FACTORY);
        channels.put(CENTRAL + ":" + FACTORY, new Channel(center, factory));
        for (Map.Entry<String, Entity> node : entities.entrySet()) {
            if (!CENTRAL.equals(node.getKey()) && !FACTORY.equals(node.getKey()))
                channels.put(node.getKey() + ":" + CENTRAL, new Channel(node.getValue(), center));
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
        return path != null && progress >= 0 && path.measure.getPosTan(path.measure.getLength() * progress, position, null);
    }

    private float drawingScale() { return Math.max(.01f, Math.min(getWidth() / WIDTH, getHeight() / HEIGHT)); }
    private float offsetX() { return (getWidth() - WIDTH * drawingScale()) / 2; }
    private float offsetY() { return (getHeight() - HEIGHT * drawingScale()) / 2; }

    private String hitNode(float x, float y) {
        String id = null;
        double nearest = Double.POSITIVE_INFINITY;
        for (Map.Entry<String, Entity> entry : entities.entrySet()) {
            Entity node = entry.getValue();
            double distance = Math.hypot(x - node.x, y - node.y);
            if (distance < node.radius + 12 && distance < nearest) {
                nearest = distance;
                id = entry.getKey();
            }
        }
        return id;
    }

    private boolean draggable(String id) {
        return id != null && !CENTRAL.equals(id) && !FACTORY.equals(id) && !"production-client".equals(id);
    }

    private void selectAt(float x, float y) {
        if (listener == null) return;
        String id = hitNode(x, y);
        if (id != null) {
            selected = id;
            invalidate();
            listener.selected(id, null);
            return;
        }
        for (JSONObject transfer : active.values()) {
            if (position(transfer) && Math.hypot(x - position[0], y - position[1]) < 15) {
                listener.selected("", transfer);
                return;
            }
        }
    }

    private void endTouch(boolean save) {
        Entity node = entities.get(touchedNode);
        if (moved && node != null && draggable(touchedNode)) {
            if (save) {
                layout.edit().putFloat(touchedNode + ":x", node.x)
                    .putFloat(touchedNode + ":y", node.y).apply();
            } else {
                node.moveTo(startX, startY);
                rebuildChannels();
                invalidate();
            }
        }
        touchedNode = null;
        pointer = MotionEvent.INVALID_POINTER_ID;
        if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        float factor = drawingScale();
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                pointer = event.getPointerId(0);
                downX = event.getX();
                downY = event.getY();
                moved = false;
                touchedNode = hitNode((downX - offsetX()) / factor, (downY - offsetY()) / factor);
                Entity node = entities.get(touchedNode);
                if (node != null) {
                    startX = node.x;
                    startY = node.y;
                }
                if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(true);
                return true;
            case MotionEvent.ACTION_MOVE:
                int index = event.findPointerIndex(pointer);
                if (index >= 0) {
                    float dx = event.getX(index) - downX;
                    float dy = event.getY(index) - downY;
                    moved |= Math.hypot(dx, dy) > touchSlop;
                    Entity dragged = entities.get(touchedNode);
                    if (moved && draggable(touchedNode) && dragged != null) {
                        dragged.moveTo(Math.max(28, Math.min(WIDTH - 28, startX + dx / factor)),
                            Math.max(42, Math.min(HEIGHT - 43, startY + dy / factor)));
                        rebuildChannels();
                        invalidate();
                    }
                }
                return true;
            case MotionEvent.ACTION_POINTER_DOWN:
                endTouch(false);
                if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(true);
                return true;
            case MotionEvent.ACTION_CANCEL:
                endTouch(false);
                return true;
            case MotionEvent.ACTION_UP:
                if (pointer != MotionEvent.INVALID_POINTER_ID) {
                    boolean tap = !moved && Math.hypot(event.getX() - downX, event.getY() - downY) <= touchSlop
                        && event.getEventTime() - event.getDownTime() < ViewConfiguration.getLongPressTimeout();
                    endTouch(true);
                    if (tap) {
                        selectAt((event.getX() - offsetX()) / factor, (event.getY() - offsetY()) / factor);
                        performClick();
                    }
                } else if (getParent() != null) getParent().requestDisallowInterceptTouchEvent(false);
                return true;
            default:
                return true;
        }
    }

    @Override protected void onDetachedFromWindow() {
        if (pointer != MotionEvent.INVALID_POINTER_ID) endTouch(false);
        super.onDetachedFromWindow();
    }

    @Override public boolean performClick() { return super.performClick(); }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        canvas.drawColor(0xff080e20);
        canvas.save();
        canvas.translate(offsetX(), offsetY());
        float factor = drawingScale();
        canvas.scale(factor, factor);
        ink.setShader(background);
        canvas.drawRoundRect(0, 0, WIDTH, HEIGHT, 20, 20, ink);
        ink.setShader(null);
        ink.setColor(0x244fb8ef);
        ink.setStrokeWidth(1);
        for (int i = 0; i < 10; i++) canvas.drawLine(18, 245 + i * 19, 462, 245 + i * 19, ink);
        for (int i = -7; i <= 7; i++) canvas.drawLine(240 + i * 12, 208, 240 + i * 39, 460, ink);
        ink.setStyle(Paint.Style.STROKE);
        for (Channel path : channels.values()) {
            ink.setStrokeWidth(7);
            ink.setColor(0x172bdaff);
            canvas.drawPath(path.path, ink);
            ink.setStrokeWidth(1.4f);
            ink.setColor(0x9466c8ed);
            canvas.drawPath(path.path, ink);

        }
        ink.setStyle(Paint.Style.FILL);
        for (Map.Entry<String, Entity> entry : entities.entrySet()) drawEntity(canvas, entry.getKey(), entry.getValue());
        boolean animate = !stale && !active.isEmpty() && isAttachedToWindow() && isShown()
            && getWindowVisibility() == VISIBLE && android.animation.ValueAnimator.areAnimatorsEnabled();
        for (JSONObject transfer : active.values()) {
            if (!stale && position(transfer)) {
                int tint = color(transfer.optString("kind"));
                if (animate) {
                    float wave = (float) Math.sin(android.os.SystemClock.uptimeMillis() / 180.0);
                    ink.setColor(tint & 0x55ffffff);
                    canvas.drawCircle(position[0], position[1], 10 + wave * 2, ink);
                }
                ink.setColor(tint);
                canvas.drawCircle(position[0], position[1], 6, ink);
                ink.setColor(Color.WHITE);
                canvas.drawCircle(position[0], position[1], 2.4f, ink);
            }
        }
        label(canvas, stale ? "SYNAPSE SIN SEÑAL" : active.isEmpty() ? "SIN TRANSFERENCIAS ACTIVAS" : active.size() + " TRANSFERENCIAS ACTIVAS",
            240, 26, 12, SILVER);
        canvas.restore();
        if (animate) postInvalidateDelayed(45);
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
            ink.setColor(node.color);
            canvas.drawRoundRect(x - 7, y - 6, x + 7, y + 6, 2, 2, ink);
            ink.setColor(0xff10243d);
            canvas.drawRect(x - 4, y - 3, x + 1, y + 3, ink);
            canvas.drawCircle(x + 4, y, 1.4f, ink);
        } else {
            canvas.drawCircle(x, y, r * .52f, ink);
            ink.setColor(0xffedffff);
            canvas.drawCircle(x, y, r * .16f, ink);
        }
        String label = node.name.length() > 19 ? node.name.substring(0, 18) + "…" : node.name;
        label(canvas, label, x, y + r * 1.35f + 13, r > 20 ? 13 : 10, SILVER);
        if (!node.role.isEmpty()) label(canvas, node.role.toUpperCase(java.util.Locale.ROOT), x, y + 41, 8, node.color);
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
        float x, y;
        final float radius;
        String role = "";
        final int color;
        Shader glow;

        Entity(String name, float x, float y, int color, float radius) {
            this.name = name;
            this.color = color;
            this.radius = radius;
            moveTo(x, y);
        }

        void moveTo(float x, float y) {
            this.x = x;
            this.y = y;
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
