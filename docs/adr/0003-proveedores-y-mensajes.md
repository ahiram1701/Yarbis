# ADR 0003: Proveedores de modelo y formato canonico de mensajes

- Estado: aceptado (2026-12-12)

## Decision
- Formato interno: mensajes por bloques (`text`, `image`, `tool_use`,
  `tool_result`, `thinking`), independiente del proveedor. Cada adaptador
  traduce hacia/desde su API.
- Interfaz unica `ModelProvider.stream(request) -> AsyncIterator[ProviderEvent]`
  (deltas de texto, llamadas a herramienta completas, uso y fin).
- Proveedores de primera clase:
  - **Ollama** (local y cloud) via su API OpenAI-compatible (`/v1`) con el SDK
    `openai` (adaptador `openai_compat`). Sirve tambien para OpenRouter u otros
    sin codigo extra. El SDK `ollama` solo para administracion (pull/list/ps).
  - **Puter** via la pasarela `engine/gateway/puter_worker.js` existente (POST formato OpenAI,
    sin streaming; header `X-Puter-Secret`). El adaptador emite la respuesta
    completa como eventos.
- Sin heuristicas por regex para detectar intenciones: todo pasa por tool
  calling estructurado. Si un modelo no soporta herramientas, el catalogo lo
  marca y el usuario elige uno de respaldo.
- `FakeProvider` guionizado para tests y e2e.
