"""
Страница «Рекомендации»: подбор тарифов/устройств + фиксация результата.

session_state с префиксом rc_:
    rc_client   — подтверждённый клиент
    rc_rec_type — "Тариф" | "Устройство" (последний выбранный тип)
    rc_results  — список рекомендаций со score
    rc_selected — индекс рекомендации для фиксации (None = не выбрана)
    rc_recorded — set индексов уже зафиксированных рекомендаций
    rc_success  — данные последней успешной записи (для сообщения)
"""
import streamlit as st

from db.queries import (
    create_recommendation,
    get_all_clients,
    get_all_operators,
    get_client_by_phone,
    get_device_categories,
    get_recommendations_by_client,
)
from modules.recommendations import recommend_devices, recommend_tariffs

#форматирование

def _fmt_money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " ₽" if v is not None else "—"


def _fmt_num(v, suffix: str = "") -> str:
    if v is None: return "∞"
    if v == 0:    return "нет"
    return f"{v}{suffix}"


def _fmt_phone(p: str | None) -> str:
    return p or "—"


#выбор клиента

def _show_client_section() -> None:
    client = st.session_state.get("rc_client")

    if client:
        name = " ".join(filter(None, [
            client.get("last_name"), client.get("first_name"), client.get("middle_name"),
        ]))
        col_info, col_btn = st.columns([5, 1])
        col_info.info(f"**{name}** — {_fmt_phone(client.get('phone'))}")
        if col_btn.button("Сменить", key="rc_change_client"):
            for key in ("rc_client", "rc_results", "rc_selected", "rc_success",
                        "rc_recorded", "rc_client_pick", "rc_client_search"):
                st.session_state.pop(key, None)
            st.rerun()
        return

    search  = st.text_input(
        "Поиск клиента",
        placeholder="Начните вводить имя или телефон...",
        key="rc_client_search",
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

    chosen = st.selectbox("Клиент", options, format_func=fmt, key="rc_client_pick")
    if chosen:
        if st.button("Выбрать", type="primary"):
            st.session_state.rc_client = cmap[chosen]
            st.rerun()


#история рекомендаций

def _show_history(client: dict) -> None:
    rows = get_recommendations_by_client(client["id"])
    if not rows:
        return
    with st.expander(f"История рекомендаций ({len(rows)})"):
        import pandas as pd
        df = pd.DataFrame([{
            "Дата":      r["rec_date"].strftime("%d.%m.%Y") if r["rec_date"] else "—",
            "Тип":       "Тариф" if r["rec_type"] == "тариф" else "Устройство",
            "Наименование": r["item_name"] or "—",
            "Результат": r["result"],
            "Сотрудник": r["employee_name"] or "—",
        } for r in rows])
        st.dataframe(df, use_container_width=True, hide_index=True)


#параметры подбора

def _show_params_section() -> None:
    st.subheader("Параметры подбора")

    rec_type: str = st.radio(
        "Что подбираем?",
        ["Тариф", "Устройство"],
        horizontal=True,
        key="rc_rec_type_radio",
    )

    if rec_type != st.session_state.get("rc_rec_type"):
        st.session_state.rc_rec_type = rec_type
        for key in ("rc_results", "rc_selected", "rc_success", "rc_recorded"):
            st.session_state.pop(key, None)

    if rec_type == "Тариф":
        _params_tariff()
    else:
        _params_device()


def _params_tariff() -> None:
    col1, col2, col3 = st.columns(3)
    budget     = col1.number_input("Бюджет (₽/мес)", min_value=100, max_value=15000,
                                   value=1000, step=100, key="rc_t_budget")
    inet_prio  = col2.slider("Приоритет интернета", 0.0, 1.0, 0.5, 0.1, key="rc_t_inet",
                              format="%.1f")
    calls_prio = col3.slider("Приоритет звонков", 0.0, 1.0, 0.5, 0.1, key="rc_t_calls",
                              format="%.1f")

    col4, col5, col6 = st.columns(3)
    min_internet_gb = col4.select_slider(
        "Минимум интернета",
        options=[0, 5, 10, 15, 20, 30, 50],
        value=0,
        key="rc_t_min_inet",
        format_func=lambda v: "Не важно" if v == 0 else f"от {v} ГБ",
        help="Тарифы с меньшим пакетом интернета не будут показаны. Безлимит (∞) всегда проходит.",
    )
    min_minutes = col5.select_slider(
        "Минимум минут",
        options=[0, 100, 200, 300, 500, 1000],
        value=0,
        key="rc_t_min_mins",
        format_func=lambda v: "Не важно" if v == 0 else f"от {v} мин",
        help="Тарифы без минут (нет) не пройдут фильтр если выбрано значение > 0.",
    )
    min_sms = col6.select_slider(
        "Минимум SMS",
        options=[0, 30, 50, 100, 200],
        value=0,
        key="rc_t_min_sms",
        format_func=lambda v: "Не важно" if v == 0 else f"от {v} SMS",
        help="Тарифы без SMS не пройдут фильтр если выбрано значение > 0.",
    )

    operators = get_all_operators()
    op_ids    = [None] + [o["id"] for o in operators]
    op_names  = {None: "Любой оператор"} | {o["id"]: o["name"] for o in operators}
    op_filter = st.selectbox(
        "Предпочтительный оператор", op_ids,
        format_func=lambda k: op_names.get(k, "—"),
        key="rc_t_op",
    )

    if st.button("Подобрать тарифы", type="primary"):
        client_id = st.session_state.rc_client["id"]
        results   = recommend_tariffs(
            client_id, budget, inet_prio, calls_prio, op_filter,
            min_internet_gb=min_internet_gb,
            min_minutes=min_minutes,
            min_sms=min_sms,
        )
        st.session_state.rc_results = results
        for key in ("rc_selected", "rc_success", "rc_recorded"):
            st.session_state.pop(key, None)
        st.rerun()


def _params_device() -> None:
    col1, col2 = st.columns(2)
    budget = col1.number_input("Бюджет (₽)", min_value=1000, max_value=500_000,
                               value=50_000, step=5_000, key="rc_d_budget")

    categories = get_device_categories()
    cat_ids    = [None] + [c["id"] for c in categories]
    cat_names  = {None: "Любая категория"} | {c["id"]: c["name"] for c in categories}
    cat_filter = col2.selectbox(
        "Категория", cat_ids,
        format_func=lambda k: cat_names.get(k, "—"),
        key="rc_d_cat",
    )

    col3, col4 = st.columns(2)
    min_ram = col3.select_slider(
        "Минимальный объём ОЗУ",
        options=[0, 2, 4, 6, 8, 10, 12],
        value=0,
        key="rc_d_min_ram",
        help="0 — без ограничений. Аксессуары и часы не имеют ОЗУ и всегда попадают в выдачу.",
        format_func=lambda v: "Любой" if v == 0 else f"{v} ГБ",
    )
    storage_priority = col4.slider(
        "Приоритет объёма памяти",
        min_value=0.0, max_value=1.0, value=0.5, step=0.1,
        key="rc_d_storage_prio",
        help="0 — объём памяти не важен, 1 — максимальный приоритет.",
        format="%.1f",
    )

    if st.button("Подобрать устройства", type="primary"):
        client_id = st.session_state.rc_client["id"]
        results = recommend_devices(client_id, budget, cat_filter,
                                    min_ram=min_ram,
                                    storage_priority=storage_priority)
        st.session_state.rc_results = results
        for key in ("rc_selected", "rc_success", "rc_recorded"):
            st.session_state.pop(key, None)
        st.rerun()


#карточки результатов

def _tariff_card_body(rec: dict) -> None:
    st.markdown(f"#### {rec['name']}")
    st.caption(rec.get("operator_name", ""))
    col1, col2 = st.columns(2)
    col1.metric("Плата/мес", _fmt_money(rec["monthly_fee"]))
    col1.metric("Интернет",  _fmt_num(rec["internet_gb"], " ГБ"))
    col2.metric("Минуты",    _fmt_num(rec["minutes"], " мин"))
    col2.metric("SMS",       _fmt_num(rec["sms"]))


def _device_card_body(rec: dict) -> None:
    st.markdown(f"#### {rec['name']}")
    st.caption(f"{rec.get('manufacturer', '')} {rec.get('model', '')}")
    col1, col2 = st.columns(2)
    col1.metric("Цена",      _fmt_money(rec["current_price"]))
    col1.metric("Категория", rec.get("category_name", "—"))
    ram     = rec.get("ram_gb")
    storage = rec.get("storage_gb")
    col2.metric("ОЗУ",      f"{ram} ГБ"      if ram     is not None else "—")
    col2.metric("Память",   f"{storage} ГБ"  if storage is not None else "—")


def _show_results_section(
    results: list[dict],
    rec_type: str,
    client: dict,
    employee: dict,
) -> None:
    max_score = max((r["score"] for r in results), default=1.0) or 1.0
    recorded: set = st.session_state.get("rc_recorded", set())

    success = st.session_state.get("rc_success")
    if success:
        st.success(
            f"Рекомендация **«{success['name']}»** зафиксирована "
            f"как **{success['result']}**."
        )

    header_col, btn_col = st.columns([5, 1])
    header_col.subheader(f"Результаты: топ {len(results)}")
    if btn_col.button("Новый подбор", key="rc_new_search"):
        for key in ("rc_results", "rc_selected", "rc_success", "rc_recorded"):
            st.session_state.pop(key, None)
        st.rerun()

    if not results:
        st.warning("По заданным параметрам подходящих вариантов не найдено. Увеличьте бюджет.")
        return

    cols = st.columns(len(results))
    for i, (col, rec) in enumerate(zip(cols, results)):
        with col:
            with st.container(border=True):
                if rec_type == "Тариф":
                    _tariff_card_body(rec)
                else:
                    _device_card_body(rec)

                norm = rec["score"] / max_score
                st.progress(norm, text=f"Релевантность: {rec['score']:.0%}")

                already = i in recorded
                label   = "Зафиксировано" if already else "Рекомендовать"
                if st.button(
                    label, key=f"rc_rec_btn_{i}",
                    use_container_width=True,
                    disabled=already,
                    type="secondary" if already else "primary",
                ):
                    st.session_state.rc_selected = i
                    st.session_state.pop("rc_success", None)
                    st.rerun()

    selected = st.session_state.get("rc_selected")
    if selected is not None and selected < len(results):
        _show_record_form(results[selected], selected, rec_type, client, employee)


def _show_record_form(
    rec: dict,
    idx: int,
    rec_type: str,
    client: dict,
    employee: dict,
) -> None:
    st.divider()
    name        = rec.get("name", "—")
    client_name = " ".join(filter(None, [client.get("last_name"), client.get("first_name")]))

    with st.container(border=True):
        st.markdown(f"**Фиксация рекомендации для {client_name}:** «{name}»")

        with st.form("rc_record_form", clear_on_submit=False):
            result_label = st.radio(
                "Результат",
                ["принята", "отклонена"],
                horizontal=True,
            )
            col_ok, col_cancel, _ = st.columns([1, 1, 4])
            submitted = col_ok.form_submit_button(
                "Зафиксировать", type="primary", use_container_width=True,
            )
            cancelled = col_cancel.form_submit_button("Отмена", use_container_width=True)

        if cancelled:
            st.session_state.pop("rc_selected", None)
            st.rerun()

        if not submitted:
            return

        db_type = "тариф" if rec_type == "Тариф" else "устройство"
        kwargs: dict = {
            "client_id":   client["id"],
            "employee_id": employee["id"],
            "rec_type":    db_type,
            "result":      result_label,
        }
        if rec_type == "Тариф":
            kwargs["tariff_id"] = rec["id"]
        else:
            kwargs["device_id"] = rec["id"]

        try:
            create_recommendation(**kwargs)
            recorded: set = st.session_state.get("rc_recorded", set())
            recorded.add(idx)
            st.session_state.rc_recorded = recorded
            st.session_state.rc_success  = {"name": name, "result": result_label}
            st.session_state.pop("rc_selected", None)
            st.rerun()
        except Exception as exc:
            st.error(f"Ошибка при сохранении рекомендации: {exc}")


#главная функция

def show() -> None:
    st.header("Рекомендации")
    employee = st.session_state.get("employee", {})

    _show_client_section()
    client = st.session_state.get("rc_client")
    if not client:
        st.info("Выберите клиента, чтобы начать подбор.")
        return

    _show_history(client)

    st.divider()
    _show_params_section()

    results  = st.session_state.get("rc_results")
    if results is None:
        return

    rec_type: str = st.session_state.get("rc_rec_type", "Тариф")
    st.divider()
    if not results:
        label = "тарифов" if rec_type == "Тариф" else "устройств"
        st.warning(
            f"По заданным параметрам подходящих {label} не найдено. "
            "Попробуйте увеличить бюджет или изменить фильтры."
        )
    else:
        _show_results_section(results, rec_type, client, employee)
