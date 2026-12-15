// GÉNESIS MASTER STUDIO · secciones del menú dentro del propio panel.
// Cada sección usa endpoints reales del máster; nada lleva al panel antiguo.
"use strict";

const VIEWS = {
  produccion: {title: "Producción"},
  nodos: {title: "⌬ Nodos del clúster", load: viewNodes},
  tareas: {title: "◷ Tareas", load: viewTasks},
  proyectos: {title: "▤ Proyectos", load: viewProjects},
  ia: {title: "✦ IA Studio", load: viewAI},
  archivos: {title: "▭ Archivos", load: viewFiles},
  ajustes: {title: "⚙ Ajustes", load: viewSettings},
};
const STATUS_ES = {queued: "En cola", running: "En ejecución", completed: "Completada", failed: "Fallida", cancelled: "Cancelada",
  QUEUED: "En cola", RUNNING: "En producción", COMPLETED: "Completado", FAILED: "Error", CANCELLED: "Cancelado"};
let currentView = "produccion";

async function send(path, method, body) {
  const r = await fetch(path, {method, headers: {Authorization: "Bearer " + token, "Content-Type": "application/json"},
    body: body === undefined ? undefined : JSON.stringify(body)});
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 || r.status === 403) throw new Error("Token no válido. Vuelve a conectar desde Ajustes.");
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Error " + r.status);
  return d;
}

function say(text, bad) {
  const m = $("#view-msg"); m.textContent = text || ""; m.className = "view-msg" + (bad ? " bad" : "");
}
const when = ts => ts ? new Date(ts * 1000).toLocaleString("es-ES", {dateStyle: "short", timeStyle: "short"}) : "—";
const ago = ts => { if (!ts) return "—"; const s = Math.max(0, Date.now() / 1000 - ts); return s < 90 ? "ahora" : s < 3600 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h"; };

function openView(name) {
  if (!VIEWS[name]) name = "produccion";
  currentView = name;
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("on", a.dataset.view === name));
  if (name === "produccion") { $("#view").open && $("#view").close(); return; }
  if (!token) { askToken(); return; }
  $("#view-title").textContent = VIEWS[name].title;
  $("#view-body").innerHTML = '<p class="muted">Cargando…</p>'; say("");
  if (!$("#view").open) $("#view").showModal();
  refreshView();
}

let loadSeq = 0;
// Cada carga se pinta en un contenedor aparte y solo se muestra si sigue siendo la sección activa,
// para que una respuesta lenta (p. ej. Ollama caído) no pise otra sección.
async function refreshView() {
  const v = VIEWS[currentView], seq = ++loadSeq;
  if (!v?.load) return;
  const box = document.createElement("div");
  try { await v.load(box); }
  catch (e) { box.innerHTML = `<p class="err">No se pudo cargar: ${esc(e.message)}</p>`; }
  if (seq === loadSeq) $("#view-body").replaceChildren(box);
}

