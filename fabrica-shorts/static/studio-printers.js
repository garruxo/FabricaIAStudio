"use strict";
// Apartado «Impresoras»: impresora normal (CUPS), impresora 3D (FlashForge Adventurer 5M u OctoPrint),
// diseño de piezas desde texto, laminado y render 3D (imagen o vídeo de 360°).
// Todo lo que se lista lo detecta un nodo real; si ningún nodo lo tiene, se explica cómo conectarlo.

const FAB_ES = {print_doc: "Impresión", print_3d: "Impresión 3D", slice_3d: "Laminado", render_3d: "Render 3D",
  model_3d: "Diseño 3D (IA)", print_3d_control: "Control impresora"};
const CTRL_ES = {pause: "Pausar", continue: "Reanudar", cancel: "Cancelar"};
const FAB_ACTIONS = [
  ["render_3d", "Render 3D (imagen)", "blender"],
  ["render_3d_video", "Render 3D (vídeo 360°)", "blender"],
  ["slice_3d", "Laminar a G-code", "slicers"],
  ["slice_and_print", "Laminar e imprimir", "slicers"],
  ["print_3d", "Imprimir G-code", "printers_3d"],
];

async function uploadFile(file) {
  const r = await fetch("/api/studio/upload?filename=" + encodeURIComponent(file.name),
    {method: "POST", headers: {Authorization: "Bearer " + token}, body: file});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Error " + r.status);
  return d;
}

const opts = (list, label) => list.map(x => `<option value="${esc(x.value)}">${esc(label(x))}</option>`).join("");

