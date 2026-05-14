"""
Страница «Дашборд» — только для управляющего.

Пять секций:
    1. Ключевые метрики текущего месяца
    2. Динамика выручки по дням (plotly line)
    3. Рейтинг сотрудников за период
    4. Состояние склада с цветовой индикацией
    5. Конверсия рекомендаций (plotly bar)

session_state с префиксом db_:
    db_period — выбранный период (30 / 90 / 180 дней)
"""
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from db.queries import (
get_dashboard_metrics,
get_employee_stats,
get_recommendations_stats,
get_revenue_by_day,
get_stock_status,
)
from modules.auth import is_manager

#константы

_PERIODS = {
"Последние 30 дней": 30,
"Последние 90 дней": 90,
"Последние 180 дней": 180,
}

_PLOTLY_THEME = "plotly_white"
_COLOR_PRIMARY = "#1f77b4"
_COLOR_SECONDARY = "#ff7f0e"
_COLOR_SUCCESS = "#2ca02c"

#форматирование

def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"


def _stock_icon(qty: int) -> str:
    if qty == 0:
        return ""
    if qty <= 3:
        return ""
    return ""


#секция 1: ключевые метрики

def _section_metrics() -> None:
    st.subheader(" Ключевые метрики")
    st.caption(f"Продажи — текущий месяц ({date.today().strftime('%B %Y')}). Клиенты — последние 30 дней.")

    m = get_dashboard_metrics()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(" Выручка за месяц", _fmt_money(m["revenue"]))
    c2.metric(" Продаж за месяц", int(m["sale_count"]))
    c3.metric(" Средний чек", _fmt_money(m["avg_check"]))
    c4.metric(" Новых клиентов (30 дн.)", int(m["new_count"]))


#секция 2: динамика выручки

def _section_revenue() -> None:
    st.subheader(" Динамика выручки")

    period_label: str = st.selectbox(
    "Период",
    list(_PERIODS.keys()),
    key="db_period",
    )
    days = _PERIODS[period_label]
    d_from = date.today() - timedelta(days=days)

    rows = get_revenue_by_day(d_from)

    if not rows:
        st.info("За выбранный период продаж не найдено.")
        return

    df = pd.DataFrame([{
    "Дата": r["sale_date"],
    "Выручка": float(r["revenue"]),
    } for r in rows])

    fig = px.line(
    df, x="Дата", y="Выручка",
    markers=True,
    labels={"Выручка": "Выручка, ₽"},
    template=_PLOTLY_THEME,
    color_discrete_sequence=[_COLOR_PRIMARY],
    )
    fig.update_traces(line_width=2, marker_size=6)
    fig.update_layout(
    hovermode="x unified",
    yaxis_tickformat=",.0f",
    margin=dict(l=0, r=0, t=20, b=0),
    )
    st.plotly_chart(fig, use_container_width=True)

    total = df["Выручка"].sum()
    avg = df["Выручка"].mean()
    col1, col2, col3 = st.columns(3)
    col1.metric("Итого за период", _fmt_money(total))
    col2.metric("Ср. выручка в день", _fmt_money(avg))
    col3.metric("Дней с продажами", len(df))


#секция 3: рейтинг сотрудников

def _section_employees() -> None:
    st.subheader(" Рейтинг сотрудников")

    days = _PERIODS.get(st.session_state.get("db_period", "Последние 30 дней"), 30)
    d_from = date.today() - timedelta(days=days)

    rows = get_employee_stats(d_from)
    if not rows:
        st.info("Нет данных за выбранный период.")
        return

    df = pd.DataFrame([{
    "Сотрудник": r["employee_name"],
    "Должность": r["position"],
    "Продаж": int(r["sale_count"]),
    "Выручка, ₽": int(r["revenue"]),
    "Средний чек, ₽": int(r["avg_check"]),
    "Подключений тарифов": int(r["connections_count"]),
    } for r in rows])

    st.dataframe(
    df,
    use_container_width=True,
    hide_index=True,
    height=350,
    column_config={
    "Выручка, ₽": st.column_config.NumberColumn("Выручка, ₽", format="%d ₽"),
    "Средний чек, ₽": st.column_config.NumberColumn("Средний чек, ₽", format="%d ₽"),
    },
    )


