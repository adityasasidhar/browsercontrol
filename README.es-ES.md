<p align="center">
  <img alt="BrowserControl: una mascota con forma de ordenador retro sonriente entre dos páginas web cuyos botones y campos llevan recuadros rojos numerados" src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/banner.png" width="100%"/>
</p>

<h3 align="center">Un navegador real para tu agente de IA</h3>

<p align="center">
  Automatización de navegador con Set of Marks · servidor MCP · <b>80 herramientas</b>
</p>

<p align="center">
  <a href="https://pypi.org/project/browsercontrol/"><img src="https://img.shields.io/pypi/v/browsercontrol?label=pypi&color=ef4444" alt="PyPI"></a>
  <a href="https://pypi.org/project/browsercontrol/"><img src="https://img.shields.io/pypi/pyversions/browsercontrol" alt="Python"></a>
  <a href="https://pepy.tech/projects/browsercontrol"><img src="https://static.pepy.tech/badge/browsercontrol" alt="Total downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/adityasasidhar/browsercontrol" alt="Licencia MIT"></a>
  <br>
  <a href="https://adityasasidhar.github.io/browsercontrol/"><img src="https://img.shields.io/badge/docs-en_inglés-7c5cff?logo=readthedocs&logoColor=white" alt="Documentación"></a>
  <a href="https://adityasasidhar.github.io/browsercontrol/reference/"><img src="https://img.shields.io/badge/MCP-80_herramientas-7c5cff?logo=modelcontextprotocol&logoColor=white" alt="80 herramientas MCP"></a>
  <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.adityasasidhar/browsercontrol"><img src="https://img.shields.io/badge/Registro_MCP-publicado-555" alt="Registro MCP"></a>
</p>

<p align="center">
  <a href="https://adityasasidhar.github.io/browsercontrol/guide/quickstart">Inicio rápido</a> ·
  <a href="https://adityasasidhar.github.io/browsercontrol/recipes/">Recetas</a> ·
  <a href="README.md">English</a>
</p>

<p align="center">
  <b>BrowserControl es un servidor <a href="https://modelcontextprotocol.io">MCP</a> que permite a Claude, Codex, Cursor, VS Code o cualquier otro cliente MCP manejar un navegador Chromium o Firefox real en tu equipo.</b>
  Después de cada acción, el agente recibe una captura de pantalla con <b>un recuadro numerado sobre cada botón, enlace y campo</b>, y la misma lista en texto.
  Para pulsar el botón marcado con el 5, llama a <code>click(5)</code>. Sin selectores CSS y sin adivinar coordenadas.
</p>

<p align="center">
  <b>Funciona en local. Conserva tus sesiones. Sirve en cualquier sitio, incluidos iframes y shadow DOM.</b>
</p>

<p align="center">
  <img alt="Grabación real en nationalrail.co.uk: el agente rechaza las cookies, abre el planificador de viajes, escribe Kings Cross y Edinburgh en campos numerados y elige cada estación de las sugerencias, desmarca una casilla de Booking.com y consulta horarios y precios, mientras una transcripción junto al navegador muestra cada llamada a BrowserControl" src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/demo.webp" width="100%">
</p>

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

## Pruébalo

Pídele a tu agente algo que necesite un navegador:

> Abre Hacker News y dime las tres noticias principales.

> Entra en mi app en localhost:3000, regístrate con una cuenta de prueba y dime si algo falla.

> Busca el vuelo más barato de Berlín a Lisboa para el próximo viernes y enséñame las opciones.

## Cómo funciona

Cada vez que el agente hace algo, BrowserControl espera a que la página se estabilice, hace una captura, numera todo lo que se puede usar y devuelve ambas cosas:

```text
Clicked element 5

Found 23 interactive elements:
  [1] a - Home
  [2] input[search] - Search products
  [3] button - Search
  [4] a - Sign in
  ...
```

El agente mira la imagen para entender la página y elige un número para su siguiente acción. Los números se rehacen después de cada paso, así que siempre coinciden con lo que hay en pantalla. Si algo se ha movido o ya no está, la herramienta lo dice en vez de hacer clic en lo que no es.

