#!/usr/bin/env python3
"""
Entry point do sistema de monitoramento.

Uso:
    python scripts/run_monitor.py            # roda em loop contínuo
    python scripts/run_monitor.py --once     # coleta uma vez e sai
    python scripts/run_monitor.py --report   # imprime relatório das últimas 24h
    python scripts/run_monitor.py --report --hours 48
"""

import argparse
import logging
import os
import signal
import sys
import time

# adiciona o root do projeto no path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger

from config import settings
from src import db, collector, metrics, alerts, reporter


# ========================================================
# Setup de logging
# ========================================================

os.makedirs(settings.LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            os.path.join(settings.LOG_DIR, "monitor.log"),
            encoding="utf-8"
        ),
    ],
)

logger = logging.getLogger("monitor")


# ========================================================
# Funções de coleta (chamadas pelo scheduler)
# ========================================================

def run_main_collection():
    """Coleta principal: conexões, slow queries e stats do banco."""
    logger.debug("Iniciando coleta principal")
    start = time.time()

    # -- conexões --
    snapshot = collector.collect_active_connections()
    connection_alerts = alerts.check_connections(snapshot)
    if connection_alerts:
        snapshot["alert_triggered"] = True
    metrics.save_connections_snapshot(snapshot)

    # -- queries lentas --
    slow = collector.collect_slow_queries()
    slow_alerts = alerts.check_slow_queries(slow)
    if slow:
        saved = metrics.save_slow_queries(slow)
        logger.info(f"Slow queries salvas: {saved}")

    # -- stats do banco --
    db_stats = collector.collect_database_stats()
    stats_alerts = alerts.check_database_stats(db_stats)
    metrics.save_database_stats(db_stats)

    # -- despacha todos os alertas juntos --
    all_alerts = connection_alerts + slow_alerts + stats_alerts
    if all_alerts:
        count = alerts.dispatch_alerts(all_alerts, save_fn=metrics.save_alert)
        logger.info(f"{count} alerta(s) disparado(s)")

    elapsed = time.time() - start
    logger.debug(f"Coleta principal finalizada em {elapsed:.2f}s")


def run_table_size_collection():
    """Coleta de tamanho de tabelas (roda menos frequente)."""
    logger.debug("Coletando tamanho de tabelas")
    tables = collector.collect_table_sizes()
    saved = metrics.save_table_sizes(tables)
    logger.info(f"Tamanho de {saved} tabelas salvo")


def run_cleanup():
    """Limpeza de logs antigos (roda uma vez por dia)."""
    logger.info("Executando limpeza de logs antigos")
    try:
        with db.DatabaseContext() as (conn, cursor):
            cursor.execute(
                "SELECT monitoring.cleanup_old_logs(%s)",
                (settings.LOG_RETENTION_DAYS,)
            )
    except Exception as e:
        logger.error(f"Erro na limpeza: {e}")


# ========================================================
# Modo de execução única
# ========================================================

def run_once():
    logger.info("Modo --once: executando uma coleta e saindo")
    run_main_collection()
    run_table_size_collection()
    logger.info("Coleta concluída")


# ========================================================
# Modo contínuo com scheduler
# ========================================================

def run_scheduler():
    scheduler = BlockingScheduler(timezone="UTC")

    # coleta principal a cada N segundos
    scheduler.add_job(
        run_main_collection,
        trigger=IntervalTrigger(seconds=settings.COLLECTION_INTERVAL),
        id="main_collection",
        name="Coleta principal",
        max_instances=1,  # não deixa sobrepor se demorar mais que o intervalo
        coalesce=True,
    )

    # tamanho de tabelas com intervalo maior
    scheduler.add_job(
        run_table_size_collection,
        trigger=IntervalTrigger(seconds=settings.TABLE_SIZE_INTERVAL),
        id="table_sizes",
        name="Tamanho de tabelas",
        max_instances=1,
    )

    # limpeza diária, meia-noite UTC
    scheduler.add_job(
        run_cleanup,
        trigger="cron",
        hour=0,
        minute=0,
        id="cleanup",
        name="Limpeza de logs",
    )

    # roda uma vez imediatamente ao iniciar
    run_main_collection()
    run_table_size_collection()

    logger.info(
        f"Scheduler iniciado. Coleta a cada {settings.COLLECTION_INTERVAL}s. "
        f"Ctrl+C pra parar."
    )

    def handle_shutdown(signum, frame):
        logger.info("Sinal de shutdown recebido. Parando...")
        scheduler.shutdown(wait=False)
        db.close_pool()
        sys.exit(0)

    signal.signal(signal.SIGTERM, handle_shutdown)
    signal.signal(signal.SIGINT, handle_shutdown)

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        db.close_pool()
        logger.info("Monitor encerrado")


# ========================================================
# Entry point
# ========================================================

def main():
    parser = argparse.ArgumentParser(
        description="Database Monitoring System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos:
  python scripts/run_monitor.py               Monitoramento contínuo
  python scripts/run_monitor.py --once        Uma coleta e sai
  python scripts/run_monitor.py --report      Relatório das últimas 24h
  python scripts/run_monitor.py --report --hours 48
        """,
    )
    parser.add_argument("--once", action="store_true", help="Executa uma coleta e sai")
    parser.add_argument("--report", action="store_true", help="Imprime relatório e sai")
    parser.add_argument("--hours", type=int, default=24, help="Período do relatório em horas")

    args = parser.parse_args()

    # valida configurações antes de qualquer coisa
    try:
        settings.validate()
    except EnvironmentError as e:
        print(f"Erro de configuração: {e}", file=sys.stderr)
        sys.exit(1)

    # inicializa o pool de conexões
    try:
        db.init_pool()
    except Exception as e:
        print(f"Não foi possível conectar no banco: {e}", file=sys.stderr)
        sys.exit(1)

    if not db.test_connection():
        print("Falha no teste de conexão. Verifique as credenciais.", file=sys.stderr)
        sys.exit(1)

    logger.info(f"Conectado em {settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")

    if args.report:
        reporter.generate_full_report(hours=args.hours)
    elif args.once:
        run_once()
    else:
        run_scheduler()


if __name__ == "__main__":
    main()
