# Migrar de Yarbis 0.x a 2.0

Yarbis 2.0 es un programa nuevo: app de escritorio con su propio motor, base de datos SQLite y claves en el almacén seguro del sistema. La 0.2.x **no se actualiza sola a la 2.0**: su auto-actualizador detecta el salto de versión mayor y solo te avisa.

## Pasos
1. **Instala la 2.0** desde el [último release](https://github.com/ahiram1701/Yarbis/releases/latest). Puede convivir con la 0.2.x.
2. **Importa tus datos**: Ajustes → *Importar de Yarbis 0.x*, indicando la carpeta donde tenías Yarbis (la que contiene `state.json`). Por CLI:
   ```powershell
   yarbis import-legacy C:\ruta\a\Yarbis\state.json
   ```
   - **Qué se importa**: el perfil y las preferencias, las notas (como recuerdos), las tareas pendientes, el historial de conversación y la configuración de proveedores.
   - **Las claves**: las API keys guardadas en texto plano pasan al keyring.
   - **Repetir**: importar dos veces no duplica nada; usa `--force` para repetir.
3. **Retira el servicio antiguo** cuando la 2.0 te convenza: en la app 0.2.x, *Servicio → Detener* y *Desinstalar*. También puedes hacerlo desde un PowerShell de administrador:
   ```powershell
   sc.exe stop Yarbis; sc.exe delete Yarbis
   ```
   Después borra la carpeta de la 0.2.x. Si quieres Yarbis 24/7, usa `yarbis service install` (ver el [manual](manual.md#10-servicio-247)).

## Qué cambia
| 0.2.x | 2.0 |
|---|---|
| Tk, TUI, PWA embebida | App de escritorio única, también usable desde el móvil |
| `state.json` | SQLite con migraciones |
| Claves en texto plano o base64 | Keyring del sistema |
| Servicio Windows como LocalSystem (.NET) | Servicio *de usuario* (Tarea programada, systemd --user, LaunchAgent) |
| Autoevolución del propio código | Forja de herramientas con cuarentena y aprobación |
| Malla de nodos | Eliminada (usa el acceso móvil y Telegram) |
| Publicación en redes sociales, voz | Sin portar (se podrán añadir como plugins) |
