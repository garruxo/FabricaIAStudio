// GÉNESIS MASTER STUDIO · panel del cerebro máster.
// Todo lo que se muestra sale de /api/studio/overview; si un dato no existe se enseña "—" o un estado vacío.
"use strict";
const $ = s => document.querySelector(s);
const TOKEN_KEY = "masterStudioToken";            // compartido con el panel principal
const POLL_MS = 4000, HISTORY = 90;
let token = localStorage.getItem(TOKEN_KEY) || "";
let selected = null, videoFor = null, lastData = null;
const prodHistory = [], synHistory = [];

// Dispositivos conocidos del clúster. Los no registrados aparecen como "sin conectar".
const ROSTER = [
  {label: "Poco", sub: "Obrero IA", keys: ["poco", "2510epc8bg"], kind: "phone", g: "linear-gradient(160deg,#ff3df2,#5b2dff 55%,#1a1060)", c: "#22e07a"},
  {label: "Xiaomi", sub: "Obrero", keys: ["xiaomi", "redmi", "mi note"], kind: "phone", g: "linear-gradient(150deg,#ffcf3a,#ff6a00 45%,#2a0a3a)", c: "#ff7a2f"},
  {label: "PS4", sub: "Render", keys: ["ps4"], type: "ps4", kind: "console", g: "linear-gradient(150deg,#7a4dff,#2a12a8 60%,#120a40)", c: "#b06bff"},
  {label: "HP 620", sub: "Servidor central", keys: ["hp 620", "hp620", "hp-620"], kind: "laptop", g: "linear-gradient(160deg,#3ad0ff,#1060ff 60%,#0a1a60)", c: "#21d4ff"},
  {label: "Lenovo T10", sub: "Obrero", keys: ["lenovo", "tab", "t10"], kind: "tablet", g: "linear-gradient(160deg,#78b6ff,#2a4ad0 60%,#0a1450)", c: "#3b8cff"},
  {label: "OPPO", sub: "Obrero", keys: ["oppo"], kind: "phone", g: "linear-gradient(160deg,#8fe9ff,#2a7aff 55%,#10204a)", c: "#21d4ff"},
  {label: "Realme", sub: "Obrero", keys: ["realme", "rmx"], kind: "phone", g: "linear-gradient(160deg,#9dffb0,#15b0a0 50%,#0a3050)", c: "#22e07a"},
];
// Posiciones en elipse alrededor del cerebro (porcentaje del escenario), como en el diseño.
const SPOTS = [[50, 12], [83, 24], [83, 64], [50, 86], [17, 80], [17, 50], [17, 20], [83, 92], [50, 50]];

const STAGES = [
  {name: "Guion", kind: "script", ic: "✔", verb: "Generando…"},
  {name: "Voz / Audio", kind: "audio", ic: "🔊", verb: "Generando…"},
  {name: "Personajes", kind: "assets", ic: "👤", verb: "Modelando…"},
  {name: "Escenarios", kind: "assets", ic: "⛰", verb: "Construyendo…"},
  {name: "Animación", kind: null, ic: "🏃", verb: "Animando…"},
  {name: "Render", kind: "render", ic: "🎬", verb: "Renderizando…"},
  {name: "Revisión", kind: "review", ic: "⌛", verb: "Revisando…"},
];

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
// Las métricas llegan en sitios distintos según el agente: PC/PS4 en metadata.benchmark.telemetry,
// móviles en metadata.telemetry. Se juntan en un solo objeto plano.
const metrics = n => {
  const m = n?.metadata || {}, b = m.benchmark || {};
  const out = {...m, ...b, ...(b.telemetry || {}), ...(m.telemetry || {})};
  if (out.ram_total_mb == null && out.ram_used_mb != null && out.ram_available_mb != null) out.ram_total_mb = out.ram_used_mb + out.ram_available_mb;
  return out;
};
const num = v => typeof v === "number" && isFinite(v) ? v : null;
// Android solo deja medir la CPU de la app: se usa esa cuando falta la del equipo entero.
const cpuOf = m => num(m.cpu_percent) ?? num(m.app_cpu_percent);
const pct = v => v == null ? "—" : Math.round(v) + "%";
const setBar = (id, v) => { $(id).style.width = (v == null ? 0 : Math.max(0, Math.min(100, v))) + "%"; };
const fmtTime = s => { s = Math.max(0, Math.floor(s || 0)); return [s / 3600, s / 60 % 60, s % 60].map(n => String(Math.floor(n)).padStart(2, "0")).join(":"); };
const fmtRate = b => b == null ? "—" : b >= 1048576 ? (b / 1048576).toFixed(1) + " MB/s" : b >= 1024 ? (b / 1024).toFixed(0) + " KB/s" : Math.round(b) + " B/s";

async function api(path, raw) {
  const r = await fetch(path, {headers: {Authorization: "Bearer " + token}});
  if (r.status === 401 || r.status === 403) throw Object.assign(new Error("Token no válido."), {auth: true});
  if (!r.ok) throw new Error("Error " + r.status);
  return raw ? r : r.json();
}

