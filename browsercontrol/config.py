import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

logger = logging.getLogger(__name__)

BROWSER_ENGINES = ("chromium", "firefox")

# How tool results report the page and encode screenshots (see output.py).
RESPONSE_MODES = ("image", "text", "diff", "none")
IMAGE_FORMATS = ("png", "jpeg", "webp")

# Tool groups for BROWSER_TOOLSETS. "core" is the everyday set for browsing tasks.
TOOLSETS = (
    "navigation",
    "interaction",
    "waiting",
    "assertions",
    "forms",
    "content",
    "extraction",
    "tabs",
    "sessions",
    "devtools",
    "network",
    "emulation",
    "recording",
)
CORE_TOOLSETS = ("navigation", "interaction", "waiting", "forms", "content", "tabs")

# A client name from BROWSER_AUTH_TOKENS. Kept short and plain: it shows up in logs.
_CLIENT_NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")


def parse_auth_tokens(raw: str) -> dict[str, str]:
    """Parse ``BROWSER_AUTH_TOKENS`` (``name:token,name:token``) into ``{name: token}``.

    Malformed entries, repeated names and repeated tokens are skipped with a warning that
    names the entry's position but never the token, so a typo fails closed (that client is
    rejected) instead of leaking a secret into the log.
    """
    tokens: dict[str, str] = {}
    for position, entry in enumerate((e.strip() for e in raw.split(",")), start=1):
        if not entry:
            continue
        name, _, token = entry.partition(":")
        name, token = name.strip(), token.strip()
        if not _CLIENT_NAME.fullmatch(name) or not token:
            problem = "is not name:token with a name of letters, digits, '.', '_' or '-'"
        elif name in tokens:
            problem = f"repeats the client name {name!r}"
        elif token in tokens.values():
            problem = "repeats a token already given to another client"
        else:
            tokens[name] = token
            continue
        logger.warning("Ignoring BROWSER_AUTH_TOKENS entry %d: it %s.", position, problem)
    return tokens


def parse_toolsets(raw: str) -> set[str]:
    """Parse ``BROWSER_TOOLSETS`` into toolset names. Empty or ``all`` means every toolset.

    ``core`` expands to the everyday set. Unknown names are skipped with a warning.
    """
    names = {n.strip().lower() for n in raw.split(",") if n.strip()}
    if not names or "all" in names:
        return set(TOOLSETS)
    chosen: set[str] = set()
    for name in sorted(names):
        if name == "core":
            chosen.update(CORE_TOOLSETS)
        elif name in TOOLSETS:
            chosen.add(name)
        else:
            logger.warning(
                "Ignoring unknown toolset %r in BROWSER_TOOLSETS (known: core, all, %s).",
                name,
                ", ".join(TOOLSETS),
            )
    return chosen or set(TOOLSETS)


def _choice(name: str, default: str, choices: tuple[str, ...]) -> str:
    value = os.getenv(name, "").strip().lower()
    if not value:
        return default
    if value not in choices:
        logger.warning("Ignoring %s=%r (expected one of %s).", name, value, ", ".join(choices))
        return default
    return value


_TRUE = ("true", "1", "yes", "on")
_FALSE = ("false", "0", "no", "off")


def _flag(name: str, default: bool = False) -> bool:
    """An on/off setting. Anything but the usual spellings is ignored with a warning."""
    value = os.getenv(name, "").strip().lower()
    if not value:
        return default
    if value not in _TRUE + _FALSE:
        logger.warning("Ignoring %s=%r (expected true or false).", name, value)
        return default
    return value in _TRUE


def _number(name: str, default: int) -> int:
    """A whole-number setting. A bad value is ignored with a warning: raising here, at import,
    would stop the server before the client can show why."""
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        logger.warning("Ignoring %s=%r (expected a whole number); using %d.", name, value, default)
        return default


