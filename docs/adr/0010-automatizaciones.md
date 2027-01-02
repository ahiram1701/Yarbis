# ADR 0010: automatizaciones por eventos

- Estado: aceptado
- Fecha: 2027-01-02

## Contexto
Las tareas programadas y los seguimientos actúan por horario. Faltaba reaccionar cuando algo ocurre, para cualquier origen y sin gastar modelo mientras no pasa nada.

## Decisiones

### Orígenes
- `hook`: otra app o script llama a Yarbis. Inmediato.
- `folder`: archivo nuevo o cambiado. Se mira cada 2 s y se avisa cuando deja de cambiar; no hace falta una dependencia nueva.
- `startup`: arranque de Yarbis.
- `watch`: repite una consulta fija (una web o una herramienta MCP de solo lectura) y dispara si cambia el resultado. Cubre lo que no avisa por sí mismo, como el correo o la agenda.

La primera lectura solo fija el punto de partida. En `watch`, un número dispara al cruzar el límite y «contiene» mira solo lo nuevo.

### Cola
- Las reglas y los eventos viven en SQLite (`automations`, `automation_events`). El evento y la posición de lectura se guardan en la misma transacción.
- Cada evento tiene una clave única por regla: repetirlo no lo ejecuta dos veces.
- Se marca `running` antes de actuar. Lo que queda a medias al cerrar pasa a `interrupted` y no se repite solo.
- Lo que llega mientras la regla está ocupada o en su límite espera y se cuenta junto.
- Solo atiende la cola el proceso que tiene `background.lock` (ADR 0007).

### Permisos
- Yarbis solo **propone** reglas y las activa el usuario en la interfaz, como las herramientas forjadas. En modo «todo permitido» se activan solas (cambio del mismo día, a petición del usuario); el secreto de un webhook se sigue creando en la interfaz, para que no pase por el modelo. Cambiar una regla obliga a activarla otra vez.
- Una regla solo puede leer y avisar. Sus herramientas son una lista cerrada: archivos (lectura) y las MCP de solo lectura aprobadas en ella. El resto no existe para esa ejecución.
- Las reglas `deny` valen; los «Permitir siempre» no, porque se dieron estando delante.
- «Solo lectura» es lo que declara cada servidor MCP (`readOnlyHint`). Por eso el usuario aprueba cada herramienta por su nombre.
- Lo que llega de fuera va marcado como dato. No impide que altere el resumen, pero sin herramientas no puede actuar.

### Webhooks
- Puerto propio en `127.0.0.1` (8767), abierto solo si hay una regla que lo use. La API tiene un puerto nuevo en cada arranque y puede publicarse por Tailscale; esta puerta no.
- Un secreto por regla. Se ve una vez y se guarda su huella SHA-256: no hay nada que recuperar del disco ni del llavero.
- Se rechazan las peticiones con `Origin` (páginas web) y las de más de 64 KB.

### Límites
- 6 ejecuciones por hora y regla (ajustable) y el presupuesto diario común de tareas, seguimientos y automatizaciones.
- El presupuesto se devuelve si al final no arranca nada.
- Más de 100 eventos en espera o 5 ejecuciones fallidas seguidas pausan la regla. Un origen que no responde (sin red, sesión caducada) no la pausa: se reintenta más despacio y se avisa una vez.

## Pospuesto
- Acciones que escriben, envían o ejecutan.
- Webhooks desde internet y firmas de servicios concretos.
