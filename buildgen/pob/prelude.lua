arg = {}
local POB = POB_ROOT
package.path = POB .. "/runtime/lua/?.lua;" .. POB .. "/runtime/lua/?/init.lua;" .. package.path
package.preload["lua-utf8"] = function()
  return { reverse = string.reverse, match = string.match, gsub = string.gsub, sub = string.sub,
           find = string.find, len = string.len, char = string.char, byte = string.byte,
           next = function(s, i) i = i or 0; if i >= #s then return nil end; return i + 1, s:byte(i + 1) end }
end
local function fixsrc(src)
  if src:sub(1, 3) == "\239\187\191" then src = src:sub(4) end
  if src:sub(1, 1) == "#" then src = src:gsub("^[^\n]*", "", 1) end
  return src
end
local _loadfile = loadfile
function loadfile(path, ...)
  local f = io.open(path, "rb")
  if not f then return _loadfile(path, ...) end
  local src = f:read("*a"); f:close()
  return loadstring(fixsrc(src), "@" .. path)
end
function dofile(path)
  local fn, err = loadfile(path)
  if not fn then error(err, 2) end
  return fn()
end
table.insert(package.loaders, 2, function(name)
  for pat in package.path:gmatch("[^;]+") do
    local cand = pat:gsub("%?", (name:gsub("%.", "/")))
    local f = io.open(cand, "rb")
    if f then f:close(); return loadfile(cand) end
  end
  return nil
end)
io.read = function() return "" end
