---
name: forjar-herramienta
description: Como crear una herramienta nueva con forge_propose_tool cuando ninguna existente sirve y la tarea se repetira.
---
# Forjar una herramienta

Usa la forja solo si la tarea se va a repetir y ninguna herramienta existente (ni un
servidor MCP) la resuelve. Para algo puntual, usa `shell` o `write_file`.

1. Diseña una funcion pura `run(**argumentos)` que devuelva `str` o un dict serializable.
2. Declara un JSON Schema plano en `parameters` (`type: object`, `properties`, `required`).
3. Pide solo las capacidades imprescindibles:
   - `network`: lista de hosts exactos (nada de `*` salvo que sea imprescindible);
   - `fs_read` / `fs_write`: rutas del workspace concretas;
   - `subprocess`: casi nunca.
4. Escribe `tests` con funciones `test_*` que hagan `from tool import run` y cubran el caso
   normal y uno limite. Sin red en los tests.
   Los archivos temporales (`tempfile`) no necesitan permiso; se borran al terminar.
   Los named pipes de Windows (`\\.\pipe\...`) estan bloqueados: para hablar con otra
   aplicacion usa un servidor MCP. Cada llamada dura como mucho 60 s.
5. Prohibido: `eval`, `exec`, `__import__`, `ctypes`, atributos dunder.
6. Si `forge_propose_tool` falla, lee el error, corrige y vuelve a proponer.
7. Al terminar, di al usuario que la herramienta esta en cuarentena y que debe aprobarla en
   Ajustes > Herramientas forjadas.
