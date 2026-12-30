#!/bin/bash
#
# Install tools/<name>/<name> commands into $HOME/.local/bin, companion Pi
# extensions, and Rex Lua actions when Rex is available. On Linux or other
# machines without Rex, setup skips Rex config and tools with a tmux backend
# automatically fall back to tmux.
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
Usage: setup.sh [--auto | --tmux | --rex] [-i | --interactive] [--list] [--help] [TOOL...]

  --auto         Install commands (Rex when available, automatic fallback to tmux)
                 and install Rex Lua actions only if Rex is found (default).
  --tmux         Pin tools with a tmux backend directly to tmux and skip Rex setup.
  --rex          Require Rex and install Rex Lua actions alongside the commands.
  -i, --interactive
                 Interactively select which tools (and backend) to install.
  --list         List available tools and exit.
  -h, --help     Show this help message.

Pass one or more TOOL names to install a subset (for example: ./setup.sh ts wt).
With no TOOL arguments, all tools are installed non-interactively unless -i is set.
EOF
}

_setup_all_tools() {
  local repo_root=$1
  local tools_dir="$repo_root/tools"
  [ -d "$tools_dir" ] || return 0
  find "$tools_dir" -mindepth 1 -maxdepth 1 -type d | sort | while IFS= read -r dir; do
    local name
    name="$(basename "$dir")"
    if [ -f "$dir/$name" ]; then
      printf '%s\n' "$name"
    fi
  done
}

_setup_tool_summary() {
  local tool_file=$1
  local line
  line="$(grep -m 1 '^# summary:[[:space:]]*' "$tool_file" 2>/dev/null || true)"
  if [ -n "$line" ]; then
    printf '%s\n' "${line#*: }"
  else
    printf '%s\n' "CLI tool"
  fi
}

_setup_list_tools() {
  local repo_root=$1
  local name summary
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    summary="$(_setup_tool_summary "$repo_root/tools/$name/$name")"
    printf '%-8s %s\n' "$name" "$summary"
  done <<EOF
$(_setup_all_tools "$repo_root")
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

_setup_install_rex_lua() {
  local lua_src=$1
  local rex_dir init_lua module

  if [ -n "${REX_CONFIG:-}" ]; then
    init_lua="$REX_CONFIG"
    rex_dir="$(dirname "$init_lua")"
  else
    rex_dir="${XDG_CONFIG_HOME:-$HOME/.config}/rex"
    init_lua="$rex_dir/init.lua"
  fi

  module="$(basename "$lua_src" .lua)"
  mkdir -p "$rex_dir"
  cp "$lua_src" "$rex_dir/$module.lua"
  echo "Rex action installed: $rex_dir/$module.lua"

  if [ ! -f "$init_lua" ] || ! grep -Eq "^[[:space:]]*(require[[:space:]]*(\([[:space:]]*)?|pcall[[:space:]]*\([[:space:]]*require[[:space:]]*,[[:space:]]*)[\"']${module}[\"']" "$init_lua"; then
    if [ -s "$init_lua" ] && [ -n "$(tail -c 1 "$init_lua")" ]; then
      printf '\n' >> "$init_lua"
    fi
    printf 'require("%s")\n' "$module" >> "$init_lua"
    echo "Added require(\"$module\") to $init_lua"
  fi
}

_setup_pick_tools_interactive() {
  local repo_root=$1
  local available=$2
  local name summary line answer chosen=""

  if [ -t 0 ] && command -v fzf >/dev/null 2>&1; then
    local menu=""
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      summary="$(_setup_tool_summary "$repo_root/tools/$name/$name")"
      menu="${menu}${name}	${summary}
"
    done <<EOF
$available
EOF
    local picked rc=0
    picked="$(printf '%s' "$menu" | fzf --multi --height=40% --layout=reverse --border \
      --delimiter='	' --prompt='Install tools > ' \
      --header='Tab: toggle | Ctrl-A: select all | Enter: confirm | Esc: cancel' \
      --bind='ctrl-a:select-all')" || rc=$?
    if [ "$rc" -ne 0 ] || [ -z "$picked" ]; then
      return 130
    fi
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      name="${line%%	*}"
      chosen="${chosen}${name}
"
    done <<EOF
$picked
EOF
    printf '%s' "$chosen"
    return 0
  fi

  # Plain prompt fallback when fzf is unavailable or stdin is not a TTY.
  # Read tool names from fd 3 so user answers still come from stdin (fd 0).
  while IFS= read -r name <&3; do
    [ -n "$name" ] || continue
    summary="$(_setup_tool_summary "$repo_root/tools/$name/$name")"
    printf 'Install %s (%s)? [Y/n] ' "$name" "$summary" >&2
    if ! IFS= read -r answer; then
      break
    fi
    case "$answer" in
      ""|[yY]|[yY][eE][sS])
        chosen="${chosen}${name}
"
        ;;
      [nN]|[nN][oO])
        ;;
      *)
        echo "setup.sh: expected y or n (got: $answer)" >&2
        return 2
        ;;
    esac
  done 3<<EOF
