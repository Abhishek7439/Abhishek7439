#!/usr/bin/env python3
"""
Render the profile README's cards as animated SVGs into cards/.

Design: "Three Worlds" (paper, ink, and one colour per world: BUILD blue,
BRAND red, LEARN yellow; Instrument Serif, Geist, Geist Mono).

Every card is a standalone SVG shown through <img>, so it can only use what GitHub
allows there: inline CSS animations, SMIL and fonts embedded as data URIs (no JS,
no external requests). Fonts are subset WOFFs in fonts/ (SIL OFL).

Live numbers come from the GitHub snapshots in data/.

Run by .github/workflows/update-profile-art.yml after fetch_contributions.py.
"""
import base64
import datetime
import hashlib
import json
import math
import os
import re
from html import escape
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DATA = os.path.join(ROOT, "data", "contributions.json")
OUT = os.path.join(ROOT, "cards")
FONTS = os.path.join(ROOT, "fonts")
_PHOTO_HASH_FILE = os.path.join(ROOT, "data", "me_photo.hash")

# ---- brand tokens -----------------------------------------------------------
# The three "world" colours are theme-independent -- the same ink whether they
# sit on paper (light) or on a dark panel.
TECH = "#2f55ff"
STUDIO = "#ef3b2d"
LEARN = "#ffc81a"
# Second tile row ("the numbers") uses a cooler trio so it reads as its own band.
TEAL = "#0d9488"
INDIGO = "#4338ca"
VIOLET = "#7c3aed"
W = 880  # full card width, GitHub's README column at 100%

# Paper (light) + dark palettes. apply_theme() swaps the globals the cards read
# (PAPER, INK, ...), so every theme-aware card is rendered twice -- foo.svg for
# light and foo-dark.svg for dark -- then served through <picture> in the README.
PALETTES = {
    "light": {
        "PAPER": "#f3f3f1", "PAPER_DEEP": "#e2e2de", "INK": "#111111",
        "INK_SOFT": "#3a3a3c", "MUTED": "#6e6e73", "RULE": "#dcdcd7",
        "BAR_PARTIAL": "#c9c9c4",
        "RED": ["#e2e2de", "#ffd0c4", "#ff8b70", "#eb492b", "#b92410"],
    },
    "dark": {
        "PAPER": "#161b22", "PAPER_DEEP": "#21262d", "INK": "#e6edf3",
        "INK_SOFT": "#adbac7", "MUTED": "#8b949e", "RULE": "#30363d",
        "BAR_PARTIAL": "#30363d",
        "RED": ["#21262d", "#5c1a0a", "#8b2a0f", "#c43a1a", "#ff8060"],
    },
}
THEME = "light"
SUFFIX = ""  # appended to every filename write() makes ("" = light, "-dark" = dark)


def apply_theme(theme):
    """Point the palette globals the cards read at the chosen theme."""
    global PAPER, PAPER_DEEP, INK, INK_SOFT, MUTED, RULE, BAR_PARTIAL, RED, THEME
    p = PALETTES[theme]
    PAPER, PAPER_DEEP, INK = p["PAPER"], p["PAPER_DEEP"], p["INK"]
    INK_SOFT, MUTED, RULE = p["INK_SOFT"], p["MUTED"], p["RULE"]
    BAR_PARTIAL, RED = p["BAR_PARTIAL"], p["RED"]
    THEME = theme


apply_theme("light")

SERIF = "'Instrument Serif', Georgia, serif"
SANS = "Geist, system-ui, -apple-system, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, monospace"

FONT_FILES = {
    "serif": ("Instrument Serif", "normal", 400, "serif-400.woff"),
    "serif-i": ("Instrument Serif", "italic", 400, "serif-italic.woff"),
    "sans": ("Geist", "normal", 400, "geist-400.woff"),
    "sans-b": ("Geist", "normal", 600, "geist-600.woff"),
    "mono": ("Geist Mono", "normal", 400, "geistmono-400.woff"),
}

