# ADR 0005: MCP, skills y plugins

- Estado: aceptado (2026-12-12)

## Contexto
Para competir con Claude Desktop, Yarbis necesita conectarse a herramientas
externas (MCP), reutilizar instrucciones empaquetadas (skills) y distribuir
ambas cosas juntas (plugins), sin abrir agujeros de seguridad.

## Decision

### Cliente MCP (`engine/src/yarbis/mcp/`)
- SDK oficial `mcp` 2.x (`Client` con transporte stdio o Streamable HTTP).
- Una tarea por servidor, duena del `async with Client(...)`: los cancel scopes
  de anyio deben cerrarse en la tarea que los abrio. La conexion dura entre
  ejecuciones; antes de cada ejecucion se espera hasta 5 s a los que conectan.
- Herramientas `mcp__<servidor>__<herramienta>` (saneado, max. 64), con el JSON
  Schema original (`ToolDefinition.input_schema`) y un modelo permisivo: valida
  el servidor.
- Riesgo por servidor, por defecto `external` (siempre pregunta). Para confiar se
  anade una regla `allow` con comodin, p. ej. `mcp__github__*`. Las anotaciones
  `readOnlyHint` del servidor se muestran pero no rebajan el riesgo: son datos
  del servidor, no del usuario.
- Secretos: `${secret:nombre}` en `env`/`headers`, resueltos desde el keyring;
  aparecen en Ajustes > Claves.
- OAuth (HTTP): `OAuthClientProvider` del SDK (PKCE + registro dinamico). Tokens
  en el keyring (`mcp-oauth-<servidor>-*`); callback en un servidor loopback
  temporal en `127.0.0.1:33418` (puerto fijo para que el redirect registrado no
  cambie). La UI muestra el enlace de autorizacion ademas de abrir el navegador.
- Catalogo integrado (`catalog.json`) con presets: filesystem, fetch, git,
  memory, playwright, github, sequential-thinking.

### Servidor MCP (`yarbis mcp-serve`)
- Expone por stdio las herramientas integradas que no dependen de una
  conversacion. Cada llamada pasa por el `ToolExecutor` real (politica,
  WorkspaceGuard, auditoria con `via: mcp-serve`). Sin humano: lo que pediria
  aprobacion se deniega. Modo `plan` por defecto; `accept_edits` opcional.

### Skills (`engine/src/yarbis/skills/`)
- Formato SKILL.md (frontmatter `name`, `description`) en carpetas.
- Origenes por prioridad: integradas < plugins < `<home>/skills` <
  `<workspace>/.yarbis/skills`.
- Divulgacion progresiva: el prompt lista nombre y descripcion; `use_skill`
  carga el cuerpo o un fichero de apoyo (confinado a la carpeta de la skill).

### Plugins (`engine/src/yarbis/plugins/`)
- `<home>/plugins/<nombre>/yarbis-plugin.json` + `skills/` + `agents/` +
  `mcp_servers` en el manifiesto.
- Instalar o desinstalar es siempre accion del usuario (CLI `yarbis plugin` o
  API/UI), nunca una herramienta del agente: un plugin puede ejecutar programas.
  Queda auditado (`plugin.installed` / `plugin.removed`).
- Si un servidor de plugin se llama igual que uno del usuario, gana el del usuario.

## Consecuencias
- El estado de las conexiones vive en memoria del motor; se reconstruye al
  arrancar y al guardar ajustes.
- Pendiente: probar OAuth contra proveedores reales (solo hay tests del
  callback y del almacen de tokens), recursos y prompts MCP, y sampling.
