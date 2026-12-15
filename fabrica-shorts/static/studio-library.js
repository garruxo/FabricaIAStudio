// GÉNESIS · Biblioteca: personajes narradores, voces multilingües (Edge-TTS) e imágenes (Pixabay).
"use strict";

VIEWS.biblioteca = {title: "✪ Biblioteca", load: viewLibrary};

async function viewLibrary(box) {
  let lib;
  try { lib = await api("/api/studio/library"); }
  catch (e) { box.innerHTML = '<p class="muted">La biblioteca estará disponible al reiniciar GÉNESIS.</p>'; return; }
  const langOpts = Object.entries(lib.languages).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
  box.innerHTML = `
    <h3>🧍 Personajes y renders 3D creados</h3><div id="lib-chars" class="lib-grid"><p class="muted">Cargando…</p></div>
    <h3>🌐 Hecho fuera de casa</h3><div id="lib-ext"><p class="muted">Cargando…</p></div>
    <h3>☺ Personajes narradores</h3>
    <table class="vt"><tr><th>Personaje</th><th>Idioma</th><th>Voz</th><th>Estilo</th><th></th></tr>
    ${lib.characters.map(c => `<tr><td><b>${esc(c.name)}</b> <small>@${esc(c.handle)}</small></td><td>${esc(lib.languages[c.lang] || c.lang)}</td>
      <td>${esc(c.voice)} <button class="mini" data-play="${esc(c.voice)}">▶</button></td><td>${esc(c.tone)}${c.genre ? ` <small>· ${esc(c.genre)}</small>` : ""}</td>
      <td>${c.custom ? `<button class="mini danger" data-delc="${esc(c.handle)}">Borrar</button>` : ""}</td></tr>`).join("")}</table>
    <form class="newp" id="lib-newc"><input name="n" maxlength="28" required placeholder="Nombre del personaje">
      <select name="v" id="lib-newc-v" required></select>
      <input name="t" maxlength="200" required placeholder="Cómo habla (p. ej. narrador de terror, pausado)">
      <input name="g" maxlength="60" placeholder="Temática (opcional)"><button class="act">Crear personaje</button></form>
    <p class="muted">Elige el personaje al lanzar un short en Proyectos: escribe el guion con su estilo y usa su voz.</p>

    <h3>♪ Voces</h3>
    <form class="newp" id="lib-v"><select name="l"><option value="">Todos los idiomas</option>${langOpts}</select>
      <input name="t" maxlength="300" placeholder="Texto de prueba (opcional)"></form>
    <div id="lib-vlist"><p class="muted">Cargando voces…</p></div>
    <audio id="lib-audio" hidden></audio>

    <h3>▧ Imágenes</h3>
    ${lib.pixabay ? `<form class="newp" id="lib-img"><input name="q" placeholder="Buscar (en inglés da más resultados)">
      <select name="c"><option value="">Todas las categorías</option>${Object.entries(lib.image_categories).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select>
      <select name="o"><option value="vertical">Vertical</option><option value="horizontal">Horizontal</option><option value="all">Cualquiera</option></select>
      <button class="act">Buscar</button></form><div id="lib-res" class="lib-grid"></div>`
      : '<p class="muted">Falta PIXABAY_API_KEY en .env para buscar imágenes.</p>'}
    <h4>Guardadas en la biblioteca (${lib.images.length})</h4>
    <div class="lib-grid">${lib.images.map(i => `<figure><img loading="lazy" data-src="/api/studio/library/images/file/${encodeURIComponent(i.category)}/${encodeURIComponent(i.path.split("/")[1])}" alt="">
      <figcaption>${esc(i.category)}</figcaption></figure>`).join("") || '<p class="muted">Aún no hay imágenes guardadas.</p>'}</div>
    <p class="muted">Si un short no encuentra vídeo para una escena, usa una imagen guardada cuyas etiquetas encajen.</p>`;

  showCreatedCharacters(box.querySelector("#lib-chars"));
  showExternalJobs(box.querySelector("#lib-ext"));
  const audio = box.querySelector("#lib-audio");
  const play = async (voice, text) => {
    try {
      say("Generando muestra de " + voice + "…");
      const blob = await (await api(`/api/studio/library/voices/preview?voice=${encodeURIComponent(voice)}&text=${encodeURIComponent(text || "")}`, true)).blob();
      if (audio.src) URL.revokeObjectURL(audio.src);
      audio.src = URL.createObjectURL(blob); audio.play(); say("");
    } catch (e) { say(e.message, true); }
  };
  box.querySelectorAll("[data-play]").forEach(b => b.onclick = () => play(b.dataset.play));
  box.querySelectorAll("[data-delc]").forEach(b => b.onclick = async () => {
    if (!confirm("¿Borrar este personaje?")) return;
    try { await send("/api/studio/library/characters/" + encodeURIComponent(b.dataset.delc), "DELETE"); refreshView(); }
    catch (e) { say(e.message, true); }
  });

  const vf = box.querySelector("#lib-v"), vlist = box.querySelector("#lib-vlist");
  const all = (await api("/api/studio/library/voices").catch(() => ({voices: []}))).voices;
  box.querySelector("#lib-newc-v").innerHTML = all.map(v => `<option value="${esc(v.id)}">${esc(v.id)} · ${v.gender}</option>`).join("");
  const showVoices = () => {
    const list = all.filter(v => !vf.l.value || v.lang === vf.l.value);
    vlist.innerHTML = `<p class="muted">${list.length} voces${vf.l.value ? "" : " en " + new Set(all.map(v => v.locale)).size + " variantes de idioma"}.</p>
      <div class="lib-voices">${list.slice(0, 120).map(v => `<button class="mini" data-pv="${esc(v.id)}" title="${esc(v.styles.join(", "))}">▶ ${esc(v.id.replace("Neural", ""))} · ${v.gender}</button>`).join(" ")}</div>`;
    vlist.querySelectorAll("[data-pv]").forEach(b => b.onclick = () => play(b.dataset.pv, vf.t.value));
  };
  vf.l.onchange = showVoices; vf.onsubmit = e => e.preventDefault(); showVoices();

  box.querySelector("#lib-newc").onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try { await send("/api/studio/library/characters", "POST", {name: f.n.value, voice: f.v.value, tone: f.t.value, genre: f.g.value});
      say("Personaje creado."); refreshView(); }
    catch (err) { say(err.message, true); }
  };

  const loadThumbs = root => root.querySelectorAll("img[data-src]").forEach(async img => {
    try { img.src = URL.createObjectURL(await (await api(img.dataset.src, true)).blob()); } catch (e) { /* sin miniatura */ }
  });
  loadThumbs(box);
  const imf = box.querySelector("#lib-img");
  if (imf) imf.onsubmit = async e => {
    e.preventDefault();
    const res = box.querySelector("#lib-res");
    res.innerHTML = '<p class="muted">Buscando…</p>';
    try {
      const r = await api(`/api/studio/library/images/search?q=${encodeURIComponent(imf.q.value)}&category=${imf.c.value}&orientation=${imf.o.value}`);
      const cat = imf.c.value ? lib.image_categories[imf.c.value] : "varias";
      res.innerHTML = r.images.map(i => `<figure><img loading="lazy" src="${esc(i.preview)}" alt="${esc(i.tags)}">
        <figcaption>${esc(i.tags.slice(0, 40))}<br><button class="mini" data-save="${i.id}" data-url="${esc(i.url)}" data-tags="${esc(i.tags)}">Guardar</button></figcaption></figure>`).join("")
        || '<p class="muted">Sin resultados.</p>';
      res.querySelectorAll("[data-save]").forEach(b => b.onclick = async () => {
        b.disabled = true;
        try { await send("/api/studio/library/images", "POST", {id: +b.dataset.save, url: b.dataset.url, category: cat, tags: b.dataset.tags});
          b.textContent = "✓ Guardada"; }
        catch (err) { say(err.message, true); b.disabled = false; }
      });
    } catch (err) { res.innerHTML = ""; say(err.message, true); }
  };
}