async function viewPrinters(box) {
  const [inv, jobs, lib] = await Promise.all([api("/api/studio/printers"), api("/api/studio/fabrication/jobs"),
    api("/api/studio/fabrication/library").catch(() => null)]);
  const libItems = lib ? Object.entries(lib.library) : [];
  const none = inv.reporting.length === 0;
  box.innerHTML = `
    ${none ? `<p class="warn">Ningún nodo conectado informa todavía de impresoras ni herramientas 3D. Hay que arrancar el agente nuevo en el equipo que tiene la impresora (abajo, «Cómo conectar»).</p>`
           : `<p class="muted">Nodos que informan: ${inv.reporting.map(esc).join(", ")}.</p>`}
    <h3 class="st">🖨 Impresora normal</h3>
    ${inv.cups.length ? `<table class="vt"><tr><th>Impresora</th><th>Nodo</th><th>Estado</th></tr>
      ${inv.cups.map(p => `<tr><td>${esc(p.name)}${p.default ? " · predeterminada" : ""}</td><td>${esc(p.node)}</td><td>${esc(p.state)}</td></tr>`).join("")}</table>
      <form class="newp" id="pr-doc"><input type="file" name="f" accept=".pdf,.png,.jpg,.jpeg,.txt" required>
        <select name="p">${opts(inv.cups.map(p => ({value: p.node_id + "|" + p.name, ...p})), p => p.name + " · " + p.node)}</select>
        <input type="number" name="c" min="1" max="20" value="1" title="Copias">
        <button class="act">Imprimir</button></form>`
      : `<p class="muted">Sin impresoras normales detectadas (CUPS).</p>`}
    <h3 class="st">⬢ Impresora 3D</h3>
    ${inv.printers_3d.length ? `<table class="vt"><tr><th>Impresora</th><th>Estado</th><th>Boquilla</th><th>Cama</th><th>Progreso</th><th></th></tr>
      ${inv.printers_3d.map(p => `<tr><td>${esc(p.model || "Impresora 3D")} · ${esc(p.node)}</td><td>${esc(p.state)}</td>
        <td>${p.tool_c != null ? Math.round(p.tool_c) + " °C" : "—"}</td><td>${p.bed_c != null ? Math.round(p.bed_c) + " °C" : "—"}</td>
        <td>${p.connected && p.idle === false ? `${p.progress ?? 0}%${p.file ? " · " + esc(p.file) : ""}${p.remaining_s ? " · quedan " + Math.round(p.remaining_s / 60) + " min" : ""}` : "—"}</td>
        <td>${p.connected && p.idle === false ? ["pause", "continue", "cancel"].map(c => `<button class="mini" data-ctl="${c}" data-node="${esc(p.node_id)}">${CTRL_ES[c]}</button>`).join(" ") : ""}</td></tr>`).join("")}</table>`
      : `<p class="muted">Sin impresora 3D conectada todavía (FlashForge Adventurer 5M: ver «Cómo conectar»).</p>`}
    <h3 class="st">✎ Diseñar pieza con IA</h3>
    ${inv.openscad.length ? `<form class="newp" id="pr-gen"><textarea name="t" rows="2" maxlength="1500" required
        placeholder="Ej.: soporte para móvil de escritorio, 80 mm de ancho, inclinado 60°"></textarea>
      <button class="act">Diseñar</button></form>
      <p class="muted">La IA escribe el modelo (OpenSCAD) para la Adventurer 5M: un color, máx. 220×220×220 mm. Luego lo revisas, lo laminas y decides si imprimir.</p>`
      : `<p class="muted">Ningún nodo tiene OpenSCAD + IA local para diseñar piezas (ver «Cómo conectar»).</p>`}
    <h3 class="st">▤ Biblioteca de modelos base</h3>
    ${!lib ? '<p class="muted">La biblioteca estará disponible al reiniciar GÉNESIS.</p>' : inv.openscad.length ? `<form class="newp" id="pr-lib">
      <select name="m">${libItems.map(([k, v]) => `<option value="${esc(k)}">${esc(v.title)}</option>`).join("")}</select>
      <span id="pr-lib-p"></span><button class="act">Generar STL</button></form><p class="muted" id="pr-lib-u"></p>`
      : '<p class="muted">Hace falta un nodo con OpenSCAD.</p>'}
    <h3 class="st">◈ Modelos 3D</h3>
    <p class="muted">Laminador: ${inv.slicers.length ? inv.slicers.map(s => esc(s.node) + (s.profile ? " (perfil propio)" : " (perfil por defecto)")).join(", ") : "ninguno"} ·
      Blender: ${inv.blender.length ? inv.blender.map(b => esc(b.node)).join(", ") : "ninguno"}</p>
    <form class="newp" id="pr-3d"><input type="file" name="f" accept=".stl,.3mf,.obj,.gcode" required>
      <select name="a">${FAB_ACTIONS.map(([v, l, need]) => `<option value="${v}" ${inv[need].length ? "" : "disabled"}>${l}${inv[need].length ? "" : " · sin nodo"}</option>`).join("")}</select>
      <select name="mat" title="Material">${["PLA", "PETG", "TPU"].map(m => `<option>${m}</option>`).join("")}</select>
      <select name="q" title="Calidad"><option value="borrador">Borrador 0,28</option><option value="estandar" selected>Estándar 0,20</option><option value="fino">Fino 0,12</option></select>
      <select name="inf" title="Relleno"><option value="0">Relleno 15 %</option>${[10, 20, 30, 50, 100].map(v => `<option value="${v}">Relleno ${v} %</option>`).join("")}</select>
      <label title="Soportes automáticos para voladizos de más de 50°"><input type="checkbox" name="sup"> Soportes</label>
      <select name="brim" title="Borde de adherencia"><option value="0">Sin borde</option><option value="5">Borde 5 mm</option><option value="8">Borde 8 mm</option></select>
      <button class="act">Enviar</button></form>
      <p class="muted">Material, calidad, relleno, soportes y borde se aplican al laminar. Son ajustes base seguros para la Adventurer 5M: afínalos tras la primera impresión de cada material.</p>
    <h3 class="st">Trabajos</h3>
    ${jobs.jobs.length ? `<table class="vt"><tr><th>Tipo</th><th>Archivo</th><th>Nodo</th><th>Estado</th><th></th></tr>
      ${jobs.jobs.map(j => `<tr><td>${FAB_ES[j.kind] || esc(j.kind)}</td><td>${esc(j.file || "—")}${j.printer ? " → " + esc(j.printer) : ""}</td>
        <td>${esc(j.node || "—")}</td><td>${STATUS_ES[j.status] || esc(j.status)}${j.error ? `<br><small class="bad">${esc(j.error).slice(0, 160)}</small>` : ""}</td>
        <td>${j.artifact ? `<button class="mini" data-art="${esc(j.artifact.file_id)}" data-name="${esc(j.artifact.filename)}">${/\.(png|mp4)$/i.test(j.artifact.filename) ? "Ver" : "Descargar"}</button>` : ""}</td></tr>`).join("")}</table>`
      : `<p class="muted">Aún no hay trabajos de impresión ni 3D.</p>`}
    <div id="pr-preview"></div>
    <details class="howto"><summary>Cómo conectar impresoras y herramientas 3D</summary>
      <p>El máster corre en Docker y no ve el USB ni CUPS del equipo. Arranca el agente <b>directamente</b> en el equipo que tiene la impresora (Kali, PS4 o cualquier PC):</p>
      <pre>cd ~/GENESIS/fabrica-shorts
MASTER_API_URL=http://192.168.18.19:8080 MASTER_API_TOKEN='TU_TOKEN' NODE_NAME="Taller" python3 node_agent.py</pre>
      <p><b>Impresora normal:</b> <code>sudo apt install cups printer-driver-all</code>, <code>sudo systemctl enable --now cups</code> y añádela en <code>http://localhost:631</code>. El nodo la detecta solo.</p>
      <p><b>FlashForge Adventurer 5M (por Wi-Fi o cable de red, sin USB):</b> en la pantalla de la impresora activa <i>Ajustes → Red → modo solo LAN</i> y apunta su IP, el número de serie y el «check code». Arranca el agente añadiendo
        <code>FLASHFORGE_IP=192.168.18.X FLASHFORGE_SERIAL=SN... FLASHFORGE_CHECK_CODE=xxxxxxxx</code>. El panel mostrará temperaturas, progreso y botones de pausa/cancelar.</p>
      <p><b>Otra impresora 3D por USB:</b> con OctoPrint, añade <code>OCTOPRINT_URL=http://IP_OCTOPRINT OCTOPRINT_API_KEY=CLAVE</code>.</p>
      <p><b>Laminar:</b> <code>sudo apt install prusa-slicer</code>. Sin perfil propio se usa el perfil base PLA de la Adventurer 5M (vigila la primera impresión). Para uno afinado: <code>SLICER_PROFILE=/ruta/perfil.ini</code>.</p>
      <p><b>Diseñar piezas con IA:</b> <code>sudo apt install openscad</code> en un nodo con Ollama.</p>
      <p><b>Render 3D (imagen y vídeo 360°):</b> <code>sudo apt install blender</code>.</p>
    </details>`;

  const doc = box.querySelector("#pr-doc");
  if (doc) doc.onsubmit = async e => {
    e.preventDefault();
    const [node_id, printer] = doc.p.value.split("|");
    try {
      say("Subiendo…"); const up = await uploadFile(doc.f.files[0]);
      await send("/api/studio/fabrication/jobs", "POST", {action: "print_doc", file_id: up.file_id, node_id, printer, copies: +doc.c.value || 1});
      say("Enviado a " + printer + "."); refreshView();
    } catch (err) { say(err.message, true); }
  };
  const m3d = box.querySelector("#pr-3d");
  m3d.onsubmit = async e => {
    e.preventDefault();
    const choice = m3d.a.value, need = FAB_ACTIONS.find(x => x[0] === choice)[2];
    const action = choice === "render_3d_video" ? "render_3d" : choice;
    const node = inv[need][0];
    if (!node) return say("Ningún nodo puede hacer esa acción ahora mismo.", true);
    const printer3d = inv.printers_3d.find(p => p.connected);
    if ((action === "print_3d" || action === "slice_and_print") && !printer3d) return say("La impresora 3D no está conectada.", true);
    if ((action === "print_3d" || action === "slice_and_print") && printer3d.idle === false) return say("La impresora 3D está ocupada: " + printer3d.state, true);
    try {
      say("Subiendo…"); const up = await uploadFile(m3d.f.files[0]);
      await send("/api/studio/fabrication/jobs", "POST", {action, file_id: up.file_id, node_id: node.node_id,
        print_node_id: printer3d ? printer3d.node_id : "", turntable: choice === "render_3d_video",
        material: m3d.mat.value, quality: m3d.q.value, infill: +m3d.inf.value, supports: m3d.sup.checked, brim: +m3d.brim.value});
      say("Trabajo enviado a " + node.node + "."); refreshView();
    } catch (err) { say(err.message, true); }
  };
  const libf = box.querySelector("#pr-lib");
  if (libf) {
    const showParams = () => {
      const item = lib.library[libf.m.value];
      box.querySelector("#pr-lib-u").textContent = item.use;
      box.querySelector("#pr-lib-p").innerHTML = Object.entries(item.params).map(([k, p]) =>
        `<label title="${esc(p.label)}">${esc(k.replace(/_/g, " "))} <input type="number" name="p_${esc(k)}" value="${p.default}" min="${p.min}" max="${p.max}" step="any" style="width:5em"></label>`).join(" ");
    };
    libf.m.onchange = showParams; showParams();
    libf.onsubmit = async e => {
      e.preventDefault();
      const params = {};
      libf.querySelectorAll("input[name^=p_]").forEach(i => params[i.name.slice(2)] = +i.value);
      try {
        await send("/api/studio/fabrication/jobs", "POST", {action: "model_3d", node_id: inv.openscad[0].node_id, library: libf.m.value, params});
        say("Generando " + lib.library[libf.m.value].title + " en " + inv.openscad[0].node + ". Luego descarga el STL y lamínalo."); refreshView();
      } catch (err) { say(err.message, true); }
    };
  }
  const gen = box.querySelector("#pr-gen");
  if (gen) gen.onsubmit = async e => {
    e.preventDefault();
    try {
      await send("/api/studio/fabrication/jobs", "POST", {action: "model_3d", node_id: inv.openscad[0].node_id, prompt: gen.t.value});
      say("Diseño encargado a " + inv.openscad[0].node + ". Cuando termine, descarga el STL y súbelo para vista previa o laminado."); refreshView();
    } catch (err) { say(err.message, true); }
  };
  box.querySelectorAll("[data-ctl]").forEach(b => b.onclick = async () => {
    if (b.dataset.ctl === "cancel" && !confirm("¿Cancelar la impresión 3D en curso?")) return;
    try {
      await send("/api/studio/fabrication/jobs", "POST", {action: "print_3d_control", node_id: b.dataset.node, control: b.dataset.ctl});
      say(CTRL_ES[b.dataset.ctl] + ": orden enviada."); refreshView();
    } catch (err) { say(err.message, true); }
  });
  box.querySelectorAll("[data-art]").forEach(b => b.onclick = async () => {
    try {
      const blob = await (await api("/api/cluster/files/" + encodeURIComponent(b.dataset.art), true)).blob();
      const url = URL.createObjectURL(blob);
      if (/\.png$/i.test(b.dataset.name)) box.querySelector("#pr-preview").innerHTML = `<img class="r3d" alt="Render del modelo" src="${url}">`;
      else if (/\.mp4$/i.test(b.dataset.name)) box.querySelector("#pr-preview").innerHTML = `<video class="r3d" src="${url}" controls autoplay loop muted></video>`;
      else { const a = document.createElement("a"); a.href = url; a.download = b.dataset.name; a.click(); }
    } catch (err) { say(err.message, true); }
  });
}

VIEWS.impresoras = {title: "🖨 Impresoras y 3D", load: viewPrinters};

// Apartado «Agentes»: quién hace qué y las reglas de trabajo comunes (sale de agent_roles.py).
async function viewAgents(box) {
  const d = await api("/api/studio/agents");
  box.innerHTML = `<h3 class="st">Protocolo de todos los agentes</h3>
    <ol>${d.protocol.map(r => `<li>${esc(r)}</li>`).join("")}</ol>
    <h3 class="st">Roles</h3>
    <table class="vt"><tr><th>Rol</th><th>Qué hace</th><th>Tareas</th><th>Reglas</th></tr>
    ${Object.values(d.roles).map(r => `<tr><td>${esc(r.label)}</td><td>${esc(r.does)}</td>
      <td>${r.tasks.map(t => esc(FAB_ES[t] || t)).join(", ")}</td><td>${r.rules.map(esc).join("<br>")}</td></tr>`).join("")}</table>`;
}

VIEWS.agentes = {title: "⚑ Agentes: roles y reglas", load: viewAgents};
