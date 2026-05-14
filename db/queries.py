from datetime import date
from typing import Optional

import psycopg2.extras
from passlib.context import CryptContext

from db.connection import get_connection, get_cursor

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


#клиенты

def get_client_by_phone(phone: str):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM clients WHERE phone = %s", (phone,))
        return cur.fetchone()


def get_client_by_id(client_id: int):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM clients WHERE id = %s", (client_id,))
        return cur.fetchone()


def get_client_history(client_id: int):
    #история покупок и подключений тарифов клиента
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                'sale'            AS event_type,
                s.sale_date::date AS event_date,
                s.total_amount,
                NULL::TEXT        AS tariff_name,
                NULL::TEXT        AS connection_type,
                s.status,
                STRING_AGG(d.name || ' ×' || si.quantity, ', ') AS details
            FROM sales s
            JOIN sale_items si ON si.sale_id   = s.id
            JOIN devices    d  ON d.id          = si.device_id
            WHERE s.client_id = %s
            GROUP BY s.id, s.sale_date, s.total_amount, s.status

            UNION ALL

            SELECT
                'tariff'             AS event_type,
                tc.connection_date   AS event_date,
                NULL::NUMERIC        AS total_amount,
                t.name               AS tariff_name,
                tc.connection_type,
                tc.status,
                tc.phone_number      AS details
            FROM tariff_connections tc
            JOIN tariffs t ON t.id = tc.tariff_id
            WHERE tc.client_id = %s

            ORDER BY event_date DESC
        """, (client_id, client_id))
        return cur.fetchall()


def create_client(last_name: str, first_name: str, phone: str,
                  middle_name: Optional[str] = None,
                  birth_date: Optional[date] = None):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO clients (last_name, first_name, middle_name, phone, birth_date)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
        """, (last_name, first_name, middle_name, phone, birth_date))
        return cur.fetchone()


def update_client(client_id: int, last_name: str, first_name: str,
                  middle_name: Optional[str], phone: str,
                  birth_date: Optional[date]):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE clients
            SET last_name=%s, first_name=%s, middle_name=%s, phone=%s, birth_date=%s
            WHERE id=%s RETURNING *
        """, (last_name, first_name, middle_name, phone, birth_date, client_id))
        return cur.fetchone()


def get_all_clients(search_name: Optional[str] = None):
    with get_cursor() as cur:
        if search_name:
            pattern = f"%{search_name}%"
            cur.execute("""
                SELECT *
                FROM clients
                WHERE lower(last_name || ' ' || first_name
                      || COALESCE(' ' || middle_name, '')) LIKE lower(%s)
                   OR phone LIKE %s
                ORDER BY last_name, first_name
            """, (pattern, pattern))
        else:
            cur.execute("SELECT * FROM clients ORDER BY last_name, first_name")
        return cur.fetchall()


def get_clients_stats() -> dict:
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                COUNT(*)                                                              AS total,
                COUNT(*) FILTER (WHERE registration_date >= CURRENT_DATE - 30)       AS new_30d
            FROM clients
        """)
        return dict(cur.fetchone())


#сотрудники

def get_employee_by_login(login: str):
    with get_cursor() as cur:
        cur.execute("SELECT * FROM employees WHERE login = %s", (login,))
        return cur.fetchone()


def verify_password(login: str, password: str) -> bool:
    employee = get_employee_by_login(login)
    if not employee:
        return False
    return _pwd.verify(password, employee["password_hash"])


def get_all_employees():
    with get_cursor() as cur:
        cur.execute("""
            SELECT id, last_name, first_name, middle_name, position, hire_date, login
            FROM employees
            ORDER BY last_name, first_name
        """)
        return cur.fetchall()


def create_employee(last_name: str, first_name: str, middle_name: Optional[str],
                    position: str, hire_date: date, login: str, password_hash: str):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO employees
                (last_name, first_name, middle_name, position, hire_date, login, password_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, last_name, first_name, login, position
        """, (last_name, first_name, middle_name, position, hire_date, login, password_hash))
        return cur.fetchone()


def update_employee_password(employee_id: int, password_hash: str):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE employees SET password_hash = %s
            WHERE id = %s RETURNING id, login, last_name, first_name
        """, (password_hash, employee_id))
        return cur.fetchone()


