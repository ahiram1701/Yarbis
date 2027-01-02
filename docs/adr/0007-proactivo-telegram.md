# ADR 0007: modo proactivo, Telegram, servicio de usuario y móvil

- Estado: aceptado
- Fecha: 2026-12-12

## Decisiones

### Tareas programadas y modo proactivo
- **Tareas programadas** (`settings.proactive.tasks`): cada una tiene una expresión cron de 5 campos en hora local (croniter).
  - El planificador vive dentro de `yarbis serve`, con un tick cada 20 s.
  - Cada tarea usa siempre la misma conversación (`origin=schedule`, `mode=proactive`).
  - Si la ejecución anterior sigue en curso, se salta esa vez.
- **Presupuesto diario** de ejecuciones, contado por fecha local en la tabla de ajustes.
- **Excepción (2027-01-02):** si el modo de la conversación (o el de Ajustes) es «Todo permitido», seguimientos y tareas no preguntan.
- **Modo proactivo = aparcar, no denegar.** Lo que no es lectura pide permiso y la ejecución queda esperando a que el usuario lo apruebe desde la app o desde Telegram.
  - Si nadie responde en `approval_hours`, se deniega (`approval_timeout` en `RunManager.start`).
  - Así una tarea no bloquea su conversación para siempre.
- **Notificaciones:**
  - `RunManager.listeners` recibe todos los eventos.
  - El `Notifier` solo crea avisos para conversaciones desatendidas (origen `schedule` o `telegram`): resultados, fallos y aprobaciones pendientes.
  - Se guardan en la tabla `notifications` y se reparten a destinos como Telegram.
  - En horas de silencio, los avisos llegan sin sonido.

### Telegram
- Long polling con httpx: no hay webhooks ni que exponer nada a internet.
- El token vive en keyring (`telegram-bot-token`).
- **Emparejamiento:** la app genera un código de 6 dígitos que caduca en 10 min; el usuario envía `/start <código>` al bot. Solo ese chat puede hablar con Yarbis; los demás se ignoran en silencio.
- **Aprobaciones con botones inline:** el callback lleva `perm:<run>:<request>:<1|0>` y solo se acepta si viene del chat emparejado.

### Servicio de usuario
- `yarbis service install|uninstall|status` deja Yarbis funcionando 24/7 sin la app, siempre con el usuario actual y nunca como SYSTEM/root:
  - Windows: Tarea programada al iniciar sesión (`/RL LIMITED`, con `pythonw` para que no abra consola);
  - Linux: `systemd --user`;
  - macOS: LaunchAgent.
- **Un solo dueño del modo proactivo:** si la app y el servicio corren a la vez, comparten la base de datos.
  - El primero que toma `<home>/background.lock` (msvcrt/flock) ejecuta el planificador y Telegram.
  - El otro solo sirve la API, así que nada se ejecuta dos veces.

### Móvil
- **Sin 0.0.0.0.** Con el acceso remoto activado, el motor escucha *además* en una IP propia elegida (de la LAN o, mejor, la 100.x de Tailscale).
- **Seguridad:**
  - el middleware admite ese Host y su Origin, y un **token de dispositivo** aparte (keyring `remote-device-token`);
  - el token se renueva o revoca sin tocar el de la app;
  - si el acceso remoto está apagado, ese Host se rechaza (protege contra DNS rebinding).
- **Interfaz:** el motor sirve la propia interfaz web en `/` (`--ui-dir`, `$YARBIS_UI_DIR` o `<python>/ui`, que el instalador incluye). El QR lleva `?engine=...&token=...`, que la app ya sabía leer.
- La barra lateral se pliega en pantallas estrechas.
- Los secretos opcionales (Telegram, token remoto) no impiden arrancar si no hay keyring, por ejemplo en un Linux headless.

## Carreras arregladas en `RunManager`
Al añadir oyentes que hacen I/O aparecieron dos carreras que también podían afectar a clientes rápidos:
1. La conversación se liberaba después de publicar el evento final. Quien reaccionaba a `run.finished` con otro mensaje se la encontraba "ocupada".
2. `permission.requested` se publicaba antes de registrar el permiso como pendiente. Una aprobación inmediata respondía "ya no está pendiente".

Ahora la conversación se libera y el permiso se registra antes de avisar a los suscriptores.

## Pospuesto
- **Borrar `service_host/`:** pasa a F9, junto con el resto del legacy, porque los usuarios de v0.2.x lo necesitan para auto-actualizarse (ADR 0001).