// ── Nodos ────────────────────────────────────────────────────────────────
async function viewNodes(box) {
  const [d, pr, prn] = await Promise.all([api("/api/studio/overview"), api("/api/studio/pairing").catch(() => ({requests: []})),
    api("/api/studio/printers").catch(() => ({}))]);
  // Las impresoras 3D salen como un nodo más: el taller las vigila y reconecta solo.
  const printerRows = (prn.printers_3d || []).map(p => { const on = !!p.connected;
    const st = on ? (p.idle ? "Conectada" : "Imprimiendo") : p.needs_code ? "Necesita código" : "Desconectada";
    const temps = [num(p.tool_c) != null ? `boquilla ${Math.round(p.tool_c)} °C` : null, num(p.bed_c) != null ? `cama ${Math.round(p.bed_c)} °C` : null].filter(Boolean).join(" · ") || "—";
    return `<tr class="${on ? "" : "dim"}"><td><b>🖨️ ${esc(p.model || "Impresora 3D")}</b></td><td>impresora 3D</td>
      <td><span class="st ${on ? "ok" : "off"}" title="${esc(p.state || "")}">${st}</span></td><td>—</td><td>${temps}</td>
      <td colspan="3">${on ? esc(p.state || "") + (p.idle ? "" : ` · ${p.progress ?? 0} %`) : esc(p.state || "")}</td>
      <td>${on && !p.idle ? 1 : 0}</td><td>vía ${esc(p.node || "")}</td><td></td></tr>`; }).join("");
  const reqs = pr.requests || [];
  const pairing = reqs.length ? `<h3>📱 Solicitudes para unirse</h3>${reqs.map(r => `<form class="pair" data-id="${esc(r.id)}" data-ch="${esc(r.challenge || "")}">
      <b>${esc(r.name)}</b>${r.remaining_ms ? `<small>caduca en ${Math.ceil(r.remaining_ms / 60000)} min</small>` : ""}
      <input name="code" inputmode="numeric" pattern="[0-9]{8}" maxlength="8" required placeholder="Código de 8 cifras del móvil">
      <button class="act">Aceptar</button>${r.challenge ? '<button type="button" class="mini danger" data-rej>Rechazar</button>' : ""}</form>`).join("")}`
    : '<p class="muted">📱 No hay móviles esperando para unirse. Abre GENESIS NODE en el móvil y pulsa Conectar; la solicitud aparecerá aquí.</p>';
  if (!d.nodes.length) { box.innerHTML = pairing + '<p class="muted">Ningún dispositivo registrado todavía.</p>'; bindPairing(box); return; }
  const gb = v => v == null ? "—" : (v / 1024).toFixed(1) + " GB";
  box.innerHTML = pairing + `<h3>Nodos registrados</h3><table class="vt"><thead><tr><th>Nodo</th><th>Rol</th><th>Estado</th><th>CPU</th><th>Temp.</th><th>RAM libre / total</th><th>GPU · VRAM</th><th>Batería</th><th>Tareas</th><th>Visto</th><th></th></tr></thead><tbody>${
    d.nodes.map(n => { const m = metrics(n), on = n.status === "online";
      const cpu = num(m.cpu_percent) != null ? pct(m.cpu_percent) : num(m.app_cpu_percent) != null ? `<span title="Android solo deja medir la CPU de la app">app ${pct(m.app_cpu_percent)}</span>` : "—";
      const temp = num(m.cpu_temperature_c) ?? num(m.battery_temperature_c);
      const gpu = [num(m.gpu_percent) != null ? pct(m.gpu_percent) : null, num(m.vram_total_mb) ? `${gb(m.vram_used_mb)} / ${gb(m.vram_total_mb)}` : null].filter(Boolean).join(" · ") || "—";
      return `<tr class="${on ? "" : "dim"}"><td><b>${esc(n.name)}</b></td><td>${esc(n.role)}</td>
      <td><span class="st ${on ? "ok" : "off"}">${on ? "Conectado" : "Desconectado"}</span></td>
      <td>${cpu}</td><td>${temp == null ? "—" : Math.round(temp) + " °C"}</td>
      <td>${num(m.ram_available_mb) != null ? gb(m.ram_available_mb) + (num(m.ram_total_mb) ? " / " + gb(m.ram_total_mb) : "") : "—"}</td>
      <td>${gpu}</td><td>${num(m.battery_percent) != null ? Math.round(m.battery_percent) + " %" : "—"}</td>
      <td>${n.active_tasks ?? 0}</td><td>${ago(n.last_seen)}</td>
      <td><button class="mini danger" data-del="${esc(n.id)}" data-name="${esc(n.name)}">Borrar</button></td></tr>`; }).join("")}${printerRows}</tbody></table>
    <p class="muted">Datos del último latido de cada nodo. Si un nodo está desconectado, son los de su última señal.</p>`;
  box.querySelectorAll("button[data-del]").forEach(b => b.onclick = async () => {
    if (!confirm(`¿Borrar el nodo «${b.dataset.name}» del clúster?\n\nSi vuelve a conectarse tendrá que vincularse de nuevo. El historial de tareas se conserva.`)) return;
    b.disabled = true;
    try {
      await send("/api/studio/nodes/" + encodeURIComponent(b.dataset.del), "DELETE"); say("Nodo borrado.");
      if (lastData) { lastData.nodes = lastData.nodes.filter(n => n.id !== b.dataset.del); render(lastData); }
      refreshView();
    }
    catch (e) { say(e.message, true); b.disabled = false; }
  });
  bindPairing(box);
}

