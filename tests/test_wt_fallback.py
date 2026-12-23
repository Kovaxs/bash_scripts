"""Exercise bin/wt backend selection and automatic tmux fallback."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WT = ROOT / "bin" / "wt"
GIT = shutil.which("git")


@unittest.skipUnless(GIT, "git is required")
class WtFallbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.home = root / "home"
        self.home.mkdir()
        self.repo = root / "project"
        self.fake_bin = root / "bin"
        self.fake_bin.mkdir()
        self.tmux_log = root / "tmux.jsonl"
        self.rex_log = root / "rex.jsonl"

        # Symlink wt the same way setup.sh installs it.
        (self.fake_bin / "wt").symlink_to(WT)
        for name, content in {
            "uname": "#!/bin/sh\necho Linux\n",
            "pgrep": "#!/bin/sh\necho 123\n",
            "tmux": '''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["TMUX_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] == "has-session":
    sys.exit(1)
''',
        }.items():
            path = self.fake_bin / name
            path.write_text(content)
            path.chmod(0o755)

        # Build a clean PATH with our fake tools first, excluding any real rex directory.
        clean_path = [str(self.fake_bin)]
        for entry in os.environ.get("PATH", "").split(os.pathsep):
            if entry and not (Path(entry) / "rex").is_file():
                clean_path.append(entry)

        self.env = {
            k: v for k, v in os.environ.items()
            if not k.startswith(("REX_", "TMUX", "GIT_", "WT_"))
        }
        self.env.update(
            HOME=str(self.home),
            PATH=os.pathsep.join(clean_path),
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            TMUX_LOG=str(self.tmux_log),
            REX_LOG=str(self.rex_log),
        )

        self.git("init", "-b", "main", str(self.repo), cwd=root)
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("commit", "--allow-empty", "-m", "initial")

    def git(self, *args, cwd=None):
        return subprocess.run(
            [GIT, *args], cwd=cwd or self.repo, env=self.env,
            text=True, capture_output=True, check=True,
        )

    def run_wt(self, *args, **env):
        merged = {**self.env, **env}
        for key, value in list(merged.items()):
            if value is None:
                merged.pop(key)
        return subprocess.run(
            [str(self.fake_bin / "wt"), *args],
            cwd=self.repo, env=merged, text=True, capture_output=True,
        )

    def tmux_calls(self):
        return [json.loads(line) for line in self.tmux_log.read_text().splitlines()] if self.tmux_log.exists() else []

    def install_fake_rex(self, script):
        path = self.fake_bin / "rex"
        path.write_text(script)
        path.chmod(0o755)
        return path

    def test_linux_without_rex_falls_back_to_tmux(self):
        result = self.run_wt("--session", "feat-linux")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = self.repo.with_name("project.worktrees") / "feat-linux"
        self.assertTrue(expected.is_dir())
        self.assertIn(["new-session", "-ds", "project_feat-linux", "-c", str(expected)], self.tmux_calls())
        self.assertIn(["attach-session", "-t", "project_feat-linux"], self.tmux_calls())

    def test_linux_without_rex_help_works(self):
        result = self.run_wt("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("wt --session", result.stdout)
        self.assertIn("WT_BACKEND", result.stdout)

    def test_rex_installed_without_running_server_falls_back_to_tmux(self):
        self.install_fake_rex("#!/bin/sh\nexit 4\n")
        result = self.run_wt("--session", "feat-fallback")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = self.repo.with_name("project.worktrees") / "feat-fallback"
        self.assertIn(["new-session", "-ds", "project_feat-fallback", "-c", str(expected)], self.tmux_calls())

    def test_rex_returning_non_unix_endpoint_falls_back_to_tmux(self):
        self.install_fake_rex('#!/bin/sh\nprintf \'{"endpoint":"tcp://127.0.0.1:9999"}\\n\'\n')
        result = self.run_wt("--session", "feat-remote")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = self.repo.with_name("project.worktrees") / "feat-remote"
        self.assertIn(["new-session", "-ds", "project_feat-remote", "-c", str(expected)], self.tmux_calls())

    def test_inside_tmux_prefers_tmux_even_when_rex_is_available(self):
        self.install_fake_rex('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["REX_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({"endpoint": "unix:///tmp/rex.sock"}))
''')
        result = self.run_wt("--window", "feat-tmux", TMUX="/tmp/tmux-1000/default,1,0", REX_BLOCK="blk-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.rex_log.exists())
        self.assertTrue(any(call[0] == "new-window" for call in self.tmux_calls()))

    def test_wt_backend_override_and_validation(self):
        self.install_fake_rex('#!/bin/sh\nprintf \'{"endpoint":"unix:///tmp/rex.sock"}\\n\'\n')
        forced_tmux = self.run_wt("--session", "feat-forced", WT_BACKEND="tmux")
        self.assertEqual(forced_tmux.returncode, 0, forced_tmux.stderr)
        self.assertTrue(any(call[0] == "new-session" for call in self.tmux_calls()))

        (self.fake_bin / "rex").unlink()
        forced_rex = self.run_wt("--session", "feat-rex-only", WT_BACKEND="rex")
        self.assertNotEqual(forced_rex.returncode, 0)
        self.assertIn("rex", forced_rex.stderr.lower())

        invalid = self.run_wt("--session", "feat-bad", WT_BACKEND="screen")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("WT_BACKEND", invalid.stderr)

    def test_picker_list_always_uses_rex_backend(self):
        result = self.run_wt("--picker-list", TMUX="/tmp/tmux-1000/default,1,0", WT_BACKEND="tmux")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [str(self.repo)])

    def test_rex_bin_dir_resolves_rex_off_path(self):
        rex_bin_dir = self.home / "custom-rex-bin"
        rex_bin_dir.mkdir()
        rex_bin = rex_bin_dir / "rex"
        rex_bin.write_text('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["REX_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if "whoami" in sys.argv:
    print(json.dumps({"endpoint": "unix:///tmp/rex.sock"}))
elif "session.list" in sys.argv:
    print(json.dumps({"sessions": []}))
elif "session.create" in sys.argv:
    print(json.dumps({"session_id": "session:bin-dir", "initial_windows": [{"window_id": "win:1", "block_ids": ["blk:1"]}]}))
''')
        rex_bin.chmod(0o755)
        result = self.run_wt(
            "--picker-open", str(self.repo), "--session", "--reattach",
            REX_BIN_DIR=str(rex_bin_dir),
            XDG_STATE_HOME=str(self.home / "state"),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"session_id": "session:bin-dir"})
        self.assertTrue(self.rex_log.exists())

        # Auto backend detection in lib/rex-detect.bash also discovers rex via REX_BIN_DIR.
        self.rex_log.unlink()
        auto_res = self.run_wt(
            "--session", "--reattach", self.repo.name,
            REX_BIN_DIR=str(rex_bin_dir),
            XDG_STATE_HOME=str(self.home / "state"),
        )
        # Dispatched to wt-rex (not tmux) because rex_server_available found REX_BIN_DIR/rex.
        self.assertFalse(self.tmux_log.exists())
        self.assertTrue(self.rex_log.exists())
        self.assertNotEqual(auto_res.returncode, 0)


if __name__ == "__main__":
    unittest.main()
