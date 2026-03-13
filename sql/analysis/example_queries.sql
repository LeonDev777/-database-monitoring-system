-- Queries prontas pra análise do histórico de monitoramento
--
-- Esse arquivo é referência. Copie a que precisar e ajuste o período.
-- Todas assumem que você rodou o create_tables.sql e tem dados coletados.


-- ============================================================
-- 1. Queries lentas mais frequentes (últimas 24h)
-- ============================================================
SELECT
    -- pega só a "assinatura" da query (remove números literais)
    -- na prática você vai querer agrupar manualmente por padrão
    LEFT(query_text, 100)                       AS query_pattern,
    COUNT(*)                                    AS occurrences,
    ROUND(AVG(duration_seconds), 2)             AS avg_duration_sec,
    ROUND(MAX(duration_seconds), 2)             AS max_duration_sec,
    ROUND(MIN(duration_seconds), 2)             AS min_duration_sec,
    COUNT(DISTINCT username)                    AS distinct_users,
    MIN(captured_at)                            AS first_seen,
    MAX(captured_at)                            AS last_seen
FROM monitoring.slow_queries_log
WHERE captured_at > NOW() - INTERVAL '24 hours'
GROUP BY LEFT(query_text, 100)
ORDER BY occurrences DESC, avg_duration_sec DESC
LIMIT 20;


-- ============================================================
-- 2. Evolução das conexões ativas ao longo do dia
-- ============================================================
SELECT
    date_trunc('hour', captured_at)             AS hour,
    ROUND(AVG(total_active), 0)::INT            AS avg_active,
    MAX(total_active)                           AS peak_active,
    MAX(total_waiting)                          AS peak_waiting,
    BOOL_OR(alert_triggered)                    AS had_alert
FROM monitoring.connections_log
WHERE captured_at > NOW() - INTERVAL '7 days'
GROUP BY date_trunc('hour', captured_at)
ORDER BY hour;


-- ============================================================
-- 3. Crescimento de tabelas na última semana
-- ============================================================
WITH latest AS (
    SELECT DISTINCT ON (schema_name, table_name)
        schema_name, table_name, total_size_mb, row_estimate, captured_at
    FROM monitoring.table_sizes_log
    ORDER BY schema_name, table_name, captured_at DESC
),
oldest AS (
    SELECT DISTINCT ON (schema_name, table_name)
        schema_name, table_name, total_size_mb, row_estimate, captured_at
    FROM monitoring.table_sizes_log
    WHERE captured_at < NOW() - INTERVAL '7 days'
    ORDER BY schema_name, table_name, captured_at ASC
)
SELECT
    l.schema_name,
    l.table_name,
    ROUND(l.total_size_mb, 2)                   AS current_size_mb,
    ROUND(o.total_size_mb, 2)                   AS week_ago_size_mb,
    ROUND(l.total_size_mb - o.total_size_mb, 2) AS growth_mb,
    CASE
        WHEN o.total_size_mb > 0
        THEN ROUND((l.total_size_mb - o.total_size_mb) / o.total_size_mb * 100, 1)
        ELSE NULL
    END                                         AS growth_pct,
    l.row_estimate - COALESCE(o.row_estimate, 0) AS new_rows_estimate
FROM latest l
LEFT JOIN oldest o USING (schema_name, table_name)
WHERE l.total_size_mb > 0.5  -- ignora tabelas minúsculas
ORDER BY growth_mb DESC NULLS LAST
LIMIT 30;


-- ============================================================
-- 4. Cache hit ratio ao longo do tempo
-- ============================================================
SELECT
    date_trunc('hour', captured_at)             AS hour,
    database_name,
    ROUND(AVG(cache_hit_ratio), 4)              AS avg_cache_hit,
    MIN(cache_hit_ratio)                        AS min_cache_hit,
    SUM(deadlocks)                              AS total_deadlocks,
    SUM(temp_files)                             AS temp_files_created
FROM monitoring.database_stats_log
WHERE captured_at > NOW() - INTERVAL '24 hours'
GROUP BY date_trunc('hour', captured_at), database_name
ORDER BY hour, database_name;


-- ============================================================
-- 5. Alertas das últimas 24h agrupados por tipo
-- ============================================================
SELECT
    alert_type,
    severity,
    COUNT(*)                                    AS total,
    COUNT(*) FILTER (WHERE resolved_at IS NOT NULL) AS resolved,
    COUNT(*) FILTER (WHERE resolved_at IS NULL)     AS still_open,
    MIN(triggered_at)                           AS first_occurrence,
    MAX(triggered_at)                           AS last_occurrence
FROM monitoring.alerts_log
WHERE triggered_at > NOW() - INTERVAL '24 hours'
GROUP BY alert_type, severity
ORDER BY total DESC;


-- ============================================================
-- 6. Top usuários por queries lentas
-- ============================================================
SELECT
    username,
    COUNT(*)                                    AS slow_query_count,
    ROUND(AVG(duration_seconds), 2)             AS avg_duration_sec,
    ROUND(SUM(duration_seconds), 2)             AS total_time_wasted_sec,
    COUNT(DISTINCT database_name)               AS databases_accessed
FROM monitoring.slow_queries_log
WHERE captured_at > NOW() - INTERVAL '7 days'
GROUP BY username
ORDER BY slow_query_count DESC;


-- ============================================================
-- 7. Horários de pico (quando o banco fica mais carregado)
-- ============================================================
SELECT
    EXTRACT(DOW FROM captured_at)::INT          AS day_of_week,  -- 0=Dom, 6=Sab
    EXTRACT(HOUR FROM captured_at)::INT         AS hour_of_day,
    COUNT(*)                                    AS samples,
    ROUND(AVG(total_active), 1)                 AS avg_connections,
    MAX(total_active)                           AS max_connections
FROM monitoring.connections_log
WHERE captured_at > NOW() - INTERVAL '30 days'
GROUP BY day_of_week, hour_of_day
ORDER BY avg_connections DESC
LIMIT 20;


-- ============================================================
-- 8. Queries lentas que tocam em tabelas específicas
-- (útil depois de identificar uma tabela com problema)
-- ============================================================
-- Substitua 'nome_da_tabela' pela tabela de interesse
--
-- SELECT *
-- FROM monitoring.slow_queries_log
-- WHERE
--     query_text ILIKE '%nome_da_tabela%'
--     AND captured_at > NOW() - INTERVAL '7 days'
-- ORDER BY duration_seconds DESC
-- LIMIT 50;
