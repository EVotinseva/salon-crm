"""
Миграция: добавляет колонки ram_gb и storage_gb в таблицу devices.
Запуск: python -m tools.migrate_add_device_specs

Безопасно запускать повторно — проверяет наличие колонок перед добавлением.
Аксессуары и умные часы оставляют оба поля NULL.
"""
from db.connection import get_cursor


def _column_exists(cur, table: str, column: str) -> bool:
    cur.execute("""
        SELECT 1 FROM information_schema.columns
        WHERE table_name = %s AND column_name = %s
    """, (table, column))
    return cur.fetchone() is not None


def run() -> None:
    with get_cursor() as cur:
        has_ram     = _column_exists(cur, "devices", "ram_gb")
        has_storage = _column_exists(cur, "devices", "storage_gb")

    if has_ram and has_storage:
        print("Колонки devices.ram_gb и devices.storage_gb уже существуют — миграция не нужна.")
        return

    with get_cursor(commit=True) as cur:
        if not has_ram:
            cur.execute("ALTER TABLE devices ADD COLUMN ram_gb INTEGER")
            print("✓ Колонка devices.ram_gb добавлена.")
        if not has_storage:
            cur.execute("ALTER TABLE devices ADD COLUMN storage_gb INTEGER")
            print("✓ Колонка devices.storage_gb добавлена.")

    print("Миграция завершена. Заполните значения через seed или вручную.")


if __name__ == "__main__":
    run()
