"""
Страница «Продажи»: трёхшаговое оформление + аналитика для управляющего.

session_state с префиксом ss_:
  ss_step            — текущий шаг (1 | 2 | 3)
  ss_client          — выбранный клиент dict
  ss_cart            — список позиций
  ss_receipt         — данные чека после оформления
  ss_show_mini_reg   — показывать мини-форму регистрации
  ss_search_result   — найденный клиент (None если не найден)
  ss_cancel_confirm  — id продажи ожидающей подтверждения отмены
"""
import re
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st
from psycopg2 import errors as pg_errors

from db.queries import (
    cancel_sale,
    create_client,
    create_sale,
    get_all_clients,
    get_all_devices,
    get_all_employees,
    get_sales_by_employee,
    get_sales_by_period,
)
from modules.auth import is_manager

_PHONE_RE = re.compile(r"^\+7\d{10}$")


#форматирование

def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"


def _fmt_phone(p: str | None) -> str:
    return p or "—"


def _client_label(c: dict) -> str:
    name = " ".join(filter(None, [c.get("last_name"), c.get("first_name"), c.get("middle_name")]))
    return f"{name}  —  {_fmt_phone(c.get('phone'))}"


#корзина

def _get_cart() -> list:
    return st.session_state.get("ss_cart", [])


def _set_cart(cart: list) -> None:
    st.session_state.ss_cart = cart


def _cart_qty_for(cart: list, device_id: int) -> int:
    return sum(i["quantity"] for i in cart if i["device_id"] == device_id)


def _reset_sale() -> None:
    for key in ("ss_step", "ss_client", "ss_cart", "ss_receipt",
                "ss_show_mini_reg", "ss_client_pick", "ss_client_search"):
        st.session_state.pop(key, None)


#индикатор шагов

def _show_steps(current: int) -> None:
    labels = ["Выбор клиента", "Корзина", "Чек"]
    cols   = st.columns(3)
    for i, (col, label) in enumerate(zip(cols, labels), 1):
        if i == current:
            col.markdown(
                f'<div style="border-bottom:3px solid #0d6efd;padding-bottom:6px;'
                f'font-weight:700;font-size:1rem;">Шаг {i}. {label}</div>',
                unsafe_allow_html=True,
            )
        elif i < current:
            col.markdown(
                f'<div style="color:#6c757d;padding-bottom:6px;border-bottom:1px solid #dee2e6;">'
                f'Шаг {i}. {label}</div>',
                unsafe_allow_html=True,
            )
        else:
            col.markdown(
                f'<div style="color:#adb5bd;padding-bottom:6px;border-bottom:1px solid #dee2e6;">'
                f'Шаг {i}. {label}</div>',
                unsafe_allow_html=True,
            )


#шаг 1: выбор клиента

def _mini_reg_form() -> None:
    with st.container(border=True):
        st.markdown("**Быстрая регистрация нового клиента**")
        with st.form("ss_mini_reg", clear_on_submit=False):
            col1, col2, col3 = st.columns(3)
            last_name  = col1.text_input("Фамилия *")
            first_name = col2.text_input("Имя *")
            phone      = col3.text_input(
                "Телефон *",
                value=st.session_state.get("ss_phone_input", ""),
                placeholder="+79001234567",
            )

            col_ok, col_cancel, _ = st.columns([2, 1, 3])
            submitted = col_ok.form_submit_button(
                "Зарегистрировать и выбрать", type="primary", use_container_width=True,
            )
            cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

        if cancelled:
            st.session_state.ss_show_mini_reg = False
            st.rerun()

        if not submitted:
            return

        errors: list[str] = []
        if not last_name.strip():
            errors.append("Фамилия обязательна.")
        if not first_name.strip():
            errors.append("Имя обязательно.")
        if not phone.strip() or not _PHONE_RE.match(phone.strip()):
            errors.append("Телефон в формате **+7XXXXXXXXXX**.")
        if errors:
            for e in errors:
                st.error(e)
            return

        try:
            new_client = create_client(
                last_name=last_name.strip(),
                first_name=first_name.strip(),
                phone=phone.strip(),
            )
            st.session_state.ss_client        = dict(new_client)
            st.session_state.ss_step          = 2
            st.session_state.ss_cart          = []
            st.session_state.ss_show_mini_reg = False
            st.session_state.pop("ss_client_pick", None)
            st.rerun()
        except pg_errors.UniqueViolation:
            st.error(
                f"Номер **{phone.strip()}** уже зарегистрирован. "
                "Найдите клиента через поиск по телефону."
            )
        except Exception as exc:
            st.error(f"Ошибка при регистрации: {exc}")


