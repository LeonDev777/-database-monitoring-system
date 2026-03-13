-- Script de inicialização do banco de desenvolvimento
-- Executado automaticamente pelo Docker na primeira vez que o container sobe
--
-- Cria algumas tabelas de exemplo pra ter dados pra monitorar

CREATE USER monitor_user WITH PASSWORD 'monitor123' NOCREATEDB NOCREATEROLE;
GRANT pg_monitor TO monitor_user;

-- schema da aplicação de exemplo (simula um sistema de pedidos)
CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE app.customers (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(200) NOT NULL,
    email       VARCHAR(200) UNIQUE NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE app.products (
    id          SERIAL PRIMARY KEY,
    sku         VARCHAR(50) UNIQUE NOT NULL,
    name        VARCHAR(300) NOT NULL,
    price       NUMERIC(10, 2) NOT NULL,
    stock       INT DEFAULT 0,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE app.orders (
    id          SERIAL PRIMARY KEY,
    customer_id INT REFERENCES app.customers(id),
    status      VARCHAR(50) DEFAULT 'pending',
    total       NUMERIC(12, 2),
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE app.order_items (
    id          SERIAL PRIMARY KEY,
    order_id    INT REFERENCES app.orders(id),
    product_id  INT REFERENCES app.products(id),
    quantity    INT NOT NULL,
    unit_price  NUMERIC(10, 2) NOT NULL
);

CREATE TABLE app.audit_log (
    id          BIGSERIAL PRIMARY KEY,
    table_name  VARCHAR(100),
    action      VARCHAR(10),
    row_id      INT,
    changed_at  TIMESTAMPTZ DEFAULT NOW(),
    changed_by  VARCHAR(100)
);

-- popula com alguns dados fictícios pra ter tamanho nas tabelas
INSERT INTO app.customers (name, email)
SELECT
    'Cliente ' || i,
    'cliente' || i || '@exemplo.com'
FROM generate_series(1, 500) AS i;

INSERT INTO app.products (sku, name, price, stock)
SELECT
    'SKU-' || LPAD(i::TEXT, 5, '0'),
    'Produto ' || i,
    (random() * 500 + 10)::NUMERIC(10, 2),
    (random() * 1000)::INT
FROM generate_series(1, 200) AS i;

-- cria o schema de monitoramento e dá permissões
CREATE SCHEMA IF NOT EXISTS monitoring;
GRANT USAGE ON SCHEMA monitoring TO monitor_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA monitoring
    GRANT SELECT, INSERT, UPDATE ON TABLES TO monitor_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA monitoring
    GRANT USAGE, SELECT ON SEQUENCES TO monitor_user;

-- aviso pra lembrar de rodar o setup das tabelas de monitoramento
DO $$
BEGIN
    RAISE NOTICE '';
    RAISE NOTICE '===========================================';
    RAISE NOTICE 'Banco de dev inicializado.';
    RAISE NOTICE 'Próximo passo: rode make setup pra criar';
    RAISE NOTICE 'as tabelas do schema monitoring.';
    RAISE NOTICE '===========================================';
END $$;
