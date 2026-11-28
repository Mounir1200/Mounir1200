"""Checks the profile README and its images the way GitHub will use them.

Run from the repository root:  python tools/check_assets.py
Exit code 0 when everything passes, 1 otherwise (each problem is printed).
"""

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
SVG_NS = "{http://www.w3.org/2000/svg}"
MAX_SVG_BYTES = 250_000  # keeps the profile page quick to load

IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
ATTR = re.compile(r'(\w+)="([^"]*)"')


EXTERNAL = re.compile(r'(?:href|src)="(?!data:|#)[^"]+"|url\((?!data:|#)[^)]+\)')


def svg_problems(path):
    """Problems that would make an SVG break or misbehave inside a README <img>."""
    size = path.stat().st_size
    problems = [f"{path.name}: {size} bytes, over {MAX_SVG_BYTES}"] if size > MAX_SVG_BYTES else []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as error:
        return problems + [f"{path.name}: not well-formed XML ({error})"]
    problems += [f"{path.name}: {p}" for p in structure_problems(root)]
    return problems + [f"{path.name}: {p}" for p in content_problems(path.read_text(encoding="utf-8"))]


def structure_problems(root):
    problems = []
    if root.tag != SVG_NS + "svg":
        problems.append("root element is not <svg>")
    if not root.get("viewBox"):
        problems.append("no viewBox, so it cannot scale")
    first = next(iter(root), None)
    if first is None or first.tag != SVG_NS + "title" or not (first.text or "").strip():
        problems.append("first child must be a non-empty <title>")
    return problems


def content_problems(text):
    # An SVG shown through <img> cannot load anything external: fonts and
    # pictures must be embedded as data: URIs.
    problems = [f"external reference {match.group(0)[:60]}" for match in EXTERNAL.finditer(text)]
    if "<script" in text:
        problems.append("scripts never run in a README image")
    return problems


def readme_problems():
    """Every README image needs alt text, and local ones must exist."""
    if not README.exists():
        return ["README.md is missing"]
    problems = []
    for tag in IMG_TAG.findall(README.read_text(encoding="utf-8")):
        attrs = dict(ATTR.findall(tag))
        src = attrs.get("src", "")
        if not attrs.get("alt", "").strip():
            problems.append(f"README image without alt text: {src}")
        if src and not src.startswith(("http://", "https://")) and not (ROOT / src).exists():
            problems.append(f"README image not found: {src}")
    return problems


def referenced_svgs():
    if not README.exists():
        return []
    sources = [dict(ATTR.findall(tag)).get("src", "") for tag in IMG_TAG.findall(README.read_text(encoding="utf-8"))]
    return [ROOT / src for src in sources if src.endswith(".svg") and not src.startswith("http")]


def main():
    problems = readme_problems()
    svgs = referenced_svgs()
    if not svgs:
        problems.append("README shows no local SVG")
    for path in svgs:
        if path.exists():
            problems.extend(svg_problems(path))
    for problem in problems:
        print("FAIL", problem)
    print(f"{len(svgs)} SVG checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
