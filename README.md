# bin_scripts

Small, self-contained CLI tools for projects, Git worktrees, Pi agents, and passwords. Each one does one job well and degrades cleanly across macOS and Linux.

## Tools

| Tool | What you get | Backends / Integrations | Requires |
| --- | --- | --- | --- |
| [`ts`](tools/ts/README.md) | Open or jump to a persistent session for a `~/workspace` project or directory. | Rex (`Ctrl-J, p`), automatic tmux fallback, remote Rex sessions | `python3` (Rex) or `tmux`; `fzf` for CLI picker |
| [`wt`](tools/wt/README.md) | Create or reattach Git worktrees in a tab or session, optionally with an `nvim` + named `pi` split. | Rex (`Ctrl-J, t`), automatic tmux fallback, remote Rex sessions | `git`, `python3`, Rex or `tmux`; `nvim` + `pi` for `--pi`; `fzf` for CLI picker |
| [`spi`](tools/spi/README.md) | List running Pi agents with live state and jump to their tmux pane. | Companion Pi extension (`spi.js`), tmux | `jq`, `awk`, `column`; `fzf` + `tmux` to jump |
| [`pfzf`](tools/pfzf/README.md) | Fuzzy-search `pass` entries by name and copy the selected password to the clipboard. | Standalone CLI | `pass`, `fzf` |

## Install

Install every tool into `~/.local/bin` (plus companion Pi extensions, and Rex Lua actions when Rex is detected):

```sh
./setup.sh
```

Or install only the tools you want:

```sh
./setup.sh ts wt
```

Use interactive mode to choose tools and backend with a picker (`fzf` when available, plain prompts otherwise):

```sh
./setup.sh -i
```

Other installer options:

```sh
./setup.sh --list          # List available tools and summaries
./setup.sh --tmux          # Pin ts and wt to tmux and skip Rex config
./setup.sh --rex           # Require Rex and install Rex Lua actions
```

`setup.sh` is also safe to `source` from bash or zsh. When Rex actions are installed, apply them with:

```sh
rex config check && rex config reload
```

### Remote Rex sessions

On Rex `1.0.2+`, `Ctrl-J, p` (`ts`) and `Ctrl-J, t` (`wt`) execute on whichever host owns the focused session. Run `./setup.sh` on your Mac and `./setup.sh` (or `./setup.sh ts wt`) on each remote Linux host so `~/.local/bin/ts` and `~/.local/bin/wt` exist there.

## Testing

Run the full test suite:

```sh
./test.sh
```

Or run a single tool's tests (or installer tests):

```sh
./test.sh wt
./test.sh setup -v
```
