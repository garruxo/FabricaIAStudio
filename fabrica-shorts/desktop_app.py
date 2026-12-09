#!/usr/bin/env python3
"""MASTER STUDIO AI — escritorio independiente. El servidor es opcional."""
import os, sqlite3, subprocess, threading, webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox
import tkinter as tk

APP_DIR=Path(__file__).resolve().parent
DATA_DIR=Path.home()/".local"/"share"/"master-studio-ai"
DATA_DIR.mkdir(parents=True,exist_ok=True)
DB_PATH=DATA_DIR/"studio.db"
GENESIS_COMPOSE=["docker","compose","-p","genesis2","-f","docker-compose.yml","-f","docker-compose.https.yml"]
GENESIS_ENV={**os.environ,"API_BIND":"127.0.0.1","API_PORT":"18080","GENESIS_HTTPS_PORT":"10443"}
BG="#101820"; PANEL="#182631"; PANEL2="#203441"; TEXT="#edf4f5"; MUTED="#9db0b8"; ACCENT="#39c6a0"; ORANGE="#e9b86b"
DEPARTMENTS=[("Guion y storyboard","Ideas, investigación, estructura y escenas.","✎"),("Estudio de cine","Planificación audiovisual y producción.","▣"),("Estudio de imagen","Concept art, diseños y recursos visuales.","◈"),("Audio y voces","Locución, sonido y diseño de audio.","♫"),("Montaje y render","Edición, subtítulos y exportación.","▶"),("Marketing y publicación","Títulos, campañas y distribución.","◎"),("Laboratorio I + D","Pruebas, automatización y nuevos flujos.","✦")]

