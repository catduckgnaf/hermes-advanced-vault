"""Render assets/screenshot.png: the Obsidian page in Hermes Desktop with sample data (no real vault), headless Edge.

Usage: python tools/make_screenshot.py
"""
import os, pathlib, subprocess, tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
EDGE = os.environ.get("EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
W, H = 1600, 860

TREE = [(0, "root", "Garden / Wiki"), (1, "folder-open", "concepts"), (2, "md", "Companion planting"), (2, "md on", "Tomatoes"), (2, "md", "Watering"),
        (1, "folder-open", "entities"), (2, "md", "Raised beds"), (2, "md", "Seed vault"), (2, "img", "tomato-bed.png"),
        (1, "folder", "queries"), (1, "folder", "raw"), (1, "md", "index"), (1, "md", "log"),
        (0, "root", "Kitchen notes"), (0, "root", "Workshop log")]

tree = "".join(f'<div class="n {cls}" style="padding-left:{8 + d * 14}px"><i></i>{name}</div>' for d, cls, name in TREE)

HTML = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:{W}px;height:{H}px;background:#0d0d10;color:#e8e6ef;font-family:'Segoe UI Variable Text','Segoe UI',sans-serif;font-size:14px;display:flex}}
.side{{width:166px;border-right:1px solid #1e1e24;padding:22px 0 0 0;flex:none}}
.brand{{font-family:Bahnschrift,'Segoe UI';font-weight:600;font-stretch:condensed;font-size:21px;padding:0 0 22px 10px}}
.nav div{{padding:9px 10px;font-size:15px;color:#d9d7e0}}
.nav hr{{border:0;border-top:1px solid #26262d;margin:10px 20px 10px 0}}
.nav .on{{background:#1c1c22;border-radius:8px;margin-right:12px;color:#fff;font-weight:600}}
.page{{flex:1;display:flex;flex-direction:column}}
.head{{display:flex;align-items:center;gap:12px;padding:16px 24px 10px}}
.head h1{{font-size:16px;font-weight:700}}
.sub{{color:#9a98a6;font-size:13px;flex:1}}
.search{{width:240px;border:1px solid #2c2c34;border-radius:7px;padding:6px 10px;color:#77757f;font-size:13px}}
.ref{{color:#d6d4de;font-size:13px;font-weight:600;padding:0 6px}}
.tabs{{display:flex;padding:0 24px 10px}}
.seg{{display:flex;background:#16161b;border-radius:7px;padding:3px;font-size:12.5px;font-weight:600}}
.seg span{{padding:5px 14px;color:#b9b7c4}}.seg .on{{background:#0d0d10;color:#fff;border-radius:6px;border:1px solid #2c2c34}}
.body{{flex:1;display:flex;border-top:1px solid #1f1f26}}
.tree{{width:280px;border-right:1px solid #1f1f26;padding:10px 8px 0 16px}}
.n{{display:flex;align-items:center;gap:8px;padding:4px 8px;font-size:13px;color:#bdbbc8;border-radius:6px}}
.n i{{width:12px;height:12px;border-radius:2px;background:#3a3a44;flex:none}}
.n.folder-open i,.n.folder i{{background:#5a5a66}}
.n.on{{background:#1c1c22;color:#fff;font-weight:600}}
.main{{flex:1;padding:22px 32px}}
.doc{{max-width:760px;margin:0 auto}}
.crumbs{{display:flex;gap:10px;align-items:center;color:#8d8b98;font-size:12px}}
.crumbs .fill{{flex:1}}
.btn{{border:1px solid #34343d;border-radius:6px;padding:4px 10px;color:#fff;font-weight:600}}
h2{{font-size:26px;margin:8px 0 14px}}
.props{{display:grid;grid-template-columns:110px 1fr;gap:4px 16px;background:#16161b;border-radius:8px;padding:10px 12px;font-size:12.5px;margin-bottom:16px}}
.props dt{{color:#8d8b98}}.props dd span{{background:#24242b;border-radius:4px;padding:1px 6px;margin-right:4px}}
.md{{font-size:14.5px;line-height:1.65;color:#dcdae4}}
.md h3{{font-size:18px;margin:18px 0 6px;color:#fff}}
.md p{{margin:8px 0}}
.wl{{color:#6fb7a8}}
.md ul{{padding-left:22px}}
.call{{border-left:3px solid #6fb7a8;background:#16161b;border-radius:8px;padding:8px 14px;margin:12px 0}}
.call b{{color:#fff}}
.tag{{color:#6fb7a8}}
.back{{margin-top:26px;border-top:1px solid #1f1f26;padding-top:12px}}
.back h4{{font-size:11.5px;letter-spacing:.05em;color:#8d8b98;margin-bottom:6px}}
.back div{{color:#6fb7a8;font-size:13px;margin:3px 0}}
</style></head><body>
<div class="side"><div class="brand">Hermes Agent</div><div class="nav">
<div>Chats</div><div>Agents</div><div>Connections</div><div>Hermes Market</div><div>Library</div><div>Routines</div><hr>
<div>Kanban</div><div>Advanced Inbox</div><div>GitHub 3</div><div class="on">Obsidian</div></div></div>
<div class="page">
<div class="head"><h1>Obsidian</h1><span class="sub">3 vaults · default · read/write</span>
<span class="btn">New note</span><span class="search">Search notes</span><span class="ref">Refresh</span></div>
<div class="body"><div class="tree">{tree}</div>
<div class="main"><div class="doc">
<div class="crumbs"><span>concepts</span><span class="fill"></span><span>edited 2 hr. ago</span><span class="btn">Edit</span><span class="btn">Open in Obsidian</span></div>
<h2>Tomatoes</h2>
<dl class="props"><dt>tags</dt><dd><span>garden</span><span>summer</span></dd><dt>planted</dt><dd>2026-05-20</dd><dt>source</dt><dd>raw/seed-catalog.md</dd></dl>
<div class="md">
<p>Plant out after the last frost in the <span class="wl">Raised beds</span>, deeper than they sat in the pot. Stake on day one.</p>
<div class="call"><b>Tip</b><br>Pinch the side shoots weekly; keep two trusses on cherry types.</div>
<h3>Watering</h3>
<ul><li>Deep and even, at the base. See <span class="wl">Watering</span>.</li><li>Split fruit means feast then famine.</li></ul>
<p>Best neighbours: <span class="wl">Companion planting</span> <span class="tag">#basil</span> <span class="tag">#marigold</span></p>
</div>
<div class="back"><h4>BACKLINKS · 3</h4><div>index</div><div>Raised beds</div><div>Seed vault</div></div>
</div></div></div></div></body></html>"""

html = pathlib.Path(tempfile.mkdtemp(prefix="shot-")) / "page.html"
html.write_text(HTML, encoding="utf-8")
dest = REPO / "assets" / "screenshot.png"
dest.parent.mkdir(exist_ok=True)
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                f"--screenshot={dest}", f"--window-size={W},{H}", html.as_uri()], check=True,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(dest)
