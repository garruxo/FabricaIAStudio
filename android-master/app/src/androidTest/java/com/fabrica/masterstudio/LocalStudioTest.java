package com.fabrica.masterstudio;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.test.InstrumentationTestCase;

import com.fabrica.media.LocalMedia;

import java.io.File;

public final class LocalStudioTest extends InstrumentationTestCase {
    public void testMasterCanRenderAProjectCard() throws Exception {
        File result = File.createTempFile("master-render-", ".png", getInstrumentation().getTargetContext().getCacheDir());
        try {
            LocalMedia.image(result, "Proyecto Génesis");
            Bitmap image = BitmapFactory.decodeFile(result.getPath());
            assertNotNull(image);
            try {
                assertEquals(720, image.getWidth());
                assertEquals(1280, image.getHeight());
                assertEquals(0xff81d8ff, image.getPixel(360, 426));
            } finally { image.recycle(); }
        } finally { result.delete(); }
    }
}
