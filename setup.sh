#!/bin/sh
#
# Install tools/<name>/<name> commands into $HOME/.local/bin, companion Pi
# extensions, and Rex Lua actions when Rex is available. On Linux or other
# machines without Rex, setup skips Rex config and tools with a tmux backend
# automatically fall back to tmux.
# POSIX sh compatible: safe to run as ./setup.sh or sh setup.sh, or to source
# from bash or zsh.

# Resolve the folder this script lives in at top level. Guard shell-specific
# expansions with eval so strict POSIX sh (e.g. dash) never parses them.
_setup_script_path="$0"
_setup_is_sourced=0
if [ -n "${ZSH_VERSION:-}" ]; then
  eval '_setup_script_path="${(%):-%x}"'
  case "${ZSH_EVAL_CONTEXT:-}" in *:file*) _setup_is_sourced=1 ;; esac
elif [ -n "${BASH_VERSION:-}" ]; then
  eval '_setup_script_path="${BASH_SOURCE[0]:-$0}"'
  eval 'if [ -n "${BASH_SOURCE:-}" ] && [ "${BASH_SOURCE[0]}" != "$0" ]; then _setup_is_sourced=1; fi'
fi
_setup_repo_root="$(cd "$(dirname "$_setup_script_path")" && pwd)"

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
  _setup_at_tools_dir="$1/tools"
  [ -d "$_setup_at_tools_dir" ] || return 0
  find "$_setup_at_tools_dir" -mindepth 1 -maxdepth 1 -type d | sort | while IFS= read -r _setup_at_dir; do
    _setup_at_name="$(basename "$_setup_at_dir")"
    if [ -f "$_setup_at_dir/$_setup_at_name" ]; then
      printf '%s\n' "$_setup_at_name"
    fi
  done
}

_setup_tool_summary() {
  _setup_ts_line="$(grep -m 1 '^# summary:[[:space:]]*' "$1" 2>/dev/null || true)"
  if [ -n "$_setup_ts_line" ]; then
    printf '%s\n' "${_setup_ts_line#*: }"
  else
    printf '%s\n' "CLI tool"
  fi
}

_setup_list_tools() {
  while IFS= read -r _setup_lt_name; do
    [ -n "$_setup_lt_name" ] || continue
    _setup_lt_summary="$(_setup_tool_summary "$1/tools/$_setup_lt_name/$_setup_lt_name")"
    printf '%-8s %s\n' "$_setup_lt_name" "$_setup_lt_summary"
  done <<EOF
$(_setup_all_tools "$1")
EOF
}

_setup_find_rex() {
  if command -v rex >/dev/null 2>&1; then
    command -v rex
    return 0
  fi
  if [ "$(uname -s)" = "Darwin" ]; then
    for _setup_fr_candidate in \
      "$HOME/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex" \
      "/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"
    do
      if [ -x "$_setup_fr_candidate" ]; then
        printf '%s\n' "$_setup_fr_candidate"
        return 0
      fi
    done
  fi
  return 1
}

_setup_install_rex_lua() {
  _setup_lua_src="$1"

  if [ -n "${REX_CONFIG:-}" ]; then
    _setup_init_lua="$REX_CONFIG"
    _setup_rex_dir="$(dirname "$_setup_init_lua")"
  else
    _setup_rex_dir="${XDG_CONFIG_HOME:-$HOME/.config}/rex"
    _setup_init_lua="$_setup_rex_dir/init.lua"
  fi

  _setup_lua_module="$(basename "$_setup_lua_src" .lua)"
  mkdir -p "$_setup_rex_dir"
  cp "$_setup_lua_src" "$_setup_rex_dir/$_setup_lua_module.lua"
  printf 'Rex action installed: %s\n' "$_setup_rex_dir/$_setup_lua_module.lua"

  if [ ! -f "$_setup_init_lua" ] || ! grep -Eq "^[[:space:]]*(require[[:space:]]*(\([[:space:]]*)?|pcall[[:space:]]*\([[:space:]]*require[[:space:]]*,[[:space:]]*)[\"']${_setup_lua_module}[\"']" "$_setup_init_lua"; then
    if [ -s "$_setup_init_lua" ] && [ -n "$(tail -c 1 "$_setup_init_lua")" ]; then
      printf '\n' >> "$_setup_init_lua"
    fi
    printf 'require("%s")\n' "$_setup_lua_module" >> "$_setup_init_lua"
    printf 'Added require("%s") to %s\n' "$_setup_lua_module" "$_setup_init_lua"
  fi
}

