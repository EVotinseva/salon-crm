"""
Расширение каталога: добавляет оператора Теле2, новые тарифы по всем операторам
и устройства во всех ценовых сегментах для демонстрации работы рекомендаций.

Запуск: python -m tools.seed_extended_catalog
Идемпотентен — не добавляет записи, которые уже существуют (проверка по имени).
"""
from datetime import date
from db.connection import get_cursor


def _op_id(cur, name: str) -> int | None:
    cur.execute("SELECT id FROM operators WHERE name = %s", (name,))
    row = cur.fetchone()
    return row["id"] if row else None


def _tariff_exists(cur, operator_id: int, name: str) -> bool:
    cur.execute(
        "SELECT 1 FROM tariffs WHERE operator_id = %s AND name = %s AND status = 'активен'",
        (operator_id, name),
    )
    return cur.fetchone() is not None


def _device_exists(cur, name: str) -> bool:
    cur.execute("SELECT 1 FROM devices WHERE name = %s", (name,))
    return cur.fetchone() is not None


def _cat_id(cur, name: str) -> int | None:
    cur.execute("SELECT id FROM device_categories WHERE name = %s", (name,))
    row = cur.fetchone()
    return row["id"] if row else None


def run() -> None:
    with get_cursor(commit=True) as cur:

        # ── Теле2: добавить если нет ─────────────────────────────────────────
        tele2_id = _op_id(cur, "Теле2")
        if tele2_id is None:
            cur.execute(
                "INSERT INTO operators (name, description) VALUES (%s, %s) RETURNING id",
                ("Теле2", "Федеральный оператор с фокусом на доступных тарифах"),
            )
            tele2_id = cur.fetchone()["id"]
            print(f"  + Оператор Теле2 (id={tele2_id})")
        else:
            print(f"  = Теле2 уже существует (id={tele2_id})")

        mts_id     = _op_id(cur, "МТС")
        beeline_id = _op_id(cur, "Билайн")
        megafon_id = _op_id(cur, "МегаФон")

        # ── Новые тарифы ─────────────────────────────────────────────────────
        START = date(2024, 1, 1)

        new_tariffs = [
            # МТС — добавляем средний сегмент и ультрабюджет
            (mts_id,     "МТС Старт",       200,  3,   100, 30),
            (mts_id,     "МТС Smart M+",    900,  25,  None,200),
            (mts_id,     "МТС Ultra",      1500,  50,  None,None),

            # Билайн — заполняем пробелы
            (beeline_id, "Билайн Базовый",  250,  5,   100, 30),
            (beeline_id, "Билайн Плюс",     500,  12,  300, 100),
            (beeline_id, "Билайн Актив",    900,  30,  None,200),
            (beeline_id, "Билайн VIP",     1200,  40,  None,None),

            # МегаФон — заполняем пробелы
            (megafon_id, "МегаФон Лайт",   300,   6,  200, 50),
            (megafon_id, "МегаФон Смарт",  550,  15,  500, 100),
            (megafon_id, "МегаФон Макс",  1200,  40,  None,None),

            # Теле2 — полная линейка
            (tele2_id,   "Теле2 S",        280,   6,  100, 30),
            (tele2_id,   "Теле2 M",        490,  15,  300, 100),
            (tele2_id,   "Теле2 L",        780,  25,  None,200),
            (tele2_id,   "Теле2 XL",      1050,  40,  None,None),
            (tele2_id,   "Теле2 MAX",     1400,  50,  None,None),
        ]

        added_t = 0
        for op_id, name, fee, inet, mins, sms in new_tariffs:
            if op_id is None:
                continue
            if _tariff_exists(cur, op_id, name):
                print(f"  = {name} уже существует")
                continue
            cur.execute("""
                INSERT INTO tariffs
                    (operator_id, name, monthly_fee, internet_gb, minutes, sms, start_date, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'активен')
            """, (op_id, name, fee, inet, mins, sms, START))
            print(f"  + Тариф «{name}» ({fee}₽)")
            added_t += 1

        # ── Новые устройства ──────────────────────────────────────────────────
        cat_phone  = _cat_id(cur, "Смартфоны")
        cat_tablet = _cat_id(cur, "Планшеты")
        cat_acc    = _cat_id(cur, "Аксессуары")
        cat_watch  = _cat_id(cur, "Умные часы")

        # (cat, name, manufacturer, model, price, stock, ram, storage)
        new_devices = [
            # Бюджетные смартфоны (10 000–30 000 ₽)
            (cat_phone,  "Samsung Galaxy A15",    "Samsung", "SM-A155F",     14_990, 15, 4,  64),
            (cat_phone,  "Xiaomi Redmi Note 13",  "Xiaomi",  "23090RA98G",   22_990, 12, 6, 128),
            (cat_phone,  "Realme 12",             "Realme",  "RMX3871",      27_990, 10, 8, 256),

            # Средний сегмент (35 000–65 000 ₽)
            (cat_phone,  "Nothing Phone 2a",      "Nothing", "A065",         38_990,  6,12, 256),
            (cat_phone,  "Google Pixel 8a",       "Google",  "GX7AS",        49_990,  4, 8, 128),
            (cat_phone,  "Samsung Galaxy S23 FE", "Samsung", "SM-S711B",     44_990,  5, 8, 256),

            # Флагман
            (cat_phone,  "iPhone 15 Plus",        "Apple",   "A3094",        99_990,  3, 6, 256),

            # Бюджетные планшеты
            (cat_tablet, "Lenovo Tab M11",        "Lenovo",  "ZADA0172RU",   16_990, 10, 4, 128),
            (cat_tablet, "Samsung Galaxy Tab A9+","Samsung", "SM-X210",      24_990,  7, 4,  64),

            # Аксессуары
            (cat_acc,    "Xiaomi Redmi Buds 5",   "Xiaomi",  "BHR7648CN",     3_990, 20,None,None),
            (cat_acc,    "JBL Tune 770NC",        "JBL",     "JBLT770NC",     6_990, 12,None,None),
            (cat_acc,    "Samsung Galaxy Buds3",  "Samsung", "SM-R530",      12_990, 10,None,None),

            # Умные часы
            (cat_watch,  "Samsung Galaxy Watch 7","Samsung", "SM-L300",      24_990,  6,None,None),
            (cat_watch,  "Xiaomi Watch S3",       "Xiaomi",  "BHR7874GL",    14_990,  8,None,None),
        ]

        added_d = 0
        for cat, name, mfr, model, price, stock, ram, storage in new_devices:
            if cat is None:
                continue
            if _device_exists(cur, name):
                print(f"  = {name} уже существует")
                continue
            cur.execute("""
                INSERT INTO devices
                    (category_id, name, manufacturer, model, current_price,
                     stock_quantity, ram_gb, storage_gb)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (cat, name, mfr, model, price, stock, ram, storage))
            print(f"  + Устройство «{name}» ({price:,}₽  ram={ram}  st={storage})")
            added_d += 1

    print(f"\nГотово: добавлено {added_t} тарифов, {added_d} устройств.")


if __name__ == "__main__":
    run()
