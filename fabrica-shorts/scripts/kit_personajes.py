#!/usr/bin/env python3
"""Descarga y prepara el kit de personajes 3D CC0 de GÉNESIS (se ejecuta en una máquina con Blender).

    python3 scripts/kit_personajes.py                  # descarga lo que falte y convierte todo
    python3 scripts/kit_personajes.py --solo pirata,yeti
    python3 scripts/kit_personajes.py --fuentes /ruta/zips   # reutiliza zips ya bajados

Resultado: salida/biblioteca/personajes-3d/<estilo>/<id>.glb + <id>.png (miniatura) y catalogo.json con
el rig, las animaciones y las partes de color de cada uno. Todo CC0: se guarda autor y web de cada pack.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import character_kit as kit  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (GENESIS kit de personajes)"}
BLENDER_TIMEOUT = 600


def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def fetch(op, url: str, data: bytes | None = None, headers: dict | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    with op.open(req, timeout=120) as r:
        return r.read()


def download_kenney(slug: str) -> bytes:
    op = opener()
    page = f"https://kenney.nl/assets/{slug}"
    fetch(op, page)
    link = json.loads(fetch(op, "https://kenney.nl/download-link/" + f"assets/{slug}".encode().hex(), headers={"Referer": page}))
    return fetch(op, link["url"], headers={"Referer": page})


def download_itch(game: str) -> bytes:
    """itch.io gratis: pide el enlace de descarga, lee la página y pide el archivo (como el botón «No thanks»)."""
    user, slug = game.split("/")
    base, op = f"https://{user}.itch.io/{slug}", opener()
    url = json.loads(fetch(op, base + "/download_url", data=b""))["url"]
    html = fetch(op, url).decode("utf-8", "replace")
    upload = html.split('data-upload_id="')[1].split('"')[0]
    csrf = html.split('name="csrf_token" value="')[1].split('"')[0]
    key = url.rsplit("/download/", 1)[1]
    res = json.loads(fetch(op, f"{base}/file/{upload}?source=game_download&key={key}",
                           data=urllib.parse.urlencode({"csrf_token": csrf}).encode()))
    return fetch(op, res["url"])


def ensure_source(name: str, cache: Path) -> Path:
    """Zip de la fuente descomprimido en cache/<fuente>/. Devuelve la carpeta base del pack."""
    src = kit.SOURCES[name]
    out = cache / name
    if not out.exists():
        zip_path = cache / f"{name}.zip"
        if not zip_path.exists():
            print(f"  descargando {src['pack']} ({src['autor']}, CC0)…", flush=True)
            if "zip" in src:
                body = fetch(opener(), src["zip"])
            elif "itch" in src:
                body = download_itch(src["itch"])
            else:
                body = download_kenney(src["kenney"])
            zip_path.write_bytes(body)
        with zipfile.ZipFile(zip_path) as z:
            for member in z.namelist():   # nada fuera de la carpeta de destino
                target = (out / member).resolve()
                if out.resolve() not in target.parents and target != out.resolve():
                    raise RuntimeError(f"Ruta sospechosa en {zip_path.name}: {member}")
            z.extractall(out)
    base = next((p for p in out.rglob(src["base"]) if p.is_dir()), None) if src["base"] else out
    if not base:
        raise RuntimeError(f"No encuentro la carpeta {src['base']} en {out}")
    return base


def convert(entry: dict, base: Path, blender: str) -> dict:
    folder = kit.KIT_DIR / entry["estilo"]
    folder.mkdir(parents=True, exist_ok=True)
    glb, png, meta = folder / f"{entry['id']}.glb", folder / f"{entry['id']}.png", folder / f"{entry['id']}.json"
    textures = next((str(p) for p in (base / "Textures", base / "texture", base / "Textures") if p.is_dir()), "-")
    anims = [str(base / a) for a in kit.KAYKIT_ANIMS] if entry["fuente"].startswith("kaykit") else []
    cmd = [blender, "-b", "--factory-startup", "-P", str(HERE / "character_blender.py"), "--", "convert",
           str(base / entry["archivo"]), str(glb), str(meta), str(png), str(entry["altura"]), textures, *anims]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=BLENDER_TIMEOUT)
    if done.returncode or not glb.is_file() or not meta.is_file():
        raise RuntimeError((done.stderr or done.stdout)[-600:])
    info = json.loads(meta.read_text(encoding="utf-8"))
    meta.unlink()
    src = kit.SOURCES[entry["fuente"]]
    rel = lambda p: str(p.relative_to(kit.KIT_DIR))  # noqa: E731
    return {**entry, **info, "listo": True, "glb": rel(glb), "miniatura": rel(png), "kb": glb.stat().st_size // 1024,
            "licencia": "CC0 1.0", "autor": src["autor"], "pack": src["pack"], "web": src["web"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--solo", default="", help="ids separados por comas")
    ap.add_argument("--fuentes", default="", help="carpeta de caché con los zips/descomprimidos")
    ap.add_argument("--blender", default=shutil.which("blender") or "blender")
    a = ap.parse_args()
    cache = Path(a.fuentes) if a.fuentes else kit.KIT_DIR / "_fuentes"
    cache.mkdir(parents=True, exist_ok=True)
    wanted = {x.strip() for x in a.solo.split(",") if x.strip()}
    old = {c["id"]: c for c in kit.catalog() if c.get("listo")}
    done, errors = dict(old), {}
    for entry in kit.KIT:
        if wanted and entry["id"] not in wanted:
            continue
        t0 = time.time()
        try:
            base = ensure_source(entry["fuente"], cache)
            done[entry["id"]] = convert(entry, base, a.blender)
            print(f"✓ {entry['id']:<22} {entry['estilo']:<9} {len(done[entry['id']]['animaciones']):>3} anim · {time.time() - t0:4.0f} s", flush=True)
        except Exception as exc:  # seguir con el resto; se informa al final
            errors[entry["id"]] = str(exc)[-300:]
            print(f"✗ {entry['id']}: {str(exc)[-200:]}", flush=True)
    order = [e["id"] for e in kit.KIT]
    items = [done[i] for i in order if i in done]
    kit.CATALOG.write_text(json.dumps({"version": 1, "generado": time.strftime("%Y-%m-%d %H:%M"), "estilos": kit.STYLES,
                                       "personajes": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nKit: {len(items)} personajes listos en {kit.KIT_DIR} · errores: {len(errors)}")
    for k, v in errors.items():
        print(f"  {k}: {v}")
    return 1 if errors and not items else 0


if __name__ == "__main__":
    sys.exit(main())
