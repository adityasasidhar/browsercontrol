"""Emulation tools: devices, viewport, geolocation, timezone, color scheme, throttling.

Settings apply to every open tab of the caller's session and are re-applied to
tabs opened later. emulate(reset=True) undoes all of them.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from fastmcp import FastMCP
from fastmcp.utilities.types import Image
from playwright.async_api import Page

from browsercontrol import emulation
from browsercontrol.browser import browser
from browsercontrol.config import config
from browsercontrol.tools._summary import get_screenshot_with_summary

logger = logging.getLogger(__name__)

NETWORK_CHOICES = (*emulation.NETWORK_PROFILES, "offline", "none")


def _desktop_size() -> dict[str, int]:
    """The configured viewport, which clearing the device or resetting restores."""
    return {"width": config.viewport_width, "height": config.viewport_height}


async def _each_tab(apply: Callable[[Page], Awaitable[None]]) -> None:
    """Apply a setting to every open tab of the caller's session."""
    context = browser.page.context
    for page in context.pages:
        if not page.is_closed():
            await apply(page)


def register_emulation_tools(mcp: FastMCP) -> None:
    """Register emulation tools with the MCP server."""

    @mcp.tool()
    async def list_devices(contains: str = "") -> str:
        """
        List device names for session(action="create") and Chromium's emulate(device=...).

        Args:
            contains: Only names containing this (case-insensitive), e.g. "iphone"
        """
        await browser.ensure_started()
        names = sorted(n for n in browser.devices() if contains.lower() in n.lower())
        if not names:
            return f"No devices match {contains!r}."
        return f"{len(names)} device(s):\n" + "\n".join(f"  {n}" for n in names)

    async def _device(name: str) -> str:
        if name.lower() in ("", "none", "desktop"):
            descriptor: dict[str, Any] | None = None
            browser.session.emulation.pop("device", None)
        else:
            descriptor = browser.device_descriptor(name)
            browser.session.emulation["device"] = descriptor
        # A device brings its own screen size; an earlier explicit viewport no longer applies.
        browser.session.emulation.pop("viewport", None)

        async def apply(page: Page) -> None:
            await emulation.apply_device(page, descriptor)

        await _each_tab(apply)
        await browser.page.reload()
        await browser.settle()
        size = descriptor["viewport"] if descriptor else _desktop_size()
        browser.log_action("emulate_device", device=name if descriptor else None, viewport=size)
        what = f"Emulating {name}" if descriptor else "Device emulation cleared"
        return f"{what} (page reloaded)"

    async def _viewport(width: int, height: int) -> str:
        # Validate before applying: a zero/negative viewport makes every
        # subsequent screenshot fail, which would break every other tool.
        if width < 1 or height < 1:
            raise ValueError(
                f"Invalid viewport {width}x{height}: width and height must be at least 1."
            )
        size = {"width": width, "height": height}
        browser.session.emulation["viewport"] = size

        async def apply(page: Page) -> None:
            await page.set_viewport_size(size)  # type: ignore[arg-type]

        await _each_tab(apply)
        browser.log_action("emulate_viewport", width=width, height=height)
        return f"Viewport set to {width}x{height}"

    async def _geolocation(latitude: float, longitude: float, accuracy: float) -> str:
        context = browser.page.context
        await context.grant_permissions(["geolocation"])
        await context.set_geolocation(
            {"latitude": latitude, "longitude": longitude, "accuracy": accuracy}
        )
        browser.session.emulation["geolocation"] = (latitude, longitude, accuracy)
        browser.log_action(
            "emulate_geolocation", latitude=latitude, longitude=longitude, accuracy=accuracy
        )
        return f"Geolocation set to {latitude}, {longitude} (±{accuracy}m)"

    async def _timezone(timezone_id: str) -> str:
        if timezone_id:
            browser.session.emulation["timezone"] = timezone_id
        else:
            browser.session.emulation.pop("timezone", None)

        async def apply(page: Page) -> None:
            await emulation.apply_timezone(page, timezone_id or None)

        await _each_tab(apply)
        browser.log_action("emulate_timezone", timezone=timezone_id)
        return f"Timezone set to {timezone_id}" if timezone_id else "Timezone reset"

    async def _color_scheme(scheme: str) -> str:
        if scheme not in emulation.COLOR_SCHEMES:
            raise ValueError(f"color_scheme must be one of {', '.join(emulation.COLOR_SCHEMES)}")
        browser.session.emulation["color_scheme"] = scheme

        async def apply(page: Page) -> None:
            await page.emulate_media(color_scheme=scheme)  # type: ignore[arg-type]

        await _each_tab(apply)
        await browser.settle(1000)
        browser.log_action("emulate_color_scheme", scheme=scheme)
        return f"Color scheme set to {scheme}"

    async def _network(profile: str) -> str:
        if profile not in NETWORK_CHOICES:
            raise ValueError(f"network must be one of {', '.join(NETWORK_CHOICES)}")
        context = browser.page.context
        await context.set_offline(profile == "offline")
        if profile == "offline":
            browser.session.emulation["offline"] = True  # reported by emulate(); never replayed
        else:
            browser.session.emulation.pop("offline", None)
        speed = profile if profile in emulation.NETWORK_PROFILES else None
        if speed:
            browser.session.emulation["network"] = speed
        else:
            browser.session.emulation.pop("network", None)

        # Offline is Playwright's; a CDP "no throttling" call would turn it back on.
        if profile == "offline":
            message = 'Network is offline; emulate(network="none") restores it'
        elif browser.engine == "firefox":
            message = "Network restored"
        else:

            async def apply(page: Page) -> None:
                await emulation.apply_network(page, speed)

            await _each_tab(apply)
            message = f"Network throttled to {speed}" if speed else "Network throttling removed"
        browser.log_action("emulate_network", profile=profile)
        return message

    async def _reset() -> str:
        context = browser.page.context
        browser.session.emulation.clear()
        await context.clear_permissions()
        await context.set_offline(False)

        async def apply(page: Page) -> None:
            if browser.engine == "firefox":
                await page.set_viewport_size(_desktop_size())  # type: ignore[arg-type]
            else:
                await emulation.apply_device(page, None)
                await emulation.apply_timezone(page, None)
                await emulation.apply_network(page, None)
            # "null" removes the override; None would leave the color scheme as it is.
            await page.emulate_media(color_scheme="null")

        await _each_tab(apply)
        await browser.page.reload()
        await browser.settle()
        browser.log_action("emulate_reset", viewport=_desktop_size())
        return "Emulation reset (page reloaded)"

    def _current() -> str:
        settings = browser.session.emulation
        if not settings:
            return "No emulation is active."
        lines = ["Active emulation:"]
        for key, value in settings.items():
            if key == "device" and isinstance(value, dict):
                value = value.get("user_agent", "custom device")[:60]
            elif key == "viewport" and isinstance(value, dict):
                value = f"{value['width']}x{value['height']}"
            lines.append(f"  {key}: {value}")
        return "\n".join(lines)

    @mcp.tool()
    async def emulate(
        device: str | None = None,
        width: int | None = None,
        height: int | None = None,
        color_scheme: Literal["dark", "light", "no-preference"] | None = None,
        timezone: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        accuracy: float = 10.0,
        network: Literal["slow-3g", "fast-3g", "4g", "offline", "none"] | None = None,
        reset: bool = False,
    ) -> str | tuple[str, Image]:
        """
        Emulate a device, screen size, color scheme, timezone, location, or slow network.

        Set any of the options in one call; settings apply to every tab of the session
        and to tabs opened later, until changed or reset. With no options, it reports
        the active emulation, offline mode and an explicit viewport size included. Returns the screenshot when the page's look changes
        (device, viewport, color scheme, reset).

        A device sets screen size, user agent, and touch input (the page reloads);
        "none" goes back to the desktop. Pixel ratio and the mobile layout viewport
        need a new context: use session(action="create", device=...) for a fully
        faithful device on Chromium. Changing the device or timezone in an existing
        session, and throttling network speed, require Chromium.

        Args:
            device: A device from list_devices(), e.g. "iPhone 13" or "Pixel 7"; "none" clears it
            width: Viewport width in pixels (with height)
            height: Viewport height in pixels (with width)
            color_scheme: prefers-color-scheme: "dark", "light", or "no-preference"
            timezone: IANA name such as "America/New_York" or "Asia/Tokyo"; "" resets it
            latitude: Fake location latitude in degrees, e.g. 51.5074 (with longitude);
                also grants the geolocation permission
            longitude: Fake location longitude in degrees, e.g. -0.1278 (with latitude)
            accuracy: Location accuracy radius in meters (default 10)
            network: "slow-3g", "fast-3g", "4g", "offline", or "none" to remove throttling
            reset: Undo all emulation (device, viewport size, location,
                timezone, color scheme, throttling); use it alone
        """
        others = (device, width, height, color_scheme, timezone, latitude, longitude, network)
        try:
            if reset and any(v is not None for v in others):
                raise ValueError("reset=True undoes everything; don't combine it with settings")
            if (width is None) != (height is None):
                raise ValueError("give width and height together")
            if (latitude is None) != (longitude is None):
                raise ValueError("give latitude and longitude together")
            await browser.ensure_started()
            if browser.engine == "firefox" and (
                device is not None or timezone is not None or network in emulation.NETWORK_PROFILES
            ):
                raise ValueError("Device switching, timezone, and network speed require Chromium.")
            if reset:
                done = [await _reset()]
            else:
                done = []
                if device is not None:
                    done.append(await _device(device))
                if width is not None and height is not None:
                    done.append(await _viewport(width, height))
                if latitude is not None and longitude is not None:
                    done.append(await _geolocation(latitude, longitude, accuracy))
                if timezone is not None:
                    done.append(await _timezone(timezone))
                if network is not None:
                    done.append(await _network(network))
                if color_scheme is not None:
                    done.append(await _color_scheme(color_scheme))
            if not done:
                return _current()
            message = ". ".join(done) + "."
            if reset or device is not None or width is not None or color_scheme is not None:
                image, summary = await get_screenshot_with_summary(browser)
                return f"{message}\n\n{summary}", image
            return message
        except Exception as e:
            logger.error(f"Emulate failed: {e}")
            raise RuntimeError(f"Emulate failed: {e}")

    logger.debug("Registered emulation tools")
