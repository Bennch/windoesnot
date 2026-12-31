import QtQuick

// Navigation data for the Settings sidebar, for both layouts. Loaded at run time by Settings.qml (initNavModel);
// when this file is missing or inconsistent Settings stays on the classic layout and logs "[settings-nav]".
// "classic" is today's sidebar (ids = page ids). "grouped" is the experimental regrouped sidebar: labelled groups of
// flat entries. An entry opens `page` (a classic page id, or a "nav_*" wrapper page from NavPages.qml, see `wrappers`),
// optionally with `initialTab` preselected on a tabbed page. `requires: "winmode"` hides the entry unless Windows mode is on.
// The JSON block between the markers is read by tests/test-settings-nav-model.py: keep it plain JSON.
QtObject {
    id: nav

    readonly property var navData: (
// BEGIN-NAV-DATA
        {
            "classic": [
                {
                    "id": "desktop",
                    "labelKey": "nav.desktop",
                    "icon": "img/Win11-dark/places/symbolic/user-desktop-symbolic.svg",
                    "page": "desktop"
                },
                {
                    "id": "monitors",
                    "labelKey": "nav.monitors",
                    "icon": "img/Win11-dark/devices/symbolic/video-display-symbolic.svg",
                    "page": "monitors"
                },
                {
                    "id": "background",
                    "labelKey": "nav.background",
                    "icon": "img/Win11-dark/places/symbolic/folder-pictures-symbolic.svg",
                    "page": "background"
                },
                {
                    "id": "appearance",
                    "labelKey": "nav.appearance",
                    "icon": "img/Win11-dark/actions/symbolic/builder-appearance-symbolic.svg",
                    "page": "appearance"
                },
                {
                    "id": "alignment",
                    "labelKey": "nav.alignment",
                    "icon": "img/Win11-dark/actions/symbolic/align-on-canvas-symbolic.svg",
                    "page": "alignment"
                },
                {
                    "id": "input",
                    "labelKey": "nav.input",
                    "icon": "img/Win11-dark/devices/symbolic/input-mouse-symbolic.svg",
                    "page": "input"
                },
                {
                    "id": "accessibility",
                    "labelKey": "nav.accessibility",
                    "icon": "img/Win11-dark/apps/symbolic/preferences-desktop-accessibility-symbolic.svg",
                    "page": "accessibility"
                },
                {
                    "id": "power",
                    "labelKey": "nav.power",
                    "icon": "img/Win11-dark/devices/symbolic/battery-symbolic.svg",
                    "page": "power"
                },
                {
                    "id": "apps",
                    "labelKey": "nav.apps",
                    "icon": "img/Win11-dark/actions/symbolic/view-app-grid-symbolic.svg",
                    "page": "apps"
                },
                {
                    "id": "winmode",
                    "labelKey": "nav.winmode",
                    "icon": "img/windows-mode-symbolic.svg",
                    "page": "winmode",
                    "requires": "winmode"
                },
                {
                    "id": "maintenance",
                    "labelKey": "nav.maintenance",
                    "icon": "img/Win11-dark/categories/symbolic/preferences-system-symbolic.svg",
                    "page": "maintenance"
                },
                {
                    "id": "backups",
                    "labelKey": "nav.backups",
                    "icon": "img/Win11-dark/places/symbolic/folder-documents-symbolic.svg",
                    "page": "backups"
                },
                {
                    "id": "security",
                    "labelKey": "nav.security",
                    "icon": "img/Win11-dark/places/symbolic/folder-locked-symbolic.svg",
                    "page": "security"
                },
                {
                    "id": "updates",
                    "labelKey": "nav.updates",
                    "icon": "img/Win11-dark/actions/symbolic/system-update-symbolic.svg",
                    "page": "updates"
                },
                {
                    "id": "info",
                    "labelKey": "nav.info",
                    "icon": "img/Win11-dark/actions/symbolic/link-symbolic.svg",
                    "page": "info"
                }
            ],
            "tabs": {
                "maintenance": 4
            },
            "wrappers": {
                "nav_start": {
                    "kind": "start",
                    "classic": "appearance"
                },
                "nav_notifications": {
                    "kind": "notifications",
                    "classic": "alignment"
                },
                "nav_printers": {
                    "kind": "printers",
                    "classic": "input"
                },
                "nav_network": {
                    "kind": "network",
                    "classic": "info"
                },
                "nav_gaming": {
                    "kind": "gaming",
                    "classic": "maintenance"
                }
            },
            "grouped": [
                {
                    "id": "personal",
                    "headerKey": "navgroup.personal",
                    "entries": [
                        {
                            "id": "appearance",
                            "labelKey": "nav.appearance",
                            "icon": "img/Win11-dark/actions/symbolic/builder-appearance-symbolic.svg",
                            "page": "appearance"
                        },
                        {
                            "id": "background",
                            "labelKey": "nav.background",
                            "icon": "img/Win11-dark/places/symbolic/folder-pictures-symbolic.svg",
                            "page": "background"
                        },
                        {
                            "id": "desktop",
                            "labelKey": "nav.desktop",
                            "icon": "img/Win11-dark/places/symbolic/user-desktop-symbolic.svg",
                            "page": "desktop"
                        },
                        {
                            "id": "taskbar",
                            "labelKey": "navg.taskbar",
                            "icon": "img/Win11-dark/actions/symbolic/align-on-canvas-symbolic.svg",
                            "page": "alignment"
                        },
                        {
                            "id": "start",
                            "labelKey": "navg.start",
                            "icon": "img/Win11-dark/status/symbolic/start-here-symbolic.svg",
                            "page": "nav_start"
                        },
                        {
                            "id": "notifications",
                            "labelKey": "navg.notifications",
                            "icon": "img/Win11-dark/apps/symbolic/preferences-system-notifications-symbolic.svg",
                            "page": "nav_notifications"
                        }
                    ]
                },
                {
                    "id": "system",
                    "headerKey": "navgroup.system",
                    "entries": [
                        {
                            "id": "displays",
                            "labelKey": "nav.monitors",
                            "icon": "img/Win11-dark/devices/symbolic/video-display-symbolic.svg",
                            "page": "monitors"
                        },
                        {
                            "id": "power",
                            "labelKey": "nav.power",
                            "icon": "img/Win11-dark/devices/symbolic/battery-symbolic.svg",
                            "page": "power"
                        },
                        {
                            "id": "gaming",
                            "labelKey": "navg.gaming",
                            "icon": "img/Win11-dark/categories/symbolic/applications-games-symbolic.svg",
                            "page": "nav_gaming"
                        },
                        {
                            "id": "apps",
                            "labelKey": "nav.apps",
                            "icon": "img/Win11-dark/actions/symbolic/view-app-grid-symbolic.svg",
                            "page": "apps"
                        },
                        {
                            "id": "backups",
                            "labelKey": "nav.backups",
                            "icon": "img/Win11-dark/places/symbolic/folder-documents-symbolic.svg",
                            "page": "backups"
                        },
                        {
                            "id": "winmode",
                            "labelKey": "nav.winmode",
                            "icon": "img/windows-mode-symbolic.svg",
                            "page": "winmode",
                            "requires": "winmode"
                        }
                    ]
                },
                {
                    "id": "devices",
                    "headerKey": "navgroup.devices",
                    "entries": [
                        {
                            "id": "input",
                            "labelKey": "nav.input",
                            "icon": "img/Win11-dark/devices/symbolic/input-mouse-symbolic.svg",
                            "page": "input"
                        },
                        {
                            "id": "printers",
                            "labelKey": "navg.printers",
                            "icon": "img/Win11-dark/devices/symbolic/printer-symbolic.svg",
                            "page": "nav_printers"
                        },
                        {
                            "id": "network",
                            "labelKey": "navg.network",
                            "icon": "img/Win11-dark/status/symbolic/network-wired-symbolic.svg",
                            "page": "nav_network"
                        },
                        {
                            "id": "accessibility",
                            "labelKey": "nav.accessibility",
                            "icon": "img/Win11-dark/apps/symbolic/preferences-desktop-accessibility-symbolic.svg",
                            "page": "accessibility"
                        }
                    ]
                },
                {
                    "id": "accounts",
                    "headerKey": "navgroup.accounts",
                    "entries": [
                        {
                            "id": "account",
                            "labelKey": "system.account",
                            "icon": "img/Win11-dark/status/symbolic/avatar-default-symbolic.svg",
                            "page": "maintenance",
                            "initialTab": 0
                        },
                        {
                            "id": "security",
                            "labelKey": "nav.security",
                            "icon": "img/Win11-dark/places/symbolic/folder-locked-symbolic.svg",
                            "page": "security"
                        }
                    ]
                },
                {
                    "id": "maintenance",
                    "headerKey": "navgroup.maintenance",
                    "entries": [
                        {
                            "id": "maintenance",
                            "labelKey": "system.maintenance",
                            "icon": "img/Win11-dark/categories/symbolic/preferences-system-symbolic.svg",
                            "page": "maintenance",
                            "initialTab": 1
                        },
                        {
                            "id": "kernel",
                            "labelKey": "system.kernel",
                            "icon": "img/Win11-dark/actions/symbolic/system-run-symbolic.svg",
                            "page": "maintenance",
                            "initialTab": 2
                        },
                        {
                            "id": "diagnose",
                            "labelKey": "system.diagnose",
                            "icon": "img/Win11-dark/actions/symbolic/searching-symbolic.svg",
                            "page": "maintenance",
                            "initialTab": 3
                        },
                        {
                            "id": "updates",
                            "labelKey": "nav.updates",
                            "icon": "img/Win11-dark/actions/symbolic/system-update-symbolic.svg",
                            "page": "updates"
                        },
                        {
                            "id": "info",
                            "labelKey": "nav.info",
                            "icon": "img/Win11-dark/actions/symbolic/link-symbolic.svg",
                            "page": "info"
                        }
                    ]
                }
            ]
        }
// END-NAV-DATA
    )

    // Flat rows for the grouped sidebar: a header row per group, then its entries. Every row has every field.
    readonly property var groupedRows: {
        var rows = []
        var groups = navData.grouped
        for (var g = 0; g < groups.length; g++) {
            rows.push({ kind: "header", id: groups[g].id, headerKey: groups[g].headerKey, labelKey: "", icon: "", page: "", initialTab: -1, requires: "" })
            var entries = groups[g].entries
            for (var i = 0; i < entries.length; i++) {
                var entry = entries[i]
                rows.push({ kind: "entry", id: entry.id, headerKey: "", labelKey: entry.labelKey, icon: entry.icon, page: entry.page,
                            initialTab: entry.initialTab === undefined ? -1 : entry.initialTab, requires: entry.requires === undefined ? "" : entry.requires })
            }
        }
        return rows
    }

    function entryById(id) {
        var rows = groupedRows
        for (var i = 0; i < rows.length; i++)
            if (rows[i].kind === "entry" && rows[i].id === id) return rows[i]
        return null
    }

    // The entry that shows `page` (and tab, -1 = any): exact tab first, else the entry without a tab or with the first tab.
    function entryForPage(page, tab) {
        var rows = groupedRows
        var fallback = null
        for (var i = 0; i < rows.length; i++) {
            var row = rows[i]
            if (row.kind !== "entry" || row.page !== page) continue
            if (tab >= 0 && row.initialTab === tab) return row
            if (fallback === null && row.initialTab <= 0) fallback = row
        }
        return fallback
    }

    function wrapperKind(page) {
        var wrapper = navData.wrappers[page]
        return wrapper ? wrapper.kind : ""
    }

    // Classic page to show when a wrapper page is open and the layout falls back to classic.
    function classicPageFor(page) {
        var wrapper = navData.wrappers[page]
        return wrapper ? wrapper.classic : page
    }

    // Consistency check at load time. `known` = page ids Settings can load. Returns a list of problems (empty = fine).
    function problems(known) {
        var found = []
        var seen = {}
        var reachable = {}
        var tabsSeen = {}
        var groups = navData.grouped
        for (var g = 0; g < groups.length; g++) {
            var entries = groups[g].entries
            for (var i = 0; i < entries.length; i++) {
                var entry = entries[i]
                if (seen[entry.id]) found.push("duplicate entry id " + entry.id)
                seen[entry.id] = true
                if (!navData.wrappers[entry.page] && known.indexOf(entry.page) < 0) found.push("entry " + entry.id + " opens unknown page " + entry.page)
                reachable[entry.page] = true
                if (entry.initialTab !== undefined) tabsSeen[entry.page + ":" + entry.initialTab] = true
            }
        }
        for (var c = 0; c < navData.classic.length; c++) {
            var page = navData.classic[c].page
            if (!reachable[page]) found.push("classic page " + page + " is not reachable in the grouped layout")
            if (known.indexOf(page) < 0) found.push("classic page " + page + " is not known to Settings")
        }
        for (var tabbed in navData.tabs)
            for (var t = 0; t < navData.tabs[tabbed]; t++)
                if (!tabsSeen[tabbed + ":" + t]) found.push("tab " + t + " of " + tabbed + " has no entry")
        return found
    }
}
