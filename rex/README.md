# ts / rxs — open a project in Rex (or tmux)

Run `ts [directory]` from a shell, press **Ctrl-J, then P** (lowercase `p`), or
search the Rex command palette for **rxs: Open Project…**. With no directory,
filter the immediate subdirectories of `~/workspace`; Return shows the
project's session, Esc does nothing. First use opens a shell in the project.
Later uses return to the same session, even after a rename or `cd`. If you
closed it, a fresh session is created without adopting unrelated sessions just
because their labels match.

## Install

Run `./setup.sh` (safe to execute or source from bash/zsh):

- When Rex is installed (macOS or Linux), `./setup.sh` symlinks `bin/*` into
  `~/.local/bin`, copies `rex/rxs.lua` and `rex/wt.lua` next to your Rex
  `init.lua` (`REX_CONFIG` or `${XDG_CONFIG_HOME:-~/.config}/rex/init.lua`),
  and adds missing `require("rxs")` / `require("wt")` lines while preserving
  existing bindings. Then run `rex config check` and `rex config reload`.
- On Linux or other machines without Rex, `./setup.sh` skips Rex setup cleanly
  and both `wt` and `ts` automatically fall back to tmux.
- Pass `./setup.sh --tmux` to pin `~/.local/bin/wt` and `~/.local/bin/ts`
  directly to the tmux backend and skip Rex setup even when Rex is present, or
  `./setup.sh --rex` to require Rex.

Copying rather than symlinking the Lua modules keeps shortcuts working if this
checkout switches branches. Remove the `require` lines and reload to uninstall.

`bin/ts` uses Rex (`lib/ts-rex`) inside Rex sessions or when a local Unix Rex
server is running, and automatically falls back to tmux (`lib/ts-tmux`) inside
tmux sessions or when Rex is unavailable. Set `TS_BACKEND=rex` or
`TS_BACKEND=tmux` to force a backend explicitly. The `rxs` Rex action
(`rex/rxs.lua`) handles the native GUI picker and delegates session creation
and lookup to `~/.local/bin/ts`, sharing the same path-to-session mappings
under `${XDG_STATE_HOME:-$HOME/.local/state}/rxs/`. Removing that directory
forgets associations without closing sessions or changing project files.

From a shell with a suitable Rex client available, `ts "$PWD"` or
`rex do rxs directory="$PWD"` skips the picker. Switching sessions from the CLI
uses `session.select` and may require enabling Remote Control (or setting
`REX_CLIENT`); the `Ctrl-J, p` shortcut queues selection on the invoking app
directly without that setup.

`python3 -m unittest discover -s tests -p test_rxs.py` exercises the action on
a disposable Rex server, substituting only the picker response and UI dispatch.

## Remote Sessions

Both `rex/rxs.lua` (**Ctrl-J, p**) and `rex/wt.lua` (**Ctrl-J, t**) use
`rex.exec.session(...)` (Rex 1.0.2+) to run `~/.local/bin/ts` and
`~/.local/bin/wt` on whichever host owns the focused session — macOS for local
sessions and Linux for remote sessions:

- **Ctrl-J, p** lists `~/workspace` on the focused session's machine and opens
  or reuses the project's session on that machine.
- **Ctrl-J, t** runs `~/.local/bin/wt` in the focused terminal's directory on
  that machine, managing worktrees and Rex tabs/sessions there.
- Focus switching is queued directly on the invoking Mac app via
  `rex.client.queue("session.select", ...)`, so no Remote Control setting is
  needed on the Mac app.

To enable this, run `./setup.sh` on your Mac (then `rex config check && rex
config reload`) and `./setup.sh` on each remote Linux host so `~/.local/bin/ts`
and `~/.local/bin/wt` are installed there. Local sessions on Rex versions older
than 1.0.2 (or invocations with no active session) continue to fall back to
`rex.exec(...)`.

## wt — Git worktrees in Rex

**Ctrl-J, then t** opens **wt: Worktrees…** for the focused terminal's Git
repository. Select a registered checkout (including the primary or an
externally located worktree), or choose **New worktree…** and enter its name.
Then choose **Tab** in the current session or a dedicated **Session**, each
with shell or nvim + Pi. An existing target of the chosen kind is reused
without changing its layout. Esc cancels; deletion is CLI-only.

`./setup.sh` links `bin/wt` as `~/.local/bin/wt` (keeping the repository layout
so it can find `lib/wt-rex`, `lib/wt-tmux`, and `lib/wt-pi.py`). At runtime,
`wt` uses Rex inside Rex sessions or whenever a local Unix Rex server is
running, and automatically falls back to tmux inside tmux sessions or when Rex
is unavailable (for example, Linux sessions without Rex). Set `WT_BACKEND=rex`
or `WT_BACKEND=tmux` to force a backend explicitly. The Rex backend requires
Python 3.9+, Git, and a running local Rex server; the tmux fallback requires
Git and tmux (plus Python 3 for `--pi`). Only the optional CLI picker requires
fzf.

    wt --window feat-ui --from main --pi
    wt --session --reattach feat-ui
    wt --window --reattach              # fzf: every existing checkout
    wt --session build -- make test     # command argv, not shell text
    wt --close feat-ui

New worktrees are created under `~/wt_worktrees/<repo>/<workspace>` (creating
`~/wt_worktrees` automatically if it does not exist yet). Existing worktrees
created in the legacy `<repo>.worktrees/<workspace>` location remain accessible
to `--reattach` and `--close`.

`--window` is scoped to the invoking Rex session; `--session` manages a
dedicated session. From the CLI, switching apps/sessions uses `session.select`
and may need Remote Control enabled on the Mac client. Set `REX_CLIENT` to
choose a client explicitly. The shortcut instead queues selection on the
invoking app. New dedicated sessions and Pi display names use `project|worktree`
(Pi adds `_1`, `_2`, etc. on collision). Existing names are not changed.
New tabs use a stable `ωτ:NAME` label, not a cwd-based title.

Associations in `${XDG_STATE_HOME:-~/.local/state}/wt-rex/` use the local
server endpoint, checkout path and Rex IDs, never a label or pane cwd.
Reattach doesn't rerun commands. Close displays Git status and target,
requires the exact name, leaves dirty worktrees open, and refuses ambiguous
targets, the invoking target, and targets with additional panes or tabs.
Branches are retained. If a target is ambiguous, close an extra tab/session
manually before retrying. Closing a tab in Rex never deletes a Git worktree.
