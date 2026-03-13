-- Tamanho de todas as tabelas do banco
--
-- Inclui tamanho total, separado em dados e índices, mais estimativa de linhas.
-- Ordenado pelo maior primeiro pra facilitar a identificação do que está crescendo.
--
-- pg_total_relation_size inclui tabelas filho (partições) e toasted columns

SELECT
    n.nspname                                           AS schema_name,
    c.relname                                           AS table_name,

    -- tamanhos em MB com 2 casas decimais
    pg_total_relation_size(c.oid) / 1048576.0           AS total_size_mb,
    pg_table_size(c.oid) / 1048576.0                    AS table_size_mb,
    pg_indexes_size(c.oid) / 1048576.0                  AS indexes_size_mb,

    -- estimativa de linhas do planner (não é exato, varia com ANALYZE)
    c.reltuples::BIGINT                                 AS row_estimate,

    -- razão índice/dado (acima de 0.5 pode indicar over-indexing)
    CASE
        WHEN pg_table_size(c.oid) > 0
        THEN ROUND(pg_indexes_size(c.oid)::NUMERIC / pg_table_size(c.oid), 2)
        ELSE 0
    END                                                 AS index_to_data_ratio

FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE
    c.relkind = 'r'  -- só tabelas (não views, não índices)
    AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
    AND n.nspname NOT LIKE 'pg_temp%'
    AND pg_total_relation_size(c.oid) > 0
ORDER BY
    pg_total_relation_size(c.oid) DESC;


-- ============================================================
-- Estimativa de bloat (espaço desperdiçado por dead tuples)
-- Aproximado! Pra uma análise precisa usa pgstattuple
-- ============================================================

-- SELECT
--     schemaname,
--     tablename,
--     n_dead_tup,
--     n_live_tup,
--     CASE
--         WHEN (n_live_tup + n_dead_tup) > 0
--         THEN ROUND(n_dead_tup::NUMERIC / (n_live_tup + n_dead_tup) * 100, 1)
--         ELSE 0
--     END                             AS dead_tuple_ratio_pct,
--     last_vacuum,
--     last_autovacuum,
--     last_analyze
-- FROM pg_stat_user_tables
-- WHERE n_dead_tup > 1000  -- filtra tabelas sem dead tuples
-- ORDER BY dead_tuple_ratio_pct DESC;
