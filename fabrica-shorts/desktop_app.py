#!/usr/bin/env python3
"""MASTER STUDIO AI — escritorio independiente. El servidor es opcional."""
import sqlite3, webbrowser
from concurrent.futures import ThreadPoolExecutor
from desktop_runtime import DesktopRuntime, request_keys
from desktop_neural import NeuralView
from desktop_clipboard import editor, install
from desktop_orders import Orders
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog
import tkinter as tk

DATA_DIR=Path.home()/".local"/"share"/"master-studio-ai"
DB_PATH=DATA_DIR/"studio.db"
BG="#101820"; PANEL="#182631"; PANEL2="#203441"; TEXT="#edf4f5"; MUTED="#9db0b8"; ACCENT="#39c6a0"; ORANGE="#e9b86b"
DEPARTMENTS=[("Guion y storyboard","Ideas, investigación, estructura y escenas.","✎"),("Estudio de cine","Planificación audiovisual y producción.","▣"),("Estudio de imagen","Concept art, diseños y recursos visuales.","◈"),("Audio y voces","Locución, sonido y diseño de audio.","♫"),("Montaje y render","Edición, subtítulos y exportación.","▶"),("Marketing y publicación","Títulos, campañas y distribución.","◎"),("Laboratorio I + D","Pruebas, automatización y nuevos flujos.","✦")]