BASE_CSS = """
@keyframes rise{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}
@keyframes pop{0%{opacity:0;transform:scale(.3)}70%{opacity:1;transform:scale(1.15)}100%{opacity:1;transform:none}}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
@keyframes nudge{0%,100%{transform:none}50%{transform:translateX(4px)}}
@keyframes nudgeup{0%,100%{transform:none}50%{transform:translate(3px,-3px)}}
.r{opacity:0;animation:rise .8s cubic-bezier(.2,.7,.2,1) both;transform-box:fill-box}
.f{opacity:0;animation:fade .9s ease-out both}
.g{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:grow .8s cubic-bezier(.2,.7,.2,1) both}
.p{opacity:0;transform-box:fill-box;transform-origin:center;animation:pop .4s ease-out both}
.live{animation:pulse 1.6s ease-in-out infinite}
.n{transform-box:fill-box;animation:nudge 1.8s ease-in-out infinite}
.nu{transform-box:fill-box;animation:nudgeup 1.8s ease-in-out infinite}
@keyframes tilein{0%{opacity:0;transform:translateY(90px) scale(.6) rotate(-9deg)}55%{opacity:1;transform:translateY(-10px) scale(1.05) rotate(2deg)}75%{transform:translateY(3px) scale(.98) rotate(-.8deg)}90%{transform:translateY(-1px) scale(1.01) rotate(.2deg)}100%{opacity:1;transform:none}}
@keyframes slidein{from{opacity:0;transform:translateX(-26px)}to{opacity:1;transform:none}}
@keyframes arrowin{0%{opacity:0;transform:translateX(-30px)}60%{opacity:1;transform:translateX(6px)}100%{opacity:1;transform:none}}
@keyframes roll{from{transform:translateY(60px)}to{transform:none}}
@keyframes sheen{0%{transform:translateX(-260px) skewX(-20deg)}22%,100%{transform:translateX(420px) skewX(-20deg)}}
@keyframes ring{0%{opacity:.55;transform:scale(.25)}100%{opacity:0;transform:scale(2.6)}}
.ti{opacity:0;transform-box:fill-box;transform-origin:50% 60%;animation:tilein 1.1s cubic-bezier(.2,.8,.2,1) both}
.sl{opacity:0;transform-box:fill-box;animation:slidein .6s cubic-bezier(.2,.7,.2,1) both}
.ai{opacity:0;transform-box:fill-box;animation:arrowin .7s cubic-bezier(.2,.7,.2,1) both}
.ro{transform-box:fill-box;animation:roll .8s cubic-bezier(.15,.8,.2,1) both}
.sh{animation:sheen 5s ease-in-out infinite}
.rg{opacity:0;transform-box:fill-box;transform-origin:center;animation:ring 3.4s ease-out infinite}
@media (prefers-reduced-motion: reduce){.r,.f,.g,.p,.live,.n,.nu,.ti,.sl,.ai,.ro,.rg{animation:none!important;opacity:1!important;transform:none!important}.sh,.rg{display:none}}
"""


def font_face(keys):
    out = []
    for k in keys:
        fam, style, weight, fn = FONT_FILES[k]
        b64 = base64.b64encode(open(os.path.join(FONTS, fn), "rb").read()).decode()
        out.append(
            f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{weight};"
            f"src:url(data:font/woff;base64,{b64}) format('woff')}}"
        )
    return "".join(out)


GAP = 12          # gap between cards, baked into the SVGs (GitHub's own spacing is uneven)
BOTTOM = 12       # bottom padding per row, matching GAP
COL = W / 3       # each card in a row of three is exactly a third of the column


def svg(w, h, body, fonts, label, extra_css="", left=0, right=0, bottom=BOTTOM):
    """Card of w x h drawn at x=left inside a transparent canvas, padded so rows tile exactly."""
    if left:
        body = f'<g transform="translate({left:.3f} 0)">{body}</g>'
    w, h = w + left + right, h + bottom
    css = font_face(fonts) + BASE_CSS + extra_css
    if os.environ.get("STATIC"):  # preview: show every animation at its end state
        css += ".r,.f,.g,.p,.live,.n,.nu,.ti,.sl,.ai,.ro{animation:none!important;opacity:1!important;transform:none!important}.sh,.rg{display:none}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}" height="{h}" viewBox="0 0 {w:.3f} {h}" '
        f'role="img" aria-label="{escape(label)}"><title>{escape(label)}</title>'
        f"<style>{css}</style>{body}</svg>"
    )


def write(name, content):
    os.makedirs(OUT, exist_ok=True)
    root, ext = os.path.splitext(name)
    name = f"{root}{SUFFIX}{ext}"
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"wrote cards/{name} ({len(content) // 1024} KB)")


def d(s):  # animation delay attribute
    return f'style="animation-delay:{s:.2f}s"'


def wrap(text, n):
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > n:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line] if line else lines


