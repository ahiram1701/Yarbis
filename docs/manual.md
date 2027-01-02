# Manual de Yarbis 2.0

## 1. Primeros pasos
1. Instala la app (ver el [README](../README.md#instalación)) y ábrela.
2. **Ajustes → Modelo**: elige el proveedor y el modelo por defecto. Las claves se guardan en **Ajustes → Claves**.
   - **Ollama local**: `http://localhost:11434`. Desde Ajustes puedes ver y descargar modelos.
   - **Ollama cloud**, **Puter** o una **API compatible con OpenAI** (OpenRouter, etc.): URL y clave. Las claves van al almacén seguro del sistema (keyring).
   - Elige un modelo con *tool calling*. Sin él, Yarbis solo puede conversar.
3. Escribe en el chat. Las herramientas que use aparecen como tarjetas plegables con sus argumentos y su resultado.

### Escribir mientras trabaja
No hace falta esperar a que termine. Escribe y envía: el mensaje queda encima del cuadro y Yarbis lo lee en cuanto acaba el paso en curso, sin perder lo que llevaba hecho.
- **Enviar ya** detiene lo que está haciendo y atiende tu mensaje al momento. **Quitar** lo retira antes de que lo lea.
- Si espera tu permiso para algo, primero hay que responder a esa petición (o pulsar «Enviar ya»).
- Si pulsas **Detener**, lo que aún no había leído vuelve al cuadro de texto.
- Lo que escribes y no envías se conserva al cambiar de conversación, hasta que cierres la ventana.
- En Telegram funciona igual: responde «Anotado» y lo lee al acabar el paso.

### Conversaciones largas
Cuando una conversación ya no cabe en el modelo, Yarbis resume lo antiguo y sigue con ese resumen y los mensajes recientes. Un aviso en el chat te lo dice. Tú sigues viendo y buscando la conversación entera.
- Para resumir usa el mismo modelo de la conversación. Un resumen puede perder detalles: si algo es importante, recuérdaselo.
- **Ajustes → Modelo → Ventana de contexto**: cuántos tokens admite el modelo. Vacío o 0 lo calcula solo; ponlo a mano si tu servidor usa menos de lo que anuncia el modelo.

### Continuar en otra conversación
El botón de la rama, bajo cada respuesta terminada, copia la conversación hasta ese punto en una nueva («Rama de …») para probar otro camino. La original no cambia. En el menú «⋯», **Continuar en otra** copia la conversación entera. Los artefactos siguen siendo de la original: si la borras, se borran con ella.

### Chat temporal
El icono del fantasma, junto a «Crear conversación», abre un chat que no usa la memoria, no crea seguimientos ni avisos, y no aparece en la lista, la búsqueda ni la galería. Se borra al salir de él (con sus mensajes, artefactos y adjuntos), al cerrar la ventana o, si se cerró de golpe, la próxima vez que arranca Yarbis.

**Lo que no cubre:** los archivos que Yarbis cree o cambie en tu carpeta (y las copias para «Deshacer»), lo que guarde por su cuenta el proveedor del modelo y lo que haga en otros servicios. El registro de auditoría anota qué herramienta usó, pero no con qué datos.

## 2. Permisos
Cada herramienta tiene un nivel de riesgo: lectura, edición, ejecución, externa o crítica. El **modo** de la conversación decide qué se pregunta:

| Modo | Qué hace |
|---|---|
| Plan | Solo lectura: Yarbis investiga y propone. |
| Preguntar | Pregunta antes de cualquier acción con efectos (por defecto). |
| Aceptar ediciones | Edita archivos del espacio de trabajo sin preguntar; el resto pregunta. |
| Automático | Solo pregunta lo externo y lo crítico. |
| Todo permitido | No pregunta nada, tampoco la web ni el control del ratón y el teclado. Solo lo frenan tus reglas «Bloquear» y «Preguntar siempre». |
| Proactivo | El de las tareas programadas: lo que no es lectura queda aparcado hasta que lo apruebas. |

- **Reglas** (Ajustes → Permisos): `allow`, `ask` o `deny` por patrón, por ejemplo `shell(git status*)` o `edit_file(src/**)`. Las acciones críticas no se pueden permitir «siempre» (salvo con el modo «Todo permitido»). «Permitir siempre» en una web guarda la regla para todo ese sitio, p. ej. `web_fetch(https://ejemplo.com/*)`.
- **Lo desatendido** (seguimientos y tareas programadas) usa el modo proactivo, salvo que su conversación (o el modo por defecto, si no tiene uno propio) esté en «Todo permitido»: entonces tampoco pregunta, aunque no estés delante (usa la terminal y la web por su cuenta). En «Plan» sigue siendo solo lectura. Las automatizaciones por eventos solo leen y avisan, en cualquier modo.
- **El modo de cada conversación** (selector del chat) manda sobre el de Ajustes, y cambiarlo vale al momento: si Yarbis te está pidiendo permisos en mitad de una respuesta y pasas a «Automático», las siguientes acciones ya no preguntan (la petición que ya está en pantalla sí hay que responderla, salvo que pases a «Todo permitido», que la aprueba).
- **«Todo permitido» también activa** las herramientas forjadas que pasan sus tests y las automatizaciones que Yarbis propone, y deja usar la IA a las apps de esa conversación mientras dure el modo. Las herramientas y las automatizaciones siguen activas al cambiar de modo: se quitan en Ajustes.
- **Deshacer**: cada ejecución que edita archivos deja un checkpoint. La tarjeta de cambios muestra el diff y permite revertir.

## 3. Proyectos, adjuntos y artefactos
- **Proyectos**: instrucciones propias y archivos de conocimiento (PDF, Word, texto). Yarbis los consulta con `project_search`.
- **Adjuntos**: arrastra archivos o imágenes al chat (hasta 2 GB cada uno, con barra de progreso). Las fotos grandes se reducen solas antes de enviarlas al modelo (el original se conserva) y, si un documento no cabe entero en el mensaje, Yarbis lo busca y lo lee por partes.
- **Artefactos**: cuando Yarbis crea un documento, código, HTML, una app React, un SVG o un diagrama Mermaid, se abre en el panel lateral con su historial de versiones. El HTML y React se ejecutan en un iframe aislado, sin acceso a la app ni a la red.
  - **En cada conversación**: el botón de artefactos de la cabecera lista los de esa conversación y abre el que elijas en el panel lateral. Su globito avisa de artefactos nuevos (o versiones nuevas) que aún no has visto, y se quita al abrir la lista.
  - **Galería**: **Artefactos**, en la barra lateral, reúne los de todas las conversaciones: busca, fija, renombra, borra o ve a la conversación de cada uno.
  - **Ver y exportar**: pantalla completa (en el móvil siempre), ventana aparte, PDF o impresión, PNG (SVG y diagramas), Word (documentos) y Excel (tablas o CSV).
  - **Compartir**: crea un enlace de solo lectura y revócalo cuando quieras. Se abre desde otros dispositivos si tienes activado el acceso desde el móvil (Ajustes → Móvil).
  - **Apps vivas**: las apps React pueden usar `recharts`, `d3` y `lucide-react`, guardar datos entre visitas (`yarbis.storage`, hasta 5 MB) y preguntar a la IA (`yarbis.ask`). La primera vez que una app quiere usar la IA te pide permiso (en «Todo permitido», no).

## 3a. Búsqueda web e investigación
- Yarbis busca en la web cuando la respuesta depende de datos actuales y cita cada dato con un número: pulsa el número para abrir la fuente; debajo de la respuesta tienes la lista de fuentes.
- **Investigar a fondo**: pídeselo con tus palabras («investiga a fondo…», «hazme una investigación sobre…»). Divide la pregunta, lanza varios subagentes investigadores en paralelo, contrasta fuentes y entrega un informe en un artefacto con citas y lista de fuentes. En el modo Preguntar te pide permiso antes de abrir cada página (puedes tocar «Permitir siempre»).
- **Ajustes → Búsqueda web**: el buscador. Sin configurar nada usa la búsqueda web de Ollama (si tienes clave de Ollama Cloud) o, como último recurso, Wikipedia. Para buscar en toda la web añade una clave gratuita de Tavily o Brave Search, o la URL de tu propio SearXNG.

## 3c. Intérprete de Python
- Yarbis ejecuta Python para cálculos exactos, analizar tus CSV o Excel, hacer gráficas y crear ficheros (Excel, Word, PowerPoint, PDF). Las imágenes aparecen en el chat y el resto se descarga con un clic.
- Corre aislado: sin red, sin abrir otros programas y escribiendo solo en la carpeta de trabajo de la conversación, donde también están tus adjuntos. Los ficheros se conservan entre ejecuciones de la misma conversación.
- La primera vez instala sus librerías (pandas, matplotlib, scipy y otras; unos 250 MB, un minuto). Como cualquier programa, pide permiso según el modo de permisos.

## 3d. Imágenes
- Pide «dibuja…» o «crea una imagen de…» y la imagen aparece en el chat, lista para descargar. Si adjuntas una imagen, Yarbis puede editarla («ponle un sombrero»).
- **Ajustes → Imágenes**: ComfyUI en tu equipo (gratis y privado; se usa solo si está abierto), un proveedor compatible con OpenAI (p. ej. gpt-image-1 con tu clave) o Puter. Para Puter vuelve a desplegar la pasarela si es de una versión anterior (ahora incluye `/image`).

## 3e. Atajo global, pantalla y cámara
- **Alt+Espacio** (app de escritorio) abre una ventana pequeña encima de todo para preguntar algo sin cambiar de programa; Esc la oculta y ↗ sigue la conversación en la ventana principal. Cámbialo o desactívalo en **Ajustes → Escritorio**.
- **Compartir pantalla** (icono de monitor en el cuadro de mensaje, escritorio): mientras está activo, cada mensaje lleva una captura de tu pantalla.
- **Cámara** (icono de cámara): haz una foto y adjúntala. En el modo voz, el botón de cámara hace que Yarbis vea lo que tienes delante (una foto por turno).

## 3b. Voz
- **Dictar**: en el ordenador, el botón del micrófono junto al cuadro de mensaje graba hasta que lo vuelves a pulsar y escribe lo que dijiste. En el móvil usa el dictado del teclado.
- **Modo voz** (el botón de la onda, con el cuadro vacío): conversación manos libres. Yarbis te escucha, detecta cuándo terminas de hablar, responde en voz alta frase a frase mientras piensa y vuelve a escucharte. Si hablas mientras responde, se calla y te atiende (interrupción). En pantalla se ve tu avatar, que reacciona a tu voz y a la suya. Cuando una acción necesita permiso, te lo pregunta en voz alta y le respondes «sí» o «no». En modo voz responde más corto y sin formato.
- **Manos libres, «Oye Yarbis»**: en **Ajustes → Voz**, activa «Escuchar «Yarbis» en este dispositivo». Basta con decir «Yarbis» o «Oye Yarbis»: suena un tono, te escucha y te contesta en voz alta sin abrir la ventana (abajo aparece una pastilla con tu avatar). Si lo dices todo junto («Yarbis, ¿qué hora es?»), contesta directo. Después de responder espera unos segundos por si sigues, y luego vuelve a esperar su nombre. Las conversaciones quedan en «Manos libres», una por día.
  - **En la PC cuando la ventana no está al frente** (en la bandeja, minimizada o detrás de otras ventanas) aparece una burbuja flotante abajo a la derecha, encima de todo y sin quitarte el foco; se cierra sola cuando dejas de hablarle. El botón de ampliar abre la conversación en la ventana.
  - **En el iPhone** Safari no deja sonar nada hasta que tocas la pantalla; cualquier toque en Yarbis basta. Si aún no habías tocado, la pastilla muestra «Toca para oír» y repite la respuesta.
  - **Si no te reconoce**, mira «Lo último que oí» en Ajustes → Voz: ahí ves cómo entendió tu frase.
  - Se activa en cada dispositivo por separado. En la computadora funciona aunque Yarbis esté minimizado en la bandeja. En el iPhone solo con Yarbis abierto y la pantalla encendida: al abrir la app, toca «Toca para escuchar «Yarbis»».
  - Necesita la voz local (Whisper en tu equipo): lo que se habla en la habitación se entiende en tu computadora y no sale de ella. Solo se despierta si la frase empieza por su nombre; si cambias el nombre en Apariencia, responde al nuevo.
  - El icono de la oreja en la barra lateral indica que está escuchando. Púlsalo para dejar de escuchar.
- **Que solo te haga caso a ti**: en **Ajustes → Voz → «Grabar mi voz»** lee en voz alta las 3 frases que aparecen. Al terminar se enciende «Solo hacerme caso a mí»: «Oye Yarbis» y el modo voz ignoran en silencio otras voces (la tele, otra persona), y en «Lo último que oí» verás «(otra voz)». El micrófono del chat no se filtra.
  - Tu voz se guarda como una huella (unos números, no el audio) en tu computadora; el modelo que la reconoce (28 MB) se descarga la primera vez que grabas.
  - Si deja de reconocerte (otro micrófono, mucho ruido), pulsa «Volver a grabar mi voz», mejor desde el dispositivo que más usas. «Borrar mi voz» lo apaga y borra la huella.
- **Ajustes → Voz**: quién te entiende (Whisper en tu equipo, privado y sin conexión, o un proveedor de la nube compatible con OpenAI) y quién habla (las voces del sistema, Piper en tu equipo o la nube), con voz, velocidad e idioma. La voz local descarga sus modelos la primera vez (de 75 MB a 1,6 GB según el modelo de Whisper que elijas); «Preparar voz» lo hace por adelantado.

## 4. Memoria
Yarbis guarda lo importante con `memory_save` y lo recupera solo. En **Ajustes → Memoria** puedes buscar, añadir y borrar recuerdos, y elegir el modelo de embeddings: con él la búsqueda también entiende sinónimos; sin él, se usa solo texto completo.

## 5. Navegador y equipo
- **Navegador**: usa tu Edge o Chrome con un perfil propio de Yarbis. Solo abre http/https y no descarga archivos.
- **Control del equipo**: abre programas, cambia de ventana, hace capturas y usa ratón y teclado. En Windows lee los botones y campos de la ventana activa (con su nombre y posición), así que funciona también con modelos que no ven imágenes. Pregunta antes de la primera acción: con **«Permitir 30 min»** (o diciendo «sí» en el modo voz) ya no vuelve a preguntar en esa conversación mientras lo siga usando; tras media hora sin usarlo vuelve a preguntar. Los seguimientos automáticos nunca heredan ese permiso, y puedes detenerlo en cualquier momento con el botón de parar.
- **Por voz en la PC**: si no usas cascos, Yarbis reconoce su propia voz en el altavoz y no la toma como tuya. Mientras espera tu «sí» o «no» a un permiso, lo que digas no se manda como mensaje nuevo. Para hablarle conviene el modelo de Whisper «Básico» o mejor: el «Mínimo» se equivoca mucho.

## 6. Subagentes y forja
- **Subagentes**: Yarbis puede delegar con `spawn_agent` en tipos predefinidos (`explorer`, `coder`, `researcher`, `general`). Cada subagente tiene su propio contexto, nunca más permisos que su padre, y comparte el presupuesto del árbol. Los ves como tarjetas en vivo.
- **Forja**: Yarbis propone herramientas nuevas con código, tests y un manifiesto de capacidades. Se prueban aisladas y quedan **en cuarentena** hasta que las apruebas en **Ajustes → Herramientas forjadas** (en «Todo permitido» se aprueban solas). Cualquier cambio crea una versión nueva, que vuelve a cuarentena.

## 7. MCP, skills y plugins
- **Ajustes → Conectores (MCP), Skills y Plugins**:
  - añade servidores MCP (stdio o HTTP, con OAuth si lo piden), activa skills (`SKILL.md`) e instala plugins (`yarbis-plugin.json`);
  - también por CLI: `yarbis plugin install <ruta|url>`.
- **Conectores listos** (Añadir desde el catálogo):
  - **Notion, Linear y Todoist**: añádelo, guarda e inicia sesión en la página que se abre en el navegador de la computadora. Si añades varios, los inicios de sesión van de uno en uno.
  - **Gmail y Google Calendar**: Google exige crear antes un cliente OAuth propio (gratis). Los pasos aparecen al elegir el conector; el ID va ahí y el secreto en **Ajustes → Claves → `google-oauth-secret`**. Los dos conectores pueden compartirlos.
  - Google pide una confirmación suya para enviar o borrar correos y para algunos cambios de eventos, y Yarbis aún no la admite: esas acciones pueden fallar aunque las permitas. Leer, buscar y preparar borradores no la necesitan.
  - Todos preguntan antes de actuar, según tu modo de permisos. El icono de salir cierra la sesión.
- **Yarbis como servidor MCP**: `yarbis mcp-serve` expone sus herramientas a otros agentes por stdio.

## 8. Modo proactivo, avisos y Telegram
- **Tareas programadas** (Ajustes → Proactivo):
  - cada tarea tiene un nombre, un prompt y una expresión cron en hora local, por ejemplo `0 8 * * 1-5` para los días laborables a las 8:00;
  - corre en su propia conversación con el modo proactivo (o sin preguntar, en «Todo permitido»);
  - un presupuesto diario limita cuántas ejecuciones hay;
  - "Ejecutar ahora" la lanza al momento.
- **Automatizaciones** (Ajustes → Automatizaciones): cuando pasa algo, Yarbis lo lee y te avisa, también con la ventana cerrada (en la bandeja).
  - Pídelas en el chat («avísame si este producto baja de 1000») y pulsa **Activar** en la tarjeta, o créalas en Ajustes. Yarbis las propone y tú las activas (en «Todo permitido» se activan solas); si cambias una, hay que activarla otra vez.
  - Qué puede dispararlas: una página que cambia, algo nuevo en un conector (correo, agenda, tareas…), un archivo en una carpeta, otra app de este equipo (webhook) o el arranque de Yarbis.
  - Los webhooks avisan al instante y las carpetas, en segundos. Las páginas y los conectores se miran cada cierto tiempo (mínimo 1 minuto), y eso no gasta modelo.
  - Solo leen y avisan: no escriben ni envían nada, aunque tengas permisos dados con «Permitir siempre».
  - Hay un límite por hora y regla (6), además del presupuesto diario. Lo que llegue de más espera y se cuenta junto. Una regla que falla 5 veces seguidas o recibe demasiado se pausa sola.
  - **Webhook**: al activarlo se muestran la dirección, el secreto y un ejemplo para PowerShell. El secreto solo se ve esa vez; puedes renovarlo.
  - «Probar» la ejecuta ya y cuenta para los límites. No funcionan con el equipo apagado o suspendido.
- **Avisos**: la campana de la barra lateral muestra los resultados, los fallos y las aprobaciones pendientes. En las horas de silencio llegan sin sonido.
- **Telegram**:
  1. Crea un bot con @BotFather y guarda su token en Ajustes → Claves como `telegram-bot-token`. También puedes usar `yarbis secret set telegram-bot-token`.
  2. En Ajustes → Proactivo activa Telegram, guarda, pulsa "Emparejar chat" y envía al bot `/start <código>`. Solo ese chat puede hablar con Yarbis.
  3. Recibirás los avisos y podrás aprobar o rechazar acciones con botones. `/nueva` empieza otra conversación.

## 9. Móvil
1. Instala [Tailscale](https://tailscale.com) en el PC y en el móvil, y activa **MagicDNS** y los **certificados HTTPS** de tu tailnet (consola de Tailscale → DNS).
2. **Ajustes → Movil**: activa el acceso, deja "Tailscale con HTTPS" y guarda. No hace falta reiniciar: Yarbis publica `https://<tu-pc>.ts.net:8444` solo dentro de tu tailnet (con `tailscale serve`, sin abrir puertos y sin tocar otras reglas que ya tengas).
3. Pulsa "Emparejar un móvil" y escanea el QR. En el navegador del teléfono, "Instalar app" / "Añadir a pantalla de inicio" la deja como una app más.
4. **iPhone:** la app añadida a la pantalla de inicio no comparte datos con Safari, así que al abrirla pide un código. En Yarbis de escritorio pulsa "Código para el celular" y escribe los 6 dígitos (caduca en 5 minutos y sirve una vez). Queda emparejada aunque la cierres.

**Avisos en el celular:** en la app del móvil abre la campana y pulsa "Activar avisos en este dispositivo". Te llegarán los resultados de las tareas programadas y las aprobaciones pendientes aunque la app esté cerrada (en iPhone, desde iOS 16.4 y solo con la app añadida a la pantalla de inicio). "Probar" envía un aviso de prueba. Los avisos viajan cifrados de extremo a extremo y respetan las horas de silencio. Renovar o revocar el acceso móvil los desactiva.

**Actualizar desde el celular:** cuando la app de la computadora encuentra una versión nueva aparece un banner con **Actualizar**, y en Ajustes → General → Actualizaciones puedes pulsar **Buscar actualizaciones** cuando quieras. Al pulsarlo, la computadora la instala en cuanto termine lo que esté haciendo y se reinicia sola; la app del celular se reconecta sola y te avisa cuando ya se actualizó. Hace falta que Yarbis esté abierto en la computadora (aunque sea en la bandeja).

Lo que hagas en el móvil (conversaciones nuevas, mensajes, aprobaciones) aparece al instante en el escritorio, y al revés.

Al encender el PC, el acceso móvil puede tardar un poco en volver: Yarbis espera a que Tailscale conecte y lo publica solo. Mientras tanto, la app del móvil abre su interfaz y avisa de que no hay conexión.

Alternativa sin Tailscale: "IP de la red (HTTP)", eligiendo una IP propia; requiere reiniciar Yarbis y no se puede instalar como app (sin HTTPS).

"Renovar" o "Revocar" desconecta los móviles emparejados sin afectar a la app de escritorio.

## 10. Yarbis en segundo plano
Al cerrar la ventana, Yarbis se queda en la **bandeja del sistema** (junto al reloj): el móvil, Telegram y las tareas programadas siguen funcionando. Clic en el icono para volver a abrirlo; **Salir de Yarbis** en su menú lo cierra del todo.

En **Ajustes → Segundo plano** puedes desactivarlo e **iniciar Yarbis con el sistema** (arranca directo en la bandeja). Se activa solo al encender el acceso móvil o Telegram, para que sigan funcionando tras reiniciar el equipo.

### Servicio sin escritorio (servidores)
En un equipo sin escritorio (p. ej. un servidor Linux) puedes usar el servicio de usuario. Con la app de escritorio no hace falta: si lo tienes instalado, Ajustes → Segundo plano ofrece quitarlo con un botón.

```powershell
yarbis service install    # al iniciar sesion, como tu usuario
yarbis service status
yarbis service uninstall
```

- **Cómo se instala**: en Windows es una Tarea programada; en Linux, `systemd --user`; en macOS, un LaunchAgent. Nunca se ejecuta como administrador.
- **App y servicio a la vez**: comparten los datos, y solo uno de los dos ejecuta las tareas.
- **Dónde está `yarbis`**: la CLI de la app instalada es el Python empaquetado con `-m yarbis`:
  - Windows: `%LOCALAPPDATA%\Yarbis\engine\python.exe -m yarbis` (carpeta de instalación por defecto).
  - macOS: `/Applications/Yarbis.app/Contents/Resources/engine/bin/python3 -m yarbis`.
  - Linux (`.deb`): `/usr/lib/Yarbis/engine/bin/python3 -m yarbis`. El AppImage no expone la CLI: para el servicio usa el `.deb` o instala el motor con `uv tool install ./engine`.

## 11. Apariencia e icono

En **Ajustes → Apariencia** eliges:
- tema (6, en claro u oscuro);
- color de acento, tipo y tamaño de letra, densidad y ancho del chat;
- nombre y avatar del asistente;
- **el icono de la app**: Orbe, Orbe con tu acento, Oscuro, Claro, tu Avatar o una imagen propia.

Los cambios se ven al momento y se aplican al pulsar *Guardar*.

El icono cambia en la ventana, la barra de tareas, la bandeja y la app del celular. No cambian:
- los accesos directos que creó el instalador;
- el Dock de macOS.

En el celular, el icono nuevo puede tardar en aparecer; si quieres verlo ya, reinstala la app.

## 12. CLI
| Comando | Para qué |
|---|---|
| `yarbis chat` | Conversar en el terminal |
| `yarbis doctor` | Diagnóstico del entorno |
| `yarbis config show / provider / mode / workspace` | Ver y cambiar ajustes |
| `yarbis secret set <nombre>` | Guardar una clave en el keyring |
| `yarbis import-legacy <state.json>` | Importar datos de Yarbis 0.x |
| `yarbis serve` | API local (la usa la app) |
| `yarbis mcp-serve` | Servidor MCP por stdio |
| `yarbis service …` | Servicio de usuario |

## 13. Problemas frecuentes
- **"No hay proveedor" o no responde**: revisa Ajustes → Modelo y ejecuta `yarbis doctor`. Con Ollama, comprueba que está abierto y que el modelo está descargado.
- **El modelo no usa herramientas**: elige un modelo con *tool calling*. El catálogo de Ajustes lo indica.
- **El navegador no arranca**: hace falta Edge o Chrome instalado.
- **macOS dice que la app está dañada o no se puede abrir**: no está notarizada por Apple. Ejecuta `xattr -dr com.apple.quarantine /Applications/Yarbis.app` o ábrela con clic derecho → Abrir.
- **El AppImage no arranca en Linux**: algunas distribuciones necesitan `libfuse2` (`sudo apt install libfuse2`). También puedes usar el `.deb`.
- **Linux sin escritorio**: sin keyring, Yarbis arranca igual, pero no puede guardar claves (Telegram, acceso móvil). Instala un backend de keyring (p. ej. `gnome-keyring`) o usa variables de entorno con los proveedores.
