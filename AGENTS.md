# AGENTS.md

## What this repo is

**bin_scripts** is a collection of small, self-contained CLI tools for everyday terminal workflows (project sessions, Git worktrees, Pi agents, password lookup).

Personal machine/app configuration (shell rc files, `~/.config/rex/init.lua`, `.tmux.conf`, terminal themes, machine-specific VPN scripts) belongs in `~/dotfiles` or stays local — not here.

## Layout

Each CLI tool lives in its own folder under `tools/<name>/`. Only truly cross-tool helpers live in `shared/`.

```text
bin_scripts/
├── AGENTS.md
├── README.md                    # summary table of tools + install & test instructions
├── setup.sh                     # installer (auto-discovers tools/*, supports selective & -i)
├── test.sh                      # unified unittest runner across tests/ and tools/*/tests/
├── shared/                      # cross-tool helpers (rex-detect.bash, tmux-session.bash)
├── tests/
│   └── test_setup.py            # installer tests
└── tools/
    └── <tool-name>/             # kebab-case or short command name, e.g. wt, ts, spi, pfzf
        ├── README.md            # what it does, CLI/UI mock, usage, How it works, Try it
        ├── <tool-name>          # executable entrypoint (starts with `# summary: ...`)
        ├── backends/            # backend implementations & helpers (optional)
        ├── rex/                 # Rex Lua action(s) coupled to this tool (optional)
        ├── pi-extension/        # companion Pi extension coupled to this tool (optional)
        └── tests/               # unittest tests for this tool (test_*.py)
```

- `setup.sh` automatically discovers every `tools/<name>/<name>` entrypoint, any `tools/<name>/pi-extension/*` files, and any `tools/<name>/rex/*.lua` files.
- Every entrypoint should include a `# summary: <one-line description>` comment near the top so `./setup.sh --list` and `./setup.sh -i` stay in sync automatically.
- When you add, rename, or remove a tool, update **both** its `tools/<name>/` folder (including `README.md` and tests) and the root `README.md` table.

## Conventions

- **Bash compatibility:** Keep Bash scripts (`setup.sh`, dispatchers, `spi`, `pfzf`, tmux backends) compatible with **macOS Bash 3.2** as well as Linux Bash. `setup.sh` must also remain safe to `source` in both bash and zsh (no unquoted globs, clean up `_setup_*` helpers/vars on exit).
- **Python backends:** Standard library only, Python 3.9+. No third-party packages.
- **Rex Lua actions:** Keep Lua modules thin UI/shortcut wrappers that delegate Git, path, and session logic to the corresponding CLI (`--picker-list` / `--picker-open`). Copy (don't symlink) Lua modules on install so branch switches in this repo don't break live shortcuts.
- **Cross-platform degradation:** macOS + Rex first is fine, but degrade cleanly on Linux or tmux-only machines and fail with clear error messages when a required command is missing.
- **Comments:** Do not comment what the code already says. Comment the *why*, edge cases, and platform quirks.
- **Per-tool README tone:** Follow the `betterpi` format — one sentence on what you get, a text mock of the CLI/picker output, usage/options, a concise **How it works** section, and a **Try it** section.

## Testing

- Run everything: `./test.sh` (pass `-v` for verbose output).
- Run one target: `./test.sh wt`, `./test.sh ts`, `./test.sh spi`, `./test.sh pfzf`, or `./test.sh setup`.
- Tests must never touch live tmux sessions, real Rex app clients, or the user's real repositories/password store. Use disposable temp directories, fake binaries on `PATH`, or disposable Rex servers.

## Version control: Git

- Inspect before committing: `git status`, `git diff`, `git log`.
- Stage only files for the current logical change.
- Commit messages: Conventional Commits scoped by tool or area (`feat(wt): …`, `fix(ts): …`, `refactor(spi): …`, `docs: …`, `chore: …`). No AI attribution trailers.
- **Only push when the user asks.** Never force-push or rewrite shared history unless explicitly requested.
