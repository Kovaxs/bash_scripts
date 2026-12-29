# spi

List running Pi agents with live status and jump straight to their tmux pane.

```text
$ spi --list
PID    TMUX       WINDOW      PANE  STATE    PI SESSION          SESSION ID  DIRECTORY
41208  betterpi   1:π:main    %12   running  betterpi|sub-meter  a9f31c02    ~/workspace/betterpi
41955  dotfiles   2:π:.       %19   idle     (unnamed)           7c04e8b1    ~/dotfiles
42110  bin_scripts 1:ωτ:ref   %24   waiting  bin_scripts_ref     11de90ab    ~/bin_scripts.worktrees/refactor
```

In an interactive terminal, bare `spi` opens that table in `fzf` — press **Enter** to attach or switch to the selected agent's tmux pane, or **Esc** to cancel.

> **Note:** `spi` currently resolves and jumps to **tmux** panes only (Rex pane jumping is not yet implemented). Agents running outside tmux still appear in the table with `-` for tmux columns.

## Usage

| Command | What it does |
| --- | --- |
| `spi` | Interactive `fzf` picker in a terminal (falls back to `--list` when piped). |
| `spi --list` | Print the aligned table to stdout. |
| `spi --pick` | Force the interactive `fzf` picker. |
| `spi --help` | Show help and requirements. |

## How it works

- **Companion Pi extension (`pi-extension/spi.js`):** Installed by `./setup.sh` into `${PI_CODING_AGENT_DIR:-~/.pi/agent}/extensions/spi.js`. On `session_start`, `session_info_changed`, `agent_start`, `agent_settled`, `ui_prompt_start`, and `ui_prompt_end`, it atomically writes `pid`, process start time (`lstart`), `session_id`, `session_name`, `cwd`, `state` (`idle` / `running` / `waiting`), and `tmux_socket` to `${XDG_CACHE_HOME:-~/.cache}/spi/<pid>.json` (`0600` in a `0700` dir). On `session_shutdown`, it removes the file. No prompts or conversation history are ever written.
- **Process & pane discovery (`spi`):** Takes a single `ps` snapshot to find running `pi` processes (and SDK/custom launches registered in the cache), validates `pid` + `lstart` so recycled PIDs and stale files never produce phantom rows, and walks process ancestry (falling back to TTY) across all local tmux sockets to find the exact `session:window.pane` target.
- **Missing extension handling:** Running Pi instances that haven't loaded `spi.js` yet still appear with their PID and tmux location, marked `reload-needed` rather than guessing session metadata. Run `/reload` inside existing Pi instances after installing.

## Try it

Install just `spi` (and its Pi extension):

```sh
./setup.sh spi
```

Run its tests (fake process/tmux snapshots + Node test of `spi.js` lifecycle):

```sh
./test.sh spi -v
```
