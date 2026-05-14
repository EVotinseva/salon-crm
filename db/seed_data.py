"""
Тестовые данные для salon_crm.
Запуск: python -m db.seed_data
"""
from datetime import date, datetime, time, timedelta
from passlib.context import CryptContext

from db.connection import get_cursor

_pwd  = CryptContext(schemes=["bcrypt"], deprecated="auto")
_TODAY = date.today()


def _d(days_ago: int) -> date:
    return _TODAY - timedelta(days=days_ago)


def _dt(days_ago: int) -> datetime:
    return datetime.combine(_d(days_ago), time(11, 0))


def _ins(cur, table: str, row: dict):
    """Вставляет одну строку, возвращает RETURNING *."""
    cols = ", ".join(row.keys())
    ph   = ", ".join(["%s"] * len(row))
    cur.execute(
        f"INSERT INTO {table} ({cols}) VALUES ({ph}) RETURNING *",  # noqa: S608
        list(row.values()),
    )
    return cur.fetchone()


#---

def seed_all() -> None:
    #guard — базовые справочники вставляем только один раз
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM operators")
        if cur.fetchone()["n"] > 0:
            print("Базовые данные уже существуют.")
            _extend_if_needed()
            return

    counts: dict[str, int] = {}

    with get_cursor(commit=True) as cur:

        #operators
        ops = [
            _ins(cur, "operators", {"name": "МТС",     "description": "Мобильные ТелеСистемы — крупнейший оператор России"}),
            _ins(cur, "operators", {"name": "Билайн",  "description": "Вымпелком — федеральный оператор мобильной связи"}),
            _ins(cur, "operators", {"name": "МегаФон", "description": "Второй по величине оператор России"}),
        ]
        counts["operators"] = len(ops)
        mts_id, beeline_id, megafon_id = (o["id"] for o in ops)

        #device_categories
        cats = [
            _ins(cur, "device_categories", {"name": "Смартфоны"}),
            _ins(cur, "device_categories", {"name": "Планшеты"}),
            _ins(cur, "device_categories", {"name": "Аксессуары"}),
            _ins(cur, "device_categories", {"name": "Умные часы"}),
        ]
        counts["device_categories"] = len(cats)
        cat_phone, cat_tablet, cat_acc, cat_watch = (c["id"] for c in cats)

        #employees
        emps = [
            _ins(cur, "employees", {
                "last_name": "Иванова", "first_name": "Анна", "middle_name": "Сергеевна",
                "position": "Консультант-продавец", "hire_date": date(2022, 3, 1),
                "login": "consultant",
                "password_hash": _pwd.hash("consultant123"),
            }),
            _ins(cur, "employees", {
                "last_name": "Петров", "first_name": "Дмитрий", "middle_name": "Александрович",
                "position": "Управляющий", "hire_date": date(2020, 8, 15),
                "login": "manager",
                "password_hash": _pwd.hash("manager123"),
            }),
        ]
        counts["employees"] = len(emps)
        emp_cons, emp_mgr = (e["id"] for e in emps)

        #tariffs
        tariff_data = [
            #МТС
            (mts_id,     "МТС Smart S",       300,  5,  200, 50,   "активен"),
            (mts_id,     "МТС Smart M",        600, 15,  500, 100,  "активен"),
            (mts_id,     "МТС Premium",       1200, 50, None, 200,  "активен"),
            #Билайн
            (beeline_id, "Билайн Старт",       350,  8,  300, 50,   "активен"),
            (beeline_id, "Билайн Развитие",    700, 20, None, 100,  "активен"),
            (beeline_id, "Билайн Максимум",   1400, 50, None, None, "активен"),
            #МегаФон
            (megafon_id, "МегаФон Базовый",   400, 10,  300, 100,  "активен"),
            (megafon_id, "МегаФон Оптимум",   800, 25,  800, 200,  "активен"),
            (megafon_id, "МегаФон VIP",       1500, 50, None, None, "активен"),
        ]
        tariffs = [
            _ins(cur, "tariffs", {
                "operator_id": op, "name": name, "monthly_fee": fee,
                "internet_gb": gb, "minutes": mins, "sms": sms,
                "start_date": date(2024, 1, 1), "status": status,
            })
            for op, name, fee, gb, mins, sms, status in tariff_data
        ]
        counts["tariffs"] = len(tariffs)
        t = [row["id"] for row in tariffs]
        #t[0..2]=МТС, t[3..5]=Билайн, t[6..8]=МегаФон

        #devices
        #stock_quantity выбраны с запасом для 20 тестовых продаж (расчёт ниже)
        #idx  category      name                     mfr        model          price    stock  ram  storage
        device_data = [
            (cat_phone,  "iPhone 15",            "Apple",   "A3090",       89_990,  5,   6, 128),  # 0
            (cat_phone,  "Galaxy S24",           "Samsung", "SM-S921B",    79_990,  7,   8, 128),  # 1
            (cat_phone,  "Xiaomi 14",            "Xiaomi",  "23127PN0CC",  54_990, 10,  12, 256),  # 2
            (cat_phone,  "iPhone 15 Pro",        "Apple",   "A3102",      119_990,  3,   8, 256),  # 3
            (cat_phone,  "Galaxy A55",           "Samsung", "SM-A556B",    34_990, 12,   8, 128),  # 4
            (cat_tablet, "iPad Air (M2)",        "Apple",   "M2 2024",     64_990,  4,   8, 128),  # 5
            (cat_tablet, "Galaxy Tab S9",        "Samsung", "SM-X710",     69_990,  3,   8, 128),  # 6
            (cat_watch,  "Apple Watch Series 9", "Apple",   "A2978",       32_990,  8,None,None),  # 7
            (cat_acc,    "AirPods Pro 2",        "Apple",   "A3048",       19_990, 15,None,None),  # 8
            (cat_tablet, "Redmi Pad SE",         "Xiaomi",  "23073RPBFG",  18_990,  9,   4, 128),  # 9
        ]
        devices = [
            _ins(cur, "devices", {
                "category_id": cat, "name": name, "manufacturer": mfr,
                "model": model, "current_price": price, "stock_quantity": stock,
                "ram_gb": ram, "storage_gb": storage,
            })
            for cat, name, mfr, model, price, stock, ram, storage in device_data
        ]
        counts["devices"] = len(devices)
        d  = [row["id"]            for row in devices]   # device IDs
        dp = [row["current_price"] for row in devices]   # prices for sale_items

        #clients
        client_data = [
            ("Смирнов",  "Алексей",  "Игоревич",     "+79161234501", date(1985,  3, 15)),
            ("Козлова",  "Мария",    "Дмитриевна",   "+79161234502", date(1990,  7, 22)),
            ("Новиков",  "Сергей",   "Андреевич",    "+79161234503", date(1978, 11,  8)),
            ("Морозова", "Елена",    "Петровна",     "+79161234504", date(1995,  5, 30)),
            ("Фёдоров",  "Николай",  "Викторович",   "+79161234505", date(1983,  9, 17)),
            ("Соколова", "Ирина",    "Александровна","+79161234506", date(1992,  2, 11)),
            ("Волков",   "Андрей",   "Михайлович",   "+79161234507", date(1975, 12, 25)),
            ("Лебедева", "Татьяна",  "Олеговна",     "+79161234508", date(1988,  8,  4)),
            ("Зайцев",   "Михаил",   "Сергеевич",    "+79161234509", date(2000,  6, 19)),
            ("Захарова", "Ольга",    "Николаевна",   "+79161234510", date(1970,  4,  3)),
        ]
        clients = [
            _ins(cur, "clients", {
                "last_name": ln, "first_name": fn, "middle_name": mn,
                "phone": phone, "birth_date": bd,
            })
            for ln, fn, mn, phone, bd in client_data
        ]
        counts["clients"] = len(clients)
        c = [row["id"] for row in clients]

        #sales + sale_items
        #Формат: (client_id, employee_id, days_ago, [(device_idx, qty), ...])
        #Итоговое потребление остатков (проверено вручную, все >= 0):
        #  d[0] iPhone15    5-3=2  d[1] S24     7-2=5  d[2] Xiaomi14  10-2=8
        #  d[3] iPhone15Pro 3-2=1  d[4] A55    12-8=4  d[5] iPadAir    4-2=2
        #  d[6] TabS9       3-1=2  d[7] Watch   8-3=5  d[8] AirPods  15-7=8
        #  d[9] RedmiPad    9-3=6
        sales_plan = [
            (c[0], emp_cons, 85, [(0, 1)]),
            (c[1], emp_mgr,  82, [(1, 1), (8, 1)]),
            (c[2], emp_cons, 79, [(4, 2)]),
            (c[3], emp_cons, 76, [(2, 1), (9, 1)]),
            (c[4], emp_mgr,  73, [(8, 2)]),
            (c[5], emp_cons, 70, [(7, 1)]),
            (c[6], emp_mgr,  65, [(3, 1)]),
            (c[7], emp_cons, 60, [(5, 1), (8, 1)]),
            (c[8], emp_mgr,  55, [(4, 1)]),
            (c[9], emp_cons, 50, [(0, 1)]),
            (c[0], emp_mgr,  45, [(1, 1)]),
            (c[1], emp_cons, 42, [(6, 1), (7, 1)]),
            (c[2], emp_mgr,  39, [(2, 1), (8, 1)]),
            (c[3], emp_cons, 35, [(4, 3)]),
            (c[4], emp_mgr,  30, [(9, 2)]),
            (c[5], emp_cons, 25, [(0, 1), (8, 1)]),
            (c[6], emp_mgr,  20, [(7, 1)]),
            (c[7], emp_cons, 15, [(3, 1)]),
            (c[8], emp_mgr,  10, [(5, 1)]),
            (c[9], emp_cons,  5, [(4, 2), (8, 1)]),
        ]

        item_count = 0
        for client_id, emp_id, days_ago, items in sales_plan:
            total = sum(qty * dp[dev_idx] for dev_idx, qty in items)
            cur.execute("""
                INSERT INTO sales (client_id, employee_id, sale_date, total_amount)
                VALUES (%s, %s, %s, %s) RETURNING id
            """, (client_id, emp_id, _dt(days_ago), total))
            sale_id = cur.fetchone()["id"]

            for dev_idx, qty in items:
                cur.execute("""
                    INSERT INTO sale_items (sale_id, device_id, quantity, price_at_sale)
                    VALUES (%s, %s, %s, %s)
                """, (sale_id, d[dev_idx], qty, dp[dev_idx]))
                cur.execute(
                    "UPDATE devices SET stock_quantity = stock_quantity - %s WHERE id = %s",
                    (qty, d[dev_idx]),
                )
                item_count += 1

        counts["sales"]      = len(sales_plan)
        counts["sale_items"] = item_count

        #tariff_connections
        #Типы: новое×6, смена×5, MNP×4 | статусы: активно×11, завершено×2, отменено×2
        conn_data = [
            (c[0], emp_cons, t[0], "+79161234501", "новое",  _d(88), "активно"),
            (c[1], emp_mgr,  t[3], "+79161234502", "новое",  _d(85), "активно"),
            (c[2], emp_cons, t[6], "+79161234503", "MNP",    _d(80), "активно"),
            (c[3], emp_mgr,  t[1], "+79161234504", "новое",  _d(75), "активно"),
            (c[4], emp_cons, t[4], "+79161234505", "смена",  _d(70), "активно"),
            (c[5], emp_mgr,  t[7], "+79161234506", "новое",  _d(65), "завершено"),
            (c[6], emp_cons, t[2], "+79161234507", "MNP",    _d(60), "активно"),
            (c[7], emp_mgr,  t[5], "+79161234508", "смена",  _d(55), "активно"),
            (c[8], emp_cons, t[8], "+79161234509", "новое",  _d(50), "активно"),
            (c[9], emp_mgr,  t[0], "+79161234510", "новое",  _d(45), "завершено"),
            (c[0], emp_cons, t[3], "+79161234501", "смена",  _d(40), "активно"),
            (c[2], emp_mgr,  t[6], "+79161234503", "смена",  _d(35), "активно"),
            (c[5], emp_cons, t[8], "+79161234506", "MNP",    _d(25), "активно"),
            (c[7], emp_mgr,  t[1], "+79161234508", "смена",  _d(15), "активно"),
            (c[9], emp_cons, t[4], "+79161234510", "MNP",    _d(7),  "отменено"),
        ]
        for cl_id, emp_id, tar_id, phone, conn_type, conn_date, status in conn_data:
            _ins(cur, "tariff_connections", {
                "client_id": cl_id, "employee_id": emp_id, "tariff_id": tar_id,
                "phone_number": phone, "connection_type": conn_type,
                "connection_date": conn_date, "status": status,
            })
        counts["tariff_connections"] = len(conn_data)

        #recommendations
        #20 рекомендаций: 12 принята (60%), 8 отклонена
        rec_data = [
            #тарифы
            (c[0], emp_cons, "тариф",     t[2], None,    _d(84), "принята"),
            (c[1], emp_mgr,  "тариф",     t[5], None,    _d(81), "отклонена"),
            (c[2], emp_cons, "тариф",     t[8], None,    _d(78), "принята"),
            (c[3], emp_mgr,  "тариф",     t[1], None,    _d(74), "принята"),
            (c[4], emp_cons, "тариф",     t[4], None,    _d(69), "отклонена"),
            (c[5], emp_mgr,  "тариф",     t[7], None,    _d(64), "принята"),
            (c[6], emp_cons, "тариф",     t[2], None,    _d(59), "принята"),
            (c[7], emp_mgr,  "тариф",     t[5], None,    _d(54), "отклонена"),
            (c[8], emp_cons, "тариф",     t[8], None,    _d(49), "принята"),
            (c[9], emp_mgr,  "тариф",     t[0], None,    _d(44), "принята"),
            #устройства
            (c[0], emp_cons, "устройство", None, d[0],  _d(83), "принята"),
            (c[1], emp_mgr,  "устройство", None, d[3],  _d(80), "отклонена"),
            (c[2], emp_cons, "устройство", None, d[2],  _d(77), "принята"),
            (c[3], emp_mgr,  "устройство", None, d[7],  _d(73), "принята"),
            (c[4], emp_cons, "устройство", None, d[4],  _d(68), "отклонена"),
            (c[5], emp_mgr,  "устройство", None, d[5],  _d(63), "принята"),
            (c[6], emp_cons, "устройство", None, d[8],  _d(58), "отклонена"),
            (c[7], emp_mgr,  "устройство", None, d[1],  _d(53), "принята"),
            (c[8], emp_cons, "устройство", None, d[6],  _d(48), "отклонена"),
            (c[9], emp_mgr,  "устройство", None, d[9],  _d(43), "принята"),
        ]
        for cl_id, emp_id, rec_type, tar_id, dev_id, rec_date, result in rec_data:
            _ins(cur, "recommendations", {
                "client_id": cl_id, "employee_id": emp_id,
                "type": rec_type, "tariff_id": tar_id, "device_id": dev_id,
                "recommendation_date": rec_date, "result": result,
            })
        counts["recommendations"] = len(rec_data)

        #demand_forecasts заполнится модулем прогнозирования
        counts["demand_forecasts"] = 0

    #итоговая статистика
    print("\nВставлено записей:")
    print(f"  {'Таблица':<24} {'Кол-во':>6}")
    print(f"  {'-'*31}")
    total = 0
    for table, n in counts.items():
        note = "  (заполнится позже)" if n == 0 else ""
        print(f"  {table:<24} {n:>6}{note}")
        total += n
    print(f"  {'-'*31}")
    print(f"  {'Итого':<24} {total:>6}\n")

    _extend_if_needed()