function bindPairing(box) {
  box.querySelectorAll("form.pair").forEach(f => {
    f.onsubmit = async e => {
      e.preventDefault(); f.querySelectorAll("button").forEach(b => b.disabled = true);
      try {
        await send(`/api/studio/pairing/${encodeURIComponent(f.dataset.id)}/approve`, "POST",
          {code: f.elements.code.value.trim(), challenge: f.dataset.ch || null});
        say("Móvil aceptado. Aparecerá conectado en unos segundos."); refreshView(); pollPairing();
      } catch (err) { say(err.message, true); f.querySelectorAll("button").forEach(b => b.disabled = false); }
    };
    const rej = f.querySelector("[data-rej]");
    if (rej) rej.onclick = async () => {
      if (!confirm("¿Rechazar esta solicitud?")) return;
      try { await send(`/api/studio/pairing/${encodeURIComponent(f.dataset.id)}/reject`, "POST", {challenge: f.dataset.ch}); say("Solicitud rechazada."); refreshView(); pollPairing(); }
      catch (err) { say(err.message, true); }
    };
  });
}

// Aviso en el menú cuando un móvil pide unirse; con la sección Nodos abierta, se refresca sola.
let pairingSeen = "";
async function pollPairing() {
  if (!token) return;
  try {
    const reqs = (await api("/api/studio/pairing")).requests || [];
    const link = document.querySelector('#nav a[data-view="nodos"]');
    let badge = link.querySelector(".nb");
    if (reqs.length && !badge) { badge = document.createElement("b"); badge.className = "nb"; link.append(badge); }
    if (badge) { badge.textContent = reqs.length; badge.hidden = !reqs.length; }
    const sig = reqs.map(r => r.id + (r.challenge || "")).join();
    if (currentView === "nodos" && $("#view").open && sig !== pairingSeen && !document.activeElement?.closest("form.pair")) refreshView();
    pairingSeen = sig;
  } catch { /* sin conexión: el resto del panel ya lo indica */ }
}
setInterval(pollPairing, 4000); pollPairing();

// ── Tareas ───────────────────────────────────────────────────────────────
async function viewTasks(box) {
  const [d, q] = await Promise.all([api("/api/studio/overview"), api("/api/production/queue")]);
  const rows = d.tasks.map(t => `<tr><td>${esc(t.kind)}</td><td><span class="st ${esc(t.status)}">${STATUS_ES[t.status] || esc(t.status)}</span></td>
    <td>${esc(t.node_name || "—")}</td><td>${esc((t.payload?.title || t.payload?.topic || t.payload?.tema || "").slice(0, 60))}</td><td>${when(t.created_at)}</td>
    <td>${t.status === "queued" ? `<button class="mini" data-act="cancel" data-id="${esc(t.id)}">Cancelar</button>` : ""}
        ${t.status === "failed" ? `<button class="mini" data-act="retry" data-id="${esc(t.id)}">Reintentar</button>` : ""}</td></tr>`).join("");
  box.innerHTML = `<div class="vbar"><span>Cola de producción: <b>${q.paused ? "PAUSADA" : "activa"}</b></span>
    <button class="act" id="q-toggle">${q.paused ? "▶ Reanudar cola" : "❚❚ Pausar cola"}</button></div>
    ${rows ? `<table class="vt"><thead><tr><th>Tipo</th><th>Estado</th><th>Nodo</th><th>Detalle</th><th>Creada</th><th></th></tr></thead><tbody>${rows}</tbody></table>`
      : '<p class="muted">No hay tareas en el clúster. Crea una producción desde Proyectos.</p>'}`;
  box.querySelector("#q-toggle").onclick = async () => {
    try { const r = await send("/api/production/queue", "PUT", {paused: !q.paused}); say(r.message); refreshView(); } catch (e) { say(e.message, true); }
  };
  box.querySelectorAll("button[data-act]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    try { await send(`/api/production/tasks/${encodeURIComponent(b.dataset.id)}/${b.dataset.act}`, "POST");
      say(b.dataset.act === "cancel" ? "Tarea cancelada." : "Tarea devuelta a la cola."); refreshView(); }
    catch (e) { say(e.message, true); b.disabled = false; }
  });
}

