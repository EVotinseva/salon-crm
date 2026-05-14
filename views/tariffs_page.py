"""
Страница «Тарифы»: выбор клиента → каталог → подключение → справочник (управляющий).

session_state с префиксом st_:
    st_client          — выбранный клиент (dict)
    st_selected_tariff — тариф, выбранный для подключения
    st_conn_success    — dict с деталями успешного подключения
    st_show_add_form   — показывать ли форму добавления тарифа (управляющий)
"""
from datetime import date

import pandas as pd
import streamlit as st

from db.queries import (
    archive_tariff,
    create_tariff,
    create_tariff_connection,
    get_active_tariffs,
    get_all_clients,
    get_all_operators,
    get_all_tariffs,
)
from modules.auth import is_manager

#константы

_CONN_TYPES = {
    "Новое подключение": "новое",
    "Смена тарифа":      "смена",
    "Перенос номера (MNP)": "MNP",
}

#форматирование

def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"


def _fmt_num(v, suffix: str = "") -> str:
    if v is None: return "∞"
    if v == 0:    return "нет"
    return f"{v}{suffix}"


def _fmt_phone(p: str | None) -> str:
    return p or "—"


#шаг 1: выбор клиента

def _show_client_selector() -> None:
    """Блок выбора клиента вверху страницы. Управляет st_client."""
    client = st.session_state.get("st_client")

    if client:
        name = " ".join(filter(None, [
            client.get("last_name"), client.get("first_name"), client.get("middle_name"),
        ]))
        col_info, col_btn = st.columns([5, 1])
        col_info.info(f"**Клиент:** {name} — {_fmt_phone(client.get('phone'))}")
        if col_btn.button("Сменить", key="st_change_client"):
            for k in ("st_client", "st_selected_tariff", "st_conn_success",
                      "st_cp_pick", "st_cp_search"):
                st.session_state.pop(k, None)
            st.rerun()
        return

    with st.container(border=True):
        st.markdown("**Шаг 1 — Выберите клиента**")
        search  = st.text_input(
            "Поиск клиента",
            placeholder="Начните вводить имя или телефон...",
            key="st_cp_search",
        )
        clients = get_all_clients(search_name=search.strip() or None)

        if not clients:
            st.caption("Клиентов по запросу не найдено." if search else "База клиентов пуста.")
            return

        cmap    = {c["id"]: dict(c) for c in clients}
        options = [None] + [c["id"] for c in clients]

        def fmt(cid):
            if cid is None:
                return f"— выберите из {len(clients)} —"
            c    = cmap[cid]
            name = " ".join(filter(None, [c.get("last_name"), c.get("first_name"), c.get("middle_name")]))
            return f"{name} — {c['phone']}"

        chosen = st.selectbox("Клиент", options, format_func=fmt, key="st_cp_pick")
        if chosen:
            if st.button("Выбрать клиента", type="primary"):
                st.session_state.st_client = cmap[chosen]
                st.rerun()


#шаг 2: каталог тарифов

def _show_catalog(client: dict) -> None:
    st.subheader("Шаг 2 — Выберите тариф")

    operators  = get_all_operators()
    op_map     = {o["id"]: o["name"] for o in operators}
    op_ids     = [None] + [o["id"] for o in operators]

    col_op, col_fee = st.columns([2, 3])
    selected_op = col_op.selectbox(
        "Оператор",
        op_ids,
        format_func=lambda k: "Все операторы" if k is None else op_map.get(k, "—"),
        key="st_op_filter",
    )
    fee_range: tuple[int, int] = col_fee.slider(
        "Абонентская плата (₽)",
        min_value=0, max_value=1500,
        value=(0, 1500), step=50,
        key="st_fee_filter",
    )

    tariffs  = get_active_tariffs(operator_id=selected_op)
    min_fee, max_fee = fee_range
    filtered = [t for t in tariffs if min_fee <= float(t["monthly_fee"]) <= max_fee]

    if not filtered:
        st.info("По выбранным фильтрам тарифов не найдено.")
        return

    COLS = [2, 3, 2, 1, 1, 1, 1.5]
    hdr  = st.columns(COLS)
    for col, label in zip(hdr, ["Оператор", "Тариф", "Плата/мес", "Интернет", "Минуты", "SMS", ""]):
        col.markdown(f"**{label}**")

    for t in filtered:
        row = st.columns(COLS)
        row[0].write(t["operator_name"])
        row[1].write(t["name"])
        row[2].write(_fmt_money(t["monthly_fee"]))
        row[3].write(_fmt_num(t["internet_gb"], " ГБ"))
        row[4].write(_fmt_num(t["minutes"], " мин"))
        row[5].write(_fmt_num(t["sms"]))
        if row[6].button("Подключить", key=f"st_btn_{t['id']}", use_container_width=True):
            st.session_state.st_selected_tariff = dict(t)
            st.session_state.pop("st_conn_success", None)
            st.rerun()

    st.caption(f"Показано: {len(filtered)} тарифов")


