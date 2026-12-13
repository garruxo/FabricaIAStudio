#!/usr/bin/env bash
# Run only on the local Kali signing machine.
set -euo pipefail
umask 077

if [[ $# != 5 ]]; then
    echo "Uso: $0 RUN_ID TAG CANDIDATOS SALIDA SDK_BUILD_TOOLS" >&2
    exit 2
fi
run_id=$1 tag=$2 candidates=$(realpath "$3") output=$(realpath -m "$4") sdk=$(realpath "$5")
[[ "$run_id" =~ ^[0-9]+$ && "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ -d "$candidates" && ! -e "$output" ]]
repo=$(git rev-parse --show-toplevel)
keys="${XDG_DATA_HOME:-$HOME/.local/share}/genesis-signing"
public="$keys/public/evolution-public.pem"
private="$keys/private/evolution-rsa.pem"
test -r "$public" && test -r "$private"

commit=$(git -C "$repo" rev-parse "refs/tags/$tag^{commit}")
run=$(gh run view "$run_id" --repo garruxo/FabricaIAStudio --json headSha,workflowName,conclusion)
jq -e --arg sha "$commit" '.headSha == $sha and .conclusion == "success" and
    .workflowName == "GENESIS EVOLUTION unsigned candidates"' <<<"$run" >/dev/null
mapfile -t record < "$candidates/candidate.txt"
[[ ${#record[@]} = 3 && "${record[0]}" = "$tag" && "${record[1]}" = "$commit" && "${record[2]}" =~ ^[0-9]+$ ]]
build=${record[2]}
# Enforce the expected filenames before sha256sum reads paths from the candidate.
hashes="$candidates/SHA256SUMS"
test "$(wc -l < "$hashes")" -ge 2
grep -Eq "  candidate\.txt$" "$hashes"
if grep -Ev '^[a-f0-9]{64}  (candidate\.txt|genesis-(central|production|linux-agent|ps4-agent)\.tar\.gz|genesis-(master|node)-unsigned\.apk)$' "$hashes"; then
    echo "La lista contiene rutas inesperadas." >&2
    exit 1
fi
(cd "$candidates" && sha256sum --strict -c SHA256SUMS)
mkdir "$output"
trap 'echo "Firma incompleta. Revisa la salida y usa una carpeta nueva al repetir." >&2' ERR

for component in central production linux-agent ps4-agent master node; do
    if [[ "$component" = master || "$component" = node ]]; then
        filename="genesis-$component-unsigned.apk"
    else
        filename="genesis-$component.tar.gz"
    fi
    grep -Fq "  $filename" "$hashes" || continue
    test -f "$candidates/$filename" && test ! -L "$candidates/$filename"
    if [[ "$component" != master && "$component" != node ]]; then
        install -m 600 "$candidates/$filename" "$output/$filename"
        continue
    fi
    apk="$output/genesis-$component.apk"
    package=com.fabrica.masterstudio
    [[ "$component" != node ]] || package=com.fabrica.genesisnode
    badging=$("$sdk/aapt" dump badging "$candidates/$filename")
    [[ "$badging" == *"package: name='$package' versionCode='$build'"* ]]
    unzip -p "$candidates/$filename" assets/evolution-public.pem | cmp -- "$public" -
    git -C "$repo" show "$commit:fabrica-shorts/release/keys/evolution-public.pem" | cmp -- "$public" -
    # apksigner prompts for passwords locally. Nothing is passed in argv or placed in CI.
    alias=$(cat "$keys/public/$component.alias")
    "$sdk/apksigner" sign --ks "$keys/private/$component.p12" --ks-key-alias "$alias" \
        --v4-signing-enabled false --out "$apk" "$candidates/$filename"
    actual=$("$sdk/apksigner" verify --print-certs "$apk" |
        awk '/^Signer #[0-9]+ certificate SHA-256 digest:/ {print tolower($NF)}')
    expected=$(openssl x509 -in "$keys/public/$component-cert.pem" -noout -fingerprint -sha256 |
        cut -d= -f2 | tr -d ':' | tr '[:upper:]' '[:lower:]')
    [[ -n "$actual" && "$actual" = "$expected" ]]
done

python3 "$repo/fabrica-shorts/release/make_evolution_manifest.py" \
    --tag "$tag" --commit "$commit" --build "$build" "$output"
openssl dgst -sha256 -sign "$private" -out "$output/genesis-manifest.sig" "$output/genesis-manifest.json"
openssl dgst -sha256 -verify "$public" -signature "$output/genesis-manifest.sig" "$output/genesis-manifest.json"
PYTHONPATH="$repo/fabrica-shorts" python3 "$repo/fabrica-shorts/release/verify-local.py" "$output" "$public"