def text_lines(x, y, lines, lh, attrs):
    return "".join(
        f'<text x="{x}" y="{y + i * lh}" {attrs}>{escape(l)}</text>' for i, l in enumerate(lines)
    )


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def duotone_webp(path, w, h, dark_hex, light_hex, scale=2, quality=80):
    """Map a photo onto a two-colour (duotone) ramp and return base64 WebP.

    Shadows map to dark_hex and highlights to light_hex. Rendered at `scale`x for
    high-density displays.
    """
    from io import BytesIO
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(path).convert("RGB"))
    # Crop inside the frame baked into the portrait. The SVG supplies the corners.
    width, height = im.size
    inset_x, inset_y = round(width * .0125), round(height * .0125)
    im = im.crop((inset_x, inset_y, width - inset_x, height - inset_y))
    im = ImageOps.fit(im, (round(w * scale), round(h * scale)), Image.Resampling.LANCZOS)
    g = ImageOps.autocontrast(ImageOps.grayscale(im), cutoff=2)
    duo = ImageOps.colorize(g, black=hex_rgb(dark_hex), white=hex_rgb(light_hex))
    buf = BytesIO()
    duo.save(buf, "WEBP", quality=quality, method=6)
    return base64.b64encode(buf.getvalue()).decode()


def _photo_changed() -> bool:
    """Return True if images/me.png hash differs from the cached hash (or no cache yet)."""
    photo_path = os.path.join(ROOT, "images", "me.png")
    if not os.path.exists(photo_path):
        return False
    h = hashlib.sha256(open(photo_path, "rb").read()).hexdigest()
    if os.path.exists(_PHOTO_HASH_FILE) and open(_PHOTO_HASH_FILE).read().strip() == h:
        return False
    open(_PHOTO_HASH_FILE, "w").write(h)
    return True


# ---- 1 · hero -----------------------------------------------------------------
def hero():
    h = 420
    PX, PY, PW, PH = 552, 44, 288, 332  # portrait panel on the right
    duo_dark, duo_light = ("#0d1117", "#e6edf3") if THEME == "dark" else ("#141414", "#f3f3f1")
    try:
        b64 = duotone_webp(os.path.join(ROOT, "images", "me.png"), PW, PH, duo_dark, duo_light)
        photo = (
            f'<clipPath id="pclip"><rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" rx="20"/></clipPath>'
            f'<image x="{PX}" y="{PY}" width="{PW}" height="{PH}" preserveAspectRatio="xMidYMid slice" '
            f'clip-path="url(#pclip)" href="data:image/webp;base64,{b64}"/>'
            f'<rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" rx="20" fill="none" '
            f'stroke="{RULE}" stroke-width="1"/>'
        )
    except Exception as e:                                  # no photo/Pillow: fall back to initials
        print(f"hero photo unavailable ({e}); using initials")
        photo = (
            f'<rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" rx="20" fill="{PAPER_DEEP}"/>'
            f'<text x="{PX + PW / 2}" y="{PY + PH / 2 + 30}" text-anchor="middle" '
            f'font-family="{SERIF}" font-style="italic" font-size="96" fill="{MUTED}">AK</text>'
        )
    body = f"""
<defs>
  <linearGradient id="shine" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="600" y2="0">
    <stop offset="0" stop-color="{INK}"/><stop offset=".42" stop-color="{INK}"/>
    <stop offset=".5" stop-color="#ff9a4d"/><stop offset=".58" stop-color="{INK}"/>
    <stop offset="1" stop-color="{INK}"/>
    <animateTransform attributeName="gradientTransform" type="translate" values="-600 0;600 0;600 0"
      keyTimes="0;.45;1" dur="7s" begin="1.6s" repeatCount="indefinite"/>
  </linearGradient>
</defs>
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<g class="f" {d(0)}>
  <rect class="live" x="48" y="49" width="8" height="8" rx="2" fill="{TECH}"/>
  <text x="66" y="57" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">AGENTIC AI DEVELOPER &amp; SOFTWARE ENGINEER</text>
</g>
<text class="r" {d(0.15)} x="44" y="190" font-family="{SERIF}" font-style="italic" font-size="104" letter-spacing="-2.5" fill="url(#shine)">Abhishek</text>
<text class="r" {d(0.3)} x="44" y="290" font-family="{SERIF}" font-style="italic" font-size="116" letter-spacing="-2.5" fill="url(#shine)">Kothe</text>
<g class="r" {d(0.55)}>
  {text_lines(48, 338, ["I build autonomous multi-agent AI systems", "and teach what I learn along the way."], 27, f'font-family="{SANS}" font-size="18" fill="{INK_SOFT}"')}
</g>
<g class="f" {d(0.8)}>
  <text x="48" y="396" font-family="{MONO}" font-size="13" fill="{INK}">github.com/Abhishek7439</text>
  <text class="nu" x="244" y="396" font-family="{MONO}" font-size="13" fill="{TECH}">&#8599;</text>
</g>
<g class="r" {d(0.4)}>
  {photo}
</g>
"""
    write("hero.svg", svg(W, h, body, ["serif", "serif-i", "sans", "mono"],
                          "Abhishek Kothe. Agentic AI Developer and Software Engineer. I build autonomous multi-agent AI systems and teach what I learn along the way."))


