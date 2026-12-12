# Yarbis

Yarbis es un **asistente personal que corre en tu equipo**: chatea, usa herramientas, controla el navegador y el escritorio, programa, recuerda, crea sus propias herramientas y trabaja por su cuenta cuando tú se lo pides. Funciona con modelos locales o en la nube (**Ollama**, **Puter** o cualquier API compatible con OpenAI), y cada acción con efectos pasa por un sistema de permisos que controlas tú.

> **Yarbis 2.0** es una reescritura completa: app de escritorio (Tauri + React) y motor en Python 3.13. Si vienes de la 0.2.x, lee la [guía de migración](docs/migracion.md).

## Qué puede hacer

- **Chat con artefactos**: documentos, código, HTML, React, SVG y diagramas Mermaid en un panel lateral, con versiones.
- **Proyectos y adjuntos**: instrucciones y conocimiento por proyecto (PDF, Word, texto), con búsqueda.
- **Herramientas**: archivos, búsqueda, edición con diffs y checkpoints, git, shell con reglas, web, navegador (Edge/Chrome del sistema) y control del equipo (capturas, ratón y teclado).
- **Memoria**: recuerdos con búsqueda híbrida (texto completo y embeddings).
- **Subagentes**: delega tareas en paralelo (`explorer`, `coder`, `researcher`…), con presupuesto compartido.
- **Forja**: Yarbis escribe herramientas nuevas con sus tests; quedan en cuarentena hasta que las apruebas.
- **Ecosistema**: cliente y servidor **MCP**, skills (`SKILL.md`) y plugins.
- **Modo proactivo**: tareas programadas (cron), avisos con horas de silencio y **Telegram** con aprobaciones por botones.
- **Móvil**: úsalo desde el teléfono en tu red o por Tailscale, emparejado con un QR.
- **Servicio 24/7**: `yarbis service install` lo deja funcionando sin la app, siempre como tu usuario.

## Instalación

1. Descarga `Yarbis_*_x64-setup.exe` del [último release](https://github.com/ahiram1701/Yarbis/releases/latest) e instálalo; no pide permisos de administrador.
2. Abre Yarbis → **Ajustes** → elige un proveedor:
   - **Ollama**: instala [Ollama](https://ollama.com) y descarga un modelo con tool calling (p. ej. `qwen3`).
   - **Puter** o una **API compatible con OpenAI**: pega la clave. Se guarda en el almacén seguro del sistema, nunca en texto plano.
3. Escribe. La app se actualiza sola; el canal (estable o beta) se elige en Ajustes.

Por ahora el instalador es para Windows. El motor (`engine/`) funciona también en Linux y macOS: consulta [desarrollo](docs/desarrollo.md).

## Seguridad

- El motor solo escucha en `127.0.0.1`, con un token por arranque y validación de `Host` y `Origin`. El acceso móvil es opcional, se limita a una IP que tú eliges y usa un token de dispositivo revocable.
- **Permisos por modo** (plan, preguntar, aceptar ediciones, automático, proactivo) y reglas `allow/ask/deny` por patrón. Las acciones críticas siempre preguntan.
- Auditoría append-only encadenada con hashes, checkpoints para deshacer ediciones y artefactos en un iframe aislado con CSP estricta.
- Las herramientas forjadas se ejecutan fuera del proceso y no se usan sin tu aprobación.

## Documentación

| Documento | Contenido |
|---|---|
| [Manual](docs/manual.md) | Uso diario, proveedores, permisos, proyectos, MCP, proactivo, Telegram, móvil y servicio. |
| [Migración desde 0.x](docs/migracion.md) | Cómo pasar de Yarbis 0.2.x a 2.0. |
| [Desarrollo](docs/desarrollo.md) | Estructura del repo, comprobaciones, tests y releases. |
| [Decisiones (ADR)](docs/adr/) | Por qué está hecho así. |

## Licencia

Todos los derechos reservados. Consulta [LICENSE](LICENSE).
