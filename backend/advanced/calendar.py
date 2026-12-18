"""Calendar features use the local calendar date, never a UTC-shifted instant."""
import pandas as pd


def calendar_columns(df):
    data = df.copy()
    derived = {}
    for name, series in df.items():
        if pd.api.types.is_numeric_dtype(series):
            continue
        text = series.astype("string").str.strip()
        if not text.dropna().str.match(r"^\d{4}-\d\d-\d\d(?:$|[ T])").all():
            continue
        date = pd.to_datetime(text.str[:10], format="%Y-%m-%d", errors="coerce")
        if not date.notna().any():
            continue
        seasons = ("Winter", "Spring", "Summer", "Autumn")
        for key, values in {
            "weekday": date.dt.day_name(),
            "month": date.dt.month_name(),
            "weekend": date.dt.day_of_week.map({i: "Weekend" if i >= 5 else "Weekday" for i in range(7)}),
            "season": date.dt.month.map(lambda m: seasons[int(m) % 12 // 3], na_action="ignore"),
        }.items():
            label = key if key not in data else f"{name}_{key}"
            if label in data:
                continue
            data[label] = values
            derived[label] = f"Derived from {name}" + (" (Northern Hemisphere)" if key == "season" else "")
    return data, derived