#устройства

def get_all_devices(in_stock_only: bool = True):
    with get_cursor() as cur:
        sql = """
            SELECT d.*, dc.name AS category_name
            FROM devices d
            JOIN device_categories dc ON dc.id = d.category_id
        """
        if in_stock_only:
            sql += " WHERE d.stock_quantity > 0"
        sql += " ORDER BY dc.name, d.name"
        cur.execute(sql)
        return cur.fetchall()


def get_device_by_id(device_id: int):
    with get_cursor() as cur:
        cur.execute("""
            SELECT d.*, dc.name AS category_name
            FROM devices d
            JOIN device_categories dc ON dc.id = d.category_id
            WHERE d.id = %s
        """, (device_id,))
        return cur.fetchone()


def update_stock(device_id: int, quantity_delta: int):
    #меняет остаток на delta отрицательное значение это списание
    with get_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE devices
            SET stock_quantity = stock_quantity + %s
            WHERE id = %s
            RETURNING stock_quantity
        """, (quantity_delta, device_id))
        row = cur.fetchone()
        if row is None:
            raise ValueError(f"Устройство id={device_id} не найдено")
        return row["stock_quantity"]


def get_device_categories():
    with get_cursor() as cur:
        cur.execute("SELECT * FROM device_categories ORDER BY name")
        return cur.fetchall()


def get_category_popularity() -> dict:
    #количество продаж по категориям за 90 дней нужно для скоринга рекомендаций
    with get_cursor() as cur:
        cur.execute("""
            SELECT d.category_id, COUNT(*) AS sale_count
            FROM sale_items si
            JOIN devices d ON d.id  = si.device_id
            JOIN sales   s ON s.id  = si.sale_id
            WHERE s.sale_date >= CURRENT_TIMESTAMP - INTERVAL '90 days'
            GROUP BY d.category_id
        """)
        return {row["category_id"]: int(row["sale_count"]) for row in cur.fetchall()}


#тарифы

def get_active_tariffs(operator_id: Optional[int] = None):
    with get_cursor() as cur:
        sql = """
            SELECT t.*, o.name AS operator_name
            FROM tariffs t
            JOIN operators o ON o.id = t.operator_id
            WHERE t.status = 'активен'
        """
        params: list = []
        if operator_id is not None:
            sql += " AND t.operator_id = %s"
            params.append(operator_id)
        sql += " ORDER BY o.name, t.monthly_fee"
        cur.execute(sql, params if params else None)
        return cur.fetchall()


def get_tariff_by_id(tariff_id: int):
    with get_cursor() as cur:
        cur.execute("""
            SELECT t.*, o.name AS operator_name
            FROM tariffs t
            JOIN operators o ON o.id = t.operator_id
            WHERE t.id = %s
        """, (tariff_id,))
        return cur.fetchone()


def get_all_tariffs():
    #все тарифы включая архивные для справочника управляющего
    with get_cursor() as cur:
        cur.execute("""
            SELECT t.*, o.name AS operator_name
            FROM tariffs t
            JOIN operators o ON o.id = t.operator_id
            ORDER BY o.name, t.status, t.monthly_fee
        """)
        return cur.fetchall()


def archive_tariff(tariff_id: int):
    with get_cursor(commit=True) as cur:
        #дата окончания должна быть больше даты начала берём максимум из сегодня и start_date + 1
        cur.execute("""
            UPDATE tariffs
            SET status   = 'архив',
                end_date = GREATEST(CURRENT_DATE, start_date + 1)
            WHERE id = %s
            RETURNING *
        """, (tariff_id,))
        return cur.fetchone()


def create_tariff(operator_id: int, name: str, monthly_fee: float,
                  internet_gb: Optional[int], minutes: Optional[int],
                  sms: Optional[int], start_date: date):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO tariffs
                (operator_id, name, monthly_fee, internet_gb, minutes, sms,
                 start_date, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'активен')
            RETURNING *
        """, (operator_id, name, monthly_fee, internet_gb, minutes, sms, start_date))
        return cur.fetchone()


#операторы

def get_all_operators():
    with get_cursor() as cur:
        cur.execute("SELECT * FROM operators ORDER BY name")
        return cur.fetchall()