def _client_picker() -> dict | None:
    search  = st.text_input(
        "Поиск клиента",
        placeholder="Начните вводить имя или телефон...",
        key="ss_client_search",
    )
    clients = get_all_clients(search_name=search.strip() or None)
    if not clients:
        st.caption("Клиентов по запросу не найдено." if search else "База клиентов пуста.")
        return None

    cmap    = {c["id"]: dict(c) for c in clients}
    options = [None] + [c["id"] for c in clients]

    def fmt(cid):
        if cid is None:
            return f"— выберите из {len(clients)} —"
        c    = cmap[cid]
        name = " ".join(filter(None, [c.get("last_name"), c.get("first_name"), c.get("middle_name")]))
        return f"{name} — {c['phone']}"

    chosen = st.selectbox("Клиент", options, format_func=fmt, key="ss_client_pick")
    return cmap.get(chosen)


def _step1_select_client() -> None:
    st.subheader("Шаг 1 — Выбор клиента")

    found = _client_picker()

    if found:
        with st.container(border=True):
            st.markdown(f"#### {_client_label(found)}")
        col_select, _ = st.columns([2, 5])
        if col_select.button("Выбрать клиента", type="primary", use_container_width=True):
            st.session_state.ss_client = found
            st.session_state.ss_step   = 2
            st.session_state.ss_cart   = []
            st.rerun()

    st.divider()

    if not st.session_state.get("ss_show_mini_reg", False):
        if st.button("Новый клиент", use_container_width=False):
            st.session_state.ss_show_mini_reg = True
            st.rerun()
    else:
        _mini_reg_form()


#шаг 2: корзина

def _render_cart(cart: list) -> None:
    if not cart:
        st.info("Корзина пуста. Добавьте устройства из каталога выше.")
        return

    hcols = st.columns([4, 2, 2, 2, 1])
    for col, h in zip(hcols, ["Устройство", "Кол-во", "Цена", "Сумма", ""]):
        col.markdown(f"**{h}**")

    to_delete: int | None = None
    for i, item in enumerate(cart):
        row = st.columns([4, 2, 2, 2, 1])
        row[0].write(item["name"])
        row[1].write(f"{item['quantity']} шт.")
        row[2].write(_fmt_money(item["price"]))
        row[3].write(_fmt_money(item["quantity"] * item["price"]))
        if row[4].button("X", key=f"ss_del_{i}", help="Удалить позицию"):
            to_delete = i

    if to_delete is not None:
        new_cart = list(cart)
        new_cart.pop(to_delete)
        _set_cart(new_cart)
        st.rerun()

    st.divider()
    total = sum(item["quantity"] * item["price"] for item in cart)
    st.metric("Итого к оплате", _fmt_money(total))