// ── Proyectos (departamentos + nueva producción) ─────────────────────────
async function viewProjects(box) {
  const [est, pr] = await Promise.all([api("/api/estado").catch(() => null), api("/api/studio/projects")]);
  const deps = est?.departamentos || [{id: "shorts", nombre: "Fábrica Shorts IA", estado: "DISPONIBLE"}];
  box.innerHTML = `<h3>Departamentos</h3><div class="deps">${deps.map(d => `<article class="dep ${d.id === "shorts" ? "" : "na"}">
      <b>${esc(d.nombre)}</b><small>${d.id === "shorts" ? esc(d.estado) : "Módulo sin motor de producción todavía"}</small>
      <button class="act" data-dep="${esc(d.id)}" ${d.id === "shorts" ? "" : "disabled title=\"Este departamento aún no tiene lógica de producción en el máster.\""}>Preparar tarea →</button></article>`).join("")}</div>
    <form id="new-short" class="newp" hidden><h3>Nuevo short distribuido</h3>
      <label>Tema del vídeo <textarea id="ns-tema" rows="2" minlength="3" maxlength="500" required placeholder="Ej.: 3 curiosidades sobre el océano profundo"></textarea></label>
      <div id="ns-lib"></div>
      <label class="chk"><input type="checkbox" id="ns-review" checked> Revisar en el máster antes de publicar</label>
      <button class="act" id="ns-go">🎬 Lanzar producción</button></form>
    <h3>Producciones</h3>${pr.projects.length ? `<table class="vt"><thead><tr><th>Tema</th><th>Estado</th><th>Etapa</th><th>Creado</th><th></th></tr></thead><tbody>${
      pr.projects.map(p => `<tr><td>${esc(p.topic)}</td><td><span class="st ${esc(String(p.status).toLowerCase())}">${STATUS_ES[p.status] || esc(p.status)}</span></td>
        <td>${esc(p.error ? "Error: " + p.error.slice(0, 80) : p.stage || "—")}</td><td>${when(p.created_at)}</td>
        <td>${p.has_video ? `<button class="mini" data-dl="${esc(p.id)}">Descargar</button>` : ""}</td></tr>`).join("")}</tbody></table>`
      : '<p class="muted">Aún no hay producciones.</p>'}`;
  box.querySelector('[data-dep="shorts"]')?.addEventListener("click", () => { const f = box.querySelector("#new-short"); f.hidden = false; box.querySelector("#ns-tema").focus(); });
  api("/api/studio/library").then(lib => {
    box.querySelector("#ns-lib").innerHTML = `<label>Narrador <select id="ns-pj"><option value="">Por defecto</option>${lib.characters.map(c => `<option value="${esc(c.handle)}">${esc(c.name)} · ${esc(lib.languages[c.lang] || c.lang)}${c.genre ? " · " + esc(c.genre) : ""}</option>`).join("")}</select></label>
      <label>Idioma <select id="ns-lang"><option value="">Del narrador (o español)</option>${Object.entries(lib.languages).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></label>`;
  }).catch(() => {});
  box.querySelector("#new-short").onsubmit = async e => {
    e.preventDefault(); box.querySelector("#ns-go").disabled = true;
    try {
      const it = await send("/api/studio/agent/interpret", "POST", {text: box.querySelector("#ns-tema").value.trim(), use_ai: false}).catch(() => null);
      if (it && !["short", "chat"].includes(it.action)) {
        say("Eso no es un short completo: " + (it.action === "unavailable" ? it.summary : "pídelo en «Conversar con la IA» y haré solo ese paso."), true);
        box.querySelector("#ns-go").disabled = false; return;
      }
      await send("/crear-short-distribuido", "POST", {tema: box.querySelector("#ns-tema").value.trim(), require_master_review: box.querySelector("#ns-review").checked,
        personaje: box.querySelector("#ns-pj")?.value || "", idioma: box.querySelector("#ns-lang")?.value || ""});
      say("Producción en cola. La verás en el panel de Producción."); refreshView();
    } catch (err) { say(err.message, true); box.querySelector("#ns-go").disabled = false; }
  };
  bindDownloads(box);
}

