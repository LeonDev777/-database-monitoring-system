-- Queries lentas em execução agora
--
-- Captura queries que estão rodando há mais tempo que o threshold.
-- O threshold é passado como parâmetro pelo Python: %(threshold)s
--
-- pg_stat_statements daria histórico, mas exige extensão instalada.
-- Aqui pegamos só o que está acontecendo *agora* (snapshot).

SELECT
    pid,
    datname                                                         AS database_name,
    usename                                                         AS username,
    application_name,
    client_addr::TEXT                                               AS client_address,
    state,
    wait_event_type,
    wait_event,
    query_start,

    EXTRACT(EPOCH FROM (NOW() - query_start))::NUMERIC(10, 3)      AS duration_seconds,

    -- query completa aqui, o truncamento é feito no Python
    query                                                           AS query_text

FROM pg_stat_activity
WHERE
    backend_type = 'client backend'
    AND pid != pg_backend_pid()
    AND state IN ('active', 'idle in transaction')
    AND query_start IS NOT NULL

    -- filtra pelo threshold configurado
    AND EXTRACT(EPOCH FROM (NOW() - query_start)) > %(threshold)s

ORDER BY duration_seconds DESC;


-- ============================================================
-- Versão alternativa usando pg_stat_statements (se a extensão estiver instalada)
-- Essa dá histórico real, não só snapshot
-- ============================================================

-- SELECT
--     calls,
--     total_exec_time / 1000                   AS total_time_seconds,
--     mean_exec_time / 1000                    AS avg_time_seconds,
--     max_exec_time / 1000                     AS max_time_seconds,
--     rows,
--     shared_blks_hit,
--     shared_blks_read,
--     -- cache hit ratio por query
--     CASE
--         WHEN (shared_blks_hit + shared_blks_read) > 0
--         THEN shared_blks_hit::float / (shared_blks_hit + shared_blks_read)
--         ELSE NULL
--     END                                      AS cache_hit_ratio,
--     LEFT(query, 300)                         AS query_preview
-- FROM pg_stat_statements
-- WHERE mean_exec_time > %(threshold)s * 1000  -- converte pra milissegundos
-- ORDER BY mean_exec_time DESC
-- LIMIT 50;
