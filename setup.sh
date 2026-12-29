#!/bin/bash
#
# Install bin/* commands into $HOME/.local/bin, Pi extension for spi, and
# Rex Lua actions when Rex is available. On Linux or other machines without
# Rex, setup skips Rex config and wt/ts automatically fall back to tmux.
# Safe to run as ./setup.sh, or to source from bash or zsh.

# Resolve the folder this script lives in at top level so zsh $0 stays valid.
_setup_script_path="${BASH_SOURCE[0]:-$0}"
_setup_repo_root="$(cd "$(dirname "$_setup_script_path")" && pwd)"
_setup_is_sourced=0
if [ -n "${ZSH_EVAL_CONTEXT:-}" ]; then
  case "$ZSH_EVAL_CONTEXT" in *:file*) _setup_is_sourced=1 ;; esac
elif [ -n "${BASH_SOURCE:-}" ] && [ "${BASH_SOURCE[0]}" != "$0" ]; then
  _setup_is_sourced=1
fi

_setup_usage() {
  cat <<'EOF'
Usage: setup.sh [--auto | --tmux | --rex | --help]

  --auto   Install commands (wt and ts use Rex when available and fall back to
           tmux) and install Rex Lua actions only if Rex is found (default).
  --tmux   Pin wt and ts directly to the tmux backend and skip Rex setup.
  --rex    Require Rex and install Rex Lua actions alongside the commands.
  --help   Show this help message.
EOF
}

_setup_find_rex() {
  if command -v rex >/dev/null 2>&1; then
    command -v rex
    return 0
  fi
  if [ "$(uname -s)" = "Darwin" ]; then
    local candidate
    for candidate in \
      "$HOME/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex" \
      "/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"
    do
      if [ -x "$candidate" ]; then
        printf '%s\n' "$candidate"
        return 0
      fi
    done
  fi
  return 1
}

_setup_install_rex_config() {
  local repo_root=$1
  local rex_dir init_lua module src

  if [ -n "${REX_CONFIG:-}" ]; then
    init_lua="$REX_CONFIG"
    rex_dir="$(dirname "$init_lua")"
  else
    rex_dir="${XDG_CONFIG_HOME:-$HOME/.config}/rex"
    init_lua="$rex_dir/init.lua"
  fi

  mkdir -p "$rex_dir"
  for module in rxs wt; do
    src=""
    if [ -f "$repo_root/tools/ts/rex/$module.lua" ]; then
      src="$repo_root/tools/ts/rex/$module.lua"
    elif [ -f "$repo_root/rex/$module.lua" ]; then
      src="$repo_root/rex/$module.lua"
    fi
    if [ -n "$src" ]; then
      cp "$src" "$rex_dir/$module.lua"
      echo "Rex action installed: $rex_dir/$module.lua"
      if [ ! -f "$init_lua" ] || ! grep -Eq "^[[:space:]]*require[[:space:]]*(\([[:space:]]*)?[\"']${module}[\"']" "$init_lua"; then
        if [ -s "$init_lua" ] && [ -n "$(tail -c 1 "$init_lua")" ]; then
          printf '\n' >> "$init_lua"
        fi
        printf 'require("%s")\n' "$module" >> "$init_lua"
        echo "Added require(\"$module\") to $init_lua"
      fi
    fi
  done
  echo "Rex config updated (run 'rex config check && rex config reload' to apply)"
}

