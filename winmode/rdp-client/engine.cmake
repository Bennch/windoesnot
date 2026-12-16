# The Remote Desktop engine, shared by Windows mode's window client
# (windoesnot-rdp) and the Remote app (wildos-remote): the FreeRDP connection
# and its graphics pipeline, clipboard, sound and drives, reconnecting,
# keyboard layout and input, and the whole-desktop session.
#
# include() it from either package; it adds the static library
# windoesnot-rdp-engine, with its headers on the include path.

set(WINDOESNOT_RDP_ENGINE_DIR ${CMAKE_CURRENT_LIST_DIR})

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Network)
find_package(PkgConfig REQUIRED)
# 3.32 is the first FreeRDP that drew RemoteApp windows properly on Wild OS
# hardware; 3.15 drew only the first frame of each window.
pkg_check_modules(FREERDP REQUIRED IMPORTED_TARGET freerdp3>=3.32 freerdp-client3>=3.32 winpr3>=3.32)

add_library(windoesnot-rdp-engine STATIC
    ${WINDOESNOT_RDP_ENGINE_DIR}/src/client.cpp ${WINDOESNOT_RDP_ENGINE_DIR}/src/client.h
    ${WINDOESNOT_RDP_ENGINE_DIR}/src/clipboard.cpp ${WINDOESNOT_RDP_ENGINE_DIR}/src/clipboard.h
    ${WINDOESNOT_RDP_ENGINE_DIR}/src/keymap.cpp ${WINDOESNOT_RDP_ENGINE_DIR}/src/keymap.h
    ${WINDOESNOT_RDP_ENGINE_DIR}/src/input.cpp ${WINDOESNOT_RDP_ENGINE_DIR}/src/input.h
    ${WINDOESNOT_RDP_ENGINE_DIR}/src/desktop.cpp ${WINDOESNOT_RDP_ENGINE_DIR}/src/desktop.h
    ${WINDOESNOT_RDP_ENGINE_DIR}/src/monitors.cpp ${WINDOESNOT_RDP_ENGINE_DIR}/src/monitors.h
)
set_target_properties(windoesnot-rdp-engine PROPERTIES AUTOMOC ON POSITION_INDEPENDENT_CODE ON)
target_include_directories(windoesnot-rdp-engine PUBLIC ${WINDOESNOT_RDP_ENGINE_DIR}/src)
# Nothing here may lean on API FreeRDP has already marked for removal.
target_compile_definitions(windoesnot-rdp-engine PUBLIC WITHOUT_FREERDP_3x_DEPRECATED)
target_link_libraries(windoesnot-rdp-engine PUBLIC Qt6::Gui Qt6::Network PkgConfig::FREERDP)
