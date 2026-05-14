import importlib

import streamlit as st

from modules.auth import is_manager, login, logout

#иконка страницы прозрачный пиксель чтобы не было дефолтной короны streamlit
try:
    from PIL import Image as _Image
    _PAGE_ICON = _Image.new("RGBA", (1, 1), (0, 0, 0, 0))
except ImportError:
    _PAGE_ICON = None

#конфигурация страницы
st.set_page_config(
    page_title="Салон связи — CRM",
    page_icon=_PAGE_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)

_HIDE_ANCHORS_CSS = """
<style>
/* hide anchor link icons next to headings */
[data-testid="stHeadingWithActionElements"] a,
h1 a[href], h2 a[href], h3 a[href], h4 a[href] {
    display: none !important;
}
</style>
"""

#навигация страницы доступные разделы для каждой роли
_COMMON_PAGES = [
    ("Клиенты",       "views.clients_page"),
    ("Продажи",       "views.sales_page"),
    ("Тарифы",        "views.tariffs_page"),
    ("Рекомендации",  "views.recommendations_page"),
]
_MANAGER_PAGES = [
    ("Дашборд",       "views.dashboard_page"),
    ("Прогноз спроса","views.forecast_page"),
    ("Справочники",   "views.references_page"),
]


#форма входа
def _show_login() -> None:
    col_l, col_c, col_r = st.columns([1, 1.4, 1])
    with col_c:
        st.markdown("<br><br>", unsafe_allow_html=True)
        st.markdown("## Салон связи")
        st.markdown("### Вход в систему")

        with st.form("login_form", clear_on_submit=False):
            login_val = st.text_input("Логин", placeholder="consultant / manager")
            pass_val  = st.text_input("Пароль", type="password")
            submitted = st.form_submit_button("Войти", use_container_width=True)

        if submitted:
            if not login_val or not pass_val:
                st.error("Введите логин и пароль.")
                return
            employee = login(login_val.strip(), pass_val)
            if employee is None:
                st.error("Неверный логин или пароль.")
            else:
                st.session_state.employee = employee
                st.rerun()


#боковая панель с навигацией и данными текущего пользователя
def _show_sidebar(employee: dict) -> str:
    with st.sidebar:
        st.markdown("## Салон связи")
        st.divider()

        pages = list(_COMMON_PAGES)
        if is_manager(employee):
            pages += _MANAGER_PAGES

        if "page" not in st.session_state:
            st.session_state.page = pages[0][1]

        for label, module in pages:
            active      = st.session_state.page == module
            button_type = "primary" if active else "secondary"
            if st.button(
                label,
                key=f"nav_{module}",
                use_container_width=True,
                type=button_type,
            ):
                st.session_state.page = module
                st.rerun()

        st.divider()
        st.markdown(f"**{employee['short_name']}**")
        st.caption(employee["position"])
        if st.button("Выйти", use_container_width=True):
            logout()

    return st.session_state.page


#загрузка и рендер страницы по имени модуля
def _render_page(module_path: str) -> None:
    try:
        module = importlib.import_module(module_path)
        importlib.reload(module)
        module.show()
    except ModuleNotFoundError:
        st.error(f"Страница `{module_path}` не найдена.")
    except Exception as exc:
        st.exception(exc)


#точка входа
def main() -> None:
    st.markdown(_HIDE_ANCHORS_CSS, unsafe_allow_html=True)
    employee = st.session_state.get("employee")

    if employee is None:
        _show_login()
        return

    current_page = _show_sidebar(employee)
    _render_page(current_page)


main()
