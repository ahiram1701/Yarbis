# ADR 0009: mensajes en marcha, compactación, ramas y chat temporal

- Estado: aceptado
- Fecha: 2026-12-24

## Contexto
Mientras Yarbis respondía no se le podía escribir: el motor devolvía 409. Además, una conversación larga acababa superando la ventana del modelo.

## Decisiones
- **El mensaje entra en la ejecución en curso**, entre un paso y el siguiente, en vez de cancelarla o esperar al final. «Enviar ya» cancela y arranca otra.
  - La cola vive en memoria y se cuenta con eventos (`message.queued`, `message.delivered`, `message.unqueued`). Así recargar u otro dispositivo la reconstruyen con el mismo mecanismo que el resto de la ejecución.
  - Mirar la cola y dejar de aceptar mensajes se hace sin `await` en medio: un mensaje de última hora o entra, o arranca otra ejecución, pero no se pierde.
  - A lo desatendido (seguimientos) no se le inyecta nada: el mensaje heredaría el modo proactivo.
- **`repair_history` se aplica al construir cada petición**, no al guardar. Las herramientas interrumpidas reciben un resultado «Interrumpido» y el historial guardado sigue siendo lo que pasó.
- **Compactar es una vista.** Se guarda aparte un resumen y hasta qué mensaje llega; los mensajes no se tocan. Editar algo ya resumido lo invalida.
  - Se compacta al estimar que se supera el 75 % de la ventana y, como la estimación puede fallar, también cuando el proveedor rechaza la petición por tamaño (un reintento).
  - Si no se puede resumir, se recorta lo más antiguo y se avisa.
- **Una rama es una copia**, no un árbol: ni la búsqueda ni la edición tienen que saber de ramas. Se indica por número de turno y texto; si no coinciden manda el texto.
- **El chat temporal es una conversación normal con una marca**, que se filtra en las consultas del almacén. Se borra al salir y, por si acaso, al arrancar el motor.
- **Cliente OAuth propio para MCP** (`oauth_client_id` y el nombre de una clave del llavero), porque Google no admite registro dinámico.

## Pendiente
- Yarbis no admite *elicitation* de MCP: las acciones que Google confirma por esa vía pueden fallar.