_setup_pick_tools_interactive() {
  _setup_pt_repo_root="$1"
  _setup_pt_available="$2"
  _setup_pt_chosen=""

  if [ -t 0 ] && command -v fzf >/dev/null 2>&1; then
    _setup_pt_menu=""
    while IFS= read -r _setup_pt_name; do
      [ -n "$_setup_pt_name" ] || continue
      _setup_pt_summary="$(_setup_tool_summary "$_setup_pt_repo_root/tools/$_setup_pt_name/$_setup_pt_name")"
      _setup_pt_menu="${_setup_pt_menu}${_setup_pt_name}	${_setup_pt_summary}
"
    done <<EOF
$_setup_pt_available
EOF
    _setup_pt_rc=0
    _setup_pt_picked="$(printf '%s' "$_setup_pt_menu" | fzf --multi --height=40% --layout=reverse --border \
      --delimiter='	' --prompt='Install tools > ' \
      --header='Tab: toggle | Ctrl-A: select all | Enter: confirm | Esc: cancel' \
      --bind='ctrl-a:select-all')" || _setup_pt_rc=$?
    if [ "$_setup_pt_rc" -ne 0 ] || [ -z "$_setup_pt_picked" ]; then
      return 130
    fi
    while IFS= read -r _setup_pt_line; do
      [ -n "$_setup_pt_line" ] || continue
      _setup_pt_name="${_setup_pt_line%%	*}"
      _setup_pt_chosen="${_setup_pt_chosen}${_setup_pt_name}
"
    done <<EOF
$_setup_pt_picked
EOF
    printf '%s' "$_setup_pt_chosen"
    return 0
  fi

  # Plain prompt fallback when fzf is unavailable or stdin is not a TTY.
  # Read tool names from fd 3 so user answers still come from stdin (fd 0).
  while IFS= read -r _setup_pt_name <&3; do
    [ -n "$_setup_pt_name" ] || continue
    _setup_pt_summary="$(_setup_tool_summary "$_setup_pt_repo_root/tools/$_setup_pt_name/$_setup_pt_name")"
    printf 'Install %s (%s)? [Y/n] ' "$_setup_pt_name" "$_setup_pt_summary" >&2
    if ! IFS= read -r _setup_pt_answer; then
      break
    fi
    case "$_setup_pt_answer" in
      ""|[yY]|[yY][eE][sS])
        _setup_pt_chosen="${_setup_pt_chosen}${_setup_pt_name}
"
        ;;
      [nN]|[nN][oO])
        ;;
      *)
        printf 'setup.sh: expected y or n (got: %s)\n' "$_setup_pt_answer" >&2
        return 2
        ;;
    esac
  done 3<<EOF
$_setup_pt_available
EOF

  if [ -z "$_setup_pt_chosen" ]; then
    return 130
  fi
  printf '%s' "$_setup_pt_chosen"
  return 0
}

_setup_pick_backend_interactive() {
  if [ -n "$1" ]; then
    _setup_pb_note="Rex detected"
  else
    _setup_pb_note="tmux fallback"
  fi
  printf 'Backend for Rex/tmux tools [1: auto (%s), 2: tmux, 3: rex] (default: 1): ' "$_setup_pb_note" >&2
  if ! IFS= read -r _setup_pb_answer; then
    printf 'auto\n'
    return 0
  fi
  case "$_setup_pb_answer" in
    ""|1|auto) printf 'auto\n' ;;
    2|tmux)    printf 'tmux\n' ;;
    3|rex)     printf 'rex\n' ;;
    *)
      printf 'setup.sh: invalid backend selection: %s\n' "$_setup_pb_answer" >&2
      return 2
      ;;
  esac
}

