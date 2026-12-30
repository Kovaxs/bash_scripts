# ts

Open or jump to a persistent session for any `~/workspace` project or directory, in Rex or tmux.

```text
$ ts
Project> better
> /Users/kovaxs/workspace/betterpi
  /Users/kovaxs/workspace/better-notes
```

Inside Rex, press **`Ctrl-J, p`** (or run **rxs: Open Project…** from the command palette) to use the native Rex picker:

```text
╭─ Open Project ──────────────────────────────────────────╮
│ Filter ~/workspace                                      │
│ ❯ betterpi                                              │
│   bin_scripts                                           │
│   dotfiles                                              │
╰─────────────────────────────────────────────────────────╯
```

First use opens a shell in the project directory. Later uses return to the same session, even after a rename or `cd`. If you closed it, a fresh session is created without adopting unrelated sessions that happen to share a label.

## Usage

| Invocation | What it does |
| --- | --- |
| `ts` | Pick an immediate subdirectory of `~/workspace` with `fzf` and open/switch to its session. |
| `ts <directory>` | Open or switch directly to `<directory>` without a picker. |
| `Ctrl-J, p` (in Rex) | Open the native Rex picker (`rxs.lua`) for `~/workspace` on the focused session's host. |
| `rex do rxs directory="$PWD"` | Invoke the Rex action directly for a specific path. |

### Backend selection

| Override | Effect |
| --- | --- |
| `TS_BACKEND=auto` (default) | Use tmux inside `$TMUX`; otherwise use Rex if inside `$REX_BLOCK` or a local Unix Rex server is running; otherwise fall back to tmux. |
| `TS_BACKEND=rex` | Force the Rex backend (`backends/rex`). |
| `TS_BACKEND=tmux` | Force the tmux backend (`backends/tmux`). |
| `REX_CLIENT=<id>` | Choose a specific Rex app client for CLI `session.select` when multiple macOS clients are attached. |

## How it works

- `ts` is a tiny Bash dispatcher that sources `shared/rex-detect.bash` and execs either `backends/rex` (Python 3) or `backends/tmux` (Bash + `shared/tmux-session.bash`).
- **Rex backend:** Stores canonical-path-to-`session_id` mappings under `${XDG_STATE_HOME:-~/.local/state}/rxs/` with `flock` serialization and idempotent `session.create` keys. Removing that state directory forgets associations without closing sessions or touching project files.
- **Rex Lua action (`rex/rxs.lua`):** Handles the native GUI picker and delegates listing and session lookup to `~/.local/bin/ts --picker-list` and `--picker-open`. Focus switching is queued directly on the invoking Mac app via `rex.client.queue("session.select", ...)`, so Remote Control does not need to be enabled for shortcuts.
- **Remote sessions (Rex 1.0.2+):** `rxs.lua` runs `~/.local/bin/ts` through `rex.exec.session(...)`, so `Ctrl-J, p` lists `~/workspace` and opens sessions on whichever machine (macOS or remote Linux) owns the focused session. Older Rex versions fall back to `rex.exec(...)`.
- **tmux backend:** Sanitizes `.` to `_` in the directory basename and creates/switches/attaches to that tmux session via `shared/tmux-session.bash`.

## Try it

Install just `ts`:

```sh
./setup.sh ts
```

Run its tests (tmux fallback, Rex backend, and disposable-server Lua action tests):

```sh
./test.sh ts -v
```
