"""Exercise the directory sessionizer outside Git and without live tmux."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


BIN = Path(__file__).resolve().parents[1] / "bin"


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
        for name in ("ts", "wt"):
            (commands / name).symlink_to(BIN / name)
        for name, script in {
            "fzf": "#!/bin/sh\nhead -n 1\n",
            "pgrep": "#!/bin/sh\nexit 1\n",
            "tmux": "#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n",
        }.items():
            path = commands / name
            path.write_text(script)
            path.chmod(0o755)
        self.env = {**os.environ, "HOME": str(self.home), "TMUX": "",
                    "PATH": f"{commands}:{os.environ['PATH']}"}

    def cli(self, *args):
        return subprocess.run(args, cwd=self.home, env=self.env, text=True, capture_output=True)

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
        self.assertEqual(self.cli("wt", str(self.project)).returncode, 2)
        help_result = self.cli("wt", "--help")
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("wt --session", help_result.stdout)
