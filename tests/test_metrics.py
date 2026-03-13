"""
Testes da camada de persistência (metrics.py).

Verifica que as funções de INSERT montam os parâmetros corretamente.
Usa mock do DatabaseContext pra não precisar de banco.
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock, call
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _make_mock_db():
    """Helper pra criar o mock do DatabaseContext."""
    mock_cursor = MagicMock()
    mock_conn = MagicMock()
    mock_ctx = MagicMock()
    mock_ctx.__enter__ = MagicMock(return_value=(mock_conn, mock_cursor))
    mock_ctx.__exit__ = MagicMock(return_value=False)
    return mock_ctx, mock_cursor


class TestSaveConnectionsSnapshot(unittest.TestCase):

    @patch("src.metrics.DatabaseContext")
    def test_salva_snapshot_valido(self, mock_db_ctx):
        from src.metrics import save_connections_snapshot

        mock_ctx, mock_cursor = _make_mock_db()
        mock_db_ctx.return_value = mock_ctx

        snapshot = {
            "captured_at": datetime.now(),
            "total_active": 15,
            "total_idle": 5,
            "total_waiting": 2,
            "by_database": {"app_dev": 20},
            "alert_triggered": False,
            "error": None,
        }

        result = save_connections_snapshot(snapshot)

        self.assertTrue(result)
        mock_cursor.execute.assert_called_once()

        # verifica que os parâmetros passados têm os valores certos
        call_args = mock_cursor.execute.call_args
        params = call_args[0][1]  # segundo argumento (o dict de params)
        self.assertEqual(params["total_active"], 15)
        self.assertEqual(params["total_idle"], 5)
        self.assertFalse(params["alert_triggered"])

    @patch("src.metrics.DatabaseContext")
    def test_pula_snapshot_com_erro(self, mock_db_ctx):
        from src.metrics import save_connections_snapshot

        snapshot = {
            "error": "timeout",
            "total_active": 0,
        }

        result = save_connections_snapshot(snapshot)

        self.assertFalse(result)
        # não deve nem tentar conectar
        mock_db_ctx.assert_not_called()


class TestSaveSlowQueries(unittest.TestCase):

    @patch("src.metrics.DatabaseContext")
    def test_retorna_zero_para_lista_vazia(self, mock_db_ctx):
        from src.metrics import save_slow_queries

        result = save_slow_queries([])

        self.assertEqual(result, 0)
        mock_db_ctx.assert_not_called()

    @patch("src.metrics.DatabaseContext")
    def test_insere_cada_query(self, mock_db_ctx):
        from src.metrics import save_slow_queries

        mock_ctx, mock_cursor = _make_mock_db()
        mock_db_ctx.return_value = mock_ctx

        queries = [
            {
                "pid": 1,
                "database_name": "app_dev",
                "username": "app_user",
                "application_name": "myapp",
                "client_address": "127.0.0.1",
                "query_start": datetime.now(),
                "duration_seconds": 3.5,
                "state": "active",
                "wait_event": None,
                "query_text": "SELECT * FROM orders",
            },
            {
                "pid": 2,
                "database_name": "app_dev",
                "username": "admin",
                "application_name": "pgadmin",
                "client_address": "192.168.1.10",
                "query_start": datetime.now(),
                "duration_seconds": 7.2,
                "state": "active",
                "wait_event": "Lock",
                "query_text": "UPDATE products SET stock = stock - 1",
            },
        ]

        result = save_slow_queries(queries)

        self.assertEqual(result, 2)
        self.assertEqual(mock_cursor.execute.call_count, 2)

    @patch("src.metrics.DatabaseContext")
    def test_continua_mesmo_se_uma_query_falhar(self, mock_db_ctx):
        from src.metrics import save_slow_queries

        mock_ctx, mock_cursor = _make_mock_db()
        mock_db_ctx.return_value = mock_ctx

        # segunda chamada de execute falha
        mock_cursor.execute.side_effect = [
            None,                          # primeira: ok
            Exception("constraint error"), # segunda: erro
            None,                          # terceira: ok
        ]

        queries = [
            {"pid": 1, "database_name": "db", "username": "u", "application_name": "",
             "client_address": "", "query_start": None, "duration_seconds": 3.0,
             "state": "active", "wait_event": None, "query_text": "SELECT 1"},
            {"pid": 2, "database_name": "db", "username": "u", "application_name": "",
             "client_address": "", "query_start": None, "duration_seconds": 4.0,
             "state": "active", "wait_event": None, "query_text": "SELECT 2"},
            {"pid": 3, "database_name": "db", "username": "u", "application_name": "",
             "client_address": "", "query_start": None, "duration_seconds": 5.0,
             "state": "active", "wait_event": None, "query_text": "SELECT 3"},
        ]

        # deve retornar 2 (salvou 1 e 3, falhou no 2)
        result = save_slow_queries(queries)
        self.assertEqual(result, 2)


class TestSaveAlert(unittest.TestCase):

    @patch("src.metrics.DatabaseContext")
    def test_retorna_id_do_alerta(self, mock_db_ctx):
        from src.metrics import save_alert

        mock_ctx, mock_cursor = _make_mock_db()
        mock_db_ctx.return_value = mock_ctx

        # simula o RETURNING id
        mock_cursor.fetchone.return_value = {"id": 42}

        result = save_alert(
            alert_type="high_connections",
            severity="warning",
            message="Muitas conexões: 85",
            details='{"total": 85}',
        )

        self.assertEqual(result, 42)

    @patch("src.metrics.DatabaseContext")
    def test_retorna_none_em_caso_de_erro(self, mock_db_ctx):
        from src.metrics import save_alert

        mock_ctx, mock_cursor = _make_mock_db()
        mock_db_ctx.return_value = mock_ctx
        mock_cursor.execute.side_effect = Exception("erro de banco")

        result = save_alert(
            alert_type="test",
            severity="warning",
            message="Teste",
        )

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