function bindDownloads(box) {
  box.querySelectorAll("button[data-dl]").forEach(b => b.onclick = async () => {
    b.disabled = true; say("Descargando…");
    try {
      const blob = await (await api("/descargas-distribuidas/" + encodeURIComponent(b.dataset.dl), true)).blob();
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `short-${b.dataset.dl}.mp4`;
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); say("Descarga lista.");
    } catch (e) { say(e.message, true); }
    b.disabled = false;
  });
}

// ── IA Studio ────────────────────────────────────────────────────────────
async function viewAI(box) {
  const [ai, nodes] = await Promise.all([api("/api/studio/ai"), api("/api/ai/nodes").catch(() => ({nodes: []}))]);
  const state = !ai.reachable ? `<p class="err">El máster no alcanza Ollama en <code>${esc(ai.url)}</code>. Comprueba que Ollama está en marcha y que el cortafuegos permite el puerto 11434 desde Docker.</p>`
    : ai.model_installed ? `<p class="okt">IA local lista: <b>${esc(ai.model)}</b> en ${esc(ai.url)}</p>`
    : `<p class="err">Ollama responde, pero el modelo <b>${esc(ai.model)}</b> no está descargado. Instalados: ${esc(ai.models.join(", ") || "ninguno")}.</p>`;
  box.innerHTML = `${state}<div class="vbar"><span>Modelos en el máster: ${esc(ai.models.join(", ") || "—")}</span>
    <button class="act" id="ai-chat">✦ Conversar con la IA</button></div>
    <h3>IA en los nodos</h3>${nodes.nodes.length ? `<table class="vt"><thead><tr><th>Nodo</th><th>Estado</th><th>Ollama</th><th>Modelo activo</th><th>Instalados</th></tr></thead><tbody>${
      nodes.nodes.map(n => `<tr><td>${esc(n.name)}</td><td>${esc(n.status)}</td><td>${n.ollama_available ? "Sí" : "No"}</td>
        <td>${esc(n.selected_model || "—")}</td><td>${esc((n.installed_models || []).join(", ") || "—")}</td></tr>`).join("")}</tbody></table>`
      : '<p class="muted">Ningún nodo ha informado de su IA todavía.</p>'}`;
  box.querySelector("#ai-chat").onclick = () => { $("#view").close(); $("#chat-open").click(); };
}

