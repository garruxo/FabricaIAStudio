"""Verify the complete release against the locally trusted public key."""
import argparse
import hashlib
from pathlib import Path

from evolution_manifest import verify_manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("release", type=Path)
    parser.add_argument("public_key", type=Path)
    args = parser.parse_args()
    directory = args.release
    manifest = verify_manifest((directory / "genesis-manifest.json").read_bytes(),
                               (directory / "genesis-manifest.sig").read_bytes(), args.public_key)
    expected = {"genesis-manifest.json", "genesis-manifest.sig"}
    for package in manifest["packages"]:
        expected.add(package["file"])
        path = directory / package["file"]
        if path.is_symlink() or path.stat().st_size != package["size"]:
            raise SystemExit(f"Tamaño o tipo no válido: {path.name}")
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != package["sha256"]:
                raise SystemExit(f"SHA-256 incorrecto: {path.name}")
        print(f"Verificado: {path.name}")
    if {entry.name for entry in directory.iterdir()} != expected:
        raise SystemExit("La carpeta contiene archivos ajenos al manifiesto.")


if __name__ == "__main__":
    main()
