"""Chronological load and queue forecast benchmark with calendar-only predictors."""
import os

from project_io import FIGURES, RESULTS, ROOT, read_ev, write_json

os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".mplconfig"))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from threadpoolctl import threadpool_limits



def temporal_split(frame):
    ordered = frame.sort_values("Date_Time", kind="stable")
    cutoff = ordered["Date_Time"].iloc[int(len(ordered) * 0.8)]
    train, test = ordered[ordered["Date_Time"] < cutoff], ordered[ordered["Date_Time"] >= cutoff]
    if train.empty or test.empty:
        raise ValueError("Forecasting requires distinct training and holdout timestamps")
    return train, test


def evaluate_target(train, test, features, target, seed=0):
    hour_means = train.groupby("Hour")[target].mean()
    predictions = {"hour_of_day_avg": test["Hour"].map(hour_means).fillna(train[target].mean())}
    models = {"ridge": Ridge(alpha=1.0),
              "grad_boost": HistGradientBoostingRegressor(max_depth=4, max_iter=100,
                                                           early_stopping=False, random_state=seed)}
    with threadpool_limits(limits=1):
        for name, model in models.items():
            predictions[name] = model.fit(train[features], train[target]).predict(test[features])
    return {name: {"mae": float(mean_absolute_error(test[target], values)),
                   "rmse": float(root_mean_squared_error(test[target], values))}
            for name, values in predictions.items()}


def main():
    ev = read_ev()
    ev["Date_Time"] = pd.to_datetime(ev["Date_Time"])
    ev["Hour"] = ev["Date_Time"].dt.hour
    for label, values, period in [("hour", ev["Hour"], 24), ("weekday", ev["Date_Time"].dt.day_of_week, 7),
                                  ("season", ev["Date_Time"].dt.day_of_year - 1, 365.2425)]:
        ev[f"sin_{label}"] = np.sin(2 * np.pi * values / period)
        ev[f"cos_{label}"] = np.cos(2 * np.pi * values / period)
    features = [c for c in ev if c.startswith(("sin_", "cos_"))]
    train, test = temporal_split(ev)
    out = {"split": dict(train_rows=len(train), test_rows=len(test), train_end=str(train["Date_Time"].max()),
                         test_start=str(test["Date_Time"].min()), test_end=str(test["Date_Time"].max()),
                         features=features)}
    print(f"Chronological split | {len(train)} training rows through {out['split']['train_end']} "
          f"| {len(test)} holdout rows from {out['split']['test_start']}")
    targets = [("Charging_Load_kW", "Load (kW)"), ("Queue_Time_mins", "Queue (min)")]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5))
    hours = np.arange(24)
    series = train.groupby("Hour")["Charging_Load_kW"]
    load_mean, spread = series.mean().reindex(hours), series.std().reindex(hours)
    axes[0].plot(hours, load_mean, label="Hourly mean")
    axes[0].fill_between(hours, load_mean - spread, load_mean + spread, alpha=0.2, label="±1 SD")
    axes[0].set(xlabel="Hour of day", ylabel="Load (kW)", title="Training load profile")
    axes[0].legend()
    for (target, label), ax in zip(targets, axes[1:]):
        metrics = out[target] = evaluate_target(train, test, features, target)
        for name, values in metrics.items():
            print(f"{target} | {name} | MAE={values['mae']:.4f} | RMSE={values['rmse']:.4f}")
        bars = ax.bar(["Hour average", "Ridge", "Boosting"], [m["mae"] for m in metrics.values()])
        ax.bar_label(bars, fmt="%.3f", padding=3)
        ax.set(ylabel=f"MAE · {label}", title="Chronological holdout")
        ax.margins(y=0.15)
    for ax in axes:
        ax.grid(axis="y", alpha=0.25)
    out["hourly_load_mean"] = load_mean.tolist()
    out["hourly_load_std"] = spread.tolist()
    out["hourly_queue_mean"] = train.groupby("Hour")["Queue_Time_mins"].mean().reindex(hours).tolist()
    FIGURES.mkdir(exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIGURES / "forecast_comparison.png", dpi=180)
    plt.close(fig)
    write_json(RESULTS / "forecast_results.json", out)
    print("Saved results/forecast_results.json and figures/forecast_comparison.png")


if __name__ == "__main__":
    main()
