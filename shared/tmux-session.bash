# Shared tmux session helpers for ts and wt.
open_session() {
    local selected=$1
    local selected_name=$2
    shift 2

    local tmux_running
    tmux_running=$(pgrep tmux)

    if [[ -z $TMUX ]] && [[ -z $tmux_running ]]; then
        tmux new-session -s "$selected_name" -c "$selected" "$@"
        return $?
    fi

    if ! tmux has-session -t="$selected_name" 2> /dev/null; then
        tmux new-session -ds "$selected_name" -c "$selected" "$@"
    fi

    enter_session "$selected_name"
}

enter_session() {
    if [[ -n $TMUX ]]; then
        tmux switch-client -t "$1"
    else
        tmux attach-session -t "$1"
    fi
}
