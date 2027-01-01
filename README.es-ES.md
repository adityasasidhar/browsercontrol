<p align="center">
  <img alt="BrowserControl: una mascota con forma de ordenador retro sonriente entre dos páginas web cuyos botones y campos llevan recuadros rojos numerados" src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/banner.png" width="100%"/>
</p>

<h3 align="center">Un navegador real para tu agente de IA</h3>

<p align="center">
  Automatización de navegador con Set of Marks · servidor MCP · <b>39 herramientas</b>
</p>

<p align="center">
  <a href="https://pypi.org/project/browsercontrol/"><img src="https://img.shields.io/pypi/v/browsercontrol?label=pypi&color=ef4444" alt="PyPI"></a>
  <a href="https://pypi.org/project/browsercontrol/"><img src="https://img.shields.io/pypi/pyversions/browsercontrol" alt="Python"></a>
  <a href="https://pepy.tech/projects/browsercontrol"><img src="https://static.pepy.tech/badge/browsercontrol" alt="Total downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/adityasasidhar/browsercontrol" alt="Licencia MIT"></a>
  <br>
  <a href="https://adityasasidhar.github.io/browsercontrol/"><img src="https://img.shields.io/badge/docs-en_inglés-7c5cff?logo=readthedocs&logoColor=white" alt="Documentación"></a>
  <a href="https://adityasasidhar.github.io/browsercontrol/reference/"><img src="https://img.shields.io/badge/MCP-39_herramientas-7c5cff?logo=modelcontextprotocol&logoColor=white" alt="39 herramientas MCP"></a>
  <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.adityasasidhar/browsercontrol"><img src="https://img.shields.io/badge/Registro_MCP-publicado-555" alt="Registro MCP"></a>
</p>

<p align="center">
  <a href="https://adityasasidhar.github.io/browsercontrol/guide/quickstart">Inicio rápido</a> ·
  <a href="https://adityasasidhar.github.io/browsercontrol/recipes/">Recetas</a> ·
  <a href="README.md">English</a>
</p>

<p align="center">
  <b>BrowserControl es un servidor <a href="https://modelcontextprotocol.io">MCP</a> que permite a Claude, Codex, Cursor, VS Code o cualquier otro cliente MCP manejar un navegador Chromium o Firefox real en tu equipo.</b>
  Después de actuar sobre una página, el agente recibe una captura de pantalla con <b>un recuadro numerado sobre cada botón, enlace y campo</b>, y la misma lista en texto.
  Para pulsar el botón marcado con el 5, llama a <code>click(5)</code>. Sin selectores CSS y sin adivinar coordenadas.
</p>

<p align="center">
  <b>Funciona en local. Conserva tus sesiones. Sirve en cualquier sitio, incluidos iframes y shadow DOM.</b>
</p>

<p align="center">
  <img alt="Grabación real en nationalrail.co.uk: el agente rechaza las cookies, abre el planificador de viajes, escribe Kings Cross y Edinburgh en campos numerados y elige cada estación de las sugerencias, desmarca una casilla de Booking.com y consulta horarios y precios, mientras una transcripción junto al navegador muestra cada llamada a BrowserControl" src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/demo.webp" width="100%">
</p>

## Comparativa