# ---- 2 · world tiles ----------------------------------------------------------
TILE_W, TILE_H = 880 / 3 - 8, 210  # 285.33: two 12px gaps across the row


def count_up(num, word, x, y, attrs, begin, dur=0.65, frames=8):
    """Number counts up from 0 with SMIL <set> frames (works inside <img>), easing out."""
    m = re.match(r"([\d.]+)(.*)", num)
    tail = f' <tspan font-style="italic">{escape(word)}</tspan>'
    if m is None or os.environ.get("STATIC"):
        return f'<text x="{x}" y="{y}" {attrs}>{escape(num)}{tail}</text>'
    val, suf = float(m.group(1)), m.group(2)
    dec = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
    out = []
    for i in range(frames + 1):
        e = 1 - (1 - i / frames) ** 3
        txt = num if i == frames else f"{val * e:.{dec}f}{suf}"
        on = begin + dur * i / frames
        off = "" if i == frames else f'<set attributeName="opacity" to="0" begin="{begin + dur * (i + 1) / frames:.3f}s"/>'
        out.append(f'<text x="{x}" y="{y}" {attrs} opacity="0">{escape(txt)}{tail}'
                   f'<set attributeName="opacity" to="1" begin="{on:.3f}s"/>{off}</text>')
    return "".join(out)


def tile(name, label, color, on, num, word, blurb, delay, pos):
    lines = wrap(blurb, 34)
    blurb_svg = "".join(
        f'<text class="r" {d(delay + 0.75 + i * 0.1)} x="24" y="{150 + i * 20}" font-family="{SANS}" '
        f'font-size="14" fill="{on}" opacity=".92">{escape(l)}</text>'
        for i, l in enumerate(lines)
    )
    body = f"""
<defs>
  <clipPath id="card"><rect width="{TILE_W}" height="{TILE_H}" rx="14"/></clipPath>
  <clipPath id="slot"><rect x="0" y="62" width="{TILE_W}" height="62"/></clipPath>
  <linearGradient id="gl" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>
    <stop offset=".5" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
</defs>
<g class="ti" {d(delay)}>
  <g clip-path="url(#card)">
    <rect width="{TILE_W}" height="{TILE_H}" fill="{color}"/>
    <circle class="rg" {d(delay + 0.5)} cx="{TILE_W - 40}" cy="{TILE_H - 40}" r="60" fill="none" stroke="{on}" stroke-opacity=".5" stroke-width="2"/>
    <circle class="rg" {d(delay + 2.2)} cx="{TILE_W - 40}" cy="{TILE_H - 40}" r="60" fill="none" stroke="{on}" stroke-opacity=".5" stroke-width="2"/>
    <rect class="sh" style="animation-delay:{delay + 1.4:.2f}s" x="0" y="-20" width="90" height="{TILE_H + 40}" fill="url(#gl)" transform="translate(-260 0)"/>
  </g>
  <text class="sl" {d(delay + 0.35)} x="24" y="38" font-family="{MONO}" font-size="12" letter-spacing="1.2" fill="{on}">{label}</text>
  <g class="ai" {d(delay + 0.5)}><text class="n" style="animation-delay:{delay + 1.3:.2f}s" x="250" y="38" font-family="{MONO}" font-size="14" fill="{on}">&#8594;</text></g>
  <g clip-path="url(#slot)"><g class="ro" {d(delay + 0.45)}>
    {count_up(num, word, 22, 112, f'font-family="{SERIF}" font-size="44" fill="{on}"', delay + 0.45)}
  </g></g>
  {blurb_svg}
</g>
"""
    write(f"{name}.svg", svg(TILE_W, TILE_H, body, ["serif", "serif-i", "sans", "mono"],
                             f"{label}: {num} {word}. {blurb}", left=4 * pos, right=8 - 4 * pos))


