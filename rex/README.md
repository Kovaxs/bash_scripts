# rxs — open a project in Rex for Mac

Press **Ctrl-J, then P** (lowercase `p`), or search the Rex command palette for
**rxs: Open Project…**. Filter the immediate subdirectories of `~/workspace`;
Return shows the project's session, Esc does nothing. First use opens a shell
in the project. Later uses return to the same session, even after a rename or
`cd`. If you closed it, `rxs` creates a fresh session. It does not adopt
unrelated sessions just because their labels match.

## Install on this Mac

1. Copy `rex/rxs.lua` next to your Rex `init.lua` (normally `~/.config/rex/`).
2. Add `require("rxs")` once to `init.lua`, preserving existing bindings.
3. Run `rex config check` and then `rex config reload` in a Rex terminal.

Remove the `require` line and reload to uninstall.

`rxs` is a Rex action, not a standalone executable. From a shell with a suitable
Rex client available, `rex do rxs directory="$PWD"` skips the picker. Client
control from the CLI may require enabling Remote Control and selecting a
client; the app shortcut doesn't need that setup. Rex may show picker prompts
on other connected clients too.

The local Mac's path-to-session mappings are stored under
`${XDG_STATE_HOME:-$HOME/.local/state}/rxs/`. Removing this directory forgets
associations without closing sessions or changing project files.

`python3 -m unittest discover -s tests -p test_rxs.py` exercises the action on
a disposable Rex server, substituting only the picker response and UI dispatch.

## wt-rex — Git worktrees in Rex

**Ctrl-J, then t** opens **wt: Worktrees…** for the focused terminal's Git
repository. Select a registered checkout (including the primary or an
externally located worktree), or choose **New worktree…** and enter its name.
Then choose **Tab** in the current session or a dedicated **Session**, each
with shell or nvim + Pi. An existing target of the chosen kind is reused
without changing its layout. Esc cancels; deletion is CLI-only.

Run `./setup.sh` from the repository root to link both commands into
`~/.local/bin`: `wt-rex` for Rex and `wt` for tmux. Copy `rex/wt.lua`
alongside `rxs.lua`, add `require("wt")` to `init.lua` if it isn't there
already, then run `rex config check` and `rex config reload`. If you already
installed the picker, replace its old `wt.lua` so it calls `wt-rex`.

`wt-rex` requires Python 3.9+, Git and a running local Rex server; no tmux or
Pi extension. Only the optional CLI picker requires fzf.

    wt-rex --window feat-ui --from main --pi
    wt-rex --session --reattach feat-ui
    wt-rex --window --reattach              # fzf: every existing checkout
    wt-rex --session build -- make test     # command argv, not shell text
    wt-rex --close feat-ui

`--window` is scoped to the invoking Rex session; `--session` manages a
dedicated session. From the CLI, switching apps/sessions uses `session.select`
and may need Remote Control enabled on the Mac client. Set `REX_CLIENT` to
choose a client explicitly. The shortcut instead queues selection on the
invoking app. New dedicated sessions and Pi display names use `project|worktree`
(Pi adds `_1`, `_2`, etc. on collision). Existing names are not changed.
New tabs use a stable `ωτ:NAME` label, not a cwd-based title.

Both commands create worktrees in `~/workingtrees/<project>/<workspace>`,
using the primary checkout's directory name as the project. They can reattach
to the same checkout, including named worktrees in the old
`<primary-repo>.worktrees` location. `--close` removes the Git checkout
itself and only closes targets in the command's own backend. Close any
other Rex or tmux panes using that checkout first.

Associations in `${XDG_STATE_HOME:-~/.local/state}/wt-rex/` use the local
server endpoint, checkout path and Rex IDs, never a label or pane cwd.
Reattach doesn't rerun commands. Close displays Git status and target,
requires the exact name, leaves dirty worktrees open, and refuses ambiguous
targets, the invoking target, and targets with additional panes or tabs.
Branches are retained. If a target is ambiguous, close an extra tab/session
manually before retrying. Closing a tab in Rex never deletes a Git worktree.
