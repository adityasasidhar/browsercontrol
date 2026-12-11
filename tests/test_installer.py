"""Browser download: failure reporting and the --install-browser flag."""

import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from browsercontrol import installer
from browsercontrol.__main__ import main, parse_args
from browsercontrol.installer import BrowserInstallError, install_browser


def _process(returncode: int, output: bytes = b"", hang: bool = False) -> MagicMock:
    stream = asyncio.StreamReader()
    stream.feed_data(output)
    process = MagicMock()
    process.returncode = returncode
    process.pid = 4242
    process.stdout = stream
    if hang:
        gate = asyncio.Event()

        async def wait() -> int:
            await gate.wait()
            return returncode

        process.wait = wait
        process.release = gate.set
    else:
        stream.feed_eof()
        process.wait = AsyncMock(return_value=returncode)
    return process


class TestInstallBrowser:
    @pytest.mark.parametrize("engine", ["chromium", "firefox"])
    async def test_success(self, engine):
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=_process(0))) as spawn:
            await install_browser(engine)
        assert spawn.await_args.args[-2:] == ("install", engine)

    async def test_with_deps_adds_flag(self):
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=_process(0))) as spawn:
            await install_browser(with_deps=True)
        assert spawn.await_args.args[-1] == "--with-deps"

    async def test_failure_reports_output_and_manual_command(self):
        process = _process(1, b"noise\nError: no space left on device\n")
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=process)):
            with pytest.raises(BrowserInstallError) as info:
                await install_browser()
        message = str(info.value)
        assert "no space left on device" in message
        assert "python -m playwright install chromium" in message
        assert "BROWSER_EXECUTABLE_PATH" in message

    async def test_output_is_trimmed_to_the_tail(self):
        noisy = "\n".join(f"line {i}" for i in range(200)).encode()
        with patch("asyncio.create_subprocess_exec", AsyncMock(return_value=_process(1, noisy))):
            with pytest.raises(BrowserInstallError) as info:
                await install_browser()
        assert "line 199" in str(info.value)
        assert "line 10\n" not in str(info.value)

    async def test_timeout_kills_the_process_group_and_keeps_the_output(self):
        process = _process(0, b"Error: download stalled at 12%\n", hang=True)

        def killed(*_: object) -> None:
            process.release()

        with (
            patch("asyncio.create_subprocess_exec", AsyncMock(return_value=process)),
            patch.object(installer, "INSTALL_TIMEOUT_SECONDS", 0.05),
            patch.object(installer, "_kill_tree", side_effect=killed) as kill,
        ):
            with pytest.raises(BrowserInstallError, match="timed out") as info:
                await install_browser()
        kill.assert_called_once_with(process)
        assert "download stalled at 12%" in str(info.value)

    @pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX-only")
    def test_kill_tree_signals_the_group_on_posix(self):
        process = MagicMock(pid=4242)
        with (
            patch.object(installer.sys, "platform", "linux"),
            patch("os.killpg") as killpg,
        ):
            installer._kill_tree(process)
        killpg.assert_called_once_with(4242, installer.signal.SIGKILL)
        process.kill.assert_not_called()

    async def test_cannot_spawn(self):
        with patch("asyncio.create_subprocess_exec", AsyncMock(side_effect=OSError("nope"))):
            with pytest.raises(BrowserInstallError, match="nope"):
                await install_browser()

    def test_linux_hint_mentions_with_deps(self):
        with patch.object(installer.sys, "platform", "linux"):
            assert "--with-deps" in installer.manual_install_hint()
        with patch.object(installer.sys, "platform", "darwin"):
            assert "--with-deps" not in installer.manual_install_hint()

    @pytest.mark.parametrize("engine", ["chromium", "firefox"])
    def test_linux_hint_names_the_engine(self, engine):
        """BROWSER_ENGINE may name the other engine, so the command must not rely on it."""
        with patch.object(installer.sys, "platform", "linux"):
            hint = installer.manual_install_hint(engine)
        assert f"`browsercontrol --browser {engine} --install-browser --with-deps`" in hint


class TestInstallBrowserFlag:
    @pytest.mark.parametrize("engine", ["chromium", "firefox"])
    def test_flag_installs_and_exits_without_starting_the_server(self, monkeypatch, engine):
        monkeypatch.setattr("browsercontrol.config.config.engine", engine)
        with (
            patch("browsercontrol.installer.install_browser_cli", return_value=0) as cli,
            patch("browsercontrol.server.mcp") as mcp,
            pytest.raises(SystemExit) as exit_info,
        ):
            main(["--install-browser", "--with-deps"])
        cli.assert_called_once_with(engine, with_deps=True)
        assert exit_info.value.code == 0
        mcp.run.assert_not_called()

    def test_failure_exit_code_is_passed_on(self):
        with (
            patch("browsercontrol.installer.install_browser_cli", return_value=3),
            pytest.raises(SystemExit) as exit_info,
        ):
            main(["--install-browser"])
        assert exit_info.value.code == 3

    def test_browser_flag_overrides_env_for_install(self, monkeypatch):
        monkeypatch.setattr("browsercontrol.config.config.engine", "chromium")
        with (
            patch("browsercontrol.installer.install_browser_cli", return_value=0) as cli,
            pytest.raises(SystemExit),
        ):
            main(["--browser", "firefox", "--install-browser"])
        cli.assert_called_once_with("firefox", with_deps=False)

    def test_with_deps_alone_is_rejected(self):
        with pytest.raises(SystemExit):
            parse_args(["--with-deps"])

    def test_cli_runs_playwright_and_hints_on_failure(self, capsys):
        with patch("subprocess.run", return_value=MagicMock(returncode=1)) as run:
            assert installer.install_browser_cli() == 1
        assert run.call_args.args[0][-2:] == ["install", "chromium"]
        assert "BROWSER_EXECUTABLE_PATH" in capsys.readouterr().err