# ---- 3 · activity (monthly bars) ------------------------------------------------
def activity(data):
    h = 340
    monthly = data["monthly"]
    # A rolling year can touch 13 calendar months. Keep any leading partial
    # month that contributes to the headline total.
    if len(monthly) > 12 and monthly[0]["total"] == 0:
        monthly = monthly[1:]
    peak = max(month["total"] for month in monthly)
    top = math.log1p(max(1, peak))
    top_totals = sorted({month["total"] for month in monthly if month["total"]}, reverse=True)[:3]
    ranks = dict(zip(top_totals, ("1ST", "2ND", "3RD")))
    month_numbers = [month["month"][5:] for month in monthly]
    x0, x1, base, maxh, gap = 40, 600, 292, 140, 10
    bw = (x1 - x0 - gap * (len(monthly) - 1)) / len(monthly)
    bars = []
    for i, m in enumerate(monthly):
        is_current = i == len(monthly) - 1
        total = m["total"]
        rank = ranks.get(total)
        is_peak = rank == "1ST"
        band_color = None
        if total >= 50:
            # Use progressively stronger blues for each 50-contribution band.
            strength = 1 - .76 ** (total // 50 - 1)
            saturation = 46 + 34 * strength
            lightness = 67 - 12 * strength if THEME == "dark" else 44 + 5 * strength
            band_color = f"hsl(220, {saturation:.1f}%, {lightness:.1f}%)"
        accent = TECH if is_peak else band_color
        if rank == "3RD" and accent is None:
            accent = "#8b9fc5" if THEME == "dark" else "#526b9e"
        bh = max(4, round(math.log1p(total) / top * maxh))
        x = x0 + i * (bw + gap)
        fill = "url(#bargrad)" if is_current else (accent or INK)
        outline = f' stroke="{TECH}" stroke-width="2"' if is_current and is_peak else ""
        month = datetime.date.fromisoformat(m["month"] + "-01")
        label = month.strftime("%b '%y" if month_numbers.count(month_numbers[i]) > 1 else "%b")
        title = month.strftime("%B %Y")
        bars.append(
            f'<rect class="g" style="animation-delay:{.18 + i * .035:.2f}s" x="{x:.1f}" y="{base - bh}" '
            f'width="{bw:.1f}" height="{bh}" rx="4" fill="{fill}"{outline}><title>{title}: {m["total"]:,}</title></rect>'
            f'<text class="f" style="animation-delay:{.18 + i * .035:.2f}s" x="{x + bw / 2:.1f}" y="{base + 22}" '
            f'text-anchor="middle" font-family="{MONO}" font-size="11" fill="{MUTED}">{label}</text>'
        )
        count_color = "#ff7a3d" if is_current else (accent or MUTED)
        if is_current or rank or bh >= maxh / 2:
            bars.append(
                f'<text class="p" style="animation-delay:{.45 + i * .035:.2f}s" x="{x + bw / 2:.1f}" y="{base - bh - 10}" '
                f'text-anchor="middle" font-family="{MONO}" font-size="11" fill="{count_color}">{m["total"]:,}</text>'
            )
        if rank:
            bars.append(
                f'<text class="f" {d(.45 + i * .035)} x="{x + bw / 2:.1f}" y="{base + 40}" '
                f'text-anchor="middle" font-family="{MONO}" font-size="9" fill="{count_color}">{rank}</text>'
            )
    cs = data["current_streak"]["length"]
    ls = data["longest_streak"]["length"]
    streak_note = f"current streak, longest {ls}"
    recent_days = data["days"][-365:]
    active_days = sum(day["count"] > 0 for day in recent_days)
    total_days = len(recent_days)
    stats = [
        (f'{cs} <tspan font-style="italic">days</tspan>', streak_note),
        (f'{active_days}<tspan fill="#8e8e93"> / {total_days}</tspan>', "days with contributions"),
        (f'{data["best_day"]["count"]}', "on the busiest day"),
    ]
    side = []
    for i, (big, small) in enumerate(stats):
        y = 104 + i * 92
        side.append(
            f'<g class="r" {d(.12 + i * .08)}>'
            f'<text x="650" y="{y}" font-family="{SERIF}" font-size="40" fill="{INK}">{big}</text>'
            f'<text x="650" y="{y + 24}" font-family="{SANS}" font-size="13" fill="{MUTED}">{small}</text></g>'
        )
        if i < 2:
            side.append(f'<rect class="f" {d(.2)} x="650" y="{y + 44}" width="190" height="1" fill="{RULE}"/>')
    body = f"""
<defs>
  <linearGradient id="bargrad" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#ff7a3d"/>
    <stop offset="1" stop-color="#c41a0a"/>
  </linearGradient>
</defs>
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<text class="f" {d(0)} x="40" y="58" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">THE LAST 12 MONTHS ON GITHUB &#183; LOG SCALE</text>
<text class="r" {d(.08)} x="38" y="114" font-family="{SERIF}" font-size="52" fill="{INK}">{data["total_contributions"]:,} <tspan font-style="italic">contributions</tspan></text>
{''.join(bars)}
{''.join(side)}
"""
    write("activity.svg", svg(W, h, body, ["serif", "serif-i", "sans", "mono"],
                              f'{data["total_contributions"]:,} contributions in the last year, {cs}-day streak'))


# ---- 4 · repo cards -----------------------------------------------------------
REPO_W, REPO_H = 880 / 3 - 8, 176

def load_repos():
    path = os.path.join(ROOT, "data", "repos.json")
    with open(path, encoding="utf-8") as snapshot:
        return [(r["name"], r["display"], r["description"], r["language"], r["color"], r["stars"])
                for r in json.load(snapshot)]


def load_stats():
    path = os.path.join(ROOT, "data", "stats.json")
    with open(path, encoding="utf-8") as snapshot:
        return json.load(snapshot)


def stat_value(value):
    return str(value) if value is not None else "—"


def repo_card(i, name, display, desc, lang, color, stars):
    delay = .32 + i * .14
    right = REPO_W - 24
    footer = REPO_H - 24
    star_count = (
        f'<text x="{right}" y="{footer}" text-anchor="end" font-family="{MONO}" '
        f'font-size="12" fill="{MUTED}">&#9733; {stars:,}</text>'
        if stars else ""
    )
    body = f"""
<defs>
  <clipPath id="repo-frame"><rect width="{REPO_W}" height="{REPO_H}" rx="14"/></clipPath>
  <radialGradient id="repo-glow" cx="100%" cy="0%" r="75%">
    <stop stop-color="{color}" stop-opacity=".18"/>
    <stop offset="1" stop-color="{color}" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="repo-sheen">
    <stop stop-color="{color}" stop-opacity="0"/>
    <stop offset=".5" stop-color="{color}" stop-opacity=".20"/>
    <stop offset="1" stop-color="{color}" stop-opacity="0"/>
  </linearGradient>
</defs>
<rect width="{REPO_W}" height="{REPO_H}" rx="14" fill="{PAPER}"/>
<g clip-path="url(#repo-frame)">
  <rect width="{REPO_W}" height="{REPO_H}" fill="url(#repo-glow)"/>
  <rect class="sh" x="-170" y="0" width="130" height="{REPO_H}" fill="url(#repo-sheen)"
        style="animation-delay:{delay:.2f}s;animation-duration:3.4s;animation-iteration-count:1"/>
</g>
<rect x=".5" y=".5" width="{REPO_W - 1}" height="{REPO_H - 1}" rx="13.5" fill="none" stroke="{RULE}"/>
<g class="r" {d(delay)}>
  <rect class="p" {d(delay + .18)} x="24" y="30" width="8" height="8" rx="2" fill="{color}"/>
  <text x="40" y="39" font-family="{SANS}" font-weight="600" font-size="18" fill="{INK}">{escape(display)}</text>
  <text class="f" {d(delay + .3)} x="{right}" y="39" text-anchor="end" font-family="{MONO}" font-size="14" fill="{MUTED}">&#8599;</text>
</g>
<g class="r" {d(delay + .12)}>
  {text_lines(24, 72, wrap(desc, 34), 21, f'font-family="{SANS}" font-size="14" fill="{INK_SOFT}"')}
</g>
<g class="f" {d(delay + .24)}>
  <path d="M24 {footer - 20} H{right}" stroke="{RULE}"/>
  <text x="24" y="{footer}" font-family="{MONO}" font-size="12" fill="{MUTED}">{escape(lang)}</text>
  {star_count}
</g>
"""
    # Use stable slot names (repo-1, repo-2, repo-3) so README links never need updating
    slot = i + 1
    write(f"repo-{slot}.svg", svg(REPO_W, REPO_H, body, ["sans", "sans-b", "mono"], f"{display}: {desc}",
                                  left=4 * i, right=8 - 4 * i))


def update_readme(repos, data):
    """Refresh project links and version updated hero and contribution cards."""
    readme_path = os.path.join(ROOT, "README.md")
    with open(readme_path, encoding="utf-8") as f:
        content = f.read()

    lines = []
    for i, (name, display, desc, lang, color, stars) in enumerate(repos):
        slot = i + 1
        alt = f"{display} — {desc}"
        url = f"https://github.com/{USERNAME}/{name}"
        lines.append(
            f'<a href="{url}">'
            f'<picture><source media="(prefers-color-scheme: dark)" srcset="./cards/repo-{slot}-dark.svg" />'
            f'<img src="./cards/repo-{slot}.svg" width="33.333%" alt="{escape(alt)}" /></picture></a>'
        )
    new_block = (
        "<!-- REPOS:START -->\n"
        + "".join(lines) + "\n"
        + "<!-- REPOS:END -->"
    )

    patched = re.sub(
        r"<!-- REPOS:START -->.*?<!-- REPOS:END -->",
        new_block,
        content,
        flags=re.S,
    )
    # GitHub's raw image redirect can discard query strings. Change the path
    # itself when the image changes, and retain recent paths for cached READMEs.
    directory = Path(OUT)
    timestamp = (datetime.datetime.fromisoformat(data["generated_at"]).strftime("%Y%m%d%H%M%S")
                 if data else "0" * 14)
    image_versions = {}
    for stem in ("hero", "hero-dark", "heatmap", "heatmap-dark", "activity", "activity-dark"):
        image = (directory / f"{stem}.svg").read_text(encoding="utf-8").encode("utf-8")
        version = hashlib.sha256(image).hexdigest()[:12]
        is_hero = stem.startswith("hero")
        filename = f"{stem}-{version}.svg" if is_hero else f"{stem}-{timestamp}-{version}.svg"
        current = directory / filename
        if not current.exists():
            current.write_bytes(image)
        image_versions[stem] = current.name
        if is_hero:
            continue
        older = sorted(path for path in directory.glob(f"{stem}-*.svg")
                       if path != current and re.fullmatch(
                           rf"{stem}-\d{{14}}-[0-9a-f]{{12}}\.svg", path.name
                       ))
        for expired in older[:-4]:
            expired.unlink()
    patched = re.sub(
        r'((?:src|srcset)="\./cards/)((?:hero|heatmap|activity)(?:-dark)?)'
        r'(?:-(?:\d{14}-)?[0-9a-f]{12})?\.svg(?:\?v=[0-9a-f]+)?(?=")',
        lambda match: match[1] + image_versions[match[2]],
        patched,
    )
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(patched)
    print("Updated README project links and contribution card URLs")


def section_title(text, italic, theme):
    fg = "#e6edf3" if theme == "dark" else INK
    muted, rule = ("#8b949e", "#30363d") if theme == "dark" else ("#6e6e73", "#dcdcd7")
    body = (
        f'<text class="r" {d(.08)} x="2" y="46" font-family="{SERIF}" font-size="34" fill="{fg}">{escape(text)} '
        f'<tspan font-style="italic">{escape(italic)}</tspan></text>'
        f'<text class="f" {d(.16)} x="{W - 2}" y="43" text-anchor="end" font-family="{MONO}" '
        f'font-size="12" letter-spacing="1" fill="{muted}">VIEW ALL REPOS <tspan fill="{TECH}">&#8599;</tspan></text>'
        f'<g class="f" {d(.24)}><path d="M2 60 H{W - 2}" stroke="{rule}"/>'
        f'<path d="M2 60 H44" stroke="{TECH}" stroke-width="2" stroke-linecap="round"/></g>'
    )
    write(f"title-coding-{theme}.svg", svg(W, 73, body, ["serif", "serif-i", "mono"],
                                         f"{text} {italic}. View all repositories.", bottom=0))


# ---- 5: GitHub contribution calendar in red ---------------------------------


def heatmap(data):
    days = data["days"]
    first = datetime.date.fromisoformat(days[0]["date"])
    lead = (first.weekday() + 1) % 7  # sunday = 0
    cell, step, gx, gy = 12, 15, 44, 96
    cells, months, seen = [], [], set()
    for i, day in enumerate(days):
        k = i + lead
        col, row = divmod(k, 7)
        date = datetime.date.fromisoformat(day["date"])
        if date.day <= 7 and (date.year, date.month) not in seen and row == 0:
            seen.add((date.year, date.month))
            months.append((col, date.strftime("%b")))
        c = day["count"]
        delay = .1 + col * .012 + row * .012
        cells.append(
            f'<rect class="p" style="animation-delay:{delay:.2f}s" x="{gx + col * step}" y="{gy + row * step}" '
            f'width="{cell}" height="{cell}" rx="3" fill="{RED[day["level"]]}">'
            f'<title>{day["date"]}: {c} contribution{"s" if c != 1 else ""}</title></rect>'
        )
    ncols = (len(days) + lead + 6) // 7
    right = gx + ncols * step - 3
    labels = "".join(
        f'<text x="{gx + col * step}" y="{gy + 7 * step + 16}" font-family="{MONO}" font-size="11" fill="{MUTED}">{m}</text>'
        for col, m in months if col < ncols - 12
    )
    legend_x = right - len(RED) * 14
    legend = "".join(
        f'<rect x="{legend_x + i * 14}" y="{gy + 7 * step + 6}" width="11" height="11" rx="2.5" fill="{c}"/>'
        for i, c in enumerate(RED)
    )
    h = gy + 7 * step + 44
    fetched_at = datetime.datetime.fromisoformat(data["generated_at"])
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30), "IST")
    snapshot_label = fetched_at.astimezone(ist).strftime("%d %b %H:%M %Z").upper()
    body = f"""
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<text class="r" {d(.08)} x="42" y="62" font-family="{SERIF}" font-size="34" fill="{INK}">Every day, <tspan font-style="italic" fill="{STUDIO}">in red</tspan></text>
<text class="f" {d(.08)} x="{right}" y="60" text-anchor="end" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">CONTRIBUTION LOG</text>
<text class="f" {d(.08)} x="{right}" y="78" text-anchor="end" font-family="{MONO}" font-size="10" fill="{MUTED}">AS OF {snapshot_label}</text>
{''.join(cells)}
<g class="f" {d(.45)}>{labels}
<text x="{legend_x - 8}" y="{gy + 7 * step + 16}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">less</text>
{legend}
<text x="{legend_x + len(RED) * 14 + 2}" y="{gy + 7 * step + 16}" font-family="{MONO}" font-size="11" fill="{MUTED}">more</text></g>
"""
    write("heatmap.svg", svg(W, h, body, ["serif", "serif-i", "mono"],
                             f'Contribution graph: {data["total_contributions"]:,} contributions in the last year'))


