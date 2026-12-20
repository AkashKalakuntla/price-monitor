"""Draws the price history of the products that changed most often.

Usage: python scripts/plot_history.py [output.png]
Reads DATABASE_URL like the rest of the project.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monitor import db  # noqa: E402
from monitor.config import load_settings  # noqa: E402

TOP_N = 4


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample_output/price_history.png")
    settings = load_settings()
    with db.connect(settings.database_url) as conn:
        top = conn.execute(
            """
            select c.sku, p.name, count(*) as n
            from changes c join products p using (sku)
            where c.kind in ('price_drop', 'price_rise')
            group by c.sku, p.name
            order by n desc, c.sku
            limit %s
            """,
            (TOP_N,),
        ).fetchall()
        fig, ax = plt.subplots(figsize=(9, 4.8), dpi=150)
        for row in top:
            points = conn.execute(
                "select s.run_id, s.price from snapshots s where s.sku = %s order by s.run_id",
                (row["sku"],),
            ).fetchall()
            xs = [p["run_id"] for p in points]
            first = float(points[0]["price"])
            ys = [(float(p["price"]) / first - 1) * 100 for p in points]
            label = f"{row['name']} ({row['sku']}), from ${first:,.2f}"
            ax.plot(xs, ys, marker="o", markersize=4, linewidth=2, label=label)
    ax.set_title("Price changes of the 4 most-changed products (synthetic demo data)", loc="left", fontsize=12)
    ax.set_xlabel("Daily run")
    ax.set_ylabel("Change from first run (%)")
    ax.axhline(0, color="#888888", linewidth=1)
    ax.grid(axis="y", alpha=0.3)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
