---
title: Emulation
description: Devices, viewport size, dark mode, timezones, locations, and network throttling.
---

# Emulation

Settings apply to every tab in the session, including tabs opened later, and stay until `emulate(reset=True)`.

| Tool | Does | Returns |
| --- | --- | --- |
| [`emulate`](#emulate) | Emulate a device, screen size, color scheme, timezone, location, or slow network. | text, or text + screenshot |
| [`list_devices`](#list_devices) | List device names for session(action="create") and Chromium's emulate(device=...). | text |

## `emulate` {#emulate}

Emulate a device, screen size, color scheme, timezone, location, or slow network.

```python
emulate(device: str | None = None, width: int | None = None, height: int | None = None, color_scheme: Literal['dark', 'light', 'no-preference'] | None = None, timezone: str | None = None, latitude: float | None = None, longitude: float | None = None, accuracy: float = 10.0, network: Literal['slow-3g', 'fast-3g', '4g', 'offline', 'none'] | None = None, reset: bool = False)
```

Returns text, or text and a fresh annotated screenshot, depending on the action (see below).

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `device` | `str \| None` | `None` | A device from list_devices(), e.g. "iPhone 13" or "Pixel 7"; "none" clears it |
| `width` | `int \| None` | `None` | Viewport width in pixels (with height) |
| `height` | `int \| None` | `None` | Viewport height in pixels (with width) |
| `color_scheme` | `Literal["dark", "light", "no-preference"] \| None` | `None` | prefers-color-scheme: "dark", "light", or "no-preference" |
| `timezone` | `str \| None` | `None` | IANA name such as "America/New_York" or "Asia/Tokyo"; "" resets it |
| `latitude` | `float \| None` | `None` | Fake location latitude in degrees, e.g. 51.5074 (with longitude); also grants the geolocation permission |
| `longitude` | `float \| None` | `None` | Fake location longitude in degrees, e.g. -0.1278 (with latitude) |
| `accuracy` | `float` | `10.0` | Location accuracy radius in meters (default 10) |
| `network` | `Literal["slow-3g", "fast-3g", "4g", "offline", "none"] \| None` | `None` | "slow-3g", "fast-3g", "4g", "offline", or "none" to remove throttling |
| `reset` | `bool` | `False` | Undo all emulation (device, viewport size, location, timezone, color scheme, throttling); use it alone |

Set any combination of options in one call. Each one applies to every tab in the session, including tabs opened later, until you change it or reset. With no options, `emulate()` reports what is active: device, viewport size, color scheme, timezone, location, throttling, and offline mode.

Firefox supports viewport size, color scheme, geolocation, offline mode, and reset. Changing the device or timezone within a session and throttling network speed require Chromium.

| Option | Does |
| --- | --- |
| `device` | Sets the device's screen size, user agent, and touch input, then reloads. `"none"` returns to the desktop viewport. Pixel ratio and the mobile layout viewport need a new context: use [`session("create", name, device=…)`](/reference/sessions#session) for a fully faithful device. |
| `width`, `height` | Resizes the viewport of every tab, including tabs opened later. Give both. A later `device` replaces it with the device's size. |
| `color_scheme` | Sets `prefers-color-scheme` to `dark`, `light`, or `no-preference`. |
| `timezone` | IANA names such as `America/New_York` or `Asia/Tokyo`. `""` resets. |
| `latitude`, `longitude`, `accuracy` | Reports a fake location to sites and grants them the geolocation permission. Give latitude and longitude together. |
| `network` | `slow-3g`, `fast-3g`, `4g` (Chrome DevTools' presets), `offline`, or `none` to restore the network. |
| `reset` | Undoes device, viewport size, geolocation, timezone, color scheme, throttling, and offline mode at once, and reloads. Use it alone. |

The result carries a screenshot when the page's look changes (`device`, `width`/`height`, `color_scheme`, `reset`); otherwise it is text only.

```text
→ emulate(device="iPhone 13", color_scheme="dark")
→ emulate(width=1024, height=768)
→ emulate(timezone="Asia/Tokyo", latitude=35.68, longitude=139.69)
→ emulate(network="slow-3g")
→ emulate()
Active emulation:
  timezone: Asia/Tokyo
  network: slow-3g
→ emulate(reset=True)
```

## `list_devices` {#list_devices}

List device names for `session(action="create")` and Chromium's `emulate(device=...)`.

```python
list_devices(contains: str = '')
```

Returns text only.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `contains` | `str` | `""` | Only names containing this (case-insensitive), e.g. "iphone" |

Playwright's device catalog: about 140 phones, tablets, and desktops. `contains` filters by name.

## See also

- [Mobile & dark mode](/recipes/responsive)
- [Test edge states](/recipes/edge-states)
