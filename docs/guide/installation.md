---
title: Installation
description: Requirements and every way to install BrowserControl, plus how it picks a browser on first launch.
---

# Installation

BrowserControl needs Python 3.11.5 or newer and runs on Linux, macOS, and Windows. Allow about 300 MB if it has to download Chromium.

## Choose how to run it

Most people don't install anything: their MCP client runs `uvx browsercontrol`, which fetches the package on first use. Install it yourself when you want a fixed version or a command on your `PATH`.

::: code-group

```bash [uvx]
# Nothing to install. Use this as your client's command:
uvx browsercontrol
```

```bash [uv]
uv tool install browsercontrol
# If uv warns that its tool directory is not on PATH:
uv tool update-shell
```

```bash [pip]
python -m pip install browsercontrol
```

```bash [pipx]
pipx install browsercontrol
```

```bash [source]
git clone https://github.com/adityasasidhar/browsercontrol
cd browsercontrol
uv sync
# Client command: uv --directory /absolute/path/to/browsercontrol run browsercontrol
```

:::

If you install into a virtual environment, give your MCP client the full path to that environment's `browsercontrol` executable.

Check the install:

```bash
browsercontrol --help
```

## Launch commands for your client {#launch-commands}

| How you installed | Command | Arguments |
| --- | --- | --- |
| Nothing (with `uvx`) | `uvx` | `["browsercontrol"]` |
| Nothing (with `pipx run`) | `pipx` | `["run", "browsercontrol"]` |
| `uv tool install`, `pip install`, or `pipx install` | `browsercontrol` | none |
| Source checkout | `uv` | `["--directory", "/path/to/browsercontrol", "run", "browsercontrol"]` |

A desktop app may not see the same `PATH` as your terminal. If the client can't find the command, use its full path (`which uvx` prints it).

## How it picks a browser

With the default Chromium engine, BrowserControl looks for a browser in this order:

1. The binary in [`BROWSER_EXECUTABLE_PATH`](/reference/configuration#browser_executable_path), if you set one.
2. Playwright's cached Chromium.
3. An installed Google Chrome, run with its own separate profile so your everyday Chrome data is never touched.
4. If none of those start, it downloads Chromium.

With [`BROWSER_EXTENSION_PATH`](/reference/configuration#browser_extension_path) set, automatic selection uses Playwright's Chromium, since extensions need it.

The download is automatic, but it happens during the first tool call and can take a few minutes, which some clients will time out on. To do it ahead of time, run:

```bash
uvx browsercontrol --install-browser
```

If you installed with pip or uv, use `browsercontrol --install-browser` instead. `python -m playwright install chromium` does the same thing.

::: details Linux needs extra libraries?
Chromium depends on system libraries that minimal Linux images often lack. Install them with:

```bash
uvx browsercontrol --install-browser --with-deps
```

Use `browsercontrol --install-browser --with-deps` if you installed it with pip or uv. This may need `sudo`. `python -m playwright install chromium --with-deps` is equivalent.

If Playwright has no Chromium build for your distribution, point `BROWSER_EXECUTABLE_PATH` at a Chrome or Chromium you already have. See [Troubleshooting](/help/troubleshooting#chromium-won-t-launch).
:::

### Use Firefox {#use-firefox}

Set `"BROWSER_ENGINE": "firefox"` in your MCP client's `env`, or pass `--browser firefox` when starting the server. BrowserControl uses Playwright's Firefox and downloads it if needed. To install it ahead of time, run the first command below. On minimal Linux systems, use the second command to install system libraries too.

~~~bash
uvx browsercontrol --browser firefox --install-browser
uvx browsercontrol --browser firefox --install-browser --with-deps
~~~

Firefox has its own persistent profile. Attaching to Chrome over CDP, loading unpacked Chromium extensions, PDF printing, and some emulation options require Chromium. See [browser settings](/reference/configuration#browser_engine).

The Dockerfile builds a Chromium image by default. Build a Firefox image with `docker build --build-arg BROWSER_ENGINE=firefox -t browsercontrol:firefox .`.

BrowserControl is listed in the official [MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.adityasasidhar/browsercontrol) as `io.github.adityasasidhar/browsercontrol`.

## Next step

[Connect your MCP client →](/guide/clients)
