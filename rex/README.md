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

Copying rather than symlinking lets the shortcut keep working if this checkout
switches back to its tmux branch. No changes to the old tools or `setup.sh`
are needed. Remove the `require` line and reload to uninstall.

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

## wt — Git worktrees in Rex

**Ctrl-J, then t** opens **wt: Worktrees…** for the focused terminal's Git
repository. Select a registered checkout (including the primary or an
externally located worktree), or choose **New worktree…** and enter its name.
Then choose **Tab** in the current session or a dedicated **Session**, each
with shell or nvim + Pi. An existing target of the chosen kind is reused
without changing its layout. Esc cancels; deletion is CLI-only.

On the Rex checkout, link `bin/wt` as `~/.local/bin/wt` (keep the repository
layout so it can find `lib/wt-pi.py`). Copy `rex/wt.lua` alongside `rxs.lua`,
add `require("wt")` to `init.lua`, then check and reload the config. The
shortcut calls that same executable, so keep its checkout on the Rex branch.
It requires Python 3.9+, Git and a running local Rex server; no tmux or Pi
extension. Only the optional CLI picker requires fzf.

    wt --window feat-ui --from main --pi
    wt --session --reattach feat-ui
    wt --window --reattach              # fzf: every existing checkout
    wt --session build -- make test     # command argv, not shell text
    wt --close feat-ui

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
