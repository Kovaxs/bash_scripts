-- Worktrees for the focused terminal. All Git and Rex target decisions live in wt.
local function answer(value, why, detail)
  if value == nil and why ~= "cancelled" then error("wt: " .. (detail or why or "prompt failed"), 0) end
  return value
end

local function trim(s)
  return (s or ""):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")
end

local function decode_json(text)
  local value, err = rex.json.decode(text)
  if value == nil then error("wt: " .. (err or "invalid JSON from wt"), 0) end
  return value
end

local SESSION_SH = 'PATH="${PATH:-/usr/bin:/bin}:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin${REX_BIN_DIR:+:$REX_BIN_DIR}"; export PATH; exec "$HOME/.local/bin/wt" "$@"'

rex.action{
  name = "wt", title = "wt: Worktrees…", category = "Projects",
  run = function(ctx)
    if not (ctx and ctx.block_id) then error("wt: focus a terminal in a Git checkout first", 0) end
    local proc, err = rex.block.call("com.superlogical.terminal", "process", {block_id = ctx.block_id})
    if not proc then error(err, 0) end
    local cwd = (proc.foreground or {}).cwd or (proc.child or {}).cwd
    if not cwd then error("wt: can't determine the focused terminal's directory", 0) end
    local status = assert(rex.call("server.status", {}))
    local endpoint
    for _, listener in ipairs(status.listeners or {}) do
      if listener.transport == "unix" then endpoint = listener.endpoint; break end
    end
    if not endpoint then error("wt: requires a local Unix Rex server", 0) end
    local remote = ctx.server ~= nil
    local has_exec_session = type(rex.exec.session) == "function"
    if remote and not has_exec_session then
      error("wt: remote sessions require Rex 1.0.2+ (rex.exec.session)", 0)
    end
    local use_session = has_exec_session
    local env = {REX_SERVER = endpoint, REX_BLOCK = ctx.block_id}
    local function wt(...)
      if use_session then
        local result, failure = rex.exec.session(
          {"/bin/sh", "-c", SESSION_SH, "sh", ...},
          {cwd = cwd, env = env, timeout = 20}
        )
        if not result then error(failure, 0) end
        if not result.ok then
          local msg = trim(result.output)
          if msg == "" then
            msg = result.timed_out and "wt: wt timed out" or ("wt: wt exited " .. tostring(result.code))
          end
          error(msg, 0)
        end
        if result.truncated then error("wt: wt output was truncated", 0) end
        return decode_json(result.output)
      end
      local home = assert(os.getenv("HOME"))
      local local_env = {
        REX_SERVER = endpoint,
        REX_BLOCK = ctx.block_id,
        PATH = (os.getenv("PATH") or "/usr/bin:/bin") .. ":" .. home .. "/.local/bin:/opt/homebrew/bin:/usr/local/bin",
      }
      local result, failure = rex.exec({home .. "/.local/bin/wt", ...}, {cwd = cwd, env = local_env})
      if not result then error(failure, 0) end
      if not result.ok then
        local msg = trim(result.stderr)
        if msg == "" then
          msg = result.timed_out and "wt: wt timed out" or ("wt: wt exited " .. tostring(result.code))
        end
        error(msg, 0)
      end
      return decode_json(result.stdout)
    end
    local items = {{id = "new", title = "New worktree…"}}
    for _, path in ipairs(wt("--picker-list")) do
      items[#items + 1] = {id = path, title = path:match("[^/]+$") or path, subtitle = path}
    end
    local selected = answer(rex.ui.pick{title = "Worktrees", placeholder = "Filter checkouts", items = items})
    if not selected then return end
    local name
    if selected == "new" then
      name = answer(rex.ui.input{title = "New worktree", placeholder = "Branch / workspace name"})
      if not name then return end
      if not name:match("^[a-zA-Z0-9][a-zA-Z0-9_.:/-]*$") then error("wt: invalid workspace name", 0) end
    end
    local choice = answer(rex.ui.pick{title = "Open worktree as", items = {
      {id = "tab", title = "Tab · shell"}, {id = "tab-pi", title = "Tab · nvim + Pi"},
      {id = "session", title = "Session · shell"}, {id = "session-pi", title = "Session · nvim + Pi"},
    }})
    if not choice then return end
    local mode = choice:match("^tab") and "--window" or "--session"
    local args = {"--picker-open", name and "" or selected, mode, name or "--reattach"}
    if choice:match("pi$") then args[#args + 1] = "--pi" end
    local target = wt(unpack(args))
    rex.client.queue("session.select", target)
    return target
  end,
}
rex.bind("ctrl+j>t", "wt")
