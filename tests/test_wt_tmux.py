"""Run with: python3 -m unittest discover -s tests -v

Uses real Git repositories and a fake tmux; never touches live tmux sessions.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


WT_TMUX = Path(__file__).resolve().parents[1] / "lib" / "wt-tmux"
GIT = shutil.which("git")


@unittest.skipUnless(GIT, "git is required")
class TmuxWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.home = root / "home"
        self.home.mkdir()
        self.repo = root / "test repo"
        self.workspace = self.home / "wt_worktrees" / "test repo" / "feat-ui"
        self.log = root / "tmux.jsonl"
        fake_bin = root / "bin"
        fake_bin.mkdir()
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "TMUX": "test-client",
            "TMUX_LOG": str(self.log),
            "TEST_SESSION_EXISTS": "0",
            "TEST_WINDOWS": "",
            "TEST_PICK": str(self.workspace),
            "TEST_SESSION_PATH": str(self.workspace),
        }
        for name, content in {
            "tmux": '''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["TMUX_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] == "has-session":
    sys.exit(0 if os.environ["TEST_SESSION_EXISTS"] == "1" else 1)
if args[0] == "list-windows":
    print(os.environ["TEST_WINDOWS"])
if args[0] == "display-message":
    print(os.environ["TEST_SESSION_PATH"] if args[-1] == "#{session_path}" else os.getenv("TEST_CURRENT", ""))
''',
            "fzf": '''#!/usr/bin/env python3
import os, sys
paths = sys.stdin.buffer.read().split(b"\\0")
pick = os.fsencode(os.environ["TEST_PICK"])
if not pick:
    sys.exit(130)
if pick not in paths:
    sys.exit(2)
sys.stdout.buffer.write(pick + b"\\n")
''',
            "pgrep": "#!/bin/sh\necho 123\n",
            "pi": "#!/bin/sh\nprintf '%s\\n' \"$@\"\n",
            "nvim": "#!/bin/sh\nexit 0\n",
        }.items():
            path = fake_bin / name
            path.write_text(content)
            path.chmod(0o755)
        self.git("init", "-b", "main", str(self.repo), cwd=root)
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.com")
        self.git("commit", "--allow-empty", "-m", "initial")
        self.git("worktree", "add", "-b", "feat-ui", str(self.workspace))
        (self.workspace / "work.txt").write_text("unfinished work\n")
        self.before = self.git("worktree", "list", "--porcelain").stdout

    def git(self, *args, cwd=None):
        return subprocess.run(
            [GIT, *args], cwd=cwd or self.repo, env=self.env,
            text=True, capture_output=True, check=True,
        )

    def run_wt(self, *args, cwd=None, stdin=None, **env):
        return subprocess.run(
            [str(WT_TMUX), *args], cwd=cwd or self.repo, input=stdin,
            env={**self.env, **env}, text=True, capture_output=True,
        )

    def wt(self, *args, **env):
        result = self.run_wt(*args, **env)
        self.assertEqual((self.workspace / "work.txt").read_text(), "unfinished work\n")
        self.assertEqual(self.git("worktree", "list", "--porcelain").stdout, self.before)
        return result

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def assert_window_created(self, name, directory, *command):
        start = ["new-window", "-n", f"ωτ:{name}:.", "-c", str(directory), *command, ";"]
        call = next(c for c in self.calls() if c[:3] == start[:3])
        self.assertEqual(call[:len(start)], start)
        self.assertIn(["set-window-option", "@wt_root", str(directory)],
                      [call[i:i + 3] for i in range(len(call))])

    def test_picker_from_linked_checkout(self):
        external = self.repo.parent / "other checkout"
        self.git("worktree", "add", "--detach", str(external))
        self.assert_ok(self.run_wt("--window", "--reattach", "--", "ls", cwd=self.workspace,
                                   TEST_PICK=str(external)))
        self.assert_window_created(external.name, external, "ls")
        self.assert_ok(self.run_wt("--session", "--reattach", cwd=external, TEST_PICK=str(self.repo)))
        self.assertIn(["new-session", "-ds", "test repo_test repo", "-c", str(self.repo)], self.calls())

    def test_picker_cancellation(self):
        for mode in ("--session", "--window"):
            self.assert_ok(self.wt(mode, "--reattach", TEST_PICK=""))
        self.assertEqual(self.calls(), [])

    def test_session_name_collision_does_not_switch(self):
        result = self.wt("--session", "--reattach", TEST_SESSION_EXISTS="1", TEST_SESSION_PATH="/other")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(c[0] == "switch-client" for c in self.calls()))

    def test_close_only_matching_window_by_id(self):
        self.commit_file(self.workspace, "work.txt", "keep this")
        windows = f"@1 elsewhere:/some/other/feat-ui\n@2 dev:{self.workspace}"
        blocked = self.run_wt("--close", "feat-ui", TEST_WINDOWS=windows, TEST_CURRENT="dev:@2")
        self.assertIn("from outside", blocked.stderr)
        self.assert_ok(self.run_wt("--close", "feat-ui", stdin="feat-ui\n", TEST_WINDOWS=windows))
        self.assertIn(["kill-window", "-t", "@2"], self.calls())

    def test_session_switches_to_existing(self):
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", TEST_SESSION_EXISTS="1"))
        self.assertIn(["switch-client", "-t", "test repo_feat-ui"], self.calls())
        self.assertFalse(any(call[0] == "new-session" for call in self.calls()))

    def test_session_attaches_outside_tmux(self):
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", TMUX="", TEST_SESSION_EXISTS="1"))
        self.assertIn(["attach-session", "-t", "test repo_feat-ui"], self.calls())

    def test_session_creates_missing_target(self):
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui"))
        self.assertIn(["new-session", "-ds", "test repo_feat-ui", "-c", str(self.workspace)], self.calls())

    def test_session_starts_without_tmux_server(self):
        pgrep = Path(self.env["PATH"].split(":")[0]) / "pgrep"
        pgrep.write_text("#!/bin/sh\nexit 1\n")
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", TMUX=""))
        self.assertIn(["new-session", "-s", "test repo_feat-ui", "-c", str(self.workspace)], self.calls())

    def test_window_selects_exact_name(self):
        self.assert_ok(self.wt("--window", "--reattach", "feat-ui", TEST_WINDOWS=f"@1 {self.workspace}-other\n@2 {self.workspace}"))
        self.assertIn(["select-window", "-t", "@2"], self.calls())
        self.assertFalse(any(call[0] == "new-window" for call in self.calls()))

    def test_window_creates_missing_target(self):
        self.assert_ok(self.wt("--window", "--reattach", "feat-ui"))
        self.assert_window_created("feat-ui", self.workspace)

    def test_session_accepts_tool_without_separator(self):
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", "tig"))
        self.assertIn(["new-session", "-ds", "test repo_feat-ui", "-c", str(self.workspace), "tig"], self.calls())

    def test_window_passes_command_arguments_unchanged(self):
        args = ["printf", "%s\\n", "two words", "*.py", "$HOME", "", "--from"]
        self.assert_ok(self.wt("--window", "--reattach", "feat-ui", "--", *args))
        self.assert_window_created("feat-ui", self.workspace, *args)

    def test_command_options_do_not_require_separator(self):
        self.assert_ok(self.wt("--window", "--reattach", "feat-ui", "ls", "-la"))
        call = next(call for call in self.calls() if call[0] == "new-window")
        self.assertEqual(call[5:7], ["ls", "-la"])

    def test_existing_session_does_not_restart_command(self):
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", "btop", TEST_SESSION_EXISTS="1"))
        self.assertIn(["switch-client", "-t", "test repo_feat-ui"], self.calls())
        self.assertFalse(any(c[0] == "new-session" for c in self.calls()))

    def test_existing_window_does_not_restart_command(self):
        self.assert_ok(self.wt("--window", "--reattach", "feat-ui", "top", TEST_WINDOWS=f"@2 {self.workspace}"))
        self.assertEqual(self.calls(), [["list-windows", "-F", "#{window_id} #{@wt_root}"], ["select-window", "-t", "@2"]])

    def test_fresh_server_accepts_command(self):
        pgrep = Path(self.env["PATH"].split(":")[0]) / "pgrep"
        pgrep.write_text("#!/bin/sh\nexit 1\n")
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", "--", "ls", "-la", TMUX=""))
        self.assertIn(["new-session", "-s", "test repo_feat-ui", "-c", str(self.workspace), "ls", "-la"], self.calls())

    def test_empty_separator_opens_shell(self):
        self.assert_ok(self.wt("--session", "--reattach", "feat-ui", "--"))
        self.assertIn(["new-session", "-ds", "test repo_feat-ui", "-c", str(self.workspace)], self.calls())

    def test_command_requires_workspace_before_separator(self):
        result = self.wt("--window", "--", "ls")
        self.assertEqual(result.returncode, 2)
        self.assertIn("requires a workspace name", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_new_workspaces_default_to_shell(self):
        for mode in ("--session", "--window"):
            with self.subTest(mode=mode):
                name = f"new-{mode[2:]}"
                directory = self.workspace.parent / name
                self.assert_ok(self.run_wt(mode, name))
                self.assertTrue(directory.is_dir())
                if mode == "--session":
                    self.assertIn(["new-session", "-ds", f"test repo_{name}", "-c", str(directory)], self.calls())
                else:
                    self.assert_window_created(name, directory)

    def test_from_with_command_in_both_modes(self):
        self.git("branch", "base")
        base = self.git("rev-parse", "base").stdout
        self.git("commit", "--allow-empty", "-m", "advance main")
        for mode in ("--session", "--window"):
            with self.subTest(mode=mode):
                name = f"new-{mode[2:]}"
                directory = self.workspace.parent / name
                self.assert_ok(self.run_wt(mode, name, "--from", "base", "--", "ls", "-la"))
                self.assertTrue(directory.is_dir())
                self.assertEqual(self.git("rev-parse", "HEAD", cwd=directory).stdout, base)
                self.assertEqual(self.git("branch", "--show-current", cwd=directory).stdout.strip(), name)
                if mode == "--session":
                    self.assertIn(["new-session", "-ds", f"test repo_{name}", "-c", str(directory), "ls", "-la"], self.calls())
                else:
                    self.assert_window_created(name, directory, "ls", "-la")

    def test_flag_can_follow_name(self):
        self.assert_ok(self.wt("--session", "feat-ui", "--reattach"))
        self.assertIn(["switch-client", "-t", "test repo_feat-ui"], self.calls())

    def test_pi_window_starts_both_tools_at_root(self):
        self.assert_ok(self.wt("--window", "--pi", "--reattach"))
        self.assert_window_created("feat-ui", self.workspace, "nvim")
        call = next(c for c in self.calls() if c[0] == "new-window")
        self.assertEqual(call[call.index("split-window"):][:5],
                         ["split-window", "-hd", "-c", str(self.workspace), "python3"])
        self.assert_pi_names(call[-2:])

    def assert_pi_names(self, launcher_and_base):
        # Execute exactly the command passed to the right pane using fake pi.
        sessions = self.repo.parent / "sessions"
        cache = self.repo.parent / "cache"
        sessions.mkdir()
        (cache / "spi").mkdir(parents=True)
        env = {**self.env, "PI_CODING_AGENT_SESSION_DIR": str(sessions), "XDG_CACHE_HOME": str(cache)}
        def name():
            args = subprocess.check_output(["python3", *launcher_and_base], cwd=self.workspace,
                                           env=env, text=True).splitlines()
            self.assertEqual(args[0], "--name")
            return args[1]
        base = "test repo_feat-ui"
        self.assertEqual(name(), base)
        saved = sessions / "one.jsonl"
        saved.write_text(json.dumps({"type": "session_info", "name": base}) + "\n")
        self.assertEqual(name(), base + "_1")
        (cache / "spi" / "active.json").write_text(json.dumps({"pid": os.getpid(), "session_name": base + "_1"}))
        self.assertEqual(name(), base + "_2")
        with saved.open("a") as out:
            out.write(json.dumps({"type": "session_info", "name": "renamed"}) + "\n")
        self.assertEqual(name(), base)

    def test_pi_session_creates_layout_before_attaching(self):
        self.assert_ok(self.run_wt("--session", "new", "--pi", TMUX=""))
        directory = str(self.workspace.parent / "new")
        create = next(c for c in self.calls() if c[0] == "new-session")
        self.assertEqual(create[:-2], ["new-session", "-ds", "test repo_new", "-c", directory, "nvim", ";",
                                       "split-window", "-hd", "-t", "=test repo_new:", "-c", directory, "python3"])
        self.assertEqual(create[-1], "test repo_new")
        self.assertEqual(self.calls()[-1], ["attach-session", "-t", "test repo_new"])

    def test_pi_reattach_does_not_duplicate_panes(self):
        self.assert_ok(self.wt("--session", "--reattach", "--pi", TEST_SESSION_EXISTS="1"))
        self.assert_ok(self.wt("--window", "--reattach", "--pi", TEST_WINDOWS=f"@2 {self.workspace}"))
        self.assertFalse(any(c[0] in ("new-window", "new-session", "split-window") for c in self.calls()))

    def test_pi_rejects_custom_command(self):
        result = self.wt("--session", "other", "--pi", "--", "ls")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--pi cannot be combined", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_from_is_incompatible(self):
        result = self.wt("--session", "--reattach", "feat-ui", "--from", "HEAD")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--reattach cannot be combined with --from", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_requires_existing_workspace(self):
        result = self.wt("--session", "--reattach", "missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Git worktree not found: missing", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_requires_existing_directory(self):
        shutil.rmtree(self.workspace)
        result = subprocess.run(
            [str(WT_TMUX), "--session", "--reattach", "feat-ui"],
            cwd=self.repo, env=self.env, text=True, capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("workspace directory not found:", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_window_requires_tmux(self):
        result = self.wt("--window", "--reattach", "feat-ui", TMUX="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--window must be run from inside a tmux session", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_creation_still_refuses_existing_workspace(self):
        result = self.wt("--session", "feat-ui")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("use --reattach to reopen it", result.stderr)
        self.assertEqual(self.calls(), [])

    def commit_file(self, directory, name, content):
        (directory / name).write_text(content)
        self.git("add", "--", name, cwd=directory)
        self.git("commit", "-m", name, cwd=directory)
        return self.git("rev-parse", "HEAD", cwd=directory).stdout

    def test_create_from_linked_worktree_and_remote_base(self):
        tip = self.commit_file(self.workspace, "feature", "feature")
        self.git("update-ref", "refs/remotes/origin/upstream", tip.strip())
        self.assert_ok(self.run_wt("--window", "remote-work", "--from", "upstream", cwd=self.workspace))
        self.assertEqual(self.git("rev-parse", "remote-work").stdout, tip)
        self.assert_ok(self.run_wt("--window", "local-work", cwd=self.workspace))
        self.assertEqual(self.git("rev-parse", "local-work").stdout, tip)
        self.assertTrue((self.workspace.parent / "local-work").is_dir())

    def test_default_base_is_current_head(self):
        main_commit = self.git("rev-parse", "main").stdout.strip()
        self.git("update-ref", "refs/remotes/origin/main", main_commit)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

        # Primary checkout on a non-default branch ignores origin/HEAD and main.
        self.git("checkout", "-b", "topic")
        topic_commit = self.commit_file(self.repo, "topic.txt", "topic\n").strip()
        self.assertNotEqual(topic_commit, main_commit)
        self.assert_ok(self.run_wt("--window", "from-topic"))
        self.assertEqual(self.git("rev-parse", "from-topic").stdout.strip(), topic_commit)

        # Primary checkout on a detached HEAD starts from that commit.
        self.git("checkout", "--detach", "HEAD")
        detached_commit = self.commit_file(self.repo, "detached.txt", "detached\n").strip()
        self.assert_ok(self.run_wt("--window", "from-detached"))
        self.assertEqual(self.git("rev-parse", "from-detached").stdout.strip(), detached_commit)

        # Linked worktree uses its own branch/HEAD, not the primary checkout's.
        linked = self.workspace.parent / "from-topic"
        linked_parent = self.commit_file(linked, "linked1.txt", "one\n").strip()
        linked_tip = self.commit_file(linked, "linked2.txt", "two\n").strip()
        self.assert_ok(self.run_wt("--window", "from-linked", cwd=linked))
        self.assertEqual(self.git("rev-parse", "from-linked").stdout.strip(), linked_tip)
        self.assert_ok(self.run_wt("--window", "from-linked-parent", "--from", "HEAD~1", cwd=linked))
        self.assertEqual(self.git("rev-parse", "from-linked-parent").stdout.strip(), linked_parent)

        # Linked worktree on a detached HEAD starts from that detached commit.
        self.git("checkout", "--detach", "HEAD", cwd=linked)
        linked_detached = self.commit_file(linked, "linked-detached.txt", "det\n").strip()
        self.assert_ok(self.run_wt("--window", "from-linked-detached", cwd=linked))
        self.assertEqual(self.git("rev-parse", "from-linked-detached").stdout.strip(), linked_detached)

        # Unborn HEAD fails rather than falling back to origin/HEAD or main.
        self.git("checkout", "--orphan", "unborn")
        for args in (("--window", "from-unborn"), ("--window", "from-unborn-head", "--from", "HEAD")):
            res = self.run_wt(*args)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("base revision not found: HEAD", res.stderr)
            self.assertFalse((self.workspace.parent / args[1]).exists())

    def test_close_confirmation_dirty_refusal_and_branch_reuse(self):
        def close(answer):
            return self.run_wt("--close", "feat-ui", stdin=answer + "\n", TEST_SESSION_EXISTS="1")
        self.assertNotEqual(close("no").returncode, 0)
        self.assertNotEqual(close("feat-ui").returncode, 0)
        self.assertTrue((self.workspace / "work.txt").exists())
        self.assertFalse(any(c[0].startswith("kill-") for c in self.calls()))
        tip = self.commit_file(self.workspace, "work.txt", "keep this")
        self.assert_ok(close("feat-ui"))
        self.assertIn(["kill-session", "-t", "=test repo_feat-ui"], self.calls())
        self.assertFalse(self.workspace.exists())
        self.assertEqual(self.git("rev-parse", "feat-ui").stdout, tip)
        self.assert_ok(self.run_wt("--window", "feat-ui"))
        self.assertEqual((self.workspace / "work.txt").read_text(), "keep this")

    def test_creates_wt_worktrees_root_and_supports_legacy_and_symlink_home(self):
        # Fresh HOME without ~/wt_worktrees creates ~/wt_worktrees/<repo>/<name>.
        fresh_home = self.repo.parent / "fresh-home"
        fresh_home.mkdir()
        self.assertFalse((fresh_home / "wt_worktrees").exists())
        self.assert_ok(self.run_wt("--window", "brand-new", HOME=str(fresh_home)))
        expected = fresh_home / "wt_worktrees" / "test repo" / "brand-new"
        self.assertTrue((fresh_home / "wt_worktrees").is_dir())
        self.assertTrue(expected.is_dir())
        self.assert_window_created("brand-new", expected)

        # Symlinked HOME resolves to the same canonical path Git registers.
        home_link = self.repo.parent / "home-link"
        home_link.symlink_to(fresh_home)
        self.assert_ok(self.run_wt("--window", "--reattach", "brand-new", HOME=str(home_link)))
        self.assert_ok(self.run_wt("--close", "brand-new", stdin="brand-new\n", HOME=str(home_link)))
        self.assertFalse(expected.exists())

        # Legacy <repo>.worktrees/<name> can still be reattached and closed.
        legacy = self.repo.with_name("test repo.worktrees") / "legacy-ui"
        self.git("worktree", "add", "-b", "legacy-ui", str(legacy))
        self.assert_ok(self.run_wt("--window", "--reattach", "legacy-ui"))
        self.assert_window_created("legacy-ui", legacy)
        self.assert_ok(self.run_wt("--close", "legacy-ui", stdin="legacy-ui\n"))
        self.assertFalse(legacy.exists())

        # Ambiguity between ~/wt_worktrees and legacy location is refused.
        dup_legacy = self.repo.with_name("test repo.worktrees") / "feat-ui"
        self.git("worktree", "add", "--detach", str(dup_legacy))
        ambiguous = self.run_wt("--window", "--reattach", "feat-ui")
        self.assertNotEqual(ambiguous.returncode, 0)
        self.assertIn("ambiguous", ambiguous.stderr)


if __name__ == "__main__":
    unittest.main()
