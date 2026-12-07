# SENTINEL · Informe de auditoría defensiva

La revisión se ejecutó sobre una base SQLite temporal. Las pruebas HTTP
usan un transporte local de FastAPI. La prueba mTLS levanta un portal HTTPS
y un proxy de laboratorio en puertos efímeros de loopback, con certificados
efímeros. No necesita conectarse a producción, a la red doméstica ni a PS4.

| Control | Evidencia automatizada |
| --- | --- |
| Separación entre departamentos | Un agente ajeno no obtiene la orden, no carga ni descarga el archivo y no confirma la tarea. Un renderizador autorizado recibe el WAV exacto. |
| Integridad y resultados | Se rechazan contenidos con formato erróneo, archivos alterados y resultados que no pertenecen al intento vigente. |
| Cuarentena y reasignación | Cinco denegaciones atribuibles aíslan al agente. Otro agente autorizado obtiene la orden pendiente. La credencial revocada deja de funcionar. |
| Transporte e identidad | TLS exige certificado cliente. Otro certificado válido de la misma CA no sirve con el token vinculado. El gateway sobrescribe la afirmación que recibe el portal. |
| AUTOLINK y EVOLUTION | NODE conserva su vinculación original hasta que se revoca. La aprobación AutoLink sola no da acceso a producción estricta. Revocar bloquea la consulta EVOLUTION. Un NODE no cambia ni aprueba su propia política. |
| SYNAPSE LIVE | MASTER conserva su sesión y recibe el estado revocado y el incidente por WSS. La administración de credenciales queda en Kali. |
| Restauración | Una copia SQLite verifica integridad y cadena de auditoría. Una modificación de un evento hace fallar esa verificación. |
| Estado y aprovisionamiento | La telemetría no tipada no reemplaza el perfil validado que usa el planificador. Un agente nuevo registrado localmente no puede registrar otras identidades por HTTP. |

Durante la revisión se corrigieron cuatro puntos concretos. Los secretos y
certificados locales se excluyeron del contexto de construcción. La
revocación de AutoLink se conectó con la reasignación de tareas. La
elegibilidad por departamento pasó a comprobarse antes de calcular
puntuaciones. Las comprobaciones de artefactos se revalidan en la
transacción de finalización para impedir que un intento anterior publique
el resultado de una tarea ya reasignada. Se repitió la suite tras esos cambios.

## Cómo repetir

Desde el directorio `fabrica-shorts` con los requisitos instalados:

```bash
python -m pytest -q tests/test_sentinel.py tests/test_sentinel_tls.py
python -m pytest -q
docker compose -f docker-compose.yml -f docker-compose.https.yml \
  -f docker-compose.sentinel.yml config --quiet
node --check static/neural.js
```

La validación de Compose comprueba la configuración resultante. El
handshake mTLS se probó con el proxy del laboratorio. El ejemplo Nginx,
las reglas del router, el aislamiento de capa 2 y los permisos de los
volúmenes requieren una prueba previa en la instalación final. Queda
pendiente verificar el despliegue físico en Kali, Android y PS4 con Linux.
No se probó resistencia ante una toma de control del host o del portal.
