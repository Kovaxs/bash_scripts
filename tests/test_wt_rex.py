"""Real Git with a stub or a disposable Rex server; no live app interaction."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
WT = ROOT / 'bin/wt-rex'
REX = shutil.which('rex') or '/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex'


@unittest.skipUnless(shutil.which('git'), 'requires Git')
class RexCLIWorktrees(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / 'my repo'
        self.repo.mkdir()
        self.bin = self.home / '.local/bin'
        self.bin.mkdir(parents=True)
        (self.bin / 'wt-rex').symlink_to(WT)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'GIT_', 'PI_'))}
        self.env.update(HOME=str(self.home), XDG_STATE_HOME=str(self.home / 'state'),
                        XDG_CACHE_HOME=str(self.home / 'cache'), PATH=f'{self.bin}:' + os.environ['PATH'],
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        self.executable('rex', '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[2:]  # Skip --autostart=false
if args == ['whoami', '--json']:
    print(json.dumps({'endpoint': 'unix:///stub', 'block_id': 'block', 'session_id': 'session'}))
elif args == ['api', 'call', 'session.new_window', '-']:
    (Path.home() / 'layout.json').write_text(sys.stdin.read())
    print(json.dumps({'window_id': 'window', 'block_ids': ['new-block']}))
elif args == ['api', 'call', 'session.list', '-']:
    print(json.dumps({'sessions': []}))
else:
    sys.exit(f'unexpected Rex arguments: {args}')
''')
        self.env['REX_BLOCK'] = 'block'
        self.ok('git', 'init', '-b', 'main')
        self.ok('git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com',
                'commit', '--allow-empty', '-m', 'base')

    def executable(self, name, content):
        path = self.bin / name
        path.write_text(content)
        path.chmod(0o755)

    def run_cmd(self, *args, **kwargs):
        return sp.run(args, cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15, **kwargs)

    def ok(self, *args, **kwargs):
        result = self.run_cmd(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def layout(self):
        return json.loads((self.home / 'layout.json').read_text())['layout']

    def test_create_in_shared_location_with_explicit_pi_executable(self):
        self.executable('nvim', '#!/bin/sh\nexit 0\n')
        self.executable('pi', '#!/bin/sh\nprintf "%s\\n" "$@"\n')
        self.ok('wt-rex', '--picker-open', '', '--window', 'feature', '--pi')
        tree = self.home / 'workingtrees' / self.repo.name / 'feature'
        self.assertTrue(tree.is_dir())
        pane = self.layout()['split']['after']['block']['options']
        self.assertEqual(pane['cwd'], str(tree))
        self.assertEqual(pane['command'][-1], str(self.bin / 'pi'))
        # Rex's pane need not inherit the CLI's PATH to run the selected Pi.
        result = sp.run(pane['command'], cwd=tree, env={**self.env, 'PATH': '/usr/bin:/bin'},
                        text=True, capture_output=True, timeout=15, check=True)
        self.assertEqual(result.stdout.splitlines(), ['--name', 'my repo|feature'])

        self.ok('wt-rex', '--picker-open', '', '--window', '--reattach', 'feature')
        self.assertEqual(self.layout()['block']['options']['cwd'], str(tree))

    def test_named_legacy_worktree_reattach_and_close(self):
        legacy = self.repo.with_name(self.repo.name + '.worktrees') / 'legacy'
        self.ok('git', 'worktree', 'add', '-b', 'legacy', legacy)
        result = self.run_cmd('wt-rex', '--picker-open', '', '--window', 'legacy')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f'{legacy} (use --reattach)', result.stderr)
        self.ok('wt-rex', '--picker-open', '', '--window', '--reattach', 'legacy')
        self.assertEqual(self.layout()['block']['options']['cwd'], str(legacy))
        self.ok('wt-rex', '--close', 'legacy', input='legacy\n')
        self.assertFalse(legacy.exists())
        self.ok('git', 'rev-parse', '--verify', 'legacy')


@unittest.skipUnless(sys.platform == 'darwin' and Path(REX).is_file() and shutil.which('git'),
                     'requires Rex for Mac and Git')
class Worktrees(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / 'my repo'
        self.repo.mkdir()
        self.tree = self.home / 'workingtrees' / self.repo.name / 'feature'
        self.sock = 'unix://' + str(self.home / 'rex.sock')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'GIT_', 'TMUX'))}
        localbin = self.home / '.local/bin'
        localbin.mkdir(parents=True)
        (localbin / 'wt-rex').symlink_to(WT)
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
