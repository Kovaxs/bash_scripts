# wt

Create or reattach Git worktrees in a Rex tab/session (or tmux window/session), optionally opening an `nvim` + named `pi` split.

```text
$ wt --window feat-ui --from main --pi
wt: creating worktree feat-ui from main

╭──────────────────────────────┬──────────────────────────────╮
│ nvim                         │ pi --name bin_scripts|feat-ui│
│                              │                              │
│ ~/wt_worktrees/repo/feat-ui  │ › Ask pi anything…           │
╰──────────────────────────────┴──────────────────────────────╯
```

Inside Rex, press **`Ctrl-J, t`** (or run **wt: Worktrees…** from the command palette) to pick an existing checkout or create a new one, then choose **Tab** or **Session** and **Shell** or **nvim + Pi**:

```text
╭─ Worktrees ─────────────────────────────────────────────╮
│ Filter checkouts                                        │
│ ❯ New worktree…                                         │
│   feat-ui      ~/wt_worktrees/app/feat-ui               │
│   app          ~/workspace/app                          │
╰─────────────────────────────────────────────────────────╯
```

## Usage

| Command | What it does |
| --- | --- |
| `wt --window NAME [--from REV] [--pi] [-- CMD...]` | Create `~/wt_worktrees/<repo>/NAME` and open a tab/window in the current session. |
| `wt --session NAME [--from REV] [--pi] [-- CMD...]` | Create `~/wt_worktrees/<repo>/NAME` and open a dedicated session. |
| `wt --window --reattach [NAME] [--pi] [-- CMD...]` | Reopen or focus an existing registered worktree in a tab/window (omit `NAME` for `fzf`). |
| `wt --session --reattach [NAME] [--pi] [-- CMD...]` | Reopen or switch to an existing registered worktree in its dedicated session. |
| `Ctrl-J, t` (in Rex) | Interactive Rex picker (`wt.lua`) for the focused terminal's Git repository. |

### Backend & environment variables

| Variable | Effect |
| --- | --- |
| `WT_BACKEND=auto` (default) | Use tmux inside `$TMUX`; otherwise use Rex if inside `$REX_BLOCK` or a local Unix Rex server is running; otherwise fall back to tmux. |
| `WT_BACKEND=rex` | Force the Rex backend (`backends/rex`). |
| `WT_BACKEND=tmux` | Force the tmux backend (`backends/tmux`). |
| `REX_CLIENT=<id>` | Choose a specific Rex app client for CLI `session.select` when multiple macOS clients are attached. |

## How it works

- **Worktree model:** New linked checkouts live at `~/wt_worktrees/<repo>/<name>` (creating `~/wt_worktrees` on demand) on a local branch of the same name. Existing worktrees in the legacy `<primary-repo>.worktrees/<name>` location remain accessible to `--reattach`. New branches start from the current `HEAD` unless `--from REV` is given (falling back to `origin/<REV>` if needed); existing local branches are reused directly.
- **`--pi` layout (`backends/pi-launch.py`):** Opens `nvim` on the left and `pi --name <base>` on the right (`project|worktree` in Rex, `project_worktree` in tmux). Scans existing Pi session files and `$XDG_CACHE_HOME/spi/*.json`, appending `_1`, `_2`, etc. on collision, and holds an inheritable `flock` across `exec` so simultaneous launches never collide.
- **Stable target identity:**
  - *Rex:* Tracks endpoint + checkout path + Rex IDs under `${XDG_STATE_HOME:-~/.local/state}/wt-rex/` — never matches by label or pane cwd. New tabs get a stable `ωτ:NAME` label.
  - *tmux:* Stores `@wt_root`, `@wt_name`, and `@wt_pattern` window options so `automatic-rename-format` shows `ωτ:<name>:<relpath>` and reattach finds the exact window even after `cd`.
- **Reattach & removal:** Reusing an existing tab/session focuses it without changing its layout or rerunning launch commands. Closing a tab in Rex never deletes a Git worktree; remove worktrees with Lazygit or `git worktree remove <path>`.
- **Remote sessions (Rex 1.0.2+):** `rex/wt.lua` resolves the focused terminal's cwd and runs `~/.local/bin/wt` through `rex.exec.session(...)`, managing worktrees and Rex tabs/sessions natively on whichever host owns the focused session.

## Try it

Install just `wt`:

```sh
./setup.sh wt
```

Run its tests (Rex integration, tmux backend, and auto-fallback tests):

```sh
./test.sh wt -v
```
