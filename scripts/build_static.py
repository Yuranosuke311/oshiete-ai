"""公開用の静的版を dist/ に作る（Cloudflare Pages などにそのまま置ける）。

- 画面（static/）をそのまま写し、/api/* はブラウザ内のモック（static/mock_api.js）で答える
- 単元データとクラスの架空データを dist/data/ に置く
- 入力はどこにも送らない。Gemini は使わない（live モードは手元の FastAPI だけ）

使い方: uv run python scripts/build_static.py
"""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.units import load_units  # noqa: E402

DIST = ROOT / "dist"

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self' https://static.cloudflareinsights.com",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src https://fonts.gstatic.com",
        "connect-src 'self' https://cloudflareinsights.com",
        "img-src 'self' data:",
    ]
)
HEADERS = f"""/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), geolocation=(), microphone=(self)
  Content-Security-Policy: {CSP}
"""


def build() -> None:
    """dist/ を作り直す。"""
    if DIST.exists():
        shutil.rmtree(DIST)
    shutil.copytree(ROOT / "static", DIST / "static", ignore=shutil.ignore_patterns("index.html"))

    (DIST / "static" / "app-config.js").write_text(
        '// 静的版の設定（scripts/build_static.py が書く）\nwindow.APP_MODE = "static";\n',
        encoding="utf-8",
    )
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    marker = '<script src="/static/mock_api.js'
    if marker not in html:
        raise SystemExit("index.html に mock_api.js の script タグが見つかりません")
    html = html.replace(marker, '<script src="/static/app-config.js"></script>\n  ' + marker, 1)
    (DIST / "index.html").write_text(html, encoding="utf-8")

    data = DIST / "data"
    data.mkdir()
    units = [json.loads(u.model_dump_json()) for u in load_units().values()]
    (data / "units.json").write_text(json.dumps(units, ensure_ascii=False), encoding="utf-8")
    shutil.copy(ROOT / "samples" / "class_sessions.json", data / "class_sessions.json")
    (DIST / "_headers").write_text(HEADERS, encoding="utf-8")

    files = sorted(p.relative_to(DIST).as_posix() for p in DIST.rglob("*") if p.is_file())
    print(f"dist/ に {len(files)} ファイルを書きました")


if __name__ == "__main__":
    build()
