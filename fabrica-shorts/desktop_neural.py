"""Tk Canvas topology. All widget operations belong to the Tk thread."""
import math
import tkinter as tk
from tkinter import ttk


class NeuralView(tk.Frame):
    def __init__(self, parent, review):
        super().__init__(parent, bg="#101820")
        self.network = {}
        self.states = {}
        self.fresh = False
        self.zoom = 1
        self.pan = (0, 0)
        self.selected = None
        self.drag = None
        self.hit = {}
        self.keys = []
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.canvas = tk.Canvas(self, bg="#091522", height=345, highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.info = tk.Text(self, width=28, height=16, bg="#182631", fg="#edf4f5",
                            wrap="word", relief="flat", padx=10, pady=10, state="disabled")
        self.info.grid(row=0, column=1, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.move)
        self.canvas.bind("<ButtonRelease-1>", self.select)
        self.canvas.bind("<Double-Button-1>", self.reset)
        for event in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.canvas.bind(event, self.wheel)
        self.title = tk.Label(self, bg="#101820", fg="#edf4f5", anchor="w", font=("DejaVu Sans", 11, "bold"))
        self.title.grid(row=1, columnspan=2, sticky="ew", pady=(14, 4))
        self.pending = ttk.Treeview(self, columns=("role", "name"), show="headings", height=4, selectmode="browse")
        self.pending.heading("role", text="Rol solicitado")
        self.pending.heading("name", text="Dispositivo")
        self.pending.column("role", width=110, stretch=False)
        self.pending.column("name", width=210)
        self.pending.grid(row=2, columnspan=2, sticky="ew")
        self.pending.bind("<Double-1>", lambda _: self.review(review))
        ttk.Button(self, text="Revisar solicitud", command=lambda: self.review(review)).grid(row=3, sticky="w", pady=6)

    def review(self, callback):
        selection = self.pending.selection()
        if selection and self.fresh:
            callback(self.keys[int(selection[0])])

    def update_view(self, network, states, requests, fresh):
        self.network, self.states, self.fresh = network, states, fresh
        previous = self.pending.selection()
        selected = self.keys[int(previous[0])] if previous else None
        self.keys = list(requests)
        self.title.configure(text=f"SOLICITUDES PENDIENTES · {len(requests)}" if fresh else
                             "SOLICITUDES PENDIENTES · sin actualizar")
        children = self.pending.get_children()
        if children:
            self.pending.delete(*children)
        for i, key in enumerate(self.keys):
            self.pending.insert("", "end", iid=str(i), values=(key[0].upper(), requests[key].get("name", key[1])))
            if key == selected:
                self.pending.selection_set(str(i))
        self.draw()
        self.details()

    def press(self, event):
        self.drag = (event.x, event.y, *self.pan)

    def move(self, event):
        if self.drag:
            x, y, px, py = self.drag
            self.pan = px + event.x - x, py + event.y - y
            self.draw()

    def select(self, event):
        if self.drag and math.hypot(event.x - self.drag[0], event.y - self.drag[1]) < 5:
            self.selected = next((key for key, (x, y, radius) in self.hit.items()
                                  if math.hypot(x - event.x, y - event.y) <= radius + 8), None)
            self.draw()
            self.details()
        self.drag = None

    def reset(self, _event):
        self.zoom, self.pan = 1, (0, 0)
        self.draw()

    def wheel(self, event):
        scale = max(.5, min(4, self.zoom * (1.15 if event.num == 4 or event.delta > 0 else 1 / 1.15)))
        cx, cy = self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2
        px, py = self.pan
        ratio = scale / self.zoom
        self.pan = (event.x - cx - (event.x - cx - px) * ratio,
                    event.y - cy - (event.y - cy - py) * ratio)
        self.zoom = scale
        self.draw()
        return "break"

    def draw(self):
        canvas = self.canvas
        canvas.delete("all")
        self.hit.clear()
        cx, cy = canvas.winfo_width() / 2, canvas.winfo_height() / 2
        scale = min(max(cx, 1) / 235, max(cy, 1) / 180) * self.zoom
        nodes = self.network.get("nodes", [])
        items = [("@studio", "MASTER STUDIO AI", 0, 0, 30, "#66d9ec"),
                 ("@server", "GÉNESIS 2.0", 0, -89, 15, "#9cd9ff"),
                 ("@factory", "Fábrica de producción", 0, 94, 15, "#c8a9ff")]
        for i, node in enumerate(nodes):
            ring, index = divmod(i, 10)
            count = min(10, len(nodes) - ring * 10)
            angle = (index + .5) * 2 * math.pi / count
            items.append((node["id"], node["name"], math.cos(angle) * (165 + 90 * ring),
                          math.sin(angle) * (125 + 72 * ring), 12,
                          "#56efb3" if self.fresh and node.get("status") == "online" else "#758899"))
        for key, _, x, y, radius, _ in items:
            self.hit[key] = (cx + self.pan[0] + x * scale, cy + self.pan[1] + y * scale,
                             max(7, radius * scale))
        def link(source, target, color):
            x, y, _ = self.hit[source]
            tx, ty, _ = self.hit[target]
            canvas.create_line(x, y, (x + tx) / 2 + 17 * scale, (y + ty) / 2, tx, ty,
                               smooth=True, fill=color, width=2)
        if self.fresh:
            link("@studio", "@server", "#359eb4")
            if self.states.get("redis") == "preparado":
                link("@server", "@factory", "#7965a5")
            for node in nodes:
                if node.get("status") == "online":
                    link("@server", node["id"], "#317d75")
        for key, name, _, _, _, color in items:
            x, y, radius = self.hit[key]
            if key != "@studio" and not self.fresh:
                color = "#758899"
            halo = radius * 1.25
            canvas.create_oval(x-halo, y-halo, x+halo, y+halo, outline="#244459")
            canvas.create_oval(x-radius, y-radius, x+radius, y+radius, fill="#152a40",
                               outline=color, width=3 if key == self.selected else 2)
            canvas.create_text(x, y+radius+13, text=name[:32], fill="#edf4f5", font=("DejaVu Sans", 8))
        if not self.fresh:
            canvas.create_text(12, 12, text="Conexión no verificada", anchor="nw", fill="#e9b86b")

    def details(self):
        node = next((row for row in self.network.get("nodes", []) if row["id"] == self.selected), None)
        if not node:
            text = {"@studio":"MASTER STUDIO AI · Control local", "@server":"Servidor GÉNESIS 2.0",
                    "@factory":"Fábrica de producción"}.get(self.selected, "Selecciona un dispositivo para ver su ficha.")
            if self.selected in {"@server","@factory"}:
                text += "\n\n" + "\n".join(f"{key}: {value}" for key, value in self.states.items())
        else:
            meta = node.get("metadata") or {}
            hardware = meta.get("benchmark") or {}
            metrics = meta.get("telemetry") or {}
            cpu = hardware.get("cpu_cores", metrics.get("cpu_percent"))
            ram = hardware.get("ram_available_mb", metrics.get("ram_available_mb"))
            active = [task for task in self.network.get("tasks", [])
                      if task.get("node_id") == node["id"] and task.get("status") == "running"]
            text = "\n".join([node["name"], node["id"], f"Rol: {node.get('role', '—').upper()}",
                              "Estado: " + (node.get("status", "desconocido") if self.fresh else "sin verificar"),
                              f"Sistema: {meta.get('platform') or hardware.get('os') or 'No disponible'}",
                              f"CPU: {cpu if cpu is not None else 'No disponible'}",
                              f"RAM libre: {str(ram) + ' MB' if ram is not None else 'No disponible'}",
                              "Capacidades: " + (", ".join(node.get("capabilities", [])) or "No informadas"),
                              "Departamentos: " + (", ".join(node.get("departments", [])) or "Sin asignar"),
                              "Modelos IA: " + (", ".join(hardware.get("installed_models", [])) or "No informados"),
                              "\nTareas activas: " + str(node.get("active_tasks", len(active))),
                              *[f"• {task['kind']} · {task['id']}" for task in active]])
        self.info.configure(state="normal")
        self.info.delete("1.0", "end")
        self.info.insert("1.0", text)
        self.info.configure(state="disabled")
