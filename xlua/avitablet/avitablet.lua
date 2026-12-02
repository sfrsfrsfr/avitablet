--[[
AviTablet - xlua script

Holds the tablet's state, following generic_tablet.lua (generic_tablet/state):

    avitablet/state   array[4], writable
        [0]  visibility      1 = shown, 0 = hidden (ANIM_hide 0 0)
        [1]  rotation x      tilt about the horizontal centre axis, -35 .. +35
                             degrees, + = top edge away from the pilot
                             (screen faces up); mouse up/down on a handle
        [2]  rotation y      rotation in the screen plane, 0 .. 90 degrees
                             clockwise (seen by the pilot), 0 = landscape,
                             90 = portrait; dragged with the rotate spot
                             (ATTR_manip_drag_rotate) off the top right corner
        [3]  rotation z      turn about the vertical centre axis, -35 .. +35
                             degrees, + = screen faces right (seen by the
                             pilot); mouse left/right on a handle
        [1] and [3] are written by the two side handles (ATTR_manip_drag_xy).

Command: avitablet/toggle   toggles the visibility (state[0])

At flight start AviTab is powered off (avitab/panel_powered = 0).

Saved state: avitablet/state is saved to avitablet_state.txt in the aircraft
folder when the aircraft is unloaded, and restored when it is loaded. The
file has one line with [0] .. [3], e.g. "1 -12.50 90.00 8.00". Without the
file the tablet starts visible, with all angles 0.

Install: <aircraft>/plugins/xlua/scripts/avitablet/avitablet.lua
]]

--[[ DATAREFS ]]
simDR_Avitab_Power = find_dataref("avitab/panel_powered")
simDR_acf_path = find_dataref("sim/aircraft/view/acf_relative_path")

--[[ Command for the tablet's visibility ]]
function Avitablet_Toggle(phase, duration)
    if phase == 0 then -- Command begins
        if DR_Avitablet_State[0] == 0 then DR_Avitablet_State[0] = 1 else DR_Avitablet_State[0] = 0 end
    end
end
create_command("avitablet/toggle", "Toggles the AviTablet's visibility", Avitablet_Toggle)

--[[ CUSTOM DATAREFS ]]
function fake_callback() end -- Fake callback to make a custom dataref writable
DR_Avitablet_State = create_dataref("avitablet/state", "array[4]", fake_callback) -- Visibility, rotation x, rotation y, rotation z

DR_Avitablet_State[0] = 1 -- Tablet visible by default

--[[ AviTab is powered off when the aircraft is loaded ]]
function flight_start()
    simDR_Avitab_Power = 0
end

--[[ REMEMBER THE TABLET'S VISIBILITY AND POSITION ]]
local LIMITS = { [0] = {0, 1}, {-35, 35}, {0, 90}, {-35, 35} } -- state[0] .. state[3]
local state_file = nil

local function load_state()
    local f = io.open(state_file, "r")
    if f == nil then return end -- nothing saved yet
    local line = f:read("*l") or ""
    f:close()
    local a, b, c, d = string.match(line, "^(%S+) (%S+) (%S+) (%S+)$")
    local values = { [0] = tonumber(a or ""), tonumber(b or ""), tonumber(c or ""), tonumber(d or "") }
    for i = 0, 3 do
        local v = values[i]
        if v ~= nil then
            DR_Avitablet_State[i] = math.max(LIMITS[i][1], math.min(LIMITS[i][2], v))
        end
    end
end

local function save_state()
    if state_file == nil then return end
    local f, err = io.open(state_file, "w")
    if f == nil then
        print("avitablet: cannot save the state: " .. tostring(err))
        return
    end
    f:write(string.format("%d %.2f %.2f %.2f\n",
        DR_Avitablet_State[0], DR_Avitablet_State[1],
        DR_Avitablet_State[2], DR_Avitablet_State[3]))
    f:close()
end

function aircraft_load()
    local path = string.gsub(simDR_acf_path, "[^/\\]+$", "") -- drop the .acf file name
    state_file = path .. "avitablet_state.txt"
    load_state()
end

function aircraft_unload()
    save_state()
end
