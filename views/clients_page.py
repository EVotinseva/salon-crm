"""
Страница «Клиенты»: поиск, карточка клиента, история, регистрация.
Секция управляющего: таблица всех клиентов + статистика.
"""
import re
from datetime import date

import pandas as pd
import streamlit as st
from psycopg2 import errors as pg_errors

from db.queries import (
    cancel_tariff_connection,
    create_client,
    get_all_clients,
    get_client_history,
    get_clients_stats,
    get_connections_by_client,
    update_client,
)
from modules.auth import is_manager

_PHONE_RE = re.compile(r"^\+7\d{10}$")

#форматирование

def _fmt_date(d) -> str:
    return d.strftime("%d.%m.%Y") if d else "—"


def _fmt_phone(p: str | None) -> str:
    return p or "—"


def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"

def _on_search_change() -> None:
    #при изменении строки поиска сбрасываем выбранного клиента
    st.session_state.cs_client  = None
    st.session_state.cs_editing = False
    st.session_state.pop("cs_reg_success", None)


#карточка клиента

def _show_client_card(client: dict) -> None:
    full_name = " ".join(filter(None, [
        client["last_name"], client["first_name"], client.get("middle_name"),
    ]))
    with st.container(border=True):
        col_title, col_btn = st.columns([6, 1])
        col_title.markdown(f"### {full_name}")
        if col_btn.button("Изменить", key=f"cs_edit_btn_{client['id']}", use_container_width=True):
            st.session_state.cs_editing = not st.session_state.get("cs_editing", False)
            st.rerun()

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Телефон",       _fmt_phone(client["phone"]))
        c2.metric("Дата рождения", _fmt_date(client.get("birth_date")))
        c3.metric("Клиент с",      _fmt_date(client.get("registration_date")))
        c4.metric("ID клиента",    f"#{client['id']}")

    if st.session_state.get("cs_editing", False):
        _show_edit_client_form(client)


def _show_edit_client_form(client: dict) -> None:
    with st.container(border=True):
        st.markdown("**Редактирование данных клиента**")
        with st.form("cs_edit_client_form", clear_on_submit=False):
            col1, col2 = st.columns(2)
            last_name   = col1.text_input("Фамилия *",  value=client["last_name"])
            first_name  = col2.text_input("Имя *",       value=client["first_name"])
            middle_name = col1.text_input("Отчество",    value=client.get("middle_name") or "")
            phone       = col2.text_input("Телефон *",   value=client["phone"])
            birth_date  = col1.date_input(
                "Дата рождения", value=client.get("birth_date"),
                min_value=date(1920, 1, 1), max_value=date.today(),
            )

            col_ok, col_cancel, _ = st.columns([1, 1, 4])
            submitted = col_ok.form_submit_button("Сохранить", type="primary", use_container_width=True)
            cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

        if cancelled:
            st.session_state.cs_editing = False
            st.rerun()

        if submitted:
            errors: list[str] = []
            if not last_name.strip():  errors.append("Фамилия обязательна.")
            if not first_name.strip(): errors.append("Имя обязательно.")
            if not phone.strip() or not _PHONE_RE.match(phone.strip()):
                errors.append("Формат телефона: +7XXXXXXXXXX.")
            if errors:
                for e in errors:
                    st.error(e)
                return
            try:
                updated = update_client(
                    client_id=client["id"],
                    last_name=last_name.strip(),
                    first_name=first_name.strip(),
                    middle_name=middle_name.strip() or None,
                    phone=phone.strip(),
                    birth_date=birth_date if isinstance(birth_date, date) else None,
                )
                st.session_state.cs_client  = dict(updated)
                st.session_state.cs_editing = False
                st.rerun()
            except pg_errors.UniqueViolation:
                st.error(f"Номер **{phone.strip()}** уже используется другим клиентом.")
            except Exception as exc:
                st.error(f"Ошибка: {exc}")