@dataclass
class Config:
    """Browser control configuration."""

    # Browser settings
    engine: str = "chromium"
    headless: bool = False
    viewport_width: int = 1280
    viewport_height: int = 720
    timeout_ms: int = 30000

    # Paths
    user_data_dir: Path = Path.home() / ".browsercontrol" / "user_data"
    extension_path: Path | None = None
    recordings_dir: Path = Path.home() / ".browsercontrol" / "recordings"
    snapshots_dir: Path = Path.home() / ".browsercontrol" / "snapshots"

    downloads_dir: Path = Path.home() / ".browsercontrol" / "downloads"
    generated_tests_dir: Path = Path.home() / ".browsercontrol" / "generated_tests"
    # Saved login state (cookies + storage) from session(action="save_auth"). Holds secrets.
    auth_dir: Path = Path.home() / ".browsercontrol" / "auth"

    # Attach to an already running Chrome (e.g. http://localhost:9222) instead of
    # launching one, so the agent uses that browser's logged-in sessions.
    cdp_url: str | None = None

    # The loopback port the BrowserControl Firefox extension connects to, and the file
    # holding the secret it paired with (private: it lets the extension drive tabs).
    firefox_port: int = 9233
    firefox_pairing_file: Path = Path.home() / ".browsercontrol" / "firefox-pairing.json"

    # Upper bound for the post-action settle (load, network quiet, DOM quiet).
    settle_timeout_ms: int = 3000

    # Give every MCP client its own isolated browser context automatically.
    isolate_clients: bool = False

    # MCP transport: "stdio" (default), "http" (Streamable HTTP) or "sse".
    transport: str = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000

    # Browser binary to drive. Left unset, Playwright uses its own bundled build.
    executable_path: Path | None = None

    # Bearer token required on the http and sse transports. Unset means no authentication.
    # Env only (never a flag), so it stays out of process lists; hidden from repr.
    auth_token: str | None = field(default=None, repr=False)
    # Named bearer tokens, one per client ({name: token}). The name identifies the client,
    # which is how isolate_clients tells HTTP clients apart on the session-less protocol.
    auth_tokens: dict[str, str] = field(default_factory=dict, repr=False)

    # Navigation policy (see navigation_policy.py). Domains (and their subdomains) that
    # navigation tools may open; empty means no restriction.
    allowed_domains: list[str] = field(default_factory=list)
    # Lift the block on javascript:, file:, data:, chrome: and similar URLs.
    allow_unsafe_schemes: bool = False

    # What tool results carry back (see output.py). Images dominate a result's size.
    response_mode: str = "image"
    # A 1024 px screenshot as WebP (quality 80) is about a third the size of the PNG.
    image_format: str = "webp"
    image_quality: int = 80
    # Downscale screenshots wider than this many pixels; 0 keeps the viewport size.
    # Models bill images by pixel count, so 1024 costs about a third fewer tokens than
    # the 1280 px viewport while the labels and page text stay legible.
    image_max_width: int = 1024
    # Tool groups to register; every group by default.
    toolsets: set[str] = field(default_factory=lambda: set(TOOLSETS))

    # Logging
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Config":
        """Load configuration from environment variables."""
        config = cls()

        # Browser settings
        config.engine = _choice("BROWSER_ENGINE", config.engine, BROWSER_ENGINES)
        config.headless = _flag("BROWSER_HEADLESS", config.headless)
        config.viewport_width = _number("BROWSER_VIEWPORT_WIDTH", config.viewport_width)
        config.viewport_height = _number("BROWSER_VIEWPORT_HEIGHT", config.viewport_height)
        config.timeout_ms = _number("BROWSER_TIMEOUT", config.timeout_ms)

        # Paths
        user_data_dir = os.getenv("BROWSER_USER_DATA_DIR")
        if user_data_dir:
            config.user_data_dir = Path(user_data_dir)

        extension_path = os.getenv("BROWSER_EXTENSION_PATH")
        if extension_path:
            config.extension_path = Path(extension_path)

        executable_path = os.getenv("BROWSER_EXECUTABLE_PATH")
        if executable_path:
            config.executable_path = Path(executable_path)

        config.cdp_url = os.getenv("BROWSER_CDP_URL") or None
        config.firefox_port = _number("BROWSER_FIREFOX_PORT", config.firefox_port)
        config.settle_timeout_ms = _number("BROWSER_SETTLE_TIMEOUT", config.settle_timeout_ms)
        config.isolate_clients = _flag("BROWSER_ISOLATE_CLIENTS")
        config.transport = os.getenv("BROWSER_TRANSPORT", config.transport).lower()
        config.host = os.getenv("BROWSER_HOST", config.host)
        config.port = _number("BROWSER_PORT", config.port)

        # Recordings and snapshots sit beside the profile unless overridden, so
        # pointing BROWSER_USER_DATA_DIR elsewhere keeps them together.
        recordings_dir = os.getenv("BROWSER_RECORDINGS_DIR")
        config.recordings_dir = (
            Path(recordings_dir) if recordings_dir else config.user_data_dir.parent / "recordings"
        )

        snapshots_dir = os.getenv("BROWSER_SNAPSHOTS_DIR")
        config.snapshots_dir = (
            Path(snapshots_dir) if snapshots_dir else config.user_data_dir.parent / "snapshots"
        )

        downloads_dir = os.getenv("BROWSER_DOWNLOADS_DIR")
        config.downloads_dir = (
            Path(downloads_dir) if downloads_dir else config.user_data_dir.parent / "downloads"
        )

        tests_dir = os.getenv("BROWSER_GENERATED_TESTS_DIR")
        config.generated_tests_dir = (
            Path(tests_dir) if tests_dir else config.user_data_dir.parent / "generated_tests"
        )

        auth_dir = os.getenv("BROWSER_AUTH_DIR")
        config.auth_dir = Path(auth_dir) if auth_dir else config.user_data_dir.parent / "auth"

        config.auth_token = os.getenv("BROWSER_AUTH_TOKEN", "").strip() or None
        config.auth_tokens = parse_auth_tokens(os.getenv("BROWSER_AUTH_TOKENS", ""))
        config.allowed_domains = [
            d.strip().lower()
            for d in os.getenv("BROWSER_ALLOWED_DOMAINS", "").split(",")
            if d.strip()
        ]
        config.allow_unsafe_schemes = _flag("BROWSER_ALLOW_UNSAFE_SCHEMES")

        config.response_mode = _choice("BROWSER_RESPONSE_MODE", "image", RESPONSE_MODES)
        config.image_format = _choice("BROWSER_IMAGE_FORMAT", "webp", IMAGE_FORMATS)
        quality = _number("BROWSER_IMAGE_QUALITY", config.image_quality)
        config.image_quality = min(100, max(1, quality))
        config.image_max_width = max(0, _number("BROWSER_IMAGE_MAX_WIDTH", config.image_max_width))
        config.toolsets = parse_toolsets(os.getenv("BROWSER_TOOLSETS", ""))

        # Logging
        config.log_level = os.getenv("LOG_LEVEL", "INFO")

        return config


def redact_url(url: str) -> str:
    """``url`` safe to log or show: login details, query values and fragment masked.

    Hosted CDP endpoints usually carry an API key in the query string
    (``wss://host/?token=...``) or as ``user:key@host``, so a CDP URL is never
    printed as given.
    """
    try:
        parts = urlsplit(url)
        netloc = parts.netloc
        if "@" in netloc:
            netloc = "***@" + netloc.rsplit("@", 1)[1]
        query = "&".join(
            f"{name}=***" if sep else "***"
            for name, sep, _ in (pair.partition("=") for pair in parts.query.split("&") if pair)
        )
        return urlunsplit(
            (parts.scheme, netloc, parts.path, query, "***" if parts.fragment else "")
        )
    except ValueError:
        return "<unparseable URL>"


# Global configuration instance
config = Config.from_env()