// ── Archivos ─────────────────────────────────────────────────────────────
async function viewFiles(box) {
  const [pr, as, res] = await Promise.all([api("/api/studio/projects"), api("/api/studio/agent/assets?limit=100").catch(() => ({assets: []})),
    api("/api/studio/resources?tipo=modelo").catch(() => null)]);
  const done = pr.projects.filter(p => p.has_video);
  const renders = as.assets.filter(a => ["personaje3d", "render3d"].includes(a.kind) && a.file);
  const models = res ? (res.recursos || []).filter(m => m.tipo === "modelo") : [];
  box.innerHTML = `<h3>🎬 Vídeos</h3>` + (done.length ? `<table class="vt"><thead><tr><th>Vídeo</th><th>Terminado</th><th></th></tr></thead><tbody>${
    done.map(p => `<tr><td>🎬 ${esc(p.topic)}</td><td>${when(p.updated_at)}</td><td><button class="mini" data-dl="${esc(p.id)}">Descargar MP4</button></td></tr>`).join("")}</tbody></table>`
    : '<p class="muted">Todavía no hay vídeos terminados. Aparecerán aquí cuando una producción se complete.</p>')
    + `<h3>🧍 Personajes y renders 3D</h3>` + (renders.length ? `<div class="lib-grid">${renders.map(a => `<figure><img alt="${esc(a.title)}" data-asset="${esc(a.file)}">
        <figcaption>${esc(a.title.replace(/^(Personaje 3D|Render): /, ""))}<br><button class="mini" data-img="${esc(a.file)}" data-name="${esc(a.title)}">Descargar PNG</button></figcaption></figure>`).join("")}</div>`
      : '<p class="muted">Todavía no hay renders. Pide uno en el chat: «renderiza una rata en una calle».</p>')
    + `<h3>🧊 Modelos 3D</h3>` + (!res ? '<p class="muted">Se ven al reiniciar el máster.</p>' : models.length ? `<table class="vt"><thead><tr><th>Modelo</th><th>Origen</th><th>Licencia</th><th></th></tr></thead><tbody>${
      models.map(m => `<tr><td>🧊 ${esc(m.nombre)}</td><td>${esc(m.aportado_por?.startsWith("externo") ? "🌐 " + m.aportado_por : m.fuente || "—")}</td><td>${esc(m.licencia || "—")}</td><td>${
        /\.gltf$/i.test(m.principal || "") ? '<small>glTF con texturas aparte (se usa en los renders)</small>'
        : `<button class="mini" data-model="${esc(m.id)}" data-name="${esc((m.principal || m.id).split("/").pop())}">Descargar</button>`}</td></tr>`).join("")}</tbody></table>`
      : '<p class="muted">Aún no hay modelos 3D en la biblioteca.</p>');
  bindDownloads(box);
  box.querySelectorAll("img[data-asset]").forEach(async img => { try { img.src = await agentMedia(img.dataset.asset); } catch (e) { /* sin imagen */ } });
  const save = async (url, name, b) => {
    b.disabled = true; say("Descargando…");
    try {
      const blob = await (await api(url, true)).blob();
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); say("Descarga lista.");
    } catch (e) { say(e.message, true); }
    b.disabled = false;
  };
  box.querySelectorAll("button[data-img]").forEach(b => b.onclick = () => save(b.dataset.img, b.dataset.name.replace(/[^\w\- áéíóúñÁÉÍÓÚÑ()]/g, "").trim() + ".png", b));
  box.querySelectorAll("button[data-model]").forEach(b => b.onclick = () => save(`/api/studio/resources/${encodeURIComponent(b.dataset.model)}/file`, b.dataset.name, b));
}

// ── Ajustes ──────────────────────────────────────────────────────────────
async function viewSettings(box) {
  const ai = await api("/api/studio/ai").catch(() => null);
  box.innerHTML = `<dl class="kv"><dt>Servidor</dt><dd>${esc(location.origin)}</dd>
    <dt>IA local</dt><dd>${ai ? esc(ai.url) + " · " + esc(ai.model) + (ai.reachable ? " · accesible" : " · NO accesible") : "—"}</dd>
    <dt>Token de MASTER</dt><dd>Guardado en este equipo</dd>
    <dt>Escala de pantalla</dt><dd><select id="set-zoom"></select> <span class="muted" id="set-zoom-info"></span></dd></dl>
    <button class="act" id="set-logout">Cambiar token / desconectar</button>`;
  const zs = box.querySelector("#set-zoom"), fit = window.genesisFit;
  if (fit) {
    const fill = () => {
      const r = Math.round(fit.recommended() * 100);
      zs.innerHTML = `<option value="auto">Automático (recomendado: ${r}%)</option>` +
        [60, 70, 75, 80, 85, 90, 100, 110, 120, 130].map(v => `<option value="${v / 100}">${v}%</option>`).join("");
      zs.value = fit.mode() === "auto" ? "auto" : String(parseFloat(fit.mode()));
      box.querySelector("#set-zoom-info").textContent = `Pantalla ${innerWidth}×${innerHeight} · ahora ${Math.round(fit.current() * 100)}%`;
    };
    fill(); zs.onchange = () => { fit.set(zs.value); fill(); };
  }
  box.querySelector("#set-logout").onclick = () => { localStorage.removeItem(TOKEN_KEY); token = ""; $("#view").close(); askToken("Introduce el token de MASTER."); };
}

document.querySelectorAll("#nav a").forEach(a => a.addEventListener("click", e => { e.preventDefault(); openView(a.dataset.view); }));
$("#view-close").onclick = () => openView("produccion");
$("#view-refresh").onclick = () => { say(""); refreshView(); };
$("#view").addEventListener("close", () => { if (currentView !== "produccion") openView("produccion"); });

