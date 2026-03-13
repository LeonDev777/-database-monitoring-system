"""
Geração de relatórios de performance.

Puxa dos logs de monitoramento e formata pra visualização no terminal.
Nada fancy, mas suficiente pra ter uma visão rápida do estado do banco.
"""

import logging
from datetime import datetime, timedelta

from tabulate import tabulate

from src.db import DatabaseContext

logger = logging.getLogger(__name__)


def print_connections_summary(last_minutes: int = 60):
    """Imprime resumo de conexões da última hora."""
    sql = """
        SELECT
            date_trunc('minute', captured_at)   AS minute,
            total_active,
            total_idle,
            total_waiting,
            alert_triggered
        FROM monitoring.connections_log
        WHERE captured_at > NOW() - (%(minutes)s || ' minutes')::INTERVAL
        ORDER BY captured_at DESC
        LIMIT 30
    """

    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql, {"minutes": last_minutes})
            rows = cursor.fetchall()

        if not rows:
            print("Nenhum dado de conexões nos últimos", last_minutes, "minutos")
            return

        table_data = []
        for r in rows:
            alert = "⚠️" if r["alert_triggered"] else ""
            table_data.append([
                r["minute"].strftime("%H:%M"),
                r["total_active"],
                r["total_idle"],
                r["total_waiting"],
                alert,
            ])

        print(f"\n{'='*50}")
        print(f"Conexões - últimos {last_minutes} minutos")
        print('='*50)
        print(tabulate(
            table_data,
            headers=["Hora", "Ativas", "Idle", "Aguardando", "Alerta"],
            tablefmt="simple",
        ))

    except Exception as e:
        logger.error(f"Erro ao gerar relatório de conexões: {e}")


def print_slow_queries_report(hours: int = 24):
    """Imprime as queries mais lentas do período."""
    sql = """
        SELECT
            database_name,
            username,
            ROUND(duration_seconds, 2)          AS duration_sec,
            state,
            captured_at,
            LEFT(query_text, 80)                AS query_preview
        FROM monitoring.slow_queries_log
        WHERE captured_at > NOW() - (%(hours)s || ' hours')::INTERVAL
        ORDER BY duration_seconds DESC
        LIMIT 20
    """

    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql, {"hours": hours})
            rows = cursor.fetchall()

        if not rows:
            print(f"\nNenhuma query lenta nas últimas {hours}h")
            return

        table_data = [
            [
                r["database_name"],
                r["username"],
                f"{r['duration_sec']}s",
                r["state"],
                r["captured_at"].strftime("%d/%m %H:%M"),
                r["query_preview"] or "",
            ]
            for r in rows
        ]

        print(f"\n{'='*50}")
        print(f"Top {len(rows)} queries lentas - últimas {hours}h")
        print('='*50)
        print(tabulate(
            table_data,
            headers=["Banco", "Usuário", "Duração", "Estado", "Quando", "Query"],
            tablefmt="simple",
            maxcolwidths=[15, 15, 10, 20, 12, 60],
        ))

    except Exception as e:
        logger.error(f"Erro ao gerar relatório de slow queries: {e}")


def print_table_sizes_report(top_n: int = 20):
    """Imprime as maiores tabelas com dados mais recentes."""
    sql = """
        SELECT DISTINCT ON (schema_name, table_name)
            schema_name,
            table_name,
            ROUND(total_size_mb, 2)     AS total_mb,
            ROUND(table_size_mb, 2)     AS data_mb,
            ROUND(indexes_size_mb, 2)   AS idx_mb,
            row_estimate,
            captured_at
        FROM monitoring.table_sizes_log
        ORDER BY schema_name, table_name, captured_at DESC
    """

    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql)
            rows = cursor.fetchall()

        if not rows:
            print("\nNenhum dado de tamanho de tabelas")
            return

        # ordena por total_mb e pega top N
        rows_sorted = sorted(rows, key=lambda r: r["total_mb"] or 0, reverse=True)[:top_n]

        table_data = [
            [
                f"{r['schema_name']}.{r['table_name']}",
                f"{r['total_mb']} MB",
                f"{r['data_mb']} MB",
                f"{r['idx_mb']} MB",
                f"{r['row_estimate']:,}" if r["row_estimate"] else "-",
            ]
            for r in rows_sorted
        ]

        print(f"\n{'='*50}")
        print(f"Top {len(rows_sorted)} maiores tabelas")
        print('='*50)
        print(tabulate(
            table_data,
            headers=["Tabela", "Total", "Dados", "Índices", "Linhas (est.)"],
            tablefmt="simple",
        ))

    except Exception as e:
        logger.error(f"Erro ao gerar relatório de tamanho: {e}")


def print_performance_summary(hours: int = 24):
    """Resumo de cache hit e deadlocks."""
    sql = """
        SELECT
            database_name,
            ROUND(AVG(cache_hit_ratio), 4)  AS avg_cache_hit,
            MIN(cache_hit_ratio)            AS min_cache_hit,
            SUM(deadlocks)                  AS total_deadlocks,
            SUM(temp_files)                 AS total_temp_files,
            ROUND(SUM(temp_bytes_mb), 2)    AS total_temp_mb
        FROM monitoring.database_stats_log
        WHERE captured_at > NOW() - (%(hours)s || ' hours')::INTERVAL
        GROUP BY database_name
        ORDER BY database_name
    """

    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql, {"hours": hours})
            rows = cursor.fetchall()

        if not rows:
            print(f"\nNenhuma métrica de performance nas últimas {hours}h")
            return

        table_data = [
            [
                r["database_name"],
                f"{float(r['avg_cache_hit']):.1%}" if r["avg_cache_hit"] else "-",
                f"{float(r['min_cache_hit']):.1%}" if r["min_cache_hit"] else "-",
                r["total_deadlocks"] or 0,
                r["total_temp_files"] or 0,
                f"{r['total_temp_mb'] or 0} MB",
            ]
            for r in rows
        ]

        print(f"\n{'='*50}")
        print(f"Performance - últimas {hours}h")
        print('='*50)
        print(tabulate(
            table_data,
            headers=["Banco", "Cache Hit (avg)", "Cache Hit (min)", "Deadlocks", "Temp Files", "Temp Size"],
            tablefmt="simple",
        ))

    except Exception as e:
        logger.error(f"Erro ao gerar resumo de performance: {e}")


def generate_full_report(hours: int = 24):
    """Gera relatório completo no terminal."""
    print(f"\n{'#'*60}")
    print(f"  Database Monitoring Report")
    print(f"  Gerado em: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#'*60}")

    print_connections_summary(last_minutes=hours * 60)
    print_slow_queries_report(hours=hours)
    print_table_sizes_report()
    print_performance_summary(hours=hours)

    print(f"\n{'#'*60}\n")
