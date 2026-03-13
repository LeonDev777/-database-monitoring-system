"""
Persistência das métricas no banco de monitoramento.

Funções de INSERT nas tabelas do schema 'monitoring'.
Separei do collector pra ter uma camada clara de responsabilidade:
collector lê, metrics salva.
"""

import json
import logging
from datetime import datetime

from src.db import DatabaseContext

logger = logging.getLogger(__name__)


def save_connections_snapshot(snapshot: dict) -> bool:
    """Persiste o snapshot de conexões."""
    if snapshot.get("error"):
        logger.warning("Pulando save de conexões por causa de erro na coleta")
        return False

    sql = """
        INSERT INTO monitoring.connections_log
            (captured_at, total_active, total_idle, total_waiting, by_database, alert_triggered)
        VALUES
            (%(captured_at)s, %(total_active)s, %(total_idle)s, %(total_waiting)s,
             %(by_database)s, %(alert_triggered)s)
    """

    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql, {
                "captured_at": snapshot.get("captured_at", datetime.now()),
                "total_active": snapshot.get("total_active", 0),
                "total_idle": snapshot.get("total_idle", 0),
                "total_waiting": snapshot.get("total_waiting", 0),
                "by_database": json.dumps(snapshot.get("by_database", {})),
                "alert_triggered": snapshot.get("alert_triggered", False),
            })
        return True
    except Exception as e:
        logger.error(f"Erro ao salvar snapshot de conexões: {e}")
        return False


def save_slow_queries(queries: list[dict]) -> int:
    """
    Salva lista de queries lentas.
    Retorna quantas foram inseridas.
    """
    if not queries:
        return 0

    sql = """
        INSERT INTO monitoring.slow_queries_log
            (pid, database_name, username, application_name, client_addr,
             query_start, duration_seconds, state, wait_event, query_text)
        VALUES
            (%(pid)s, %(database_name)s, %(username)s, %(application_name)s,
             %(client_address)s, %(query_start)s, %(duration_seconds)s,
             %(state)s, %(wait_event)s, %(query_text)s)
    """

    saved = 0
    try:
        with DatabaseContext() as (conn, cursor):
            for q in queries:
                try:
                    cursor.execute(sql, {
                        "pid": q.get("pid"),
                        "database_name": q.get("database_name"),
                        "username": q.get("username"),
                        "application_name": q.get("application_name"),
                        "client_address": q.get("client_address"),
                        "query_start": q.get("query_start"),
                        "duration_seconds": q.get("duration_seconds"),
                        "state": q.get("state"),
                        "wait_event": q.get("wait_event"),
                        "query_text": q.get("query_text"),
                    })
                    saved += 1
                except Exception as e:
                    # não aborta tudo se um registro der problema
                    logger.warning(f"Falha ao inserir slow query (pid={q.get('pid')}): {e}")

    except Exception as e:
        logger.error(f"Erro ao salvar slow queries: {e}")

    return saved


def save_table_sizes(tables: list[dict]) -> int:
    """Salva snapshot de tamanho das tabelas."""
    if not tables:
        return 0

    sql = """
        INSERT INTO monitoring.table_sizes_log
            (schema_name, table_name, total_size_mb, table_size_mb,
             indexes_size_mb, row_estimate)
        VALUES
            (%(schema_name)s, %(table_name)s, %(total_size_mb)s, %(table_size_mb)s,
             %(indexes_size_mb)s, %(row_estimate)s)
    """

    saved = 0
    try:
        with DatabaseContext() as (conn, cursor):
            for table in tables:
                cursor.execute(sql, {
                    "schema_name": table.get("schema_name"),
                    "table_name": table.get("table_name"),
                    "total_size_mb": table.get("total_size_mb", 0),
                    "table_size_mb": table.get("table_size_mb", 0),
                    "indexes_size_mb": table.get("indexes_size_mb", 0),
                    "row_estimate": table.get("row_estimate"),
                })
                saved += 1
    except Exception as e:
        logger.error(f"Erro ao salvar tamanho de tabelas: {e}")

    return saved


def save_database_stats(stats_list: list[dict]) -> int:
    """Salva métricas de pg_stat_database."""
    if not stats_list:
        return 0

    sql = """
        INSERT INTO monitoring.database_stats_log
            (database_name, cache_hit_ratio, blocks_read, blocks_hit,
             xact_commit, xact_rollback, rollback_ratio,
             tup_returned, tup_fetched, tup_inserted, tup_updated, tup_deleted,
             temp_files, temp_bytes_mb, deadlocks)
        VALUES
            (%(database_name)s, %(cache_hit_ratio)s, %(blks_read)s, %(blks_hit)s,
             %(xact_commit)s, %(xact_rollback)s, %(rollback_ratio)s,
             %(tup_returned)s, %(tup_fetched)s, %(tup_inserted)s,
             %(tup_updated)s, %(tup_deleted)s,
             %(temp_files)s, %(temp_mb)s, %(deadlocks)s)
    """

    saved = 0
    try:
        with DatabaseContext() as (conn, cursor):
            for s in stats_list:
                cursor.execute(sql, s)
                saved += 1
    except Exception as e:
        logger.error(f"Erro ao salvar database stats: {e}")

    return saved


def save_alert(alert_type: str, severity: str, message: str,
               details: str = None) -> Optional[int]:
    """
    Registra um alerta no log.
    Retorna o ID do alerta criado, ou None se falhar.
    """
    sql = """
        INSERT INTO monitoring.alerts_log (alert_type, severity, message, details)
        VALUES (%(alert_type)s, %(severity)s, %(message)s, %(details)s)
        RETURNING id
    """

    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql, {
                "alert_type": alert_type,
                "severity": severity,
                "message": message,
                "details": details,
            })
            row = cursor.fetchone()
            return row["id"] if row else None
    except Exception as e:
        logger.error(f"Erro ao salvar alerta: {e}")
        return None


def mark_alert_notified(alert_id: int) -> bool:
    """Marca que o alerta foi enviado por e-mail."""
    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute(
                "UPDATE monitoring.alerts_log SET notified = TRUE WHERE id = %s",
                (alert_id,)
            )
        return True
    except Exception as e:
        logger.error(f"Erro ao marcar alerta como notificado: {e}")
        return False


# tem que importar Optional aqui porque usei acima sem importar
from typing import Optional