class Studio:
 def __init__(self,root):
  self.root=root; root.title("MASTER STUDIO AI"); root.geometry("1180x760"); root.minsize(900,620); root.configure(bg=BG)
  self.server_state=tk.StringVar(value="Preparando servidor…"); self.status=tk.StringVar(value="Iniciando los servicios de la fábrica.")
  DATA_DIR.mkdir(parents=True,exist_ok=True)
  self.runtime=DesktopRuntime(DATA_DIR)
  self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="genesis")
  self.closing=False; self.polling=False; self.transition=False
  self.network={}; self.requests={}; self.states={}; self.fresh=False
  self.view=None; self.seen=set()
  self.pending_label=tk.StringVar(value="Solicitudes pendientes · —")
  self.db_init(); self.style(); install(root); self.layout()
  root.protocol("WM_DELETE_WINDOW",self.on_close)
  root.after(100,self.start_server)
  root.after(5000,self.monitor)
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
  for label,cmd in [("▦  Resumen",self.show_home),("＋  Nueva tarea",self.new_task),("Órdenes MASTER",self.show_orders),("▤  Proyectos",self.projects),("☷  Tareas guardadas",self.tasks),("◉  Red neuronal",self.show_neural),("⌘  Centro de control",self.open_control)]:
   tk.Button(side,text=label,command=cmd,anchor="w",bg="#0c141b",fg=TEXT,activebackground=PANEL2,relief="flat",padx=16,pady=12).pack(fill="x",padx=7)
  ttk.Button(side,textvariable=self.pending_label,command=self.show_neural).pack(fill="x",padx=7,pady=5)
  tk.Frame(side,bg="#263943",height=1).pack(fill="x",padx=14,pady=18)
  tk.Label(side,text="ESTADO DEL SISTEMA",bg="#0c141b",fg=MUTED,font=("DejaVu Sans",8,"bold")).pack(anchor="w",padx=16)
  tk.Label(side,textvariable=self.server_state,bg="#0c141b",fg=ORANGE,wraplength=170,justify="left",font=("DejaVu Sans",9)).pack(anchor="w",padx=16,pady=10)
  tk.Label(side,text="GÉNESIS se inicia al abrir el estudio. Los nodos se conectan cuando están disponibles.",bg="#0c141b",fg=MUTED,wraplength=170,justify="left",font=("DejaVu Sans",8)).pack(anchor="w",padx=16,pady=8)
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
  if isinstance(event.widget,tk.Text):return
  if getattr(event,"num",None)==4:self.content_canvas.yview_scroll(-3,"units")
  elif getattr(event,"num",None)==5:self.content_canvas.yview_scroll(3,"units")
  elif getattr(event,"delta",0):self.content_canvas.yview_scroll(int(-event.delta/120),"units")
 def clear(self):
  self.view=None
  for w in self.content.winfo_children():w.destroy()
  self.content_canvas.yview_moveto(0)
 def heading(self,kicker,title,desc):
  tk.Label(self.content,text=kicker.upper(),bg=BG,fg=ACCENT,font=("DejaVu Sans",8,"bold")).pack(anchor="w",pady=(5,5))
  tk.Label(self.content,text=title,bg=BG,fg=TEXT,font=("DejaVu Sans",23,"bold")).pack(anchor="w")
  tk.Label(self.content,text=desc,bg=BG,fg=MUTED,font=("DejaVu Sans",10),wraplength=850,justify="left").pack(anchor="w",pady=(5,18))
 def show_home(self):
  self.clear();self.heading("Tu estudio creativo","La fábrica empieza aquí","Organiza proyectos y prepara trabajos desde esta aplicación. Puedes seguir trabajando localmente si la centralita no está disponible.")
  cards=tk.Frame(self.content,bg=BG);cards.pack(fill="x")
  for name,value,detail in [("APLICACIÓN","EN LÍNEA","Escritorio independiente"),("SERVIDOR","AUTOMÁTICO","Arranque automático"),("OLLAMA","OPCIONAL","Se instala en los nodos que lo necesiten")]:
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
 def show_orders(self):
  self.clear()
  self.heading("Producción", "CENTRO DE PRODUCCIÓN — ÓRDENES MASTER", "Prepara órdenes y referencias compartidas con GÉNESIS MASTER.")
  Orders(self).pack(fill="both",expand=True)
 def new_task(self,department=None):
  self.clear();self.heading("Producción","Preparar una tarea","Las tareas se guardan en este PC. Para distribuirlas a nodos tendrás que activar el servidor desde Centro de control.")
  form=tk.Frame(self.content,bg=PANEL,padx=20,pady=18);form.pack(fill="x")
  tk.Label(form,text="Departamento",bg=PANEL,fg=MUTED).pack(anchor="w");names=[x[0] for x in DEPARTMENTS]
  dep=ttk.Combobox(form,values=names,state="readonly");dep.pack(fill="x",pady=(5,13));dep.set(department or names[0])
  tk.Label(form,text="Nombre de la tarea",bg=PANEL,fg=MUTED).pack(anchor="w")
  title=tk.Entry(form,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat");title.pack(fill="x",ipady=9,pady=(5,13))
  tk.Label(form,text="Instrucciones",bg=PANEL,fg=MUTED).pack(anchor="w")
  editor_frame,instructions=editor(form,height=7,bg=PANEL2,fg=TEXT,insertbackground=TEXT,relief="flat");editor_frame.pack(fill="x",pady=(5,13))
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
  tk.Button(box,text="ABRIR MAPA DE NODOS",command=self.show_neural,bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Button(box,text="Gestionar dispositivos y crear tokens  ↗",command=lambda:webbrowser.open("http://127.0.0.1:18080/#device-management"),bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Button(box,text="Copiar token maestro de administración",command=self.copy_master_token,bg=PANEL2,fg=TEXT,relief="flat",padx=14,pady=9).pack(anchor="w",pady=(8,0))
  tk.Label(self.content,text="Dependencias",bg=BG,fg=TEXT,font=("DejaVu Sans",12,"bold")).pack(anchor="w",pady=(24,8))
  for line in ["Docker y Docker Compose: solo para el modo servidor distribuido.","Ollama: opcional; se instala en los nodos que ejecuten modelos locales.","Sin servidor: puedes abrir el estudio, crear proyectos y guardar tareas localmente.","Android y los nodos LAN necesitan el servidor activo para comunicarse."]:
   tk.Label(self.content,text="•  "+line,bg=BG,fg=MUTED,anchor="w",wraplength=820,justify="left").pack(fill="x",pady=4)
 def show_neural(self):
  self.clear()
  self.heading("Dispositivos","RED NEURONAL GÉNESIS","Arrastra para desplazar, usa la rueda para ampliar y selecciona un nodo.")
  self.view=NeuralView(self.content,self.review_request)
  self.view.pack(fill="both",expand=True)
  self.view.update_view(self.network,self.states,self.requests,self.fresh)
  self.refresh_server_status()

 def submit(self,work,done,failed=None):
  future=self.executor.submit(work)
  def check():
   if not future.done():
    self.root.after(70,check)
    return
   try: result=future.result()
   except Exception as error:
    if failed:failed(str(error))
    else:self.status.set(str(error))
   else:done(result)
  self.root.after(70,check)

 def copy_master_token(self):
  def copied(token):
   self.root.clipboard_clear()
   self.root.clipboard_append(token)
   self.status.set("Token copiado al portapapeles.")
  self.submit(self.runtime.read_token,copied)

 def monitor(self):
  self.refresh_server_status()
  if not self.closing:self.root.after(5000,self.monitor)

 def poll(self):
  try: states=self.runtime.services()
  except RuntimeError as error: states={"Docker":str(error)}
  network=requests=None
  errors=[]
  for path in ("/api/network","/api/desktop/requests"):
   try:
    data=self.runtime.api(path)
    if path=="/api/network": network=data
    else: requests=request_keys(data)
   except RuntimeError as error:errors.append(str(error))
  return states,network,requests,errors

 def refresh_server_status(self):
  if self.polling or self.closing or self.transition:return
  self.polling=True
  self.submit(self.poll,self.receive_poll,self.poll_failed)

 def poll_failed(self,error):
  self.polling=False
  self.fresh=False
  self.status.set(error)
  if self.view:self.view.update_view(self.network,self.states,self.requests,False)

 def receive_poll(self,result):
  self.polling=False
  if self.closing:return
  states,network,requests,errors=result
  self.states=states
  self.fresh=network is not None and requests is not None
  if network is not None:self.network=network
  if requests is not None:
   newly_seen=requests.keys()-self.seen
   self.seen=set(requests)
   self.requests=requests
   self.pending_label.set(f"Solicitudes pendientes · {len(requests)}")
   if newly_seen:
    names=", ".join(requests[key].get("name",key[1]) for key in requests if key in newly_seen)
    self.status.set("Nuevas solicitudes: "+names)
  else:self.pending_label.set("Solicitudes pendientes · sin actualizar")
  if errors:self.status.set(errors[0])
  self.server_state.set("\n".join(f"{key}: {value}" for key,value in states.items()))
  if self.view:self.view.update_view(self.network,self.states,self.requests,self.fresh)

 def review_request(self,key):
  if not self.fresh or self.transition or key not in self.requests:return
  role,device,challenge=key
  row=self.requests[key]
  name=row.get("name",device)
  if challenge:
   choice=messagebox.askyesnocancel("Revisar solicitud",
    f"{name} · {role.upper()}\n\nSí: aprobar · No: rechazar · Cancelar: volver",parent=self.root)
   if choice is None:return
   reject=not choice
  else:
   if not messagebox.askyesno("Revisar solicitud",f"¿Revisar la autorización de {name}?",parent=self.root):return
   reject=False
  body={"challenge":challenge}
  if reject:
   if not messagebox.askyesno("Rechazar",f"¿Rechazar la solicitud de {name}?",parent=self.root):return
  else:
   code=simpledialog.askstring("Código de vinculación","Escribe las ocho cifras que muestra el dispositivo.",
                               parent=self.root,show="•")
   if code is None:return
   if len(code)!=8 or not code.isascii() or not code.isdecimal():
    self.status.set("Introduce un código de ocho cifras.")
    return
   body["code"]=code
   if role=="master":
    body["grant_master"]=messagebox.askyesno("Conceder el rol MASTER",
     f"¿Conceder explícitamente control MASTER a {name}?",parent=self.root)
    if not body["grant_master"]:return
  def finished(_):
   self.transition=False
   self.status.set("Solicitud rechazada." if reject else "Autorización registrada.")
   self.refresh_server_status()
  def failed(error):
   self.transition=False
   self.status.set(error)
   self.refresh_server_status()
  self.transition=True
  self.submit(lambda:self.runtime.action(role,device,body,reject),finished,failed)

 def start_server(self):
  if self.transition or self.closing:return
  self.transition=True
  self.server_state.set("Iniciando GÉNESIS…")
  self.submit(self.runtime.start,self.started,self.operation_failed)

 def started(self,_):
  self.transition=False
  self.status.set("Comprobando los servicios de GÉNESIS.")
  self.refresh_server_status()

 def operation_failed(self,error):
  self.transition=False
  self.closing=False
  self.status.set(error)
  self.refresh_server_status()

 def stop_server(self):
  self.shutdown(False)

 def on_close(self):
  self.shutdown(True)

 def shutdown(self,close):
  if self.transition or self.closing:
   self.status.set("Espera a que termine la operación en curso.")
   return
  self.closing=close
  self.transition=True
  def checked(busy):
   if busy and not messagebox.askyesno("Producción activa o estado desconocido",
     "Detener los servicios de esta instancia puede interrumpir trabajos. ¿Confirmas la detención?",
     parent=self.root):
    self.transition=False
    self.closing=False
    if close and messagebox.askyesno("Cerrar el estudio","¿Cerrar y dejar GÉNESIS funcionando?",parent=self.root):
     self.finish_close()
    return
   self.server_state.set("Deteniendo servicios de esta instancia…")
   self.submit(self.runtime.stop,stopped,self.operation_failed)
  def stopped(_):
   self.transition=False
   if close:self.finish_close()
   else:self.refresh_server_status()
  self.submit(self.runtime.busy,checked,lambda _:checked(True))

 def finish_close(self):
  self.executor.shutdown(wait=False,cancel_futures=True)
  self.runtime.lock.close()
  self.root.destroy()

if __name__=="__main__":
 try:
  from tkinterdnd2 import TkinterDnD
 except ImportError:
  root=tk.Tk()
 else:
  root=TkinterDnD.Tk()
 try:Studio(root)
 except RuntimeError as error:
  messagebox.showerror("MASTER STUDIO AI",str(error),parent=root)
  root.destroy()
 else:root.mainloop()
