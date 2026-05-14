"""
Страница «Справочники» — только для управляющего.
Четыре вкладки: Устройства, Тарифы, Операторы, Сотрудники.

session_state с префиксом ref_:
    ref_edit_device_id — ID устройства для редактирования остатка (None = закрыто)
    ref_show_add_device — показывать форму добавления устройства
    ref_show_add_tariff — показывать форму добавления тарифа
    ref_show_add_op — показывать форму добавления оператора
    ref_emp_edit_id — ID сотрудника для смены пароля
    ref_msg — сообщение об успехе (показывается над вкладками 1 раз)
"""
from datetime import date

import pandas as pd
import streamlit as st
from passlib.context import CryptContext

from db.queries import (
    archive_tariff,
    create_device,
    create_employee,
    create_operator,
    create_tariff,
    get_all_devices,
    get_all_employees,
    get_all_operators,
    get_all_tariffs,
    get_device_categories,
    update_employee_password,
    update_stock,
)
from modules.auth import is_manager

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


#форматирование

def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"


def _fmt_num(v, suffix: str = "") -> str:
    if v is None: return "∞"
    if v == 0:    return "нет"
    return f"{v}{suffix}"


#вкладка 1: устройства

def _tab_devices() -> None:
    devices    = get_all_devices(in_stock_only=False)
    categories = get_device_categories()
    cat_map    = {c["id"]: c["name"] for c in categories}
    edit_id    = st.session_state.get("ref_edit_device_id")

    COLS = [2, 3, 1, 1, 2, 1, 1.5]
    hdr  = st.columns(COLS)
    for col, label in zip(hdr, ["Категория", "Устройство", "ОЗУ", "Память", "Цена", "Остаток", ""]):
        col.markdown(f"**{label}**")

    for dev in devices:
        row     = st.columns(COLS)
        is_open = edit_id == dev["id"]
        row[0].write(cat_map.get(dev["category_id"], "—"))
        row[1].write(dev["name"])
        row[2].write(f"{dev['ram_gb']} ГБ"     if dev.get("ram_gb")     else "—")
        row[3].write(f"{dev['storage_gb']} ГБ" if dev.get("storage_gb") else "—")
        row[4].write(_fmt_money(dev["current_price"]))
        row[5].write(f"{dev['stock_quantity']} шт.")

        btn_label = "Закрыть" if is_open else "Остаток"
        if row[6].button(btn_label, key=f"ref_edit_btn_{dev['id']}", use_container_width=True):
            st.session_state.ref_edit_device_id = None if is_open else dev["id"]
            st.rerun()

    if edit_id:
        dev = next((d for d in devices if d["id"] == edit_id), None)
        if dev:
            with st.container(border=True):
                st.markdown(f"**Изменить остаток: {dev['name']}**")
                st.caption(f"Текущий остаток: {dev['stock_quantity']} шт.")

                with st.form(f"ref_edit_stock_{edit_id}", clear_on_submit=False):
                    new_qty = st.number_input(
                        "Новый остаток, шт.",
                        min_value=0, value=int(dev["stock_quantity"]), step=1,
                    )
                    col_ok, col_cancel, _ = st.columns([1, 1, 4])
                    saved     = col_ok.form_submit_button("Сохранить", type="primary", use_container_width=True)
                    cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

                if cancelled:
                    st.session_state.ref_edit_device_id = None
                    st.rerun()
                if saved:
                    delta   = int(new_qty) - int(dev["stock_quantity"])
                    old_qty = int(dev["stock_quantity"])
                    if delta != 0:
                        update_stock(edit_id, delta)
                    st.session_state.ref_edit_device_id = None
                    st.session_state.ref_msg = (
                        f"Остаток «{dev['name']}»: {old_qty} → {new_qty} шт."
                    )
                    st.rerun()

    st.divider()
    if not st.session_state.get("ref_show_add_device", False):
        if st.button("Добавить устройство", type="primary"):
            st.session_state.ref_show_add_device = True
            st.rerun()
        return

    st.markdown("#### Новое устройство")
    with st.form("ref_add_device_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        cat_ids  = [c["id"] for c in categories]
        category = col1.selectbox("Категория *", cat_ids, format_func=lambda k: cat_map.get(k, "—"))
        name     = col2.text_input("Название *")

        col3, col4 = st.columns(2)
        manufacturer = col3.text_input("Производитель")
        model_field  = col4.text_input("Модель")

        col5, col6 = st.columns(2)
        price = col5.number_input("Цена (₽) *", min_value=1, value=10_000, step=500)
        qty   = col6.number_input("Начальный остаток, шт.", min_value=0, value=0, step=1)

        col7, col8 = st.columns(2)
        ram_gb     = col7.number_input(
            "ОЗУ (ГБ)", min_value=0, value=0, step=2,
            help="0 — не применимо (аксессуары, часы)",
        )
        storage_gb = col8.number_input(
            "Память (ГБ)", min_value=0, value=0, step=32,
            help="0 — не применимо (аксессуары, часы)",
        )

        col_ok, col_cancel, _ = st.columns([1, 1, 4])
        submitted = col_ok.form_submit_button("Добавить", type="primary", use_container_width=True)
        cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

    if cancelled:
        st.session_state.ref_show_add_device = False
        st.rerun()

    if submitted:
        if not name.strip():
            st.error("Название обязательно.")
        elif price <= 0:
            st.error("Цена должна быть больше нуля.")
        else:
            try:
                new_dev = create_device(
                    category_id=category,
                    name=name.strip(),
                    manufacturer=manufacturer.strip() or None,
                    model=model_field.strip() or None,
                    current_price=float(price),
                    stock_quantity=int(qty),
                    ram_gb=int(ram_gb) if ram_gb > 0 else None,
                    storage_gb=int(storage_gb) if storage_gb > 0 else None,
                )
                st.session_state.ref_show_add_device = False
                st.session_state.ref_msg = f"Устройство «{new_dev['name']}» добавлено (id={new_dev['id']})."
                st.rerun()
            except Exception as exc:
                st.error(f"Ошибка: {exc}")


#вкладка 2: тарифы

def _tab_tariffs() -> None:
    tariffs = get_all_tariffs()

    COLS = [2, 3, 2, 1, 1, 1, 1.2, 1.5]
    hdr  = st.columns(COLS)
    for col, label in zip(hdr, ["Оператор", "Тариф", "Плата", "Интернет", "Минуты", "SMS", "Статус", ""]):
        col.markdown(f"**{label}**")

    for t in tariffs:
        row = st.columns(COLS)
        row[0].write(t["operator_name"])
        row[1].write(t["name"])
        row[2].write(_fmt_money(t["monthly_fee"]))
        row[3].write(_fmt_num(t["internet_gb"], " ГБ"))
        row[4].write(_fmt_num(t["minutes"]))
        row[5].write(_fmt_num(t["sms"]))
        row[6].write(t["status"])

        if t["status"] == "активен":
            if row[7].button("В архив", key=f"ref_arch_{t['id']}", use_container_width=True):
                archive_tariff(t["id"])
                st.session_state.ref_msg = f"Тариф «{t['name']}» переведён в архив."
                st.rerun()
        else:
            row[7].caption("—")

    st.caption(
        f"Тарифов: {len(tariffs)} | "
        f"активных: {sum(1 for t in tariffs if t['status'] == 'активен')} | "
        f"в архиве: {sum(1 for t in tariffs if t['status'] == 'архив')}"
    )

    st.divider()
    if not st.session_state.get("ref_show_add_tariff", False):
        if st.button("Добавить тариф", type="primary"):
            st.session_state.ref_show_add_tariff = True
            st.rerun()
        return

    st.markdown("#### Новый тариф")
    _tariff_form()


def _tariff_form() -> None:
    operators = get_all_operators()
    op_map    = {o["id"]: o["name"] for o in operators}
    all_t     = get_all_tariffs()

    with st.form("ref_add_tariff_form", clear_on_submit=False):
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
        st.session_state.ref_show_add_tariff = False
        st.rerun()

    if not submitted:
        return

    if not name.strip():
        st.error("Укажите название тарифа.")
        return
    if monthly_fee <= 0:
        st.error("Абонентская плата должна быть больше нуля.")
        return

    actual_gb   = int(internet_gb) if internet_gb > 0 else None
    actual_mins = int(minutes) if minutes > 0 else None
    actual_sms  = int(sms) if sms > 0 else None

    dupes = [
        t for t in all_t
        if t["operator_id"] == op_id
        and t["name"].strip().lower() == name.strip().lower()
        and t["status"] == "активен"
    ]
    for old in dupes:
        archive_tariff(old["id"])

    try:
        new_t = create_tariff(op_id, name.strip(), float(monthly_fee),
                              actual_gb, actual_mins, actual_sms, start_date)
        if dupes:
            st.warning(f"Предыдущая версия тарифа «{name.strip()}» переведена в архив.")
        st.session_state.ref_show_add_tariff = False
        st.session_state.ref_msg = f"Тариф «{new_t['name']}» добавлен (id={new_t['id']})."
        st.rerun()
    except Exception as exc:
        st.error(f"Ошибка: {exc}")


#вкладка 3: операторы

def _tab_operators() -> None:
    operators = get_all_operators()

    df = pd.DataFrame([{
        "ID":        o["id"],
        "Оператор":  o["name"],
        "Описание":  o["description"] or "—",
    } for o in operators])
    st.dataframe(df, use_container_width=True, hide_index=True, height=400)
    st.caption(f"Операторов: {len(operators)}")

    st.divider()
    if not st.session_state.get("ref_show_add_op", False):
        if st.button("Добавить оператора", type="primary"):
            st.session_state.ref_show_add_op = True
            st.rerun()
        return

    st.markdown("#### Новый оператор")
    with st.form("ref_add_op_form", clear_on_submit=False):
        name = st.text_input("Название *")
        desc = st.text_area("Описание", height=80)

        col_ok, col_cancel, _ = st.columns([1, 1, 4])
        submitted = col_ok.form_submit_button("Добавить", type="primary", use_container_width=True)
        cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

    if cancelled:
        st.session_state.ref_show_add_op = False
        st.rerun()

    if not submitted:
        return

    if not name.strip():
        st.error("Название обязательно.")
        return

    try:
        new_op = create_operator(name.strip(), desc.strip() or None)
        st.session_state.ref_show_add_op = False
        st.session_state.ref_msg = f"Оператор «{new_op['name']}» добавлен (id={new_op['id']})."
        st.rerun()
    except Exception as exc:
        st.error(f"Ошибка: {exc}")


#вкладка 4: сотрудники

def _tab_employees() -> None:
    employees = get_all_employees()
    edit_id   = st.session_state.get("ref_emp_edit_id")

    COLS = [3, 2, 2, 2, 1.5]
    hdr  = st.columns(COLS)
    for col, label in zip(hdr, ["ФИО", "Должность", "Дата найма", "Логин", ""]):
        col.markdown(f"**{label}**")

    for emp in employees:
        row     = st.columns(COLS)
        full    = f"{emp['last_name']} {emp['first_name']} {emp.get('middle_name') or ''}".strip()
        is_open = edit_id == emp["id"]
        row[0].write(full)
        row[1].write(emp["position"])
        row[2].write(emp["hire_date"].strftime("%d.%m.%Y") if emp.get("hire_date") else "—")
        row[3].write(emp["login"])

        btn_label = "Закрыть" if is_open else "Пароль"
        if row[4].button(btn_label, key=f"ref_emp_btn_{emp['id']}", use_container_width=True):
            st.session_state.ref_emp_edit_id = None if is_open else emp["id"]
            st.rerun()

    if edit_id:
        emp = next((e for e in employees if e["id"] == edit_id), None)
        if emp:
            full = f"{emp['last_name']} {emp['first_name']}".strip()
            with st.container(border=True):
                st.markdown(f"**Смена пароля: {full}** (логин: `{emp['login']}`)")
                with st.form(f"ref_pwd_form_{edit_id}", clear_on_submit=True):
                    new_pwd  = st.text_input("Новый пароль *", type="password")
                    conf_pwd = st.text_input("Подтверждение пароля *", type="password")

                    col_ok, col_cancel, _ = st.columns([1, 1, 4])
                    submitted = col_ok.form_submit_button(
                        "Сохранить", type="primary", use_container_width=True,
                    )
                    cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

                if cancelled:
                    st.session_state.ref_emp_edit_id = None
                    st.rerun()

                if submitted:
                    if not new_pwd:
                        st.error("Введите новый пароль.")
                    elif len(new_pwd) < 8:
                        st.error("Пароль должен содержать не менее 8 символов.")
                    elif new_pwd != conf_pwd:
                        st.error("Пароли не совпадают.")
                    else:
                        try:
                            update_employee_password(edit_id, _pwd.hash(new_pwd))
                            st.session_state.ref_emp_edit_id = None
                            st.session_state.ref_msg = f"Пароль сотрудника «{full}» успешно изменён."
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Ошибка: {exc}")

    #форма добавления сотрудника
    st.divider()
    if not st.session_state.get("ref_show_add_emp", False):
        if st.button("Добавить сотрудника", type="primary"):
            st.session_state.ref_show_add_emp = True
            st.rerun()
        return

    st.markdown("#### Новый сотрудник")
    with st.form("ref_add_emp_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        last_name   = col1.text_input("Фамилия *")
        first_name  = col2.text_input("Имя *")
        col3, col4  = st.columns(2)
        middle_name = col3.text_input("Отчество")
        position    = col4.selectbox("Должность *", ["Консультант", "Управляющий"])

        col5, col6  = st.columns(2)
        hire_date   = col5.date_input("Дата найма *", value=date.today())
        login       = col6.text_input("Логин *", placeholder="например: ivanov_a")

        col7, col8  = st.columns(2)
        password    = col7.text_input("Пароль *", type="password",
                                      help="Минимум 8 символов")
        password2   = col8.text_input("Подтверждение пароля *", type="password")

        col_ok, col_cancel, _ = st.columns([1, 1, 4])
        submitted = col_ok.form_submit_button("Добавить", type="primary",
                                               use_container_width=True)
        cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

    if cancelled:
        st.session_state.ref_show_add_emp = False
        st.rerun()

    if submitted:
        errors = []
        if not last_name.strip():  errors.append("Фамилия обязательна.")
        if not first_name.strip(): errors.append("Имя обязательно.")
        if not login.strip():      errors.append("Логин обязателен.")
        if not password:           errors.append("Пароль обязателен.")
        elif len(password) < 8:    errors.append("Пароль — минимум 8 символов.")
        elif password != password2: errors.append("Пароли не совпадают.")
        if errors:
            for e in errors:
                st.error(e)
        else:
            try:
                new_emp = create_employee(
                    last_name=last_name.strip(),
                    first_name=first_name.strip(),
                    middle_name=middle_name.strip() or None,
                    position=position,
                    hire_date=hire_date,
                    login=login.strip(),
                    password_hash=_pwd.hash(password),
                )
                st.session_state.ref_show_add_emp = False
                st.session_state.ref_msg = (
                    f"Сотрудник «{new_emp['last_name']} {new_emp['first_name']}» "
                    f"добавлен. Логин: {new_emp['login']}, должность: {new_emp['position']}."
                )
                st.rerun()
            except Exception as exc:
                if "unique" in str(exc).lower() or "логин" in str(exc).lower():
                    st.error(f"Логин «{login.strip()}» уже занят.")
                else:
                    st.error(f"Ошибка: {exc}")


#главная функция

def show() -> None:
    st.header("Справочники")
    employee = st.session_state.get("employee", {})

    if not is_manager(employee):
        st.error("Доступ разрешён только управляющему.")
        return

    if msg := st.session_state.pop("ref_msg", None):
        st.success(msg)

    tab_dev, tab_tar, tab_op, tab_emp = st.tabs([
        "Устройства", "Тарифы", "Операторы", "Сотрудники",
    ])

    with tab_dev:
        _tab_devices()
    with tab_tar:
        _tab_tariffs()
    with tab_op:
        _tab_operators()
    with tab_emp:
        _tab_employees()
