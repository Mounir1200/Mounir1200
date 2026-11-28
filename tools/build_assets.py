"""Builds the images of the GitHub profile README (assets/*.svg).

Run from the repository root:   python tools/build_assets.py
Needs fontTools and brotli:     pip install fonttools brotli
Then check the result:          python tools/check_assets.py

Texts, figures and colours live in the PALETTE and content blocks below:
change them there and rebuild. A text that would overflow its box stops the
build with its measured width, so nothing ships cut off.

The SVGs are shown through <img>, where nothing external can load: the fonts
(Space Grotesk, Instrument Serif, SIL OFL) and the portrait are embedded.
"""

import base64
import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "tools" / "fonts"
OUT = ROOT / "assets"
PORTRAIT = ROOT / "tools" / "portrait.webp"
W = 880  # every full-width image shares this width, so they line up

PALETTE = {
    "brown": "#6c2b11",
    "peach": "#f2ad78",
    "cobalt": "#0057ba",
    "cream": "#fdf0e4",
    "sand": "#f6dcc4",
    "night": "#4a1d0b",
    "ember": "#e0662b",  # the one "live / you are here" signal
    "white": "#ffffff",
}
B, P, C, CR = PALETTE["brown"], PALETTE["peach"], PALETTE["cobalt"], PALETTE["cream"]

# Glyphs kept in the embedded fonts: enough to edit any French text by hand.
CHARSET = (
    "".join(chr(c) for c in range(0x20, 0x7F))
    + "àâäçéèêëîïôöùûüÿœæÀÂÄÇÉÈÊËÎÏÔÖÙÛÜŸŒÆ’‘“”«»–—…·×÷€→←≤≥•  "
)


# ---------------------------------------------------------------- fonts


@dataclass(frozen=True)
class Face:
    css_class: str
    family: str
    weight: int
    italic: bool
    font: TTFont

    def width(self, text, size, spacing=0.0):
        cmap, hmtx = self.font.getBestCmap(), self.font["hmtx"]
        missing = [ch for ch in text if ord(ch) not in cmap]
        if missing:
            raise ValueError(f"{self.css_class} has no glyph for {missing!r} in {text!r}")
        units = sum(hmtx[cmap[ord(ch)]][0] for ch in text)
        return units * size / self.font["head"].unitsPerEm + spacing * max(len(text) - 1, 0)

    def woff2_base64(self):
        options = subset.Options()
        options.flavor = "woff2"
        options.layout_features = ["kern", "liga"]
        options.name_IDs = []
        subsetter = subset.Subsetter(options)
        cmap = self.font.getBestCmap()
        subsetter.populate(unicodes=[ord(ch) for ch in CHARSET if ord(ch) in cmap])
        font = TTFont(io.BytesIO(_font_bytes(self.font)))
        subsetter.subset(font)
        font.flavor = "woff2"
        buffer = io.BytesIO()
        font.save(buffer)
        return base64.b64encode(buffer.getvalue()).decode()

    def css(self):
        style = "italic" if self.italic else "normal"
        return (
            f"@font-face{{font-family:{self.family};font-weight:{self.weight};font-style:{style};"
            f"src:url(data:font/woff2;base64,{self.woff2_base64()}) format('woff2')}}"
            f".{self.css_class}{{font-family:{self.family},sans-serif;font-weight:{self.weight};"
            f"font-style:{style}}}"
        )


def _font_bytes(font):
    buffer = io.BytesIO()
    font.save(buffer)
    return buffer.getvalue()


def _grotesk(weight):
    return instantiateVariableFont(TTFont(FONT_DIR / "SpaceGrotesk-Variable.ttf"), {"wght": weight})


@lru_cache(maxsize=None)
def faces():
    return {
        "sg5": Face("sg5", "SG", 500, False, _grotesk(500)),
        "sg7": Face("sg7", "SG", 700, False, _grotesk(700)),
        "is": Face("is", "IS", 400, True, TTFont(FONT_DIR / "InstrumentSerif-Italic.ttf")),
    }


@lru_cache(maxsize=None)
def face_css(name):
    return faces()[name].css()


# ---------------------------------------------------------------- primitives


