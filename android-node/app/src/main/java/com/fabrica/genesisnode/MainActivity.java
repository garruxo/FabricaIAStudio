package com.fabrica.genesisnode;
import android.app.Activity;
import android.app.ActivityManager;
import android.os.Bundle;
import android.os.Build;
import android.os.StatFs;
import android.graphics.Color;
import android.widget.*;
import android.view.View;
public class MainActivity extends Activity {
    private android.speech.tts.TextToSpeech tts;
    private android.speech.tts.Voice offlineVoice;
    private boolean busy;
    private AutoLink autoLink;

    @Override protected void onStart() { super.onStart(); autoLink.start(); }
    @Override protected void onStop() { autoLink.stop(); super.onStop(); }
    private java.io.File pendingAudio;
    private void audioResult(java.io.File f,boolean success,String message){
        handler.post(()->{if(pendingAudio!=f)return;pendingAudio=null;if(!success||f.length()<=44){f.delete();finishJob(success?"Audio vacío":message);}else finishJob("Guardado: "+f.getName());});
    }
    private final java.util.concurrent.ExecutorService executor=java.util.concurrent.Executors.newSingleThreadExecutor();
    private TextView status;
    private java.io.File output;
    private android.os.Handler handler=new android.os.Handler(android.os.Looper.getMainLooper());
    private void finishJob(String message){if(!isDestroyed()){busy=false;status.setText(message);}}
    private void render(boolean video,String title){
        if(busy)return;
        if(title.trim().isEmpty()){status.setText("Introduce un texto o título.");return;}
        if(!output.isDirectory()){status.setText("Almacenamiento no disponible");return;}busy=true;status.setText("Generando...");
        executor.execute(()->{
            java.io.File f=new java.io.File(output,java.util.UUID.randomUUID()+(video?".mp4":".png"));
            try{
                if(video)LocalMedia.video(f,title);else LocalMedia.image(f,title);
                runOnUiThread(()->finishJob("Guardado: "+f.getName()));
            }catch(Exception e){f.delete();runOnUiThread(()->finishJob("Motor no disponible: "+e.getMessage()));}
        });
    }
    private void speak(String title){
        if(busy)return;
        if(title.trim().isEmpty()){status.setText("Introduce un texto o título.");return;}
        if(!output.isDirectory()){status.setText("Almacenamiento no disponible");return;}
        if(offlineVoice==null){status.setText("Instala una voz española sin conexión en ajustes de Android.");return;}
        busy=true;
        java.io.File f=new java.io.File(output,java.util.UUID.randomUUID()+".wav");
        String id=f.getName();
        pendingAudio=f;
        tts.setOnUtteranceProgressListener(new android.speech.tts.UtteranceProgressListener(){
            public void onStart(String u){}
            public void onStop(String u,boolean interrupted){if(id.equals(u))audioResult(f,false,"Síntesis cancelada");}
            public void onDone(String u){if(id.equals(u))audioResult(f,true,"");}
            public void onError(String u){if(id.equals(u))audioResult(f,false,"Error de síntesis");}
        });
        if(tts.synthesizeToFile(title,new Bundle(),f,id)!=android.speech.tts.TextToSpeech.SUCCESS){pendingAudio=null;f.delete();finishJob("Error de síntesis");}
        else {status.setText("Generando voz...");handler.postDelayed(()->{if(pendingAudio==f){pendingAudio=null;tts.stop();f.delete();finishJob("Tiempo de síntesis agotado");}},60000);}
    }
    @Override protected void onDestroy(){autoLink.close();executor.shutdownNow();if(tts!=null){tts.stop();tts.shutdown();}if(pendingAudio!=null){pendingAudio.delete();pendingAudio=null;}handler.removeCallbacksAndMessages(null);super.onDestroy();}

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(32,48,32,48);
        panel.setBackgroundColor(Color.rgb(10,17,32));
        panel.setOnApplyWindowInsetsListener((v,i)-> {
            v.setPadding(32,48+i.getSystemWindowInsetTop(),32,48+i.getSystemWindowInsetBottom());
            return i;
        });
        scroll.addView(panel);
        setContentView(scroll);
        add(panel,"GENESIS NODE",30,0xff81d8ff);
        add(panel,"COLABORADOR · Motores locales",16,0xffb4a1ff);
        TextView linkStatus = new TextView(this);
        linkStatus.setText("Sin vincular");
        linkStatus.setTextColor(0xffe6c27a);
        panel.addView(linkStatus);
        Button connect = new Button(this);
        connect.setText("Conectar");
        panel.addView(connect);
        autoLink = new AutoLink(this, connect, linkStatus);
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        ((ActivityManager)getSystemService(ACTIVITY_SERVICE)).getMemoryInfo(memory);
        StatFs disk = new StatFs(getFilesDir().getAbsolutePath());
        add(panel,"RECURSOS DEL DISPOSITIVO",18,0xff81d8ff);
        add(panel,Build.MODEL+"\nAndroid "+Build.VERSION.RELEASE+"\nCPU: "+Runtime.getRuntime().availableProcessors()+" hilos disponibles\nRAM: "+memory.totalMem/1048576+" MiB\nRAM disponible: "+memory.availMem/1048576+" MiB\nDisco libre: "+disk.getAvailableBytes()/1073741824+" GiB",16,0xffe1efff);
        output=new java.io.File(getFilesDir(),"media");
        output.mkdirs();
        add(panel,"MOTORES LOCALES",20,0xff81d8ff);
        EditText input=new EditText(this);input.setHint("Texto o título");input.setSingleLine(true);input.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(80)});panel.addView(input);
        status=new TextView(this);panel.addView(status);
        Button audio=new Button(this);audio.setText("SOUND · Voz WAV");panel.addView(audio);
        Button image=new Button(this);image.setText("VISION · Imagen PNG");panel.addView(image);
        Button video=new Button(this);video.setText("CINEMA · Vídeo MP4 (3 s)");panel.addView(video);
        audio.setOnClickListener(v->speak(input.getText().toString()));
        image.setOnClickListener(v->render(false,input.getText().toString()));
        video.setOnClickListener(v->render(true,input.getText().toString()));
        tts=new android.speech.tts.TextToSpeech(this,result->handler.post(()->{
            if(isDestroyed()||result!=android.speech.tts.TextToSpeech.SUCCESS)return;
            java.util.Set<android.speech.tts.Voice> voices=tts.getVoices();
            if(voices!=null)for(android.speech.tts.Voice voice:voices){
                if(!voice.isNetworkConnectionRequired()&&voice.getLocale().getLanguage().equals("es")&&(voice.getFeatures()==null||!voice.getFeatures().contains("notInstalled"))){
                    if(tts.setVoice(voice)==android.speech.tts.TextToSpeech.SUCCESS){offlineVoice=voice;break;}
                }
            }
        }));
        add(panel,"Archivos privados de la aplicación.",15,0xffa5bdd6);
    }
    private void add(LinearLayout panel,String value,int size,int color){
        TextView text=new TextView(this);text.setText(value);text.setTextSize(size);text.setTextColor(color);text.setPadding(0,12,0,12);panel.addView(text);
    }
}
