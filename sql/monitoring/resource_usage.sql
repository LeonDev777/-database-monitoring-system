-- Métricas de uso de recursos do banco
--
-- Puxa de pg_stat_database que tem contadores cumulativos desde o último reset.
-- O Python calcula a diferença entre coletas pra ter a taxa (delta).

SELECT
    datname                                             AS database_name,
    numbackends                                         AS active_connections,

    -- cache hit ratio (quanto está sendo servido do cache vs disco)
    -- ideal é > 0.95. Abaixo disso pode ser falta de shared_buffers ou queries ruins
    CASE
        WHEN (blks_hit + blks_read) > 0
        THEN ROUND(blks_hit::NUMERIC / (blks_hit + blks_read), 4)
        ELSE 1.0
    END                                                 AS cache_hit_ratio,

    blks_read,
    blks_hit,

    -- transações
    xact_commit,
    xact_rollback,
    CASE
        WHEN (xact_commit + xact_rollback) > 0
        THEN ROUND(xact_rollback::NUMERIC / (xact_commit + xact_rollback), 4)
        ELSE 0
    END                                                 AS rollback_ratio,

    -- volume de tuplas
    tup_returned,
    tup_fetched,
    tup_inserted,
    tup_updated,
    tup_deleted,

    -- arquivos temporários (indica falta de work_mem ou queries pesadas)
    temp_files,
    temp_bytes / 1048576.0                              AS temp_mb,

    -- deadlocks são raros e sempre preocupantes
    deadlocks,

    -- quando os stats foram resetados pela última vez
    stats_reset

FROM pg_stat_database
WHERE
    datname NOT IN ('template0', 'template1')
    AND datname IS NOT NULL
ORDER BY
    active_connections DESC,
    datname;


-- ============================================================
-- Locks e bloqueios ativos
-- ============================================================

-- SELECT
--     pl.pid,
--     pl.locktype,
--     pl.relation::regclass                AS locked_table,
--     pl.mode,
--     pl.granted,
--     psa.query_start,
--     EXTRACT(EPOCH FROM (NOW() - psa.query_start))::INT  AS blocked_seconds,
--     LEFT(psa.query, 150)                 AS query_preview
-- FROM pg_locks pl
-- JOIN pg_stat_activity psa ON psa.pid = pl.pid
-- WHERE NOT pl.granted  -- só os que estão esperando
-- ORDER BY blocked_seconds DESC;


-- ============================================================
-- Índices não utilizados (candidatos a remoção)
-- Útil rodar de tempos em tempos, não no loop principal
-- ============================================================

-- SELECT
--     schemaname,
--     tablename,
--     indexname,
--     pg_size_pretty(pg_relation_size(indexrelid)) AS index_size,
--     idx_scan                                     AS times_used
-- FROM pg_stat_user_indexes
-- WHERE idx_scan = 0
--   AND schemaname NOT IN ('pg_catalog', 'information_schema')
-- ORDER BY pg_relation_size(indexrelid) DESC;
