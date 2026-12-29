<p align="center">
  <img alt="BrowserControl: una mascota con forma de ordenador retro sonriente entre dos páginas web cuyos botones y campos llevan recuadros rojos numerados" src="https://raw.githubusercontent.com/adityasasidhar/browsercontrol/main/assets/banner.png" width="100%"/>
</p>

<h3 align="center">Un navegador real para tu agente de IA</h3>

<p align="center">
  Automatización de navegador con Set of Marks · servidor MCP
</p>

<p align="center">
  <a href="https://pypi.org/project/browsercontrol/"><img src="https://img.shields.io/pypi/v/browsercontrol?label=pypi&color=ef4444" alt="PyPI"></a>
  <a href="https://pypi.org/project/browsercontrol/"><img src="https://img.shields.io/pypi/pyversions/browsercontrol" alt="Python"></a>
  <a href="https://adityasasidhar.github.io/browsercontrol/"><img src="https://img.shields.io/badge/docs-read_the_guide-7c5cff?logo=readthedocs&logoColor=white" alt="Documentación"></a>
  <a href="https://adityasasidhar.github.io/browsercontrol/reference/"><img src="https://img.shields.io/badge/MCP-tools-7c5cff?logo=modelcontextprotocol&logoColor=white" alt="Herramientas MCP"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/adityasasidhar/browsercontrol" alt="Licencia MIT"></a>
</p>

<p align="center">
  <a href="https://adityasasidhar.github.io/browsercontrol/guide/quickstart">Inicio rápido</a> ·
  <a href="https://adityasasidhar.github.io/browsercontrol/recipes/">Recetas</a> ·
  <a href="README.md">English</a>
</p>

**BrowserControl** es un servidor [MCP](https://modelcontextprotocol.io) local que permite a
Claude, Codex, Cursor, VS Code o cualquier otro cliente MCP manejar un navegador Chromium o
Firefox real. Después de cada acción, el agente recibe una captura con un recuadro numerado
sobre cada botón, enlace y campo, y la misma lista en texto. Para pulsar el botón marcado con
el 5, llama a `click(5)`: sin selectores CSS y sin adivinar coordenadas.

La documentación completa está en inglés. Empieza por el
[inicio rápido](https://adityasasidhar.github.io/browsercontrol/guide/quickstart).

## Instalación

Necesitas [uv](https://docs.astral.sh/uv/getting-started/installation/). Todo lo demás,
incluido el navegador, se prepara en el primer arranque.

**Codex:**

```bash
codex plugin marketplace add adityasasidhar/browsercontrol
codex plugin add browsercontrol@browsercontrol
```

**Claude Code:**

```text
/plugin marketplace add adityasasidhar/browsercontrol
/plugin install browsercontrol@browsercontrol
```

**OpenCode 2:**

```bash
opencode plugin add github:adityasasidhar/browsercontrol
```

**Cualquier otro cliente:** configura `uvx browsercontrol` como su servidor MCP de stdio.
Consulta la [guía de clientes](https://adityasasidhar.github.io/browsercontrol/guide/clients)
para Claude Desktop, Gemini CLI, Zed, OpenCode y otros.

## Enlaces

- [Documentación](https://adityasasidhar.github.io/browsercontrol/guide/)
- [Referencia de herramientas](https://adityasasidhar.github.io/browsercontrol/reference/)
- [Recetas](https://adityasasidhar.github.io/browsercontrol/recipes/)
- [Configuración](https://adityasasidhar.github.io/browsercontrol/reference/configuration)
- [Contribuir](https://github.com/adityasasidhar/browsercontrol/blob/main/CONTRIBUTING.md)
- [Licencia MIT](LICENSE)
