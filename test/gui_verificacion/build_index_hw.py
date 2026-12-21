"""Regenera index.html para las capturas de verificacion con hardware real.

El helper `ui.demo.build_index` asume la estructura `out/<tema>/<tamano>/` del
demo con FakePPK2.  Este arnes guarda directamente en `out/`, por eso genera
su propio indice a partir de `demo_manifest.jsonl`.
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent
rows = [json.loads(line) for line in (OUT / "demo_manifest.jsonl").read_text(
    encoding="utf-8").splitlines() if line.strip()]

parts = [
    "<!doctype html>", '<html lang="es">', "<head>", '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    "<title>BattLab PPK2 — verificacion GUI con hardware real</title>",
    "<style>",
    ":root { color-scheme: light; }",
    "* { box-sizing: border-box; }",
    "body { margin:0; padding:28px 32px 60px; font-family:'Segoe UI',system-ui,sans-serif;",
    " background:#f5f6f8; color:#1f2328; }",
    "h1 { margin:0 0 6px; font-size:24px; }",
    ".meta { color:#5a6270; font-size:13px; margin-bottom:24px; }",
    ".grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(420px,1fr)); gap:18px; }",
    ".card { margin:0; background:#fff; border:1px solid #d5d9e0; border-radius:10px;",
    " overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,.06); }",
    ".card img { display:block; width:100%; height:auto; }",
    "figcaption { padding:9px 12px 11px; font-size:13px; }",
    ".name { font-weight:600; font-family:Consolas,'Cascadia Mono',monospace; }",
    ".graphs { color:#5a6270; font-size:12px; margin-top:4px; }",
    ".graphs a { color:#0078d4; margin-right:10px; text-decoration:none; }",
    ".graphs a:hover { text-decoration:underline; }",
    ".hint { background:#e8f4ea; border:1px solid #a9d5b5; padding:10px 14px;",
    " border-radius:8px; font-size:13px; margin-bottom:16px; }",
    "</style>", "</head>", "<body>",
    "<h1>BattLab PPK2 — verificacion GUI con hardware real</h1>",
    '<div class="meta">PPK2 real en COM9 · sin modo mock · '
    f'{len(rows)} capturas · '
    f'{sum(len(r.get("graphs", [])) for r in rows)} figuras · '
    "cargas: 100 ohm (activo) / 10 kohm (sleep y barridos)</div>",
    '<div class="hint">Cada miniatura abre la captura completa. Los enlaces '
    "<em>activo / sleep / soc / barrido_iv / barrido_vida</em> abren las figuras "
    "matplotlib guardadas a 150 DPI. Ver <code>REVISION.md</code> para la guia de revision.</div>",
    '<div class="grid">',
]
for r in rows:
    name = html.escape(str(r.get("name", "")))
    file = html.escape(str(r.get("file", "")))
    links = " ".join(
        f'<a href="{html.escape(str(g))}">{html.escape(Path(str(g)).stem.split("_", 1)[-1])}</a>'
        for g in r.get("graphs", []))
    ok = "OK" if r.get("ok") else "ERROR"
    parts.append(
        f'<figure class="card"><a href="{file}"><img src="{file}" alt="{name}"></a>'
        f'<figcaption><span class="name">{name} · {ok}</span>'
        f'<span class="graphs">{links}</span></figcaption></figure>')
parts += ["</div>", "</body>", "</html>"]
(OUT / "index.html").write_text("\n".join(parts) + "\n", encoding="utf-8")
print(f"index.html: {len(rows)} capturas")