def text(x, y, s, size, face="sg5", fill=B, anchor="start", spacing=0, max_width=None, cls="", extra=""):
    width = faces()[face].width(s, size, spacing)
    if max_width is not None and width > max_width + 0.5:
        raise ValueError(f"{s!r} is {width:.0f}px wide at {size}px, over its {max_width}px box")
    klass = f"{face} {cls}".strip()
    attrs = f' text-anchor="{anchor}"' if anchor != "start" else ""
    attrs += f' letter-spacing="{spacing}"' if spacing else ""
    return f'<text class="{klass}" x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}"{attrs}{extra}>{escape(s)}</text>'


def wrap(s, size, face, max_width):
    lines, line = [], ""
    for word in s.split():
        candidate = f"{line} {word}".strip()
        if line and faces()[face].width(candidate, size) > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    return lines + [line] if line else lines


def paragraph(x, y, s, size, max_width, line_height, max_lines, face="sg5", fill=B):
    lines = wrap(s, size, face, max_width)
    if len(lines) > max_lines:
        raise ValueError(f"{s[:40]!r}... needs {len(lines)} lines, {max_lines} allowed")
    return "".join(text(x, y + i * line_height, line, size, face, fill) for i, line in enumerate(lines))


def chip(x, y, label, size=14, h=30, fill="none", stroke=B, ink=B, face="sg5", pad=14):
    """A rounded label; returns (svg, width)."""
    width = faces()[face].width(label, size) + 2 * pad
    border = f' stroke="{stroke}" stroke-width="1.5"' if stroke else ""
    rect = f'<rect x="{x:g}" y="{y:g}" width="{width:.1f}" height="{h}" rx="{h / 2:g}" fill="{fill}"{border}/>'
    baseline = y + h / 2 + size * 0.35
    return rect + text(x + width / 2, baseline, label, size, face, ink, anchor="middle"), width


def chip_row(x, y, labels, max_width, gap=8, **style):
    svg, cursor = "", x
    for label in labels:
        part, width = chip(cursor, y, label, **style)
        svg += part
        cursor += width + gap
    if cursor - gap - x > max_width + 0.5:
        raise ValueError(f"chips {labels} need {cursor - gap - x:.0f}px, {max_width}px allowed")
    return svg


def chip_flow(x, y, labels, max_width, highlight=(), gap=10, row_gap=12, h=38, size=17):
    """Chips that wrap onto new rows; returns (svg, height)."""
    svg, cx, cy = "", x, y
    for label in labels:
        width = faces()["sg5"].width(label, size) + 36
        if cx > x and cx + width > x + max_width:
            cx, cy = x, cy + h + row_gap
        if label in highlight:
            part, width = chip(cx, cy, label, size, h, fill=C, stroke=None, ink=PALETTE["white"], face="sg7", pad=18)
        else:
            part, width = chip(cx, cy, label, size, h, fill=PALETTE["white"], stroke=B, ink=B, pad=18)
        svg += part
        cx += width + gap
    return svg, cy + h - y


ICONS = {
    "briefcase": '<rect x="3.5" y="7.5" width="17" height="12" rx="2"/><path d="M9 7.5V5h6v2.5M3.5 12.5h17"/>',
    "people": '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 5.2a3 3 0 0 1 0 5.6M18 14.4c1.9.8 3 2.9 3 5.6"/>',
    "network": '<circle cx="12" cy="5" r="2.2"/><circle cx="5" cy="18" r="2.2"/><circle cx="19" cy="18" r="2.2"/><path d="M11 7l-5 9M13 7l5 9M7.2 18h9.6"/>',
    "shield": '<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    "coin": '<circle cx="12" cy="12" r="9"/><path d="M15 9.2a3.6 3.6 0 1 0 0 5.6M7.5 11h5.5M7.5 13.2h5.5"/>',
    "timer": '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 13.5V9.5M10 2.5h4M12 2.5V6M18.5 6.5l1.5-1.5"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "spark": '<path d="M12 2.5l2.2 6.6 6.8 2.4-6.8 2.4L12 20.5l-2.2-6.6L3 11.5l6.8-2.4z"/>',
    "arrow": '<path d="M7 17L17 7M9 7h8v8"/>',
    "download": '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>',
    "mail": '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3.5 7l8.5 6 8.5-6"/>',
    "lock": '<rect x="5.5" y="10.5" width="13" height="10" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    "doc": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
}


