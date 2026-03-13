"""
Coleta de métricas do banco de dados.

Cada função aqui lê as SQLs dos arquivos em sql/monitoring/ e executa.
Separei a leitura das SQLs da execução pra facilitar editar as queries
sem mexer no código Python.
"""

import os
import logging
from datetime import datetime
from typing import Optional

from src.db import DatabaseContext

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import settings

logger = logging.getLogger(__name__)

# caminho base das queries SQL
SQL_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sql", "monitoring")


def _load_sql(filename: str) -> str:
    """Carrega um arquivo .sql do diretório de monitoramento."""
    filepath = os.path.join(SQL_DIR, filename)
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    # remove comentários e linhas vazias antes de executar
    # (alguns drivers reclamam de queries com só comentários)
    lines = [
        line for line in content.splitlines()
        if line.strip() and not line.strip().startswith("--")
    ]
    return "\n".join(lines)


def collect_active_connections() -> dict:
    """
    Coleta snapshot das conexões ativas.
    
    Retorna dict com os contadores e a lista de conexões.
    """
    result = {
        "captured_at": datetime.now(),
        "total_active": 0,
        "total_idle": 0,
        "total_waiting": 0,
        "connections": [],
        "by_database": {},
        "error": None,
    }

    try:
        # pra essa query não precisa do arquivo, é simples o suficiente
        summary_sql = """
            SELECT
                state,
                COUNT(*) as count,
                COUNT(*) FILTER (WHERE wait_event IS NOT NULL) as waiting
            FROM pg_stat_activity
            WHERE backend_type = 'client backend'
              AND pid != pg_backend_pid()
            GROUP BY state
        """

        detail_sql = _load_sql("active_connections.sql")

        with DatabaseContext() as (conn, cursor):
            # resumo por estado
            cursor.execute(summary_sql)
            for row in cursor.fetchall():
                state = row["state"] or "unknown"
                count = row["count"]
                waiting = row["waiting"]

                if state == "active":
                    result["total_active"] = count
                    result["total_waiting"] = waiting
                elif "idle" in state:
                    result["total_idle"] += count

            # detalhes das conexões
            cursor.execute(detail_sql)
            rows = cursor.fetchall()
            result["connections"] = [dict(r) for r in rows]

            # agrupa por banco
            for conn_row in result["connections"]:
                db = conn_row.get("database_name") or "unknown"
                result["by_database"][db] = result["by_database"].get(db, 0) + 1

    except Exception as e:
        logger.error(f"Erro ao coletar conexões: {e}")
        result["error"] = str(e)

    return result


def collect_slow_queries(threshold_seconds: Optional[float] = None) -> list[dict]:
    """
    Captura queries que estão rodando além do threshold.
    
    threshold_seconds: sobrescreve o padrão do settings se passado.
    """
    threshold = threshold_seconds or settings.SLOW_QUERY_THRESHOLD
    slow_queries = []

    try:
        sql = _load_sql("slow_queries.sql")

        # precisa substituir o placeholder de comentário antes de executar
        # (as linhas comentadas não devem ir pra query)
        # o %(threshold)s é um parâmetro real do psycopg2
        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql, {"threshold": threshold})
            rows = cursor.fetchall()

            for row in rows:
                q = dict(row)
                # trunca a query pra não gravar texto enorme no banco
                if q.get("query_text"):
                    q["query_text"] = q["query_text"][:4096]
                slow_queries.append(q)

            if slow_queries:
                logger.info(
                    f"Encontradas {len(slow_queries)} queries lentas "
                    f"(threshold: {threshold}s)"
                )

    except Exception as e:
        logger.error(f"Erro ao coletar slow queries: {e}")

    return slow_queries


def collect_table_sizes() -> list[dict]:
    """
    Coleta tamanho de todas as tabelas do banco atual.
    
    Essa coleta é mais pesada, roda em intervalo maior (TABLE_SIZE_INTERVAL).
    """
    tables = []

    try:
        sql = _load_sql("table_sizes.sql")

        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql)
            rows = cursor.fetchall()

            for row in rows:
                t = dict(row)
                # converte Decimal pra float pra serializar mais fácil
                for key in ("total_size_mb", "table_size_mb", "indexes_size_mb", "index_to_data_ratio"):
                    if t.get(key) is not None:
                        t[key] = float(t[key])
                tables.append(t)

        logger.debug(f"Coletado tamanho de {len(tables)} tabelas")

    except Exception as e:
        logger.error(f"Erro ao coletar tamanho de tabelas: {e}")

    return tables


def collect_database_stats() -> list[dict]:
    """
    Coleta métricas gerais de pg_stat_database.
    
    Os valores são cumulativos desde o último stats reset.
    O reporter calcula os deltas entre coletas.
    """
    stats = []

    try:
        sql = _load_sql("resource_usage.sql")

        with DatabaseContext() as (conn, cursor):
            cursor.execute(sql)
            rows = cursor.fetchall()

            for row in rows:
                s = dict(row)
                for key in ("cache_hit_ratio", "rollback_ratio", "temp_mb"):
                    if s.get(key) is not None:
                        s[key] = float(s[key])
                stats.append(s)

    except Exception as e:
        logger.error(f"Erro ao coletar stats do banco: {e}")

    return stats