_setup_main() {
  _setup_m_repo_root="$1"
  _setup_m_is_sourced="$2"
  shift 2

  _setup_tools_dir="$_setup_m_repo_root/tools"
  if [ ! -d "$_setup_tools_dir" ]; then
    printf 'Tools directory not found: %s\n' "$_setup_tools_dir" >&2
    return 1
  fi

  _setup_available="$(_setup_all_tools "$_setup_m_repo_root")"

  _setup_mode="auto"
  _setup_mode_explicit=0
  _setup_interactive=0
  _setup_list_only=0
  _setup_requested=""

  if [ "$_setup_m_is_sourced" -eq 1 ]; then
    # Sourcing without arguments inherits the caller's positional parameters in
    # bash and zsh; only treat arguments as options/tools if all are recognized.
    _setup_all_known=1
    for _setup_arg in "$@"; do
      case "$_setup_arg" in
        --auto|--tmux|--rex|-i|--interactive|--list|-h|--help) ;;
        *)
          if [ ! -f "$_setup_tools_dir/$_setup_arg/$_setup_arg" ]; then
            _setup_all_known=0
            break
          fi
          ;;
      esac
    done
    if [ "$_setup_all_known" -eq 0 ]; then
      set --
    fi
  fi

  while [ $# -gt 0 ]; do
    case "$1" in
      --auto) _setup_mode="auto"; _setup_mode_explicit=1; shift ;;
      --tmux) _setup_mode="tmux"; _setup_mode_explicit=1; shift ;;
      --rex)  _setup_mode="rex";  _setup_mode_explicit=1; shift ;;
      -i|--interactive) _setup_interactive=1; shift ;;
      --list) _setup_list_only=1; shift ;;
      -h|--help)
        _setup_usage
        return 0
        ;;
      -*)
        printf 'setup.sh: unknown option: %s\n' "$1" >&2
        _setup_usage >&2
        return 2
        ;;
      *)
        if [ ! -f "$_setup_tools_dir/$1/$1" ]; then
          printf 'setup.sh: unknown tool: %s\n' "$1" >&2
          printf "Run 'setup.sh --list' to see available tools.\n" >&2
          return 2
        fi
        _setup_requested="${_setup_requested}$1
"
        shift
        ;;
    esac
  done

  if [ "$_setup_list_only" -eq 1 ]; then
    _setup_list_tools "$_setup_m_repo_root"
    return 0
  fi

  _setup_selected="$_setup_requested"
  if [ "$_setup_interactive" -eq 1 ]; then
    _setup_pick_rc=0
    if [ -z "$_setup_selected" ]; then
      _setup_selected="$(_setup_pick_tools_interactive "$_setup_m_repo_root" "$_setup_available")" || _setup_pick_rc=$?
      if [ "$_setup_pick_rc" -eq 130 ]; then
        printf 'No tools selected; nothing installed.\n'
        return 0
      elif [ "$_setup_pick_rc" -ne 0 ]; then
        return "$_setup_pick_rc"
      fi
    fi
  elif [ -z "$_setup_selected" ]; then
    _setup_selected="$_setup_available"
  fi

  # Deduplicate selected tool names while preserving order.
  _setup_deduped=""
  while IFS= read -r _setup_name; do
    [ -n "$_setup_name" ] || continue
    case "
$_setup_deduped" in
      *"
$_setup_name
"*) continue ;;
    esac
    _setup_deduped="${_setup_deduped}${_setup_name}
"
  done <<EOF
$_setup_selected
EOF
  _setup_selected="$_setup_deduped"

  # Check whether any selected tool uses a Rex/tmux multiplexer backend.
  _setup_uses_mux=0
  while IFS= read -r _setup_name; do
    [ -n "$_setup_name" ] || continue
    if [ -f "$_setup_tools_dir/$_setup_name/backends/tmux" ] || [ -d "$_setup_tools_dir/$_setup_name/rex" ]; then
      _setup_uses_mux=1
      break
    fi
  done <<EOF
