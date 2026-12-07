# Aprovisionamiento y firma local de GENESIS en Kali

Ejecuta los comandos de claves **solo en tu Kali de confianza**, con el disco
cifrado y una cuenta dedicada. Mantén el repositorio público. Actions compila
candidatos sin firmar con permisos de lectura. Solo recibe código y la clave
pública RSA. La firma de producción y la publicación se hacen desde Kali.

## 1. Preparar rutas e inventariar Android

Instala Java, OpenSSL, Git, GitHub CLI, ADB y utilidades. Para APK, instala
Android SDK Build Tools 35.0.0 desde una instalación de SDK de confianza.

```bash
sudo apt install openjdk-17-jdk openssl git gh adb python3-requests jq unzip gnupg
export SDK_BT="${ANDROID_HOME:?Configura la ruta de Android SDK}/build-tools/35.0.0"
test -x "$SDK_BT/apksigner" && test -x "$SDK_BT/aapt"
umask 077
export GENESIS_KEYS="${XDG_DATA_HOME:-$HOME/.local/share}/genesis-signing"
install -d -m 700 "$GENESIS_KEYS" "$GENESIS_KEYS/private" "$GENESIS_KEYS/public" \
  "$GENESIS_KEYS/work" "$GENESIS_KEYS/backup"
adb devices -l
```

Conecta tu propio Android por USB, autoriza la depuración y elige su serial.
Extrae **solo los APK instalados** para conocer el certificado y versionCode
que Android ya acepta. Repite por dispositivo y conserva el inventario.
El APK extraído contiene el certificado público, pero no su clave privada.

```bash
read -r -p 'Serial de Android: ' SERIAL
for component in master node; do
  case "$component" in
    master) pkg=com.fabrica.masterstudio ;;
    node) pkg=com.fabrica.genesisnode ;;
  esac
  remote=$(adb -s "$SERIAL" shell pm path "$pkg" | tr -d '\r' |
    sed -n 's/^package:\(.*\/base\.apk\)$/\1/p')
  if [ -n "$remote" ]; then
    apk="$GENESIS_KEYS/work/$SERIAL-$component-installed.apk"
    adb -s "$SERIAL" pull "$remote" "$apk"
    "$SDK_BT/apksigner" verify --print-certs "$apk"
    "$SDK_BT/aapt" dump badging "$apk" | sed -n '1p'
  fi
done
```

Si `pm path` devuelve un único APK con otro nombre, usa esa ruta exacta
en `adb pull`. Si solo tienes un APK previo de procedencia conocida, también
puedes ejecutar `apksigner verify --print-certs` sobre él.

Busca almacenes solo en tus rutas de Android y respaldos conocidos. Evita
buscar en equipos ajenos o mostrar contenido de claves:

```bash
find "$HOME/.android" /ruta/a/tu/respaldo-de-firma -type f \
  \( -name '*.jks' -o -name '*.keystore' -o -name '*.p12' \) -print
keytool -list -v -keystore /ruta/a/almacen-existente.jks
```

Para cada app, confirma que la entrada sea **PrivateKeyEntry** y que
su **SHA-256** coincida con el certificado que mostró `apksigner`.
Una entrada de certificado público, un certificado de carga a Play o
una clave de depuración de otro runner no permiten actualizar la instalación.
Este procedimiento exige que el firmante final coincida exactamente con
el de la app instalada. Las instalaciones con distintos firmantes se
registran y migran por separado.

### Reutilizar la clave Android compatible

Repite el bloque con `master` y `node`, según corresponda. Usa el archivo y
alias verificados. Los comandos solicitan las contraseñas de forma interactiva.

```bash
read -r -p 'Componente (master/node): ' COMPONENT
case "$COMPONENT" in master|node) ;; *) exit 2 ;; esac
read -r -p 'Ruta al almacén existente: ' SOURCE
read -r -p 'Alias de la entrada compatible: ' ALIAS
test ! -e "$GENESIS_KEYS/private/$COMPONENT.p12" &&
keytool -importkeystore -srckeystore "$SOURCE" -srcalias "$ALIAS" \
  -destkeystore "$GENESIS_KEYS/private/$COMPONENT.p12" -deststoretype PKCS12 &&
printf '%s\n' "$ALIAS" > "$GENESIS_KEYS/public/$COMPONENT.alias"
keytool -exportcert -rfc -keystore "$GENESIS_KEYS/private/$COMPONENT.p12" \
  -storetype PKCS12 -alias "$ALIAS" -file "$GENESIS_KEYS/public/$COMPONENT-cert.pem"
openssl x509 -in "$GENESIS_KEYS/public/$COMPONENT-cert.pem" -noout -fingerprint -sha256
```

### Crear una clave Android si la app es nueva o la clave anterior es irrecuperable

Genera un almacén independiente por app para las nuevas instalaciones. Si
la firma cambia, primero planifica la migración de datos. Android no permite
instalarla encima manteniendo su almacenamiento anterior. No desinstales como
parte de una prueba de actualización.

