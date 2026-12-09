# Orquesta de GÉNESIS

Abre **Cinema Studio → Orquesta de agentes → Nuevo objetivo** en MASTER.
CENTRAL guarda el plan y crea una tarea de dirección. Los agentes Linux
autorizados con Ollama y los departamentos Organización, I + D, Guion,
Marketing y Calidad ejecutan las etapas que les corresponden. Pueden ser
distintos equipos o un mismo equipo con los departamentos necesarios.
La cola existente decide el nodo elegible y aplica los reintentos.
La siguiente etapa recibe resultados anteriores como datos de contexto.
Sin nodo compatible, la etapa espera en cola. Si se agotan los reintentos,
el plan se detiene. **Aprobar plan** registra la decisión del MASTER
una vez terminadas las etapas editoriales.

Los resultados audiovisuales de la Orquesta son planes de producción.
La generación de audio, montaje y render existente se inicia mediante
**Crear una producción**. Los planes se pueden consultar tras reiniciar
CENTRAL porque se guardan en la base existente. La siguiente etapa se
prepara cuando un agente Linux solicita trabajo. Ninguna etapa publica,
compra, cambia permisos ni instala herramientas.

NODE conserva sus motores autorizados. Para dirigir y ejecutar desde el
mismo móvil se pueden instalar MASTER y NODE y vincular cada aplicación
por separado. La ejecución dentro de MASTER con identidad de trabajador,
los proveedores externos de la Orquesta, la ejecución audiovisual a partir
del plan aprobado y la supervisión de planes en el mapa siguen pendientes.

## Android y actualizaciones

Los artefactos de diagnóstico se instalan con el instalador Android si el
dispositivo acepta su firma. Para actualizar una instalación existente
conservando los datos, compara identificador de aplicación y huella del
firmante, y usa un `versionCode` superior. Descubre CENTRAL en la misma red,
pulsa **Conectar** y autoriza el código en Kali. Un MASTER vinculado también
puede revisar solicitudes de NODE con AutoLink 3.

**Buscar actualizaciones** consulta EVOLUTION en CENTRAL. La aplicación
avisa cuando detecta una versión más reciente. CENTRAL importa versiones
estables y combinaciones compatibles desde GitHub Releases. Para distribuir
una actualización verificable, prepara primero la clave pública de EVOLUTION,
compila con esa clave integrada, firma localmente los APK con los
certificados compatibles y publica el manifiesto firmado según
[el procedimiento de Kali](EVOLUTION_KALI_KEYS.md).
Los APK de diagnóstico no validan por sí solos una actualización de producción.