#шаг 3: форма подключения

def _show_connection_form(tariff: dict, client: dict, employee: dict) -> None:
    st.divider()
    st.subheader("Шаг 3 — Оформление подключения")

    with st.container(border=True):
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Оператор",  tariff["operator_name"])
        col2.metric("Плата/мес", _fmt_money(tariff["monthly_fee"]))
        col3.metric("Интернет",  _fmt_num(tariff["internet_gb"], " ГБ"))
        col4.metric("Минуты",    _fmt_num(tariff["minutes"]))
        st.markdown(f"#### {tariff['name']}")

    if st.button("Выбрать другой тариф", key="st_cancel_conn"):
        st.session_state.pop("st_selected_tariff", None)
        st.rerun()

    with st.form("st_conn_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        subscriber_phone = col1.text_input(
            "Номер абонента *",
            value=client.get("phone", ""),
            placeholder="+79001234567",
            help="Номер, на который подключается тариф",
        )
        conn_type_label = col2.selectbox("Тип подключения", list(_CONN_TYPES.keys()))
        submitted = st.form_submit_button(
            "Оформить подключение", type="primary", use_container_width=True,
        )

    if not submitted:
        return

    if not subscriber_phone.strip():
        st.error("Укажите номер абонента.")
        return

    full_name = " ".join(filter(None, [
        client.get("last_name"), client.get("first_name"), client.get("middle_name"),
    ]))

    try:
        conn = create_tariff_connection(
            client_id=client["id"],
            employee_id=employee["id"],
            tariff_id=tariff["id"],
            phone_number=subscriber_phone.strip(),
            connection_type=_CONN_TYPES[conn_type_label],
        )
        st.session_state.st_conn_success = {
            "conn_id":     conn["id"],
            "tariff_name": tariff["name"],
            "operator":    tariff["operator_name"],
            "client_name": full_name,
            "phone":       subscriber_phone.strip(),
            "conn_type":   conn_type_label,
            "conn_date":   date.today(),
        }
        st.session_state.pop("st_selected_tariff", None)
        st.rerun()
    except Exception as exc:
        st.error(f"Ошибка при подключении тарифа: {exc}")


#экран успешного подключения

def _show_conn_success(data: dict) -> None:
    st.success("Тариф успешно подключён!")

    with st.container(border=True):
        st.markdown("### Детали подключения")
        col1, col2 = st.columns(2)
        col1.markdown(f"**Тариф:** {data['tariff_name']}")
        col1.markdown(f"**Оператор:** {data['operator']}")
        col1.markdown(f"**Тип:** {data['conn_type']}")
        col2.markdown(f"**Клиент:** {data['client_name']}")
        col2.markdown(f"**Номер абонента:** {_fmt_phone(data['phone'])}")
        col2.markdown(f"**Дата:** {data['conn_date'].strftime('%d.%m.%Y')}")
        st.caption(f"ID записи: #{data['conn_id']}")

    if st.button("Новое подключение", type="primary"):
        st.session_state.pop("st_conn_success", None)
        st.rerun()


#справочник тарифов (управляющий)

