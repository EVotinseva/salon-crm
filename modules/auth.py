import streamlit as st
from db.queries import get_employee_by_login, verify_password


def login(login_str: str, password: str) -> dict | None:
    #проверяет учётные данные возвращает словарь сотрудника или None
    if not verify_password(login_str, password):
        return None
    employee = get_employee_by_login(login_str)
    if employee is None:
        return None
    role = get_role(employee)
    return {
        "id":         employee["id"],
        "login":      employee["login"],
        "full_name":  f"{employee['last_name']} {employee['first_name']} {employee['middle_name'] or ''}".strip(),
        "short_name": f"{employee['last_name']} {employee['first_name'][0]}.",
        "position":   employee["position"],
        "role":       role,
    }


def get_role(employee: dict) -> str:
    return "manager" if employee.get("position") == "Управляющий" else "consultant"


def is_manager(employee: dict) -> bool:
    return employee.get("role") == "manager"


def logout() -> None:
    for key in ("employee", "page"):
        st.session_state.pop(key, None)
    st.rerun()
