
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pathlib import Path

output = Path("research_figures")
output.mkdir(exist_ok=True)

algorithms = [
    "LR", "RF", "MLP", "XGBoost", "AdaBoost"
]

metrics = {
    "Accuracy": [
        [78.36, 81.56, 81.31, 83.79, 66.36],
        [79.60, 82.82, 82.19, 84.95, 66.36]
    ],
    "Macro Precision": [
        [79.47, 83.16, 83.36, 86.16, 47.96],
        [80.65, 84.74, 85.12, 87.22, 47.96]
    ],
    "Macro Recall": [
        [82.89, 85.18, 83.62, 85.66, 49.71],
        [83.78, 85.44, 82.94, 86.43, 49.71]
    ],
    "Macro F1": [
        [80.83, 83.80, 83.39, 85.90, 45.34],
        [81.92, 84.93, 83.89, 86.81, 45.34]
    ],
    "High Urgency Recall": [
        [98.36, 97.82, 97.45, 97.36, 89.17],
        [98.45, 97.91, 98.45, 97.54, 89.17]
    ],
    "High Urgency Undertriage": [
        [1.64, 2.18, 2.55, 2.64, 10.83],
        [1.55, 2.09, 1.55, 2.46, 10.83]
    ]
}

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 10
})

x = np.arange(len(algorithms))
width = 0.35

for metric, values in metrics.items():

    fig, ax = plt.subplots(figsize=(7, 3.5))

    bars_a = ax.bar(
        x - width / 2,
        values[0],
        width,
        label="Model A",
        edgecolor="black"
    )

    bars_b = ax.bar(
        x + width / 2,
        values[1],
        width,
        label="Model B",
        edgecolor="black",
        hatch="//"
    )

    ax.bar_label(bars_a, fmt="%.2f", fontsize=7)
    ax.bar_label(bars_b, fmt="%.2f", fontsize=7)

    ax.set_xlabel("Classification Algorithm")
    ax.set_ylabel(f"{metric} (%)")
    ax.set_xticks(x)
    ax.set_xticklabels(algorithms)

    if metric == "High Urgency Undertriage":
        ax.set_ylim(0, 14)
    else:
        ax.set_ylim(0, 110)

    ax.legend(loc="upper center", ncol=2)
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)

    fig.tight_layout()

    filename = metric.lower().replace(" ", "_")

    fig.savefig(
        output / f"{filename}.png",
        dpi=600,
        bbox_inches="tight"
    )

    fig.savefig(
        output / f"{filename}.svg",
        bbox_inches="tight"
    )

    plt.close(fig)

# Export supporting numerical data
records = []

for metric, values in metrics.items():
    for i, algorithm in enumerate(algorithms):
        records.append({
            "Algorithm": algorithm,
            "Metric": metric,
            "Model A": values[0][i],
            "Model B": values[1][i]
        })

pd.DataFrame(records).to_csv(
    output / "model_metrics.csv",
    index=False
)

print("Research graphs generated successfully.")
print("Output directory:", output.resolve())
