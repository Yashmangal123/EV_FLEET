"""Forecast Charging_Load_kW and Queue_Time_mins: Hour-of-Day Average vs Ridge vs Gradient Boosting."""
import json
import os
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.model_selection import train_test_split


def evaluate_target(df: pd.DataFrame, features: list[str], target: str, seed: int = 0):
    X = df[features].to_numpy()
    y = df[target].to_numpy()
    hours = df["Hour"].to_numpy()

    X_tr, X_te, y_tr, y_te, h_tr, h_te = train_test_split(
        X, y, hours, test_size=0.2, random_state=seed
    )

    hour_means = pd.Series(y_tr).groupby(h_tr).mean().to_dict()
    global_mean = float(np.mean(y_tr))
    pred_hod = np.array([hour_means.get(h, global_mean) for h in h_te])

    ridge = Ridge(alpha=1.0)
    ridge.fit(X_tr, y_tr)
    pred_ridge = ridge.predict(X_te)

    gbr = HistGradientBoostingRegressor(max_depth=4, max_iter=100, random_state=seed)
    gbr.fit(X_tr, y_tr)
    pred_gbr = gbr.predict(X_te)

    metrics = {}
    for name, pred in [("hour_of_day_avg", pred_hod), ("ridge", pred_ridge), ("grad_boost", pred_gbr)]:
        metrics[name] = {
            "mae": float(mean_absolute_error(y_te, pred)),
            "rmse": float(root_mean_squared_error(y_te, pred)),
        }
    return metrics, hour_means


def main():
    os.makedirs("results", exist_ok=True)
    os.makedirs("figures", exist_ok=True)

    ev = pd.read_csv("ev_charging_dataset.csv")
    ev["Hour"] = pd.to_datetime(ev["Date_Time"]).dt.hour
    ev["Sin_Hour"] = np.sin(2 * np.pi * ev["Hour"] / 24.0)
    ev["Cos_Hour"] = np.cos(2 * np.pi * ev["Hour"] / 24.0)

    features = ["Sin_Hour", "Cos_Hour", "Traffic_Data", "Temperature_C", "Fleet_Size", "Station_Capacity_EV"]

    load_metrics, _ = evaluate_target(ev, features, "Charging_Load_kW")
    queue_metrics, _ = evaluate_target(ev, features, "Queue_Time_mins")

    print("=== Forecasting Results (20% Holdout Test Set) ===")
    for target_name, m in [("Charging_Load_kW", load_metrics), ("Queue_Time_mins", queue_metrics)]:
        print(f"\nTarget: {target_name}")
        for model_name, vals in m.items():
            print(f"  {model_name:18s} | MAE = {vals['mae']:.4f} | RMSE = {vals['rmse']:.4f}")

    hours = np.arange(24)
    load_mean_hr = ev.groupby("Hour")["Charging_Load_kW"].mean().reindex(hours).to_numpy()
    load_std_hr = ev.groupby("Hour")["Charging_Load_kW"].std().reindex(hours).to_numpy()
    queue_mean_hr = ev.groupby("Hour")["Queue_Time_mins"].mean().reindex(hours).to_numpy()

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    axes[0].plot(hours, load_mean_hr, marker="o", color="#1f77b4", label="Hourly Mean Load (kW)")
    axes[0].fill_between(hours, load_mean_hr - load_std_hr, load_mean_hr + load_std_hr,
                         alpha=0.2, color="#1f77b4", label="±1 Std Dev (uncertainty)")
    axes[0].set_title("Hourly Background Load Profile (Flat Signal, High Spread)")
    axes[0].set_xlabel("Hour of Day")
    axes[0].set_ylabel("Charging Load (kW)")
    axes[0].grid(alpha=0.3)
    axes[0].legend()

    models = ["Hour Avg", "Ridge", "GradBoost"]
    maes = [load_metrics["hour_of_day_avg"]["mae"], load_metrics["ridge"]["mae"], load_metrics["grad_boost"]["mae"]]
    bars = axes[1].bar(models, maes, color=["#2ca02c", "#ff7f0e", "#9467bd"], width=0.5)
    axes[1].set_title("Charging Load Forecast Test MAE (kW)")
    axes[1].set_ylabel("Mean Absolute Error (kW)")
    axes[1].set_ylim(0, max(maes) * 1.25)
    for b, v in zip(bars, maes):
        axes[1].text(b.get_x() + b.get_width() / 2, v + 0.2, f"{v:.2f}", ha="center", fontweight="bold")
    axes[1].grid(axis="y", alpha=0.3)

    plt.tight_layout()
    plt.savefig("figures/forecast_comparison.png", dpi=200)
    plt.close()

    out = {
        "Charging_Load_kW": load_metrics,
        "Queue_Time_mins": queue_metrics,
        "hourly_load_mean": load_mean_hr.tolist(),
        "hourly_load_std": load_std_hr.tolist(),
        "hourly_queue_mean": queue_mean_hr.tolist(),
    }
    with open("results/forecast_results.json", "w") as f:
        json.dump(out, f, indent=2)
    print("\nSaved results/forecast_results.json and figures/forecast_comparison.png")


if __name__ == "__main__":
    main()