```bash
read -r -p 'Componente (master/node): ' COMPONENT
case "$COMPONENT" in master|node) ;; *) exit 2 ;; esac
ALIAS="genesis-$COMPONENT"
test ! -e "$GENESIS_KEYS/private/$COMPONENT.p12" &&
keytool -genkeypair -storetype PKCS12 -keystore "$GENESIS_KEYS/private/$COMPONENT.p12" \
  -alias "$ALIAS" -keyalg RSA -keysize 3072 -validity 10000 \
  -dname "CN=GENESIS $COMPONENT, O=GENESIS" &&
printf '%s\n' "$ALIAS" > "$GENESIS_KEYS/public/$COMPONENT.alias"
keytool -exportcert -rfc -keystore "$GENESIS_KEYS/private/$COMPONENT.p12" \
  -storetype PKCS12 -alias "$ALIAS" -file "$GENESIS_KEYS/public/$COMPONENT-cert.pem"
chmod 600 "$GENESIS_KEYS/private/"*
```

## 2. Crear el firmante independiente de EVOLUTION

La clave privada RSA del manifiesto se guarda cifrada en reposo y es
independiente de MASTER, NODE y del certificado TLS de AutoLink. Usa una
frase exclusiva y consérvala aparte en un gestor de contraseñas.

```bash
test ! -e "$GENESIS_KEYS/private/evolution-rsa.pem" &&
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -aes-256-cbc \
  -out "$GENESIS_KEYS/private/evolution-rsa.pem"
chmod 600 "$GENESIS_KEYS/private/evolution-rsa.pem"
openssl pkey -in "$GENESIS_KEYS/private/evolution-rsa.pem" -pubout \
  -out "$GENESIS_KEYS/public/evolution-public.pem"
openssl pkey -pubin -in "$GENESIS_KEYS/public/evolution-public.pem" -outform DER |
  openssl dgst -sha256
```

Distribuye el **PEM público** y su huella mediante un canal de confianza
independiente. Para compilar los APK que confiarán en las Releases:

```bash
cd /ruta/a/FabricaIAStudio
git switch feature/genesis-2.0
git status --short --branch
install -m 644 "$GENESIS_KEYS/public/evolution-public.pem" \
  fabrica-shorts/release/keys/evolution-public.pem
git add fabrica-shorts/release/keys/evolution-public.pem
git diff --cached --name-only
git commit -m 'Pin the public GENESIS EVOLUTION verification key'
git push origin HEAD:feature/genesis-2.0
```

En CENTRAL, desde el directorio `fabrica-shorts` del despliegue existente:

```bash
install -m 644 /ruta/verificada/evolution-public.pem certificates/evolution-public.pem
openssl pkey -pubin -in certificates/evolution-public.pem -outform DER |
  openssl dgst -sha256
docker compose -f docker-compose.yml -f docker-compose.https.yml config --quiet
```

Si ya existe un verificador, compara su huella antes de escribir en esa
ruta y usa el procedimiento de recuperación para una rotación. Conserva
`server.crt`, `server.key`, `.env`, volúmenes y datos. Aplica la
[actualización de Kali](UPGRADE_KALI_NEURAL.md) durante una ventana acordada.

En Linux y PS4 **con Linux instalado**, aprovisiona solo el PEM público
en `/etc/genesis/evolution-public.pem`:

```bash
sudo install -d -m 755 /etc/genesis
sudo install -m 644 /ruta/verificada/evolution-public.pem /etc/genesis/evolution-public.pem
openssl pkey -pubin -in /etc/genesis/evolution-public.pem -outform DER |
  openssl dgst -sha256
```

Compara la huella en cada host por el canal independiente. Configura
`public_key` con esa ruta y `ca` con la CA TLS de confianza existente,
según [EVOLUTION](EVOLUTION.md). Conserva ID del agente, credenciales, modelos
y almacenamiento. El PEM de EVOLUTION verifica Releases y no cambia la CA TLS.

## 3. Compilar en GitHub y firmar en Kali

Desde el checkout actualizado, elige una etiqueta estable inédita con build
superior al instalado en el parque. Para etiquetas, el build se calcula
como `major * 1000000 + minor * 1000 + patch`.

```bash
TAG=v2.1.0                         # Sustituye por una etiqueta nueva
git tag -a "$TAG" -m 'components: all'
git push origin "refs/tags/$TAG"
gh run list --repo garruxo/FabricaIAStudio \
  --workflow genesis-evolution-release.yml --branch "$TAG"
read -r -p 'ID de la ejecución candidata: ' RUN_ID
gh run watch "$RUN_ID" --repo garruxo/FabricaIAStudio --exit-status
CANDIDATES=$(mktemp -d "$GENESIS_KEYS/work/candidates.XXXXXX")
gh run download "$RUN_ID" --repo garruxo/FabricaIAStudio \
  --name evolution-unsigned-candidates --dir "$CANDIDATES"
OUT="$GENESIS_KEYS/work/$TAG-signed"
bash fabrica-shorts/release/sign-local.sh "$RUN_ID" "$TAG" "$CANDIDATES" "$OUT" "$SDK_BT"
```