def _show_history_tabs(client_id: int) -> None:
    history     = get_client_history(client_id)
    sales       = [r for r in history if r["event_type"] == "sale"]
    connections = get_connections_by_client(client_id)

    tab_s, tab_t = st.tabs([
        f"Покупки ({len(sales)})",
        f"Подключения тарифов ({len(connections)})",
    ])

    with tab_s:
        if not sales:
            st.info("Покупок пока нет.")
        else:
            df = pd.DataFrame([{
                "Дата":    _fmt_date(r["event_date"]),
                "Состав":  r["details"] or "—",
                "Сумма":   _fmt_money(r["total_amount"]) if r["status"] != "отменена" else "—",
                "Статус":  r["status"] or "активна",
            } for r in sales])
            st.dataframe(df, use_container_width=True, hide_index=True)

    _STATUS = {"активно": "активно", "завершено": "завершено", "отменено": "отменено"}

    with tab_t:
        if not connections:
            st.info("Подключений тарифов пока нет.")
            return

        hcols = st.columns([2, 3, 2, 2, 1.5, 1.5])
        for col, label in zip(hcols, ["Дата", "Тариф", "Тип", "Телефон", "Статус", ""]):
            col.markdown(f"**{label}**")

        for conn in connections:
            row = st.columns([2, 3, 2, 2, 1.5, 1.5])
            row[0].write(_fmt_date(conn["connection_date"]))
            row[1].write(conn.get("tariff_name") or "—")
            row[2].write(conn.get("connection_type") or "—")
            row[3].write(conn.get("phone_number") or "—")
            row[4].write(conn["status"])

            can_cancel = conn["status"] == "активно"
            if row[5].button(
                "Отменить", key=f"cs_cancel_conn_{conn['id']}",
                use_container_width=True, disabled=not can_cancel,
            ):
                result = cancel_tariff_connection(conn["id"])
                if result:
                    st.session_state.cs_client = None
                    st.rerun()
                else:
                    st.error("Не удалось отменить подключение.")


#форма регистрации

def _show_reg_form() -> None:
    st.subheader("Регистрация нового клиента")

    prefill_phone = st.session_state.get("cs_phone_input", "")

    with st.form("cs_reg_form", clear_on_submit=False):
        col_l, col_r = st.columns(2)

        with col_l:
            last_name   = st.text_input("Фамилия *")
            first_name  = st.text_input("Имя *")
            middle_name = st.text_input("Отчество")

        with col_r:
            phone      = st.text_input("Телефон *", value=prefill_phone, placeholder="+79001234567")
            birth_date = st.date_input(
                "Дата рождения",
                value=None,
                min_value=date(1920, 1, 1),
                max_value=date.today(),
                help="Необязательное поле",
            )

        col_ok, col_cancel = st.columns([3, 1])
        submitted = col_ok.form_submit_button(
            "Зарегистрировать клиента", type="primary", use_container_width=True,
        )
        cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

    if cancelled:
        st.session_state.cs_show_form = False
        st.rerun()

    if not submitted:
        return

    errors: list[str] = []
    if not last_name.strip():
        errors.append("Фамилия обязательна.")
    if not first_name.strip():
        errors.append("Имя обязательно.")
    if not phone.strip():
        errors.append("Телефон обязателен.")
    elif not _PHONE_RE.match(phone.strip()):
        errors.append("Формат телефона: **+7XXXXXXXXXX** (11 цифр, начинается с +7).")

    if errors:
        for msg in errors:
            st.error(msg)
        return

    try:
        new_client = create_client(
            last_name=last_name.strip(),
            first_name=first_name.strip(),
            middle_name=middle_name.strip() or None,
            phone=phone.strip(),
            birth_date=birth_date if isinstance(birth_date, date) else None,
        )
        st.session_state["cs_phone_input"]  = phone.strip()
        st.session_state.cs_client          = dict(new_client)
        st.session_state.cs_show_form       = False
        st.session_state.cs_reg_success     = True
        st.rerun()

    except pg_errors.UniqueViolation:
        st.error(f"Клиент с номером **{phone.strip()}** уже зарегистрирован в системе.")
    except Exception as exc:
        st.error(f"Ошибка при регистрации: {exc}")


