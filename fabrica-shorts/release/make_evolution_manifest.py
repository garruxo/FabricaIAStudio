"""Generate the signed catalog input from exact release assets."""
import argparse
import hashlib
import json
from pathlib import Path
import re

FILES = {
    "central": ("genesis-central.tar.gz", "linux", "any"),
    "master": ("genesis-master.apk", "android", "any"),
    "node": ("genesis-node.apk", "android", "any"),
    "linux-agent": ("genesis-linux-agent.tar.gz", "linux", "any"),
    "ps4-agent": ("genesis-ps4-agent.tar.gz", "linux", "x86_64"),
    "production": ("genesis-production.tar.gz", "linux", "any"),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--build", required=True, type=int)
    parser.add_argument("assets", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", args.tag) or not re.fullmatch(r"[a-f0-9]{40}", args.commit):
        parser.error("Se requiere etiqueta estable y revisión Git completa.")
    if not 3 < args.build <= 2100000000:
        parser.error("El número de compilación debe superar 3.")
    packages = []
    for component, (filename, system, arch) in FILES.items():
        path = args.assets / filename
        if not path.exists():
            continue
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        packages.append({"component":component,"file":filename,"os":system,"arch":arch,
                         "build":args.build,"size":path.stat().st_size,"sha256":digest})
    if not packages:
        parser.error("No hay paquetes.")
    (args.assets / "genesis-manifest.json").write_text(json.dumps({
        "schema":1,"channel":"stable","tag":args.tag,"commit":args.commit,"packages":packages
    }, sort_keys=True, separators=(",",":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
