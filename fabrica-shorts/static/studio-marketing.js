// GÉNESIS · Sala de marketing y redes: borradores por plataforma → aprobar → publicar (o paquete para subir a mano).
"use strict";

VIEWS.marketing = {title: "📣 Marketing y redes", load: viewMarketing};
const MK_STATUS = {draft: "Borrador", approved: "Aprobado", publishing: "Publicando…", published: "Publicado", failed: "Error"};
const MK_PRIV = {private: "Privado", unlisted: "Oculto", public: "Público"};

async function viewMarketing(box) {
  let mk;
  try { mk = await api("/api/studio/marketing"); }
  catch (e) { box.innerHTML = '<p class="muted">La sala de marketing estará disponible al reiniciar GÉNESIS.</p>'; return; }
  const yt = mk.accounts.youtube;
  const redirect = location.origin.replace(/\/\/[^/:]+/, "//localhost") + "/api/studio/marketing/youtube/callback";
  box.innerHTML = `
    <p class="muted">Nada se publica sin tu aprobación: GÉNESIS prepara el borrador, tú lo revisas, lo apruebas y pulsas «Publicar».</p>
    <h3>Cuentas</h3>
    <table class="vt"><tr><th>Plataforma</th><th>Estado</th><th></th></tr>
      <tr><td><b>YouTube Shorts</b></td><td>${yt.connected ? `<span class="st ok">Conectado · ${esc(yt.channel)}</span>` : yt.configured ? "Listo para conectar" : "Sin configurar"}</td>
        <td>${yt.connected ? '<button class="mini danger" id="mk-ytoff">Desconectar</button>' : yt.configured ? '<button class="act" id="mk-yton">Conectar canal</button>' : ""}</td></tr>
      ${["tiktok", "instagram", "facebook"].map(p => `<tr><td><b>${esc(mk.platforms[p])}</b></td><td>Paquete para subir a mano</td><td><small>${esc(mk.help[p])}</small></td></tr>`).join("")}
    </table>
    ${yt.connected ? "" : `<details class="howto" ${yt.configured ? "" : "open"}><summary>Configurar YouTube (una sola vez)</summary>
      <p>${esc(mk.help.youtube)}</p><p>URI de redirección: <code>${esc(redirect)}</code></p>
      <form class="newp" id="mk-ytc"><input name="id" required placeholder="ID de cliente (….apps.googleusercontent.com)">
        <input name="sec" required type="password" placeholder="Secreto de cliente"><button class="act">Guardar</button></form>
      <p class="muted">Se guardan solo en este equipo. La conexión se abre en el navegador (Google no deja iniciar sesión dentro de la ventana de GÉNESIS).</p></details>`}
    <h3>Preparar publicación</h3>
    ${mk.videos.length ? `<form class="newp" id="mk-new"><select name="w">${mk.videos.map(v => `<option value="${esc(v.id)}">${esc(v.topic.slice(0, 70))}</option>`).join("")}</select>
      ${Object.entries(mk.platforms).map(([k, l]) => `<label><input type="checkbox" name="p" value="${k}" ${k === "youtube" || k === "tiktok" ? "checked" : ""}> ${esc(l)}</label>`).join(" ")}
      <button class="act">Crear borradores</button></form>` : '<p class="muted">Aún no hay vídeos terminados.</p>'}
    <h3>Borradores y publicaciones</h3>
    ${mk.posts.length ? mk.posts.map(p => `<form class="mk-post newp" data-id="${esc(p.id)}">
      <b>${esc(mk.platforms[p.platform])}</b> · <span class="st ${p.status === "published" ? "ok" : p.status === "failed" ? "off" : ""}">${MK_STATUS[p.status] || esc(p.status)}</span>
      ${p.result ? ` · <a href="${esc(JSON.parse(p.result).url)}" target="_blank" rel="noopener">ver publicación</a>` : ""}
      ${p.error ? `<br><small class="bad">${esc(p.error)}</small>` : ""}
      <input name="t" maxlength="100" value="${esc(p.title)}" ${p.status === "published" ? "disabled" : ""}>
      <textarea name="d" rows="3" maxlength="4900" ${p.status === "published" ? "disabled" : ""}>${esc(p.description)}</textarea>
      <input name="h" maxlength="500" value="${esc(p.hashtags)}" ${p.status === "published" ? "disabled" : ""}>
      ${p.platform === "youtube" ? `<select name="pv" ${p.status === "published" ? "disabled" : ""}>${Object.entries(MK_PRIV).map(([k, l]) => `<option value="${k}" ${p.privacy === k ? "selected" : ""}>${l}</option>`).join("")}</select>` : ""}
      <div>${p.status === "published" ? "" : `<button type="button" class="mini" data-save>Guardar cambios</button>
        ${p.status === "draft" ? '<button type="button" class="mini" data-ok>Aprobar</button>' : ""}
        ${p.status === "approved" && p.platform === "youtube" ? '<button type="button" class="act" data-pub>Publicar</button>' : ""}`}
        <button type="button" class="mini" data-pkg>Descargar paquete</button>
        ${p.status === "published" ? "" : '<button type="button" class="mini danger" data-del>Borrar</button>'}</div></form>`).join("")
      : '<p class="muted">Aún no hay borradores.</p>'}`;

  const yton = box.querySelector("#mk-yton");
  if (yton) yton.onclick = async () => {
    try { const r = await api("/api/studio/marketing/youtube/connect");
      window.open(r.url, "_blank");
      say("Si no se abre, copia este enlace en Firefox: " + r.url); }
    catch (e) { say(e.message, true); }
  };
  const ytoff = box.querySelector("#mk-ytoff");
  if (ytoff) ytoff.onclick = async () => { await send("/api/studio/marketing/youtube/disconnect", "POST"); refreshView(); };
  const ytc = box.querySelector("#mk-ytc");
  if (ytc) ytc.onsubmit = async e => {
    e.preventDefault();
    try { await send("/api/studio/marketing/youtube/client", "POST", {client_id: ytc.id.value.trim(), client_secret: ytc.sec.value.trim(), redirect_uri: redirect});
      say("Guardado. Ahora pulsa «Conectar canal»."); refreshView(); }
    catch (err) { say(err.message, true); }
  };
  const nf = box.querySelector("#mk-new");
  if (nf) nf.onsubmit = async e => {
    e.preventDefault();
    const platforms = [...nf.querySelectorAll("input[name=p]:checked")].map(i => i.value);
    try { await send("/api/studio/marketing/drafts", "POST", {workflow_id: nf.w.value, platforms}); say("Borradores creados: revísalos abajo."); refreshView(); }
    catch (err) { say(err.message, true); }
  };
  box.querySelectorAll("form.mk-post").forEach(f => {
    const id = encodeURIComponent(f.dataset.id), url = "/api/studio/marketing/posts/" + id;
    const save = () => send(url, "PUT", {title: f.t.value, description: f.d.value, hashtags: f.h.value, privacy: f.pv ? f.pv.value : "private"});
    f.querySelector("[data-save]")?.addEventListener("click", async () => { try { await save(); say("Guardado (vuelve a borrador hasta que lo apruebes)."); refreshView(); } catch (e) { say(e.message, true); } });
    f.querySelector("[data-ok]")?.addEventListener("click", async () => { try { await save(); await send(url + "/approve", "POST"); say("Aprobado."); refreshView(); } catch (e) { say(e.message, true); } });
    f.querySelector("[data-pub]")?.addEventListener("click", async () => {
      if (!confirm(`¿Publicar en YouTube ahora como «${MK_PRIV[f.pv.value]}»?`)) return;
      try { await send(url + "/publish", "POST"); say("Publicando en YouTube…"); refreshView(); } catch (e) { say(e.message, true); }
    });
    f.querySelector("[data-del]")?.addEventListener("click", async () => { if (!confirm("¿Borrar este borrador?")) return; try { await send(url, "DELETE"); refreshView(); } catch (e) { say(e.message, true); } });
    f.querySelector("[data-pkg]").addEventListener("click", async () => {
      try { const blob = await (await api(url + "/package", true)).blob();
        const a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(blob), download: "paquete.zip"}); a.click(); }
      catch (e) { say(e.message, true); }
    });
  });
}
