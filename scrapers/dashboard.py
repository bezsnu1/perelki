"""Renderer for the Multi-Store v2 Health Dashboard & Mobile-First Fast Flip Feed UI."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "scanner" / "flip_dashboard.html"


def safe_inline_json(data: Any) -> str:
    """Serialize JSON safely for inline <script> injection (prevents </script> / XSS breakout)."""
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (
        raw.replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def render_dashboard(snapshot: dict[str, Any], output_dir: str | Path) -> Path:
    """Render snapshot (offers, arbitrage, health) into output_dir/index.html + data.json."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = safe_inline_json(snapshot)
    html_out = template.replace("/*DASHBOARD_DATA*/null", payload)
    index_path = out / "index.html"
    index_path.write_text(html_out, encoding="utf-8")
    (out / "data.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, allow_nan=False, indent=2),
        encoding="utf-8",
    )
    return index_path
