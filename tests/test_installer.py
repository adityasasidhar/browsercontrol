"""Chromium download: failure reporting and the --install-browser flag."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from browsercontrol import installer
from browsercontrol.__main__ import main, parse_args
from browsercontrol.installer import BrowserInstallError, install_chromium


def _process(returncode: int, output: bytes = b"") -> MagicMock:
    process = MagicMock()
    process.returncode = returncode
    process.communicate = AsyncMock(return_value=(output, None))
    process.kill = MagicMock()
    process.wait = AsyncMock()
    return process


class TestInstallChromium:
    async def test_success(self):
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=_process(0))) as spawn:
            await install_chromium()
        assert spawn.await_args.args[-2:] == ("install", "chromium")

    async def test_with_deps_adds_flag(self):
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=_process(0))) as spawn:
            await install_chromium(with_deps=True)
        assert spawn.await_args.args[-1] == "--with-deps"

    async def test_failure_reports_output_and_manual_command(self):
        process = _process(1, b"noise\nError: no space left on device\n")
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=process)):
            with pytest.raises(BrowserInstallError) as info:
                await install_chromium()
        message = str(info.value)
        assert "no space left on device" in message
        assert "python -m playwright install chromium" in message
        assert "BROWSER_EXECUTABLE_PATH" in message

    async def test_output_is_trimmed_to_the_tail(self):
        noisy = "\n".join(f"line {i}" for i in range(200)).encode()
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=_process(1, noisy))):
            with pytest.raises(BrowserInstallError) as info:
                await install_chromium()
        assert "line 199" in str(info.value)
        assert "line 10\n" not in str(info.value)

    async def test_timeout_kills_the_installer(self):
        process = _process(0)
        process.communicate = AsyncMock(side_effect=TimeoutError)
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=process)):
            with pytest.raises(BrowserInstallError, match="timed out"):
                await install_chromium()
        process.kill.assert_called_once()

    async def test_cannot_spawn(self):
        with patch("asyncio.create_subprocess_exec", AsyncMock(side_effect=OSError("nope"))):
            with pytest.raises(BrowserInstallError, match="nope"):
                await install_chromium()

    def test_linux_hint_mentions_with_deps(self):
        with patch.object(installer.sys, "platform", "linux"):
            assert "--with-deps" in installer.manual_install_hint()
        with patch.object(installer.sys, "platform", "darwin"):
            assert "--with-deps" not in installer.manual_install_hint()


class TestInstallBrowserFlag:
    def test_flag_installs_and_exits_without_starting_the_server(self):
        with (
            patch("browsercontrol.installer.install_browser_cli", return_value=0) as cli,
            patch("browsercontrol.server.mcp") as mcp,
            pytest.raises(SystemExit) as exit_info,
        ):
            main(["--install-browser", "--with-deps"])
        cli.assert_called_once_with(with_deps=True)
        assert exit_info.value.code == 0
        mcp.run.assert_not_called()

    def test_failure_exit_code_is_passed_on(self):
        with (
            patch("browsercontrol.installer.install_browser_cli", return_value=3),
            pytest.raises(SystemExit) as exit_info,
        ):
            main(["--install-browser"])
        assert exit_info.value.code == 3

    def test_with_deps_alone_is_rejected(self):
        with pytest.raises(SystemExit):
            parse_args(["--with-deps"])

    def test_cli_runs_playwright_and_hints_on_failure(self, capsys):
        with patch("subprocess.run", return_value=MagicMock(returncode=1)) as run:
            assert installer.install_browser_cli() == 1
        assert run.call_args.args[0][-2:] == ["install", "chromium"]
        assert "BROWSER_EXECUTABLE_PATH" in capsys.readouterr().err
