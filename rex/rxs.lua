-- Rex project picker: pick a ~/workspace project, open or reuse its session via ts, then show it.
local function answer(value, why, detail)
  if value == nil and why ~= "cancelled" then error("rxs: " .. (detail or why or "prompt failed"), 0) end
  return value
end

rex.action{
  name = "rxs", title = "rxs: Open Project…", category = "Projects",
  args = {directory = "string?"},
  run = function(ctx, args)
    local status = assert(rex.call("server.status", {}))
    local endpoint
    for _, listener in ipairs(status.listeners or {}) do
      if listener.transport == "unix" then endpoint = listener.endpoint; break end
    end
    if not endpoint then error("rxs: requires a local Unix Rex server", 0) end
    local home = assert(os.getenv("HOME"))
    local env = {
      REX_SERVER = endpoint,
      PATH = (os.getenv("PATH") or "/usr/bin:/bin") .. ":" .. home .. "/.local/bin:/opt/homebrew/bin:/usr/local/bin",
    }
    if ctx and ctx.block_id then env.REX_BLOCK = ctx.block_id end
    local function ts(...)
      local result, failure = rex.exec({home .. "/.local/bin/ts", ...}, {env = env})
      if not result then error(failure, 0) end
      if not result.ok then error(result.stderr, 0) end
      return rex.json.decode(result.stdout)
    end

    local path = args.directory
    if not path then
      local items = {}
      for _, dir in ipairs(ts("--picker-list")) do
        items[#items + 1] = {id = dir, title = dir:match("[^/]+$") or dir, icon = "folder"}
      end
      path = answer(rex.ui.pick{title = "Open Project", placeholder = "Filter ~/workspace", items = items})
      if not path then return end -- Esc: don't touch state or focus.
    end
    local target = ts("--picker-open", path)
    rex.client.queue("session.select", target)
    return target
  end,
}
rex.bind("ctrl+j>p", "rxs")
