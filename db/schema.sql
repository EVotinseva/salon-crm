-- ============================================================
-- Salon CRM — DDL
-- ============================================================

CREATE TABLE IF NOT EXISTS operators (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS device_categories (
    id   SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS clients (
    id                SERIAL PRIMARY KEY,
    last_name         VARCHAR(100) NOT NULL,
    first_name        VARCHAR(100) NOT NULL,
    middle_name       VARCHAR(100),
    phone             VARCHAR(20)  NOT NULL UNIQUE,
    birth_date        DATE,
    registration_date DATE         NOT NULL DEFAULT CURRENT_DATE
);

CREATE TABLE IF NOT EXISTS employees (
    id            SERIAL PRIMARY KEY,
    last_name     VARCHAR(100) NOT NULL,
    first_name    VARCHAR(100) NOT NULL,
    middle_name   VARCHAR(100),
    position      VARCHAR(100) NOT NULL,
    hire_date     DATE         NOT NULL,
    login         VARCHAR(50)  NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS tariffs (
    id          SERIAL PRIMARY KEY,
    operator_id INTEGER        NOT NULL REFERENCES operators(id) ON DELETE RESTRICT,
    name        VARCHAR(150)   NOT NULL,
    monthly_fee NUMERIC(10,2)  NOT NULL CHECK (monthly_fee >= 0),
    internet_gb INTEGER        CHECK (internet_gb >= 0),
    minutes     INTEGER        CHECK (minutes >= 0),
    sms         INTEGER        CHECK (sms >= 0),
    start_date  DATE           NOT NULL,
    end_date    DATE,
    status      VARCHAR(10)    NOT NULL CHECK (status IN ('активен', 'архив')),
    CONSTRAINT tariff_dates_check CHECK (end_date IS NULL OR end_date > start_date)
);

CREATE TABLE IF NOT EXISTS devices (
    id             SERIAL PRIMARY KEY,
    category_id    INTEGER       NOT NULL REFERENCES device_categories(id) ON DELETE RESTRICT,
    name           VARCHAR(200)  NOT NULL,
    manufacturer   VARCHAR(100),
    model          VARCHAR(100),
    current_price  NUMERIC(10,2) NOT NULL CHECK (current_price >= 0),
    stock_quantity INTEGER       NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0)
);

CREATE TABLE IF NOT EXISTS sales (
    id           SERIAL PRIMARY KEY,
    client_id    INTEGER        NOT NULL REFERENCES clients(id)   ON DELETE RESTRICT,
    employee_id  INTEGER        NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    sale_date    TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    total_amount NUMERIC(10,2)  NOT NULL CHECK (total_amount >= 0),
    status       VARCHAR(10)    NOT NULL DEFAULT 'активна' CHECK (status IN ('активна', 'отменена'))
);

CREATE TABLE IF NOT EXISTS sale_items (
    id            SERIAL PRIMARY KEY,
    sale_id       INTEGER       NOT NULL REFERENCES sales(id)   ON DELETE CASCADE,
    device_id     INTEGER       NOT NULL REFERENCES devices(id) ON DELETE RESTRICT,
    quantity      INTEGER       NOT NULL CHECK (quantity > 0),
    price_at_sale NUMERIC(10,2) NOT NULL CHECK (price_at_sale >= 0)
);

CREATE TABLE IF NOT EXISTS tariff_connections (
    id               SERIAL PRIMARY KEY,
    client_id        INTEGER     NOT NULL REFERENCES clients(id)   ON DELETE RESTRICT,
    employee_id      INTEGER     NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    tariff_id        INTEGER     NOT NULL REFERENCES tariffs(id)   ON DELETE RESTRICT,
    connection_date  DATE        NOT NULL DEFAULT CURRENT_DATE,
    connection_type  VARCHAR(10) NOT NULL CHECK (connection_type IN ('новое', 'смена', 'MNP')),
    phone_number     VARCHAR(20),
    status           VARCHAR(15) NOT NULL CHECK (status IN ('активно', 'завершено', 'отменено'))
);

CREATE TABLE IF NOT EXISTS recommendations (
    id                  SERIAL PRIMARY KEY,
    client_id           INTEGER     NOT NULL REFERENCES clients(id)   ON DELETE RESTRICT,
    employee_id         INTEGER     NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    recommendation_date DATE        NOT NULL DEFAULT CURRENT_DATE,
    type                VARCHAR(10) NOT NULL CHECK (type IN ('тариф', 'устройство')),
    tariff_id           INTEGER     REFERENCES tariffs(id) ON DELETE RESTRICT,
    device_id           INTEGER     REFERENCES devices(id) ON DELETE RESTRICT,
    result              VARCHAR(15) CHECK (result IN ('принята', 'отклонена')),
    -- ровно один из tariff_id / device_id должен быть заполнен
    CONSTRAINT recommendations_single_subject CHECK (
        (tariff_id IS NOT NULL AND device_id IS NULL) OR
        (tariff_id IS NULL     AND device_id IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS demand_forecasts (
    id                SERIAL PRIMARY KEY,
    device_id         INTEGER       NOT NULL REFERENCES devices(id) ON DELETE RESTRICT,
    period_start      DATE          NOT NULL,
    forecasted_demand NUMERIC(10,2),
    actual_demand     NUMERIC(10,2),
    calculated_at     TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (device_id, period_start)
);

-- ============================================================
-- Indexes
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_clients_phone           ON clients(phone);
CREATE INDEX IF NOT EXISTS idx_sales_client_id         ON sales(client_id);
CREATE INDEX IF NOT EXISTS idx_sales_sale_date         ON sales(sale_date);
CREATE INDEX IF NOT EXISTS idx_demand_forecasts_device ON demand_forecasts(device_id);
CREATE INDEX IF NOT EXISTS idx_tariffs_status          ON tariffs(status);
