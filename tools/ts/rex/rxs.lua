-- Rex project picker: pick a ~/workspace project, open or reuse its session via ts, then show it.
local function answer(value, why, detail)
  if value == nil and why ~= "cancelled" then error("rxs: " .. (detail or why or "prompt failed"), 0) end
  return value
end

local function trim(s)
  return (s or ""):gsub("\r", ""):gsub("^%s+", ""):gsub("%s+$", "")
end

local function decode_json(text)
  local value, err = rex.json.decode(text)
  if value == nil then error("rxs: " .. (err or "invalid JSON from ts"), 0) end
  return value
end

local SESSION_SH = 'PATH="${PATH:-/usr/bin:/bin}:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin${REX_BIN_DIR:+:$REX_BIN_DIR}"; export PATH; exec "$HOME/.local/bin/ts" "$@"'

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
    local remote = ctx and ctx.server ~= nil
    local has_exec_session = type(rex.exec.session) == "function"
    if remote and not has_exec_session then
      error("rxs: remote sessions require Rex 1.0.2+ (rex.exec.session)", 0)
    end
    local use_session = has_exec_session and (remote or (ctx and ctx.session_id ~= nil))
    local env = {REX_SERVER = endpoint}
    if ctx and ctx.block_id then env.REX_BLOCK = ctx.block_id end
    local function ts(...)
      if use_session then
        local result, failure = rex.exec.session({"/bin/sh", "-c", SESSION_SH, "sh", ...}, {env = env, timeout = 20})
        if not result then error(failure, 0) end
        if not result.ok then
          local msg = trim(result.output)
          if msg == "" then
            msg = result.timed_out and "rxs: ts timed out" or ("rxs: ts exited " .. tostring(result.code))
          end
          error(msg, 0)
        end
        if result.truncated then error("rxs: ts output was truncated", 0) end
        return decode_json(result.output)
      end
      local home = assert(os.getenv("HOME"))
      local local_env = {
        REX_SERVER = endpoint,
        REX_BLOCK = env.REX_BLOCK,
        PATH = (os.getenv("PATH") or "/usr/bin:/bin") .. ":" .. home .. "/.local/bin:/opt/homebrew/bin:/usr/local/bin",
      }
      local result, failure = rex.exec({home .. "/.local/bin/ts", ...}, {env = local_env})
      if not result then error(failure, 0) end
      if not result.ok then
        local msg = trim(result.stderr)
        if msg == "" then
          msg = result.timed_out and "rxs: ts timed out" or ("rxs: ts exited " .. tostring(result.code))
        end
        error(msg, 0)
      end
      return decode_json(result.stdout)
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