function matchNodes(all) {
  const used = new Set(), out = [];
  // Primero los conectados: un registro viejo sin señal no debe quitarle el sitio al equipo activo.
  const nodes = [...all].sort((a, b) => (b.status === "online") - (a.status === "online") || b.last_seen - a.last_seen);
  // Solo se dibujan nodos registrados de verdad; el ROSTER solo aporta el aspecto de cada equipo.
  for (const d of ROSTER) {
    const n = nodes.find(n => !used.has(n.id) && ((d.type && metrics(n).node_type === d.type) ||
      d.keys.some(k => n.name.toLowerCase().includes(k))));
    if (!n) continue;
    used.add(n.id);
    out.push({...d, node: n});
  }
  // Los registros desconectados no ocupan hueco: el escenario es para los equipos que dan señal.
  for (const n of nodes) if (!used.has(n.id) && n.status === "online" && out.length < SPOTS.length)
    out.push({label: n.name, sub: n.role, keys: [], kind: "phone", g: "linear-gradient(160deg,#9fb6ff,#3b5cff 60%,#101a50)", c: "#8b5cff", node: n});
  return out;
}

function nodeSub(d) {
  const n = d.node;
  if (!n) return "Sin conectar";
  if (n.status !== "online") return "Desconectado";
  const role = n.metadata?.worker_role || n.metadata?.role_label || (n.departments || [])[0];
  return role ? String(role) : d.sub;
}

function ring(value, color) {
  const r = 20, c = 2 * Math.PI * r, v = value == null ? 0 : Math.max(0, Math.min(100, value));
  return `<svg viewBox="0 0 50 50"><circle class="bg" cx="25" cy="25" r="${r}"/><circle class="fg" cx="25" cy="25" r="${r}"
    stroke-dasharray="${c * v / 100} ${c}" style="stroke:${color}"/></svg><span>${pct(value)}</span>`;
}

function drawStage(data) {
  const list = matchNodes(data.nodes);
  const box = $("#nodes"), links = $("#links");
  box.innerHTML = ""; links.innerHTML = "";
  list.forEach((d, i) => {
    const [x, y] = SPOTS[i], n = d.node, on = n && n.status === "online";
    const el = document.createElement("div");
    el.className = `node ${d.kind}${on ? "" : " off"}${n && selected === n.id ? " sel" : ""}`;
    el.style.cssText = `left:${x}%;top:${y}%;--c:${d.c};--g:${d.g}`;
    el.innerHTML = `<div class="pod"></div><div class="dev"></div>
      <div class="tag"><b>${esc(d.label)}</b><small>${esc(nodeSub(d))}</small></div>
      <div class="ring">${ring(on ? cpuOf(metrics(n)) : null, d.c)}</div>`;
    const free = n ? num(metrics(n).ram_available_mb) : null;
    el.title = n ? `${n.name} · ${n.role} · tareas activas: ${n.active_tasks}${free != null ? " · RAM libre " + size(free) : ""}` : `${d.label}: aún no registrado en el clúster`;
    if (n) el.onclick = () => { selected = n.id; render(lastData); };
    box.append(el);
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", `M50 47 Q${(50 + x) / 2} ${(47 + y) / 2 + (y < 47 ? 8 : -8)} ${x - 3} ${y + 6}`);
    p.style.stroke = d.c; p.style.color = d.c;
    if (!on) p.classList.add("off");
    links.append(p);
  });
}

function stageState(stage, project, missing = []) {
  if (!project) return {cls: "", text: "Esperando"};
  if (!stage.kind) return {cls: "na", text: "No disponible"};
  const own = project.stages.find(x => x.kind === stage.kind);
  if (own?.awaiting_review) return {cls: "running", text: "Listo · pendiente de tu revisión"};
  if (missing.includes(stage.kind) && own?.status !== "completed" && ["QUEUED", "RUNNING"].includes(project.status))
    return {cls: "failed", text: "Sin nodo disponible"};
  if (stage.kind === "review") {
    const r = project.stages.find(s => s.kind === "render");
    if (r?.review === "approved") return {cls: "completed", text: "Aprobado"};
    if (r?.review) return {cls: "running", text: "Revisión solicitada"};
    return {cls: "", text: r?.status === "completed" ? "Pendiente de revisar" : "Esperando"};
  }
  const s = project.stages.find(x => x.kind === stage.kind);
  switch (s?.status) {
    case "completed": return {cls: "completed", text: "Completado", who: s.node_name};
    case "running": return {cls: "running", text: stage.verb, who: s.node_name};
    case "queued": case "pending": return {cls: "", text: "En cola"};
    case "failed": return {cls: "failed", text: "Error"};
    default: return {cls: "", text: "Esperando"};
  }
}

function drawProject(p, missing = []) {
  const badge = $("#p-badge"), rb = $("#r-badge");
  if (!p) {
    $("#p-title").textContent = "Sin proyecto";
    $("#p-sub").textContent = "Crea una producción desde Proyectos para empezar.";
    $("#p-pct").textContent = "—"; setBar("#p-bar", 0);
    badge.className = rb.className = "badge"; badge.textContent = rb.textContent = "En espera";
  } else {
    $("#p-title").textContent = p.topic; $("#p-title").title = p.topic;
    $("#p-sub").textContent = "Short vertical · " + new Date(p.created_at * 1000).toLocaleString("es-ES", {dateStyle: "short", timeStyle: "short"});
    const done = p.stages.filter(s => s.status === "completed").length;
    const v = Math.round(done / p.stages.length * 100);
    $("#p-pct").textContent = v + "%"; setBar("#p-bar", v);
    const map = {RUNNING: ["live", "Producción en curso", "EN PRODUCCIÓN"], COMPLETED: ["done", "Completado", "COMPLETADO"],
      FAILED: ["err", "Error", "ERROR"]}[p.status] || ["", "En cola", "EN COLA"];
    badge.className = rb.className = "badge " + map[0]; badge.textContent = map[1]; rb.textContent = map[2];
  }
  $("#flow").innerHTML = STAGES.map(s => {
    const st = stageState(s, p, missing);
    return `<li class="${st.cls}"${st.who ? ` title="Nodo: ${esc(st.who)}"` : ""}><span class="ic">${st.cls === "completed" ? "✔" : s.ic}</span><div><b>${s.name}</b><small>${esc(st.text)}</small></div></li>`;
  }).join("");
}