$available
EOF

  if [ -z "$chosen" ]; then
    return 130
  fi
  printf '%s' "$chosen"
  return 0
}

_setup_pick_backend_interactive() {
  local rex_bin=$1
  local note answer
  if [ -n "$rex_bin" ]; then
    note="Rex detected"
  else
    note="tmux fallback"
  fi
  printf 'Backend for Rex/tmux tools [1: auto (%s), 2: tmux, 3: rex] (default: 1): ' "$note" >&2
  if ! IFS= read -r answer; then
    printf 'auto\n'
    return 0
  fi
  case "$answer" in
    ""|1|auto) printf 'auto\n' ;;
    2|tmux)    printf 'tmux\n' ;;
    3|rex)     printf 'rex\n' ;;
    *)
      echo "setup.sh: invalid backend selection: $answer" >&2
      return 2
      ;;
  esac
}

_setup_main() {
  local repo_root=$1
  local is_sourced=$2
  shift 2

  local tools_dir="$repo_root/tools"
  if [ ! -d "$tools_dir" ]; then
    echo "Tools directory not found: $tools_dir" >&2
    return 1
  fi

  local available
  available="$(_setup_all_tools "$repo_root")"

  local mode="auto"
  local mode_explicit=0
  local interactive=0
  local list_only=0
  local requested=""

  if [ "$is_sourced" -eq 1 ]; then
    # Sourcing without arguments inherits the caller's positional parameters in
    # bash and zsh; only treat arguments as options/tools if all are recognized.
    local arg all_known=1
    for arg in "$@"; do
      case $arg in
        --auto|--tmux|--rex|-i|--interactive|--list|-h|--help) ;;
        *)
          if [ ! -f "$tools_dir/$arg/$arg" ]; then
            all_known=0
            break
          fi
          ;;
      esac
    done
    if [ "$all_known" -eq 0 ]; then
      set --
    fi
  fi

  while [ $# -gt 0 ]; do
    case $1 in
      --auto) mode="auto"; mode_explicit=1; shift ;;
      --tmux) mode="tmux"; mode_explicit=1; shift ;;
      --rex)  mode="rex";  mode_explicit=1; shift ;;
      -i|--interactive) interactive=1; shift ;;
      --list) list_only=1; shift ;;
      -h|--help)
        _setup_usage
        return 0
        ;;
      -*)
        echo "setup.sh: unknown option: $1" >&2
        _setup_usage >&2
        return 2
        ;;
      *)
        if [ ! -f "$tools_dir/$1/$1" ]; then
          echo "setup.sh: unknown tool: $1" >&2
          echo "Run 'setup.sh --list' to see available tools." >&2
          return 2
        fi
        requested="${requested}$1
"
        shift
        ;;
    esac
  done

  if [ "$list_only" -eq 1 ]; then
    _setup_list_tools "$repo_root"
    return 0
  fi

  local selected="$requested"
  if [ "$interactive" -eq 1 ]; then
    local pick_rc=0
    if [ -z "$selected" ]; then
      selected="$(_setup_pick_tools_interactive "$repo_root" "$available")" || pick_rc=$?
      if [ "$pick_rc" -eq 130 ]; then
        echo "No tools selected; nothing installed."
        return 0
      elif [ "$pick_rc" -ne 0 ]; then
        return "$pick_rc"
      fi
    fi
  elif [ -z "$selected" ]; then
    selected="$available"
  fi

  # Deduplicate selected tool names while preserving order.
  local deduped="" name
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    case "
$deduped" in
      *"
$name
"*) continue ;;
    esac
    deduped="${deduped}${name}
"
  done <<EOF
