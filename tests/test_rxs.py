"""Exercise the real Rex action on a disposable local server, without a GUI."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'rex/rxs.lua'
TS = ROOT / 'bin/ts'
REX = shutil.which('rex') or '/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex'


@unittest.skipUnless(Path(REX).is_file(), 'requires Rex')
class RxsTest(unittest.TestCase):
    def test_project_lifecycle(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            home = Path(tmp).resolve()
            projects = home / 'workspace'
            project = projects / 'test project'
            project.mkdir(parents=True)
            (projects / 'zzz').mkdir()
            (projects / 'not a directory').touch()
            localbin = home / '.local/bin'
            localbin.mkdir(parents=True)
            (localbin / 'ts').symlink_to(TS)
            shutil.copyfile(MODULE, home / 'rxs.lua')
            config = home / 'init.lua'
            # Substitute only the GUI: the picker, client dispatch, filesystem,
            # session creation, rename, and close are otherwise tested in Rex.
            config.write_text('''
rex.ui.pick = function(p)
  assert(#p.items == 2 and p.items[1].title == "test project" and p.items[2].title == "zzz")
  if io.open(os.getenv("HOME") .. "/cancel") then return nil, "cancelled" end
  return p.items[1].id
end
rex.client.queue = function(name, args) assert(name == "session.select" and args.session_id) end
require("rxs")
''')
            sock = 'unix://' + str(home / 'server.sock')
            env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'TMUX', 'TS_'))}
            env.update(HOME=str(home), XDG_STATE_HOME=str(home / 'state'), SHELL='/bin/sh',
                       PATH=f'{localbin}:' + os.environ['PATH'])
            def run(*args, check=True):
                return subprocess.run([REX, '-S', sock, '--autostart=false', *args], env=env,
                                      capture_output=True, text=True, timeout=10, check=check)

            def open_project(*args):
                res = run('do', 'rxs', '--json', *args, check=False)
                self.assertEqual(res.returncode, 0, res.stderr)
                return json.loads(res.stdout)['session_id']

            with subprocess.Popen([REX, 'server', 'run', '--listen', sock, '--state-dir', str(home / 'server'),
                                   '--restore=false', '--config', str(config)], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
                try:
                    for _ in range(100):
                        if (home / 'server.sock').exists():
                            break
                        time.sleep(.05)
                    (home / 'cancel').touch()
                    run('do', 'rxs')
                    self.assertFalse((home / 'state/rxs').exists())
                    (home / 'cancel').unlink()
                    first = open_project()
                    run('session', 'rename', first, 'renamed')
                    alias = home / 'alias'
                    alias.symlink_to(project)
                    self.assertEqual(first, open_project('directory=' + str(alias)))
                    other = home / 'elsewhere' / project.name
                    other.mkdir(parents=True)
                    self.assertNotEqual(first, open_project('directory=' + str(other)))
                    self.assertNotEqual(run('do', 'rxs', 'directory=' + str(home / 'missing'), check=False).returncode, 0)
                    run('kill', first)
                    self.assertNotEqual(first, open_project())
                    self.assertEqual(len(json.loads(run('ls', '--json').stdout)['sessions']), 2)
                finally:
                    server.terminate()
                    server.wait(timeout=10)