#секция 4: состояние склада

def _section_stock() -> None:
    st.subheader(" Состояние склада")

    rows = get_stock_status()
    if not rows:
        st.info("Устройства не найдены.")
        return

    df = pd.DataFrame([{
    "": _stock_icon(r["stock_quantity"]), # статус-иконка
    "Устройство": r["name"],
    "Категория": r["category_name"],
    "Производитель": r["manufacturer"] or "—",
    "Остаток, шт.": int(r["stock_quantity"]),
    "Цена, ₽": int(r["current_price"]),
    } for r in rows])

    st.dataframe(
    df,
    use_container_width=True,
    hide_index=True,
    height=350,
    column_config={
    "": st.column_config.TextColumn(
    "Статус",
    help=" норма (4+) мало (1-3) нет в наличии",
    width="small",
    ),
    "Остаток, шт.": st.column_config.NumberColumn(
    "Остаток, шт.",
    help="Текущий остаток на складе",
    ),
    "Цена, ₽": st.column_config.NumberColumn(
    "Цена, ₽", format="%d ₽",
    ),
    },
    )

    out_of_stock = sum(1 for r in rows if r["stock_quantity"] == 0)
    low_stock = sum(1 for r in rows if 1 <= r["stock_quantity"] <= 3)
    ok_stock = sum(1 for r in rows if r["stock_quantity"] >= 4)

    c1, c2, c3 = st.columns(3)
    c1.metric(" Нет в наличии", out_of_stock)
    c2.metric(" Мало (1–3 шт.)", low_stock)
    c3.metric(" В норме (4+)", ok_stock)


#секция 5: конверсия рекомендаций

def _section_recommendations() -> None:
    st.subheader(" Конверсия рекомендаций")

    rows = get_recommendations_stats()
    if not rows:
        st.info("Рекомендаций пока нет.")
        return

    #Сводные метрики
    total_all = sum(int(r["total"]) for r in rows)
    accepted_all = sum(int(r["accepted"]) for r in rows)
    conv_all = round(100 * accepted_all / total_all, 1) if total_all else 0

    c1, c2, c3 = st.columns(3)
    c1.metric("Всего рекомендаций", total_all)
    c2.metric("Принято", accepted_all)
    c3.metric("Общая конверсия", f"{conv_all} %")

    #Bar chart: разбивка по типу
    df_bar = pd.DataFrame([{
    "Тип": "Тариф" if r["type"] == "тариф" else "Устройство",
    "Всего": int(r["total"]),
    "Принято": int(r["accepted"]),
    "Отклонено": int(r["total"]) - int(r["accepted"]),
    "Конверсия, %": float(r["conversion_pct"] or 0),
    } for r in rows])

    fig = go.Figure()
    fig.add_bar(
    name="Принято",
    x=df_bar["Тип"],
    y=df_bar["Принято"],
    marker_color=_COLOR_SUCCESS,
    text=df_bar["Принято"],
    textposition="inside",
    )
    fig.add_bar(
    name="Отклонено",
    x=df_bar["Тип"],
    y=df_bar["Отклонено"],
    marker_color="#d62728",
    text=df_bar["Отклонено"],
    textposition="inside",
    )
    fig.update_layout(
    barmode="stack",
    template=_PLOTLY_THEME,
    legend=dict(orientation="h", yanchor="bottom", y=1.02),
    yaxis_title="Количество",
    margin=dict(l=0, r=0, t=30, b=0),
    height=300,
    )
    st.plotly_chart(fig, use_container_width=True)

    #Детальная таблица
    detail = pd.DataFrame([{
    "Тип": "Тариф" if r["type"] == "тариф" else "Устройство",
    "Всего": int(r["total"]),
    "Принято": int(r["accepted"]),
    "Конверсия, %": float(r["conversion_pct"] or 0),
    } for r in rows])
    st.dataframe(detail, use_container_width=True, hide_index=True)


#главная функция

def show() -> None:
    st.header("Дашборд")
    employee = st.session_state.get("employee", {})

    if not is_manager(employee):
        st.error("Доступ разрешён только управляющему.")
        return

    _section_metrics()
    st.divider()
    _section_revenue()
    st.divider()
    _section_employees()
    st.divider()
    _section_stock()
    st.divider()
    _section_recommendations()
