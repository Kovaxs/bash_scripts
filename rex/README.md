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
