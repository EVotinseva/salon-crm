"""
Страница «Прогноз спроса» — только для управляющего.

Три секции:
    1. Запуск прогнозирования — расчёт по всем устройствам.
    2. Прогнозы по устройствам — график история+прогноз, таблица.
    3. Рекомендации по закупке — устройства с дефицитом.

session_state с префиксом fc_:
    fc_run_results — список dict от run_forecast_all_devices()
    fc_device_id — выбранное устройство (selectbox)
"""
import math
from datetime import date

import pandas as pd
import streamlit as st

from db.queries import get_all_devices, get_forecasts_by_device
from modules.auth import is_manager
from modules.forecasting import get_sales_history, run_forecast_all_devices, train_model


#форматирование

def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"


#секция 1: запуск прогнозирования

def _section_run() -> None:
    st.subheader("Запуск прогнозирования")
    st.caption(
        "Обучает LinearRegression для каждого устройства (минимум 4 недели продаж) "
        "и сохраняет прогноз спроса на следующие 4 недели."
    )

    if st.button("Рассчитать прогноз для всех устройств", type="primary"):
        with st.spinner("Обучаю модели..."):
            results = run_forecast_all_devices()
            st.session_state.fc_run_results = results
        st.rerun()

    run_results = st.session_state.get("fc_run_results")
    if not run_results:
        return

    ok_cnt  = sum(1 for r in run_results if r["status"] == "успешно")
    err_cnt = len(run_results) - ok_cnt

    col1, col2 = st.columns(2)
    col1.metric("Успешно обучено", ok_cnt)
    col2.metric("Недостаточно данных", err_cnt)

    df = pd.DataFrame([{
        "Устройство":        r["name"],
        "Статус":            r["status"],
        "MAE":               r["mae"] if r["mae"] is not None else "—",
        "RMSE":              r["rmse"] if r["rmse"] is not None else "—",
        "Периодов сохранено": r["n_periods_saved"],
    } for r in run_results])

    st.dataframe(df, use_container_width=True, hide_index=True)


#секция 2: прогнозы по устройству

def _section_device() -> None:
    st.subheader("Прогнозы по устройствам")

    devices = get_all_devices(in_stock_only=False)
    dev_map = {d["id"]: d["name"] for d in devices}
    dev_ids = [d["id"] for d in devices]

    if not dev_ids:
        st.info("Устройства не найдены.")
        return

    selected_id: int = st.selectbox(
        "Устройство",
        dev_ids,
        format_func=lambda k: dev_map.get(k, "—"),
        key="fc_device_id",
    )

    history_df   = get_sales_history(selected_id)
    db_forecasts = get_forecasts_by_device(selected_id)
    forecast_rows = [
        {
            "period_start":      row["period_start"],
            "forecasted_demand": row["forecasted_demand"],
            "actual_demand":     row["actual_demand"],
        }
        for row in db_forecasts
    ]
    forecast_db_df = (
        pd.DataFrame(forecast_rows) if forecast_rows
        else pd.DataFrame(columns=["period_start", "forecasted_demand", "actual_demand"])
    )

    if history_df.empty and forecast_db_df.empty:
        st.info("По данному устройству нет ни продаж, ни сохранённых прогнозов.")
        return

    #график
    hist_chart = pd.DataFrame(dtype=float)
    if not history_df.empty:
        hist_chart = (
            history_df
            .set_index("period_start")[["quantity"]]
            .rename(columns={"quantity": "История продаж"})
        )
        hist_chart.index = pd.to_datetime(hist_chart.index)
        hist_chart = hist_chart.astype(float)

    fore_chart = pd.DataFrame(dtype=float)
    if not forecast_db_df.empty:
        fc = forecast_db_df[forecast_db_df["forecasted_demand"].notna()].copy()
        fc["period_start"] = pd.to_datetime(fc["period_start"])
        fore_chart = (
            fc.set_index("period_start")[["forecasted_demand"]]
            .rename(columns={"forecasted_demand": "Прогноз"})
            .astype(float)
        )

    chart_df = hist_chart.join(fore_chart, how="outer").sort_index() if not hist_chart.empty else fore_chart
    if not chart_df.empty:
        #apply(pd.to_numeric) финально убирает Decimal/None → NaN
        chart_df = chart_df.apply(pd.to_numeric, errors="coerce")
        st.line_chart(chart_df, height=300)

    #таблица прогнозов
    if forecast_db_df.empty:
        st.info("Прогнозы не рассчитаны. Запустите прогнозирование в секции выше.")
        return

    today  = date.today()
    future = forecast_db_df[
        pd.to_datetime(forecast_db_df["period_start"]).dt.date >= today
    ].copy()

    if future.empty:
        st.caption("Нет прогнозов на будущие периоды — запустите пересчёт.")
    else:
        st.markdown("**Прогноз на следующие периоды:**")
        table = pd.DataFrame({
            "Период (нед. с)": [
                d.strftime("%d.%m.%Y") if hasattr(d, "strftime")
                else pd.Timestamp(d).strftime("%d.%m.%Y")
                for d in future["period_start"]
            ],
            "Прогноз, шт.": future["forecasted_demand"].fillna(0).astype(int).tolist(),
            "Факт, шт.": [
                int(v) if pd.notna(v) else "—"
                for v in future["actual_demand"]
            ],
        })
        st.dataframe(table, use_container_width=True, hide_index=True)

    #качество модели
    with st.expander("Качество модели"):
        result = train_model(selected_id)
        if result["status"] == "ok":
            col1, col2, col3 = st.columns(3)
            col1.metric("Недель в истории", result["n_samples"])
            col2.metric("MAE",  f"{result['mae']:.2f} шт.")
            col3.metric("RMSE", f"{result['rmse']:.2f} шт.")
        else:
            st.warning(
                f"Модель не обучена: {result.get('reason', '—')}. "
                f"Данных: {result['n_samples']} нед. (минимум 4)."
            )


