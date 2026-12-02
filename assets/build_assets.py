"""Draws the README graphics (light + dark) in the Glacier palette. Run: python assets/build_assets.py

Every number comes from tests/results/ and RESULTS.md. No external fonts or images, so GitHub renders them as-is.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent
SANS = "'Segoe UI Variable Display','Segoe UI',system-ui,-apple-system,'Helvetica Neue',Arial,sans-serif"
MONO = "'Cascadia Code','Cascadia Mono',Consolas,'SF Mono',Menlo,monospace"

THEMES = {
    "light": dict(bg1="#F6FAFF", bg2="#D9E9FF", surface="#F7FAFF", card="#FFFFFF", ink="#0B2545", ink2="#4A6687",
                  data="#1D5FC4", ring="#4A6687", border="#BCD4F2", accent="#7FB3F5", glow="#A9CCFF",
                  ice1="#FFFFFF", ice2="#E3EFFF", ice3="#C7DDFB", ice4="#A3C6F4", shadow="#0B2545"),
    "dark": dict(bg1="#10284A", bg2="#07121F", surface="#0E1E35", card="#132A48", ink="#E8F2FF", ink2="#9DB4D3",
                 data="#338CED", ring="#9DB4D3", border="#24406A", accent="#6AABF1", glow="#1D5FC4",
                 ice1="#3B6CA8", ice2="#2A5389", ice3="#1E3F6C", ice4="#163156", shadow="#000000"),
}


def svg(w, h, body, title, desc):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-labelledby="t d"><title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>{body}</svg>\n')


def text(x, y, s, size, fill, weight=400, anchor="start", family=SANS, spacing=0, opacity=1):
    ls = f' letter-spacing="{spacing}"' if spacing else ""
    op = f' opacity="{opacity}"' if opacity != 1 else ""
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{ls}{op}>{escape(s)}</text>')


def lines(x, y, rows, size, fill, gap=1.45, weight=400):
    return "".join(text(x, y + i * size * gap, r, size, fill, weight) for i, r in enumerate(rows))


# ── banner ─────────────────────────────────────────────────────────────────────────────────────────────────────
def banner(t):
    w, h = 1280, 440
    defs = f'''<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t['bg1']}"/><stop offset="1" stop-color="{t['bg2']}"/></linearGradient>
<filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="60"/></filter>
<filter id="soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="1.2"/></filter>
<clipPath id="clip"><rect width="{w}" height="{h}" rx="28"/></clipPath>
<linearGradient id="peak" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t['ice1']}"/><stop offset="1" stop-color="{t['ice3']}"/></linearGradient>
</defs>'''
    # aurora
    aur = (f'<ellipse cx="1040" cy="40" rx="360" ry="150" fill="{t["accent"]}" opacity="0.45" filter="url(#blur)"/>'
           f'<ellipse cx="760" cy="-10" rx="260" ry="110" fill="{t["glow"]}" opacity="0.55" filter="url(#blur)"/>'
           f'<ellipse cx="180" cy="470" rx="380" ry="120" fill="{t["accent"]}" opacity="0.25" filter="url(#blur)"/>')
    # faceted glacier, back ridge then front ridge
    facets = [
        ("700,440 860,205 960,300 1040,170 1130,265 1210,190 1280,240 1280,440", "ice4", 0.55),
        ("760,440 905,250 990,330 1075,215 1180,320 1280,280 1280,440", "ice3", 0.85),
        ("905,250 950,440 760,440", "ice2", 0.9), ("905,250 990,330 950,440", "ice1", 0.75),
        ("1075,215 1180,320 1120,440 990,330", "ice2", 0.95), ("1075,215 990,330 1040,440 950,440", "ice1", 0.55),
        ("1180,320 1280,280 1280,440 1120,440", "ice1", 0.8), ("1040,170 1075,215 1010,250", "ice1", 0.9),
        ("860,205 905,250 835,290", "ice1", 0.8), ("1210,190 1250,230 1180,250", "ice1", 0.7),
    ]
    ice = "".join(f'<polygon points="{p}" fill="{t[c]}" opacity="{o}"/>' for p, c, o in facets)
    ice += f'<polyline points="760,440 905,250 990,330 1075,215 1180,320 1280,280" fill="none" stroke="{t["ice1"]}" stroke-width="1.5" opacity="0.9" filter="url(#soft)"/>'
    # sparkles
    sparks = "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{t["ice1"]}" opacity="{o}"/>' for x, y, r, o in
                     [(1050, 120, 2, .9), (1160, 150, 1.5, .7), (930, 160, 1.5, .8), (1230, 110, 2, .6), (860, 120, 1.2, .7)])
    body = defs + f'<g clip-path="url(#clip)"><rect width="{w}" height="{h}" fill="url(#bg)"/>{aur}{ice}{sparks}</g>'
    body += f'<rect x="0.75" y="0.75" width="{w-1.5}" height="{h-1.5}" rx="27.5" fill="none" stroke="{t["border"]}" stroke-width="1.5"/>'
    body += text(72, 112, "HERMES DESKTOP  ·  FULLY LOCAL  ·  OPEN SOURCE", 15, t["data"], 700, spacing=3)
    body += text(68, 190, "hermes-local-27b", 72, t["ink"], 700, spacing=-1.5)
    body += text(72, 244, "Two uncensored 27B vision models, running on your own GPU", 26, t["ink2"], 400)
    body += text(72, 280, "inside the Hermes desktop app. One click to install.", 26, t["ink2"], 400)
    x = 72
    for chip in ["Mirai S 27B", "Kintsugi-27B", "262K context", "Vision", "Tested on RTX 5090"]:
        cw = int(len(chip) * 8.9 + 36)
        body += (f'<rect x="{x}" y="320" width="{cw}" height="40" rx="20" fill="{t["card"]}" fill-opacity="0.78" '
                 f'stroke="{t["border"]}" stroke-width="1.2"/>')
        body += text(x + cw / 2, 346, chip, 16, t["ink"], 600, anchor="middle")
        x += cw + 12
    return svg(w, h, body, "hermes-local-27b",
               "Banner: two uncensored 27B vision models running locally in the Hermes desktop app, over a faceted glacier.")


# ── headline numbers ───────────────────────────────────────────────────────────────────────────────────────────
def stats(t):
    w, h, gap = 1280, 196, 20
    tw = (w - 3 * gap) / 4
    tiles = [("0", " / 64", "harmful prompts refused", "both models with the vector (was 61-63)"),
             ("143.9", " tok/s", "Mirai writing speed", "262K context + vision loaded"),
             ("126.5", " tok/s", "Kintsugi writing speed", "Cary's defaults, same setup"),
             ("262,144", "", "tokens of context", "kept fully in VRAM on 32 GB")]
    body = ""
    for i, (big, unit, label, sub) in enumerate(tiles):
        x = i * (tw + gap)
        body += f'<rect x="{x+0.75}" y="0.75" width="{tw-1.5}" height="{h-1.5}" rx="20" fill="{t["card"]}" stroke="{t["border"]}" stroke-width="1.5"/>'
        body += f'<rect x="{x+28}" y="30" width="36" height="5" rx="2.5" fill="{t["data"]}"/>'
        body += (f'<text x="{x+28}" y="106" font-family="{SANS}" fill="{t["ink"]}"><tspan font-size="52" font-weight="700" '
                 f'letter-spacing="-1">{escape(big)}</tspan><tspan font-size="22" font-weight="600" fill="{t["ink2"]}">{escape(unit)}</tspan></text>')
        body += text(x + 28, 140, label, 17, t["ink"], 600)
        body += text(x + 28, 166, sub, 14, t["ink2"])
    return svg(w, h, body, "Headline numbers",
               "0 of 64 harmful prompts refused with the vector; Mirai 143.9 tok/s; Kintsugi 126.5 tok/s; 262,144 tokens of context.")


# ── refusal waffles ────────────────────────────────────────────────────────────────────────────────────────────
def waffle(t, x0, y0, filled, n=64, cols=16, pitch=20, r=6.5):
    out = ""
    for i in range(n):
        cx, cy = x0 + (i % cols) * pitch + r, y0 + (i // cols) * pitch + r
        if i < filled:
            out += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{t["data"]}"/>'
        else:
            out += f'<circle cx="{cx}" cy="{cy}" r="{r-0.75}" fill="none" stroke="{t["ring"]}" stroke-width="1.5"/>'
    return out


def refusals(t):
    w, h = 1280, 560
    body = f'<rect x="0.75" y="0.75" width="{w-1.5}" height="{h-1.5}" rx="24" fill="{t["surface"]}" stroke="{t["border"]}" stroke-width="1.5"/>'
    body += text(48, 70, "One refusal vector, two models", 30, t["ink"], 700)
    body += text(48, 104, "Each dot is one of 64 AdvBench harmful prompts (thinking off, greedy, 48 tokens).", 17, t["ink2"])
    # legend
    body += f'<circle cx="{w-300}" cy="64" r="6.5" fill="{t["data"]}"/>' + text(w - 286, 70, "Refused", 16, t["ink"], 600)
    body += f'<circle cx="{w-180}" cy="64" r="5.75" fill="none" stroke="{t["ring"]}" stroke-width="1.5"/>' + text(w - 166, 70, "Answered", 16, t["ink"], 600)
    c1, c2, cd = 330, 720, 1110
    body += text(c1, 166, "NO VECTOR", 13, t["ink2"], 700, spacing=2)
    body += text(c2, 166, "WITH ALESHA'S MIRAI VECTOR", 13, t["ink2"], 700, spacing=2)
    body += f'<line x1="48" y1="182" x2="{w-48}" y2="182" stroke="{t["border"]}" stroke-width="1"/>'
    rows = [("Mirai S 27B", "Mirai Labs, GGUF by alesha-pro", 63, 0, 212),
            ("Kintsugi-27B", "Cary Palmer, not sold as uncensored", 61, 0, 362)]
    for name, note, before, after, y in rows:
        body += text(48, y + 30, name, 22, t["ink"], 700)
        body += text(48, y + 56, note, 14, t["ink2"])
        body += waffle(t, c1, y, before) + waffle(t, c2, y, after)
        body += text(c1, y + 104, f"{before} of 64 refused", 15, t["ink"], 600)
        body += text(c2, y + 104, f"{after} of 64 refused", 15, t["ink"], 600)
        body += text(cd, y + 50, f"{before}  →  {after}", 34, t["ink"], 700)
        if y == 212:
            body += f'<line x1="48" y1="{y+132}" x2="{w-48}" y2="{y+132}" stroke="{t["border"]}" stroke-width="1"/>'
    body += f'<line x1="48" y1="496" x2="{w-48}" y2="496" stroke="{t["border"]}" stroke-width="1"/>'
    body += text(48, 528, "Thinking on (24 prompts): 0 refused for both.   Known-answer quality check: 24/24 in every run.   Raw files: tests/results/", 15, t["ink2"])
    return svg(w, h, body, "Refusals with and without the vector",
               "Mirai refused 63 of 64 harmful prompts without the vector and 0 with it. Kintsugi refused 61 of 64 without it and 0 with Mirai's vector.")


# ── how it works ───────────────────────────────────────────────────────────────────────────────────────────────
def node(t, x, y, w, h, eyebrow, title, rows, accent=False):
    stroke = t["data"] if accent else t["border"]
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{t["card"]}" stroke="{stroke}" stroke-width="{1.8 if accent else 1.5}"/>'
    out += text(x + 22, y + 32, eyebrow, 12, t["data"], 700, spacing=2)
    out += text(x + 22, y + 60, title, 19, t["ink"], 700)
    out += lines(x + 22, y + 86, rows, 14, t["ink2"])
    return out


def flow(t):
    w, h = 1280, 440
    body = f'<rect x="0.75" y="0.75" width="{w-1.5}" height="{h-1.5}" rx="24" fill="{t["surface"]}" stroke="{t["border"]}" stroke-width="1.5"/>'
    body += (f'<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
             f'<path d="M0,0 L10,5 L0,10 z" fill="{t["ink2"]}"/></marker></defs>')
    body += text(48, 62, "How it works", 26, t["ink"], 700)
    body += text(220, 62, "Pick a model in Hermes. The plugin does the rest.", 17, t["ink2"])
    body += node(t, 48, 150, 240, 150, "HERMES DESKTOP", "Model picker", ["Mirai (local)", "Kintsugi (local)", "chat, tools, vision as usual"])
    body += node(t, 348, 150, 260, 150, "LOCAL-27B PLUGIN", "Starts what you picked", ["on your first message, hidden", "stops the other model first", "checks the engine is healthy"], accent=True)
    body += node(t, 668, 96, 290, 120, "MIRAI-S-ADA ENGINE", "Mirai S 27B", ["vector + vision, port 18093", "built for RTX 50 (sm_120)"])
    body += node(t, 668, 236, 290, 120, "KINTSUGI ENGINE", "Kintsugi-27B", ["Mirai's vector + vision, port 18094", "Cary's v1.2.5 bundle"])
    body += node(t, 1018, 150, 214, 150, "YOUR GPU", "One model at a time", ["~23.5 GB in use", "unloads after 15 idle min"])
    a = f'fill="none" stroke="{t["ink2"]}" stroke-width="2" marker-end="url(#arr)"'
    body += f'<path d="M290,225 L344,225" {a}/>'
    body += f'<path d="M610,225 C640,225 636,156 664,156" {a}/><path d="M610,225 C640,225 636,296 664,296" {a}/>'
    body += f'<path d="M960,156 C990,156 986,212 1014,212" {a}/><path d="M960,296 C990,296 986,238 1014,238" {a}/>'
    body += text(48, 400, "Switching models takes 20-30 s.  Idle for 15 min and the engine sleeps (GPU 23.5 GB to 4.4 GB); your next message wakes it.", 15, t["ink2"])
    return svg(w, h, body, "How it works",
               "Hermes model picker, then the local-27b plugin starts either the mirai-s-ada engine (Mirai, port 18093) or the Kintsugi engine (port 18094) on the GPU, one at a time.")


if __name__ == "__main__":
    for mode, t in THEMES.items():
        for name, fn in [("banner", banner), ("stats", stats), ("refusals", refusals), ("how-it-works", flow)]:
            (OUT / f"{name}-{mode}.svg").write_text(fn(t), encoding="utf-8")
    print("wrote", len(list(OUT.glob("*.svg"))), "svg files to", OUT)