// ── Avisos del proyecto: fases sin nodo y resultados pendientes de revisión ──
const KIND_ES = {script: "Guion", audio: "Voz / Audio", assets: "Recursos visuales", render: "Render", text: "Texto",
  review: "Revisión", metadata: "Metadatos", video: "Vídeo"};
let reviewTarget = null;

window.drawAlerts = data => {
  const box = $("#p-alert"), p = data.project, missing = data.missing_nodes || [];
  const pending = p?.stages.find(s => s.awaiting_review);
  const parts = [];
  if (missing.length) parts.push(`<p class="warn">⚠ No hay ningún nodo conectado que pueda hacer: <b>${missing.map(k => esc(KIND_ES[k] || k)).join(", ")}</b>.
    ${p && ["QUEUED", "RUNNING"].includes(p.status) ? "La producción esperará ahí hasta que se conecte uno." : ""}</p>`);
  if (pending) parts.push(`<p class="okt">✔ ${esc(KIND_ES[pending.kind] || pending.kind)} listo${pending.node_name ? " (" + esc(pending.node_name) + ")" : ""}. Necesita tu aprobación para seguir.</p>
    <button class="act" id="p-review">Revisar ${esc((KIND_ES[pending.kind] || pending.kind).toLowerCase())}</button>`);
  reviewTarget = pending || null;
  box.hidden = !parts.length;
  const html = parts.join("");
  if (box.dataset.html !== html) { box.innerHTML = html; box.dataset.html = html; }
  const btn = $("#p-review"); if (btn) btn.onclick = () => openReview(reviewTarget);
};

function resultText(r) {
  if (r && typeof r.output === "string") { try { r = JSON.parse(r.output); } catch { return r.output; } }
  if (!r || typeof r !== "object") return String(r ?? "");
  const lines = [];
  if (r.titulo) lines.push("Título: " + r.titulo);
  if (r.locucion) lines.push("\nLocución:\n" + r.locucion);
  if (r.busqueda_video) lines.push("\nBúsqueda de vídeo: " + r.busqueda_video);
  return lines.length ? lines.join("\n") : JSON.stringify(r, null, 2);
}

function openReview(stage) {
  if (!stage) return;
  currentView = "revision";
  document.querySelectorAll("#nav a").forEach(a => a.classList.remove("on"));
  $("#view-title").textContent = "✔ Revisar " + (KIND_ES[stage.kind] || stage.kind).toLowerCase();
  say("");
  const box = document.createElement("div");
  box.innerHTML = `<p class="muted">Hecho por: ${esc(stage.node_name || "—")}</p><pre class="result">${esc(resultText(stage.result))}</pre>
    <label class="fb">Comentario (obligatorio para pedir cambios o rechazar)<textarea id="rv-fb" rows="2" maxlength="4000"></textarea></label>
    <div class="vbar"><button class="act" data-d="approved">✔ Aprobar y seguir</button>
    <button class="act" data-d="revise">✎ Pedir cambios</button><button class="mini danger" data-d="rejected">Rechazar</button></div>`;
  box.querySelectorAll("button[data-d]").forEach(b => b.onclick = async () => {
    const feedback = box.querySelector("#rv-fb").value.trim();
    if (b.dataset.d !== "approved" && !feedback) { say("Escribe un comentario para pedir cambios o rechazar.", true); return; }
    box.querySelectorAll("button").forEach(x => x.disabled = true);
    try {
      await send(`/api/cluster/work/tasks/${encodeURIComponent(stage.task_id)}/review`, "POST", {decision: b.dataset.d, feedback});
      say({approved: "Aprobado. La producción continúa.", revise: "Cambios pedidos al nodo.", rejected: "Rechazado."}[b.dataset.d]);
      setTimeout(() => openView("produccion"), 1200);
    } catch (e) { say(e.message, true); box.querySelectorAll("button").forEach(x => x.disabled = false); }
  });
  $("#view-body").replaceChildren(box);
  if (!$("#view").open) $("#view").showModal();
}
