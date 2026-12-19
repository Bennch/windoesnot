#!/usr/bin/env python3
"""Check Quickshell's literal translation keys and visible QML literals.

Dynamic keys (for example ``Lang.get("shortcuts." + name)``) need manual review.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "desktop/config/quickshell/default"
KEY = re.compile(r'^\s*["\']([^"\']+)["\']\s*:', re.M)
GET = re.compile(r'\bLang\.get\(\s*["\']([^"\']+)["\']')
TR = re.compile(r'\b(?!function\b)\w+\.tr\(\s*["\']([^"\']+)["\']')
PROPERTY = re.compile(r'\b(?:text|title|placeholderText|ToolTip\.text|toolTipText|tooltip)\s*:\s*(["\'])(.*?)\1')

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

    for path in sorted((*QML.rglob("*.qml"), *QML.rglob("*.js"))):
        if path.parent == QML / "i18n" or any(part.startswith(".") for part in path.relative_to(QML).parts):
            continue
        source = path.read_text(errors="replace")
        wrapper = re.search(r'function\s+tr\s*\(\s*key\s*\)[\s\S]{0,100}?Lang\.get\(\s*(?:["\']([^"\']*)["\']\s*\+\s*)?key\b', source)
        prefix = wrapper.group(1) or "" if wrapper else None
        references = [(match, match.group(1)) for match in GET.finditer(source)]
        if prefix is not None:
            references += [(match, prefix + match.group(1)) for match in TR.finditer(source)]
        for match, key in references:
            # A literal prefix followed by concatenation is a dynamic key.
            if source[match.end():].lstrip().startswith("+"):
                continue
            for language, keys in (("de.js", de_keys), ("en.js", en_keys)):
                if key not in keys:
                    findings.append(f"{location(path, source, match.start())}: {key!r} absent from {language}")
        if path.suffix != ".qml":
            continue
        for match in PROPERTY.finditer(source):
            value = match.group(2)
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