$selected
EOF
  selected="$deduped"

  # Check whether any selected tool uses a Rex/tmux multiplexer backend.
  local uses_mux=0
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    if [ -f "$tools_dir/$name/backends/tmux" ] || [ -d "$tools_dir/$name/rex" ]; then
      uses_mux=1
      break
    fi
  done <<EOF
$selected
EOF

  local rex_bin=""
  if [ "$interactive" -eq 1 ] && [ "$mode_explicit" -eq 0 ] && [ "$uses_mux" -eq 1 ]; then
    rex_bin="$(_setup_find_rex 2>/dev/null || true)"
    local backend_rc=0
    mode="$(_setup_pick_backend_interactive "$rex_bin")" || backend_rc=$?
    if [ "$backend_rc" -ne 0 ]; then
      return "$backend_rc"
    fi
  fi

  if [ "$mode" != "tmux" ] && [ -z "$rex_bin" ]; then
    rex_bin="$(_setup_find_rex 2>/dev/null || true)"
  fi

  if [ "$mode" = "rex" ] && [ -z "$rex_bin" ]; then
    echo "setup.sh: --rex requested, but rex was not found" >&2
    return 1
  fi

  mkdir -p "$HOME/.local/bin"

  local installed_rex_lua=0
  local tool_dir entry ext_file lua_file pi_extensions
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    tool_dir="$tools_dir/$name"
    entry="$tool_dir/$name"
    if [ "$mode" = "tmux" ] && [ -f "$tool_dir/backends/tmux" ]; then
      ln -sf "$tool_dir/backends/tmux" "$HOME/.local/bin/$name"
      echo "Symlink created for: $tool_dir/backends/tmux -> $HOME/.local/bin/$name"
    else
      ln -sf "$entry" "$HOME/.local/bin/$name"
      echo "Symlink created for: $entry"
    fi

    if [ -d "$tool_dir/pi-extension" ]; then
      pi_extensions="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}/extensions"
      while IFS= read -r ext_file; do
        [ -n "$ext_file" ] || continue
        mkdir -p "$pi_extensions"
        ln -sf "$ext_file" "$pi_extensions/$(basename "$ext_file")"
        echo "Pi extension installed: $pi_extensions/$(basename "$ext_file") (run /reload in existing instances)"
      done <<EOF
$(find "$tool_dir/pi-extension" -mindepth 1 -maxdepth 1 -type f | sort)
EOF
    fi

    if [ "$mode" != "tmux" ] && [ -n "$rex_bin" ] && [ -d "$tool_dir/rex" ]; then
      while IFS= read -r lua_file; do
        [ -n "$lua_file" ] || continue
        _setup_install_rex_lua "$lua_file"
        installed_rex_lua=1
      done <<EOF
$(find "$tool_dir/rex" -mindepth 1 -maxdepth 1 -type f -name '*.lua' | sort)
EOF
    fi
  done <<EOF
$selected
EOF

  echo "All selected tools have been symlinked to $HOME/.local/bin"

  if [ "$installed_rex_lua" -eq 1 ]; then
    echo "Rex config updated (run 'rex config check && rex config reload' to apply)"
  fi

  if [ "$uses_mux" -eq 1 ]; then
    if [ "$mode" = "tmux" ]; then
      echo "Configured selected multiplexer tools for tmux backend (Rex setup skipped)"
      if ! command -v tmux >/dev/null 2>&1; then
        echo "Warning: tmux was not found on PATH; install tmux to use wt and ts" >&2
      fi
    elif [ -n "$rex_bin" ]; then
      echo "Rex detected ($rex_bin); wt and ts use Rex when available and fall back to tmux"
    else
      echo "Rex not found; skipping Rex setup (wt and ts will fall back to tmux)"
      if ! command -v tmux >/dev/null 2>&1; then
        echo "Warning: neither rex nor tmux found on PATH; install tmux to use wt and ts" >&2
      fi
    fi
  fi
}

_setup_main "$_setup_repo_root" "$_setup_is_sourced" "$@"
_setup_status=$?
unset _setup_script_path _setup_repo_root _setup_is_sourced
unset -f _setup_usage _setup_all_tools _setup_tool_summary _setup_list_tools \
  _setup_find_rex _setup_install_rex_lua _setup_pick_tools_interactive \
  _setup_pick_backend_interactive _setup_main 2>/dev/null || true
if [ "$_setup_status" -ne 0 ]; then
  return "$_setup_status" 2>/dev/null || exit "$_setup_status"
fi
unset _setup_status