class Studio:
 def __init__(self,root):
  self.root=root; root.title("MASTER STUDIO AI"); root.geometry("1180x760"); root.minsize(900,620); root.configure(bg=BG)
  self.server_state=tk.StringVar(value="Preparando servidor…"); self.status=tk.StringVar(value="Iniciando los servicios de la fábrica.")
  self.compose_lock=threading.Lock(); self.closing=False
  self.db_init(); self.style(); self.layout()
  root.protocol("WM_DELETE_WINDOW",self.on_close)
  self.refresh_server_status()
  root.after(700,self.start_server)
 def db_init(self):
  with sqlite3.connect(DB_PATH) as db:
   db.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,department TEXT,title TEXT,instructions TEXT,status TEXT DEFAULT 'LOCAL',created_at TEXT)")
   db.execute("CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,created_at TEXT)")
 def style(self):
  s=ttk.Style()
  try:s.theme_use("clam")
  except tk.TclError:pass
  s.configure("Treeview",background=PANEL,foreground=TEXT,fieldbackground=PANEL,rowheight=30)
  s.configure("Treeview.Heading",background=PANEL2,foreground=TEXT)
 def layout(self):
  top=tk.Frame(self.root,bg="#0c141b",height=76);top.pack(fill="x");top.pack_propagate(False)
  tk.Label(top,text="M",font=("DejaVu Sans",23,"bold"),bg=ACCENT,fg="#08221b",width=3).pack(side="left",padx=(22,13),pady=14)
  brand=tk.Frame(top,bg="#0c141b");brand.pack(side="left",pady=13)
  tk.Label(brand,text="MASTER STUDIO AI",font=("DejaVu Sans",16,"bold"),bg="#0c141b",fg=TEXT).pack(anchor="w")
  tk.Label(brand,text="CREATIVE PRODUCTION WORKSPACE",font=("DejaVu Sans",8),bg="#0c141b",fg=MUTED).pack(anchor="w")
  tk.Button(top,text="CENTRO DE CONTROL  ↗",command=self.open_control,bg=PANEL2,fg=TEXT,relief="flat",padx=16,pady=10).pack(side="right",padx=22,pady=18)
  body=tk.Frame(self.root,bg=BG);body.pack(fill="both",expand=True,padx=22,pady=18)
  side=tk.Frame(body,bg="#0c141b",width=205);side.pack(side="left",fill="y");side.pack_propagate(False)
  tk.Label(side,text="ESPACIO DE TRABAJO",bg="#0c141b",fg=MUTED,font=("DejaVu Sans",8,"bold")).pack(anchor="w",padx=16,pady=(20,12))
  for label,cmd in [("▦  Resumen",self.show_home),("＋  Nueva tarea",self.new_task),("▤  Proyectos",self.projects),("☷  Tareas guardadas",self.tasks),("⌘  Centro de control",self.open_control)]:
   tk.Button(side,text=label,command=cmd,anchor="w",bg="#0c141b",fg=TEXT,activebackground=PANEL2,relief="flat",padx=16,pady=12).pack(fill="x",padx=7)
  tk.Frame(side,bg="#263943",height=1).pack(fill="x",padx=14,pady=18)
  tk.Label(side,text="ESTADO DEL SISTEMA",bg="#0c141b",fg=MUTED,font=("DejaVu Sans",8,"bold")).pack(anchor="w",padx=16)
  tk.Label(side,textvariable=self.server_state,bg="#0c141b",fg=ORANGE,wraplength=170,justify="left",font=("DejaVu Sans",9)).pack(anchor="w",padx=16,pady=10)
  tk.Label(side,text="El servidor y los nodos son opcionales. Puedes abrir el estudio sin conexión.",bg="#0c141b",fg=MUTED,wraplength=170,justify="left",font=("DejaVu Sans",8)).pack(anchor="w",padx=16,pady=8)
  content_shell=tk.Frame(body,bg=BG);content_shell.pack(side="left",fill="both",expand=True,padx=(22,0))
  self.content_canvas=tk.Canvas(content_shell,bg=BG,highlightthickness=0,borderwidth=0)
  content_scroll=ttk.Scrollbar(content_shell,orient="vertical",command=self.content_canvas.yview)
  self.content_canvas.configure(yscrollcommand=content_scroll.set)
  content_scroll.pack(side="right",fill="y")
  self.content_canvas.pack(side="left",fill="both",expand=True)
  self.content=tk.Frame(self.content_canvas,bg=BG)
  self.content_window=self.content_canvas.create_window((0,0),window=self.content,anchor="nw")
  self.content.bind("<Configure>",lambda _event:self.content_canvas.configure(scrollregion=self.content_canvas.bbox("all")))
  self.content_canvas.bind("<Configure>",lambda event:self.content_canvas.itemconfigure(self.content_window,width=event.width))
  self.content_canvas.bind_all("<MouseWheel>",self._scroll_content)
  self.content_canvas.bind_all("<Button-4>",self._scroll_content)
  self.content_canvas.bind_all("<Button-5>",self._scroll_content)
  self.show_home()
  foot=tk.Frame(self.root,bg="#0c141b",height=30);foot.pack(fill="x",side="bottom")
  tk.Label(foot,textvariable=self.status,bg="#0c141b",fg=MUTED,font=("DejaVu Sans",8),anchor="w").pack(fill="x",padx=22,pady=7)
 def _scroll_content(self,event):
  if getattr(event,"num",None)==4:self.content_canvas.yview_scroll(-3,"units")
  elif getattr(event,"num",None)==5:self.content_canvas.yview_scroll(3,"units")
  elif getattr(event,"delta",0):self.content_canvas.yview_scroll(int(-event.delta/120),"units")
 def clear(self):
  for w in self.content.winfo_children():w.destroy()
  self.content_canvas.yview_moveto(0)
 def heading(self,kicker,title,desc):
  tk.Label(self.content,text=kicker.upper(),bg=BG,fg=ACCENT,font=("DejaVu Sans",8,"bold")).pack(anchor="w",pady=(5,5))
  tk.Label(self.content,text=title,bg=BG,fg=TEXT,font=("DejaVu Sans",23,"bold")).pack(anchor="w")
  tk.Label(self.content,text=desc,bg=BG,fg=MUTED,font=("DejaVu Sans",10),wraplength=850,justify="left").pack(anchor="w",pady=(5,18))
 def show_home(self):
  self.clear();self.heading("Tu estudio creativo","La fábrica empieza aquí","Organiza proyectos y prepara trabajos desde esta aplicación. No necesitas iniciar Docker ni el servidor para abrir el estudio.")
  cards=tk.Frame(self.content,bg=BG);cards.pack(fill="x")
  for name,value,detail in [("APLICACIÓN","EN LÍNEA","Escritorio independiente"),("SERVIDOR","BAJO DEMANDA","Se activa desde Centro de control"),("OLLAMA","OPCIONAL","Se instala en los nodos que lo necesiten")]:
   c=tk.Frame(cards,bg=PANEL,padx=16,pady=14);c.pack(side="left",fill="x",expand=True,padx=(0,10))
   tk.Label(c,text=name,bg=PANEL,fg=MUTED,font=("DejaVu Sans",8,"bold")).pack(anchor="w")
   tk.Label(c,text=value,bg=PANEL,fg=ACCENT,font=("DejaVu Sans",14,"bold")).pack(anchor="w",pady=5)
   tk.Label(c,text=detail,bg=PANEL,fg=MUTED,font=("DejaVu Sans",8)).pack(anchor="w")
  tk.Label(self.content,text="DEPARTAMENTOS DE PRODUCCIÓN",bg=BG,fg=TEXT,font=("DejaVu Sans",12,"bold")).pack(anchor="w",pady=(24,12))
  grid=tk.Frame(self.content,bg=BG);grid.pack(fill="x")
  for i,(name,desc,ico) in enumerate(DEPARTMENTS):
   r,c=divmod(i,2); card=tk.Frame(grid,bg=PANEL,padx=15,pady=12);card.grid(row=r,column=c,sticky="nsew",padx=(0,10),pady=(0,10))
   tk.Label(card,text=ico,bg=PANEL,fg=ACCENT,font=("DejaVu Sans",18,"bold")).pack(anchor="w")
   tk.Label(card,text=name,bg=PANEL,fg=TEXT,font=("DejaVu Sans",11,"bold")).pack(anchor="w",pady=(3,2))
   tk.Label(card,text=desc,bg=PANEL,fg=MUTED,font=("DejaVu Sans",8),wraplength=320,justify="left").pack(anchor="w")
   tk.Button(card,text="Preparar tarea  →",command=lambda n=name:self.new_task(n),bg=PANEL2,fg=TEXT,relief="flat",padx=10,pady=6).pack(anchor="w",pady=(9,0))
  grid.columnconfigure(0,weight=1);grid.columnconfigure(1,weight=1)
  tk.Button(self.content,text="＋  Crear proyecto",command=self.projects,bg=ACCENT,fg="#08221b",relief="flat",font=("DejaVu Sans",10,"bold"),padx=14,pady=9).pack(anchor="w",pady=8)
 def new_task(self,department=None):
  self.clear();self.heading("Producción","Preparar una tarea","Las tareas se guardan en este PC. Para distribuirlas a nodos tendrás que activar el servidor desde Centro de control.")
  form=tk.Frame(self.content,bg=PANEL,padx=20,pady=18);form.pack(fill="x")
  tk.Label(form,text="Departamento",bg=PANEL,fg=MUTED).pack(anchor="w");names=[x[0] for x in DEPARTMENTS]
  dep=ttk.Combobox(form,values=names,state="readonly");dep.pack(fill="x",pady=(5,13));dep.set(department or names[0])
  tk.Label(form,text="Nombre de la tarea",bg=PANEL,fg=MUTED).pack(anchor="w")
  title=tk.Entry(form,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat");title.pack(fill="x",ipady=9,pady=(5,13))
  tk.Label(form,text="Instrucciones",bg=PANEL,fg=MUTED).pack(anchor="w")
  instructions=tk.Text(form,height=7,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat",wrap="word");instructions.pack(fill="x",pady=(5,13))
  def save():
   t=title.get().strip(); body=instructions.get("1.0","end").strip()
   if len(t)<2 or len(body)<3:messagebox.showwarning("Faltan datos","Escribe un nombre y unas instrucciones.");return
   with sqlite3.connect(DB_PATH) as db:db.execute("INSERT INTO tasks(department,title,instructions,created_at) VALUES(?,?,?,?)",(dep.get(),t,body,datetime.now().isoformat(timespec="seconds")))
   self.status.set("Tarea guardada en el espacio local.");messagebox.showinfo("Tarea guardada","La tarea está guardada localmente. Todavía no se ha enviado a ningún nodo.");self.show_home()
  tk.Button(form,text="Guardar tarea en este PC",command=save,bg=ACCENT,fg="#08221b",relief="flat",padx=14,pady=9).pack(anchor="w")
 def tasks(self):
  self.clear();self.heading("Producción local","Tareas guardadas","Estas tareas están almacenadas en este PC. Para distribuirlas, activa el servidor y utiliza la centralita web.")
  tree=ttk.Treeview(self.content,columns=("department","title","status","date"),show="headings")
  for col,label,width in [("department","Departamento",180),("title","Tarea",330),("status","Estado",100),("date","Creada",160)]:
   tree.heading(col,text=label);tree.column(col,width=width,anchor="w")
  tree.pack(fill="both",expand=True)
  with sqlite3.connect(DB_PATH) as db: rows=db.execute("SELECT department,title,status,created_at FROM tasks ORDER BY id DESC").fetchall()
  for row in rows:tree.insert("","end",values=row)
  if not rows:tk.Label(self.content,text="Aún no has guardado tareas.",bg=BG,fg=MUTED).pack(anchor="w",pady=12)
 def projects(self):
  self.clear();self.heading("Organización","Proyectos","Crea y conserva proyectos en el almacenamiento local de MASTER STUDIO AI.")
  bar=tk.Frame(self.content,bg=PANEL,padx=14,pady=14);bar.pack(fill="x")
  name=tk.Entry(bar,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat");name.pack(side="left",fill="x",expand=True,ipady=9,padx=(0,10))
  name.insert(0,"Nombre del nuevo proyecto")
  def add():
   n=name.get().strip()
   if not n or n=="Nombre del nuevo proyecto":return
   with sqlite3.connect(DB_PATH) as db:db.execute("INSERT INTO projects(name,created_at) VALUES(?,?)",(n,datetime.now().isoformat(timespec="seconds")))
   name.delete(0,"end");self.refresh_projects()
  tk.Button(bar,text="＋ Crear",command=add,bg=ACCENT,fg="#08221b",relief="flat",padx=15).pack(side="right")
  self.project_list=tk.Frame(self.content,bg=BG);self.project_list.pack(fill="both",expand=True,pady=14);self.refresh_projects()
 def refresh_projects(self):
  for w in self.project_list.winfo_children():w.destroy()
  with sqlite3.connect(DB_PATH) as db:rows=db.execute("SELECT name,created_at FROM projects ORDER BY id DESC").fetchall()
  if not rows:tk.Label(self.project_list,text="Todavía no hay proyectos.",bg=BG,fg=MUTED).pack(anchor="w")
  for n,d in rows:tk.Label(self.project_list,text=f"▣  {n}     ·     {d[:10]}",bg=PANEL,fg=TEXT,anchor="w",padx=14,pady=12).pack(fill="x",pady=3)
 def open_control(self):
  self.clear();self.heading("Servicios opcionales","Centro de control","La aplicación principal ya está funcionando. Desde aquí puedes arrancar o detener el servidor distribuido cuando quieras.")
  box=tk.Frame(self.content,bg=PANEL,padx=20,pady=18);box.pack(fill="x")
  tk.Label(box,text="SERVIDOR DE LA FÁBRICA",bg=PANEL,fg=TEXT,font=("DejaVu Sans",13,"bold")).pack(anchor="w")
  tk.Label(box,textvariable=self.server_state,bg=PANEL,fg=ORANGE,font=("DejaVu Sans",10)).pack(anchor="w",pady=8)
  row=tk.Frame(box,bg=PANEL);row.pack(anchor="w",pady=8)
  tk.Button(row,text="▶  Iniciar servidor",command=self.start_server,bg=ACCENT,fg="#08221b",relief="flat",padx=14,pady=9).pack(side="left",padx=(0,8))
  tk.Button(row,text="■  Detener servidor",command=self.stop_server,bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(side="left",padx=(0,8))
  tk.Button(row,text="↻  Comprobar estado",command=self.refresh_server_status,bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(side="left")
  tk.Button(box,text="Abrir fábrica web / panel principal  ↗",command=lambda:webbrowser.open("http://127.0.0.1:18080/"),bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Button(box,text="Abrir mapa de nodos  ↗",command=lambda:webbrowser.open("http://127.0.0.1:18080/network"),bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Button(box,text="Gestionar dispositivos y crear tokens  ↗",command=lambda:webbrowser.open("http://127.0.0.1:18080/#device-management"),bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Button(box,text="Copiar token maestro de administración",command=self.copy_master_token,bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Label(self.content,text="Dependencias",bg=BG,fg=TEXT,font=("DejaVu Sans",12,"bold")).pack(anchor="w",pady=(24,8))
  for line in ["Docker y Docker Compose: solo para el modo servidor distribuido.","Ollama: opcional; se instala en los nodos que ejecuten modelos locales.","Sin servidor: puedes abrir el estudio, crear proyectos y guardar tareas localmente.","Android y los nodos LAN necesitan el servidor activo para comunicarse."]:
   tk.Label(self.content,text="•  "+line,bg=BG,fg=MUTED,anchor="w",wraplength=820,justify="left").pack(fill="x",pady=4)
 def copy_master_token(self):
  try:
   result=subprocess.run(
    GENESIS_COMPOSE+["exec","-T","maestro","sh","-lc",
     'if [ -f /app/salida/.master_admin_token ]; then cat /app/salida/.master_admin_token; else printf "%s" "$MASTER_API_TOKEN"; fi'],
    cwd=APP_DIR,env=GENESIS_ENV,text=True,capture_output=True,timeout=15
   )
   secret=result.stdout.strip()
   if result.returncode!=0 or not secret:
    raise RuntimeError(result.stderr.strip() or "No se encontró el token. Comprueba que el servidor esté iniciado.")
   self.root.clipboard_clear();self.root.clipboard_append(secret);self.root.update()
   messagebox.showinfo("Token maestro copiado","El token de administración se ha copiado. Pégalo en el acceso del panel web del PC.")
  except Exception as exc:
   messagebox.showerror("No se pudo copiar el token",str(exc))
 def _compose(self,action):
  if not (APP_DIR/"docker-compose.yml").exists():
   self.root.after(0,lambda:messagebox.showerror("No encontrado","No se encuentra docker-compose.yml en "+str(APP_DIR)));return
  try:
   with self.compose_lock:
    cmd=GENESIS_COMPOSE+(["up","-d","--build","redis","maestro","portal_https","autolink_discovery"] if action=="up" else ["stop","autolink_discovery","portal_https","maestro","redis"])
    p=subprocess.run(cmd,cwd=APP_DIR,env=GENESIS_ENV,text=True,capture_output=True,timeout=900)
   ok=p.returncode==0;msg=(p.stdout or p.stderr)[-1800:]
   if not self.closing:self.root.after(0,lambda:self._server_result(ok,msg,action))
  except Exception as e:
   if not self.closing:self.root.after(0,lambda:messagebox.showerror("Error",str(e)))
 def start_server(self):
  from shutil import which
  if not which("docker"):messagebox.showerror("Docker no instalado","El escritorio funciona sin Docker. Instálalo solo si quieres activar el servidor.");return
  self.server_state.set("Iniciando servidor…");threading.Thread(target=self._compose,args=("up",),daemon=True).start()
 def stop_server(self):
  from shutil import which
  if not which("docker"):return
  self.server_state.set("Deteniendo servidor…");threading.Thread(target=self._compose,args=("down",),daemon=True).start()
 def on_close(self):
  if self.closing:return
  self.closing=True
  self.server_state.set("Cerrando servicios de MASTER STUDIO AI…")
  self.status.set("Deteniendo los contenedores antes de cerrar.")
  def shutdown():
   from shutil import which
   try:
    if which("docker") and (APP_DIR/"docker-compose.yml").exists():
     with self.compose_lock:
      subprocess.run(GENESIS_COMPOSE+["stop","autolink_discovery","portal_https","maestro","redis"],cwd=APP_DIR,env=GENESIS_ENV,text=True,capture_output=True,timeout=180)
   except Exception:
    pass
   try:self.root.after(0,self.root.destroy)
   except tk.TclError:pass
  threading.Thread(target=shutdown,daemon=True).start()
 def _server_result(self,ok,msg,action):
  self.server_state.set("Servidor iniciado" if ok and action=="up" else ("Servidor detenido" if ok else "No se pudo completar la operación"))
  self.status.set(" ".join(msg.split())[-220:] if msg else self.server_state.get())
  if not ok:messagebox.showerror("Docker Compose",msg or "Operación fallida.")
  elif action=="up":messagebox.showinfo("Servidor activo","La centralita está arrancada. El panel de red puede abrirse desde Centro de control.")
  self.refresh_server_status()
 def refresh_server_status(self):
  def check():
   try:
    import urllib.request;urllib.request.urlopen("http://127.0.0.1:18080/health",timeout=1).read();state="Servidor conectado · API disponible"
   except Exception:state="Servidor apagado · modo independiente"
   self.root.after(0,lambda:self.server_state.set(state))
  threading.Thread(target=check,daemon=True).start()

if __name__=="__main__":
 root=tk.Tk();Studio(root);root.mainloop()
