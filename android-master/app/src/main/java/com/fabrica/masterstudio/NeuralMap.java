package com.fabrica.masterstudio;
import android.content.Context;
import android.graphics.*;
import android.view.View;
import org.json.*;
public final class NeuralMap extends View {
 private final Paint p=new Paint(3);
 private JSONArray nodes=new JSONArray(); private boolean stale=true;
 public NeuralMap(Context c){super(c);setContentDescription("Mapa lógico de nodos de la fábrica");}
 public void setData(JSONArray a){nodes=a==null?new JSONArray():a;stale=false;invalidate();}
 public void setStale(){stale=true;invalidate();}
 private void label(Canvas c,String s,float x,float y,float size,int color){p.setShader(null);p.setColor(color);p.setStyle(Paint.Style.FILL);p.setTextAlign(Paint.Align.CENTER);p.setTextSize(size);c.drawText(s,x,y,p);}
 private void orb(Canvas c,float x,float y,float r,int color){p.setShader(new RadialGradient(x,y,r*3,new int[]{color,0x00000000},null,Shader.TileMode.CLAMP));c.drawCircle(x,y,r*3,p);p.setShader(null);p.setColor(color);c.drawCircle(x,y,r,p);p.setColor(0xffe6faff);c.drawCircle(x,y,r*.35f,p);}
 @Override protected void onDraw(Canvas c){super.onDraw(c);float w=getWidth(),h=getHeight(),u=Math.min(w,h)/320f;if(u<=0)return;
 p.setShader(new LinearGradient(0,0,w,h,0xff05091c,0xff09283d,Shader.TileMode.CLAMP));c.drawRoundRect(0,0,w,h,18*u,18*u,p);p.setShader(null);
 p.setColor(0x1936b9ff);p.setStrokeWidth(u);for(int i=0;i<12;i++){float y=h*.42f+i*h*.055f;c.drawLine(0,y,w,y,p);}for(int i=-8;i<=8;i++)c.drawLine(w/2+i*w*.045f,h*.38f,w/2+i*w*.15f,h,p);
 float cx=w/2,cy=h*.49f;int count=Math.min(nodes.length(),10);float phase=(android.os.SystemClock.uptimeMillis()%2400)/2400f;
 for(int i=0;i<count;i++){JSONObject n=nodes.optJSONObject(i);if(n==null)continue;double a=-Math.PI/2+2*Math.PI*i/Math.max(count,1);float x=cx+(float)Math.cos(a)*w*.34f,y=cy+(float)Math.sin(a)*h*.31f;String state=n.optString("status","unknown");boolean active=!stale&&("online".equalsIgnoreCase(state)||"busy".equalsIgnoreCase(state));int color=active?("busy".equalsIgnoreCase(state)?0xffffcc66:0xff39e6cf):0xff65788b;
 Path path=new Path();path.moveTo(cx,cy);path.cubicTo(cx,y,x,cy,x,y);p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1.5f*u);p.setColor(color);c.drawPath(path,p);p.setStyle(Paint.Style.FILL);
 if(active){PathMeasure pm=new PathMeasure(path,false);float[] pos=new float[2];pm.getPosTan(pm.getLength()*phase,pos,null);orb(c,pos[0],pos[1],2*u,color);}
 orb(c,x,y,6*u,color);String name=n.optString("name","Nodo");if(name.length()>15)name=name.substring(0,14)+"…";label(c,name,x,y+19*u,10*u,0xffd9efff);}
 orb(c,cx,cy,12*u,stale?0xff65788b:0xff42baff);label(c,"CENTRALITA",cx,cy+29*u,12*u,0xffe4faff);
 label(c,stale?"SIN DATOS ACTUALES":nodes.length()+" NODOS REGISTRADOS",w/2,19*u,10*u,0xff9ec8de);
 if(count==0)label(c,"Esperando nodos registrados",w/2,h*.85f,12*u,0xff9ec8de);
 if(nodes.length()>10)label(c,"10 visibles · consulta la lista completa",w/2,h-12*u,10*u,0xff9ec8de);
 if(!stale&&count>0&&isShown())postInvalidateDelayed(40);
 }
}
