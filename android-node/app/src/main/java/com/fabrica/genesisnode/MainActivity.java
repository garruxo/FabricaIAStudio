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
        add(panel,"COLABORADOR · Diagnóstico local",16,0xffb4a1ff);
        add(panel,"Sin vincular",22,0xffe6c27a);
        add(panel,"Este instalador no concede acceso a la fábrica. La vinculación autenticada y los motores de producción todavía no están disponibles.",16,0xffe1efff);
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        ((ActivityManager)getSystemService(ACTIVITY_SERVICE)).getMemoryInfo(memory);
        StatFs disk = new StatFs(getFilesDir().getAbsolutePath());
        add(panel,"RECURSOS DEL DISPOSITIVO",18,0xff81d8ff);
        add(panel,Build.MODEL+"\nAndroid "+Build.VERSION.RELEASE+"\nCPU: "+Runtime.getRuntime().availableProcessors()+" hilos disponibles\nRAM: "+memory.totalMem/1048576+" MiB\nRAM disponible: "+memory.availMem/1048576+" MiB\nDisco libre: "+disk.getAvailableBytes()/1073741824+" GiB",16,0xffe1efff);
        add(panel,"No se ejecutan tareas ni se transmiten datos en segundo plano.",15,0xffa5bdd6);
    }
    private void add(LinearLayout panel,String value,int size,int color){
        TextView text=new TextView(this);text.setText(value);text.setTextSize(size);text.setTextColor(color);text.setPadding(0,12,0,12);panel.addView(text);
    }
}