El script fija el commit, verifica el resultado de Actions y los hashes,
comprueba package ID, versión y PEM público de cada APK, pide las contraseñas
localmente y compara los certificados finales. Luego firma el manifiesto y
valida que todos los archivos coincidan con él. Los hashes de Actions ayudan
a detectar corrupción y no sustituyen la revisión de la revisión Git ni del
workflow usado. Antes de firmar, revisa el commit y los cambios de compilación.

## 4. Piloto, publicación y autorización

En Android físico, confirma que el firmante y package ID coincidan con los
inventariados. Comprueba que el build sea superior y el equipo esté sin
trabajos. Copia el APK firmado a un dispositivo piloto y ábrelo con el
instalador de Android. Usa la confirmación y los permisos oficiales.
Verifica identidad AutoLink, reconexión, archivos de la app y tareas locales
antes de extender la actualización. Si cambia el firmante, usa primero un
equipo de prueba separado. La migración de datos privados depende de las
opciones de exportación de la app y del sistema, y las claves de Keystore
no se exportan con ADB.

En Kali y PS4 verifica el PEM y la Release con el verificador local, revisa
la copia previa, el espacio y el estado de las tareas. Configura y prueba
el supervisor para el servicio real. Usa **manual** para el piloto y
comprueba el build instalado y la salud después de aplicar. PS4 usa la
variante Linux x86_64. Este procedimiento no cambia el software de sistema
de la consola.

La carpeta final contiene solo APK o tarballs, manifiesto y firma:

```bash
PYTHONPATH=fabrica-shorts python3 fabrica-shorts/release/verify-local.py \
  "$OUT" "$GENESIS_KEYS/public/evolution-public.pem"
gh release create "$TAG" "$OUT"/* --repo garruxo/FabricaIAStudio \
  --verify-tag --title "GENESIS $TAG" --generate-notes --latest
```

Antes de autorizar una actualización, descarga la Release en una carpeta
limpia y vuelve a comprobarla usando el PEM anclado, no un PEM bajado de la
misma Release:

```bash
VERIFY=$(mktemp -d "$GENESIS_KEYS/work/verify.XXXXXX")
gh release download "$TAG" --repo garruxo/FabricaIAStudio \
  --pattern 'genesis-*' --dir "$VERIFY"
PYTHONPATH=fabrica-shorts python3 fabrica-shorts/release/verify-local.py \
  "$VERIFY" "$GENESIS_KEYS/public/evolution-public.pem"
```

Revisa en **Neural Core → EVOLUTION → Consultar GitHub Releases** el tag,
plataforma, versión y destino del piloto. Autoriza después de la verificación.
En un agente Linux/PS4 ya configurado, el modo manual se ejecuta con:

```bash
python3 /ruta/al/evolution_client.py --config /etc/genesis/evolution.json --apply
```

La credencial del cliente debe estar en su entorno protegido de servicio.
Para CENTRAL y producción, pausa y drena la cola primero. Verifica
posteriormente los dispositivos registrados, certificados, datos, modelos,
tareas y transferencia registrada por SYNAPSE.

## 5. Copia y recuperación

Cifra dos copias privadas y guárdalas en soportes desconectados distintos.
Las frases del respaldo y los almacenes van aparte. Desmonta el soporte tras
probar la restauración.

```bash
set -o pipefail
BACKUP="/media/$USER/GENESIS-VAULT/genesis-signing-$(date +%F).tar.gpg"
test ! -e "$BACKUP" &&
tar -C "$GENESIS_KEYS" -cf - private public |
  gpg --symmetric --cipher-algo AES256 --output "$BACKUP"
RESTORE=$(mktemp -d "$GENESIS_KEYS/backup/restore.XXXXXX")
gpg --decrypt "$BACKUP" | tar -C "$RESTORE" -xf -
chmod -R go-rwx "$RESTORE"
openssl pkey -in "$RESTORE/private/evolution-rsa.pem" -pubout |
  cmp "$GENESIS_KEYS/public/evolution-public.pem" -
```

Prueba también cada PKCS12 restaurado con `keytool -list -v` y compara
su huella con el inventario. Restaura a una ruta nueva, valida y solo
entonces vuelve a referenciarla. Si pierdes la clave APK y no existe
un respaldo compatible, necesitarás una nueva instalación y volver a
vincular lo que no se pueda migrar. Si pierdes o comprometes la clave de
EVOLUTION, pausa EVOLUTION y genera una nueva en Kali. Distribuye su
verificador por el canal independiente. Recompila Android con ese PEM y
firma con la clave Android anterior si sigue siendo segura. Instala primero
ese APK mediante el instalador oficial para restablecer la confianza.
En Linux y CENTRAL cambia únicamente el PEM de EVOLUTION y verifica la
huella. Los clientes conservan sus propios certificados TLS e identidades.

Si falla una versión en Linux, el supervisor vuelve a `current` anterior y
conserva los datos compartidos. Usa la copia de datos solo si realmente hace
falta y después de respaldar el estado nuevo. En Android recupera con un APK
corregido de **build superior** y firma compatible. Si alguna clave anterior
llegó a GitHub o a otro servicio, retírala de ese lugar y trata la clave como
expuesta. Retirar un secreto no revoca copias previamente accedidas.