$_setup_selected
EOF

  _setup_rex_bin=""
  if [ "$_setup_interactive" -eq 1 ] && [ "$_setup_mode_explicit" -eq 0 ] && [ "$_setup_uses_mux" -eq 1 ]; then
    _setup_rex_bin="$(_setup_find_rex 2>/dev/null || true)"
    _setup_backend_rc=0
    _setup_mode="$(_setup_pick_backend_interactive "$_setup_rex_bin")" || _setup_backend_rc=$?
    if [ "$_setup_backend_rc" -ne 0 ]; then
      return "$_setup_backend_rc"
    fi
  fi

  if [ "$_setup_mode" != "tmux" ] && [ -z "$_setup_rex_bin" ]; then
    _setup_rex_bin="$(_setup_find_rex 2>/dev/null || true)"
  fi

  if [ "$_setup_mode" = "rex" ] && [ -z "$_setup_rex_bin" ]; then
    printf 'setup.sh: --rex requested, but rex was not found\n' >&2
    return 1
  fi

  mkdir -p "$HOME/.local/bin"

  _setup_installed_rex_lua=0
  while IFS= read -r _setup_name; do
    [ -n "$_setup_name" ] || continue
    _setup_tool_dir="$_setup_tools_dir/$_setup_name"
    _setup_entry="$_setup_tool_dir/$_setup_name"
    if [ "$_setup_mode" = "tmux" ] && [ -f "$_setup_tool_dir/backends/tmux" ]; then
      ln -sf "$_setup_tool_dir/backends/tmux" "$HOME/.local/bin/$_setup_name"
      printf 'Symlink created for: %s -> %s\n' "$_setup_tool_dir/backends/tmux" "$HOME/.local/bin/$_setup_name"
    else
      ln -sf "$_setup_entry" "$HOME/.local/bin/$_setup_name"
      printf 'Symlink created for: %s\n' "$_setup_entry"
    fi

    if [ -d "$_setup_tool_dir/pi-extension" ]; then
      _setup_pi_extensions="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}/extensions"
      while IFS= read -r _setup_ext_file; do
        [ -n "$_setup_ext_file" ] || continue
        mkdir -p "$_setup_pi_extensions"
        ln -sf "$_setup_ext_file" "$_setup_pi_extensions/$(basename "$_setup_ext_file")"
        printf 'Pi extension installed: %s (run /reload in existing instances)\n' "$_setup_pi_extensions/$(basename "$_setup_ext_file")"
      done <<EOF
$(find "$_setup_tool_dir/pi-extension" -mindepth 1 -maxdepth 1 -type f | sort)
EOF
    fi

    if [ "$_setup_mode" != "tmux" ] && [ -n "$_setup_rex_bin" ] && [ -d "$_setup_tool_dir/rex" ]; then
      while IFS= read -r _setup_lua_file; do
        [ -n "$_setup_lua_file" ] || continue
        _setup_install_rex_lua "$_setup_lua_file"
        _setup_installed_rex_lua=1
      done <<EOF
$(find "$_setup_tool_dir/rex" -mindepth 1 -maxdepth 1 -type f -name '*.lua' | sort)
EOF
    fi
  done <<EOF
$_setup_selected
EOF

  printf 'All selected tools have been symlinked to %s\n' "$HOME/.local/bin"

  if [ "$_setup_installed_rex_lua" -eq 1 ]; then
    printf "Rex config updated (run 'rex config check && rex config reload' to apply)\n"
  fi

  if [ "$_setup_uses_mux" -eq 1 ]; then
    if [ "$_setup_mode" = "tmux" ]; then
      printf 'Configured selected multiplexer tools for tmux backend (Rex setup skipped)\n'
      if ! command -v tmux >/dev/null 2>&1; then
        printf 'Warning: tmux was not found on PATH; install tmux to use wt and ts\n' >&2
      fi
    elif [ -n "$_setup_rex_bin" ]; then
      printf 'Rex detected (%s); wt and ts use Rex when available and fall back to tmux\n' "$_setup_rex_bin"
    else
      printf 'Rex not found; skipping Rex setup (wt and ts will fall back to tmux)\n'
      if ! command -v tmux >/dev/null 2>&1; then
        printf 'Warning: neither rex nor tmux found on PATH; install tmux to use wt and ts\n' >&2
      fi
    fi
  fi
}

_setup_main "$_setup_repo_root" "$_setup_is_sourced" "$@"
_setup_status=$?
unset \
  _setup_script_path _setup_repo_root _setup_is_sourced \
  _setup_m_repo_root _setup_m_is_sourced _setup_tools_dir _setup_available \
  _setup_mode _setup_mode_explicit _setup_interactive _setup_list_only \
  _setup_requested _setup_all_known _setup_arg _setup_selected \
  _setup_pick_rc _setup_deduped _setup_name _setup_uses_mux _setup_rex_bin \
  _setup_backend_rc _setup_installed_rex_lua _setup_tool_dir _setup_entry \
  _setup_pi_extensions _setup_ext_file _setup_lua_file \
  _setup_lt_name _setup_lt_summary \
  _setup_lua_src _setup_rex_dir _setup_init_lua _setup_lua_module
unset -f _setup_usage _setup_all_tools _setup_tool_summary _setup_list_tools \
  _setup_find_rex _setup_install_rex_lua _setup_pick_tools_interactive \
  _setup_pick_backend_interactive _setup_main 2>/dev/null || true
if [ "$_setup_status" -ne 0 ]; then
  return "$_setup_status" 2>/dev/null || exit "$_setup_status"
fi
unset _setup_status