// Personajes 3D que GÉNESIS ha creado (desde el chat o por los nodos), con su imagen.
async function showCreatedCharacters(grid) {
  try {
    const list = (await api("/api/studio/agent/assets?limit=60")).assets.filter(a => ["personaje3d", "render3d"].includes(a.kind) && a.file);
    grid.innerHTML = list.map(a => `<figure><a target="_blank" data-full="${esc(a.file)}"><img alt="${esc(a.title)}" data-asset="${esc(a.file)}"></a>
      <figcaption>${esc(a.title.replace(/^Personaje 3D: /, ""))}</figcaption></figure>`).join("")
      || '<p class="muted">Todavía no hay personajes. Pídelos en el chat: «crea un personaje».</p>';
    grid.querySelectorAll("img[data-asset]").forEach(async img => {
      try { const u = await agentMedia(img.dataset.asset); img.src = u; img.parentElement.href = u; } catch (e) { /* sin imagen */ }
    });
  } catch (e) { grid.innerHTML = '<p class="muted">No se pudieron cargar los personajes.</p>'; }
}

// Lo que GÉNESIS ha tenido que pedir fuera porque en casa no había medios (p. ej. imagen → 3D sin GPU).
async function showExternalJobs(el) {
  try {
    const d = await api("/api/studio/external");
    const st = {running: "en marcha", done: "hecho", error: "falló"};
    el.innerHTML = `<p class="muted">${d.activo ? "Activado: cuando en casa no hay medios, GÉNESIS usa servicios libres de fuera y lo anota aquí."
      : "Desactivado: GÉNESIS solo usa los medios de casa."}${d.clave_hf ? "" : " Sin clave de Hugging Face: cuota gratuita pequeña."}</p>`
      + (d.trabajos.length ? `<table class="vt"><tr><th>Qué</th><th>Servicio</th><th>Estado</th><th>Cuándo</th></tr>${d.trabajos.map(j =>
        `<tr><td>${esc(j.title)}</td><td>${esc(j.service || "—")}</td><td>${esc(st[j.status] || j.status)}${j.error ? ` <small>${esc(j.error)}</small>` : ""}</td><td>${when(j.created_at)}</td></tr>`).join("")}</table>`
        : '<p class="muted">Todavía no se ha usado ningún servicio externo.</p>');
  } catch (e) { el.innerHTML = '<p class="muted">Se activa al reiniciar el máster.</p>'; }
}
