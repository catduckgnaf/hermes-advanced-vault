"""Render the catalog banner (assets/catalog-banner.png, 2400x1200) with headless Edge.

Same style as the other Advanced plugins banners.
Usage: python tools/make_banner.py
Set EDGE to another Chromium binary if Edge is elsewhere.
"""
import os, pathlib, subprocess, sys, tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
OUT = pathlib.Path(tempfile.mkdtemp(prefix="banners-"))
EDGE = os.environ.get("EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")  # or any Chromium

NOISE = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'>"
         "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/>"
         "<feColorMatrix values='0 0 0 0 1  0 0 0 0 .95  0 0 0 0 .85  0 0 0 .07 0'/></filter>"
         "<rect width='300' height='300' filter='url(%23n)'/></svg>")

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
:root{--bg:#171512;--ink:#f1eadb;--mute:#a59d8c;--paper:#f4efe4;--pink:#2a2620;--line:#3a352c}
html,body{width:2400px;height:1200px;overflow:hidden}
body{background:var(--bg);color:var(--ink);font-family:'Segoe UI Variable Text','Segoe UI',sans-serif;position:relative}
body::before{content:'';position:absolute;inset:0;background-image:url("NOISE");opacity:1}
body::after{content:'';position:absolute;inset:0;
  background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);
  background-size:80px 80px;opacity:.28;mask-image:linear-gradient(90deg,transparent 0%,#000 55%,#000 100%)}
.rule{position:absolute;left:0;top:0;bottom:0;width:28px;background:var(--a)}
.left{position:absolute;left:150px;top:0;bottom:0;width:1020px;display:flex;flex-direction:column;justify-content:center;z-index:2}
.kicker{font-family:Bahnschrift,'Segoe UI',sans-serif;font-weight:600;letter-spacing:.32em;font-size:34px;color:var(--mute);text-transform:uppercase}
.kicker b{color:var(--a);font-weight:600}
h1{font-family:Bahnschrift,'Segoe UI',sans-serif;font-weight:700;font-stretch:condensed;font-size:190px;line-height:.92;margin:34px 0 46px;letter-spacing:-.01em}
h1 span{color:var(--a)}
p.tag{font-size:56px;line-height:1.28;color:#d9d1c1;max-width:980px}
.ver{margin-top:60px;font-family:'Cascadia Mono',Consolas,monospace;font-size:32px;color:var(--mute)}
.right{position:absolute;right:130px;top:50%;transform:translateY(-50%);width:1020px;z-index:2}
.panel{background:var(--paper);color:#24211c;border-radius:26px;padding:48px 52px;box-shadow:0 30px 0 -6px rgba(0,0,0,.35)}
.mono{font-family:'Cascadia Mono',Consolas,monospace}
.chip{display:inline-block;border-radius:999px;padding:10px 26px;font-size:30px;font-weight:600;border:3px solid #24211c;margin-right:14px}
.chip.fill{background:#24211c;color:var(--paper)}
.chip.acc{background:var(--a);border-color:var(--a);color:#1a1712}
.muted{color:#7a7264}
.row{display:flex;align-items:center;gap:22px}
.dot{width:22px;height:22px;border-radius:50%;background:var(--a);flex:none}
.hr{height:3px;background:#ddd4c3;margin:30px 0}
"""

def page(accent, short, tag, plugin_id, art):
    css = CSS.replace("NOISE", NOISE)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css}</style></head>
<body style="--a:{accent}"><div class="rule"></div>
<div class="left"><div class="kicker"><b>Advanced</b> plugins &middot; by catduckgnaf</div>
<h1><span>{short}</span></h1><p class="tag">{tag}</p><div class="ver">{plugin_id}</div></div>
<div class="right">{art}</div></body></html>"""

VAULT = """
<style>.vb{display:grid;grid-template-columns:330px 1fr;background:var(--paper);color:#24211c;border-radius:26px;overflow:hidden;box-shadow:0 30px 0 -6px rgba(0,0,0,.35)}
.tree{background:#e9e2d3;padding:36px 26px;font-size:26px;line-height:1.25}
.tree div{padding:9px 12px;border-radius:10px;white-space:nowrap}
.tree .in{padding-left:42px}.tree .on{background:#24211c;color:var(--paper)}
.tree .f{color:#7a7264}
.doc{padding:38px 44px;font-size:27px;line-height:1.45}
.doc h2{font-family:Bahnschrift,'Segoe UI',sans-serif;font-size:50px;margin-bottom:18px}
.props{display:flex;gap:10px;margin-bottom:22px}
.props span{background:#e2d9c8;border-radius:8px;padding:4px 14px;font-size:22px}
.wl{color:#2f6f6a;font-weight:700;border-bottom:3px solid #9ec7c1}
.call{border-left:8px solid var(--a);background:#ece5d6;border-radius:10px;padding:14px 20px;margin:20px 0;font-size:24px}
.bl{margin-top:22px;padding-top:16px;border-top:3px solid #e2d9c8;font-size:22px;color:#7a7264}
</style>
<div class="vb"><div class="tree">
 <div class="f">&#9662; concepts</div><div class="in on">Tomatoes</div><div class="in">Raised beds</div>
 <div class="f">&#9662; entities</div><div class="in">Seed vault</div><div>index</div><div>log</div></div>
 <div class="doc"><h2>Tomatoes</h2>
  <div class="props"><span>#garden</span><span>#summer</span><span>2026-06-01</span></div>
  Plant out after the last frost in <span class="wl">Raised beds</span>, deep, with compost and a stake.
  <div class="call"><b>Tip</b> &middot; pinch the side shoots weekly.</div>
  Saved seed goes to the <span class="wl">Seed vault</span>.
  <div class="bl">BACKLINKS &middot; index &middot; Raised beds &middot; Basil</div>
 </div></div>"""

PLUGINS = {
    "advanced-vault": ("#6FB7A8", "Obsidian", "Your Obsidian vaults as a tree, read and write, in their own Hermes Desktop page.", VAULT),
}

for name, (accent, short, tag, art) in PLUGINS.items():
    if len(sys.argv) > 1 and name not in sys.argv[1:]:
        continue
    html = OUT / f"{name}.html"
    html.write_text(page(accent, short, tag, name, art), encoding="utf-8")
    dest = REPO / "assets" / "catalog-banner.png"
    dest.parent.mkdir(exist_ok=True)
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                    f"--screenshot={dest}", "--window-size=2400,1200", html.as_uri()], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:  # 128 colours halves the file with no visible banding
        from PIL import Image
        Image.open(dest).convert("RGB").quantize(128, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(dest, optimize=True)
    except ImportError:
        pass
    print(dest)
