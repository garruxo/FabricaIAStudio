package com.fabrica.masterstudio;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.test.InstrumentationTestCase;

import org.json.JSONArray;
import org.json.JSONObject;

public class NeuralMapTest extends InstrumentationTestCase {
    public void testCanvasFollowsRealFractionsAndStopsAtCompletion() throws Exception {
        JSONObject outward = new JSONObject().put("id", "first").put("origin", "genesis-central")
            .put("destination", "genesis-factory").put("kind", "image").put("bytes", 100).put("total", 400);
        JSONObject inward = new JSONObject().put("id", "second").put("origin", "genesis-factory")
            .put("destination", "genesis-central").put("kind", "audio").put("bytes", 100).put("total", 400);
        JSONObject further = new JSONObject(outward.toString()).put("bytes", 300);
        getInstrumentation().runOnMainSync(() -> {
            NeuralMap map = new NeuralMap(getInstrumentation().getTargetContext());
            map.layout(0, 0, 480, 460);
            map.setConnected(true);
            JSONArray known = new JSONArray().put(outward).put(inward);
            map.transfers(new JSONArray(), known);
            Bitmap idle = frame(map);
            assertTrue(idle.sameAs(frame(map)));
            assertEquals(-1f, NeuralMap.progress(25, 0), 0f);
            assertEquals(.25f, NeuralMap.progress(100, 400), 0f);

            map.transfers(known, null);
            Bitmap simultaneous = frame(map);
            int image = verticalPosition(simultaneous, NeuralMap.color("image"));
            int audio = verticalPosition(simultaneous, NeuralMap.color("audio"));
            assertTrue("Central to factory starts near central", image > 235 && image < 300);
            assertTrue("Factory to central starts near factory", audio > 300 && audio < 365);
            assertTrue(simultaneous.sameAs(frame(map)));

            map.transfers(new JSONArray().put(further), null);
            assertTrue(verticalPosition(frame(map), NeuralMap.color("image")) > image);

            map.transfers(new JSONArray(), known);
            assertTrue(idle.sameAs(frame(map)));
            assertTrue(frame(map).sameAs(frame(map)));

            map.transfers(known, null);
            map.setConnected(false);
            assertEquals(-1, verticalPosition(frame(map), NeuralMap.color("image")));
        });
    }

    private Bitmap frame(NeuralMap map) {
        Bitmap bitmap = Bitmap.createBitmap(480, 460, Bitmap.Config.ARGB_8888);
        map.draw(new Canvas(bitmap));
        return bitmap;
    }

    private int verticalPosition(Bitmap bitmap, int color) {
        for (int y = 0; y < bitmap.getHeight(); y++) {
            for (int x = 0; x < bitmap.getWidth(); x++) {
                if (bitmap.getPixel(x, y) == color) return y;
            }
        }
        return -1;
    }
}