function pickDetailNode(data) {
  const online = data.nodes.filter(n => n.status === "online");
  return data.nodes.find(n => n.id === selected) ||
    online.find(n => metrics(n).node_type === "ps4" || /ps4/i.test(n.name)) ||
    online.slice().sort((a, b) => b.active_tasks - a.active_tasks)[0] || null;
}

function drawDetail(data) {
  const n = pickDetailNode(data), m = metrics(n);
  $("#d-name").textContent = n ? n.name.toUpperCase() : "—";
  const cpu = cpuOf(m), gpu = num(m.gpu_percent);
  const vu = num(m.vram_used_mb), vt = num(m.vram_total_mb) ?? num(m.vram_mb);
  const temp = num(m.cpu_temperature_c) ?? num(m.battery_temperature_c);
  $("#d-cpu").title = m.cpu_percent == null && m.app_cpu_percent != null ? "Android no deja leer la CPU de todo el móvil; solo la de la app." : "";
  $("#d-cpu").textContent = pct(cpu); setBar("#d-cpu-b", cpu);
  $("#d-gpu").textContent = pct(gpu); setBar("#d-gpu-b", gpu);
  $("#d-vram").textContent = vu != null && vt ? `${size(vu)} / ${size(vt)}` : "—";
  setBar("#d-vram-b", vu != null && vt ? vu / vt * 100 : null);
  $("#d-temp").textContent = temp == null ? "—" : Math.round(temp) + " °C";
  const t = n && data.tasks.find(t => t.node_id === n.id && t.status === "running");
  if (!t) { $("#task").innerHTML = `<p class="muted">${n ? "Sin tarea en ejecución." : "Ningún nodo conectado."}</p>`; return; }
  const pl = t.payload || {};
  const rows = [["Tipo", t.kind], ["Tema", pl.topic || pl.tema], ["Instrucción", pl.instructions || pl.instruction],
    ["Resolución", pl.resolution], ["Formato", pl.format], ["En curso desde", new Date(t.created_at * 1000).toLocaleTimeString("es-ES")]];
  $("#task").innerHTML = rows.filter(r => r[1]).map(([k, v]) => `<p><span class="muted">${k}:</span> ${esc(String(v).slice(0, 90))}</p>`).join("");
}

// Tamaño legible: en MB si no llega a 1 GB.
const size = mb => mb == null ? "—" : mb < 1024 ? Math.round(mb) + " MB" : (mb / 1024).toFixed(1) + " GB";
// Varios nodos pueden ser la misma máquina (p. ej. «Kali · cerebro IA» y «Taller 3D (Kali)»): se cuenta una vez.
const machineKey = m => num(m.ram_total_mb) ? `${m.ram_total_mb}|${Math.round(num(m.disk_free_gb) ?? -1)}` : null;
function uniqueMachines(list) {
  const seen = new Set();
  return list.filter(m => { const k = machineKey(m); if (!k) return true; if (seen.has(k)) return false; seen.add(k); return true; });
}

function drawResources(data) {
  const on = uniqueMachines(data.nodes.filter(n => n.status === "online").map(metrics));
  const avg = k => { const v = on.map(m => num(m[k])).filter(v => v != null); return v.length ? v.reduce((a, b) => a + b) / v.length : null; };
  const tot = on.filter(m => num(m.ram_total_mb) && num(m.ram_available_mb) != null);
  const ram = tot.length ? 100 - tot.reduce((a, m) => a + m.ram_available_mb, 0) / tot.reduce((a, m) => a + m.ram_total_mb, 0) * 100 : null;
  const cpu = avg("cpu_percent"), gpu = avg("gpu_percent");
  $("#r-cpu").textContent = pct(cpu); setBar("#r-cpu-b", cpu);
  $("#r-gpu").textContent = pct(gpu); setBar("#r-gpu-b", gpu);
  $("#r-ram").textContent = pct(ram); setBar("#r-ram-b", ram);
  const ramT = tot.reduce((a, m) => a + m.ram_total_mb, 0), ramU = tot.reduce((a, m) => a + m.ram_total_mb - m.ram_available_mb, 0);
  const vr = on.filter(m => num(m.vram_total_mb) ?? num(m.vram_mb));
  const vT = vr.reduce((a, m) => a + (num(m.vram_total_mb) ?? num(m.vram_mb)), 0), vU = vr.reduce((a, m) => a + (num(m.vram_used_mb) ?? 0), 0);
  const sinTotal = on.length - tot.length;
  $("#r-tot").textContent = on.length ? `RAM ${size(ramU)} / ${size(ramT)} · VRAM ${vT ? size(vU) + " / " + size(vT) : "—"} · ${on.length} equipo${on.length > 1 ? "s" : ""}` +
    (sinTotal ? ` (${sinTotal} sin RAM total)` : "") : "—";
  $("#r-tot").title = "Suma de los equipos en línea; cada máquina física cuenta una sola vez.";
  setBar("#r-vram-b", vT ? vU / vT * 100 : null);
}

