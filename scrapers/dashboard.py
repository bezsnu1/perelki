"""Renderer for the Unified Resell Master Dashboard (Fast Flip Feed + Health + Flip Portfolio + Pro Widgets)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = REPO_ROOT / "scanner" / "flip_dashboard.html"
BENCHMARKS_PATH = REPO_ROOT / "data" / "resell_benchmarks.json"

PRO_ENGINE_SCRIPTS: tuple[str, ...] = (
    "scripts/platform_fees.js",
    "scripts/import_cost_calc.js",
    "scripts/brand_size_matrix.js",
    "scripts/hold_vs_flip_advisor.js",
    "scripts/capital_allocator.js",
    "scripts/resell_tax_pl.js",
    "scripts/store_smoke_matrix.js",
    "scripts/ui_pro_widgets.js",
)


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


def safe_inline_js(code: str) -> str:
    """Escape closing script tags when inlining UMD JS bundles."""
    return code.replace("</script", r"<\/script").replace("</SCRIPT", r"<\/SCRIPT")


def _load_benchmarks_payload() -> dict[str, Any]:
    if BENCHMARKS_PATH.exists():
        try:
            return json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {"version": 2, "count": 0, "models": []}


def _load_pro_engines_bundle() -> str:
    parts: list[str] = []
    for rel in PRO_ENGINE_SCRIPTS:
        p = REPO_ROOT / rel
        if not p.exists():
            continue
        raw = p.read_text(encoding="utf-8")
        if raw.startswith("#!"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else ""
        parts.append(raw)
    return safe_inline_js("\n;\n".join(parts))


def render_dashboard(
    snapshot: dict[str, Any],
    output_dir: str | Path,
    *,
    portfolio_path: str | Path | None = None,
) -> Path:
    """Render unified snapshot (+ optional flip_portfolio.json + Top 150 + Pro Widgets) into output_dir/index.html."""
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
    benchmarks_payload = safe_inline_json(_load_benchmarks_payload())
    engines_bundle = _load_pro_engines_bundle()

    html_out = template.replace("/*DASHBOARD_DATA*/null", payload)
    if "/*BENCHMARKS_DATA*/null" in html_out:
        html_out = html_out.replace("/*BENCHMARKS_DATA*/null", benchmarks_payload)
    if "/*PRO_ENGINES_JS*/" in html_out:
        html_out = html_out.replace("/*PRO_ENGINES_JS*/", engines_bundle)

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
