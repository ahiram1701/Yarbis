# ADR 0006: memoria semántica, navegador y control del equipo

- Estado: aceptado
- Fecha: 2026-12-12

## Contexto

Para cerrar F3, Yarbis necesita tres cosas:
- recordar por significado, no solo por palabras;
- usar páginas web de forma interactiva;
- manejar el escritorio como haría una persona.

## Decisiones

### Memoria híbrida
- La búsqueda combina FTS5 (palabras) con embeddings (significado) mediante Reciprocal Rank Fusion. RRF no necesita calibrar las puntuaciones de cada método.
- **No se usa sqlite-vec.** Los vectores se guardan normalizados como BLOB `float32` en `memory_vectors` y se comparan por fuerza bruta.
  - Una memoria personal tiene cientos o pocos miles de recuerdos, así que la búsqueda tarda milisegundos.
  - Se evita cargar una extensión nativa en SQLite, que complicaría el empaquetado de Tauri en tres sistemas operativos.
  - Si un día hace falta, el índice se puede cambiar dentro de `MemoryIndex` sin migrar datos.
- Los embeddings se piden a cualquier proveedor `openai_compat` (`/v1/embeddings`). Ollama sirve con `nomic-embed-text`. Si no hay modelo configurado, la memoria funciona solo con FTS5.
- Los vectores van etiquetados con el modelo que los generó. Al cambiar de modelo, los recuerdos se reindexan poco a poco en cada búsqueda (backfill por lotes).
- Si falla el servicio de embeddings, la búsqueda usa solo FTS5, así que recordar nunca falla por culpa de Ollama.

### Navegador
- Playwright va como extra opcional (`yarbis[browser]`).
- Usa el Edge o Chrome del sistema (`channel`), sin descargar navegadores, con un perfil propio en `<home>/browser-profile` para que se conserven las sesiones iniciadas.
- El modelo ve la página como texto, con los elementos interactivos numerados `[n]`. Es lo que mejor funciona con modelos locales sin visión. Si el modelo tiene visión, `browser_screenshot` devuelve además una imagen.
- Solo se permite http/https (nada de `file:`, `javascript:` ni `chrome:`) y las descargas están desactivadas.
- Riesgos: navegar, pulsar y escribir son `external` (siempre preguntan en modo auto); leer es `read`.

### Control del equipo
- Extra opcional `yarbis[computer]`: mss captura la pantalla, Pillow la reduce y pynput maneja el ratón y el teclado.
- Las capturas se reducen a 1280 px de ancho. El modelo da coordenadas sobre la captura y el controlador las convierte a píxeles reales.
- Todas las acciones son `critical` y **las reglas allow no se aplican a lo crítico**: ni una regla ni "recordar" en el diálogo evitan la pregunta. Las reglas deny sí se aplican.

### Imágenes en resultados de herramientas
- `ToolResultBlock.images` y `ToolOutput(text, images)`.
- La API de chat de OpenAI solo admite texto en los mensajes `tool`, así que las imágenes viajan en un mensaje de usuario justo después de los resultados.

## Consecuencias
- El instalador no crece: los tres extras se instalan aparte. Cómo ofrecerlos desde la app queda para F9.
- La UI todavía no muestra las capturas en las tarjetas de herramienta (solo las ve el modelo).
