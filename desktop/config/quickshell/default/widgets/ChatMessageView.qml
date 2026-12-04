// ChatMessageView.qml
// Renders assistant message content: prose via MarkdownText, code via KDE SyntaxHighlighter.
// Usage: ChatMessageView { messageText: msg; accentColor: ...; textColor: ...; darkMode: ... }

import QtQuick
import org.kde.syntaxhighlighting
import "../i18n" as UiI

Item {
    id: root
    implicitHeight: segColumn.implicitHeight

    property string messageText: ""
    property bool   darkMode:        true
    property color  textColor:       "#e8e8e8"
    property color  mutedColor:      "#8a8a8f"
    property color  accentColor:     "#FE6F2D"
    property color  codeBgColor:     Qt.rgba(0.08, 0.08, 0.10, 1.0)
    property color  codeBorderColor: Qt.rgba(1, 1, 1, 0.08)
    property int    textPixelSize:   13
    property int    codePixelSize:   12

    // The text the user has marked in this message (empty when nothing). Only one place holds a selection at a time,
    // like in any other chat app: marking in one block clears the mark in the block before.
    property string selectedText: ""
    property var _selectionHolder: null
    // What goes to the clipboard: real line breaks, and the spacer lines between paragraphs become ordinary blank lines
    function _clean(text) {
        return text.replace(/\u2029/g, "\n").split("\n").map(function(l) { return l.indexOf("\u00a0") >= 0 && l.replace(/\u00a0/g, "").trim() === "" ? "" : l }).join("\n")
    }
    function _selectionChanged(edit) {
        if (edit.selectedText !== "") {
            if (_selectionHolder && _selectionHolder !== edit) _selectionHolder.deselect()
            _selectionHolder = edit
            selectedText = _clean(edit.selectedText)
        } else if (_selectionHolder === edit) {
            _selectionHolder = null
            selectedText = ""
        }
    }

    // Hidden TextEdit for clipboard access
    TextEdit { id: clipHelper; visible: false }
    function _copyToClipboard(txt) {
        clipHelper.text = txt
        clipHelper.selectAll()
        clipHelper.copy()
        clipHelper.deselect()
    }

    // Split text into [{type, content, lang}] segments on ``` fences
    property var segments: {
        var segs = [], last = 0, m
        var fence = /```(\w*)\n?([\s\S]*?)```/g
        while ((m = fence.exec(messageText)) !== null) {
            if (m.index > last)
                segs.push({type: "text", content: messageText.slice(last, m.index), lang: ""})
            segs.push({type: "code", content: m[2].replace(/\n$/, ""), lang: m[1] || ""})
            last = m.index + m[0].length
        }
        if (last < messageText.length)
            segs.push({type: "text", content: messageText.slice(last), lang: ""})
        return segs.length > 0 ? segs : [{type: "text", content: messageText, lang: ""}]
    }

    // Qt puts almost no space between markdown paragraphs; a thin spacer line between plain paragraphs fixes that.
    // Headings, lists, tables and the lines inside them stay as they are.
    function _spaced(text) {
        var parts = text.split(/\n{2,}/), out = []
        for (var i = 0; i < parts.length; i++) {
            out.push(parts[i])
            if (i < parts.length - 1 && /^[^#|\-*+\d>\s]/.test(parts[i]) && /^[^#|\-*+\d>\s]/.test(parts[i + 1]))
                out.push("\u00a0")
        }
        return out.join("\n\n")
    }

    function _kdeLang(lang) {
        return ({
            "python": "Python",    "py":   "Python",
            "javascript": "JavaScript", "js": "JavaScript",
            "typescript": "TypeScript", "ts": "TypeScript",
            "bash": "Bash", "sh": "Bash", "shell": "Bash", "zsh": "Bash", "fish": "Fish",
            "cpp": "C++",  "c++": "C++", "cxx": "C++",    "c":   "C",
            "java": "Java",   "rust": "Rust",  "rs":  "Rust",
            "go":   "Go",     "json": "JSON",  "yaml": "YAML", "yml": "YAML",
            "toml": "TOML",   "html": "HTML",  "css":  "CSS",  "sql": "SQL",
            "xml":  "XML",    "qml":  "QML",   "cmake":"CMake","diff":"Diff",
            "makefile": "Makefile",
        })[lang.toLowerCase()] || ""
    }

    Column {
        id: segColumn
        width: parent.width
        spacing: 8

        Repeater {
            model: root.segments
            delegate: Loader {
                width: segColumn.width
                readonly property var seg: modelData
                sourceComponent: seg.type === "code" ? codeComp : textComp
            }
        }
    }

    // ── Prose segment — ONE text field per segment, so a selection can run across paragraphs, lists and tables ─────
    Component {
        id: textComp
        TextEdit {
            id: proseEdit
            width: parent ? parent.width : 0
            text: root._spaced(seg.content.trim())
            textFormat: TextEdit.MarkdownText
            color: root.textColor
            font.pixelSize: root.textPixelSize
            wrapMode: TextEdit.Wrap
            readOnly: true
            selectByMouse: true
            persistentSelection: true   // the mark survives the click into the context menu
            selectedTextColor: root.textColor
            selectionColor: Qt.rgba(root.accentColor.r, root.accentColor.g, root.accentColor.b, 0.4)
            topPadding: 3
            bottomPadding: 2
            onSelectedTextChanged: root._selectionChanged(proseEdit)
        }
    }

    // ── Code block segment ────────────────────────────────────────────────────
    Component {
        id: codeComp
        Rectangle {
            id: codeBox
            width: parent ? parent.width : 0
            height: codeEdit.contentHeight + (seg.lang ? 30 : 20)
            color: root.codeBgColor
            radius: 6
            border.width: 1
            border.color: root.codeBorderColor

            // Copy button (top-left) — icon matches rest of UI
            Rectangle {
                id: copyBtn
                anchors { left: parent.left; top: parent.top; margins: 5 }
                width: 22; height: 18
                radius: 3
                color: copyHover.containsMouse
                    ? Qt.rgba(1, 1, 1, 0.12)
                    : Qt.rgba(1, 1, 1, 0.0)

                Image {
                    anchors.centerIn: parent
                    width: 12; height: 12
                    source: copyBtn._copied
                        ? "../img/Win11-dark/actions/16/dialog-ok-apply.svg"
                        : "../img/Win11-dark/actions/16/spray-mode-copy.svg"
                    opacity: copyHover.containsMouse ? 1.0 : 0.5
                }

                property bool _copied: false

                MouseArea {
                    id: copyHover
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        root._copyToClipboard(seg.content)
                        copyBtn._copied = true
                        copyResetTimer.restart()
                    }
                }

                Timer {
                    id: copyResetTimer
                    interval: 1500
                    onTriggered: copyBtn._copied = false
                }
            }

            // Language label (top-right)
            Text {
                visible: seg.lang !== ""
                anchors { right: parent.right; top: parent.top; margins: 6 }
                text: seg.lang
                color: root.mutedColor
                font.pixelSize: UiI.UiScale.px(10)
                font.family: "monospace"
            }

            TextEdit {
                id: codeEdit
                anchors {
                    left: parent.left; right: parent.right; bottom: parent.bottom
                    top: parent.top
                    leftMargin: 10; rightMargin: 10; bottomMargin: 10
                    topMargin: seg.lang ? 22 : 10
                }
                text: seg.content
                font.family: "monospace"
                font.pixelSize: root.codePixelSize
                wrapMode: TextEdit.Wrap
                readOnly: true
                selectByMouse: true
                persistentSelection: true
                onSelectedTextChanged: root._selectionChanged(codeEdit)
                color: "#d4d4d4"
                selectedTextColor: "#ffffff"
                selectionColor: Qt.rgba(root.accentColor.r, root.accentColor.g, root.accentColor.b, 0.5)
            }

            SyntaxHighlighter {
                textEdit: codeEdit
                definition: root._kdeLang(seg.lang)
                theme: Repository.defaultTheme(
                    root.darkMode ? Repository.DarkTheme : Repository.LightTheme
                )
            }
        }
    }
}
