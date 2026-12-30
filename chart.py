"""Draws one bar per year: how much warmer or colder the month was than normal."""

import calendar
import statistics

import matplotlib

matplotlib.use("Agg")  # save to a file, don't open a window
import matplotlib.pyplot as plt

from tools import NORMAL_YEARS, days_with_data, month_averages

WARM, COLD, TEXT, SOFT = "#ec4647", "#257de0", "#191919", "#666666"


def draw_chart(place, year, month, path):
    last_day = days_with_data(place, year, month)
    averages = month_averages(place, month, last_day)
    normal = statistics.mean(averages[y] for y in NORMAL_YEARS)
    differences = {y: value - normal for y, value in averages.items()}

    figure, axes = plt.subplots(figsize=(10, 5), dpi=150)
    colours = [WARM if d > 0 else COLD for d in differences.values()]
    # The chosen year is solid, the other years are paler.
    for (y, d), colour in zip(differences.items(), colours):
        axes.bar(y, d, width=0.75, color=colour, alpha=1 if y == year else 0.45)

    axes.axhline(0, color=SOFT, linewidth=1)
    axes.margins(y=0.12)
    axes.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    axes.set_axisbelow(True)
    axes.spines[["top", "right", "left", "bottom"]].set_visible(False)
    axes.tick_params(colors=SOFT, length=0)
    axes.set_ylabel("Difference from normal (°C)", color=SOFT)

    chosen = round(averages[year], 1) - round(normal, 1)
    name = calendar.month_name[month]
    figure.text(0.02, 0.93, f"{name} {year} in {place}: {abs(chosen):.1f} °C {'warmer' if chosen > 0 else 'colder'} than normal",
                color=TEXT, fontsize=14, fontweight="bold")
    figure.text(0.02, 0.88, f"{name} 1 to {last_day} of every year. 0 is the 1991 to 2020 average ({normal:.1f} °C). "
                f"Red is warmer, blue is colder. The solid bar is {year}.", color=SOFT, fontsize=10)
    figure.text(0.02, 0.01, "Data: SMHI, CC BY 4.0. Averages calculated by this project.",
                color=SOFT, fontsize=8)
    figure.tight_layout(rect=(0, 0.03, 1, 0.87))
    figure.savefig(path)
    plt.close(figure)
