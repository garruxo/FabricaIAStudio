package com.fabrica.genesisnode;
import android.test.InstrumentationTestCase;
import android.graphics.*;
import android.media.*;
import android.speech.tts.*;
import android.os.Bundle;
import java.io.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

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
        CountDownLatch init=new CountDownLatch(1),done=new CountDownLatch(1);
        AtomicInteger result=new AtomicInteger(-1);
        TextToSpeech tts=new TextToSpeech(getInstrumentation().getTargetContext(),s->{result.set(s);init.countDown();});
        try {
            assertTrue("TTS initialization timeout",init.await(30,TimeUnit.SECONDS));
            if(result.get()!=TextToSpeech.SUCCESS||tts.getVoices()==null){
                android.util.Log.w("GENESIS_TEST","SOUND_NOT_TESTED: TTS unavailable");return;
            }
            Voice selected=null;
            for(Voice v:tts.getVoices()){
                if(!v.isNetworkConnectionRequired()&&v.getLocale().getLanguage().equals("es")&&(v.getFeatures()==null||!v.getFeatures().contains("notInstalled"))){selected=v;break;}
            }
            if(selected==null){android.util.Log.w("GENESIS_TEST","SOUND_NOT_TESTED: no offline Spanish voice");return;}
            assertEquals(TextToSpeech.SUCCESS,tts.setVoice(selected));
            result.set(-1);
            tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                public void onStart(String id){}
                public void onDone(String id){result.set(0);done.countDown();}
                public void onError(String id){result.set(-1);done.countDown();}
            });
            assertEquals(TextToSpeech.SUCCESS,tts.synthesizeToFile("Prueba de sonido Genesis",new Bundle(),f,"test"));
            assertTrue("TTS synthesis timeout",done.await(60,TimeUnit.SECONDS));
            assertEquals(0,result.get());assertTrue(f.length()>44);
            try(RandomAccessFile in=new RandomAccessFile(f,"r")){
                assertEquals(0x52494646,in.readInt());in.seek(8);assertEquals(0x57415645,in.readInt());
            }
            android.util.Log.i("GENESIS_TEST","SOUND_VERIFIED");
        } finally {tts.stop();tts.shutdown();f.delete();}
    }
}