#секция 3: рекомендации по закупке

def _section_restock() -> None:
    st.subheader("Рекомендации по закупке")
    st.caption("Устройства, где прогнозируемый спрос на 4 недели превышает текущий остаток.")

    devices = get_all_devices(in_stock_only=False)
    today   = date.today()
    rows: list[dict] = []

    for dev in devices:
        db_fc = get_forecasts_by_device(int(dev["id"]))
        future_fc = [
            r for r in db_fc
            if r["period_start"] and r["period_start"] >= today
        ][:4]

        if not future_fc:
            continue

        total_forecast = sum(
            float(r["forecasted_demand"]) for r in future_fc
            if r["forecasted_demand"] is not None
        )
        stock = int(dev["stock_quantity"])

        if total_forecast <= stock:
            continue

        deficit     = total_forecast - stock
        recommended = math.ceil(deficit * 1.2)

        rows.append({
            "_stock_zero":           stock == 0,
            "Устройство":            dev["name"],
            "Категория":             dev.get("category_name", "—"),
            "Остаток, шт.":          stock,
            "Прогноз (4 нед), шт.":  int(round(total_forecast)),
            "Рекомендуемая закупка": recommended,
            "Статус":                "Нет в наличии" if stock == 0 else "Дефицит",
        })

    if not rows:
        st.success("По всем устройствам остатки покрывают прогнозируемый спрос.")
        return

    df         = pd.DataFrame(rows)
    display_df = df.drop(columns=["_stock_zero"])

    def _highlight(row: pd.Series) -> list[str]:
        bg = "background-color: #ffe0e0" if df.at[row.name, "_stock_zero"] else ""
        return [bg] * len(row)

    styled = display_df.style.apply(_highlight, axis=1)

    st.dataframe(
        styled,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Остаток, шт.": st.column_config.NumberColumn(
                "Остаток, шт.", help="Текущий остаток на складе",
            ),
            "Прогноз (4 нед), шт.": st.column_config.NumberColumn(
                "Прогноз спроса, шт.", help="Суммарный прогноз на 4 недели",
            ),
            "Рекомендуемая закупка": st.column_config.NumberColumn(
                "Закупить, шт.", help="Дефицит + 20% буфер, округлено вверх",
            ),
            "Статус": st.column_config.TextColumn("Статус"),
        },
    )
    st.caption(f"Найдено устройств с дефицитом: {len(rows)}")


#главная функция

def show() -> None:
    st.header("Прогноз спроса")
    employee = st.session_state.get("employee", {})

    if not is_manager(employee):
        st.error("Доступ разрешён только управляющему.")
        return

    _section_run()
    st.divider()
    _section_device()
    st.divider()
    _section_restock()
