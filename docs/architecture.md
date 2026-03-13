# Arquitetura do Sistema

## Visão geral

O sistema é composto por um processo Python que roda continuamente e coleta métricas do PostgreSQL em intervalos configuráveis. Os dados são salvos no próprio banco, em um schema dedicado.

```
┌─────────────────────────────────────────────────────────────┐
│                      run_monitor.py                          │
│                    (APScheduler loop)                        │
└──────────────┬──────────────────────────────────────────────┘
               │
       ┌───────▼────────────────┐
       │    collector.py        │  ← lê de pg_stat_* views
       │  - active_connections  │
       │  - slow_queries        │
       │  - table_sizes         │
       │  - database_stats      │
       └───────┬────────────────┘
               │
       ┌───────▼────────────────┐     ┌──────────────────┐
       │    alerts.py           │────▶│  E-mail (SMTP)   │
       │  - check thresholds    │     └──────────────────┘
       │  - dispatch alerts     │
       └───────┬────────────────┘
               │
       ┌───────▼────────────────┐
       │    metrics.py          │  ← escreve no schema 'monitoring'
       │  - save snapshots      │
       │  - save slow queries   │
       │  - save table sizes    │
       │  - save alerts         │
       └────────────────────────┘
```

## Decisões de design

### Por que salvar no próprio banco?

A alternativa seria salvar em um banco separado ou usar um sistema externo (InfluxDB, Prometheus, etc). Para esse caso de uso, salvar no próprio banco foi suficiente e evita dependências extras. O schema `monitoring` é isolado e fácil de limpar se necessário.

O tradeoff é que se o banco estiver com problema sério, as inserções de monitoramento também vão falhar. Na prática, a maioria dos problemas que queremos detectar (queries lentas, muito lockdown) não impedem escritas simples.

### Por que não usar pg_stat_statements?

pg_stat_statements daria um histórico muito mais rico (top N queries por tempo total, etc). Não foi usado aqui porque exige `CREATE EXTENSION` e permissão de superusuário ou `pg_monitor`. O sistema foi desenhado pra funcionar com permissões mínimas.

Se você tiver acesso, o arquivo `slow_queries.sql` tem uma versão comentada usando pg_stat_statements.

### Intervalo de coleta

O padrão de 60 segundos é um bom equilíbrio entre granularidade e volume de dados. Para ambientes de alta atividade, considere:
- Aumentar o intervalo pra 5 minutos se o volume de dados ficar muito grande
- Diminuir pra 30 segundos se precisar de mais granularidade em picos

### Alertas e cooldown

O sistema tem um cooldown de 15 minutos por tipo de alerta pra evitar spam. Isso é controlado em memória (sem persistência). Quando a aplicação reinicia, o cooldown reseta. Isso é intencional: na dúvida, prefiro mandar um alerta a mais.

## Schema do banco

```sql
monitoring.connections_log      -- snapshots de conexões ativas
monitoring.slow_queries_log     -- queries que ultrapassaram o threshold
monitoring.table_sizes_log      -- tamanho das tabelas ao longo do tempo
monitoring.database_stats_log   -- métricas de pg_stat_database
monitoring.alerts_log           -- histórico de alertas disparados
```

## Agendamento

| Job | Intervalo | Descrição |
|-----|-----------|-----------|
| main_collection | 60s (configurável) | Conexões, slow queries, stats |
| table_sizes | 600s (configurável) | Tamanho das tabelas |
| cleanup | Diário 00:00 UTC | Remove logs antigos |

## Limitações conhecidas

1. **Sem histórico por query individual**: O sistema captura snapshots, não rastreia o lifecycle completo de cada query. Se uma query lenta terminar antes da próxima coleta, não será capturada.

2. **Estimativa de linhas**: O campo `row_estimate` vem do planner do PostgreSQL, que pode estar desatualizado se o `ANALYZE` não rodou recentemente.

3. **Single-process**: O scheduler é single-threaded. Se uma coleta demorar mais que o intervalo, ela vai esperar a anterior terminar (por causa do `max_instances=1`).

4. **Sem suporte a múltiplos bancos**: O sistema monitora um banco por vez. Para múltiplos, rodaria múltiplas instâncias com `.env` diferentes.
