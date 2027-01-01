-- Helpers for scripts:  local mfi = require "mfi"
local M, P = {}, "/proc/power/"
local function read(f) local h = io.open(P .. f); if not h then return nil end local v = h:read("*l"); h:close(); return v end
local function id(i) i = tonumber(i); assert(i and i >= 1 and i <= 3 and i % 1 == 0, "outlet must be 1, 2 or 3"); return ("%d"):format(i) end
local function quote(s) return "'" .. tostring(s):gsub("'", "'\\''") .. "'" end

function M.set(i, on) local h = assert(io.open(P .. "output" .. id(i), "w")); h:write(on and "1" or "0"); h:close() end
function M.on(i) M.set(i, true) end
function M.off(i) M.set(i, false) end
function M.is_on(i) return read("relay" .. id(i)) == "1" end
function M.power(i) return tonumber(read("active_pwr" .. id(i))) end      -- W
function M.voltage(i) return tonumber(read("v_rms" .. id(i))) end          -- V
function M.current(i) return tonumber(read("i_rms" .. id(i))) end          -- A
function M.sleep(s) io.stdout:flush(); os.execute("sleep " .. math.max(1, math.floor(s))) end
function M.log(...) print(os.date("%H:%M:%S"), ...); io.stdout:flush() end
-- GET, or POST when a body is given; returns the answer or nil
function M.http(url, body)
	local h = io.popen("uclient-fetch -q -T 10 -O - " .. (body and "--post-data=" .. quote(body) .. " " or "") .. quote(url) .. " 2>/dev/null")
	local r = h:read("*a"); h:close()
	return r ~= "" and r or nil
end
return M