def icon(name, x, y, size, color, width=2):
    scale = size / 24
    return (
        f'<g transform="translate({x:g} {y:g}) scale({scale:g})" fill="none" stroke="{color}" '
        f'stroke-width="{width / scale:.3g}" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>'
    )


def pulse_dot(cx, cy, r, color):
    return (
        f'<circle class="pulse" cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{color}"/>'
        f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{color}"/>'
    )


def rise(delay, body):
    return f'<g class="rise" style="animation-delay:{delay:.2f}s">{body}</g>'


MOTION_CSS = (
    "@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}"
    ".rise{animation:rise .6s cubic-bezier(.2,.7,.2,1) both}"
    "@keyframes pulse{from{transform:scale(1);opacity:.75}to{transform:scale(2.8);opacity:0}}"
    ".pulse{transform-box:fill-box;transform-origin:center;animation:pulse 1.8s ease-out infinite}"
    "@keyframes float{50%{transform:translateY(-6px)}}"
    ".float{animation:float 4.5s ease-in-out infinite}"
    "@keyframes grow{from{transform:scaleX(0)}}"
    ".grow{transform-box:fill-box;transform-origin:left center;animation:grow 1.1s cubic-bezier(.2,.7,.2,1) both}"
    "@keyframes dash{to{stroke-dashoffset:-20}}"
    ".flow{animation:dash 1.1s linear infinite}"
    "@keyframes spin{to{transform:rotate(360deg)}}"
    "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
)


def document(title, height, body, width=W, css=""):
    used = [name for name in faces() if f'class="{name}' in body]
    fonts = "".join(face_css(name) for name in used)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
        f'width="{width:g}" height="{height:g}" role="img" aria-labelledby="title">'
        f'<title id="title">{escape(title)}</title>'
        f"<style>{fonts}{MOTION_CSS}{css}</style>{body}</svg>"
    )


def panel(height, fill, width=W, radius=28):
    return f'<rect width="{width:g}" height="{height:g}" rx="{radius}" fill="{fill}"/>'


# ---------------------------------------------------------------- hero

HERO = {
    "kicker": "GENAI ENGINEER  ·  ANGERS, FRANCE",
    "hello": "Hello,",
    "name": "Mounir DABIRE",
    "tagline": "Agents IA et RAG, de l’idée à la production.",
    "status": "Disponible immédiatement",
    "chips": [("RAG", 520, 92, 0.0), ("MCP", 790, 226, 1.4), ("Agents IA", 506, 318, 2.6)],
}


def portrait_data():
    return base64.b64encode(PORTRAIT.read_bytes()).decode()


def hero():
    h, cx, cy = 420, 708, 210
    left = (
        text(56, 96, HERO["kicker"], 15, "sg7", B, spacing=2.5, max_width=440)
        + text(52, 188, HERO["hello"], 108, "is", C)
        + text(56, 258, HERO["name"], 60, "sg7", B, max_width=470)
        + text(56, 302, HERO["tagline"], 22, "sg5", B, max_width=470)
    )
    status_w = faces()["sg7"].width(HERO["status"], 17) + 66
    status = (
        f'<rect x="56" y="330" width="{status_w:.1f}" height="46" rx="23" fill="{B}"/>'
        + pulse_dot(82, 353, 6, P)
        + text(100, 359, HERO["status"], 17, "sg7", P)
    )
    orbit = (
        f'<g style="transform-origin:{cx}px {cy}px;animation:spin 90s linear infinite">'
        f'<circle cx="{cx}" cy="{cy}" r="186" fill="none" stroke="{B}" stroke-opacity=".35" '
        f'stroke-width="2" stroke-dasharray="2 10" stroke-linecap="round"/>'
        f'<circle cx="{cx}" cy="{cy - 186}" r="7" fill="{C}"/>'
        f'<circle cx="{cx + 161}" cy="{cy + 93}" r="5" fill="{B}"/>'
        f'<circle cx="{cx - 161}" cy="{cy + 93}" r="9" fill="{CR}"/></g>'
    )
    frame = (
        f'<rect x="574" y="46" width="268" height="328" rx="26" fill="{C}"/>'
        f'<clipPath id="face"><rect x="588" y="60" width="240" height="300" rx="16"/></clipPath>'
        f'<image href="data:image/webp;base64,{portrait_data()}" x="588" y="60" width="240" height="300" '
        f'preserveAspectRatio="xMidYMid slice" clip-path="url(#face)"/>'
    )
    chips = ""
    for label, x, y, delay in HERO["chips"]:
        part, _ = chip(x, y, label, 16, 36, fill=CR, stroke=B, ink=B, face="sg7", pad=16)
        chips += f'<g class="float" style="animation-delay:-{delay}s">{part}</g>'
    body = panel(h, P) + orbit + rise(0, left) + rise(0.15, status) + frame + chips
    title = f"Hello, je suis {HERO['name']}, GenAI Engineer à Angers. {HERO['tagline']} {HERO['status']}."
    return document(title, h, body)


