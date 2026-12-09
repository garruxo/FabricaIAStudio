package com.fabrica.media;
import android.graphics.*;
import android.media.*;
import java.io.*;
import java.nio.ByteBuffer;

public final class LocalMedia {
    static void draw(Canvas c,String title,int frame) {
        int w=c.getWidth(),h=c.getHeight();
        c.drawColor(Color.rgb(10,17,32));
        Paint p=new Paint(3);
        p.setColor(0xff81d8ff);
        c.drawCircle(w/2f,h/3f,Math.min(w,h)*(0.12f+0.025f*(float)Math.sin(frame/12.0)),p);
        p.setTextAlign(Paint.Align.CENTER);
        p.setTextSize(w/15f);
        float measured=p.measureText(title);
        if(measured>w*0.9f)p.setTextSize(p.getTextSize()*w*0.9f/measured);
        c.drawText(title,w/2f,h/2f,p);
        p.setColor(0xffb4a1ff);
        p.setTextSize(w/25f);
        c.drawText("GÉNESIS",w/2f,h*0.65f,p);
    }
    public static void image(File file,String title) throws IOException {
        Bitmap b=Bitmap.createBitmap(720,1280,Bitmap.Config.ARGB_8888);
        try(FileOutputStream out=new FileOutputStream(file)){
            draw(new Canvas(b),title,0);
            if(!b.compress(Bitmap.CompressFormat.PNG,100,out)) throw new IOException("PNG failed");
        } finally {b.recycle();}
    }
    private LocalMedia() {}

    private static MediaFormat videoFormat() {
        // Flexible YUV input avoids relying on software Canvas support on encoder surfaces.
        MediaFormat f=MediaFormat.createVideoFormat("video/avc",480,640);
        f.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
        f.setInteger(MediaFormat.KEY_BIT_RATE,1000000);
        f.setInteger(MediaFormat.KEY_FRAME_RATE,15);
        f.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);
        return f;
    }

    public static boolean videoAvailable() {
        try {
            return new MediaCodecList(MediaCodecList.REGULAR_CODECS).findEncoderForFormat(videoFormat()) != null;
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    public static void video(File file, String title) throws Exception {
        video(file, title, () -> false);
    }

    public static void video(File file, String title, java.util.function.BooleanSupplier shouldStop) throws Exception {
        MediaFormat f = videoFormat();
        String encoder=new MediaCodecList(MediaCodecList.REGULAR_CODECS).findEncoderForFormat(f);
        if(encoder==null)throw new IOException("No compatible H.264 encoder");
        MediaCodec codec=MediaCodec.createByCodecName(encoder);
        MediaMuxer mux=null; Bitmap bitmap=null; boolean started=false,muxStarted=false;
        try {
            codec.configure(f,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);
            codec.start();started=true;
            mux=new MediaMuxer(file.getAbsolutePath(),MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            bitmap=Bitmap.createBitmap(480,640,Bitmap.Config.ARGB_8888);
            int[] pixels=new int[480*640]; int frame=0,track=-1; boolean eos=false,done=false;
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            long deadline=android.os.SystemClock.elapsedRealtime()+60000;
            while(!done){
                if(android.os.SystemClock.elapsedRealtime()>deadline || Thread.currentThread().isInterrupted()
                        || shouldStop.getAsBoolean()) throw new IOException("Render detenido por temperatura, cancelación o tiempo de espera.");
                if(!eos){
                    int index=codec.dequeueInputBuffer(10000);
                    if(index>=0){
                        if(frame==45){codec.queueInputBuffer(index,0,0,frame*1000000L/15,MediaCodec.BUFFER_FLAG_END_OF_STREAM);eos=true;}
                        else {
                            draw(new Canvas(bitmap),title,frame);
                            bitmap.getPixels(pixels,0,480,0,0,480,640);
                            Image img=codec.getInputImage(index);
                            if(img==null) throw new IOException("YUV input unavailable");
                            Image.Plane[] planes=img.getPlanes();
                            ByteBuffer[] buffers={planes[0].getBuffer(),planes[1].getBuffer(),planes[2].getBuffer()};
                            for(int y=0;y<640;y++)for(int x=0;x<480;x++){
                                int rgb=pixels[y*480+x],r=(rgb>>16)&255,g=(rgb>>8)&255,b=rgb&255;
                                put(buffers[0],planes[0],x,y,((66*r+129*g+25*b+128)>>8)+16);
                                if((x%2==0)&&(y%2==0)){
                                    put(buffers[1],planes[1],x/2,y/2,((-38*r-74*g+112*b+128)>>8)+128);
                                    put(buffers[2],planes[2],x/2,y/2,((112*r-94*g-18*b+128)>>8)+128);
                                }
                            }
                            codec.queueInputBuffer(index,0,480*640*3/2,frame*1000000L/15,0);frame++;
                        }
                    }
                }
                int index=codec.dequeueOutputBuffer(info,10000);
                if(index==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){track=mux.addTrack(codec.getOutputFormat());mux.start();muxStarted=true;}
                else if(index>=0){
                    ByteBuffer out=codec.getOutputBuffer(index);
                    if(info.size>0&&(info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0){
                        if(!muxStarted||out==null)throw new IOException("Encoder output unavailable");
                        out.position(info.offset);out.limit(info.offset+info.size);mux.writeSampleData(track,out,info);
                    }
                    done=(info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0;
                    codec.releaseOutputBuffer(index,false);
                }
            }
            if(!muxStarted)throw new IOException("No video track");
            mux.stop();muxStarted=false;
        } finally {
            if(bitmap!=null)bitmap.recycle();
            try {try {if(started)codec.stop();} finally {codec.release();}}
            finally {if(mux!=null){try{if(muxStarted)mux.stop();}finally{mux.release();}}}
        }
    }
    private static void put(ByteBuffer buffer,Image.Plane p,int x,int y,int v){
        buffer.put(y*p.getRowStride()+x*p.getPixelStride(),(byte)Math.max(0,Math.min(255,v)));
    }
}