def _show_manager_section(employee: dict) -> None:
    st.divider()
    st.subheader("Справочник тарифов")

    all_tariffs = get_all_tariffs()

    df = pd.DataFrame([{
        "Статус":    t["status"],
        "Оператор":  t["operator_name"],
        "Тариф":     t["name"],
        "Плата/мес": _fmt_money(t["monthly_fee"]),
        "Интернет":  _fmt_num(t["internet_gb"], " ГБ"),
        "Минуты":    _fmt_num(t["minutes"]),
        "SMS":       _fmt_num(t["sms"]),
        "Начало":    t["start_date"].strftime("%d.%m.%Y") if t["start_date"] else "—",
        "Конец":     t["end_date"].strftime("%d.%m.%Y") if t["end_date"] else "—",
    } for t in all_tariffs])

    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption(
        f"Итого: {len(all_tariffs)} тарифов | "
        f"активных: {sum(1 for t in all_tariffs if t['status'] == 'активен')} | "
        f"в архиве: {sum(1 for t in all_tariffs if t['status'] == 'архив')}"
    )

    st.markdown("---")
    if not st.session_state.get("st_show_add_form", False):
        if st.button("Добавить тариф", type="primary"):
            st.session_state.st_show_add_form = True
            st.rerun()
        return

    st.markdown("#### Новый тариф")
    _show_add_tariff_form(all_tariffs)


def _show_add_tariff_form(all_tariffs: list) -> None:
    operators = get_all_operators()
    op_map    = {o["id"]: o["name"] for o in operators}

    with st.form("st_add_tariff_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        op_id = col1.selectbox("Оператор *", list(op_map.keys()), format_func=lambda k: op_map[k])
        name  = col2.text_input("Название тарифа *")

        col3, col4 = st.columns(2)
        monthly_fee = col3.number_input("Абон. плата (₽) *", min_value=1, value=500, step=50)
        internet_gb = col4.number_input("Интернет (ГБ)", min_value=0, value=10, step=5,
                                        help="0 — нет пакета интернета")

        col5, col6, col7 = st.columns(3)
        minutes    = col5.number_input("Минуты", min_value=0, value=300, step=50, help="0 — безлимит")
        sms        = col6.number_input("SMS", min_value=0, value=100, step=10, help="0 — безлимит")
        start_date = col7.date_input("Дата начала *", value=date.today())

        col_ok, col_cancel, _ = st.columns([1, 1, 4])
        submitted = col_ok.form_submit_button("Добавить", type="primary", use_container_width=True)
        cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

    if cancelled:
        st.session_state.st_show_add_form = False
        st.rerun()

    if not submitted:
        return

    if not name.strip():
        st.error("Укажите название тарифа.")
        return
    if monthly_fee <= 0:
        st.error("Абонентская плата должна быть больше нуля.")
        return

    actual_internet = int(internet_gb) if internet_gb > 0 else None
    actual_minutes  = int(minutes) if minutes > 0 else None
    actual_sms      = int(sms) if sms > 0 else None

    duplicates = [
        t for t in all_tariffs
        if t["operator_id"] == op_id
        and t["name"].strip().lower() == name.strip().lower()
        and t["status"] == "активен"
    ]
    archived_names: list[str] = []
    for old in duplicates:
        archive_tariff(old["id"])
        archived_names.append(old["name"])

    try:
        new_t = create_tariff(
            operator_id=op_id, name=name.strip(), monthly_fee=float(monthly_fee),
            internet_gb=actual_internet, minutes=actual_minutes,
            sms=actual_sms, start_date=start_date,
        )
        if archived_names:
            st.warning(f"Предыдущая версия тарифа **«{archived_names[0]}»** переведена в архив.")
        st.success(f"Тариф **«{new_t['name']}»** успешно добавлен (id={new_t['id']}).")
        st.session_state.st_show_add_form = False
        st.rerun()
    except Exception as exc:
        st.error(f"Ошибка при создании тарифа: {exc}")


#главная функция

def show() -> None:
    st.header("Тарифы")
    employee = st.session_state.get("employee", {})

    #Шаг 1: клиент (всегда вверху)
    _show_client_selector()
    client = st.session_state.get("st_client")

    #Успешное подключение
    conn_success = st.session_state.get("st_conn_success")
    if conn_success:
        st.divider()
        _show_conn_success(conn_success)

    if not client:
        return

    #Шаг 3: форма подключения (если тариф уже выбран)
    selected = st.session_state.get("st_selected_tariff")
    if selected and not conn_success:
        _show_connection_form(selected, client, employee)
        return  # каталог прячем, пока идёт оформление

    #Шаг 2: каталог
    st.divider()
    _show_catalog(client)

    #Секция управляющего
    if is_manager(employee):
        _show_manager_section(employee)
