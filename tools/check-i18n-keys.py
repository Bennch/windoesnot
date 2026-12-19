#!/usr/bin/env python3
"""Check Quickshell's literal translation keys and visible QML literals.

Dynamic keys (for example ``Lang.get("shortcuts." + name)``) need manual review.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "desktop/config/quickshell/default"
OVERVIEW = ROOT / "desktop/config/quickshell/overview"
KEY = re.compile(r'^\s*["\']([^"\']+)["\']\s*:', re.M)
GET = re.compile(r'\bLang\.get\(\s*["\']([^"\']+)["\']')
TR = re.compile(r'\b(?!function\b)\w+\.tr\(\s*["\']([^"\']+)["\']')
PROPERTY = re.compile(r'\b(?:text|label|title|placeholderText|ToolTip\.text|toolTipText|tooltip)\s*:\s*(["\'])(.*?)\1')
VISIBLE_ASSIGNMENT = re.compile(
    r'(?<![\w-])(?:[A-Za-z_]\w*\.)?(?:text|label|title|placeholderText|tooltip|toolTipText|ToolTip\.text)\s*(?::|=(?!=))'
)
STRING = re.compile(r'(["\'])(?P<value>(?:\\.|(?!\1).)*?)\1')
TRANSLATED = re.compile(r'\b(?:Lang\.get|qsTr|tr)\s*\(\s*$')
GERMAN_WORD = re.compile(r'\b(?:Ja|Nein|Suche|läuft|Fehler|Gefunden|Nicht|Kein|Bitte|Öffnen|Schließen|Desktop)\b', re.I)

# These are identifiers, pictograms, formatting, brand names, or examples, not
# natural-language UI copy. Keep this list narrow so new prose is detected.
LITERAL_EXCEPTIONS = {
    "", "WinDoesNot", "✓", "✕", "−", "+", "×", "‹", "›", "▼",
    "=", "▶", "↵", "♫", "⊟", "chevron_left", "chevron_right",
    "white", "/", "•  ", "⚠  ", "⚠ ", "↵  ", "  ✓",
    "px", "\\u25BC", "keyboard_arrow_down", "00:00\\n01.01.1970",
    "Ollama", "OpenClaw", "NVIDIA", "Claude", "ChatGPT", "Gemini",
    "Perplexity", "Docker", "MAX", "VRAM: ", ">_ Code", ">_ Codex",
}

# Literal pieces used as formatting or data, even when next to visible text.
# Each entry documents why it can stay language neutral.
EXPRESSION_EXCEPTIONS = {
    "✓ ": "status glyph prefix",
    "Desktop ": "virtual desktop name, Windows uses \"Desktop N\" in German too",
    "⚠ ": "status glyph prefix",
    ", ": "address separator",
    " - ": "separator",
    " / ": "separator",
    " px": "pixel unit",
    " Hz": "frequency unit",
    " GB": "storage unit",
    " MB": "storage unit",
    " °C": "temperature unit",
    " km/h": "speed unit",
    " kbit/s ": "bitrate unit",
    " (AUR)": "package source marker",
    "  · AUR": "package source marker",
    " — hyprbars: ": "plugin diagnostic label",
    " running": "process status marker",
    "[XWayland] ": "window protocol marker",
    "Claude (Anthropic)": "provider name",
    "ChatGPT (OpenAI)": "provider name",
    "Gemini (Google)": "provider name",
    "NVIDIA Build": "provider name",
    " (monitors.length=": "debug log fragment",
    " + title + ": "shell command fragment",
    "\\\\x1b\\\\[[0-?]*[ -/]*[@-~]": "ANSI escape regex",
    "\\n+ ": "line break formatting",
    " \\u00b7 ": "separator glyph",
}


def visible_expression_literals(line: str):
    """Yield prose in a UI binding/assignment or notification command."""
    assignment = VISIBLE_ASSIGNMENT.search(line)
    notification = "notify-send" in line or "windoesnot-notify" in line
    if not assignment and not notification:
        return
    start = assignment.end() if assignment else 0
    # Only inspect the value, not QML properties following a semicolon.
    fragment = line[start:].split(";", 1)[0] if assignment else line
    if notification and not assignment and ("Qt.createQmlObject" in line or "Lang.get(" in line):
        return  # generated Process command already supplies translated message
    for match in STRING.finditer(fragment):
        value = match.group("value")
        if (assignment and assignment.group().endswith(":") and not notification
                and match.start() == len(fragment) - len(fragment.lstrip())
                and fragment.lstrip().startswith(("'", '"'))):
            continue  # direct QML literal is covered by PROPERTY below
        before = fragment[:match.start()]
        if TRANSLATED.search(before):
            continue
        if value in LITERAL_EXCEPTIONS or value in EXPRESSION_EXCEPTIONS:
            continue
        if value.startswith(("maintenance.", "appPermissions.", "quickshell-")):
            continue
        # Commands, paths, colors, identifiers and translation keys are data.
        if re.fullmatch(r"[\w./:#@+=~-]+", value, re.ASCII) and not GERMAN_WORD.search(value):
            continue
        if not (re.search(r"[A-Za-zÄÖÜäöü].*\s|\s.*[A-Za-zÄÖÜäöü]", value)
                or GERMAN_WORD.search(value) or re.search(r"[ÄÖÜäöüß]", value)):
            continue
        # An explicit language switch is already localized.
        if "?" in fragment and re.search(r"\b(?:uiLanguage|_lang|language|WinDoesNotTheme\.german|en)\b", fragment):
            continue
        yield start + match.start(), value


def location(path: Path, source: str, offset: int) -> str:
    return f"{path.relative_to(ROOT)}:{source.count(chr(10), 0, offset) + 1}"


def main() -> int:
    de = (QML / "i18n/de.js").read_text()
    en = (QML / "i18n/en.js").read_text()
    de_keys = set(KEY.findall(de))
    en_keys = set(KEY.findall(en))
    findings: list[str] = []
    for key in sorted(de_keys ^ en_keys):
        missing = "de.js" if key not in de_keys else "en.js"
        findings.append(f"i18n/{missing}: missing counterpart for {key!r}")

    for path in sorted((*QML.rglob("*.qml"), *QML.rglob("*.js"), *OVERVIEW.rglob("*.qml"), *OVERVIEW.rglob("*.js"))):
        base = QML if path.is_relative_to(QML) else OVERVIEW
        if path.parent == QML / "i18n" or any(part.startswith(".") for part in path.relative_to(base).parts):
            continue
        source = path.read_text(errors="replace")
        wrapper = re.search(r'function\s+tr\s*\(\s*key\s*\)[\s\S]{0,100}?Lang\.get\(\s*(?:["\']([^"\']*)["\']\s*\+\s*)?key\b', source)
        prefix = wrapper.group(1) or "" if wrapper else None
        references = [(match, match.group(1)) for match in GET.finditer(source)] if base == QML else []
        if prefix is not None:
            references += [(match, prefix + match.group(1)) for match in TR.finditer(source)]
        for match, key in references:
            # A literal prefix followed by concatenation is a dynamic key.
            if source[match.end():].lstrip().startswith("+"):
                continue
            for language, keys in (("de.js", de_keys), ("en.js", en_keys)):
                if key not in keys:
                    findings.append(f"{location(path, source, match.start())}: {key!r} absent from {language}")
        for line_no, line in enumerate(source.splitlines(), 1):
            if line.lstrip().startswith(("//", "*")):
                continue
            for _, value in visible_expression_literals(line):
                findings.append(f"{path.relative_to(ROOT)}:{line_no}: visible expression literal {value!r}")
        if path.suffix != ".qml":
            continue
        for match in PROPERTY.finditer(source):
            value = match.group(2)
            if path.name == "AgentTerminalPanel.qml" and value in {"Requests", "Tokens", "Input", "Output"}:
                continue  # internal metric IDs translated by compactUsageLabel()
            if path.name == "FlatpakPermissions.qml" and value in {"downloads", "gpu", "session"}:
                continue  # permission IDs translated by page.tr() before display
            if path.name == "ControllerPanel.qml" and value.startswith("controller."):
                continue  # translation key stored in model role
            if path.name == "SoundEffects.qml" and value.startswith("audio."):
                continue  # translation key stored in model role
            if value in EXPRESSION_EXCEPTIONS:
                continue
            if value in LITERAL_EXCEPTIONS or value.startswith("quickshell-"):
                continue
            if value.startswith(("maintenance.", "appPermissions.")):
                continue  # model data later passed through tr()
            if path.name == "FlatpakPermissions.qml" and value in {"files", "network", "devices"}:
                continue  # model data later passed through tr()
            # Paths, format fragments, and icon glyphs are language neutral.
            if not re.search(r"[A-Za-zÄÖÜäöü]", value):
                continue
            line_end = source.find("\n", match.end())
            rest = source[match.end():line_end if line_end >= 0 else None]
            if "Lang.get(" in rest or "qsTr(" in rest or re.search(r"\btr\(", rest):
                continue
            # A deliberate in-place DE/EN choice is translated, although it
            # may be worth centralizing later.
            if re.search(r"\b(?:uiLanguage|_lang|language)\b", rest) and "?" in rest:
                continue
            findings.append(f"{location(path, source, match.start())}: visible literal {value!r}")
    for finding in findings:
        print(finding)
    if findings:
        print(f"{len(findings)} i18n finding(s)")
        return 1
    print("Quickshell i18n keys and visible literals: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
