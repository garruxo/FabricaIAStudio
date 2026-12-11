"""Production orders inside the existing studio workspace."""
import base64
import hashlib
import json
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from desktop_clipboard import editor
from desktop_runtime import API
from desktop_media import FORMATS as MEDIA_FORMATS, prepare_reference
from desktop_voice import local_voice
from flashforge_profile import PROFILE
from desktop_peripherals import capture_reference, make_stand, print_pdf, printers, print_status

BASE = "/api/production/orders"
FORMATS = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".wav", ".mp3", ".m4a", ".txt"}
KINDS = {"Guion": "script", "Imagen": "image", "Vídeo": "video", "Audio · Locución": "audio",
         "Animación": "animation", "Personaje 3D": "character3d", "Producción audiovisual": "production"}


class Orders(ttk.Frame):
    def __init__(self, studio):
        super().__init__(studio.content, padding=12)
        self.studio = studio
        self.files = []
        self.order = None
        self.busy = False
        self.events = SimpleQueue()
        self.items = ttk.Treeview(self, columns=("size", "format"), height=4)
        self.saved = ttk.Combobox(self, state="readonly")
        self.saved.bind("<<ComboboxSelected>>", self.open_saved)
        self.status = tk.StringVar()
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Label(bar, text="Órdenes compartidas").pack(side="left")
        self.saved.pack(in_=bar, side="left", fill="x", expand=True, padx=8)
        ttk.Button(bar, text="Actualizar", command=self.refresh).pack(side="right")
        self.kind = ttk.Combobox(self, values=list(KINDS), state="readonly")
        self.kind.current(0)
        self.kind.pack(fill="x", pady=6)
        frame, self.instructions = editor(self, height=8)
        frame.pack(fill="x")
        tools = ttk.Frame(self)
        tools.pack(fill="x", pady=6)
        for label, action in (
            ("Pegar", lambda: self.instructions.event_generate("<<Paste>>")),
            ("Adjuntar archivos", self.pick), ("Quitar adjunto", self.remove),
            ("Abrir adjunto", self.preview), ("Nuevo borrador", self.new),
        ):
            ttk.Button(tools, text=label, command=action).pack(side="left")
        self.items.heading("#0", text="Archivo")
        self.items.heading("size", text="Tamaño")
        self.items.heading("format", text="Formato")
        self.items.column("size", width=90)
        self.items.column("format", width=70)
        self.items.pack(fill="x")
        self.thumbnail = ttk.Label(self)
        self.thumbnail.pack(anchor="w")
        self.items.bind("<<TreeviewSelect>>", self.preview_thumbnail)
        if hasattr(self.items, "drop_target_register"):
            self.items.drop_target_register("DND_Files")
            self.items.dnd_bind("<<Drop>>", lambda event: self.add(self.tk.splitlist(event.data)))
            ttk.Label(self, text="Suelta archivos en la lista de adjuntos.").pack(anchor="w")
        commands = ttk.Frame(self)
        commands.pack(fill="x", pady=6)
        for label, action in (
            ("Guardar borrador", lambda: self.run_order("")),
            ("Analizar referencias", lambda: self.run_order("/analyze")),
            ("Preparar producción", lambda: self.run_order("/plan")),
            ("Enviar orden", lambda: self.confirm("/send")),
            ("Consultar progreso", self.progress),
            ("Cancelar", lambda: self.confirm("/cancel")),
            ("Aprobar resultado", self.approve),
        ):
            ttk.Button(commands, text=label, command=action).pack(side="left")
        peripherals = ttk.Frame(self)
        peripherals.pack(fill="x")
        ttk.Button(peripherals, text="Preparar archivo multimedia", command=self.prepare_media).pack(side="left")
        ttk.Button(peripherals, text="Capturar referencia", command=self.capture).pack(side="left")
        ttk.Button(peripherals, text="Imprimir PDF", command=self.choose_print).pack(side="left")
        ttk.Button(peripherals, text="Consultar impresión", command=self.refresh_print).pack(side="left")
        ttk.Button(peripherals, text="Preparar soporte 3D", command=self.prepare_stand).pack(side="left")
        ttk.Button(peripherals, text="Hablar con GÉNESIS", command=self.speak).pack(side="left")
        self.print_job = None
        self.meter = ttk.Progressbar(self, mode="determinate")
        self.meter.pack(fill="x")
        ttk.Label(self, textvariable=self.status, wraplength=800).pack(anchor="w", pady=5)
        view, self.report = editor(self, height=9, state="disabled")
        view.pack(fill="both", expand=True)
        self.refresh()

    def api(self, path, body=None, timeout=30):
        runtime = self.studio.runtime
        headers = {"Authorization": "Bearer " + (runtime.token or runtime.read_token())}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        return self.json_request(Request(API + BASE + path, data=data, headers=headers), timeout)

    def json_request(self, request, timeout):
        try:
            with self.studio.runtime.opener.open(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as error:
            data = json.loads(error.read(65536))
            raise RuntimeError(data.get("detail", f"HTTP {error.code}")) from None

    def execute(self, work, done):
        if self.busy:
            return
        self.busy = True
        self.status.set("Consultando la centralita…")

        def finished(value):
            if self.winfo_exists():
                self.drain_events()
                self.busy = False
                done(value)

        self.after(40, self.drain_events)
        self.studio.submit(work, finished, self.failed)

    def drain_events(self):
        try:
            while True:
                callback, value = self.events.get_nowait()
                callback(value)
        except Empty:
            pass
        if self.busy:
            self.after(40, self.drain_events)

    def failed(self, error):
        if self.winfo_exists():
            self.busy = False
            self.status.set(error)

    def refresh(self):
        def show(result):
            self.choices = result["orders"]
            self.saved.configure(values=[f"{o['id'][:8]} · {o['state']} · {o['instruction'][:55]}"
                                         for o in self.choices])
            self.status.set(f"{len(self.choices)} órdenes recientes")
        self.execute(lambda: self.api(""), show)

    def open_saved(self, _event):
        if not self.busy:
            key = self.choices[self.saved.current()]["id"]
            self.execute(lambda: self.api("/" + key), self.load_saved)

    def load_saved(self, order):
        self.files.clear()
        self.display(order)

    def display(self, order):
        self.order = order
        self.instructions.configure(state="normal")
        self.instructions.delete("1.0", "end")
        self.instructions.insert("1.0", order["instruction"])
        self.instructions.configure(state="disabled")
        self.kind.set(next(label for label, key in KINDS.items() if key == order["kind"]))
        self.kind.configure(state="disabled")
        self.render_files()
        task = order["task"] or {}
        self.status.set(f"{order['id']} · {task.get('status', order['state'])}")
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        details = {"Nodo": task.get("assigned_node") or order["node_id"], "Error": task.get("error"),
                   "Análisis": order["analysis"], "Resultado": task.get("result")}
        self.report.insert("1.0", json.dumps(details, ensure_ascii=False, indent=2))
        self.report.configure(state="disabled")

    def new(self):
        if self.busy:
            return
        self.order = None
        self.files.clear()
        self.saved.set("")
        self.kind.configure(state="readonly")
        self.instructions.configure(state="normal")
        self.instructions.delete("1.0", "end")
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.configure(state="disabled")
        self.render_files()
        self.status.set("Nuevo borrador.")

    def pick(self):
        self.add(filedialog.askopenfilenames(parent=self, filetypes=[("Referencias", " ".join("*" + x for x in sorted(FORMATS)))]))

    def add(self, paths):
        if self.busy or (self.order and self.order["state"] != "draft"):
            return
        for path in map(Path, paths):
            if path.suffix.lower() in FORMATS and path.is_file() and path not in self.files:
                self.files.append(path)
        self.render_files()

    def render_files(self):
        self.items.delete(*self.items.get_children())
        for i, path in enumerate(self.files):
            self.items.insert("", "end", iid=f"local:{i}", text=path.name, values=(path.stat().st_size, path.suffix))
        for ref in (self.order or {}).get("references", []):
            self.items.insert("", "end", iid=ref["id"], text=ref["name"], values=(ref["size"], ref["media_type"]))
        task = (self.order or {}).get("task") or {}
        result = (task.get("result") or {}).get("artifact")
        if result and task["status"] == "completed":
            self.items.insert("", "end", iid="result", text="Resultado · " + result["filename"],
                              values=(result["size"], Path(result["filename"]).suffix))

    def remove(self):
        selected = self.items.selection()
        if not self.busy and selected and selected[0].startswith("local:"):
            self.files.pop(int(selected[0].split(":")[1]))
            self.render_files()

    def preview_thumbnail(self, _event):
        self.thumbnail.configure(image="")
        selection = self.items.selection()
        if self.busy or not selection or not selection[0].startswith("local:"):
            return
        selected = selection[0]
        path = self.files[int(selected.split(":")[1])]
        demuxer = {".png": "png_pipe", ".jpg": "jpeg_pipe", ".jpeg": "jpeg_pipe",
                   ".webp": "webp_pipe", ".mp4": "mov", ".mov": "mov",
                   ".webm": "matroska"}.get(path.suffix.lower())
        if not demuxer:
            return

        def thumbnail():
            try:
                result = subprocess.run(
                    ["ffmpeg", "-v", "error", "-protocol_whitelist", "file", "-f", demuxer,
                     "-i", str(path), "-frames:v", "1", "-vf", "scale=180:100:force_original_aspect_ratio=decrease",
                     "-threads", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
                    capture_output=True, check=True, timeout=8,
                )
                return result.stdout
            except (OSError, subprocess.SubprocessError):
                return b""

        def render(data):
            if self.winfo_exists() and self.items.selection() == (selected,) and data:
                self.thumbnail_image = tk.PhotoImage(data=base64.b64encode(data))
                self.thumbnail.configure(image=self.thumbnail_image)

        self.studio.submit(thumbnail, render)

    def preview(self):
        selected = self.items.selection()
        if not selected or self.busy:
            return
        key = selected[0]
        if key.startswith("local:"):
            subprocess.Popen(["xdg-open", str(self.files[int(key.split(":")[1])])])
            return
        task = self.order.get("task") or {}
        result = (task.get("result") or {}).get("artifact")
        if key == "result" and result:
            ref = {"name": result["filename"], "size": result["size"], "sha256": result["sha256"]}
            suffix = "/result"
        else:
            ref = next(r for r in self.order["references"] if r["id"] == key)
            suffix = "/references/" + key
        order_id = self.order["id"]

        def obtain():
            runtime = self.studio.runtime
            headers = {"Authorization": "Bearer " + (runtime.token or runtime.read_token())}
            folder = Path(tempfile.mkdtemp(prefix="genesis-preview-"))
            path = folder / Path(ref["name"]).name
            digest = hashlib.sha256()
            moved = 0
            try:
                request = Request(API + f"{BASE}/{order_id}{suffix}", headers=headers)
                with runtime.opener.open(request, timeout=30) as response, path.open("wb") as target:
                    for part in iter(lambda: response.read(65536), b""):
                        moved += len(part)
                        if moved > ref["size"]:
                            raise RuntimeError("Tamaño incorrecto.")
                        digest.update(part)
                        target.write(part)
                if moved != ref["size"] or digest.hexdigest() != ref["sha256"]:
                    raise RuntimeError("El archivo no supera la verificación SHA-256.")
            except Exception:
                path.unlink(missing_ok=True)
                folder.rmdir()
                raise
            return path

        self.execute(obtain, lambda path: subprocess.Popen(["xdg-open", str(path)]))

    def upload(self, order_id, path):
        runtime = self.studio.runtime
        with path.open("rb") as source:
            size = path.stat().st_size
            expected = hashlib.file_digest(source, "sha256").hexdigest()
            source.seek(0)
            moved = 0

            def chunks():
                nonlocal moved
                for chunk in iter(lambda: source.read(65536), b""):
                    before = moved * 100 // max(1, size)
                    moved += len(chunk)
                    percent = min(100, moved * 100 // max(1, size))
                    if percent > before:
                        self.events.put((self.set_progress, percent))
                    yield chunk

            request = Request(API + f"{BASE}/{order_id}/references?" + urlencode({"name": path.name}),
                              data=chunks(), method="PUT", headers={
                                  "Authorization": "Bearer " + (runtime.token or runtime.read_token()),
                                  "Content-Length": str(size), "X-Reference-SHA256": expected,
                              })
            result = self.json_request(request, 60)
            if result["sha256"] != expected or result["size"] != size:
                raise RuntimeError("CENTRAL no confirmó la integridad del archivo.")

    def prepare_media(self):
        if self.busy or (self.order and self.order["state"] != "draft"):
            return
        selection = self.items.selection()
        if not selection or not selection[0].startswith("local:"):
            self.status.set("Selecciona un archivo multimedia local en la lista.")
            return
        source = self.files[int(selection[0].split(":")[1])]
        profile = MEDIA_FORMATS.get(source.suffix.lower())
        if not profile:
            self.status.set("Este archivo no tiene un formato de preparación compatible.")
            return
        extension = "." + profile[1]
        destination = filedialog.asksaveasfilename(parent=self, defaultextension=extension,
            initialfile=source.stem + "-genesis" + extension)
        if destination:
            self.execute(lambda: prepare_reference(source, destination), self.add_prepared_media)

    def add_prepared_media(self, path):
        self.add([path])
        self.status.set(f"Archivo listo para revisar o adjuntar · {path.name}")

    def capture(self):
        if self.busy or (self.order and self.order["state"] != "draft"):
            return

        def review(path):
            try:
                if messagebox.askyesno("Foto capturada", "¿Abrir la foto para revisarla?", parent=self):
                    subprocess.Popen(["xdg-open", str(path)])
                if messagebox.askyesno("Adjuntar referencia", "¿Añadir esta foto al borrador?", parent=self):
                    self.add([path])
                else:
                    path.unlink(missing_ok=True)
            except OSError as error:
                self.status.set(str(error))

        self.execute(capture_reference, review)
        self.status.set("Cámara activa durante la captura…")

    def choose_print(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(parent=self, filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        try:
            subprocess.Popen(["xdg-open", path])
        except OSError as error:
            self.status.set(str(error))
            return

        def pick(queues):
            if not queues:
                self.status.set("CUPS no tiene impresoras configuradas.")
                return
            dialog = tk.Toplevel(self)
            dialog.title("Enviar PDF a CUPS")
            ttk.Label(dialog, text=Path(path).name).pack(padx=16, pady=8)
            choice = ttk.Combobox(dialog, values=queues, state="readonly")
            choice.current(0)
            choice.pack(padx=16)
            def submit():
                queue = choice.get()
                if messagebox.askyesno("Confirmar impresión", f"¿Enviar a {queue}?", parent=dialog):
                    dialog.destroy()
                    self.execute(lambda: print_pdf(queue, path), self.print_sent)
            ttk.Button(dialog, text="Revisado · Enviar", command=submit).pack(pady=8)

        self.execute(printers, pick)

    def print_sent(self, job):
        self.print_job = job
        self.status.set("Trabajo aceptado por CUPS · " + job)

    def refresh_print(self):
        job = self.print_job
        if job:
            self.execute(lambda: print_status(job), self.status.set)
        else:
            self.status.set("Todavía no se ha enviado un documento desde esta sesión.")

    def prepare_stand(self):
        if self.busy:
            return
        dialog = tk.Toplevel(self)
        dialog.title(PROFILE["model"])
        dialog.transient(self.winfo_toplevel())
        ttk.Label(dialog, text="Volumen: 220 × 220 × 220 mm · CoreXY").pack(anchor="w", padx=12, pady=(12, 4))
        ttk.Label(dialog, text="Límites de la máquina: 600 mm/s · 20.000 mm/s² · 280 °C / 110 °C").pack(anchor="w", padx=12)
        ttk.Label(dialog, text="Boquilla instalada (mm)").pack(anchor="w", padx=12, pady=(8, 0))
        nozzle = ttk.Combobox(dialog, values=PROFILE["nozzles_mm"], state="readonly")
        nozzle.set("0.4")
        nozzle.pack(fill="x", padx=12)
        ttk.Label(dialog, text="Material").pack(anchor="w", padx=12, pady=(8, 0))
        material = ttk.Combobox(dialog, values=PROFILE["materials"], state="readonly")
        material.set("PLA")
        material.pack(fill="x", padx=12)
        ttk.Label(dialog, text="Usa el perfil de la impresora, boquilla y material en el laminador. "
                  "Para PLA-CF y PETG-CF, comprueba los requisitos de la boquilla y del fabricante del filamento.",
                  wraplength=420).pack(anchor="w", padx=12, pady=8)

        render_preview = tk.BooleanVar(master=dialog, value=False)
        ttk.Checkbutton(dialog, text="Renderizar vista PNG de la pieza con Blender",
                        variable=render_preview).pack(anchor="w", padx=12, pady=(0, 8))

        def generate():
            selected_nozzle, selected_material = nozzle.get(), material.get()
            with_preview = render_preview.get()
            destination = filedialog.askdirectory(parent=dialog, title="Guardar soporte de 80 × 55 × 26 mm")
            if not destination:
                return
            dialog.destroy()

            def ready(directory):
                self.status.set(f"STL comprobado · {PROFILE['model']} · {selected_nozzle} mm · {selected_material}.")
                if with_preview:
                    self.add([directory / "soporte.png"])
                if messagebox.askyesno("Archivos 3D guardados", "¿Abrir la carpeta para revisar el diseño?", parent=self):
                    subprocess.Popen(["xdg-open", str(directory)])

            self.execute(lambda: make_stand(destination, selected_nozzle, selected_material,
                                            render_preview=with_preview), ready)

        ttk.Button(dialog, text="Generar y validar STL", command=generate).pack(pady=(0, 12))
        dialog.grab_set()

    def speak(self):
        if self.busy:
            return

        def done(result):
            transcript, answer = result
            self.status.set(f"Frase: {transcript} · {answer}")

        self.execute(lambda: local_voice(self.studio.runtime), done)
        self.status.set("Micrófono bajo demanda · grabación de 5 segundos y consulta local.")

    def set_progress(self, value):
        if self.winfo_exists():
            self.meter.configure(value=value)

    def run_order(self, action):
        body = {"kind": KINDS[self.kind.get()], "instruction": self.instructions.get("1.0", "end-1c")}
        files = tuple(self.files)
        current = self.order

        def work():
            row = current or self.api("", body)
            key = "/" + row["id"]
            try:
                for path in files:
                    self.upload(row["id"], path)
                    self.events.put((self.remove_uploaded, path))
                return self.api(key + action, {}, timeout=1200) if action else self.api(key)
            except Exception as error:
                return self.api(key), str(error)

        def finish(result):
            if isinstance(result, tuple):
                self.display(result[0])
                self.status.set(result[1])
            else:
                self.display(result)

        self.execute(work, finish)

    def remove_uploaded(self, path):
        if self.winfo_exists() and path in self.files:
            self.files.remove(path)

    def confirm(self, action):
        if not self.order:
            self.status.set("Selecciona o guarda una orden.")
        elif action == "/send" and self.order["state"] != "planned":
            self.status.set("Prepara y revisa el plan primero.")
        elif messagebox.askyesno("Confirmar", "¿Confirmas la operación sobre esta orden?", parent=self):
            self.run_order(action)

    def progress(self):
        if self.order:
            key = self.order["id"]
            self.execute(lambda: self.api("/" + key), self.display)
        else:
            self.refresh()

    def approve(self):
        task = (self.order or {}).get("task")
        if not task or task["status"] != "completed":
            self.status.set("Se requiere una tarea completada.")
            return
        if messagebox.askyesno("Aprobar resultado", "¿Confirmas la aprobación?", parent=self):
            self.execute(lambda: self.api("/" + self.order["id"] + "/approve", {}), self.display)