_setup_main() {
  local repo_root=$1
  local is_sourced=$2
  shift 2

  local mode="auto"
  if [ "$is_sourced" -eq 1 ]; then
    # Sourcing without arguments inherits the caller's positional parameters in
    # bash and zsh; only treat arguments as options if they are all known flags.
    local arg all_known=1
    for arg in "$@"; do
      case $arg in
        --auto|--tmux|--rex|-h|--help) ;;
        *) all_known=0; break ;;
      esac
    done
    if [ "$all_known" -eq 0 ]; then
      set --
    fi
  fi

  while [ $# -gt 0 ]; do
    case $1 in
      --auto) mode="auto"; shift ;;
      --tmux) mode="tmux"; shift ;;
      --rex)  mode="rex"; shift ;;
      -h|--help)
        _setup_usage
        return 0
        ;;
      *)
        echo "setup.sh: unknown option: $1" >&2
        _setup_usage >&2
        return 2
        ;;
    esac
  done

  local source_folder="$repo_root/bin"
  if [ ! -d "$source_folder" ]; then
    echo "Source folder not found: $source_folder" >&2
    return 1
  fi

  local rex_bin=""
  if [ "$mode" != "tmux" ]; then
    rex_bin="$(_setup_find_rex 2>/dev/null || true)"
  fi

  if [ "$mode" = "rex" ] && [ -z "$rex_bin" ]; then
    echo "setup.sh: --rex requested, but rex was not found" >&2
    return 1
  fi

  mkdir -p "$HOME/.local/bin"

  # Discover tools under tools/<name>/<name>.
  if [ -d "$repo_root/tools" ]; then
    find "$repo_root/tools" -mindepth 1 -maxdepth 1 -type d | sort | while IFS= read -r tool_dir; do
      name="$(basename "$tool_dir")"
      file="$tool_dir/$name"
      [ -f "$file" ] || continue
      if [ "$mode" = "tmux" ] && [ -f "$tool_dir/backends/tmux" ]; then
        ln -sf "$tool_dir/backends/tmux" "$HOME/.local/bin/$name"
        echo "Symlink created for: $tool_dir/backends/tmux -> $HOME/.local/bin/$name"
      else
        ln -sf "$file" "$HOME/.local/bin/$name"
        echo "Symlink created for: $file"
      fi
    done
  fi

  # Legacy bin/* lookup while remaining tools are migrated into tools/*.
  if [ -d "$source_folder" ]; then
    find "$source_folder" -mindepth 1 -maxdepth 1 -type f | while IFS= read -r file; do
      name="$(basename "$file")"
      if [ "$mode" = "tmux" ] && [ -f "$repo_root/lib/${name}-tmux" ]; then
        ln -sf "$repo_root/lib/${name}-tmux" "$HOME/.local/bin/$name"
        echo "Symlink created for: $repo_root/lib/${name}-tmux -> $HOME/.local/bin/$name"
      else
        ln -sf "$file" "$HOME/.local/bin/$name"
        echo "Symlink created for: $file"
      fi
    done
  fi

  echo "All files have been symlinked to $HOME/.local/bin"

  # spi needs a tiny Pi extension to report the active session without guessing.
  local extension_source="$repo_root/tools/spi/pi-extension/spi.js"
  if [ -f "$extension_source" ]; then
    local pi_extensions="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}/extensions"
    mkdir -p "$pi_extensions"
    ln -sf "$extension_source" "$pi_extensions/spi.js"
    echo "Pi extension installed: $pi_extensions/spi.js (run /reload in existing instances)"
  fi

  if [ "$mode" = "tmux" ]; then
    echo "Configured wt and ts for tmux backend (Rex setup skipped)"
    if ! command -v tmux >/dev/null 2>&1; then
      echo "Warning: tmux was not found on PATH; install tmux to use wt and ts" >&2
    fi
  elif [ -n "$rex_bin" ]; then
    _setup_install_rex_config "$repo_root"
    echo "Rex detected ($rex_bin); wt and ts use Rex when available and fall back to tmux"
  else
    echo "Rex not found; skipping Rex setup (wt and ts will fall back to tmux)"
    if ! command -v tmux >/dev/null 2>&1; then
      echo "Warning: neither rex nor tmux found on PATH; install tmux to use wt and ts" >&2
    fi
  fi
}

_setup_main "$_setup_repo_root" "$_setup_is_sourced" "$@"
_setup_status=$?
unset _setup_script_path _setup_repo_root _setup_is_sourced
unset -f _setup_usage _setup_find_rex _setup_install_rex_config _setup_main 2>/dev/null || true
if [ "$_setup_status" -ne 0 ]; then
  return "$_setup_status" 2>/dev/null || exit "$_setup_status"
fi
unset _setup_status