def _step2_cart(employee: dict) -> None:
    client = st.session_state.get("ss_client", {})
    cart   = _get_cart()

    st.subheader("Шаг 2 — Формирование корзины")
    st.info(f"Клиент: **{_client_label(client)}**")

    devices = get_all_devices(in_stock_only=True)
    if not devices:
        st.error("На складе нет устройств в наличии.")
        return

    device_map: dict[int, dict] = {d["id"]: dict(d) for d in devices}

    with st.container(border=True):
        st.markdown("**Добавить устройство**")
        col_dev, col_qty, col_add = st.columns([5, 1, 1])

        selected_id: int = col_dev.selectbox(
            "Устройство",
            list(device_map.keys()),
            format_func=lambda did: (
                f"{device_map[did]['name']}  ({device_map[did]['manufacturer']})  "
                f"—  {_fmt_money(device_map[did]['current_price'])}  "
                f"|  остаток: {device_map[did]['stock_quantity']} шт."
            ),
            label_visibility="collapsed",
            key="ss_device_id",
        )

        dev       = device_map[selected_id]
        in_cart   = _cart_qty_for(cart, selected_id)
        available = dev["stock_quantity"] - in_cart

        qty: int = col_qty.number_input(
            "Кол-во",
            min_value=1,
            max_value=max(1, available),
            value=1,
            step=1,
            label_visibility="collapsed",
            key="ss_qty",
            disabled=(available <= 0),
        )

        add_clicked = col_add.button(
            "Добавить",
            type="primary",
            use_container_width=True,
            disabled=(available <= 0),
        )

        if available <= 0:
            st.caption(
                f"Вся доступная партия этого товара уже в корзине "
                f"({dev['stock_quantity']} шт.)."
            )

    if add_clicked and available > 0:
        if qty > available:
            st.error(f"Недостаточно остатка: доступно {available} шт.")
        else:
            updated = False
            for item in cart:
                if item["device_id"] == selected_id:
                    item["quantity"] += qty
                    updated = True
                    break
            if not updated:
                cart.append({
                    "device_id":      selected_id,
                    "name":           dev["name"],
                    "quantity":       qty,
                    "price":          float(dev["current_price"]),
                    "stock_quantity": dev["stock_quantity"],
                })
            _set_cart(cart)
            st.rerun()

    st.markdown("---")
    _render_cart(cart)

    if cart:
        col_ok, col_clear, col_back, _ = st.columns([2, 1, 1, 2])

        if col_ok.button("Оформить продажу", type="primary", use_container_width=True):
            _do_create_sale(client, employee, cart)

        if col_clear.button("Очистить", use_container_width=True):
            _set_cart([])
            st.rerun()

        if col_back.button("Клиент", use_container_width=True):
            st.session_state.ss_step = 1
            st.session_state.pop("ss_client", None)
            st.rerun()


def _do_create_sale(client: dict, employee: dict, cart: list) -> None:
    items = [
        {"device_id": i["device_id"], "quantity": i["quantity"], "price_at_sale": i["price"]}
        for i in cart
    ]
    total = sum(i["quantity"] * i["price"] for i in cart)
    try:
        sale_id = create_sale(
            client_id=client["id"],
            employee_id=employee["id"],
            items=items,
        )
        st.session_state.ss_receipt = {
            "sale_id":   sale_id,
            "client":    client,
            "cart":      list(cart),
            "total":     total,
            "sale_date": datetime.now(),
        }
        st.session_state.ss_step = 3
        st.rerun()

    except ValueError as exc:
        msg = str(exc)
        if "недостаточно" in msg.lower():
            st.error(
                f"Недостаточно товара на складе. "
                "Возможно, остаток изменился — уберите лишние позиции из корзины."
            )
        else:
            st.error(f"Ошибка: {msg}")
    except Exception as exc:
        st.error(f"Непредвиденная ошибка при оформлении: {exc}")


#шаг 3: чек

def _step3_receipt() -> None:
    receipt   = st.session_state.get("ss_receipt", {})
    client    = receipt.get("client", {})
    cart      = receipt.get("cart", [])
    sale_date: datetime = receipt.get("sale_date", datetime.now())

    st.success(f"Продажа №{receipt.get('sale_id')} успешно оформлена!")

    with st.container(border=True):
        st.markdown("### Кассовый чек")

        col1, col2 = st.columns(2)
        full_name = " ".join(filter(None, [
            client.get("last_name"), client.get("first_name"), client.get("middle_name"),
        ]))
        col1.markdown(f"**Клиент:** {full_name}")
        col1.markdown(f"**Телефон:** {_fmt_phone(client.get('phone'))}")
        col2.markdown(f"**Номер чека:** {receipt.get('sale_id')}")
        col2.markdown(f"**Дата:** {sale_date.strftime('%d.%m.%Y  %H:%M')}")

        st.divider()

        df = pd.DataFrame([{
            "Наименование": item["name"],
            "Кол-во":       f"{item['quantity']} шт.",
            "Цена":         _fmt_money(item["price"]),
            "Сумма":        _fmt_money(item["quantity"] * item["price"]),
        } for item in cart])
        st.dataframe(df, use_container_width=True, hide_index=True)

        st.metric("ИТОГО", _fmt_money(receipt.get("total")))

    if st.button("Новая продажа", type="primary"):
        _reset_sale()
        st.rerun()


