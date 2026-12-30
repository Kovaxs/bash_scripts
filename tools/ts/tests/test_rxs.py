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

TOOL_DIR = Path(__file__).resolve().parents[1]
MODULE = TOOL_DIR / 'rex/rxs.lua'
TS = TOOL_DIR / 'ts'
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

    def test_remote_session_uses_exec_session(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp).resolve()
            mac_home = root / 'mac-home'
            remote_home = root / 'remote-home'
            mac_home.mkdir()
            remote_projects = remote_home / 'workspace'
            remote_project = remote_projects / 'remote project'
            remote_project.mkdir(parents=True)
            (remote_projects / 'zebra').mkdir()
            remote_bin = remote_home / '.local/bin'
            remote_bin.mkdir(parents=True)
            (remote_bin / 'ts').symlink_to(TS)
            shutil.copyfile(MODULE, mac_home / 'rxs.lua')
            config = mac_home / 'init.lua'
            config.write_text(f'''
local real_exec = rex.exec
local remote_home = {json.dumps(str(remote_home))}
local mac_home = {json.dumps(str(mac_home))}
local base_path = {json.dumps(os.environ['PATH'])}
local function fixture(name)
  local f = io.open(mac_home .. "/" .. name)
  if f then local s = f:read("*a"); f:close(); return s end
end
local session_fn
session_fn = function(argv, opts)
  assert(opts and opts.env and opts.env.REX_SERVER, "missing REX_SERVER")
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
    REX_SERVER = opts.env.REX_SERVER,
    REX_BLOCK = opts.env.REX_BLOCK,
  }}
  local r, err = real_exec(argv, {{env = exec_env}})
  if not r then return nil, err end
  local out = r.ok and r.stdout or (r.stderr ~= "" and r.stderr or r.stdout)
  return {{ok = r.ok, code = r.code, output = out .. "\\r\\n", timed_out = r.timed_out, truncated = false}}
end
rex.exec = setmetatable({{session = session_fn}}, {{
  __call = function() error("unexpected local rex.exec for remote session", 0) end,
}})
rex.ui.pick = function(p)
  assert(#p.items == 2 and p.items[1].title == "remote project" and p.items[2].title == "zebra")
  return p.items[1].id
end
rex.client.queue = function(name, args)
  assert(name == "session.select" and args and args.session_id)
end
local orig_action = rex.action
rex.action = function(spec)
  local run = spec.run
  spec.run = function(ctx, args)
    ctx = ctx or {{}}
    ctx.server = "linux-dev"
    if fixture("disable_exec_session") then rex.exec.session = nil else rex.exec.session = session_fn end
    return run(ctx, args)
  end
  orig_action(spec)
end
require("rxs")
''')
            sock = 'unix://' + str(root / 'server.sock')
            env = {k: v for k, v in os.environ.items() if not k.startswith(('REX_', 'TMUX', 'TS_'))}
            env.update(HOME=str(mac_home), SHELL='/bin/sh')

            def run(*args, check=True):
                return subprocess.run([REX, '-S', sock, '--autostart=false', *args], env=env,
                                      capture_output=True, text=True, timeout=10, check=check)

            with subprocess.Popen([REX, 'server', 'run', '--listen', sock, '--state-dir', str(root / 'server'),
                                   '--restore=false', '--config', str(config)], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server:
                try:
                    for _ in range(100):
                        if (root / 'server.sock').exists():
                            break
                        time.sleep(.05)
                    seed = json.loads(run('new', 'seed', '--json').stdout)['session_id']
                    res = run('do', '-s', seed, 'rxs', '--json', check=False)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    opened = json.loads(res.stdout)['session_id']
                    self.assertTrue((remote_home / 'state/rxs').exists())
                    self.assertFalse((mac_home / 'state/rxs').exists())
                    # Re-opening reuses the exact same remote session.
                    reused = json.loads(run('do', '-s', seed, 'rxs', '--json').stdout)['session_id']
                    self.assertEqual(reused, opened)
                    # Non-zero exit, timeout, truncation, and invalid JSON report errors cleanly.
                    missing = run('do', '-s', seed, 'rxs', 'directory=' + str(remote_home / 'missing'), check=False)
                    self.assertNotEqual(missing.returncode, 0)
                    self.assertIn('not a directory', missing.stderr)
                    for fault, expected in [('timeout', 'timed out'), ('truncated', 'truncated'), ('bad_json', 'JSON')]:
                        (mac_home / 'fault').write_text(fault)
                        err_res = run('do', '-s', seed, 'rxs', '--json', check=False)
                        self.assertNotEqual(err_res.returncode, 0)
                        self.assertIn(expected, err_res.stderr)
                    (mac_home / 'fault').unlink()
                    # Remote session without rex.exec.session fails cleanly instead of falling back locally.
                    (mac_home / 'disable_exec_session').write_text('1')
                    no_api = run('do', '-s', seed, 'rxs', '--json', check=False)
                    self.assertNotEqual(no_api.returncode, 0)
                    self.assertIn('rex.exec.session', no_api.stderr)
                finally:
                    server.terminate()
                    server.wait(timeout=10)
