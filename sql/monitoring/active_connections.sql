-- Conexões ativas no momento
--
-- Essa query puxa tudo de pg_stat_activity com um pouco mais de
-- contexto do que o básico. Útil pra ver quem está conectado e o que está fazendo.
--
-- Nota: o filtro pid != pg_backend_pid() exclui a própria conexão do monitoramento

SELECT
    pid,
    datname                                             AS database_name,
    usename                                             AS username,
    application_name,
    client_addr::TEXT                                   AS client_address,
    backend_start                                       AS connected_since,
    state,
    wait_event_type,
    wait_event,
    query_start,

    -- calcula há quanto tempo a query está rodando
    EXTRACT(EPOCH FROM (NOW() - query_start))::NUMERIC(10, 2) AS running_seconds,

    -- trunca a query em 200 chars pra não poluir o output
    LEFT(query, 200)                                    AS query_preview

FROM pg_stat_activity
WHERE
    -- ignora o processo de fundo do próprio postgres
    backend_type = 'client backend'
    AND pid != pg_backend_pid()
ORDER BY
    running_seconds DESC NULLS LAST,
    query_start;


-- ============================================================
-- Resumo por estado (útil pra gravar no log)
-- ============================================================

-- SELECT
--     state,
--     COUNT(*)                                            AS total,
--     COUNT(*) FILTER (WHERE wait_event IS NOT NULL)      AS waiting_for_something
-- FROM pg_stat_activity
-- WHERE backend_type = 'client backend'
--   AND pid != pg_backend_pid()
-- GROUP BY state
-- ORDER BY total DESC;
