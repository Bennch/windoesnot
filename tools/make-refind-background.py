#!/usr/bin/env python3
"""Compose the rEFInd banner: the plain gradient with the WinDoesNot logo at the top.

rEFInd cannot draw a logo next to its icon row, so the logo is part of the banner image
(banner_scale fillscreen stretches it with the screen). Run from the repository root.
"""
from pathlib import Path
from PIL import Image

root = Path(__file__).resolve().parent.parent
plain = Image.open(root / 'iso/bootloader-themes/background-plain.png').convert('RGBA')
logo = Image.open(root / 'desktop/config/quickshell/default/img/brand/windoesnot-logo-hell.png').convert('RGBA')
width = round(plain.width * 0.30)
logo = logo.resize((width, round(logo.height * width / logo.width)), Image.LANCZOS)
plain.alpha_composite(logo, ((plain.width - logo.width) // 2, round(plain.height * 0.11)))
plain.convert('RGB').save(root / 'iso/bootloader-themes/refind/background.png', optimize=True)