function line(canvas, series, colors) {
  const dpr = devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const g = canvas.getContext("2d"); g.scale(dpr, dpr); g.clearRect(0, 0, w, h);
  const max = Math.max(1, ...series.flat());
  if (!series[0].length) { g.fillStyle = "#8ea0c8"; g.font = "12px sans-serif"; g.textAlign = "center"; g.fillText("Recogiendo datos…", w / 2, h / 2); return; }
  series.forEach((s, i) => {
    g.beginPath(); g.strokeStyle = colors[i]; g.lineWidth = 2; g.shadowColor = colors[i]; g.shadowBlur = 8;
    s.forEach((v, j) => { const x = j / Math.max(1, s.length - 1) * w, y = h - 4 - v / max * (h - 10); j ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke();
  });
}

function drawCharts(data) {
  const kinds = ["script", "audio", "assets", "animation", "render"];
  const sample = kinds.map(k => data.tasks.filter(t => t.status === "running" && t.kind === k).length);
  prodHistory.push(sample); if (prodHistory.length > HISTORY) prodHistory.shift();
  line($("#prod-chart"), kinds.map((_, i) => prodHistory.map(s => s[i])), ["#21d4ff", "#22e07a", "#ffd23f", "#e05cff", "#9b6bff"]);
  const s = data.synapse || {};
  synHistory.push([s.rate_in || 0, s.rate_out || 0]); if (synHistory.length > HISTORY) synHistory.shift();
  line($("#syn-chart"), [synHistory.map(v => v[0] + v[1])], ["#22e07a"]);
  $("#s-out").textContent = fmtRate(num(s.rate_out)); $("#s-in").textContent = fmtRate(num(s.rate_in));
}

// Vídeo del visor: el MP4 final si ya existe; si no, la última pieza de vídeo producida por un nodo
// (por ejemplo, el clip que hizo un móvil) para poder verla mientras la producción avanza.
function videoSource(p) {
  if (!p) return null;
  if (p.has_video) return {key: "final:" + p.id, url: "/descargas-distribuidas/" + encodeURIComponent(p.id), label: "Vídeo final"};
  const st = [...(p.stages || [])].reverse().find(s => /\.(mp4|webm|mov)$/i.test(s.result?.artifact?.filename || ""));
  if (!st) return null;
  const f = st.result.artifact.file_id;
  return {key: "file:" + f, url: "/api/cluster/files/" + encodeURIComponent(f), label: "Vista previa · " + (STAGE_ES[st.kind] || st.kind) + (st.node_name ? " de " + st.node_name : "")};
}
const STAGE_ES = {script: "guion", audio: "voz", assets: "recursos", render: "render"};

async function loadVideo(p) {
  const src = videoSource(p);
  const key = src?.key || null;
  if (key === videoFor) return;
  videoFor = key;
  const v = $("#video");
  $("#v-label").textContent = src?.label || "";
  if (!src) { v.hidden = true; v.removeAttribute("src"); $("#v-empty").hidden = false; $("#frames").innerHTML = '<p class="none">Sin fotogramas todavía.</p>'; $("#v-seek").disabled = true; return; }
  try {
    const blob = await (await api(src.url, true)).blob();
    if (v.src) URL.revokeObjectURL(v.src);
    v.src = URL.createObjectURL(blob); v.hidden = false; $("#v-empty").hidden = true; $("#v-seek").disabled = false;
    v.onloadedmetadata = () => { $("#v-total").textContent = fmtTime(v.duration); buildFrames(v.src, v.duration); };
  } catch (e) { $("#v-empty").textContent = "No se pudo cargar el vídeo: " + e.message; videoFor = null; }
}

// Render en curso: fotograma y progreso que el nodo envía mientras FFmpeg trabaja.
function drawLive(data) {
  const n = (data.nodes || []).find(x => x.status !== "offline" && x.metadata?.render_live?.task_id);
  const box = $("#v-live"), live = n?.metadata?.render_live;
  if (!live) { box.hidden = true; return; }
  box.hidden = false;
  const img = $("#v-live img");
  if (live.preview) { img.src = "data:image/jpeg;base64," + live.preview; img.hidden = false; } else img.hidden = true;
  const p = num(live.percent) || 0;
  setBar("#v-live-b", p);
  $("#v-live-t").textContent = `Renderizando en ${n.name} · ${p.toFixed(0)}% · ${fmtTime(live.done_s)} / ${fmtTime(live.total_s)}` +
    (live.speed ? ` · ${live.speed}` : "") + (live.fps ? ` · ${Math.round(live.fps)} fps` : "");
  const rb = $("#r-badge"); rb.className = "badge live"; rb.textContent = `Render ${p.toFixed(0)}%`;
}

async function buildFrames(src, duration) {
  const probe = document.createElement("video"); probe.muted = true; probe.src = src;
  await new Promise(r => probe.onloadeddata = r);
  const c = document.createElement("canvas"); c.width = 160; c.height = 100;
  const out = [];
  for (let i = 0; i < 8; i++) {
    const t = duration * (i + .5) / 8;
    probe.currentTime = t; await new Promise(r => probe.onseeked = r);
    c.getContext("2d").drawImage(probe, 0, 0, c.width, c.height);
    out.push({t, url: c.toDataURL("image/jpeg", .7)});
  }
  if (!$("#p-thumb img")) $("#p-thumb").innerHTML = `<img alt="" src="${out[Math.min(3, out.length - 1)].url}">`;
  $("#frames").innerHTML = out.map(f => `<figure data-t="${f.t}"><img alt="" src="${f.url}"><figcaption>${fmtTime(f.t)}</figcaption></figure>`).join("");
  $("#frames").querySelectorAll("figure").forEach(f => f.onclick = () => { $("#video").currentTime = +f.dataset.t; });
}

function bindVideo() {
  const v = $("#video");
  $("#v-play").onclick = () => v.src && v.play();
  $("#v-pause").onclick = () => v.pause();
  $("#v-seek").oninput = e => { if (v.duration) v.currentTime = e.target.value / 1000 * v.duration; };
  v.ontimeupdate = () => {
    $("#v-time").textContent = fmtTime(v.currentTime);
    if (v.duration) $("#v-seek").value = v.currentTime / v.duration * 1000;
    const figs = [...document.querySelectorAll("#frames figure")];
    figs.forEach(f => f.classList.toggle("on", f === figs.filter(x => +x.dataset.t <= v.currentTime + .01).pop()));
  };
  const strip = $("#frames");
  $("#f-prev").onclick = () => { if (v.duration) v.currentTime = Math.max(0, v.currentTime - v.duration / 8); };
  $("#f-next").onclick = () => { if (v.duration) v.currentTime = Math.min(v.duration, v.currentTime + v.duration / 8); };
  strip.innerHTML = '<p class="none">Sin fotogramas todavía.</p>';
}

function render(data) {
  if (!data) return;
  const online = data.nodes.filter(n => n.status === "online").length;
  $("#cluster-count").textContent = `${online} ${online === 1 ? "nodo activo" : "nodos activos"}`;
  $("#cluster-dot").classList.toggle("ok", online > 0);
  drawStage(data); drawProject(data.project, data.missing_nodes || []); drawDetail(data); drawResources(data);
  if (window.drawAlerts) window.drawAlerts(data);
  // El cerebro late solo mientras algún nodo está trabajando en una tarea o hay producción en marcha.
  const busy = (data.tasks || []).some(t => t.status === "running") || data.project?.status === "RUNNING";
  $(".brain").classList.toggle("working", busy);
}

async function tick() {
  try {
    const data = await api("/api/studio/overview");
    if (data.project?.status === "CANCELLED") data.project = null;   // una producción cancelada no se muestra como actual
    lastData = data; $("#wifi").classList.add("ok");
    render(data); drawCharts(data); loadVideo(data.project); drawLive(data);
  } catch (e) {
    $("#wifi").classList.remove("ok"); $("#cluster-count").textContent = "Sin conexión";
    if (e.auth) { localStorage.removeItem(TOKEN_KEY); token = ""; askToken(e.message); return; }
  }
  setTimeout(tick, document.hidden ? POLL_MS * 4 : POLL_MS);
}

function askToken(msg) {
  $("#login-error").textContent = msg || "";
  $("#login").showModal();
}

$("#login-form").addEventListener("submit", () => {
  token = $("#token").value.trim(); localStorage.setItem(TOKEN_KEY, token); tick();
});

// Conversación con la IA local del máster.
const chat = [];
function chatLine(cls, text) {
  const p = document.createElement("p"); p.className = cls; p.textContent = text;
  $("#chat-log").append(p); $("#chat-log").scrollTop = $("#chat-log").scrollHeight; return p;
}
// Agente por comandos: hace solo lo que pides y deja iterar ("más lento", "otra", "deshaz").
let agentCurrent = null;
async function agentApi(path, body) {
  const r = await fetch("/api/studio/agent" + path, {method: body ? "POST" : "GET",
    headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"}, body: body ? JSON.stringify(body) : undefined});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || "Error " + r.status);
  return d;
}
async function agentMedia(url) {
  const r = await fetch(url, {headers: {Authorization: "Bearer " + token}});
  return URL.createObjectURL(await r.blob());
}
async function agentShow(asset) {
  agentCurrent = asset;
  const box = document.createElement("div"); box.className = "assistant agent-card";
  box.innerHTML = `<b></b><small></small><div class="agent-out"></div>`;
  box.querySelector("b").textContent = asset.title;
  box.querySelector("small").textContent = ` · versión ${asset.version} de ${asset.versions}` + (asset.status === "pending" ? " · en cola en un nodo…" : "");
  const out = box.querySelector(".agent-out");
  if (asset.status === "error") out.textContent = "Error: " + (asset.error || "desconocido");
  else if (asset.file && ["voz", "personaje"].includes(asset.kind)) { const a = document.createElement("audio"); a.controls = true; a.src = await agentMedia(asset.file); out.append(a); }
  else if (asset.file && ["imagen", "personaje3d", "render3d"].includes(asset.kind)) { const i = document.createElement("img"); i.src = await agentMedia(asset.file); i.style.maxWidth = "100%"; if (asset.kind === "personaje3d") i.style.width = "220px"; out.append(i); }
  if (asset.text) { const p = document.createElement("p"); p.textContent = asset.text; out.append(p); }
  $("#chat-log").append(box); $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
  if (asset.status === "pending") setTimeout(async () => { if (agentCurrent?.id === asset.id) agentShow(await agentApi("/assets/" + asset.id)); }, 15000);
}
function agentConfirm(intent) {
  return new Promise(resolve => {
    const box = document.createElement("div"); box.className = "assistant agent-card";
    box.innerHTML = `<p></p><button class="mini" data-ok>Hacer</button> <button class="mini" data-no>Cancelar</button>`;
    box.querySelector("p").textContent = "Voy a: " + intent.summary;
    box.querySelector("[data-ok]").onclick = () => { box.querySelectorAll("button").forEach(b => b.disabled = true); resolve(true); };
    box.querySelector("[data-no]").onclick = () => { box.querySelectorAll("button").forEach(b => b.disabled = true); resolve(false); };
    $("#chat-log").append(box); $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
  });
}
// Creación guiada: una pregunta cada vez con botones (tipo, aspecto, ánimo, cuerpo, movimiento, color, fondo).
function agentChoose(title, question, options) {
  return new Promise(resolve => {
    const box = document.createElement("div"); box.className = "assistant agent-card agent-ask";
    box.innerHTML = `<small></small><p></p><div class="agent-opts"></div>`;
    box.querySelector("small").textContent = title; box.querySelector("p").textContent = question;
    const done = (value, label) => {
      box.querySelectorAll("button").forEach(b => { b.disabled = true; if (b.textContent === label) b.classList.add("picked"); });
      resolve(value);
    };
    for (const o of [...options, {etiqueta: "Cancelar", valor: null}]) {
      const b = document.createElement("button"); b.type = "button"; b.className = "mini" + (o.valor === null ? " no" : "");
      b.textContent = o.etiqueta; b.onclick = () => done(o.valor, o.etiqueta); box.querySelector(".agent-opts").append(b);
    }
    $("#chat-log").append(box); $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
  });
}
async function agentGuide(intent) {
  const {steps} = await agentApi("/character/steps");
  const total = intent.count || 1, intents = [];
  chatLine("assistant", intent.summary);
  for (let i = 1; i <= total; i++) {
    const title = total > 1 ? `Personaje ${i} de ${total}` : "Tu personaje", answers = {};
    for (const step of steps) {
      let options = step.opciones;
      if (step.id === "aspecto") options = step.segun_tipo[answers.tipo] || [];
      else if (step.tipos && !step.tipos.includes(answers.tipo)) continue;
      if (!options.length) continue;
      const value = await agentChoose(title, step.pregunta, options);
      if (value === null) { chatLine("sys", "Cancelado. No he hecho nada."); return; }
      answers[step.id] = value;
    }
    const it = await agentApi("/character/guided", {answers});
    if (!(await agentConfirm(it))) { chatLine("sys", total > 1 ? `Personaje ${i} descartado.` : "Cancelado. No he hecho nada."); continue; }
    intents.push(it);
  }
  for (const it of intents) {
    const wait = chatLine("wait", "Creando el personaje en el Taller 3D…");
    try { await agentShow(await agentApi("/run", {action: "create", kind: it.kind, asset_id: null, params: it.params})); }
    finally { wait.remove(); }
  }
}
// Devuelve true si el agente se encargó del mensaje; false si es una charla normal.
async function agentHandle(text) {
  const intent = await agentApi("/interpret", {text, current: agentCurrent?.id || null});
  if (intent.action === "chat") return false;
  if (intent.action === "unavailable") { chatLine("assistant", intent.summary); return true; }
  if (intent.action === "show") { await agentShow(await agentApi("/assets/" + intent.asset_id)); return true; }
  if (intent.action === "guided") { await agentGuide(intent); return true; }
  if (!(await agentConfirm(intent))) { chatLine("sys", "Cancelado. No he hecho nada."); return true; }
  if (intent.action === "short") {
    await fetch("/crear-short-distribuido", {method: "POST", headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
      body: JSON.stringify(intent.params)}).then(r => { if (!r.ok) throw new Error("No se pudo lanzar el short (" + r.status + ")"); });
    chatLine("assistant", "Producción completa en cola. Se parará para revisión en la pestaña Proyectos.");
    return true;
  }
  const wait = chatLine("wait", "Trabajando solo en eso…");
  try { await agentShow(await agentApi("/run", {action: intent.action, kind: intent.kind || null, asset_id: intent.asset_id || null, params: intent.params || {}})); }
  finally { wait.remove(); }
  return true;
}

$("#chat-open").onclick = () => { if (!token) return askToken(); $("#chat").showModal(); $("#chat-input").focus(); };
$("#chat-close").onclick = () => $("#chat").close();
$("#chat-input").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); } });
// Adjuntos del chat y búsqueda de recursos: se guardan en la biblioteca de recursos de GÉNESIS.
const RES_OFF = "Esta función se activa cuando se reinicie el máster con la versión nueva.";
async function resApi(path, opts = {}) {
  const r = await fetch("/api/studio/resources" + path, {...opts, headers: {Authorization: "Bearer " + token, ...(opts.headers || {})}});
  const d = await r.json().catch(() => ({}));
  if (r.status === 404 && !d.detail?.startsWith?.("No existe")) throw new Error(RES_OFF);
  if (!r.ok) throw new Error(d.detail || "Error " + r.status);
  return d;
}
function resCard(entry, title) {
  const box = document.createElement("div"); box.className = (title ? "assistant" : "user") + " agent-card res-card";
  box.innerHTML = `<b></b><small></small><div class="agent-out"></div>`;
  box.querySelector("b").textContent = title || entry.nombre;
  box.querySelector("small").textContent = ` · ${entry.tipo}` + (entry.autor ? ` · ${entry.autor}` : "") + (entry.licencia ? ` (${entry.licencia})` : "");
  const out = box.querySelector(".agent-out");
  const tag = {imagen: "img", video: "video", audio: "audio"}[entry.tipo]
    || (entry.tipo === "textura" && /\.(jpe?g|png|webp)$/i.test(entry.principal || "") ? "img" : null);
  if (tag) {
    const m = document.createElement(tag); m.style.maxWidth = "100%"; if (tag === "img") m.style.maxHeight = "220px";
    if (tag !== "img") m.controls = true;
    agentMedia(`/api/studio/resources/${encodeURIComponent(entry.id)}/file`).then(u => { m.src = u; });
    out.append(m);
  } else if (entry.texto) { const p = document.createElement("pre"); p.textContent = entry.texto.slice(0, 600); out.append(p); }
  $("#chat-log").append(box); $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
  return box;
}
async function uploadAttachments(files, note) {
  const saved = [];
  for (const f of files) {
    const wait = chatLine("wait", `Subiendo ${f.name}…`);
    try {
      saved.push(await resApi(`/upload?filename=${encodeURIComponent(f.name)}&nota=${encodeURIComponent(note.slice(0, 400))}`,
        {method: "PUT", body: f, headers: {"Content-Type": "application/octet-stream"}}));
      resCard(saved[saved.length - 1]);
    } catch (err) { chatLine("err", `${f.name}: ${err.message}`); }
    finally { wait.remove(); }
  }
  return saved;
}
const FIND_RE = /^(busca(me)?|encuentra(me)?|trae(me)?|consigue(me)?)\b.*\b(modelos?|texturas?|materiales?|hdri|cielos?|recursos?|3d)\b/i;
async function findResources(text) {
  const tipo = /textura|material/i.test(text) ? "textura" : /hdri|cielo/i.test(text) ? "hdri" : /modelo|3d/i.test(text) ? "modelo" : "";
  const q = text.replace(FIND_RE, m => m.replace(/^\S+/, "")).replace(/\b(un|una|de|del|el|la|los|las|me|para)\b/gi, " ").trim() || text;
  const wait = chatLine("wait", "Buscando primero en la biblioteca y luego en fuentes libres (CC0)…");
  try {
    const d = await resApi(`/find?q=${encodeURIComponent(q)}&tipo=${tipo}`);
    if (!d.recursos.length) { chatLine("assistant", "No he encontrado nada libre que encaje. Prueba con otras palabras o adjúntame una referencia con 📎."); return; }
    chatLine("assistant", d.origen === "biblioteca" ? "Ya lo tenía en la biblioteca:" : `Lo he traído de ${d.origen === "polyhaven" ? "Poly Haven" : "ambientCG"} (CC0) y queda guardado para todos los nodos:`);
    d.recursos.slice(0, 4).forEach(e => resCard(e, e.nombre));
    if (d.otras_opciones?.length) chatLine("sys", "Otras opciones: " + d.otras_opciones.map(o => o.nombre).join(", "));
  } finally { wait.remove(); }
}
// Imagen → modelo 3D. Si en casa no hay medios (GPU), GÉNESIS lo pide fuera y lo dice claramente.
const TO3D_RE = /\b(en|a) 3d\b|modelo 3d|tridimensional|modelal[oa]|convi[eé]rte(lo|la|los|las)? en 3d/i;
async function imageTo3d(imgs, text) {
  const nombre = (text.replace(TO3D_RE, " ").replace(/\b(convierte|haz|hazme|crea|creame|esta|estas|imagen(es)?|de|un|una|el|la|me)\b/gi, " ")
    .replace(/\s+/g, " ").trim() || imgs[0].nombre).slice(0, 80);
  const r = await fetch("/api/studio/external/image-to-3d", {method: "POST",
    headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
    body: JSON.stringify({recursos: imgs.slice(0, 4).map(i => i.id), nombre, renderizar: true})});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(r.status === 404 && !d.detail ? RES_OFF : d.detail || "Error " + r.status);
  chatLine("sys", "🌐 Fuera de casa: " + d.aviso);
  const wait = chatLine("wait", "Creando el modelo 3D en Hugging Face (2-5 minutos)…");
  for (let i = 0; i < 60; i++) {
    await new Promise(res => setTimeout(res, 15000));
    const j = await (await fetch("/api/studio/external/jobs/" + d.id, {headers: {Authorization: "Bearer " + token}})).json();
    if (j.status === "running") continue;
    wait.remove();
    if (j.status === "error") { chatLine("err", j.error); return; }
    chatLine("assistant", `Modelo 3D listo y guardado en la biblioteca («${j.title}»). Lo renderizo en el estudio de casa.`);
    if (j.result?.render) agentShow(await agentApi("/assets/" + j.result.render));
    else if (j.result?.render_error) chatLine("err", j.result.render_error);
    return;
  }
  wait.remove(); chatLine("sys", "Sigue en marcha fuera; el resultado aparecerá en la Biblioteca.");
}
// Render profesional de un modelo libre: «renderiza una rata en una calle», «renderiza un sofá en vertical».
const RENDER_RE = /^(render[ií]za(me)?|haz(me)? un render)(\s|$)/i;
async function renderResource(text) {
  const formato = /vertical|short|reel|tiktok/i.test(text) ? "vertical" : /cuadrad/i.test(text) ? "cuadrado" : "horizontal";
  const calidad = /alta calidad|calidad alta|m[aá]xima calidad/i.test(text) ? "alta" : /r[aá]pid/i.test(text) ? "rapida" : "normal";
  const texto = text.replace(/\b(en )?(vertical|horizontal|cuadrado)\b|,?\s*(en )?(alta calidad|calidad alta|m[aá]xima calidad|r[aá]pido)/gi, " ").replace(/\s+/g, " ").trim();
  const wait = chatLine("wait", "Buscando el modelo y el ambiente (biblioteca y fuentes CC0)…");
  try {
    const r = await fetch("/api/studio/render", {method: "POST", headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
      body: JSON.stringify({texto, formato, calidad})});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(r.status === 404 && !d.detail ? RES_OFF : d.detail || "Error " + r.status);
    chatLine("assistant", `Lo renderizo en el estudio con «${d.modelo}»` + (d.ambiente ? ` y el ambiente «${d.ambiente}».` : ".")
      + (d.sin_ambiente ? " No encontré un ambiente libre para ese lugar; uso luz de estudio." : "") + " Tarda 1-3 minutos en el Kali.");
    await agentShow(d.asset);
  } finally { wait.remove(); }
}
$("#chat-files").addEventListener("change", () => {
  const n = $("#chat-files").files.length;
  $("#chat-pending").textContent = n ? `${n} archivo${n > 1 ? "s" : ""} listo${n > 1 ? "s" : ""} para enviar` : "";
});
$("#chat-form").addEventListener("submit", async e => {
  e.preventDefault();
  const files = [...$("#chat-files").files];
  let text = $("#chat-input").value.trim(); if (!text && !files.length) return;
  if (files.length) {
    $("#chat-files").value = ""; $("#chat-pending").textContent = ""; $("#chat-send").disabled = true;
    if (text) { $("#chat-input").value = ""; chatLine("user", text); }
    const saved = await uploadAttachments(files, text);
    $("#chat-send").disabled = false;
    const texts = saved.filter(s => s.texto).map(s => `[Adjunto ${s.nombre}]\n${s.texto.slice(0, 3000)}`);
    const media = saved.filter(s => !s.texto).map(s => `${s.tipo} «${s.nombre}»`);
    if (media.length) chatLine("sys", `Guardado como referencia en la biblioteca: ${media.join(", ")}.`);
    const imgs = saved.filter(s => s.tipo === "imagen");
    if (imgs.length && TO3D_RE.test(text)) {
      try { await imageTo3d(imgs, text); } catch (err) { chatLine("err", err.message); }
      finally { $("#chat-send").disabled = false; }
      return;
    }
    if (!text) return;
    chat.push({role: "user", content: [text, ...texts, media.length ? `(He adjuntado como referencia: ${media.join(", ")})` : ""].filter(Boolean).join("\n\n")});
    $("#chat-send").disabled = true;
    const wait = chatLine("wait", "La IA está pensando…");
    try {
      const r = await fetch("/api/studio/chat", {method: "POST", headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
        body: JSON.stringify({messages: chat.slice(-20)})});
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.detail || "Error " + r.status);
      chat.push({role: "assistant", content: d.reply}); wait.remove(); chatLine("assistant", d.reply);
    } catch (err) { chat.pop(); wait.remove(); chatLine("err", err.message); }
    finally { $("#chat-send").disabled = false; }
    return;
  }
  if (RENDER_RE.test(text)) {
    $("#chat-input").value = ""; chatLine("user", text); $("#chat-send").disabled = true;
    try { await renderResource(text); } catch (err) { chatLine("err", err.message); }
    finally { $("#chat-send").disabled = false; }
    return;
  }
  if (FIND_RE.test(text)) {
    $("#chat-input").value = ""; chatLine("user", text); $("#chat-send").disabled = true;
    try { await findResources(text); } catch (err) { chatLine("err", err.message); }
    finally { $("#chat-send").disabled = false; }
    return;
  }
  $("#chat-input").value = ""; chat.push({role: "user", content: text}); chatLine("user", text);
  $("#chat-send").disabled = true;
  try { if (await agentHandle(text)) { chat.pop(); $("#chat-send").disabled = false; return; } }
  catch (err) { chat.pop(); chatLine("err", err.message); $("#chat-send").disabled = false; return; }
  const wait = chatLine("wait", "La IA está pensando…");
  try {
    const r = await fetch("/api/studio/chat", {method: "POST", headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
      body: JSON.stringify({messages: chat.slice(-20)})});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "Error " + r.status);
    chat.push({role: "assistant", content: d.reply}); wait.remove(); chatLine("assistant", d.reply);
    $("#chat-model").textContent = "Ollama · " + d.model;
  } catch (err) { chat.pop(); wait.remove(); chatLine("err", err.message); }
  finally { $("#chat-send").disabled = false; }
});

bindVideo();
drawProject(null);
if (token) tick(); else askToken();
