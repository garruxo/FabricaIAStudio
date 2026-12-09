package com.fabrica.genesisnode;

import com.fabrica.media.LocalMedia;
import android.test.InstrumentationTestCase;
import android.graphics.*;
import android.media.*;
import java.io.*;

public class MediaTest extends InstrumentationTestCase {
    private File temp(String suffix) throws IOException {
        return File.createTempFile("genesis-test-",suffix,getInstrumentation().getTargetContext().getCacheDir());
    }
    public void testVision() throws Exception {
        File f=temp(".png");
        try {
            LocalMedia.image(f,"Prueba GENESIS");
            Bitmap b=BitmapFactory.decodeFile(f.getAbsolutePath());
            assertNotNull(b);
            try {
                assertEquals(720,b.getWidth());assertEquals(1280,b.getHeight());
                assertEquals(0xff81d8ff,b.getPixel(360,426));
                assertEquals(0xff0a1120,b.getPixel(0,0));
            } finally {b.recycle();}
        } finally {f.delete();}
    }
    public void testCinema() throws Exception {
        File f=temp(".mp4");
        MediaExtractor e=new MediaExtractor();
        try {
            LocalMedia.video(f,"Prueba GENESIS");
            e.setDataSource(f.getAbsolutePath());
            assertEquals(1,e.getTrackCount());
            MediaFormat m=e.getTrackFormat(0);
            assertEquals("video/avc",m.getString(MediaFormat.KEY_MIME));
            assertEquals(480,m.getInteger(MediaFormat.KEY_WIDTH));
            assertEquals(640,m.getInteger(MediaFormat.KEY_HEIGHT));
            long duration=m.getLong(MediaFormat.KEY_DURATION);
            assertTrue("Duration: "+duration,duration>=2800000&&duration<=3200000);
            e.selectTrack(0);
            int count=0;while(e.getSampleTime()>=0){count++;if(!e.advance())break;}
            assertEquals(45,count);
            MediaMetadataRetriever retriever=new MediaMetadataRetriever();
            try {
                retriever.setDataSource(f.getAbsolutePath());
                Bitmap frame=retriever.getFrameAtTime(1000000,MediaMetadataRetriever.OPTION_CLOSEST);
                assertNotNull(frame);frame.recycle();
            } finally {retriever.release();}
        } finally {e.release();f.delete();}
    }
    public void testSoundWhenOfflineVoiceAvailable() throws Exception {
        File f=temp(".wav");
        android.content.Context context = getInstrumentation().getTargetContext();
        try {
            if (!com.fabrica.media.LocalVoice.available(context)) {
                android.util.Log.w("GENESIS_TEST", "SOUND_NOT_TESTED: no offline Spanish voice");
                return;
            }
            com.fabrica.media.LocalVoice.synthesize(context, "Prueba de sonido Génesis", f);
            assertTrue(f.length() > 44);
            try (RandomAccessFile in = new RandomAccessFile(f, "r")) {
                assertEquals(0x52494646, in.readInt());
                in.seek(8);
                assertEquals(0x57415645, in.readInt());
            }
            android.util.Log.i("GENESIS_TEST", "SOUND_VERIFIED");
        } finally { f.delete(); }
    }
}
