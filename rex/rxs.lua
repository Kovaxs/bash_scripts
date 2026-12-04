-- Rex for Mac: pick a project, open or reuse its session, then show it.
local function exec(argv, opts)
  local r, err = rex.exec(argv, opts)
  if not r then error(err, 0) end
  if not r.ok then error("rxs: " .. argv[1] .. ": " .. r.stderr, 0) end
  return r.stdout
end

local function api(method, args)
  local result, err = rex.call(method, args)
  if not result then error(err, 0) end
  return result
end

local function pick(root)
  local items = {}
  local dirs = exec({"/usr/bin/find", "-H", root, "-mindepth", "1", "-maxdepth", "1", "-type", "d", "-print0"})
  for path in dirs:gmatch("([^%z]+)%z") do
    items[#items + 1] = {id = path, title = path:match("[^/]+$"), icon = "folder"}
  end
  if #items == 0 then error("rxs: no project folders in " .. root, 0) end
  table.sort(items, function(a, b) return a.title < b.title end)
  local path, why, detail = rex.ui.pick{title = "Open Project", placeholder = "Filter ~/workspace", items = items}
  if not path and why ~= "cancelled" then error("rxs: " .. (detail or why), 0) end
  return path
end

local function open_project(path, home)
  -- Resolve symlinks and fail on an inaccessible/disappeared directory before
  -- creating a terminal (Rex otherwise falls back to the home directory).
  local root = exec({"/bin/pwd", "-P"}, {cwd = path}):gsub("\n$", "")
  local key = assert(exec({"/usr/bin/shasum", "-a", "256"}, {stdin = root}):match("^([a-f0-9]+)"))
  local state = (os.getenv("XDG_STATE_HOME") or home .. "/.local/state") .. "/rxs"
  exec({"/bin/mkdir", "-p", "-m", "700", state})
  local file = state .. "/" .. key
  local f = assert(io.open(file, "a+"))
  assert(f:seek("set", 0))
  local previous = f:read("*l")
  assert(f:close())
  if previous then
    for _, session in ipairs(api("session.list", {}).sessions or {}) do
      if session.session_id == previous then return previous end
    end
  end

  local created = api("session.create", {
    label = root:match("[^/]+$") or root,
    -- An immediate retry of the same create shouldn't spawn a second shell.
    idempotency_key = key .. (previous or ""),
    initial_windows = {{layout = rex.layout.block{
      flavor = "com.superlogical.terminal.shell", options = {cwd = root},
    }}},
  })
  local id = assert(created.session_id)
  local tmp = file .. ".tmp"
  f = assert(io.open(tmp, "w"))
  assert(f:write(id, "\n"))
  assert(f:close())
  assert(os.rename(tmp, file))
  return id
end

rex.action{
  name = "rxs", title = "rxs: Open Project…", category = "Projects",
  args = {directory = "string?"},
  run = function(_, args)
    local home = assert(os.getenv("HOME"))
    local path = args.directory or pick(home .. "/workspace")
    if not path then return end -- Esc: don't touch state or focus.
    if path:sub(1, 1) ~= "/" then error("rxs: directory must be an absolute path", 0) end
    local id = open_project(path, home)
    rex.client.queue("session.select", {session_id = id})
    return {session_id = id}
  end,
}
rex.bind("ctrl+j>p", "rxs")
