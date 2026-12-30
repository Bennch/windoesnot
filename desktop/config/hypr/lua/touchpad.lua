-- Pointer speed of touchpads (Settings > Input > Touchpad). Hyprland's input:touchpad: category has no sensitivity,
-- so it is set per device. Without state.touchpad.sensitivity (the default) this file does nothing.
-- Device names: kernel name, lower case, spaces as dashes (the form Hyprland shows in `hyprctl devices`).
return function(state)
    local touchpad = state.touchpad
    if type(touchpad) ~= "table" or type(touchpad.sensitivity) ~= "number" then return end
    local file = io.open("/proc/bus/input/devices", "r")
    if not file then return end
    for line in file:lines() do
        local name = line:match('^N: Name="(.*)"$')
        if name then
            local lower = name:lower()
            if lower:find("touchpad", 1, true) or lower:find("trackpad", 1, true) then
                local device = lower:gsub("%s", "-")
                hl.device({name = device, sensitivity = touchpad.sensitivity})
            end
        end
    end
    file:close()
end