# ---------------------------------------------------------------- buttons

BUTTONS = {
    "btn-portfolio": ("Voir mon portfolio", "arrow", True),
    "btn-linkedin": ("LinkedIn", "arrow", False),
    "btn-cv": ("CV en PDF", "download", False),
    "btn-email": ("M’écrire", "mail", False),
}


def button(label, icon_name, primary):
    size, h, pad, icon_size = 17, 48, 24, 18
    width = pad + faces()["sg7"].width(label, size) + 10 + icon_size + pad
    if primary:
        frame, ink = f'<rect width="{width:.1f}" height="{h}" rx="24" fill="{C}"/>', PALETTE["white"]
    else:
        frame = f'<rect x="1" y="1" width="{width - 2:.1f}" height="{h - 2}" rx="23" fill="{CR}" stroke="{B}" stroke-width="2"/>'
        ink = B
    body = frame + text(pad, 30, label, size, "sg7", ink) + icon(icon_name, width - pad - icon_size, 15, icon_size, ink, 2.2)
    return document(label, h, body, width=round(width, 1))


# ---------------------------------------------------------------- figures

FIGURES = [
    ("briefcase", "3", "postes", "à l’ESSCA, du stage", "au poste de Développeur IA"),
    ("people", "5", "développeurs", "menés à distance comme", "Tech Lead bénévole"),
    ("network", "43", "membres", "dont 15 mentors depuis le", "lancement d’Alumni LSNB"),
    ("shield", "645", "tests", "automatisés sur l’API", "d’Alumni LSNB"),
    ("coin", "< 2 €", "par an", "de coût IA pour un job LLM", "hebdomadaire en production"),
    ("timer", "8,8 h", "contre 60 h", "pour un banc LongMemEval", "complet sur UrdWell"),
]


def figure_tile(x, y, w, h, figure):
    icon_name, big, unit, line1, line2 = figure
    big_w = faces()["sg7"].width(big, 64)
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="20" fill="{PALETTE["night"]}"/>'
        + icon(icon_name, x + w - 56, y + 26, 30, P, 2)
        + text(x + 28, y + 76, big, 64, "sg7", P, max_width=w - 110)
        + text(x + 28 + big_w + 10, y + 76, unit, 24, "sg7", P, max_width=w - 102 - big_w)
        + text(x + 28, y + 110, line1, 20, "sg5", CR, max_width=w - 50)
        + text(x + 28, y + 136, line2, 20, "sg5", CR, max_width=w - 50)
    )


