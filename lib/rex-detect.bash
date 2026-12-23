# Shared Rex detection helpers for bin/wt and bin/ts.

find_rex() {
    local exe
    if exe=$(command -v rex 2>/dev/null); then
        printf '%s\n' "$exe"
        return 0
    fi
    if [[ -n ${REX_BIN_DIR:-} && -x "$REX_BIN_DIR/rex" ]]; then
        printf '%s\n' "$REX_BIN_DIR/rex"
        return 0
    fi
    if [[ $(uname -s) == Darwin ]]; then
        local candidate
        for candidate in \
            "$HOME/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex" \
            "/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex"
        do
            if [[ -x $candidate ]]; then
                printf '%s\n' "$candidate"
                return 0
            fi
        done
    fi
    return 1
}

rex_server_available() {
    local rex_bin
    rex_bin=$(find_rex) || return 1
    local -a cmd=("$rex_bin" --autostart=false)
    if [[ -n ${REX_SERVER:-} ]]; then
        [[ $REX_SERVER == unix://* ]] || return 1
        cmd+=(-S "$REX_SERVER")
    fi
    local out re
    out=$("${cmd[@]}" whoami --json 2>/dev/null) || return 1
    re='"endpoint"[[:space:]]*:[[:space:]]*"unix://'
    [[ $out =~ $re ]]
}
