"""Real Git + disposable Rex server. No interaction with the user's apps or repos."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
WT = ROOT / 'bin/wt'
REX = shutil.which('rex') or '/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex'


@unittest.skipUnless(Path(REX).is_file() and shutil.which('git'), 'requires Rex and Git')
class Worktrees(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / 'my repo'
        self.repo.mkdir()
        self.tree = self.home / 'wt_worktrees' / 'my repo' / 'feature'
        self.sock = 'unix://' + str(self.home / 'rex.sock')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'GIT_', 'TMUX'))}
        localbin = self.home / '.local/bin'
        localbin.mkdir(parents=True)
        (localbin / 'wt').symlink_to(WT)
        for tool in ('nvim', 'pi'):
            file = localbin / tool
            file.write_text('#!/bin/sh\nexec /bin/sleep 120\n')
            file.chmod(0o755)
        self.env.update(HOME=str(self.home), XDG_STATE_HOME=str(self.home / 'state'), SHELL='/bin/sh',
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', PATH=f'{localbin}:' + os.environ['PATH'])
        self.git('init', '-b', 'main')
        self.git('config', 'user.email', 'test@example.com')
        self.git('config', 'user.name', 'Test')
        self.git('commit', '--allow-empty', '-m', 'base')
        config = self.home / 'init.lua'
        shutil.copy(ROOT / 'rex/wt.lua', self.home)
        # Substitute the GUI prompts and app focus only. A CLI action may not
        # supply a focused block, so simulate the ID the key binding receives.
        config.write_text('''
local function fixture(name)
  local f = io.open(os.getenv('HOME') .. '/' .. name)
  if f then local s = f:read('*a'); f:close(); return s end
end
rex.ui.pick = function(p)
  local id = fixture(p.title == 'Worktrees' and 'selection' or 'layout')
  if not id then return nil, 'cancelled' end
  for _, item in ipairs(p.items) do if item.id == id then return id end end
  error('unexpected picker items: ' .. id)
end
rex.ui.input = function() return 'feature' end
rex.client.queue = function(name, target) assert(name == 'session.select' and target.session_id) end
local action = rex.action
rex.action = function(spec)
  local run = spec.run
  spec.run = function(ctx, args) ctx.block_id = fixture('block'); return run(ctx, args) end
  action(spec)
end
require('wt')
''')
        server = sp.Popen([REX, 'server', 'run', '--config', config, '--listen', self.sock,
                           '--restore=false', '--state-dir', self.home / 'server'], env=self.env,
                          stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        def stop():
            server.terminate()
            server.wait(timeout=10)
        self.addCleanup(stop)
        for _ in range(150):
            if (self.home / 'rex.sock').exists():
                break
            time.sleep(.04)
        self.env['REX_SERVER'] = self.sock
        initial = self.rex('new', 'initial', '-c', self.repo, '--json')
        self.sid = initial['session_id']
        self.block = initial['initial_windows'][0]['block_ids'][0]
        self.env['REX_BLOCK'] = self.block
        (self.home / 'block').write_text(self.block)
        # macOS login briefly owns the pty before the foreground shell exists.
        for _ in range(100):
            if self.rex('block', 'call', '-b', self.block, 'process').get('foreground', {}).get('cwd'):
                break
            time.sleep(.04)

    def run_cmd(self, *args, **kwargs):
        return sp.run(args, cwd=kwargs.pop('cwd', self.repo), env=self.env, text=True, capture_output=True,
                      timeout=15, **kwargs)

    def ok(self, *args, **kwargs):
        p = self.run_cmd(*args, **kwargs)
        self.assertEqual(p.returncode, 0, (args, p.stderr))
        return p.stdout

    def git(self, *args):
        return self.ok('git', *args).strip()

    def rex(self, *args):
        return json.loads(self.ok(REX, '-S', self.sock, '--autostart=false', *args) or 'null')

    def windows(self, session=None):
        return self.rex('session', 'inspect', session or self.sid, '--json')['windows']

    def test_tab_create_reattach_close(self):
        self.git('branch', 'base')
        self.git('commit', '--allow-empty', '-m', 'advanced')
        # A long-lived command with a literal shell metacharacter and a space.
        marker = self.home / '$HOME * marker'
        self.ok(WT, '--window', 'feature', '--from', 'base', '--', 'sh', '-c',
                'printf "%s" "$2" > "$1"; exec sleep 120', 'sh', marker, 'two words')
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(.02)
        self.assertEqual(marker.read_text(), 'two words')
        self.assertEqual(self.git('rev-parse', 'feature'), self.git('rev-parse', 'base'))
        window = self.windows()[-1]
        self.ok(REX, '-S', self.sock, 'window', 'rename', window['window_id'], 'renamed')
        self.ok(WT, '--window', '--reattach', 'feature', 'false', cwd=self.tree)
        self.assertEqual(len(self.windows()), 2)
        self.assertNotEqual(self.run_cmd(WT, '--close', 'feature', input='wrong\n').returncode, 0)
        (self.tree / 'dirty').touch()
        self.assertNotEqual(self.run_cmd(WT, '--close', 'feature', input='feature\n').returncode, 0)
        self.assertEqual(len(self.windows()), 2)
        (self.tree / 'dirty').unlink()
        self.env['REX_BLOCK'] = window['focused_block_id']
        self.assertIn('outside', self.run_cmd(WT, '--close', 'feature', input='feature\n').stderr)
        self.env['REX_BLOCK'] = self.block
        self.ok(WT, '--close', 'feature', input='feature\n')
        self.assertFalse(self.tree.exists())
        self.assertEqual(len(self.windows()), 1)
        self.git('rev-parse', 'feature')

    def test_native_picker_and_session_layout(self):
        def action():
            return self.rex('do', '-s', self.sid, 'wt', '--json')
        action()  # cancel checkout selection
        (self.home / 'selection').write_text('new')
        action()  # cancel layout selection
        self.assertFalse(self.tree.exists())
        (self.home / 'layout').write_text('session-pi')
        target = action()
        self.assertNotEqual(self.sid, target['session_id'])
        w, = self.windows(target['session_id'])
        self.assertEqual(len(w['layers'][0]['blocks']), 2)
        (self.home / 'selection').write_text(str(self.tree))
        self.assertEqual(action(), target)
        self.assertEqual(len(self.windows(target['session_id'])), 1)
        (self.home / 'layout').write_text('tab')
        tab = action()
        self.assertEqual(self.sid, tab['session_id'])
        self.assertEqual(action(), tab)
        self.assertEqual(len(self.windows()), 2)
        self.assertEqual(self.windows()[-1]['label'], 'ωτ:feature')
        (self.home / 'layout').write_text('session')
        self.assertEqual(action(), target)
        self.ok(REX, '-S', self.sock, 'window', 'close', '-s', self.sid, tab['window_id'])
        self.rex('window', 'new', '-s', target['session_id'], 'unrelated', '--json')
        self.assertIn('unrelated work', self.run_cmd(WT, '--close', 'feature', input='feature\n').stderr)
        self.assertTrue(self.tree.exists())

    def test_moved_window_ambiguity_and_session_close(self):
        first = json.loads(self.ok(WT, '--picker-open', '', '--window', 'feature'))
        other = self.rex('new', 'other', '--json')['session_id']
        self.rex('api', 'call', 'session.transfer_window', json.dumps({**first, 'to_session_id': other}))
        self.env['REX_BLOCK'] = self.windows(other)[0]['focused_block_id']
        moved = json.loads(self.ok(WT, '--picker-open', self.tree, '--window', '--reattach'))
        self.env['REX_BLOCK'] = self.block
        self.assertEqual(moved, {**first, 'session_id': other})
        second = json.loads(self.ok(WT, '--picker-open', '', '--session', '--reattach', 'feature'))
        self.assertIn('ambiguous', self.run_cmd(WT, '--close', 'feature', input='feature\n').stderr)
        self.ok(REX, '-S', self.sock, 'window', 'close', '-s', other, first['window_id'])
        self.ok(WT, '--close', 'feature', input='feature\n')
        self.assertNotIn(second['session_id'], [s['session_id'] for s in self.rex('ls', '--json')['sessions']])
        self.assertEqual(len(self.windows(other)), 1)
        self.ok(WT, '--window', 'feature')  # branch retained and reusable

    def test_validation_and_external_worktree(self):
        external = self.home / 'external.checkout:alt'
        self.git('worktree', 'add', '--detach', str(external))
        self.assertIn(str(external), json.loads(self.ok(WT, '--picker-list', cwd=external)))
        result = json.loads(self.ok(WT, '--picker-open', external, '--window', '--reattach'))
        self.assertEqual(self.windows()[-1]['window_id'], result['window_id'])
        session = json.loads(self.ok(WT, '--picker-open', external, '--session', '--reattach'))
        self.assertEqual(self.rex('session', 'inspect', session['session_id'], '--json')['label'],
                         'my repo|external_checkout_alt')
        for args in [('--window', 'feature', '--from', 'missing'), ('--window', '--reattach', 'feature'),
                     ('--window', '--reattach', '--from', 'main'), ('--window', 'feature', '--pi', 'cmd')]:
            self.assertNotEqual(self.run_cmd(WT, *args).returncode, 0)
        del self.env['REX_BLOCK']
        self.assertNotEqual(self.run_cmd(WT, '--window', 'feature').returncode, 0)
        self.assertFalse(self.tree.exists())

    def test_default_base_is_current_head(self):
        main_commit = self.git('rev-parse', 'main')
        self.git('update-ref', 'refs/remotes/origin/main', main_commit)
        self.git('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')

        # Primary checkout on a non-default branch ignores origin/HEAD and main.
        self.git('checkout', '-b', 'topic')
        self.git('commit', '--allow-empty', '-m', 'topic commit')
        topic_commit = self.git('rev-parse', 'HEAD')
        self.assertNotEqual(topic_commit, main_commit)
        self.ok(WT, '--window', 'from-topic')
        self.assertEqual(self.git('rev-parse', 'from-topic'), topic_commit)

        # Primary checkout on a detached HEAD starts from that commit.
        self.git('checkout', '--detach', 'HEAD')
        self.git('commit', '--allow-empty', '-m', 'detached commit')
        detached_commit = self.git('rev-parse', 'HEAD')
        self.ok(WT, '--window', 'from-detached')
        self.assertEqual(self.git('rev-parse', 'from-detached'), detached_commit)

        # Linked worktree uses its own branch/HEAD, not the primary checkout's.
        linked = self.home / 'wt_worktrees' / 'my repo' / 'from-topic'
        self.ok('git', 'commit', '--allow-empty', '-m', 'linked commit 1', cwd=linked)
        linked_parent = self.ok('git', 'rev-parse', 'HEAD', cwd=linked).strip()
        self.ok('git', 'commit', '--allow-empty', '-m', 'linked commit 2', cwd=linked)
        linked_tip = self.ok('git', 'rev-parse', 'HEAD', cwd=linked).strip()
        self.ok(WT, '--window', 'from-linked', cwd=linked)
        self.assertEqual(self.git('rev-parse', 'from-linked'), linked_tip)
        self.ok(WT, '--window', 'from-linked-parent', '--from', 'HEAD~1', cwd=linked)
        self.assertEqual(self.git('rev-parse', 'from-linked-parent'), linked_parent)

        # Linked worktree on a detached HEAD starts from that detached commit.
        self.ok('git', 'checkout', '--detach', 'HEAD', cwd=linked)
        self.ok('git', 'commit', '--allow-empty', '-m', 'linked detached', cwd=linked)
        linked_detached = self.ok('git', 'rev-parse', 'HEAD', cwd=linked).strip()
        self.ok(WT, '--window', 'from-linked-detached', cwd=linked)
        self.assertEqual(self.git('rev-parse', 'from-linked-detached'), linked_detached)

        # Unborn HEAD fails rather than falling back to origin/HEAD or main.
        self.git('checkout', '--orphan', 'unborn')
        res = self.run_cmd(WT, '--window', 'from-unborn')
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('base revision not found: HEAD', res.stderr)
        self.assertFalse((self.home / 'wt_worktrees' / 'my repo' / 'from-unborn').exists())

    def test_default_worktrees_dir_creation_and_legacy_fallback(self):
        wt_root = self.home / 'wt_worktrees'
        self.assertFalse(wt_root.exists())

        # Creating a worktree creates ~/wt_worktrees/<repo>/<name>.
        self.ok(WT, '--window', 'fresh')
        fresh = wt_root / 'my repo' / 'fresh'
        self.assertTrue(wt_root.is_dir())
        self.assertTrue(fresh.is_dir())

        # Existing legacy worktree at <repo>.worktrees/<name> can be reattached and closed.
        legacy = self.repo.with_name('my repo.worktrees') / 'legacy-feat'
        self.git('worktree', 'add', '-b', 'legacy-feat', str(legacy))
        self.ok(WT, '--window', '--reattach', 'legacy-feat')
        self.assertEqual(self.windows()[-1]['label'], 'ωτ:legacy-feat')
        self.ok(WT, '--close', 'legacy-feat', input='legacy-feat\n')
        self.assertFalse(legacy.exists())

        # Ambiguity between ~/wt_worktrees and legacy location is refused.
        dup_legacy = self.repo.with_name('my repo.worktrees') / 'fresh'
        self.git('worktree', 'add', '--detach', str(dup_legacy))
        res = self.run_cmd(WT, '--window', '--reattach', 'fresh')
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('ambiguous', res.stderr)


@unittest.skipUnless(Path(REX).is_file() and shutil.which('git'), 'requires Rex and Git')
class RemoteWorktrees(unittest.TestCase):
    def test_remote_session_uses_exec_session(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp).resolve()
            mac_home = root / 'mac-home'
            remote_home = root / 'remote-home'
            mac_home.mkdir()
            remote_repo = remote_home / 'remote repo'
            remote_repo.mkdir(parents=True)
            remote_tree = remote_home / 'wt_worktrees' / 'remote repo' / 'remote-feat'
            remote_bin = remote_home / '.local/bin'
            remote_bin.mkdir(parents=True)
            (remote_bin / 'wt').symlink_to(WT)
            for tool in ('nvim', 'pi'):
                script = remote_bin / tool
                script.write_text('#!/bin/sh\nexec /bin/sleep 120\n')
                script.chmod(0o755)

            base_env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'GIT_', 'TMUX'))}
            base_env.update(
                HOME=str(remote_home),
                GIT_CONFIG_GLOBAL=os.devnull,
                GIT_CONFIG_NOSYSTEM='1',
            )
            for args in (
                ['git', 'init', '-b', 'main'],
                ['git', 'config', 'user.email', 'test@example.com'],
                ['git', 'config', 'user.name', 'Test'],
                ['git', 'commit', '--allow-empty', '-m', 'base'],
            ):
                sp.run(args, cwd=remote_repo, env=base_env, check=True, capture_output=True)

            shutil.copy(ROOT / 'rex/wt.lua', mac_home)
            config = mac_home / 'init.lua'
            config.write_text(f'''
local real_exec = rex.exec
local remote_home = {json.dumps(str(remote_home))}
local remote_repo = {json.dumps(str(remote_repo))}
local mac_home = {json.dumps(str(mac_home))}
local base_path = {json.dumps(os.environ['PATH'])}
local function fixture(name)
  local f = io.open(mac_home .. "/" .. name)
  if f then local s = f:read("*a"); f:close(); return s end
end
local session_fn
session_fn = function(argv, opts)
  assert(opts and opts.cwd == remote_repo, "unexpected cwd: " .. tostring(opts and opts.cwd))
  assert(opts.env and opts.env.REX_SERVER and opts.env.REX_BLOCK, "missing REX_SERVER/REX_BLOCK")
  assert(opts.env.PATH == nil, "must not leak local PATH to remote host")
  for _, arg in ipairs(argv) do
    assert(not tostring(arg):find(mac_home, 1, true), "leaked local HOME into argv: " .. tostring(arg))
  end
  local fault = fixture("fault")
  if fault == "timeout" then
    return {{ok = false, code = -1, output = "", timed_out = true, truncated = false}}
  elseif fault == "truncated" then
    return {{ok = true, code = 0, output = "[]", timed_out = false, truncated = true}}
  elseif fault == "bad_json" then
    return {{ok = true, code = 0, output = "not json\\r\\n", timed_out = false, truncated = false}}
  end
  local exec_env = {{
    HOME = remote_home,
    XDG_STATE_HOME = remote_home .. "/state",
    PATH = base_path,
    GIT_CONFIG_GLOBAL = "/dev/null",
    GIT_CONFIG_NOSYSTEM = "1",
    REX_SERVER = opts.env.REX_SERVER,
    REX_BLOCK = opts.env.REX_BLOCK,
  }}
  local r, err = real_exec(argv, {{cwd = opts.cwd, env = exec_env}})
  if not r then return nil, err end
  local out = r.ok and r.stdout or (r.stderr ~= "" and r.stderr or r.stdout)
  return {{ok = r.ok, code = r.code, output = out .. "\\r\\n", timed_out = r.timed_out, truncated = false}}
end
rex.exec = setmetatable({{session = session_fn}}, {{
  __call = function() error("unexpected local rex.exec for remote session", 0) end,
}})
rex.ui.pick = function(p)
  local id = fixture(p.title == "Worktrees" and "selection" or "layout")
  if not id then return nil, "cancelled" end
  for _, item in ipairs(p.items) do if item.id == id then return id end end
  error("unexpected picker items: " .. id)
end
rex.ui.input = function() return "remote-feat" end
rex.client.queue = function(name, target)
  assert(name == "session.select" and target and target.session_id)
end
local orig_action = rex.action
rex.action = function(spec)
  local run = spec.run
  spec.run = function(ctx, args)
    ctx = ctx or {{}}
    ctx.block_id = fixture("block")
    ctx.server = "linux-dev"
    if fixture("disable_exec_session") then rex.exec.session = nil else rex.exec.session = session_fn end
    return run(ctx, args)
  end
  orig_action(spec)
end
require("wt")
''')
            sock = 'unix://' + str(root / 'rex.sock')
            env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'GIT_', 'TMUX'))}
            env.update(HOME=str(mac_home), SHELL='/bin/sh')

            def run_rex(*args, check=True):
                return sp.run([REX, '-S', sock, '--autostart=false', *args], env=env,
                              text=True, capture_output=True, timeout=15, check=check)

            with sp.Popen([REX, 'server', 'run', '--config', str(config), '--listen', sock,
                           '--restore=false', '--state-dir', str(root / 'server')], env=env,
                          stdout=sp.DEVNULL, stderr=sp.DEVNULL) as server:
                try:
                    for _ in range(150):
                        if (root / 'rex.sock').exists():
                            break
                        time.sleep(.04)
                    initial = json.loads(run_rex('new', 'remote', '-c', str(remote_repo), '--json').stdout)
                    sid = initial['session_id']
                    block = initial['initial_windows'][0]['block_ids'][0]
                    (mac_home / 'block').write_text(block)
                    for _ in range(100):
                        proc = json.loads(run_rex('block', 'call', '-b', block, 'process').stdout)
                        if proc.get('foreground', {}).get('cwd'):
                            break
                        time.sleep(.04)

                    # Create a remote worktree as a dedicated session with nvim + Pi.
                    (mac_home / 'selection').write_text('new')
                    (mac_home / 'layout').write_text('session-pi')
                    res = run_rex('do', '-s', sid, 'wt', '--json', check=False)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    created = json.loads(res.stdout)
                    self.assertNotEqual(created['session_id'], sid)
                    self.assertTrue(remote_tree.is_dir())
                    self.assertFalse((mac_home / 'wt_worktrees').exists())
                    self.assertTrue((remote_home / 'state/wt-rex').exists())
                    self.assertFalse((mac_home / 'state/wt-rex').exists())

                    # Reattach that remote checkout as a tab in the focused remote session.
                    (mac_home / 'selection').write_text(str(remote_tree))
                    (mac_home / 'layout').write_text('tab')
                    tab_res = run_rex('do', '-s', sid, 'wt', '--json', check=False)
                    self.assertEqual(tab_res.returncode, 0, tab_res.stderr)
                    tab = json.loads(tab_res.stdout)
                    self.assertEqual(tab['session_id'], sid)
                    self.assertIn('window_id', tab)

                    # Timeout, truncation, and invalid JSON fail cleanly.
                    for fault, expected in [('timeout', 'timed out'), ('truncated', 'truncated'), ('bad_json', 'JSON')]:
                        (mac_home / 'fault').write_text(fault)
                        err_res = run_rex('do', '-s', sid, 'wt', '--json', check=False)
                        self.assertNotEqual(err_res.returncode, 0)
                        self.assertIn(expected, err_res.stderr)
                    (mac_home / 'fault').unlink()

                    # Remote session without rex.exec.session fails cleanly instead of falling back locally.
                    (mac_home / 'disable_exec_session').write_text('1')
                    no_api = run_rex('do', '-s', sid, 'wt', '--json', check=False)
                    self.assertNotEqual(no_api.returncode, 0)
                    self.assertIn('rex.exec.session', no_api.stderr)
                finally:
                    server.terminate()
                    server.wait(timeout=10)
