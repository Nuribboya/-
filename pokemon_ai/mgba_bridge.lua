-- mGBA (0.10 이상) 용 브리지 스크립트.
-- mGBA 메뉴: Tools > Scripting... > File > Load script 로 이 파일을 불러오면
-- 127.0.0.1:8888 에서 TCP 서버가 열리고, Python 에이전트가 접속해 버튼 입력/메모리 읽기/스크린샷을 요청한다.
--
-- 프로토콜(한 줄 = 한 명령, 응답도 한 줄):
--   PING                         -> PONG
--   CODE                         -> OK <게임코드>          (파이어레드 영문판: AGB-BPRE)
--   READ <hex주소> <길이>         -> OK <hex데이터>
--   SHOT <파일경로>               -> OK                    (PNG 저장)
--   PRESS <키+키> <누름프레임> <대기프레임> -> OK   (예: PRESS A 6 20, PRESS UP+B 16 2)
--   WAIT <프레임>                 -> OK
--   SAVE <슬롯> / LOAD <슬롯>     -> OK
-- 에러 시 ERR <메시지>

local PORT = 8888

local KEY = { A = 0, B = 1, SELECT = 2, START = 3, RIGHT = 4, LEFT = 5, UP = 6, DOWN = 7, R = 8, L = 9 }

local server = nil
local clients = {}
local queue = {}      -- 프레임 단위로 처리할 작업들
local current = nil   -- 현재 처리 중인 작업
local heldMask = 0    -- 지금 누르고 있는 키 비트마스크

local function reply(sock, msg)
  sock:send(msg .. "\n")
end

local function toHex(s)
  return (s:gsub(".", function(c) return string.format("%02x", string.byte(c)) end))
end

local function parseKeys(spec)
  local mask = 0
  for name in string.gmatch(spec, "[^+]+") do
    local k = KEY[string.upper(name)]
    if k == nil then return nil, "unknown key " .. name end
    mask = mask | (1 << k)
  end
  return mask
end

local function handle(sock, line)
  local cmd, rest = line:match("^(%S+)%s*(.-)%s*$")
  if not cmd then return end
  cmd = string.upper(cmd)

  if cmd == "PING" then
    reply(sock, "PONG")
    return
  end
  if not emu then
    reply(sock, "ERR no game loaded")
    return
  end

  if cmd == "CODE" then
    reply(sock, "OK " .. emu:getGameCode())
  elseif cmd == "READ" then
    local addr, len = rest:match("^(%x+)%s+(%d+)$")
    if not addr then return reply(sock, "ERR usage: READ <hexaddr> <len>") end
    reply(sock, "OK " .. toHex(emu:readRange(tonumber(addr, 16), tonumber(len))))
  elseif cmd == "SHOT" then
    if rest == "" then return reply(sock, "ERR usage: SHOT <path>") end
    emu:screenshot(rest)
    reply(sock, "OK")
  elseif cmd == "PRESS" then
    local spec, hold, wait = rest:match("^(%S+)%s+(%d+)%s+(%d+)$")
    if not spec then return reply(sock, "ERR usage: PRESS <KEY+KEY> <hold> <wait>") end
    local mask, err = parseKeys(spec)
    if not mask then return reply(sock, "ERR " .. err) end
    table.insert(queue, { sock = sock, mask = mask, hold = tonumber(hold), wait = tonumber(wait) })
  elseif cmd == "WAIT" then
    local n = tonumber(rest)
    if not n then return reply(sock, "ERR usage: WAIT <frames>") end
    table.insert(queue, { sock = sock, mask = 0, hold = 0, wait = n })
  elseif cmd == "SAVE" then
    emu:saveStateSlot(tonumber(rest) or 1)
    reply(sock, "OK")
  elseif cmd == "LOAD" then
    emu:loadStateSlot(tonumber(rest) or 1)
    reply(sock, "OK")
  else
    reply(sock, "ERR unknown command " .. cmd)
  end
end

local function onReceived(sock)
  local data, err = sock:receive(4096)
  if not data then
    if err ~= socket.ERRORS.AGAIN then
      console:log("[bridge] client disconnected: " .. tostring(err))
      clients[sock] = nil
      sock:close()
    end
    return
  end
  clients[sock] = (clients[sock] or "") .. data
  while true do
    local buf = clients[sock]
    local nl = buf:find("\n", 1, true)
    if not nl then break end
    local line = buf:sub(1, nl - 1):gsub("\r$", "")
    clients[sock] = buf:sub(nl + 1)
    local ok, e = pcall(handle, sock, line)
    if not ok then reply(sock, "ERR " .. tostring(e)) end
  end
end

local function onAccept()
  local sock, err = server:accept()
  if not sock then
    console:error("[bridge] accept failed: " .. tostring(err))
    return
  end
  clients[sock] = ""
  sock:add("received", onReceived)
  sock:add("error", function() clients[sock] = nil; sock:close() end)
  console:log("[bridge] client connected")
end

-- 게임이 키 입력을 읽을 때마다 누르고 있는 키를 주입한다.
callbacks:add("keysRead", function()
  if heldMask ~= 0 then emu:addKeys(heldMask) end
end)

callbacks:add("frame", function()
  if not current then
    current = table.remove(queue, 1)
    if not current then return end
    -- 다음 프레임부터 hold 프레임 동안 키가 눌린 상태가 되도록 지금 누른다
    if current.hold > 0 and current.mask ~= 0 then
      heldMask = current.mask
      emu:addKeys(heldMask)
      return
    end
    current.hold = 0
  end
  if current.hold > 0 then
    current.hold = current.hold - 1
    if current.hold == 0 then
      emu:clearKeys(heldMask)
      heldMask = 0
    end
    return
  end
  if current.wait > 0 then
    current.wait = current.wait - 1
    return
  end
  if clients[current.sock] then reply(current.sock, "OK") end
  current = nil
end)

server = socket.bind(nil, PORT)
if not server then
  console:error("[bridge] port " .. PORT .. " bind failed")
else
  server:add("received", onAccept)
  local ok, err = server:listen()
  if ok then
    console:log("[bridge] listening on 127.0.0.1:" .. PORT)
  else
    console:error("[bridge] listen failed: " .. tostring(err))
  end
end