#продажи

def create_sale(client_id: int, employee_id: int, items: list[dict]):
    #создаёт продажу в одной транзакции вставляет позиции и списывает остатки
    #если товара не хватает бросает ValueError и откатывает всё
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            total = sum(i["quantity"] * i["price_at_sale"] for i in items)

            cur.execute("""
                INSERT INTO sales (client_id, employee_id, total_amount)
                VALUES (%s, %s, %s)
                RETURNING id
            """, (client_id, employee_id, total))
            sale_id = cur.fetchone()["id"]

            for item in items:
                cur.execute("""
                    INSERT INTO sale_items (sale_id, device_id, quantity, price_at_sale)
                    VALUES (%s, %s, %s, %s)
                """, (sale_id, item["device_id"], item["quantity"], item["price_at_sale"]))

                #атомарное списание update вернёт строку только если остатка хватает
                cur.execute("""
                    UPDATE devices
                    SET stock_quantity = stock_quantity - %s
                    WHERE id = %s AND stock_quantity >= %s
                    RETURNING id
                """, (item["quantity"], item["device_id"], item["quantity"]))

                if cur.fetchone() is None:
                    raise ValueError(
                        f"Недостаточно товара на складе для device_id={item['device_id']}"
                    )

        conn.commit()
        #пересчёт фактического спроса после коммита чтобы новые записи уже были видны
        try:
            device_ids = list({i["device_id"] for i in items})
            _refresh_actual_demand(device_ids)
        except Exception:
            pass
        return sale_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_sales_by_period(date_from: date, date_to: date):
    #все продажи за период включая отменённые для таблицы управляющего
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                s.*,
                c.last_name || ' ' || c.first_name AS client_name,
                e.last_name || ' ' || e.first_name AS employee_name
            FROM sales s
            JOIN clients   c ON c.id = s.client_id
            JOIN employees e ON e.id = s.employee_id
            WHERE s.sale_date::date BETWEEN %s AND %s
            ORDER BY s.sale_date DESC
        """, (date_from, date_to))
        return cur.fetchall()


def get_sales_by_employee(employee_id: int, date_from: date, date_to: date):
    #только активные продажи сотрудника отменённые не включаем
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                s.*,
                c.last_name || ' ' || c.first_name AS client_name,
                e.last_name || ' ' || e.first_name AS employee_name
            FROM sales s
            JOIN clients   c ON c.id = s.client_id
            JOIN employees e ON e.id = s.employee_id
            WHERE s.employee_id = %s
              AND s.sale_date::date BETWEEN %s AND %s
              AND s.status = 'активна'
            ORDER BY s.sale_date DESC
        """, (employee_id, date_from, date_to))
        return cur.fetchall()


def cancel_sale(sale_id: int) -> dict:
    #отменяет продажу возвращает товары на склад и меняет статус
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM sales WHERE id = %s FOR UPDATE", (sale_id,))
            sale = cur.fetchone()
            if sale is None:
                raise ValueError(f"Продажа #{sale_id} не найдена.")
            if sale["status"] == "отменена":
                raise ValueError(f"Продажа #{sale_id} уже отменена.")

            cur.execute("SELECT device_id, quantity FROM sale_items WHERE sale_id = %s", (sale_id,))
            items = cur.fetchall()

            for item in items:
                cur.execute(
                    "UPDATE devices SET stock_quantity = stock_quantity + %s WHERE id = %s",
                    (item["quantity"], item["device_id"]),
                )

            cur.execute(
                "UPDATE sales SET status = 'отменена' WHERE id = %s RETURNING *", (sale_id,),
            )
            result = dict(cur.fetchone())

        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_weekly_sales(device_id: int):
    #недельные продажи устройства нужно для обучения модели прогноза
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                DATE_TRUNC('week', s.sale_date)::date AS period_start,
                SUM(si.quantity)::int                  AS quantity
            FROM sale_items si
            JOIN sales s ON s.id = si.sale_id
            WHERE si.device_id = %s
            GROUP BY period_start
            ORDER BY period_start
        """, (device_id,))
        return cur.fetchall()


#подключения тарифов

def create_tariff_connection(client_id: int, employee_id: int, tariff_id: int,
                              phone_number: str, connection_type: str):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO tariff_connections
                (client_id, employee_id, tariff_id, phone_number, connection_type, status)
            VALUES (%s, %s, %s, %s, %s, 'активно')
            RETURNING *
        """, (client_id, employee_id, tariff_id, phone_number, connection_type))
        return cur.fetchone()