Esta técnica se llama [Set of Marks](https://adityasasidhar.github.io/browsercontrol/concepts/set-of-marks). Funciona en cualquier sitio, también en los que tienen un HTML desordenado, iframes o shadow DOM.

## Comparativa

El mismo agente y el mismo modelo en 34 tareas web de [MiniWoB++](https://miniwob.farama.org/), como rellenar formularios, elegir fechas y arrastrar elementos, cambiando solo el servidor de navegador:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/benchmark-dark-es.png">
  <img alt="Tabla comparativa. Tareas superadas: BrowserControl 98,0 %, Playwright MCP 95,1 %, Chrome DevTools MCP 91,2 %. Pasos por tarea: 6,7, 10,5 y 11,0. Tiempo mediano por tarea: 14,4, 21,0 y 23,2 segundos. Tokens de entrada por tarea: 69,1 K, 90,6 K y 153,1 K. Coste por tarea: 0,0023 $, 0,0024 $ y 0,0036 $." src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/benchmark-light-es.png" width="100%">
</picture>

<sub>Tres rondas por servidor (102 ejecuciones cada uno) en diciembre de 2026, con medias salvo que se indique y coste a precio de lista: OpenCode con DeepSeek V4.1 Flash, `@playwright/mcp` 0.0.88, `chrome-devtools-mcp` 1.17.0 y la carga de herramientas bajo demanda de OpenCode desactivada. BrowserControl se mejoró usando estas mismas tareas y se ejecutó más tarde que los otros dos, así que los tiempos son aproximados. Las diferencias en tareas superadas son tan pequeñas que pueden deberse al azar. Las páginas de MiniWoB++ son mucho más pequeñas que la mayoría de los sitios reales. Para ejecutarla tú mismo, consulta [`evals/`](https://github.com/adityasasidhar/browsercontrol/tree/main/evals).</sub>

<details>
<summary>Los mismos datos en texto</summary>

| | BrowserControl | Playwright MCP | Chrome DevTools MCP |
|---|---|---|---|
| **Pasos por tarea** | **6,7** | 10,5 | 11,0 |
| **Tiempo por tarea (mediana)** | **14,4 s** | 21,0 s | 23,2 s |
| **Tokens de entrada por tarea** | **69.103** | 90.623 | 153.107 |
| **Coste por tarea** | **0,0023 $** | 0,0024 $ | 0,0036 $ |
| **Tareas superadas** | **100/102** | 97/102 | 93/102 |

</details>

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

Consulta [las 80 herramientas](https://adityasasidhar.github.io/browsercontrol/reference/), con todos sus parámetros.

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
uvx browsercontrol --transport http --isolate-clients   # una sesión separada por cliente
```

**Limitar adónde puede ir.** Permite solo ciertos sitios con `BROWSER_ALLOWED_DOMAINS` (separados por comas; incluye subdominios). Las herramientas de navegación rechazan todo lo demás, y siempre rechazan las URL `javascript:`, `file:`, `data:` y `chrome:` salvo que definas `BROWSER_ALLOW_UNSAFE_SCHEMES=true`:

```json
"env": { "BROWSER_ALLOWED_DOMAINS": "example.com,docs.python.org" }
```

**Proteger el servidor HTTP.** Define `BROWSER_AUTH_TOKEN` y el servidor rechaza las solicitudes sin `Authorization: Bearer <token>`:

```bash
BROWSER_AUTH_TOKEN="$(openssl rand -hex 32)" uvx browsercontrol --transport http
```

Todos los ajustes están en [Configuración](https://adityasasidhar.github.io/browsercontrol/reference/configuration).

## Conviene saber

- **Se ejecuta en local.** El navegador corre en tu equipo. Nada pasa por un servidor de BrowserControl.
- **Las sesiones se conservan.** Los perfiles están en `~/.browsercontrol/user_data` (Chromium) y `~/.browsercontrol/user_data-firefox` (Firefox), así que los sitios donde inicias sesión siguen con la sesión abierta entre usos.
- **Está pensado para modelos con visión.** Cada acción devuelve una imagen. Eso le da al agente la imagen completa, pero gasta más tokens que las herramientas solo de texto. Mira [cómo se compara](https://adityasasidhar.github.io/browsercontrol/concepts/comparison) con otros enfoques.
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
