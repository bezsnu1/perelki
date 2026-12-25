"""Renderer for the Unified Resell Master Dashboard (Fast Flip Feed + Health + Flip Portfolio)."""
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


def render_dashboard(
    snapshot: dict[str, Any],
    output_dir: str | Path,
    *,
    portfolio_path: str | Path | None = None,
) -> Path:
    """Render unified snapshot (+ optional flip_portfolio.json) into output_dir/index.html + data.json."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    enriched = dict(snapshot)
    if portfolio_path:
        p = Path(portfolio_path)
        if p.exists():
            try:
                pf_raw = json.loads(p.read_text(encoding="utf-8"))
                items = pf_raw if isinstance(pf_raw, list) else (pf_raw.get("items") or [])
                enriched["portfolio"] = {"items": items}
            except (OSError, ValueError):
                enriched.setdefault("portfolio", {"items": []})
    enriched.setdefault("portfolio", {"items": []})

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = safe_inline_json(enriched)
    html_out = template.replace("/*DASHBOARD_DATA*/null", payload)
    index_path = out / "index.html"
    index_path.write_text(html_out, encoding="utf-8")
    (out / "data.json").write_text(
        json.dumps(enriched, ensure_ascii=False, allow_nan=False, indent=2),
        encoding="utf-8",
    )
    quick_flip_src = TEMPLATE_PATH.parent / "quick_flip.html"
    if quick_flip_src.exists():
        (out / "quick_flip.html").write_text(quick_flip_src.read_text(encoding="utf-8"), encoding="utf-8")
    return index_path