def render_contribution_card(filename, height, title, renderer, data):
    if data is not None:
        renderer(data)
        return

    message = "Awaiting first GitHub contribution refresh"
    body = f"""
<rect width="{W}" height="{height}" rx="14" fill="{PAPER}"/>
<text x="42" y="62" font-family="{SERIF}" font-size="34" fill="{INK}">{title}</text>
<text x="42" y="108" font-family="{MONO}" font-size="13" fill="{MUTED}">{message}</text>
"""
    write(filename, svg(W, height, body, ["serif", "mono"], f"{title}: {message}"))


USERNAME = "Abhishek7439"


if __name__ == "__main__":
    data = json.load(open(DATA, encoding="utf-8")) if os.path.exists(DATA) else None
    repos = load_repos()
    stats = load_stats()
    render_hero = _photo_changed() or any(
        not os.path.isfile(os.path.join(OUT, name)) for name in ("hero.svg", "hero-dark.svg")
    )
    if render_hero:
        hero()
    else:
        print("hero: me.png unchanged, skipping re-render")
    tile("build", "FEATURED PROJECT", TECH, "#ffffff", "RapidAlert", "",
         "Emergency alerts, live SOS maps, and on-device risk prediction.", .06, 0)
    tile("brand", "CONNECT", STUDIO, "#ffffff", "LinkedIn", "",
         "Connect with me on software engineering and agentic AI.", .14, 1)
    tile("learn", "DEVELOPER PORTFOLIO", LEARN, INK, "Portfolio", "",
         "Explore my projects, technical skills, and work in progress.", .22, 2)
    # second tile row -- live GitHub numbers, refreshed daily by fetch_stats.py
    tile("tutorials", "ENGINEERING", TEAL, "#ffffff", "Cloud", "& CI/CD",
         "Docker, Kubernetes, Terraform, AWS, and pipeline automation.", .30, 0)
    tile("stars", "STARS", INDIGO, "#ffffff", stat_value(stats["stars"]), "earned",
         "Stars earned by my active, original public repositories.", .38, 1)
    tile("repos", "REPOS", VIOLET, "#ffffff", stat_value(stats["public_repos"]), "public",
         "Public code, project demos, and engineering experiments.", .46, 2)
    render_contribution_card("activity.svg", 340, "Contribution activity", activity, data)
    for i, (name, display, desc, lang, color, stars) in enumerate(repos):
        repo_card(i, name, display, desc, lang, color, stars)
    section_title("What I'm", "coding", "dark")
    section_title("What I'm", "coding", "light")
    render_contribution_card("heatmap.svg", 245, "Every day, in red", heatmap, data)

    # ---- dark variants (served via <picture> in the README) -----------------
    apply_theme("dark")
    SUFFIX = "-dark"
    if render_hero:
        hero()
    render_contribution_card("activity.svg", 340, "Contribution activity", activity, data)
    for i, (name, display, desc, lang, color, stars) in enumerate(repos):
        repo_card(i, name, display, desc, lang, color, stars)
    render_contribution_card("heatmap.svg", 245, "Every day, in red", heatmap, data)

    # ---- update README links and version the contribution SVG URLs ---------
    apply_theme("light")
    SUFFIX = ""
    update_readme(repos, data)
