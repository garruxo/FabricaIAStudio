"use strict";
// Apartado «Impresoras»: impresora normal (CUPS), impresora 3D (OctoPrint), laminado y render 3D.
// Todo lo que se lista lo detecta un nodo real; si ningún nodo lo tiene, se explica cómo conectarlo.

const FAB_ES = {print_doc: "Impresión", print_3d: "Impresión 3D", slice_3d: "Laminado", render_3d: "Render 3D"};
const FAB_ACTIONS = [
  ["render_3d", "Render 3D (vista previa)", "blender"],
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
  const [inv, jobs] = await Promise.all([api("/api/studio/printers"), api("/api/studio/fabrication/jobs")]);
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
    ${inv.printers_3d.length ? `<table class="vt"><tr><th>Nodo</th><th>Estado</th><th>Boquilla</th><th>Cama</th></tr>
      ${inv.printers_3d.map(p => `<tr><td>${esc(p.node)}</td><td>${esc(p.state)}</td><td>${p.tool_c != null ? Math.round(p.tool_c) + " °C" : "—"}</td><td>${p.bed_c != null ? Math.round(p.bed_c) + " °C" : "—"}</td></tr>`).join("")}</table>`
      : `<p class="muted">Sin impresora 3D detectada (OctoPrint).</p>`}
    <h3 class="st">◈ Modelos 3D</h3>
    <p class="muted">Laminador: ${inv.slicers.length ? inv.slicers.map(s => esc(s.node) + (s.profile ? " (perfil propio)" : " (perfil por defecto)")).join(", ") : "ninguno"} ·
      Blender: ${inv.blender.length ? inv.blender.map(b => esc(b.node)).join(", ") : "ninguno"}</p>
    <form class="newp" id="pr-3d"><input type="file" name="f" accept=".stl,.3mf,.obj,.gcode" required>
      <select name="a">${FAB_ACTIONS.map(([v, l, need]) => `<option value="${v}" ${inv[need].length ? "" : "disabled"}>${l}${inv[need].length ? "" : " · sin nodo"}</option>`).join("")}</select>
      <button class="act">Enviar</button></form>
    <h3 class="st">Trabajos</h3>
    ${jobs.jobs.length ? `<table class="vt"><tr><th>Tipo</th><th>Archivo</th><th>Nodo</th><th>Estado</th><th></th></tr>
      ${jobs.jobs.map(j => `<tr><td>${FAB_ES[j.kind] || esc(j.kind)}</td><td>${esc(j.file || "—")}${j.printer ? " → " + esc(j.printer) : ""}</td>
        <td>${esc(j.node || "—")}</td><td>${STATUS_ES[j.status] || esc(j.status)}${j.error ? `<br><small class="bad">${esc(j.error).slice(0, 160)}</small>` : ""}</td>
        <td>${j.artifact ? `<button class="mini" data-art="${esc(j.artifact.file_id)}" data-name="${esc(j.artifact.filename)}">${/\.png$/i.test(j.artifact.filename) ? "Ver" : "Descargar"}</button>` : ""}</td></tr>`).join("")}</table>`
      : `<p class="muted">Aún no hay trabajos de impresión ni 3D.</p>`}
    <div id="pr-preview"></div>
    <details class="howto"><summary>Cómo conectar impresoras y herramientas 3D</summary>
      <p>El máster corre en Docker y no ve el USB ni CUPS del equipo. Arranca el agente <b>directamente</b> en el equipo que tiene la impresora (Kali, PS4 o cualquier PC):</p>
      <pre>cd ~/GENESIS/fabrica-shorts
MASTER_API_URL=http://192.168.18.19:8080 MASTER_API_TOKEN='TU_TOKEN' NODE_NAME="Taller" python3 node_agent.py</pre>
      <p><b>Impresora normal:</b> <code>sudo apt install cups printer-driver-all</code>, <code>sudo systemctl enable --now cups</code> y añádela en <code>http://localhost:631</code>. El nodo la detecta solo.</p>
      <p><b>Impresora 3D:</b> conéctala por USB a un equipo con OctoPrint. En OctoPrint, Ajustes → API, copia la clave y arranca el agente añadiendo <code>OCTOPRINT_URL=http://IP_OCTOPRINT OCTOPRINT_API_KEY=CLAVE</code>.</p>
      <p><b>Laminar:</b> <code>sudo apt install prusa-slicer</code>. Exporta el perfil de tu impresora desde PrusaSlicer (Archivo → Exportar configuración) y añade <code>SLICER_PROFILE=/ruta/perfil.ini</code>; sin perfil se usa uno genérico que no conviene imprimir.</p>
      <p><b>Render 3D:</b> <code>sudo apt install blender</code>.</p>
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
    const action = m3d.a.value, need = FAB_ACTIONS.find(x => x[0] === action)[2];
    const node = inv[need][0];
    if (!node) return say("Ningún nodo puede hacer esa acción ahora mismo.", true);
    const printer3d = inv.printers_3d.find(p => p.connected);
    if ((action === "print_3d" || action === "slice_and_print") && !printer3d) return say("La impresora 3D no está conectada a OctoPrint.", true);
    try {
      say("Subiendo…"); const up = await uploadFile(m3d.f.files[0]);
      await send("/api/studio/fabrication/jobs", "POST", {action, file_id: up.file_id, node_id: node.node_id,
        print_node_id: printer3d ? printer3d.node_id : ""});
      say("Trabajo enviado a " + node.node + "."); refreshView();
    } catch (err) { say(err.message, true); }
  };
  box.querySelectorAll("[data-art]").forEach(b => b.onclick = async () => {
    try {
      const blob = await (await api("/api/cluster/files/" + encodeURIComponent(b.dataset.art), true)).blob();
      const url = URL.createObjectURL(blob);
      if (/\.png$/i.test(b.dataset.name)) box.querySelector("#pr-preview").innerHTML = `<img class="r3d" alt="Render del modelo" src="${url}">`;
      else { const a = document.createElement("a"); a.href = url; a.download = b.dataset.name; a.click(); }
    } catch (err) { say(err.message, true); }
  });
}

VIEWS.impresoras = {title: "🖨 Impresoras y 3D", load: viewPrinters};