def get_connections_by_client(client_id: int):
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                tc.*,
                t.name              AS tariff_name,
                o.name              AS operator_name,
                e.last_name || ' ' || e.first_name AS employee_name
            FROM tariff_connections tc
            JOIN tariffs   t ON t.id = tc.tariff_id
            JOIN operators o ON o.id = t.operator_id
            JOIN employees e ON e.id = tc.employee_id
            WHERE tc.client_id = %s
            ORDER BY tc.connection_date DESC
        """, (client_id,))
        return cur.fetchall()


def cancel_tariff_connection(connection_id: int):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE tariff_connections SET status = 'отменено'
            WHERE id = %s AND status = 'активно'
            RETURNING *
        """, (connection_id,))
        return cur.fetchone()


#рекомендации

def create_recommendation(client_id: int, employee_id: int, rec_type: str,
                           result: str, tariff_id: Optional[int] = None,
                           device_id: Optional[int] = None):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO recommendations
                (client_id, employee_id, type, tariff_id, device_id, result)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (client_id, employee_id, rec_type, tariff_id, device_id, result))
        return cur.fetchone()


def get_recommendations_by_client(client_id: int):
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                r.id,
                r.type                   AS rec_type,
                r.result,
                r.recommendation_date    AS rec_date,
                COALESCE(t.name, d.name) AS item_name,
                e.last_name || ' ' || e.first_name AS employee_name
            FROM recommendations r
            LEFT JOIN tariffs   t ON t.id = r.tariff_id
            LEFT JOIN devices   d ON d.id = r.device_id
            LEFT JOIN employees e ON e.id = r.employee_id
            WHERE r.client_id = %s
            ORDER BY r.recommendation_date DESC
        """, (client_id,))
        return cur.fetchall()


def get_recommendations_stats():
    #конверсия рекомендаций по типу для дашборда
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                type,
                COUNT(*)                                                        AS total,
                COUNT(*) FILTER (WHERE result = 'принята')                     AS accepted,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE result = 'принята')
                    / NULLIF(COUNT(*), 0),
                    1
                )                                                               AS conversion_pct
            FROM recommendations
            GROUP BY type
            ORDER BY type
        """)
        return cur.fetchall()


#прогнозы спроса

