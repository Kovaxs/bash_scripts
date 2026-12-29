"""Exercise the directory sessionizer across tmux fallback and Rex."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
TS = TOOL_DIR / "ts"
WT = REPO_ROOT / "tools" / "wt" / "wt"
REX = shutil.which("rex") or "/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"


class DirectorySessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.project = self.home / "workspace" / "my project.v1"
        self.project.mkdir(parents=True)
        commands = self.home / "bin"
        commands.mkdir()
        # setup.sh installs symlinks, so exercise the same helper lookup here.
        (commands / "ts").symlink_to(TS)
        (commands / "wt").symlink_to(WT)
        for name, script in {
            "uname": "#!/bin/sh\necho Linux\n",
            "fzf": "#!/bin/sh\nhead -n 1\n",
            "pgrep": "#!/bin/sh\nexit 1\n",
            "tmux": "#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        }.items():
            path = commands / name
            path.write_text(script)
            path.chmod(0o755)
        clean_path = [str(commands)]
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            if entry and not (Path(entry) / "rex").is_file():
                clean_path.append(entry)
        self.env = {
            k: v for k, v in os.environ.items()
            if not k.startswith(("REX_", "TMUX", "TS_", "WT_"))
        }
        self.env.update(
            HOME=str(self.home),
            TMUX="",
            PATH=os.pathsep.join(clean_path),
        )

    def cli(self, *args, **env):
        return subprocess.run(args, cwd=self.home, env={**self.env, **env}, text=True, capture_output=True)

    def test_explicit_and_picked_directory(self):
        for args in [("workspace/my project.v1/",), ()]:
            with self.subTest(args=args):
                result = self.cli("ts", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout),
                                 ["new-session", "-s", "my project_v1", "-c", str(self.project)])

    def test_empty_picker_does_not_open_tmux(self):
        self.project.rmdir()
        result = self.cli("ts")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_commands_are_separate(self):
        result = self.cli("ts", "--session", "feat")
        self.assertEqual(result.returncode, 2)
        self.assertIn("wt --session", result.stderr)
        closed = self.cli("ts", "--close", "feat")
        self.assertEqual(closed.returncode, 2)
        self.assertNotIn("wt --close", closed.stderr)
        self.assertEqual(self.cli("wt", str(self.project)).returncode, 2)
        help_result = self.cli("wt", "--help")
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("wt --session", help_result.stdout)

    def test_backend_selection_and_fallback(self):
        commands = self.home / "bin"
        rex_log = self.home / "rex.jsonl"
        fake_rex = commands / "rex"

        # Rex installed, but no server running -> falls back to tmux.
        fake_rex.write_text("#!/bin/sh\nexit 4\n")
        fake_rex.chmod(0o755)
        fallback = self.cli("ts", str(self.project))
        self.assertEqual(fallback.returncode, 0, fallback.stderr)
        self.assertEqual(json.loads(fallback.stdout),
                         ["new-session", "-s", "my project_v1", "-c", str(self.project)])

        # Inside tmux, tmux is preferred even if Rex is available.
        fake_rex.write_text(f'''#!/usr/bin/env python3
import json, sys
with open({str(rex_log)!r}, "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({{"endpoint": "unix:///tmp/rex.sock"}}))
''')
        in_tmux = self.cli("ts", str(self.project), TMUX="/tmp/tmux-1000/default,1,0", REX_BLOCK="blk-1")
        self.assertEqual(in_tmux.returncode, 0, in_tmux.stderr)
        self.assertFalse(rex_log.exists())

        # TS_BACKEND=tmux forces tmux; TS_BACKEND=rex forces Rex; invalid exits 2.
        forced_tmux = self.cli("ts", str(self.project), TS_BACKEND="tmux")
        self.assertEqual(forced_tmux.returncode, 0, forced_tmux.stderr)
        self.assertFalse(rex_log.exists())

        fake_rex.unlink()
        forced_rex = self.cli("ts", str(self.project), TS_BACKEND="rex")
        self.assertNotEqual(forced_rex.returncode, 0)
        self.assertIn("rex", forced_rex.stderr.lower())

        invalid = self.cli("ts", str(self.project), TS_BACKEND="screen")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("TS_BACKEND", invalid.stderr)

        # --picker-list always uses Rex backend even under TS_BACKEND=tmux.
        picker = self.cli("ts", "--picker-list", TMUX="/tmp/tmux-1000/default,1,0", TS_BACKEND="tmux")
        self.assertEqual(picker.returncode, 0, picker.stderr)
        self.assertEqual(json.loads(picker.stdout), [str(self.project)])

        # REX_BIN_DIR resolves rex even when rex is not on PATH.
        rex_bin_dir = self.home / "custom-rex-bin"
        rex_bin_dir.mkdir()
        (rex_bin_dir / "rex").write_text(f'''#!/usr/bin/env python3
import json, sys
with open({str(rex_log)!r}, "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if "whoami" in sys.argv:
    print(json.dumps({{"endpoint": "unix:///tmp/rex.sock"}}))
elif "session.list" in sys.argv:
    print(json.dumps({{"sessions": []}}))
elif "session.create" in sys.argv:
    print(json.dumps({{"session_id": "session:from-rex-bin-dir"}}))
''')
        (rex_bin_dir / "rex").chmod(0o755)
        via_bin_dir = self.cli(
            "ts", "--picker-open", str(self.project),
            REX_BIN_DIR=str(rex_bin_dir),
            XDG_STATE_HOME=str(self.home / "state"),
        )
        self.assertEqual(via_bin_dir.returncode, 0, via_bin_dir.stderr)
        self.assertEqual(json.loads(via_bin_dir.stdout), {"session_id": "session:from-rex-bin-dir"})
        self.assertTrue(rex_log.exists())


@unittest.skipUnless(Path(REX).is_file(), "requires Rex")
class TsRexTests(unittest.TestCase):
    def test_rex_picker_and_cli_lifecycle(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            home = Path(tmp).resolve()
            projects = home / "workspace"
            project = projects / "test project"
            project.mkdir(parents=True)
            (projects / "zzz").mkdir()
            (projects / "not a directory").touch()
            localbin = home / ".local/bin"
            localbin.mkdir(parents=True)
            (localbin / "ts").symlink_to(TS)

            sock = "unix://" + str(home / "rex.sock")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("REX_", "TMUX", "TS_"))}
            env.update(
                HOME=str(home),
                XDG_STATE_HOME=str(home / "state"),
                SHELL="/bin/sh",
                PATH=f"{localbin}:{os.environ['PATH']}",
            )
            config = home / "init.lua"
            config.write_text("")

            with subprocess.Popen(
                [REX, "server", "run", "--listen", sock, "--state-dir", str(home / "server"),
                 "--restore=false", "--config", str(config)],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ) as server:
                try:
                    for _ in range(150):
                        if (home / "rex.sock").exists():
                            break
                        time.sleep(0.04)
                    env["REX_SERVER"] = sock

                    def ts(*args, **extra):
                        return subprocess.run(
                            [str(localbin / "ts"), *args],
                            cwd=home, env={**env, **extra}, text=True, capture_output=True, timeout=15,
                        )

                    def rex(*args):
                        p = subprocess.run(
                            [REX, "-S", sock, "--autostart=false", *args],
                            env=env, text=True, capture_output=True, timeout=15, check=True,
                        )
                        return json.loads(p.stdout) if p.stdout.strip() else None

                    listed = ts("--picker-list")
                    self.assertEqual(listed.returncode, 0, listed.stderr)
                    self.assertEqual(json.loads(listed.stdout), [str(project), str(projects / "zzz")])
                    self.assertFalse((home / "state/rxs").exists())

                    first_res = ts("--picker-open", str(project))
                    self.assertEqual(first_res.returncode, 0, first_res.stderr)
                    first = json.loads(first_res.stdout)["session_id"]

                    # Symlink and renamed session both reuse the same session ID.
                    rex("session", "rename", first, "renamed")
                    alias = home / "alias"
                    alias.symlink_to(project)
                    reused = json.loads(ts("--picker-open", str(alias)).stdout)["session_id"]
                    self.assertEqual(reused, first)

                    # CLI ts inside the already-active Rex session succeeds cleanly as a no-op focus.
                    block_id = rex("session", "inspect", first, "--json")["windows"][0]["focused_block_id"]
                    in_session = ts(str(alias), REX_BLOCK=block_id)
                    self.assertEqual(in_session.returncode, 0, in_session.stderr)

                    # Distinct path with the same basename gets its own session.
                    other = home / "elsewhere" / project.name
                    other.mkdir(parents=True)
                    other_id = json.loads(ts("--picker-open", str(other)).stdout)["session_id"]
                    self.assertNotEqual(other_id, first)

                    # Missing directory or relative path fails cleanly.
                    self.assertNotEqual(ts("--picker-open", str(home / "missing")).returncode, 0)
                    self.assertNotEqual(ts("--picker-open", "relative/path").returncode, 0)

                    # Killing the session causes the next open to create a fresh one.
                    subprocess.run([REX, "-S", sock, "--autostart=false", "kill", first], env=env, check=True)
                    recreated = json.loads(ts("--picker-open", str(project)).stdout)["session_id"]
                    self.assertNotEqual(recreated, first)

                    # Worktree flags redirect to wt; --close is rejected without suggesting wt --close; --help works.
                    self.assertEqual(ts("--session", "feat").returncode, 2)
                    closed = ts("--close", "feat")
                    self.assertEqual(closed.returncode, 2)
                    self.assertNotIn("wt --close", closed.stderr)
                    self.assertEqual(ts("--help").returncode, 0)
                finally:
                    server.terminate()
                    server.wait(timeout=10)
