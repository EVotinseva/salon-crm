"""
Миграция: добавляет колонку status в таблицу sales.
Запуск: python -m tools.migrate_add_sale_status

Безопасно запускать повторно — использует IF NOT EXISTS для проверки.
Все существующие записи получат status='активна' (DEFAULT).
"""
from db.connection import get_cursor


def run() -> None:
    with get_cursor() as cur:
        cur.execute("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'sales' AND column_name = 'status'
        """)
        already_exists = cur.fetchone() is not None

    if already_exists:
        print("Колонка sales.status уже существует — миграция не нужна.")
        return

    with get_cursor(commit=True) as cur:
        cur.execute("""
            ALTER TABLE sales
            ADD COLUMN status VARCHAR(10) NOT NULL DEFAULT 'активна'
            CHECK (status IN ('активна', 'отменена'))
        """)
    print("✓ Колонка sales.status добавлена. Все существующие строки: status='активна'.")


if __name__ == "__main__":
    run()
