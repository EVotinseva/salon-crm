"""
Утилита для добавления нового сотрудника в БД.
Запуск: python -m tools.add_employee
"""
from passlib.context import CryptContext
from db.connection import get_cursor

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


def add_employee() -> None:
    print("=== Добавление нового сотрудника ===\n")
    last_name   = input("Фамилия:    ").strip()
    first_name  = input("Имя:        ").strip()
    middle_name = input("Отчество:   ").strip() or None
    position    = input("Должность (Консультант-продавец / Управляющий): ").strip()
    hire_date   = input("Дата приёма (YYYY-MM-DD): ").strip()
    login       = input("Логин:      ").strip()
    password    = input("Пароль:     ").strip()

    password_hash = _pwd.hash(password)

    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO employees
                (last_name, first_name, middle_name, position, hire_date, login, password_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (last_name, first_name, middle_name, position, hire_date, login, password_hash))
        emp_id = cur.fetchone()["id"]

    print(f"\nСотрудник добавлен. id={emp_id}, логин={login}")


if __name__ == "__main__":
    add_employee()
