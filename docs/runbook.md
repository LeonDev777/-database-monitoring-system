# Runbook — Problemas Comuns

Esse documento é um guia rápido pra quando algum alerta disparar.
Não tenta cobrir tudo — foca no que aparece com mais frequência.

---

## Alerta: `high_connections`

**Sintoma**: Número de conexões ativas está alto (perto ou acima do `max_connections` do PostgreSQL).

**Primeiro passo — ver o que está conectado:**

```sql
SELECT
    application_name,
    usename,
    state,
    COUNT(*) AS total
FROM pg_stat_activity
WHERE backend_type = 'client backend'
GROUP BY application_name, usename, state
ORDER BY total DESC;
```

**Se tiver muitas conexões `idle`:**
O pool de conexões da aplicação pode estar configurado com `maxconn` muito alto.
Verifique a configuração de pool e considere usar PgBouncer.

**Se tiver muitas conexões `idle in transaction`:**
Isso é mais preocupante — transações abertas que estão paradas.
Pode ser bug na aplicação (esqueceu de commitar/rollback).

```sql
-- ver as mais antigas idle in transaction
SELECT pid, usename, application_name, query_start,
       EXTRACT(EPOCH FROM (NOW() - query_start)) AS idle_seconds,
       LEFT(query, 100) AS last_query
FROM pg_stat_activity
WHERE state = 'idle in transaction'
ORDER BY idle_seconds DESC;

-- matar uma específica se necessário (cuidado!)
-- SELECT pg_terminate_backend(PID_AQUI);
```

**Verificar o max_connections configurado:**

```sql
SHOW max_connections;
```

---

## Alerta: `many_slow_queries` / `very_slow_query`

**Sintoma**: Queries rodando além do threshold configurado.

**Ver o que está rodando agora:**

```sql
SELECT
    pid,
    usename,
    EXTRACT(EPOCH FROM (NOW() - query_start))::INT AS running_secs,
    state,
    wait_event,
    LEFT(query, 200) AS query
FROM pg_stat_activity
WHERE state = 'active'
  AND query_start < NOW() - INTERVAL '2 seconds'
ORDER BY running_secs DESC;
```

**Se a query estiver esperando um lock:**
Isso significa que outra transação tem um lock que essa query precisa.

```sql
-- ver quem está bloqueando quem
SELECT
    blocking.pid                        AS blocking_pid,
    blocking_activity.usename           AS blocking_user,
    LEFT(blocking_activity.query, 100)  AS blocking_query,
    blocked.pid                         AS blocked_pid,
    blocked_activity.usename            AS blocked_user,
    LEFT(blocked_activity.query, 100)   AS blocked_query
FROM pg_locks blocking
JOIN pg_stat_activity blocking_activity ON blocking_activity.pid = blocking.pid
JOIN pg_locks blocked ON (
    blocked.locktype = blocking.locktype
    AND blocked.database IS NOT DISTINCT FROM blocking.database
    AND blocked.relation IS NOT DISTINCT FROM blocking.relation
    AND NOT blocked.granted
    AND blocked.pid != blocking.pid
)
JOIN pg_stat_activity blocked_activity ON blocked_activity.pid = blocked.pid
WHERE blocking.granted;
```

**Se for uma query sem lock mas genuinamente lenta:**
Rode o EXPLAIN ANALYZE:

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) SUA_QUERY_AQUI;
```

Coisas a verificar no plano:
- `Seq Scan` em tabelas grandes → pode precisar de índice
- `Hash Join` com muito `Batches` → aumentar `work_mem`
- Estimativas de linhas muito erradas → rodar `ANALYZE tabela`

---

## Alerta: `low_cache_hit`

**Sintoma**: Cache hit ratio abaixo de 95%.

**Diagnóstico:**

```sql
-- cache hit por banco
SELECT
    datname,
    blks_hit,
    blks_read,
    ROUND(blks_hit::NUMERIC / NULLIF(blks_hit + blks_read, 0), 4) AS cache_hit_ratio
FROM pg_stat_database
WHERE datname NOT IN ('template0', 'template1');

-- cache hit por tabela (tabelas com pior cache)
SELECT
    schemaname,
    tablename,
    heap_blks_read,
    heap_blks_hit,
    ROUND(heap_blks_hit::NUMERIC / NULLIF(heap_blks_hit + heap_blks_read, 0), 4) AS cache_hit
FROM pg_statio_user_tables
WHERE heap_blks_read > 100
ORDER BY cache_hit ASC
LIMIT 20;
```

**Causas comuns:**
1. `shared_buffers` muito pequeno (padrão é 128MB, geralmente insuficiente)
2. Conjunto de dados maior que a memória disponível
3. Queries fazendo sequential scan em tabelas grandes

**Verificar configuração de memória:**

```sql
SHOW shared_buffers;
SHOW effective_cache_size;
```

---

## Alerta: `deadlock_detected`

**Sintoma**: Deadlocks acontecendo no banco.

Deadlocks são sempre sintoma de problema na lógica da aplicação.
O PostgreSQL resolve automaticamente matando uma das transações, mas o erro chega pra aplicação.

**Ver os últimos deadlocks no log do PostgreSQL:**
Ative no postgresql.conf se não estiver:
```
log_lock_waits = on
deadlock_timeout = 1s
```

**Estratégia de resolução:**
1. Identifique quais tabelas estão envolvidas (aparece no log)
2. Verifique se as transações na aplicação estão acessando as tabelas sempre na mesma ordem
3. Reduza o tamanho das transações (commit mais cedo)

---

## Banco está lento em geral

**Verificar se o autovacuum está rodando:**

```sql
SELECT
    schemaname,
    tablename,
    n_dead_tup,
    n_live_tup,
    last_vacuum,
    last_autovacuum,
    last_analyze,
    last_autoanalyze
FROM pg_stat_user_tables
WHERE n_dead_tup > 10000
ORDER BY n_dead_tup DESC;
```

Se tiver tabelas com muitos dead tuples e o autovacuum não rodou recentemente:

```sql
-- força vacuum em uma tabela específica
VACUUM (ANALYZE, VERBOSE) schema.tabela;
```

**Verificar índices ineficientes ou não usados:**

```sql
SELECT
    schemaname,
    tablename,
    indexname,
    idx_scan,
    pg_size_pretty(pg_relation_size(indexrelid)) AS size
FROM pg_stat_user_indexes
WHERE idx_scan = 0
  AND schemaname NOT IN ('pg_catalog', 'information_schema')
ORDER BY pg_relation_size(indexrelid) DESC
LIMIT 20;
```

---

## Comandos úteis de manutenção

```sql
-- ver configurações atuais
SELECT name, setting, unit, context FROM pg_settings
WHERE name IN ('max_connections', 'shared_buffers', 'work_mem', 
               'maintenance_work_mem', 'effective_cache_size',
               'deadlock_timeout', 'log_min_duration_statement');

-- recarregar configuração sem restart (pra parâmetros que permitem)
SELECT pg_reload_conf();

-- tamanho total do banco
SELECT pg_size_pretty(pg_database_size(current_database()));

-- top 10 objetos maiores
SELECT
    relname,
    pg_size_pretty(pg_total_relation_size(oid)) AS total_size
FROM pg_class
WHERE relkind IN ('r', 'i')
ORDER BY pg_total_relation_size(oid) DESC
LIMIT 10;
```
