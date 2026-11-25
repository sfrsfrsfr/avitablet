--[[
AviTablet 5:3 - xlua script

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
        Both are written by the two side handles (ATTR_manip_drag_xy).

Command: avitablet/toggle   toggles the visibility (state[0])

At flight start AviTab is powered off (avitab/panel_powered = 0).

Install: <aircraft>/plugins/xlua/scripts/avitablet/avitablet.lua
]]

--[[ DATAREFS ]]
simDR_Avitab_Power = find_dataref("avitab/panel_powered")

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
