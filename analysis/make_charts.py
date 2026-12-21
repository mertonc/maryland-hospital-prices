"""Draw the README figures from reports/tables/*.csv.

    python analysis/make_charts.py

Run analysis/build_results.py first. Nothing here touches the parquet, so
restyling a chart takes a second.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.transforms import blended_transform_factory

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports" / "tables"
FIGS = ROOT / "reports" / "figures"

INK, MUTED, GRID, SURFACE = "#191919", "#666666", "#e3e3e3", "#ffffff"
BLUE_DARK, BLUE, BLUE_LIGHT, GREY = "#0f4a96", "#257de0", "#84b9f3", "#b3b3b3"

WIDTH = 10.0   # inches; every figure shares it so they line up in the README
EDGE = 0.045   # left edge, as a fraction of the width: titles, labels and notes all start here
SOURCE = "Source: hospital price transparency files (CMS machine-readable format), retrieved September 2026."

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
})


def frame(height: float, title: str, subtitle: str, left: float, right: float, top_in: float, bottom_in: float):
    """A figure with the title block and source note at fixed distances (in inches) from the edges."""
    fig = plt.figure(figsize=(WIDTH, height))
    ax = fig.add_axes([left, bottom_in / height, right - left, 1 - (top_in + bottom_in) / height])
    fig.text(EDGE, 1 - 0.32 / height, title, fontsize=13.5, fontweight="bold", va="top")
    fig.text(EDGE, 1 - 0.66 / height, subtitle, fontsize=10, color=MUTED, va="top")
    fig.text(EDGE, 0.16 / height, SOURCE, fontsize=8, color=MUTED, va="bottom")
    return fig, ax


def row_labels(fig, ax, rows: list[tuple[str, str]]) -> None:
    """Left-aligned row labels at the figure edge: name on top, detail underneath in grey."""
    tr = blended_transform_factory(fig.transFigure, ax.transData)
    ax.set_yticks([])
    for y, (name, detail) in enumerate(rows):
        if detail:
            ax.text(EDGE, y - 0.13, name, transform=tr, va="center", fontsize=10)
            ax.text(EDGE, y + 0.17, detail, transform=tr, va="center", fontsize=8.5, color=MUTED)
        else:
            ax.text(EDGE, y, name, transform=tr, va="center", fontsize=10)


def count(n: float) -> str:
    return f"{n / 1e6:,.1f} million" if n >= 1e6 else f"{n:,.0f}"


def payer_vs_list() -> None:
    df = pd.read_csv(TABLES / "payer_vs_list_by_system.csv")
    df = df[(df.fee_type == "hospital") & ~df.band.str.startswith("e.")]
    single_line = ["Adventist HealthCare", "Atlantic General", "GBMC", "TidalHealth"]
    other = 'Hospitals reporting one "All Payers" price'
    df["row"] = df.system.where(~df.system.isin(single_line), other)
    wide = df.pivot_table(index="row", columns="band", values="prices", aggfunc="sum", fill_value=0)
    hospitals = {"MedStar Health": 7, other: 6, "Holy Cross Health": 2, "Johns Hopkins Medicine": 4}
    order = list(hospitals)
    wide = wide.loc[order]
    share = wide.div(wide.sum(axis=1), axis=0) * 100
    bands = [("a. 100% of list", "Equal to list price", BLUE_DARK, "white"),
             ("b. 98 to 99.9%", "98–99.9% of list price", BLUE, "white"),
             ("c. 88 to 97.9%", "88–97.9% of list price", BLUE_LIGHT, INK),
             ("d. outside 88 to 100%", "Outside 88–100%", GREY, INK)]

    fig, ax = frame(4.5, "Payer-specific prices relative to list price at 19 Maryland hospitals",
                    "Share of each group's published payer prices for hospital services (70.8 million prices in total)",
                    left=0.40, right=0.955, top_in=1.45, bottom_in=0.85)
    start = pd.Series(0.0, index=share.index)
    for key, label, color, ink in bands:
        vals = share[key] if key in share else pd.Series(0.0, index=share.index)
        ax.barh(range(len(order)), vals, left=start, color=color, edgecolor=SURFACE, linewidth=2, height=0.5, label=label)
        for y, (v, s) in enumerate(zip(vals, start)):
            if v >= 7:
                ax.text(s + v / 2, y, f"{v:.0f}%", ha="center", va="center", color=ink, fontsize=9.5)
        start = start + vals
    row_labels(fig, ax, [(r, f"{hospitals[r]} hospitals · {count(wide.loc[r].sum())} prices") for r in order])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=9)
    ax.tick_params(length=0)
    fig.legend(*ax.get_legend_handles_labels(), ncol=4, loc="upper left",
               bbox_to_anchor=(EDGE - 0.006, 1 - 0.92 / 4.5), frameon=False, fontsize=9,
               handlelength=1.0, handleheight=1.0, columnspacing=1.6, handletextpad=0.5)
    fig.savefig(FIGS / "payer_vs_list.png", dpi=200)
    plt.close(fig)


def price_spread() -> None:
    pts = pd.read_csv(TABLES / "price_by_hospital_procedure.csv")
    summ = pd.read_csv(TABLES / "price_spread_by_procedure.csv").sort_values("p90_over_p10", ascending=False)
    summ = summ.reset_index(drop=True)
    pts = pts.merge(summ[["code", "median"]], on="code")
    pts["rel"] = pts.list_price / pts["median"]

    height = 8.2
    fig, ax = frame(height, "Variation in hospital list prices for 20 common outpatient procedures",
                    "Each dot is one hospital, shown relative to the median hospital; the band spans the 10th to 90th percentile (31–34 hospitals per procedure)",
                    left=0.47, right=0.865, top_in=1.45, bottom_in=0.95)
    fig.texts[1].set_fontsize(9.2)
    ax.set_xscale("log")
    tr_right = ax.get_yaxis_transform()
    tr_fig = blended_transform_factory(fig.transFigure, ax.transData)
    for y, row in summ.iterrows():
        p = pts[pts.code == row.code]
        if y % 2 == 0:
            ax.axhspan(y - 0.5, y + 0.5, xmin=-10, xmax=10, color="#f6f6f6", zorder=0, clip_on=False)
        ax.plot([row.p10 / row["median"], row.p90 / row["median"]], [y, y], color=BLUE_LIGHT, linewidth=8,
                solid_capstyle="round", zorder=2)
        ax.scatter(p.rel, [y] * len(p), s=17, color=BLUE_DARK, alpha=0.6, linewidths=0, zorder=3)
        ax.text(0.405, y, f"${row['median']:,.0f}", transform=tr_fig, va="center", ha="right", fontsize=9.5, color=MUTED)
        ax.text(1.115, y, f"{row.p90_over_p10:.1f}×", transform=tr_right, va="center", ha="right", fontsize=9.5)
    row_labels(fig, ax, [(r.procedure, "") for r in summ.itertuples()])
    head_y = -0.95
    ax.text(EDGE, head_y, "Procedure", transform=tr_fig, fontsize=8.5, color=MUTED, va="center")
    ax.text(0.405, head_y, "Median price", transform=tr_fig, fontsize=8.5, color=MUTED, va="center", ha="right")
    ax.text(1.115, head_y, "90th ÷ 10th\npercentile", transform=tr_right, fontsize=8.5, color=MUTED, va="center", ha="right",
            linespacing=1.15)
    ax.axvline(1, color=MUTED, linewidth=1, zorder=1)
    ax.set_xticks([0.25, 0.5, 1, 2, 4])
    ax.set_xticklabels(["0.25×", "0.5×", "Median", "2×", "4×"], fontsize=9)
    ax.minorticks_off()
    ax.set_xlim(0.2, 5.2)
    ax.set_ylim(len(summ) - 0.5, -0.5)
    ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=1)
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(length=0)
    ax.set_xlabel("List price relative to the median hospital (log scale)", fontsize=9, labelpad=6)
    fig.savefig(FIGS / "price_spread.png", dpi=200)
    plt.close(fig)


def disclosure() -> None:
    df = pd.read_csv(TABLES / "disclosure_by_hospital.csv")
    counts = df.groupby("disclosure").size().sort_index()
    rows = {
        "1. Payer prices that differ": ("Prices that differ by payer", "Johns Hopkins, Holy Cross"),
        "2. Payers named, all at list price": ("Every payer listed, all at the list price", "MedStar"),
        '3. One "All Payers" line': ('A single "All Payers" price', "Adventist, GBMC, Frederick, TidalHealth, Atlantic General"),
        "4. No payer prices (columns blank)": ("Payer price columns left blank", "University of Maryland, LifeBridge, Luminis, Mercy, Meritus"),
    }
    fig, ax = frame(4.1, "Four ways hospitals are publishing one regulation",
                    "Number of Maryland hospitals (of 38) by how payer prices appear in their price transparency file",
                    left=0.50, right=0.955, top_in=1.05, bottom_in=0.55)
    ax.barh(range(len(counts)), counts.values, color=BLUE, height=0.5)
    for y, v in enumerate(counts.values):
        ax.text(v + 0.35, y, str(v), va="center", fontsize=10.5, fontweight="bold")
    row_labels(fig, ax, [rows[k] for k in counts.index])
    ax.invert_yaxis()
    ax.set_xlim(0, 20)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.axvline(0, color=MUTED, linewidth=1)
    fig.savefig(FIGS / "disclosure.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    FIGS.mkdir(parents=True, exist_ok=True)
    payer_vs_list()
    price_spread()
    disclosure()
    print("wrote", ", ".join(sorted(p.name for p in FIGS.glob("*.png"))))
