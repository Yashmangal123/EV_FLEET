"""Audit ev_charging_dataset.csv and location_dataset.csv and map columns to model parameters."""
import pandas as pd

from project_io import LOCATION_FILE, RESULTS, read_ev, write_json


COLUMN_MAPPING = {
    "Date_Time": "Timestamp -> extract hour-of-day (0-23) for load & queue baselines",
    "Battery_Capacity_kWh": "Vehicle battery size B_k (kWh)",
    "State_of_Charge_%": "Initial battery state of charge soc0_k (converted to 0-1)",
    "Energy_Consumption_Rate_kWh/km": "Vehicle base energy consumption rate cons_k (kWh/km)",
    "Charging_Rate_kW": "Vehicle max charging power P_k (kW) & station max rate P_station",
    "Station_Capacity_EV": "Number of charging plugs per station plugs_s",
    "Charging_Load_kW": "Background station load forecast Lhat(s, tau) & std sigma(s, tau)",
    "Queue_Time_mins": "Baseline station queue waiting time forecast Qhat(s, tau)",
    "Traffic_Data": "Traffic index -> adjusts driving speed & energy consumption factor",
    "Temperature_C": "Ambient temperature -> adjusts HVAC energy consumption factor",
    "Location": "Node name on the 31-location map",
    "Type": "Node type ('Power Plant' nodes D, M, V, AB host charging stations)",
    "Coordinates": "2D '(x, y)' map coordinates -> Euclidean * 1.25 road distance (km)",
}


def audit_dataframe(df: pd.DataFrame, name: str) -> dict:
    summary = {
        "name": name,
        "rows": int(len(df)),
        "cols": int(df.shape[1]),
        "columns": {},
    }
    print(f"\n=== {name}: {len(df)} rows x {df.shape[1]} columns ===")
    for col in df.columns:
        dtype = str(df[col].dtype)
        missing = int(df[col].isna().sum())
        nunique = int(df[col].nunique())
        entry = {"dtype": dtype, "missing": missing, "nunique": nunique}
        if pd.api.types.is_numeric_dtype(df[col]):
            entry.update({
                "min": float(df[col].min()),
                "mean": float(df[col].mean()),
                "std": float(df[col].std()),
                "max": float(df[col].max()),
            })
            rng_str = f"[{entry['min']:.3f}, {entry['max']:.3f}] (mean={entry['mean']:.3f})"
        else:
            sample = df[col].dropna().astype(str).head(2).tolist()
            entry["sample"] = sample
            rng_str = f"nunique={nunique}, sample={sample}"
        summary["columns"][col] = entry
        print(f"  {col:32s} | {dtype:10s} | miss={missing:3d} | {rng_str}")
    return summary


def main():
    ev = read_ev()
    loc = pd.read_csv(LOCATION_FILE)

    ev_audit = audit_dataframe(ev, "ev_charging_dataset.csv")
    loc_audit = audit_dataframe(loc, "location_dataset.csv")

    soc_below_15 = float((ev["State_of_Charge_%"] < 15.0).mean() * 100.0)
    corr_load_traffic = float(ev["Charging_Load_kW"].corr(ev["Traffic_Data"]))
    corr_load_temp = float(ev["Charging_Load_kW"].corr(ev["Temperature_C"]))
    corr_queue_load = float(ev["Queue_Time_mins"].corr(ev["Charging_Load_kW"]))
    station_types = loc["Type"].value_counts().to_dict()

    print("\n=== Key Diagnostics ===")
    print(f"  EV rows with SOC < 15%: {soc_below_15:.2f}%")
    print(f"  Corr(Charging_Load_kW, Traffic_Data): {corr_load_traffic:.4f}")
    print(f"  Corr(Charging_Load_kW, Temperature_C): {corr_load_temp:.4f}")
    print(f"  Corr(Queue_Time_mins, Charging_Load_kW): {corr_queue_load:.4f}")
    print(f"  Location types: {station_types}")

    print("\n=== Column -> Model Parameter Mapping ===")
    for col, desc in COLUMN_MAPPING.items():
        print(f"  {col:32s} -> {desc}")

    output = {
        "ev_audit": ev_audit,
        "loc_audit": loc_audit,
        "diagnostics": {
            "soc_below_15_pct": soc_below_15,
            "first_timestamp": str(ev["Date_Time"].min()),
            "last_timestamp": str(ev["Date_Time"].max()),
            "duplicate_timestamps": int(ev["Date_Time"].duplicated().sum()),
            "corr_load_traffic": corr_load_traffic,
            "corr_load_temp": corr_load_temp,
            "corr_queue_load": corr_queue_load,
            "location_type_counts": station_types,
        },
        "column_mapping": COLUMN_MAPPING,
    }
    write_json(RESULTS / "data_audit.json", output)
    print("\nSaved results/data_audit.json")


if __name__ == "__main__":
    main()
