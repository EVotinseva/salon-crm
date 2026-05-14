import math

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error

from db.queries import get_all_devices, get_weekly_sales, save_forecast


#история продаж

def get_sales_history(device_id: int) -> pd.DataFrame:
    #возвращает dataframe с недельными агрегатами продаж
    rows = get_weekly_sales(device_id)
    if not rows:
        return pd.DataFrame(columns=["period_start", "quantity"])
    df = pd.DataFrame([dict(r) for r in rows])
    df["period_start"] = pd.to_datetime(df["period_start"])
    df["quantity"]     = df["quantity"].astype(int)
    return df.sort_values("period_start").reset_index(drop=True)


#построение признаков

def build_features(df: pd.DataFrame):
    #извлекает признаки из даты возвращает X и y для обучения
    origin = df["period_start"].iloc[0]
    weeks_since = ((df["period_start"] - origin).dt.days // 7).astype(int)

    X = pd.DataFrame({
        "week_of_year":      df["period_start"].dt.isocalendar().week.astype(int),
        "month":             df["period_start"].dt.month.astype(int),
        "is_q4":             df["period_start"].dt.month.isin([10, 11, 12]).astype(int),
        "weeks_since_start": weeks_since,
    }, index=df.index)

    y = df["quantity"].to_numpy(dtype=float)
    return X, y


#обучение модели

#минимум 4 недели истории для учебного проекта в реальной системе лучше 8
_MIN_SAMPLES = 4


def train_model(device_id: int) -> dict:
    #обучает линейную регрессию для устройства возвращает метрики и саму модель
    df = get_sales_history(device_id)
    n  = len(df)

    if n < _MIN_SAMPLES:
        return {
            "status":   "error",
            "reason":   "недостаточно данных",
            "n_samples": n,
            "history_df": df,
        }

    X, y = build_features(df)
    model = LinearRegression()
    model.fit(X, y)

    y_pred = model.predict(X)
    mae    = float(mean_absolute_error(y, y_pred))
    rmse   = math.sqrt(float(mean_squared_error(y, y_pred)))

    return {
        "status":     "ok",
        "model":      model,
        "mae":        round(mae, 2),
        "rmse":       round(rmse, 2),
        "history_df": df,
        "n_samples":  n,
    }


#прогноз на следующие периоды

def forecast_next_periods(
    model,
    last_date,
    n_periods: int = 4,
    n_history: int = 0,
) -> pd.DataFrame:
    #генерирует прогноз на n периодов вперёд от последней известной даты
    last_dt = pd.Timestamp(last_date)
    rows: list[dict] = []

    for i in range(1, n_periods + 1):
        future_date = last_dt + pd.Timedelta(weeks=i)
        month = future_date.month
        X_row = pd.DataFrame([{
            "week_of_year":      future_date.isocalendar()[1],
            "month":             month,
            "is_q4":             int(month in (10, 11, 12)),
            "weeks_since_start": n_history + i - 1,
        }])
        pred = model.predict(X_row)[0]
        rows.append({
            "period_start":      future_date,
            "forecasted_demand": int(max(0, round(pred))),
        })

    return pd.DataFrame(rows)


#запуск прогноза для всех устройств

def run_forecast_all_devices() -> list[dict]:
    #обучает модель и сохраняет прогнозы на 4 недели для каждого устройства
    devices = get_all_devices(in_stock_only=False)
    results: list[dict] = []

    for dev in devices:
        device_id   = int(dev["id"])
        device_name = dev["name"]

        result = train_model(device_id)

        if result["status"] != "ok":
            results.append({
                "device_id":      device_id,
                "name":           device_name,
                "status":         result.get("reason", "ошибка"),
                "mae":            None,
                "rmse":           None,
                "n_periods_saved": 0,
            })
            continue

        last_date    = result["history_df"]["period_start"].iloc[-1]
        forecast_df  = forecast_next_periods(
            result["model"], last_date,
            n_periods=4, n_history=result["n_samples"],
        )

        n_saved = 0
        for _, row in forecast_df.iterrows():
            try:
                save_forecast(device_id, row["period_start"].date(), float(row["forecasted_demand"]))
                n_saved += 1
            except Exception:
                pass

        results.append({
            "device_id":       device_id,
            "name":            device_name,
            "status":          "успешно",
            "mae":             result["mae"],
            "rmse":            result["rmse"],
            "n_periods_saved": n_saved,
        })

    return results