def figures():
    pad, gap, tile_h = 36, 20, 162
    tile_w = (W - 2 * pad - gap) / 2
    rows = (len(FIGURES) + 1) // 2
    h = 2 * pad + rows * tile_h + (rows - 1) * gap
    tiles = ""
    for i, figure in enumerate(FIGURES):
        x = pad + (i % 2) * (tile_w + gap)
        y = pad + (i // 2) * (tile_h + gap)
        tiles += rise(0.08 * i, figure_tile(x, y, tile_w, tile_h, figure))
    title = "En chiffres : " + " ; ".join(f"{big} {unit} {l1} {l2}" for _, big, unit, l1, l2 in FIGURES)
    return document(title, h, panel(h, B) + tiles)


# ---------------------------------------------------------------- now

NOW_STAMP = "MIS À JOUR · NOV. 2026"
NOW = [
    ("live", "Tech Lead bénévole · Alumni LSNB",
     "Je mène 5 développeurs à distance ; la plateforme de mentorat des anciens du Lycée Scientifique National de Bobo-Dioulasso tourne en production."),
    ("search", "Ouvert à mon prochain poste",
     "GenAI Engineer ou Ingénieur IA : disponible immédiatement, mobile dans toute la France."),
    ("spark", "J’explore d’autres directions",
     "Des portfolios jouables : une planète 3D (Three.js + Rust/WebAssembly) et une ville en pixel art dessinée en code."),
]


def now_row(y, row):
    kind, title, desc = row
    badge = f'<circle cx="68" cy="{y + 36}" r="26" fill="{CR}"/>'
    if kind == "live":
        mark = pulse_dot(68, y + 36, 8, PALETTE["ember"])
    else:
        mark = icon(kind, 56, y + 24, 24, C, 2.2)
    return (
        badge + mark
        + text(116, y + 30, title, 24, "sg7", PALETTE["white"], max_width=720)
        + paragraph(116, y + 62, desc, 19, 720, 27, 2, fill=CR)
    )


def now():
    pad, row_h = 64, 130
    h = pad + len(NOW) * row_h + 16
    body = panel(h, C) + text(W - 40, 40, NOW_STAMP, 13, "sg7", P, anchor="end", spacing=2)
    for i, row in enumerate(NOW):
        y = pad + i * row_h
        if i:
            body += f'<path d="M116 {y - 22}H840" stroke="{CR}" stroke-opacity=".25"/>'
        body += rise(0.1 * i, now_row(y, row))
    title = "En ce moment : " + " ".join(f"{t}. {d}" for _, t, d in NOW)
    return document(title, h, body)


# ---------------------------------------------------------------- project cards


@dataclass(frozen=True)
class Card:
    slug: str
    kicker: str
    title: str
    desc: str
    chips: tuple
    bg: str
    ink: str
    accent: str
    soft: str


CARDS = {
    "esscabot": Card("esscabot", "PRO  ·  ESSCA  ·  2025 → 2026", "L’ESSCABOT",
                     "L’assistant pédagogique IA de l’ESSCA : conçu en PFE, mis en production, puis maintenu comme Développeur IA.",
                     ("FastAPI", "React · TS", "Azure", "LiveKit"), CR, B, C, PALETTE["sand"]),
    "lsnb": Card("lsnb", "BÉNÉVOLE  ·  TECH LEAD  ·  DEPUIS SEPT. 2026", "Alumni LSNB",
                 "La plateforme de mentorat des anciens élèves du LSNB (Burkina Faso), en production dès sa première semaine.",
                 ("React 19", "Supabase", "Fastify", "OpenAI"), C, PALETTE["white"], P, CR),
    "urdwell": Card("urdwell", "OPEN SOURCE  ·  MCP  ·  JUIN 2026", "UrdWell",
                    "Un serveur MCP qui donne à Claude Code, Codex et Gemini CLI une mémoire d’une session à l’autre.",
                    ("Python", "MCP", "ONNX", "Parquet"), CR, B, C, PALETTE["sand"]),
    "hindsight": Card("hindsight", "OPEN SOURCE  ·  AGENTS  ·  AOÛT 2026", "HindSight",
                      "Juger une décision d’agent IA avec ce qu’il pouvait savoir à cet instant : faits bi-temporels, audit en lecture seule.",
                      ("FastAPI", "CockroachDB", "Bedrock", "MCP"), B, CR, P, CR),
}
CARD_H = 300


def card_left(card):
    kicker_ink = card.accent if card.bg != CR else C
    return (
        text(40, 62, card.kicker, 13, "sg7", kicker_ink, spacing=1.8, max_width=360)
        + text(38, 112, card.title, 42, "sg7", card.ink, max_width=360)
        + paragraph(40, 148, card.desc, 18, 350, 26, 3, fill=card.ink)
        + chip_row(40, 236, card.chips, 380, size=14, h=30, stroke=card.ink, ink=card.ink)
    )


def esscabot_visual(card):
    sand, white = card.soft, PALETTE["white"]
    source = (
        f'<rect x="440" y="72" width="96" height="84" rx="16" fill="{sand}"/>'
        + icon("doc", 474, 82, 28, B, 2)
        + text(488, 132, "Cours", 14, "sg7", B, anchor="middle")
        + text(488, 148, "LMS", 14, "sg7", B, anchor="middle")
    )
    flows = (
        f'<path class="flow" d="M538 114H582" stroke="{C}" stroke-width="2.5" stroke-dasharray="4 6" fill="none"/>'
        + "".join(
            f'<path class="flow" d="M684 114C704 114 704 {y} 724 {y}" stroke="{C}" stroke-width="2.5" '
            f'stroke-dasharray="4 6" fill="none"/>' for y in (68, 114, 160)
        )
    )
    rag = (
        f'<circle cx="634" cy="114" r="50" fill="{C}"/>'
        + text(634, 114, "RAG", 24, "sg7", white, anchor="middle")
        + text(634, 134, "vectoriel", 13, "sg5", CR, anchor="middle")
        + text(634, 186, "Azure AI Search", 13, "sg7", B, anchor="middle")
    )
    bots = "".join(
        f'<rect x="726" y="{y - 18}" width="114" height="36" rx="18" fill="{white}" stroke="{B}" stroke-width="1.5"/>'
        + text(783, y + 5, f"Assistant {name}", 14, "sg5", B, anchor="middle")
        for y, name in ((68, "A"), (114, "B"), (160, "C"))
    )
    access = (
        icon("lock", 440, 211, 22, C, 2)
        + chip_row(470, 207, ("enseignants", "étudiants", "collaborateurs"), 370, size=13, h=28, fill=white, stroke=B, ink=B, pad=12)
        + text(440, 262, "3 profils d’accès · Microsoft Graph + Azure AD", 13, "sg5", B, max_width=400)
    )
    return source + flows + rag + bots + access


LSNB_STATS = [("43", "membres"), ("15", "mentors"), ("34", "PR fusionnées"),
              ("45", "migrations SQL"), ("645", "tests API"), ("28/28", "tables en RLS")]


def lsnb_visual(card):
    gap, tile_w, tile_h = 12, (400 - 24) / 3, 94
    svg = ""
    for i, (big, label) in enumerate(LSNB_STATS):
        x = 440 + (i % 3) * (tile_w + gap)
        y = 52 + (i // 3) * (tile_h + gap)
        svg += rise(0.08 * i, (
            f'<rect x="{x:.1f}" y="{y}" width="{tile_w:.1f}" height="{tile_h}" rx="14" fill="{PALETTE["white"]}" fill-opacity=".1"/>'
            + text(x + 16, y + 46, big, 32, "sg7", P, max_width=tile_w - 24)
            + text(x + 16, y + 74, label, 14, "sg5", CR, max_width=tile_w - 24)
        ))
    return svg + text(440, 268, "Au 28 novembre 2026", 13, "sg5", CR, max_width=400)


URDWELL_BARS = [
    ("Rappel top-1 · 419 questions LongMemEval", 0.60, [("Vectoriel seul", 0.55, "0,55", False), ("Hybride BM25 + RRF", 0.60, "0,60", True)]),
    ("Durée d’un banc complet", 60, [("Avant", 60, "60 h", False), ("Index réutilisés", 8.8, "8,8 h", True)]),
]


def bar_group(y, group):
    title, top, bars = group
    svg = text(440, y, title, 14, "sg7", B, max_width=400)
    for i, (label, value, shown, best) in enumerate(bars):
        by = y + 16 + i * 36
        length = 200 * value / top
        fill = C if best else B
        opacity = "" if best else ' fill-opacity=".28"'
        svg += (
            text(574, by + 18, label, 13, "sg5", B, anchor="end", max_width=134)
            + f'<rect class="grow" x="584" y="{by}" width="{length:.1f}" height="26" rx="8" fill="{fill}"{opacity} '
            f'style="animation-delay:{0.2 + 0.15 * i:.2f}s"/>'
            + text(584 + length + 10, by + 19, shown, 17, "sg7", C if best else B)
        )
    return svg


def urdwell_visual(card):
    return bar_group(66, URDWELL_BARS[0]) + bar_group(176, URDWELL_BARS[1])


HINDSIGHT_STATS = [("35", "scénarios de test"), ("7", "familles de verdict"), ("8,5 s", "par audit complet")]


def hindsight_visual(card):
    days = [(470, "1 juil."), (560, "2 juil."), (650, "3 juil."), (740, "4 juil."), (830, "5 juil.")]
    timeline = (
        f'<path d="M452 76V68H560V76" fill="none" stroke="{P}" stroke-width="2" stroke-linejoin="round"/>'
        + text(450, 60, "Ce que l’agent pouvait savoir", 13, "sg7", P, max_width=260)
        + f'<path d="M450 110H836" stroke="{CR}" stroke-opacity=".5" stroke-width="2"/>'
        + "".join(text(x, 136, label, 12, "sg5", CR, anchor="middle") for x, label in days)
        + f'<circle cx="560" cy="110" r="8" fill="{CR}"/>' + text(560, 92, "Facture", 13, "sg7", CR, anchor="middle")
        + f'<path d="M650 101l9 9-9 9-9-9z" fill="{P}"/>' + text(650, 92, "Tarif rétroactif", 13, "sg7", P, anchor="middle")
    )
    verdict, _ = chip(450, 152, "Verdict : erreur non connaissable", 15, 34, fill=CR, stroke=None, ink=B, face="sg7", pad=16)
    stats = "".join(
        text(450 + i * 132, 236, big, 30, "sg7", P) + text(450 + i * 132, 258, label, 13, "sg5", CR, max_width=124)
        for i, (big, label) in enumerate(HINDSIGHT_STATS)
    )
    return timeline + verdict + stats


VISUALS = {"esscabot": esscabot_visual, "lsnb": lsnb_visual, "urdwell": urdwell_visual, "hindsight": hindsight_visual}
CARD_TITLES = {
    "esscabot": "L’ESSCABOT : contenus des cours indexés dans Azure AI Search, RAG vectoriel, plusieurs assistants, 3 profils d’accès.",
    "lsnb": "Alumni LSNB : 43 membres, 15 mentors, 34 pull requests fusionnées, 45 migrations SQL, 645 tests API, RLS sur 28 tables sur 28.",
    "urdwell": "UrdWell : rappel top-1 de 0,55 à 0,60 sur 419 questions LongMemEval, banc complet de 60 h à 8,8 h.",
    "hindsight": "HindSight : 35 scénarios de test, 7 familles de verdict, audit complet en 8,5 secondes.",
}


def project_card(slug):
    card = CARDS[slug]
    body = panel(CARD_H, card.bg) + card_left(card) + VISUALS[slug](card)
    return document(CARD_TITLES[slug], CARD_H, body)


# ---------------------------------------------------------------- journey

JOURNEY = [
    ("2020", "Ouagadougou", "CPGE La Salle"),
    ("2022", "Angers", "ESAIP · Big Data"),
    ("2023", "Kaunas", "Erasmus · KTU"),
    ("2024", "Burkina Faso", "Data · Moov Africa"),
    ("2024–25", "Ravensburg", "Erasmus · RWU"),
    ("2025–26", "ESSCA, Angers", "Stage → PFE → Dév. IA"),
    ("2026 →", "À distance", "Tech Lead Alumni LSNB"),
    ("Demain", "Votre équipe ?", "GenAI Engineer"),
]
ROW_X = (120, 320, 520, 720)
ROW_Y = (110, 310)
ROUTE = f"M{ROW_X[0]} {ROW_Y[0]}H{ROW_X[-1]}A100 100 0 0 1 {ROW_X[-1]} {ROW_Y[1]}H{ROW_X[1]}"


def stop_position(i):
    row, col = divmod(i, 4)
    return (ROW_X[col] if row == 0 else ROW_X[3 - col]), ROW_Y[row]


def stop(i, step):
    year, place, role = step
    x, y = stop_position(i)
    last, current = i == len(JOURNEY) - 1, i == len(JOURNEY) - 2
    if last:
        dot = f'<circle cx="{x}" cy="{y}" r="11" fill="{CR}" stroke="{B}" stroke-width="2.5" stroke-dasharray="3 4"/>'
    elif current:
        dot = pulse_dot(x, y, 11, PALETTE["ember"])
    else:
        dot = f'<circle cx="{x}" cy="{y}" r="11" fill="{C}" stroke="{CR}" stroke-width="4"/>'
    return (
        dot
        + text(x, y - 26, year, 20, "sg7", C, anchor="middle", max_width=180)
        + text(x, y + 40, place, 19, "sg7", B, anchor="middle", max_width=184)
        + text(x, y + 64, role, 16, "sg5", B, anchor="middle", max_width=184)
    )


def journey():
    h = 410
    route = (
        f'<path d="{ROUTE}" fill="none" stroke="{B}" stroke-opacity=".45" stroke-width="3"/>'
        f'<path d="M{ROW_X[1]} {ROW_Y[1]}H{ROW_X[0]}" fill="none" stroke="{B}" stroke-opacity=".45" '
        f'stroke-width="3" stroke-dasharray="2 9" stroke-linecap="round"/>'
    )
    traveler = (
        f'<circle r="6" fill="{P}" stroke="{B}" stroke-width="2" '
        f"style=\"offset-path:path('{ROUTE}');animation:travel 12s cubic-bezier(.45,0,.55,1) infinite\"/>"
    )
    stops = "".join(rise(0.07 * i, stop(i, step)) for i, step in enumerate(JOURNEY))
    css = "@keyframes travel{from{offset-distance:0%}to{offset-distance:100%}}"
    title = "Mon parcours : " + " ; ".join(f"{y}, {p} : {r}" for y, p, r in JOURNEY)
    return document(title, h, panel(h, CR) + route + traveler + stops, css=css)


# ---------------------------------------------------------------- toolbox

TOOLBOX = [
    ("IA GÉNÉRATIVE", ["Agents IA", "Tool calling", "Multi-agents", "MCP / FastMCP", "RAG", "Recherche hybride BM25 + RRF",
                       "Embeddings", "LLM-as-a-judge", "Guardrails", "Voix temps réel"]),
    ("MODÈLES ET API", ["OpenAI", "Claude", "Gemini", "Mistral AI", "Hugging Face", "Ollama", "ElevenLabs", "Deepgram"]),
    ("DATA", ["Data Lakehouse", "Batch & streaming", "Spark", "Kafka", "Hadoop", "Parquet", "CockroachDB", "Power BI"]),
]
TOOLBOX_HIGHLIGHT = ("Agents IA", "RAG", "MCP / FastMCP")


def toolbox():
    pad, y, body = 40, 40, ""
    for label, items in TOOLBOX:
        body += text(pad, y + 14, label, 14, "sg7", C, spacing=2)
        chips, height = chip_flow(pad, y + 30, items, W - 2 * pad, TOOLBOX_HIGHLIGHT)
        body += chips
        y += 30 + height + 34
    h = y - 34 + pad
    title = "Boîte à outils : " + " ; ".join(f"{label.capitalize()} : {', '.join(items)}" for label, items in TOOLBOX)
    return document(title, h, panel(h, CR) + body)


# ---------------------------------------------------------------- build


def assets():
    built = {"hero": hero(), "figures": figures(), "now": now(), "journey": journey(), "toolbox": toolbox()}
    built.update({f"card-{slug}": project_card(slug) for slug in CARDS})
    built.update({name: button(*spec) for name, spec in BUTTONS.items()})
    return built


def main():
    OUT.mkdir(exist_ok=True)
    for name, svg in assets().items():
        path = OUT / f"{name}.svg"
        path.write_text(svg, encoding="utf-8")
        print(f"{path.relative_to(ROOT)}  {len(svg.encode()) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
