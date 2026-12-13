package com.fabrica.genesisnode;

import android.graphics.BitmapFactory;
import android.test.InstrumentationTestCase;

import java.io.File;

public class AgentEngineTest extends InstrumentationTestCase {
    public void testNodeRequiresOptInAndExecutesRealImageOrder() throws Exception {
        NodeEngines engines = new NodeEngines(getInstrumentation().getTargetContext());
        assertEquals(0, engines.capabilities(false).length());
        assertTrue(engines.reserve());
        assertFalse(engines.reserve());
        File result = null;
        try {
            result = engines.execute("node_image", "Orden de integración");
            assertTrue(result.length() > 0);
            BitmapFactory.Options info = new BitmapFactory.Options();
            info.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(result.getAbsolutePath(), info);
            assertEquals(720, info.outWidth);
            assertEquals(1280, info.outHeight);
        } finally {
            if (result != null) result.delete();
            engines.release();
        }
    }
}
