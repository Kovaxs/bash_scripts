-- Worktrees for the focused terminal. Git and Rex target decisions live in wt-rex.
local function answer(value, why, detail)
  if value == nil and why ~= "cancelled" then error("wt: " .. (detail or why or "prompt failed"), 0) end
  return value
end

rex.action{
  name = "wt", title = "wt: Worktrees…", category = "Projects",
  run = function(ctx)
    if not ctx.block_id then error("wt: focus a terminal in a Git checkout first", 0) end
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
    local home = assert(os.getenv("HOME"))
    local env = {REX_SERVER = endpoint, REX_BLOCK = ctx.block_id,
      PATH = (os.getenv("PATH") or "/usr/bin:/bin") .. ":" .. home .. "/.local/bin:/opt/homebrew/bin:/usr/local/bin"}
    local function wt(...)
      local result, failure = rex.exec({home .. "/.local/bin/wt-rex", ...}, {cwd = cwd, env = env})
      if not result then error(failure, 0) end
      if not result.ok then error(result.stderr, 0) end
      return rex.json.decode(result.stdout)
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
