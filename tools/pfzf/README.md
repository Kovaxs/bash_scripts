# pfzf

Fuzzy-search `pass` entries by name and copy the selected password to the clipboard.

```text
$ pfzf work
╭─────────────────────────────────────────────────────────╮
│ Enter: copy password | Esc: cancel                      │
│ Password > work                                         │
│ ❯ work/github                                           │
│   work/email                                            │
│   work/vpn                                              │
╰─────────────────────────────────────────────────────────╯
Copied work/github to clipboard. Will clear in 45 seconds.
```

## Usage

| Command | What it does |
| --- | --- |
| `pfzf` | Fuzzy-search all `.gpg` entries in `${PASSWORD_STORE_DIR:-~/.password-store}` and copy the selected secret. |
| `pfzf <query>` | Open the picker pre-filtered with `<query>`. |

## How it works

- Lists only `.gpg` entry names (never decrypts anything during search) using NUL (`\0`) delimiters end-to-end so entry names with spaces or special characters are preserved safely.
- Cancelling with **Esc** or **Ctrl-C** exits `0` without calling `pass` or touching the clipboard.
- Invokes `pass show --clip "./$selected"` — the leading `./` ensures entry names starting with `-` can never be parsed as `pass` options.
- Extends `PATH` with standard Homebrew and Nix fallback locations while preserving the caller's existing `PATH`.

## Try it

Install just `pfzf`:

```sh
./setup.sh pfzf
```

Run its tests:

```sh
./test.sh pfzf -v
```