def save_forecast(device_id: int, period_start: date, forecasted_demand: float):
    #создаёт или обновляет прогноз для устройства на период
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO demand_forecasts (device_id, period_start, forecasted_demand)
            VALUES (%s, %s, %s)
            ON CONFLICT (device_id, period_start)
            DO UPDATE SET
                forecasted_demand = EXCLUDED.forecasted_demand,
                calculated_at     = CURRENT_TIMESTAMP
            RETURNING *
        """, (device_id, period_start, forecasted_demand))
        return cur.fetchone()


def _refresh_actual_demand(device_ids: list[int]) -> None:
    #пересчитывает фактический спрос за текущую неделю только по активным продажам
    #вызывается автоматически после каждой продажи
    with get_cursor(commit=True) as cur:
        for device_id in device_ids:
            cur.execute("""
                UPDATE demand_forecasts df
                SET actual_demand = (
                    SELECT COALESCE(SUM(si.quantity), 0)
                    FROM sale_items si
                    JOIN sales s ON s.id = si.sale_id
                    WHERE si.device_id = df.device_id
                      AND DATE_TRUNC('week', s.sale_date)::date = df.period_start
                      AND s.status = 'активна'
                )
                WHERE df.device_id = %s
                  AND df.period_start = DATE_TRUNC('week', CURRENT_TIMESTAMP)::date
            """, (device_id,))


def update_actual_demand(device_id: int, period_start: date, actual_demand: float):
    #ручное обновление фактического спроса для произвольного периода
    with get_cursor(commit=True) as cur:
        cur.execute("""
            UPDATE demand_forecasts
            SET actual_demand = %s
            WHERE device_id = %s AND period_start = %s
            RETURNING *
        """, (actual_demand, device_id, period_start))
        return cur.fetchone()


def get_forecasts_by_device(device_id: int):
    with get_cursor() as cur:
        cur.execute("""
            SELECT df.*, d.name AS device_name
            FROM demand_forecasts df
            JOIN devices d ON d.id = df.device_id
            WHERE df.device_id = %s
            ORDER BY df.period_start DESC
        """, (device_id,))
        return cur.fetchall()


#дашборд

def get_dashboard_metrics() -> dict:
    #метрики текущего месяца одним запросом только активные продажи
    with get_cursor() as cur:
        cur.execute("""
            WITH
              monthly AS (
                SELECT
                  COALESCE(SUM(total_amount), 0)  AS revenue,
                  COUNT(*)                         AS sale_count
                FROM sales
                WHERE DATE_TRUNC('month', sale_date) = DATE_TRUNC('month', CURRENT_DATE)
                  AND status = 'активна'
              ),
              new_cli AS (
                SELECT COUNT(*) AS new_count
                FROM clients
                WHERE registration_date >= CURRENT_DATE - 30
              )
            SELECT
              m.revenue,
              m.sale_count,
              CASE WHEN m.sale_count > 0
                   THEN ROUND(m.revenue / m.sale_count, 2)
                   ELSE 0
              END  AS avg_check,
              nc.new_count
            FROM monthly m, new_cli nc
        """)
        return dict(cur.fetchone())


def get_revenue_by_day(date_from: date) -> list:
    #выручка по дням только активные продажи
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                sale_date::date          AS sale_date,
                SUM(total_amount)        AS revenue
            FROM sales
            WHERE sale_date::date >= %s
              AND status = 'активна'
            GROUP BY sale_date::date
            ORDER BY sale_date::date
        """, (date_from,))
        return cur.fetchall()


def get_employee_stats(date_from: date) -> list:
    #рейтинг сотрудников продажи и подключения тарифов за период
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                e.id,
                e.last_name || ' ' || e.first_name   AS employee_name,
                e.position,
                COUNT(DISTINCT s.id)                  AS sale_count,
                COALESCE(SUM(s.total_amount), 0)      AS revenue,
                CASE WHEN COUNT(DISTINCT s.id) > 0
                     THEN ROUND(SUM(s.total_amount) / COUNT(DISTINCT s.id), 2)
                     ELSE 0
                END                                   AS avg_check,
                COUNT(DISTINCT tc.id)                 AS connections_count
            FROM employees e
            LEFT JOIN sales s
                   ON s.employee_id = e.id
                  AND s.sale_date::date >= %s
                  AND s.status = 'активна'
            LEFT JOIN tariff_connections tc
                   ON tc.employee_id = e.id
                  AND tc.connection_date >= %s
            GROUP BY e.id, e.last_name, e.first_name, e.position
            ORDER BY revenue DESC
        """, (date_from, date_from))
        return cur.fetchall()


def get_stock_status() -> list:
    #состояние склада все устройства сортировка по остатку от меньшего к большему
    with get_cursor() as cur:
        cur.execute("""
            SELECT
                d.id,
                d.name,
                dc.name           AS category_name,
                d.manufacturer,
                d.stock_quantity,
                d.current_price
            FROM devices d
            JOIN device_categories dc ON dc.id = d.category_id
            ORDER BY d.stock_quantity ASC, dc.name, d.name
        """)
        return cur.fetchall()


def create_device(category_id: int, name: str, manufacturer: Optional[str],
                  model: Optional[str], current_price: float, stock_quantity: int,
                  ram_gb: Optional[int] = None, storage_gb: Optional[int] = None):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO devices
                (category_id, name, manufacturer, model, current_price, stock_quantity,
                 ram_gb, storage_gb)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
        """, (category_id, name, manufacturer, model, current_price, stock_quantity,
              ram_gb, storage_gb))
        return cur.fetchone()


def create_operator(name: str, description: Optional[str] = None):
    with get_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO operators (name, description)
            VALUES (%s, %s)
            RETURNING *
        """, (name, description))
        return cur.fetchone()
