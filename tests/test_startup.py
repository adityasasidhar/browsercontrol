"""The server has to answer quickly: OpenCode carries on without one that takes over 2 seconds."""

from unittest.mock import patch

import pytest

from browsercontrol.__main__ import main
from browsercontrol.server import mcp


@pytest.mark.parametrize("transport", ["stdio", "http"])
def test_starts_without_fastmcps_banner(transport: str):
    """The banner first asks PyPI about FastMCP updates, for 2 seconds or more when offline."""
    with patch.object(mcp, "run") as run:
        main(["--transport", transport])
    assert run.call_args.kwargs["show_banner"] is False
