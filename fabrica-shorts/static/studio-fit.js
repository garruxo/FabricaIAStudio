// Ajuste del panel a la pantalla: escala automática según el tamaño de la ventana, o una fija elegida en Ajustes.
// El panel está diseñado para 1600×900; en pantallas más pequeñas se reduce para que no se corte nada.
(() => {
  const KEY = "genesis-studio-zoom", DESIGN_W = 1600, DESIGN_H = 900, MIN = 0.6, MAX = 1.3;
  const clamp = v => Math.min(MAX, Math.max(MIN, v));
  const recommended = () => clamp(Math.floor(Math.min(innerWidth / DESIGN_W, innerHeight / DESIGN_H) * 20) / 20);
  const mode = () => localStorage.getItem(KEY) || "auto";
  function apply() {
    const m = mode(), z = m === "auto" ? recommended() : clamp(parseFloat(m) || 1);
    const root = document.documentElement;
    const set = v => { root.style.setProperty("--z", v); root.style.zoom = v; };
    set(z);
    // Si la barra de arriba no cabe: primero versión compacta de las pestañas y, en automático, algo menos de escala.
    const top = document.querySelector(".top");
    if (top) {
      const over = () => top.scrollWidth > top.clientWidth + 1;
      root.classList.remove("compact");
      if (over()) root.classList.add("compact");
      let v = z;
      while (m === "auto" && over() && v > MIN) { v = Math.round((v - 0.05) * 100) / 100; set(v); }
    }
    window.dispatchEvent(new Event("genesis-zoom"));
  }
  window.genesisFit = {
    mode, recommended, apply,
    current: () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--z")) || 1,
    set(value) { value === "auto" ? localStorage.removeItem(KEY) : localStorage.setItem(KEY, String(value)); apply(); },
  };
  let timer;
  addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(() => mode() === "auto" && apply(), 150); });
  apply();
  document.addEventListener("DOMContentLoaded", apply);
})();