#секция управляющего

def _show_manager_section() -> None:
    st.divider()
    st.subheader("Клиентская база")

    stats = get_clients_stats()
    col1, col2 = st.columns(2)
    col1.metric("Всего клиентов",    stats["total"])
    col2.metric("Новых за 30 дней",  stats["new_30d"])

    st.markdown("#### Все клиенты")
    search_name = st.text_input(
        "Поиск по ФИО",
        placeholder="Смирнов…",
        key="cs_mgr_search",
    )

    clients = get_all_clients(search_name=search_name.strip() or None)

    if not clients:
        msg = "Клиентов не найдено." if search_name else "База клиентов пуста."
        st.info(msg)
        return

    df = pd.DataFrame([{
        "ID":               c["id"],
        "Фамилия":          c["last_name"],
        "Имя":              c["first_name"],
        "Отчество":         c["middle_name"] or "—",
        "Телефон":          _fmt_phone(c["phone"]),
        "Дата рождения":    _fmt_date(c.get("birth_date")),
        "Дата регистрации": _fmt_date(c.get("registration_date")),
    } for c in clients])

    st.dataframe(df, use_container_width=True, hide_index=True, height=400)
    st.caption(f"Найдено: {len(clients)} клиентов")


#главная функция

def show() -> None:
    st.header("Клиенты")
    employee = st.session_state.get("employee", {})

    #cs_mode: None | "search" | "register"
    mode = st.session_state.get("cs_mode")

    col_s, col_r, *_ = st.columns([1, 1, 2])
    if col_s.button(
        "Найти клиента",
        type="primary" if mode == "search" else "secondary",
        use_container_width=True,
    ):
        st.session_state.cs_mode   = "search"
        st.session_state.cs_client = None
        st.session_state.pop("cs_show_form", None)
        st.session_state.pop("cs_phone_input", None)
        st.rerun()

    if col_r.button(
        "Зарегистрировать клиента",
        type="primary" if mode == "register" else "secondary",
        use_container_width=True,
    ):
        st.session_state.cs_mode   = "register"
        st.session_state.cs_client = None
        st.session_state.pop("cs_phone_input", None)
        st.rerun()

    if st.session_state.pop("cs_reg_success", False):
        st.success("Клиент успешно зарегистрирован!")

    if mode == "search":
        st.divider()
        query: str = st.text_input(
            "Поиск клиента",
            placeholder="Введите фамилию, имя или номер телефона...",
            key="cs_search_query",
            on_change=_on_search_change,
        ).strip()

        client = st.session_state.get("cs_client")

        if client:
            #показываем карточку выбранного клиента
            if st.button("← Вернуться к результатам поиска", key="cs_back"):
                st.session_state.cs_client  = None
                st.session_state.cs_editing = False
                st.rerun()
            _show_client_card(client)
            _show_history_tabs(client["id"])

        elif query:
            if len(query) < 2:
                st.caption("Введите не менее 2 символов для поиска.")
            else:
                results = get_all_clients(search_name=query)
                if not results:
                    st.warning(f"По запросу «{query}» клиентов не найдено.")
                elif len(results) == 1:
                    #единственное совпадение — сразу показываем карточку
                    st.session_state.cs_client = dict(results[0])
                    st.rerun()
                else:
                    st.caption(f"Найдено: {len(results)} клиентов. Выберите нужного.")
                    for r in results:
                        full = " ".join(filter(None, [
                            r["last_name"], r["first_name"], r.get("middle_name"),
                        ]))
                        label = f"{full}   —   {r['phone']}"
                        if st.button(label, key=f"cs_pick_{r['id']}", use_container_width=True):
                            st.session_state.cs_client = dict(r)
                            st.rerun()
        else:
            st.caption("Начните вводить имя или номер телефона.")

    elif mode == "register":
        st.divider()
        _show_reg_form()

    else:
        st.caption("Выберите действие выше.")

    if is_manager(employee):
        _show_manager_section()
