package com.fabrica.masterstudio;

import android.app.*;
import android.os.*;
import android.content.*;
import android.graphics.*;
import android.media.*;
import android.speech.tts.*;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;

public class NodeActivity extends Activity {
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private volatile boolean running=false;
    private volatile boolean ready=false;
    private TextToSpeech tts;
    private EditText server, node, token, master, name, script;
    private Spinner role;
    private TextView status;
    private final ConcurrentHashMap<String,CompletableFuture<Boolean>> speech=new ConcurrentHashMap<>();
    private void log(String s){runOnUiThread(()->status.setText(s));}
    private EditText field(LinearLayout l,String hint,String value,boolean secret){
        EditText e=new EditText(this);e.setHint(hint);e.setText(value);
        if(secret)e.setInputType(129);
        l.addView(e);return e;
    }
    private void button(LinearLayout l,String title,Runnable r){
        Button b=new Button(this);b.setText(title);b.setOnClickListener(v->r.run());l.addView(b);
    }
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        LinearLayout l=new LinearLayout(this);l.setOrientation(1);l.setPadding(24,24,24,24);
        ScrollView scroll=new ScrollView(this);scroll.addView(l);setContentView(scroll);
        android.content.SharedPreferences p=getSharedPreferences("master_studio",0);
        server=field(l,"Servidor PC",p.getString("server_url",""),false);
        master=field(l,"Token Master (solo administración)","",true);
        name=field(l,"Nombre del dispositivo",Build.MODEL,false);
        role=new Spinner(this);role.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"audio","video","master"}));l.addView(role);
        node=field(l,"ID nodo",p.getString("node_id",""),false);
        token=field(l,"Token nodo",p.getString("node_token",""),true);
        script=field(l,"Texto de producción","",false);
        status=new TextView(this);l.addView(status);
        button(l,"Registrar dispositivo",()->admin("register"));
        button(l,"Ordenar audio a ID indicado",()->admin("audio"));
        button(l,"Ordenar vídeo a ID indicado",()->admin("video"));
        button(l,"Ver nodos",()->admin("list"));
        button(l,"Activar nodo",()->startNode());
        button(l,"Detener nodo",()->{running=false;log("Deteniendo");});
        tts=new TextToSpeech(this,s->{ready=s==TextToSpeech.SUCCESS;if(ready){tts.setLanguage(new Locale("es","ES"));}});
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
            public void onStart(String id){}
            public void onDone(String id){CompletableFuture<Boolean> f=speech.get(id);if(f!=null)f.complete(true);}
            public void onError(String id){CompletableFuture<Boolean> f=speech.get(id);if(f!=null)f.complete(false);}
        });
    }
    private String base(){return server.getText().toString().trim().replaceAll("/+$","");}
    private String request(String base,String path,String method,String key,byte[] body,File file)throws Exception{
        URL url=new URL(base+path);
        if(!url.getProtocol().equals("http")&&!url.getProtocol().equals("https"))throw new IOException("URL inválida");
        HttpURLConnection c=(HttpURLConnection)url.openConnection();
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(10000);c.setReadTimeout(60000);
        c.setRequestMethod(method);c.setRequestProperty("Authorization","Bearer "+key);
        try{
            if(body!=null||file!=null){
                c.setDoOutput(true);c.setRequestProperty("Content-Type",file==null?"application/json":"application/octet-stream");
                if(file!=null)c.setFixedLengthStreamingMode(file.length());
                try(OutputStream o=c.getOutputStream()){
                    if(body!=null)o.write(body);
                    else try(InputStream in=new FileInputStream(file)){byte[] buf=new byte[65536];int n;while((n=in.read(buf))!=-1)o.write(buf,0,n);}
                }
            }
            int code=c.getResponseCode();if(code==204)return "";
            if(code<200||code>=300)throw new IOException("HTTP "+code);
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1)out.write(buf,0,n);
                return out.toString("UTF-8");
            }
        }finally{c.disconnect();}
    }
    private void admin(String action){
        if(running){log("Detén el nodo para administrar");return;}
        String b=base(), k=master.getText().toString(), id=node.getText().toString(), txt=script.getText().toString(), nm=name.getText().toString(), rl=role.getSelectedItem().toString();
        worker.submit(()->{try{
            if(action.equals("register")){
                JSONObject j=new JSONObject().put("nombre",nm).put("rol",rl);
                JSONObject r=new JSONObject(request(b,"/api/mobile/nodes","POST",k,j.toString().getBytes("UTF-8"),null));
                runOnUiThread(()->{node.setText(r.optString("id"));token.setText(r.optString("token"));getSharedPreferences("master_studio",0).edit().putString("node_id",r.optString("id")).putString("node_token",r.optString("token")).apply();});
                log("Nodo registrado");
            }else if(action.equals("list"))log(request(b,"/api/mobile/nodes","GET",k,null,null));
            else{
                JSONObject j=new JSONObject().put("nodo",id).put("tipo",action).put("texto",txt);
                log(request(b,"/api/mobile/jobs","POST",k,j.toString().getBytes("UTF-8"),null));
            }
        }catch(Exception e){log(e.toString());}});
    }
    private void startNode(){
        if(running)return;
        String b=base(),id=node.getText().toString().trim(),key=token.getText().toString().trim();
        if(!id.matches("[a-f0-9]{32}")||key.isEmpty()){log("Registra el nodo primero");return;}
        running=true;
        worker.submit(()->{while(running){try{
            String path="/api/mobile/nodes/"+id;
            String response=request(b,path+"/next","GET",key,null,null);
            if(response.isEmpty()){log("Conectado: esperando órdenes");Thread.sleep(3000);continue;}
            JSONObject j=new JSONObject(response);
            String job=j.getString("id");if(!job.matches("[a-f0-9]{32}"))throw new IOException("ID inválido");
            boolean audio=j.getString("tipo").equals("audio");
            File out=new File(getCacheDir(),job+(audio?".wav":".mp4"));
            log("Produciendo "+job);
            if(audio)voice(j.getString("texto"),out);else video(j.getString("texto"),out);
            request(b,path+"/jobs/"+job,"PUT",key,null,out);out.delete();log("Entregado "+job);
        }catch(Exception e){log(e.toString());try{Thread.sleep(5000);}catch(InterruptedException ignored){break;}}}});
    }
    private void voice(String text,File out)throws Exception{
        if(!ready)throw new IOException("Motor TTS no disponible");
        String id=UUID.randomUUID().toString();CompletableFuture<Boolean> f=new CompletableFuture<>();speech.put(id,f);
        try{
            if(tts.synthesizeToFile(text,new Bundle(),out,id)!=TextToSpeech.SUCCESS||!f.get(120,TimeUnit.SECONDS))throw new IOException("Error TTS");
        }finally{speech.remove(id);}
    }
    // Native H.264 animated title renderer, not generative character animation.
    private void video(String text,File out)throws Exception{
        int w=640,h=360,fps=24;
        MediaFormat format=MediaFormat.createVideoFormat("video/avc",w,h);
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        format.setInteger(MediaFormat.KEY_BIT_RATE,1500000);
        format.setInteger(MediaFormat.KEY_FRAME_RATE,fps);
        format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);
        MediaCodec codec=MediaCodec.createEncoderByType("video/avc");
        MediaMuxer mux=null;android.view.Surface surface=null;boolean started=false;
        try{
            codec.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);
            surface=codec.createInputSurface();codec.start();
            mux=new MediaMuxer(out.getAbsolutePath(),MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();int track=-1;
            Paint p=new Paint(3);p.setTextAlign(Paint.Align.CENTER);p.setTextSize(28);p.setColor(Color.WHITE);
            long start=System.nanoTime();boolean eos=false;int frame=0;long deadline=SystemClock.elapsedRealtime()+30000;
            while(!eos&&SystemClock.elapsedRealtime()<deadline){
                if(frame<120){
                    Canvas c=surface.lockCanvas(null);
                    try{c.drawColor(Color.rgb(12,20,36));p.setColor(Color.rgb(50,130,220));c.drawCircle(320,180,60+20*(float)Math.sin(frame/12.0),p);p.setColor(Color.WHITE);String s=text.length()>38?text.substring(0,38):text;c.drawText(s,320,290,p);}finally{surface.unlockCanvasAndPost(c);}
                    frame++;if(frame==120)codec.signalEndOfInputStream();
                    long wait=start+frame*1000000000L/fps-System.nanoTime();if(wait>0)Thread.sleep(wait/1000000L);
                }
                while(true){
                    int i=codec.dequeueOutputBuffer(info,10000);
                    if(i==MediaCodec.INFO_TRY_AGAIN_LATER)break;
                    if(i==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){track=mux.addTrack(codec.getOutputFormat());mux.start();started=true;continue;}
                    if(i>=0){java.nio.ByteBuffer buf=codec.getOutputBuffer(i);
                        if(info.size>0&&(info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0&&started){buf.position(info.offset);buf.limit(info.offset+info.size);mux.writeSampleData(track,buf,info);}
                        eos=(info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0;codec.releaseOutputBuffer(i,false);if(eos)break;
                    }
                }
            }
            if(!eos||!started)throw new IOException("Codificador no completó vídeo");
        }finally{if(surface!=null)surface.release();try{codec.stop();}catch(Exception ignored){}codec.release();if(mux!=null){try{if(started)mux.stop();}finally{mux.release();}}}
    }
    @Override protected void onDestroy(){running=false;worker.shutdownNow();if(tts!=null)tts.shutdown();super.onDestroy();}
}