#аналитика для управляющего

def _show_manager_section() -> None:
    st.divider()
    st.subheader("Аналитика продаж")

    col1, col2, col3 = st.columns(3)
    date_from = col1.date_input(
        "С", value=date.today() - timedelta(days=30), key="ss_mgr_from",
    )
    date_to = col2.date_input(
        "По", value=date.today(), key="ss_mgr_to",
    )

    employees = get_all_employees()
    emp_ids   = [None] + [e["id"] for e in employees]
    emp_names = {None: "Все сотрудники"} | {
        e["id"]: f"{e['last_name']} {e['first_name']}" for e in employees
    }

    selected_emp = col3.selectbox(
        "Сотрудник",
        emp_ids,
        format_func=lambda k: emp_names.get(k, "—"),
        key="ss_mgr_emp",
    )

    if date_from > date_to:
        st.warning("Дата начала не может быть позже даты окончания.")
        return

    sales = (
        get_sales_by_employee(selected_emp, date_from, date_to)
        if selected_emp
        else get_sales_by_period(date_from, date_to)
    )

    if not sales:
        st.info("Продаж за выбранный период не найдено.")
        return

    #Метрики только по активным
    active        = [s for s in sales if s.get("status", "активна") == "активна"]
    total_revenue = sum(float(s["total_amount"]) for s in active)
    avg_check     = total_revenue / len(active) if active else 0

    mc1, mc2, mc3, mc4 = st.columns(4)
    mc1.metric("Продаж (активных)", len(active))
    mc2.metric("Отменено",          len(sales) - len(active))
    mc3.metric("Выручка",           _fmt_money(total_revenue))
    mc4.metric("Средний чек",       _fmt_money(avg_check))

    #Подтверждение отмены
    confirm_id = st.session_state.get("ss_cancel_confirm")
    if confirm_id:
        sale_obj = next((s for s in sales if s["id"] == confirm_id), None)
        if sale_obj:
            st.warning(
                f"Отменить продажу **#{confirm_id}** "
                f"({sale_obj.get('client_name', '—')}, {_fmt_money(sale_obj['total_amount'])})? "
                "Товары вернутся на склад."
            )
            col_yes, col_no, _ = st.columns([1, 1, 5])
            if col_yes.button("Подтвердить отмену", type="primary", use_container_width=True):
                try:
                    cancel_sale(confirm_id)
                    st.session_state.pop("ss_cancel_confirm", None)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            if col_no.button("Не отменять", use_container_width=True):
                st.session_state.pop("ss_cancel_confirm", None)
                st.rerun()

    #Таблица с кнопками отмены
    COLS = [2, 3, 3, 2, 1.5, 1.5]
    hdr  = st.columns(COLS)
    for col, label in zip(hdr, ["Дата", "Клиент", "Сотрудник", "Сумма", "Статус", ""]):
        col.markdown(f"**{label}**")

    for s in sales:
        row    = st.columns(COLS)
        status = s.get("status", "активна")
        row[0].write(s["sale_date"].strftime("%d.%m.%Y %H:%M"))
        row[1].write(s.get("client_name", "—"))
        row[2].write(s.get("employee_name", "—"))
        row[3].write(_fmt_money(s["total_amount"]))
        row[4].write(status)
        if status == "активна":
            if row[5].button("Отменить", key=f"ss_cancel_{s['id']}", use_container_width=True):
                st.session_state.ss_cancel_confirm = s["id"]
                st.rerun()
        else:
            row[5].caption("—")

    st.caption(f"Показано: {len(sales)} продаж | {date_from:%d.%m.%Y} — {date_to:%d.%m.%Y}")


#главная функция

def show() -> None:
    st.header("Продажи")
    employee = st.session_state.get("employee", {})

    st.subheader("Оформление новой продажи")
    step: int = st.session_state.get("ss_step", 1)
    _show_steps(step)
    st.divider()

    if step == 1:
        _step1_select_client()
    elif step == 2:
        _step2_cart(employee)
    elif step == 3:
        _step3_receipt()

    if is_manager(employee):
        _show_manager_section()
