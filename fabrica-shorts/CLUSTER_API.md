# API de coordinación distribuida

Todas las rutas requieren `Authorization: Bearer MASTER_API_TOKEN`.

| Método | Ruta | Uso |
|---|---|---|
| GET | /api/cluster/status | Estado de nodos y cola |
| POST | /api/cluster/nodes/register | Registrar Senior/Junior |
| POST | /api/cluster/nodes/{id}/heartbeat | Latido del nodo |
| POST | /api/cluster/tasks | Crear tarea |
| GET | /api/cluster/nodes/{id}/tasks/next | Reclamar siguiente tarea |
| POST | /api/cluster/tasks/{id}/complete | Entregar resultado |
| POST | /api/cluster/tasks/{id}/fail | Informar fallo |
| GET | /api/cluster/tasks/{id} | Consultar tarea |
| PUT | /api/cluster/files?filename=... | Subir archivo binario |
| GET | /api/cluster/files/{id} | Descargar archivo |

El reparto es automático. Junior acepta texto, revisión y metadatos. Senior acepta esas tareas y también audio, vídeo y render. La capacidad declarada ayuda a identificar el nodo, mientras que el scheduler selecciona por rol, capacidad anunciada y disponibilidad.

El scheduler usa leases para recuperar trabajos abandonados. Los resultados y los archivos se almacenan en el directorio persistente de salida del servidor. Redis continúa siendo interno para Celery.
