"""Matplotlib charts. Matplotlib is optional: without it the apps still run."""
import io

try:
    from matplotlib.figure import Figure  # no GUI window or global state needed
except ImportError:
    Figure = None

from .analytics import location_summary, summary, weekly_trend
from .insights import rank_hotspots

BLUE = "#2a78d6"
MISSING = "Matplotlib is not installed, so charts are unavailable."


def available():
    return Figure is not None


def _bar(labels, values, title, xlabel):
    figure = Figure(figsize=(8, max(3, 0.4 * len(labels) + 1)), layout="constrained")
    axis = figure.subplots()
    bars = axis.barh(labels, values, color=BLUE)
    axis.bar_label(bars, padding=3)
    axis.invert_yaxis()
    axis.set(title=title, xlabel=xlabel)
    axis.spines[["top", "right"]].set_visible(False)
    axis.margins(x=0.1)
    return figure


def build_charts(reports):
    """Return {name: Figure}. Empty if there is no data or no Matplotlib."""
    if not reports or not available():
        return {}
    top = sorted(location_summary(reports), key=lambda r: -r["Reports"])[:10]
    categories = summary(reports)["categories"]
    charts = {
        "locations": _bar([r["Location"] for r in top], [r["Reports"] for r in top],
                          "Most reported locations (top 10)", "Reports"),
        "categories": _bar(list(categories), list(categories.values()),
                           "Reports by category", "Reports"),
    }
    hot = [r for r in rank_hotspots(reports) if r["Priority"] > 0][:8]
    if hot:
        charts["priority"] = _bar([r["Location"] for r in hot], [r["Priority"] for r in hot],
                                  "Priority hotspots (0-100, higher = clean first)",
                                  "Priority score")
    trend = weekly_trend(reports)
    weeks = [t[0][5:] for t in trend]
    figure = Figure(figsize=(8, 6), layout="constrained")
    counts, ratings = figure.subplots(2, 1, sharex=True)
    counts.bar(weeks, [t[1] for t in trend], color=BLUE)
    counts.set(title="Reports per week", ylabel="Reports")
    ratings.plot(weeks, [float("nan") if t[2] is None else t[2] for t in trend],
                 marker="o", color=BLUE)
    ratings.set(title="Average rating per week", ylabel="Rating (1-5)",
                xlabel="Week starting (MM-DD)", ylim=(1, 5.2))
    ratings.tick_params(axis="x", rotation=45)
    charts["trend"] = figure
    return charts


def to_png(figure):
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=150)
    return buffer.getvalue()
