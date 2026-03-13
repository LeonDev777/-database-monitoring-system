"""
Gerenciamento de conexão com o banco.

Uso um pool simples com psycopg2. Pra um projeto maior valeria usar
SQLAlchemy ou asyncpg, mas aqui o psycopg2 direto é suficiente e
evita dependências desnecessárias.
"""

import logging
import psycopg2
from psycopg2 import pool, extras

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from config import settings

logger = logging.getLogger(__name__)

# pool de conexões - min 1, max 5 (pra não abrir conexão demais)
_pool: pool.ThreadedConnectionPool | None = None


def init_pool():
    """Inicializa o pool de conexões. Chama isso na startup da aplicação."""
    global _pool
    try:
        _pool = pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=5,
            dsn=settings.DB_DSN,
            connect_timeout=10,
        )
        logger.info("Pool de conexões inicializado com sucesso")
    except psycopg2.OperationalError as e:
        logger.error(f"Falha ao conectar no banco: {e}")
        raise


def get_connection():
    """Retorna uma conexão do pool."""
    if _pool is None:
        raise RuntimeError("Pool não inicializado. Chame init_pool() primeiro.")
    return _pool.getconn()


def release_connection(conn):
    """Devolve a conexão pro pool."""
    if _pool and conn:
        _pool.putconn(conn)


def close_pool():
    """Fecha todas as conexões do pool. Chama no shutdown."""
    global _pool
    if _pool:
        _pool.closeall()
        _pool = None
        logger.info("Pool de conexões fechado")


class DatabaseContext:
    """
    Context manager pra simplificar o uso de conexões.
    
    Uso:
        with DatabaseContext() as (conn, cursor):
            cursor.execute("SELECT ...")
            rows = cursor.fetchall()
    
    Commit automático no exit, rollback em caso de exceção.
    """

    def __init__(self, autocommit=False):
        self.autocommit = autocommit
        self.conn = None
        self.cursor = None

    def __enter__(self):
        self.conn = get_connection()
        self.conn.autocommit = self.autocommit
        # DictCursor pra retornar rows como dict ao invés de tuple
        self.cursor = self.conn.cursor(cursor_factory=extras.RealDictCursor)
        return self.conn, self.cursor

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            if self.conn:
                self.conn.rollback()
                logger.warning(f"Rollback executado por causa de: {exc_val}")
        else:
            if self.conn and not self.autocommit:
                self.conn.commit()

        if self.cursor:
            self.cursor.close()
        if self.conn:
            release_connection(self.conn)

        # não suprime a exceção
        return False


def test_connection() -> bool:
    """Testa se o banco está acessível. Retorna True/False."""
    try:
        with DatabaseContext() as (conn, cursor):
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True
    except Exception as e:
        logger.error(f"Teste de conexão falhou: {e}")
        return False
