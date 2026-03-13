-- Setup do schema de monitoramento
-- Roda isso uma vez antes de começar a usar o sistema
--
-- Cria um schema separado pra não misturar com as tabelas da aplicação.
-- Se já existir, vai dar erro nos CREATE TABLE (proposital, pra não sobrescrever dados).

CREATE SCHEMA IF NOT EXISTS monitoring;

-- Comentário no schema pra saber o que é
COMMENT ON SCHEMA monitoring IS 'Schema do sistema de monitoramento de performance';


-- ============================================================
-- Histórico de conexões ativas
-- ============================================================
CREATE TABLE monitoring.connections_log (
    id              BIGSERIAL PRIMARY KEY,
    captured_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    total_active    INT NOT NULL,
    total_idle      INT NOT NULL,
    total_waiting   INT NOT NULL,  -- queries aguardando lock

    -- distribuição por banco (guarda como texto JSON simples)
    by_database     TEXT,

    -- se passou do threshold de alerta
    alert_triggered BOOLEAN DEFAULT FALSE
);

COMMENT ON TABLE monitoring.connections_log IS 'Snapshot de conexões ativas coletado periodicamente';


-- ============================================================
-- Log de queries lentas
-- ============================================================
CREATE TABLE monitoring.slow_queries_log (
    id                  BIGSERIAL PRIMARY KEY,
    captured_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    pid                 INT,           -- process id no postgres
    database_name       TEXT,
    username            TEXT,
    application_name    TEXT,
    client_addr         TEXT,

    query_start         TIMESTAMPTZ,
    duration_seconds    NUMERIC(10, 3) NOT NULL,
    state               TEXT,          -- active, idle in transaction, etc
    wait_event          TEXT,          -- se está esperando algum lock/IO

    -- a query em si. truncamos em 4096 chars pra não explodir o banco
    query_text          TEXT
);

COMMENT ON TABLE monitoring.slow_queries_log IS 'Queries que ultrapassaram o threshold de tempo configurado';

-- índice pra facilitar busca por data e duração (as queries mais comuns de análise)
CREATE INDEX idx_slow_queries_captured_at ON monitoring.slow_queries_log (captured_at DESC);
CREATE INDEX idx_slow_queries_duration ON monitoring.slow_queries_log (duration_seconds DESC);


-- ============================================================
-- Tamanho das tabelas ao longo do tempo
-- ============================================================
CREATE TABLE monitoring.table_sizes_log (
    id              BIGSERIAL PRIMARY KEY,
    captured_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    schema_name     TEXT NOT NULL,
    table_name      TEXT NOT NULL,
    total_size_mb   NUMERIC(12, 2) NOT NULL,
    table_size_mb   NUMERIC(12, 2) NOT NULL,   -- só dados, sem índices
    indexes_size_mb NUMERIC(12, 2) NOT NULL,    -- tamanho dos índices
    row_estimate    BIGINT,                      -- estimativa do planner (não exato)
    bloat_estimate  NUMERIC(5, 2)               -- % de bloat se conseguir calcular
);

COMMENT ON TABLE monitoring.table_sizes_log IS 'Histórico de tamanho das tabelas para análise de crescimento';

CREATE INDEX idx_table_sizes_table ON monitoring.table_sizes_log (schema_name, table_name, captured_at DESC);


-- ============================================================
-- Métricas gerais de performance do banco
-- ============================================================
CREATE TABLE monitoring.database_stats_log (
    id                      BIGSERIAL PRIMARY KEY,
    captured_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    database_name           TEXT NOT NULL,

    -- cache
    cache_hit_ratio         NUMERIC(5, 4),   -- entre 0 e 1
    blocks_read             BIGINT,
    blocks_hit              BIGINT,

    -- transações
    xact_commit             BIGINT,
    xact_rollback           BIGINT,
    rollback_ratio          NUMERIC(5, 4),

    -- I/O
    tup_returned            BIGINT,
    tup_fetched             BIGINT,
    tup_inserted            BIGINT,
    tup_updated             BIGINT,
    tup_deleted             BIGINT,

    -- temp files (ruim quando aparece muito)
    temp_files              BIGINT,
    temp_bytes_mb           NUMERIC(12, 2),

    -- deadlocks (sempre 0 é o ideal)
    deadlocks               BIGINT
);

COMMENT ON TABLE monitoring.database_stats_log IS 'Métricas de pg_stat_database coletadas periodicamente';


-- ============================================================
-- Log de alertas disparados
-- ============================================================
CREATE TABLE monitoring.alerts_log (
    id              BIGSERIAL PRIMARY KEY,
    triggered_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    alert_type      TEXT NOT NULL,   -- 'slow_query', 'high_connections', 'low_cache_hit', etc
    severity        TEXT NOT NULL,   -- 'warning', 'critical'
    message         TEXT NOT NULL,
    details         TEXT,            -- JSON ou texto livre com contexto adicional
    notified        BOOLEAN DEFAULT FALSE,  -- se conseguiu mandar o e-mail
    resolved_at     TIMESTAMPTZ      -- quando o problema foi resolvido (null = ainda aberto)
);

COMMENT ON TABLE monitoring.alerts_log IS 'Histórico de alertas gerados pelo sistema de monitoramento';

CREATE INDEX idx_alerts_triggered_at ON monitoring.alerts_log (triggered_at DESC);
CREATE INDEX idx_alerts_type ON monitoring.alerts_log (alert_type, severity);


-- ============================================================
-- Cleanup automático de logs antigos (chama via pg_cron ou manualmente)
-- ============================================================
CREATE OR REPLACE FUNCTION monitoring.cleanup_old_logs(retention_days INT DEFAULT 30)
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    cutoff TIMESTAMPTZ := NOW() - (retention_days || ' days')::INTERVAL;
    deleted INT;
BEGIN
    DELETE FROM monitoring.connections_log WHERE captured_at < cutoff;
    GET DIAGNOSTICS deleted = ROW_COUNT;
    RAISE NOTICE 'connections_log: % registros removidos', deleted;

    DELETE FROM monitoring.slow_queries_log WHERE captured_at < cutoff;
    GET DIAGNOSTICS deleted = ROW_COUNT;
    RAISE NOTICE 'slow_queries_log: % registros removidos', deleted;

    DELETE FROM monitoring.table_sizes_log WHERE captured_at < cutoff;
    GET DIAGNOSTICS deleted = ROW_COUNT;
    RAISE NOTICE 'table_sizes_log: % registros removidos', deleted;

    DELETE FROM monitoring.database_stats_log WHERE captured_at < cutoff;
    GET DIAGNOSTICS deleted = ROW_COUNT;
    RAISE NOTICE 'database_stats_log: % registros removidos', deleted;

    -- alertas resolvidos só ficam 90 dias mesmo com retenção menor
    DELETE FROM monitoring.alerts_log
    WHERE resolved_at IS NOT NULL AND triggered_at < cutoff;
    GET DIAGNOSTICS deleted = ROW_COUNT;
    RAISE NOTICE 'alerts_log (resolvidos): % registros removidos', deleted;
END;
$$;

COMMENT ON FUNCTION monitoring.cleanup_old_logs IS 
    'Remove registros antigos de todas as tabelas de monitoramento. '
    'Parâmetro: número de dias de retenção (padrão 30).';