El mismo agente y el mismo modelo en dos pruebas públicas, cambiando solo el servidor de navegador. [REAL](https://github.com/agi-inc/agisdk) tiene tareas cotidianas en copias funcionales de sitios populares, como reservar mesa o responder correos. [MiniWoB++](https://miniwob.farama.org/) tiene tareas pequeñas, como rellenar formularios, elegir fechas y arrastrar elementos.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/benchmark-dark-es.png">
  <img alt="Gráficos de barras que comparan BrowserControl, Playwright MCP y Chrome DevTools MCP, en ese orden. REAL, 100 tareas. Tareas superadas: 71 %, 64 % y 59 %. Pasos por tarea: 21,7, 28,2 y 29,4. Tokens de entrada por tarea: 470 K, 796 K y 1,09 M. Coste por tarea: 0,0073 $, 0,0101 $ y 0,0127 $. Tiempo mediano: 72, 68 y 77 segundos. MiniWoB++, 34 tareas, tres rondas. Tareas superadas: 98 %, 95 % y 91 %. Pasos por tarea: 6,7, 10,5 y 11,0. Tokens de entrada por tarea: 69 K, 91 K y 153 K. Coste por tarea: 0,0023 $, 0,0024 $ y 0,0036 $. Tiempo mediano: 14,4, 21,0 y 23,2 segundos." src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/benchmark-light-es.png" width="100%">
</picture>

<sub>Por tarea, con el coste a precio de lista: OpenCode con DeepSeek V4.1 Flash, `@playwright/mcp` 0.0.88, `chrome-devtools-mcp` 1.17.0 y la carga de herramientas bajo demanda de OpenCode desactivada, de diciembre de 2026 a enero de 2027. **REAL:** una ronda en 100 de sus 121 tareas (10 no estaban disponibles y 11 tenían una puntuación poco fiable). La ventaja de BrowserControl sobre Playwright en tareas superadas puede deberse al azar, y su tiempo medio fue el más largo: 85 s, frente a 74 s y 73 s. Ningún servidor podía superar seis de las tareas. **MiniWoB++:** BrowserControl se mejoró usando estas mismas tareas y se ejecutó más tarde que los otros dos, así que los tiempos son aproximados, y las diferencias en tareas superadas pueden deberse al azar. Para ejecutarla tú mismo, consulta [`evals/`](https://github.com/adityasasidhar/browsercontrol/tree/main/evals).</sub>

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/getting-started/installation/). Todo lo demás, incluido el navegador, se prepara en el primer arranque.

**Codex** (instala el servidor MCP local y la skill de BrowserControl):

```bash
codex plugin marketplace add adityasasidhar/browsercontrol
codex plugin add browsercontrol@browsercontrol
```

**Claude Code** (instala el servidor y una skill que le enseña a Claude a usarlo):

```text
/plugin marketplace add adityasasidhar/browsercontrol
/plugin install browsercontrol@browsercontrol
```

**OpenCode 2** (instala el servidor MCP local y la skill de BrowserControl):

```bash
opencode plugin add github:adityasasidhar/browsercontrol
```

**VS Code o Cursor:** con un clic.

<a href="https://insiders.vscode.dev/redirect/mcp/install?name=browsercontrol&amp;config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22browsercontrol%22%5D%7D"><img src="https://img.shields.io/badge/VS_Code-Instalar-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white" alt="Instalar en VS Code"></a>
<a href="https://cursor.com/en/install-mcp?name=browsercontrol&amp;config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJicm93c2VyY29udHJvbCJdfQ%3D%3D"><img src="https://img.shields.io/badge/Cursor-Instalar-000000?style=flat-square&logo=cursor&logoColor=white" alt="Instalar en Cursor"></a>

**Cualquier otro cliente:** añade esto a su configuración MCP.

```json
{
  "mcpServers": {
    "browsercontrol": {
      "command": "uvx",
      "args": ["browsercontrol"]
    }
  }
}
```

Reinicia el cliente y listo. La configuración para Claude Desktop, Gemini CLI, Zed, OpenCode y otros está en la [guía de clientes](https://adityasasidhar.github.io/browsercontrol/guide/clients).

## Qué puede hacer tu agente

| | |
| --- | --- |
| **Navegar** | Abrir páginas, hacer clic, escribir, desplazarse, pasar el ratón, arrastrar y pulsar teclas. `find("Checkout")` busca en toda la página, no solo en lo visible. |
| **Agrupar pasos** | `act([...])` ejecuta varios pasos en una sola llamada y devuelve una sola captura, lo que ahorra tiempo y tokens. |
| **Rellenar formularios** | Elegir en desplegables, marcar casillas y subir archivos. |
| **Leer y extraer** | Obtener una página en Markdown, sacar tablas y enlaces, o extraer campos a JSON. |
| **Pestañas y sesiones** | Trabajar con varias pestañas, o abrir sesiones aisladas en paralelo, cada una con sus propias cookies. |
| **Depurar** | Leer los logs de la consola, los errores de la página y las peticiones de red con sus cabeceras y cuerpos. Exportar un archivo HAR. |
| **Probar casos límite** | Simular o bloquear respuestas de una API, ralentizar la red, quedarse sin conexión y emular móviles, ubicaciones, zonas horarias y el modo oscuro. |
| **Grabar** | Guardar trazas de Playwright y convertir lo que hizo el agente en un test de Playwright que se puede ejecutar. |

Consulta [las 39 herramientas](https://adityasasidhar.github.io/browsercontrol/reference/), con todos sus parámetros.

## Configuraciones habituales

**Ejecutarlo oculto.** El navegador abre una ventana visible por defecto. Para ejecutarlo sin ventana (servidores, CI), define `BROWSER_HEADLESS`:

```json
"browsercontrol": {
  "command": "uvx",
  "args": ["browsercontrol"],
  "env": { "BROWSER_HEADLESS": "true" }
}
```

**Usar Firefox.** Añade `"BROWSER_ENGINE": "firefox"` al `env` de tu servidor MCP, o inícialo con `uvx browsercontrol --browser firefox`. BrowserControl descarga el Firefox de Playwright la primera vez y guarda su perfil en `~/.browsercontrol/user_data-firefox`. Chromium es el predeterminado.

**Usar tu propio Chrome.** Con el motor Chromium predeterminado (no con Firefox), abre Chrome con `--remote-debugging-port=9222` y pídele al agente que se conecte. Abre su propia pestaña y no toca las tuyas. [Cómo configurarlo](https://adityasasidhar.github.io/browsercontrol/recipes/your-chrome).

**Usar tu propio Firefox.** Carga en Firefox la extensión BrowserControl desde este repositorio (pronto estará en addons.mozilla.org), pídele al agente que se conecte a Firefox, escribe en la extensión el código de emparejamiento que te muestra y elige **Share this tab** en la pestaña que debe usar. El agente solo ve y actúa en las pestañas que compartes, con las herramientas básicas: navegar, buscar, hacer clic, escribir, formularios, esperar, pasos en lote con `act` y leer la página. [Cómo configurarlo](https://adityasasidhar.github.io/browsercontrol/recipes/your-firefox).

**Compartir un navegador entre clientes.** Ejecútalo como servidor HTTP y apunta tus clientes a `http://127.0.0.1:8000/mcp`:

```bash
uvx browsercontrol --transport http
BROWSER_AUTH_TOKENS="alice:$(openssl rand -hex 32),bob:$(openssl rand -hex 32)" \
  uvx browsercontrol --transport http --isolate-clients   # una sesión separada por cliente
```

El aislamiento necesita un token por cliente: los clientes que usan el protocolo MCP actual se distinguen por su token con nombre en `BROWSER_AUTH_TOKENS`.

**Limitar adónde puede ir.** Permite solo ciertos sitios con `BROWSER_ALLOWED_DOMAINS` (separados por comas; incluye subdominios). Las herramientas de navegación rechazan todo lo demás, y siempre rechazan las URL `javascript:`, `file:`, `data:` y `chrome:` salvo que definas `BROWSER_ALLOW_UNSAFE_SCHEMES=true`:

```json
"env": { "BROWSER_ALLOWED_DOMAINS": "example.com,docs.python.org" }
```

**Proteger el servidor HTTP.** Define `BROWSER_AUTH_TOKEN` y el servidor rechaza las solicitudes sin `Authorization: Bearer <token>`:

```bash
BROWSER_AUTH_TOKEN="$(openssl rand -hex 32)" uvx browsercontrol --transport http
```

**Gastar menos tokens.** Las capturas son la mayor parte del consumo de tokens de un agente, así que por defecto se envían en WebP y con 1024 píxeles de ancho. Para gastar menos, ofrece solo las herramientas de uso diario, o pide al agente que llame a `set_response_mode("diff")` para recibir una captura solo cuando la página cambie:

```json
"env": { "BROWSER_TOOLSETS": "core" }
```

Para conservar todas las herramientas pero listar solo las de uso diario, define `BROWSER_TOOL_LOADING` como `on-demand`: el agente busca las demás cuando las necesita.

Para capturas a tamaño completo y sin pérdida, define `BROWSER_IMAGE_MAX_WIDTH` como `0` y `BROWSER_IMAGE_FORMAT` como `png`.

Todos los ajustes están en [Configuración](https://adityasasidhar.github.io/browsercontrol/reference/configuration).

## Conviene saber

- **Se ejecuta en local.** El navegador corre en tu equipo. Nada pasa por un servidor de BrowserControl.
- **Las sesiones se conservan.** Los perfiles están en `~/.browsercontrol/user_data` (Chromium) y `~/.browsercontrol/user_data-firefox` (Firefox), así que los sitios donde inicias sesión siguen con la sesión abierta entre usos.
- **Está pensado para modelos con visión.** Por defecto, las acciones devuelven una imagen. Eso le da al agente la imagen completa, pero gasta más tokens que las herramientas solo de texto; `set_response_mode` reduce o desactiva las imágenes. Mira [cómo se compara](https://adityasasidhar.github.io/browsercontrol/concepts/comparison) con otros enfoques.
- **El modo HTTP no tiene autenticación salvo que definas `BROWSER_AUTH_TOKEN`.** Mantenlo en `127.0.0.1` salvo que definas un token o pongas algo delante.
- **¿Algo no funciona?** Revisa la [solución de problemas](https://adityasasidhar.github.io/browsercontrol/help/troubleshooting) o [abre un issue](https://github.com/adityasasidhar/browsercontrol/issues).

## Para agentes

La documentación también está pensada para que la lean agentes: [`llms.txt`](https://adityasasidhar.github.io/browsercontrol/llms.txt) enumera todas las páginas, [`llms-full.txt`](https://adityasasidhar.github.io/browsercontrol/llms-full.txt) las reúne en un solo archivo, y [`tools.json`](https://adityasasidhar.github.io/browsercontrol/tools.json) lista cada herramienta con sus parámetros. Cualquier página de la documentación está disponible en Markdown añadiendo `.md` a su dirección.

## Contribuir

Los informes de errores, las correcciones y las herramientas nuevas son bienvenidos.

```bash
git clone https://github.com/adityasasidhar/browsercontrol && cd browsercontrol
uv sync && uv run playwright install chromium
uv run pytest
```

La [guía de contribución](https://adityasasidhar.github.io/browsercontrol/project/contributing) explica las comprobaciones, cómo añadir una herramienta y cómo trabajar en la documentación. Lee también [CONTRIBUTING.md](CONTRIBUTING.md).

## Licencia

[MIT](LICENSE)