#расширение истории продаж для прогнозирования

def _extend_if_needed() -> None:
    """Проверяет нужно ли добавить исторические продажи и добавляет если да."""
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM sales")
        n = cur.fetchone()["n"]
    if n < 50:
        added = seed_extended_sales()
        print(f"Добавлено {added} исторических продаж (итого в БД: {n + added}).")
    else:
        print(f"Продаж в БД: {n}. Расширение не требуется.")


def seed_extended_sales() -> int:
    """
    Добавляет 40 исторических продаж за период ~91–259 дней назад
    (≈ 6 месяцев до текущих 3 месяцев = итого 9 месяцев истории).

    Каждое из 10 устройств получает по 4 продажи с интервалом ~7 недель —
    гарантированно в разных календарных неделях, что даёт ≥ 4 точки для ML.

    Stock НЕ обновляется: это исторические данные, текущий остаток уже отражает
    результат основных 20 продаж.
    """
    with get_cursor() as cur:
        cur.execute("SELECT id, current_price FROM devices ORDER BY id")
        devs = cur.fetchall()
        d  = [row["id"]                    for row in devs]   # device IDs [0..9]
        dp = [float(row["current_price"])  for row in devs]

        cur.execute("SELECT id FROM employees ORDER BY id")
        emps     = [row["id"] for row in cur.fetchall()]
        emp_cons, emp_mgr = emps[0], emps[1]

        cur.execute("SELECT id FROM clients ORDER BY id")
        c = [row["id"] for row in cur.fetchall()]

    #4 волны × 10 устройств = 40 продаж
    #base_day: d[0]=91, d[1]=93, …, d[9]=109 — чтобы каждое устройство
    #стартовало в своей уникальной неделе
    #wave_step=50 дней ≈ 7 недель — гарантирует разные calendar weeks
    schedule: list[tuple[int, int]] = []
    for dev_idx in range(10):
        base = 91 + dev_idx * 2          # 91, 93, 95, …, 109
        for wave in range(4):
            schedule.append((dev_idx, base + wave * 50))

    #Сортируем от самых давних к свежим (читаемый порядок в таблице)
    schedule.sort(key=lambda x: x[1], reverse=True)

    with get_cursor(commit=True) as cur:
        for i, (dev_idx, days_ago) in enumerate(schedule):
            client_id = c[i % len(c)]
            emp_id    = emp_cons if i % 2 == 0 else emp_mgr

            cur.execute("""
                INSERT INTO sales (client_id, employee_id, sale_date, total_amount)
                VALUES (%s, %s, %s, %s) RETURNING id
            """, (client_id, emp_id, _dt(days_ago), dp[dev_idx]))
            sale_id = cur.fetchone()["id"]

            cur.execute("""
                INSERT INTO sale_items (sale_id, device_id, quantity, price_at_sale)
                VALUES (%s, %s, %s, %s)
            """, (sale_id, d[dev_idx], 1, dp[dev_idx]))
            #↑ stock НЕ трогаем

    return len(schedule)


if __name__ == "__main__":
    seed_all()
