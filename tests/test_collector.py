"""
Testes do collector.

Testa o carregamento de SQL e normalização dos dados.
Usa mock da conexão pra não precisar de banco real.

pra rodar: pytest tests/test_collector.py -v
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock, mock_open

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestLoadSql(unittest.TestCase):
    """Testa se os arquivos SQL existem e são carregados corretamente."""

    def test_arquivos_sql_existem(self):
        """Verifica que todos os arquivos SQL de monitoramento estão presentes."""
        sql_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sql", "monitoring"
        )
        expected_files = [
            "active_connections.sql",
            "slow_queries.sql",
            "table_sizes.sql",
            "resource_usage.sql",
        ]

        for filename in expected_files:
            filepath = os.path.join(sql_dir, filename)
            self.assertTrue(
                os.path.exists(filepath),
                f"Arquivo SQL não encontrado: {filename}"
            )

    def test_arquivos_sql_nao_estao_vazios(self):
        """Verifica que os arquivos SQL têm conteúdo."""
        sql_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sql", "monitoring"
        )

        for filename in os.listdir(sql_dir):
            if filename.endswith(".sql"):
                filepath = os.path.join(sql_dir, filename)
                with open(filepath, "r") as f:
                    content = f.read().strip()
                self.assertTrue(
                    len(content) > 0,
                    f"Arquivo SQL está vazio: {filename}"
                )

    def test_load_sql_remove_comentarios(self):
        """Verifica que _load_sql filtra linhas de comentário."""
        from src.collector import _load_sql

        # cria um arquivo temporário de teste
        test_sql_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sql", "monitoring"
        )

        # usa um arquivo que sabemos que existe
        sql = _load_sql("active_connections.sql")

        # não deve conter linhas que comecem com --
        for line in sql.splitlines():
            stripped = line.strip()
            if stripped:
                self.assertFalse(
                    stripped.startswith("--"),
                    f"Linha de comentário não foi removida: {stripped}"
                )


class TestCollectActiveConnections(unittest.TestCase):

    @patch("src.collector.DatabaseContext")
    @patch("src.collector._load_sql")
    def test_retorna_estrutura_correta(self, mock_load_sql, mock_db_ctx):
        """Verifica que o retorno tem todos os campos esperados."""
        from src.collector import collect_active_connections

        mock_load_sql.return_value = "SELECT 1"

        # simula cursor retornando dados
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {
                "pid": 123,
                "database_name": "app_dev",
                "username": "app_user",
                "application_name": "myapp",
                "client_address": "127.0.0.1",
                "connected_since": None,
                "state": "active",
                "wait_event_type": None,
                "wait_event": None,
                "query_start": None,
                "running_seconds": 1.5,
                "query_preview": "SELECT * FROM users",
            }
        ]

        mock_conn = MagicMock()
        mock_db_ctx.return_value.__enter__ = MagicMock(return_value=(mock_conn, mock_cursor))
        mock_db_ctx.return_value.__exit__ = MagicMock(return_value=False)

        # o summary_sql usa cursor.execute e depois fetchall
        # precisamos que o primeiro fetchall retorne os estados
        mock_cursor.fetchall.side_effect = [
            # primeira chamada: resumo por estado
            [{"state": "active", "count": 3, "waiting": 0}],
            # segunda chamada: detalhe das conexões
            [
                {
                    "pid": 123,
                    "database_name": "app_dev",
                    "username": "app_user",
                    "application_name": "myapp",
                    "client_address": "127.0.0.1",
                    "connected_since": None,
                    "state": "active",
                    "wait_event_type": None,
                    "wait_event": None,
                    "query_start": None,
                    "running_seconds": 1.5,
                    "query_preview": "SELECT 1",
                }
            ],
        ]

        result = collect_active_connections()

        # campos obrigatórios no retorno
        self.assertIn("captured_at", result)
        self.assertIn("total_active", result)
        self.assertIn("total_idle", result)
        self.assertIn("total_waiting", result)
        self.assertIn("connections", result)
        self.assertIn("by_database", result)
        self.assertIn("error", result)

    @patch("src.collector.DatabaseContext")
    @patch("src.collector._load_sql")
    def test_retorna_error_em_caso_de_falha(self, mock_load_sql, mock_db_ctx):
        """Se o banco falhar, deve retornar o erro sem levantar exceção."""
        from src.collector import collect_active_connections

        mock_load_sql.return_value = "SELECT 1"
        mock_db_ctx.return_value.__enter__ = MagicMock(
            side_effect=Exception("conexão recusada")
        )
        mock_db_ctx.return_value.__exit__ = MagicMock(return_value=False)

        result = collect_active_connections()

        self.assertIsNotNone(result["error"])
        self.assertIn("conexão recusada", result["error"])


class TestCollectSlowQueries(unittest.TestCase):

    @patch("src.collector.DatabaseContext")
    @patch("src.collector._load_sql")
    def test_trunca_query_longa(self, mock_load_sql, mock_db_ctx):
        """Queries acima de 4096 chars devem ser truncadas."""
        from src.collector import collect_slow_queries

        mock_load_sql.return_value = "SELECT 1"

        query_longa = "SELECT " + "col, " * 2000  # bem acima de 4096

        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {
                "pid": 42,
                "database_name": "app_dev",
                "username": "app_user",
                "application_name": "",
                "client_address": "127.0.0.1",
                "query_start": None,
                "duration_seconds": 5.0,
                "state": "active",
                "wait_event": None,
                "query_text": query_longa,
            }
        ]

        mock_conn = MagicMock()
        mock_db_ctx.return_value.__enter__ = MagicMock(return_value=(mock_conn, mock_cursor))
        mock_db_ctx.return_value.__exit__ = MagicMock(return_value=False)

        result = collect_slow_queries(threshold_seconds=2.0)

        self.assertEqual(len(result), 1)
        self.assertLessEqual(len(result[0]["query_text"]), 4096)

    @patch("src.collector.DatabaseContext")
    @patch("src.collector._load_sql")
    def test_retorna_lista_vazia_em_caso_de_erro(self, mock_load_sql, mock_db_ctx):
        """Em caso de falha, retorna lista vazia sem levantar exceção."""
        from src.collector import collect_slow_queries

        mock_load_sql.return_value = "SELECT 1"
        mock_db_ctx.return_value.__enter__ = MagicMock(
            side_effect=Exception("timeout")
        )
        mock_db_ctx.return_value.__exit__ = MagicMock(return_value=False)

        result = collect_slow_queries()

        self.assertEqual(result, [])
        self.assertIsInstance(result, list)


class TestCollectTableSizes(unittest.TestCase):

    @patch("src.collector.DatabaseContext")
    @patch("src.collector._load_sql")
    def test_converte_decimal_pra_float(self, mock_load_sql, mock_db_ctx):
        """Os campos de tamanho devem ser floats, não Decimal."""
        from decimal import Decimal
        from src.collector import collect_table_sizes

        mock_load_sql.return_value = "SELECT 1"

        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {
                "schema_name": "public",
                "table_name": "orders",
                "total_size_mb": Decimal("125.50"),  # Decimal, como vem do psycopg2
                "table_size_mb": Decimal("100.00"),
                "indexes_size_mb": Decimal("25.50"),
                "row_estimate": 50000,
                "index_to_data_ratio": Decimal("0.25"),
            }
        ]

        mock_conn = MagicMock()
        mock_db_ctx.return_value.__enter__ = MagicMock(return_value=(mock_conn, mock_cursor))
        mock_db_ctx.return_value.__exit__ = MagicMock(return_value=False)

        result = collect_table_sizes()

        self.assertEqual(len(result), 1)
        # tudo deve ser float, não Decimal
        self.assertIsInstance(result[0]["total_size_mb"], float)
        self.assertIsInstance(result[0]["table_size_mb"], float)
        self.assertIsInstance(result[0]["indexes_size_mb"], float)
        self.assertAlmostEqual(result[0]["total_size_mb"], 125.50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
