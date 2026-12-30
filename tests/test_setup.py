"""Exercise setup.sh across POSIX sh, dash, bash, zsh, tmux mode, and Rex mode."""

import json
import os
from pathlib import Path
import pty
import select
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup.sh"
GIT = shutil.which("git")
DASH = shutil.which("dash")
ZSH = shutil.which("zsh")


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.fake_bin = self.root / "bin"
        self.fake_bin.mkdir()
        self.tmux_log = self.root / "tmux.jsonl"

        self.write_tool("uname", "#!/bin/sh\necho Linux\n")
        self.write_tool("pgrep", "#!/bin/sh\necho 123\n")
        self.write_tool(
            "tmux",
            '''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["TMUX_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] == "has-session":
    sys.exit(1)
''',
        )

        # Strip any real rex or tmux locations so tests control their presence explicitly.
        clean_path = [str(self.fake_bin)]
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            if not entry:
                continue
            directory = Path(entry)
            if (directory / "rex").is_file() or (directory / "tmux").is_file():
                continue
            clean_path.append(entry)

        self.env = {
            k: v for k, v in os.environ.items()
            if not k.startswith(("REX_", "TMUX", "XDG_", "PI_CODING_AGENT_", "WT_", "TS_", "GIT_"))
        }
        self.env.update(
            HOME=str(self.home),
            PATH=os.pathsep.join(clean_path),
            TMUX_LOG=str(self.tmux_log),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
        )

    def write_tool(self, name, content):
        path = self.fake_bin / name
        path.write_text(content)
        path.chmod(0o755)
        return path

    def run_setup(self, *args, shell=None, source=False, input=None, **env):
        merged = {**self.env, **env}
        if source:
            cmd = [shell or "bash", "-c", 'source "$1" "${@:2}"', "_", str(SETUP), *args]
        elif shell:
            cmd = [shell, str(SETUP), *args]
        else:
            cmd = [str(SETUP), *args]
        return subprocess.run(cmd, cwd=self.root, env=merged, input=input, text=True, capture_output=True)

    def test_linux_without_rex_installs_and_falls_back_to_tmux(self):
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fall back to tmux", result.stdout)
        self.assertEqual(result.stderr, "")

        local_bin = self.home / ".local" / "bin"
        expected_targets = {
            "pfzf": ROOT / "tools" / "pfzf" / "pfzf",
            "spi": ROOT / "tools" / "spi" / "spi",
            "ts": ROOT / "tools" / "ts" / "ts",
            "wt": ROOT / "tools" / "wt" / "wt",
        }
        for name, target in expected_targets.items():
            link = local_bin / name
            self.assertTrue(link.is_symlink(), name)
            self.assertEqual(link.resolve(), target.resolve())

        spi_ext = self.home / ".pi" / "agent" / "extensions" / "spi.js"
        self.assertTrue(spi_ext.is_symlink())
        self.assertEqual(spi_ext.resolve(), (ROOT / "tools" / "spi" / "pi-extension" / "spi.js").resolve())
        self.assertFalse((self.home / ".config" / "rex").exists())

        if GIT:
            repo = self.root / "repo"
            subprocess.run([GIT, "init", "-b", "main", str(repo)], env=self.env, check=True, capture_output=True)
            subprocess.run([GIT, "config", "user.name", "Test"], cwd=repo, env=self.env, check=True)
            subprocess.run([GIT, "config", "user.email", "test@example.com"], cwd=repo, env=self.env, check=True)
            subprocess.run([GIT, "commit", "--allow-empty", "-m", "init"], cwd=repo, env=self.env, check=True, capture_output=True)

            wt_run = subprocess.run(
                [str(local_bin / "wt"), "--session", "demo"],
                cwd=repo, env=self.env, text=True, capture_output=True,
            )
            self.assertEqual(wt_run.returncode, 0, wt_run.stderr)
            ts_run = subprocess.run(
                [str(local_bin / "ts"), str(repo)],
                cwd=self.root, env=self.env, text=True, capture_output=True,
            )
            self.assertEqual(ts_run.returncode, 0, ts_run.stderr)
            calls = [json.loads(line) for line in self.tmux_log.read_text().splitlines()]
            expected = self.home / "wt_worktrees" / "repo" / "demo"
            self.assertIn(["new-session", "-ds", "repo_demo", "-c", str(expected)], calls)
            self.assertIn(["new-session", "-ds", "repo", "-c", str(repo)], calls)

    def test_linux_without_rex_or_tmux_warns_but_succeeds(self):
        (self.fake_bin / "tmux").unlink()
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("neither rex nor tmux", result.stderr)
        self.assertTrue((self.home / ".local" / "bin" / "wt").is_symlink())
        self.assertFalse((self.home / ".config" / "rex").exists())

    def test_tmux_flag_pins_wt_and_ts_and_skips_rex_even_when_rex_present(self):
        self.write_tool("rex", "#!/bin/sh\nexit 0\n")
        result = self.run_setup("--tmux")
        self.assertEqual(result.returncode, 0, result.stderr)
        wt_link = self.home / ".local" / "bin" / "wt"
        ts_link = self.home / ".local" / "bin" / "ts"
        self.assertEqual(wt_link.resolve(), (ROOT / "tools" / "wt" / "backends" / "tmux").resolve())
        self.assertEqual(ts_link.resolve(), (ROOT / "tools" / "ts" / "backends" / "tmux").resolve())
        self.assertFalse((self.home / ".config" / "rex").exists())

        # Switching back to --auto restores wt and ts dispatchers.
        auto_result = self.run_setup("--auto")
        self.assertEqual(auto_result.returncode, 0, auto_result.stderr)
        self.assertEqual(wt_link.resolve(), (ROOT / "tools" / "wt" / "wt").resolve())
        self.assertEqual(ts_link.resolve(), (ROOT / "tools" / "ts" / "ts").resolve())
        self.assertTrue((self.home / ".config" / "rex" / "wt.lua").is_file())

    def test_auto_with_rex_installs_lua_actions_idempotently(self):
        self.write_tool("rex", "#!/bin/sh\nexit 0\n")
        xdg_config = self.root / "xdg-config"
        rex_dir = xdg_config / "rex"
        rex_dir.mkdir(parents=True)
        init_lua = rex_dir / "init.lua"
        # Existing config with no trailing newline and a commented-out require.
        init_lua.write_text('rex.bind("ctrl+j>r", "client.config.reload")\n-- require("wt")')

        first = self.run_setup(XDG_CONFIG_HOME=str(xdg_config))
        self.assertEqual(first.returncode, 0, first.stderr)
        expected_lua = {
            "rxs.lua": ROOT / "tools" / "ts" / "rex" / "rxs.lua",
            "wt.lua": ROOT / "tools" / "wt" / "rex" / "wt.lua",
        }
        for name, src in expected_lua.items():
            installed = rex_dir / name
            self.assertTrue(installed.is_file())
            self.assertFalse(installed.is_symlink())
            self.assertEqual(installed.read_text(), src.read_text())

        expected_init = (
            'rex.bind("ctrl+j>r", "client.config.reload")\n'
            '-- require("wt")\n'
            'require("rxs")\n'
            'require("wt")\n'
        )
        self.assertEqual(init_lua.read_text(), expected_init)

        # Re-running does not duplicate require lines.
        second = self.run_setup(XDG_CONFIG_HOME=str(xdg_config))
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(init_lua.read_text(), expected_init)

    def test_rex_flag_and_custom_rex_config(self):
        missing = self.run_setup("--rex")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("--rex requested", missing.stderr)

        self.write_tool("rex", "#!/bin/sh\nexit 0\n")
        custom_init = self.root / "custom-rex" / "my-init.lua"
        ok = self.run_setup("--rex", REX_CONFIG=str(custom_init))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue((custom_init.parent / "rxs.lua").is_file())
        self.assertTrue((custom_init.parent / "wt.lua").is_file())
        self.assertEqual(custom_init.read_text(), 'require("rxs")\nrequire("wt")\n')

    def test_help_and_unknown_option(self):
        help_res = self.run_setup("--help")
        self.assertEqual(help_res.returncode, 0, help_res.stderr)
        self.assertIn("--tmux", help_res.stdout)
        self.assertIn("--interactive", help_res.stdout)
        self.assertIn("--list", help_res.stdout)

        bad_res = self.run_setup("--bogus")
        self.assertEqual(bad_res.returncode, 2)
        self.assertIn("unknown option", bad_res.stderr)

        bad_tool = self.run_setup("nonexistent")
        self.assertEqual(bad_tool.returncode, 2)
        self.assertIn("unknown tool", bad_tool.stderr)

    def test_list_shows_all_tools_with_summaries(self):
        result = self.run_setup("--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("pfzf", "spi", "ts", "wt"):
            self.assertIn(name, result.stdout)
        self.assertNotIn("CLI tool", result.stdout)

    def test_selective_install_only_links_requested_tools_and_companions(self):
        self.write_tool("rex", "#!/bin/sh\nexit 0\n")
        xdg_config = self.root / "xdg-selective"
        result = self.run_setup("pfzf", "ts", XDG_CONFIG_HOME=str(xdg_config))
        self.assertEqual(result.returncode, 0, result.stderr)

        local_bin = self.home / ".local" / "bin"
        self.assertTrue((local_bin / "pfzf").is_symlink())
        self.assertTrue((local_bin / "ts").is_symlink())
        self.assertFalse((local_bin / "wt").exists())
        self.assertFalse((local_bin / "spi").exists())
        self.assertFalse((self.home / ".pi" / "agent" / "extensions" / "spi.js").exists())
        self.assertTrue((xdg_config / "rex" / "rxs.lua").is_file())
        self.assertFalse((xdg_config / "rex" / "wt.lua").exists())
        self.assertEqual((xdg_config / "rex" / "init.lua").read_text(), 'require("rxs")\n')

    def test_selective_non_mux_tool_skips_rex_and_tmux_warnings(self):
        (self.fake_bin / "tmux").unlink()
        result = self.run_setup("pfzf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue((self.home / ".local" / "bin" / "pfzf").is_symlink())
        self.assertFalse((self.home / ".local" / "bin" / "wt").exists())

    def test_rex_init_recognizes_pcall_require(self):
        self.write_tool("rex", "#!/bin/sh\nexit 0\n")
        xdg_config = self.root / "xdg-pcall"
        rex_dir = xdg_config / "rex"
        rex_dir.mkdir(parents=True)
        init_lua = rex_dir / "init.lua"
        existing = 'pcall(require, "rxs")\npcall(require, \'wt\')\n'
        init_lua.write_text(existing)

        result = self.run_setup(XDG_CONFIG_HOME=str(xdg_config))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(init_lua.read_text(), existing)

    def test_interactive_prompt_fallback_selects_tools_and_backend(self):
        # Tools sorted alphabetically: pfzf, spi, ts, wt.
        # Choose: pfzf=n, spi=y, ts=y, wt=n, then backend=2 (tmux).
        result = self.run_setup("-i", input="n\ny\ny\nn\n2\n")
        self.assertEqual(result.returncode, 0, result.stderr)

        local_bin = self.home / ".local" / "bin"
        self.assertFalse((local_bin / "pfzf").exists())
        self.assertTrue((local_bin / "spi").is_symlink())
        self.assertEqual((local_bin / "ts").resolve(), (ROOT / "tools" / "ts" / "backends" / "tmux").resolve())
        self.assertFalse((local_bin / "wt").exists())
        self.assertTrue((self.home / ".pi" / "agent" / "extensions" / "spi.js").is_symlink())

    def test_interactive_cancel_installs_nothing(self):
        result = self.run_setup("--interactive", input="n\nn\nn\nn\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing installed", result.stdout)
        self.assertFalse((self.home / ".local" / "bin").exists())

    def test_interactive_uses_fzf_on_tty(self):
        self.write_tool(
            "fzf",
            "#!/bin/sh\ngrep -E '^(pfzf|wt)\t'\n",
        )
        master_fd, slave_fd = pty.openpty()
        self.addCleanup(lambda: os.close(master_fd))
        proc = subprocess.Popen(
            [str(SETUP), "-i", "--tmux"],
            cwd=self.root,
            env=self.env,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            close_fds=True,
        )
        os.close(slave_fd)
        chunks = []
        while True:
            ready, _, _ = select.select([master_fd], [], [], 5.0)
            if not ready:
                if proc.poll() is not None:
                    break
                continue
            try:
                data = os.read(master_fd, 4096)
            except OSError:
                break
            if not data:
                break
            chunks.append(data)
        proc.wait(timeout=10)
        output = b"".join(chunks).decode(errors="replace")
        self.assertEqual(proc.returncode, 0, output)

        local_bin = self.home / ".local" / "bin"
        self.assertTrue((local_bin / "pfzf").is_symlink())
        self.assertEqual((local_bin / "wt").resolve(), (ROOT / "tools" / "wt" / "backends" / "tmux").resolve())
        self.assertFalse((local_bin / "ts").exists())
        self.assertFalse((local_bin / "spi").exists())

    def test_running_with_posix_sh_and_dash(self):
        shells = ["/bin/sh"] + ([DASH] if DASH else [])
        for shell in shells:
            with self.subTest(shell=shell):
                home = self.root / f"home-{Path(shell).name}"
                home.mkdir()
                self.write_tool("rex", "#!/bin/sh\nexit 0\n")
                xdg_config = home / "xdg"

                list_res = self.run_setup("--list", shell=shell, HOME=str(home))
                self.assertEqual(list_res.returncode, 0, (shell, list_res.stderr))
                for name in ("pfzf", "spi", "ts", "wt"):
                    self.assertIn(name, list_res.stdout)

                auto_res = self.run_setup(shell=shell, HOME=str(home), XDG_CONFIG_HOME=str(xdg_config))
                self.assertEqual(auto_res.returncode, 0, (shell, auto_res.stderr))
                self.assertEqual((home / ".local" / "bin" / "wt").resolve(), (ROOT / "tools" / "wt" / "wt").resolve())
                self.assertTrue((xdg_config / "rex" / "wt.lua").is_file())

                inter_res = self.run_setup(
                    "-i",
                    shell=shell,
                    HOME=str(home),
                    input="y\nn\ny\nn\n2\n",
                )
                self.assertEqual(inter_res.returncode, 0, (shell, inter_res.stderr))
                self.assertEqual(
                    (home / ".local" / "bin" / "ts").resolve(),
                    (ROOT / "tools" / "ts" / "backends" / "tmux").resolve(),
                )

    def test_sourcing_in_bash_and_zsh(self):
        shells = ["bash"] + (["zsh"] if ZSH else [])
        for shell in shells:
            with self.subTest(shell=shell):
                home = self.root / f"home-{shell}"
                home.mkdir()
                if shell == "bash":
                    leak_check = 'test -z "$(compgen -v _setup_)" && test -z "$(compgen -A function _setup_)"'
                else:
                    leak_check = 'test -z "${(k)parameters[(I)_setup_*]}${(k)functions[(I)_setup_*]}"'
                probe = subprocess.run(
                    [
                        shell,
                        "-c",
                        f'source "$1" && ! type _setup_main >/dev/null 2>&1 && {leak_check}',
                        "_",
                        str(SETUP),
                    ],
                    cwd=self.root,
                    env={**self.env, "HOME": str(home)},
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(probe.returncode, 0, (shell, probe.stdout, probe.stderr))
                self.assertTrue((home / ".local" / "bin" / "wt").is_symlink())
                self.assertEqual((home / ".local" / "bin" / "wt").resolve(), (ROOT / "tools" / "wt" / "wt").resolve())

                tmux_probe = subprocess.run(
                    [shell, "-c", 'source "$1" --tmux', "_", str(SETUP)],
                    cwd=self.root,
                    env={**self.env, "HOME": str(home)},
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(tmux_probe.returncode, 0, (shell, tmux_probe.stdout, tmux_probe.stderr))
                self.assertEqual((home / ".local" / "bin" / "wt").resolve(), (ROOT / "tools" / "wt" / "backends" / "tmux").resolve())
                self.assertEqual((home / ".local" / "bin" / "ts").resolve(), (ROOT / "tools" / "ts" / "backends" / "tmux").resolve())

        if ZSH:
            home = self.root / "home-zsh-emulate-sh"
            home.mkdir()
            emulate_probe = subprocess.run(
                [ZSH, "-c", 'emulate sh -c \'source "$1" pfzf\'', "_", str(SETUP)],
                cwd=self.root,
                env={**self.env, "HOME": str(home)},
                text=True,
                capture_output=True,
            )
            self.assertEqual(emulate_probe.returncode, 0, (emulate_probe.stdout, emulate_probe.stderr))
            self.assertTrue((home / ".local" / "bin" / "pfzf").is_symlink())


if __name__ == "__main__":
    unittest.main()
