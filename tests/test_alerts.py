"""
Testes da lógica de alertas.

Não precisam de banco de dados - testam só as funções de avaliação.
Pra rodar: pytest tests/test_alerts.py -v
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestConnectionAlerts(unittest.TestCase):

    def setUp(self):
        # mock das settings pra não precisar do .env nos testes
        self.settings_patch = patch("src.alerts.settings")
        self.mock_settings = self.settings_patch.start()
        self.mock_settings.MAX_CONNECTIONS_ALERT = 80
        self.mock_settings.MIN_CACHE_HIT_RATIO = 0.95
        self.mock_settings.SLOW_QUERY_THRESHOLD = 2.0
        self.mock_settings.EMAIL_ALERTS_ENABLED = False

    def tearDown(self):
        self.settings_patch.stop()
        # limpa o cooldown entre os testes
        import src.alerts as alerts_module
        alerts_module._last_alert_sent.clear()

    def test_sem_alerta_quando_conexoes_ok(self):
        from src.alerts import check_connections

        snapshot = {
            "total_active": 10,
            "total_idle": 5,
            "total_waiting": 0,
            "by_database": {"app_dev": 15},
        }
        result = check_connections(snapshot)
        self.assertEqual(len(result), 0)

    def test_alerta_warning_quando_no_limite(self):
        from src.alerts import check_connections

        snapshot = {
            "total_active": 80,  # exatamente no limite
            "total_idle": 0,
            "total_waiting": 0,
            "by_database": {},
        }
        result = check_connections(snapshot)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["type"], "high_connections")
        self.assertEqual(result[0]["severity"], "warning")

    def test_alerta_critical_quando_passa_120pct_do_limite(self):
        from src.alerts import check_connections

        snapshot = {
            "total_active": 100,  # 80 * 1.2 = 96, então 100 é critical
            "total_idle": 0,
            "total_waiting": 0,
            "by_database": {},
        }
        result = check_connections(snapshot)

        conn_alerts = [a for a in result if a["type"] == "high_connections"]
        self.assertEqual(len(conn_alerts), 1)
        self.assertEqual(conn_alerts[0]["severity"], "critical")

    def test_alerta_queries_esperando_lock(self):
        from src.alerts import check_connections

        snapshot = {
            "total_active": 20,
            "total_idle": 5,
            "total_waiting": 6,  # acima de 5
            "by_database": {},
        }
        result = check_connections(snapshot)
        tipos = [a["type"] for a in result]
        self.assertIn("queries_waiting_lock", tipos)

    def test_sem_alerta_para_4_esperando(self):
        from src.alerts import check_connections

        snapshot = {
            "total_active": 20,
            "total_idle": 5,
            "total_waiting": 4,  # abaixo do limite de 5
            "by_database": {},
        }
        result = check_connections(snapshot)
        tipos = [a["type"] for a in result]
        self.assertNotIn("queries_waiting_lock", tipos)


class TestSlowQueryAlerts(unittest.TestCase):

    def setUp(self):
        self.settings_patch = patch("src.alerts.settings")
        self.mock_settings = self.settings_patch.start()
        self.mock_settings.SLOW_QUERY_THRESHOLD = 2.0
        self.mock_settings.EMAIL_ALERTS_ENABLED = False

    def tearDown(self):
        self.settings_patch.stop()
        import src.alerts as alerts_module
        alerts_module._last_alert_sent.clear()

    def _make_query(self, duration_sec, pid=1):
        return {
            "pid": pid,
            "duration_seconds": duration_sec,
            "username": "app_user",
            "database_name": "app_dev",
            "query_text": "SELECT * FROM orders WHERE status = 'pending'",
            "state": "active",
        }

    def test_sem_alerta_para_lista_vazia(self):
        from src.alerts import check_slow_queries
        result = check_slow_queries([])
        self.assertEqual(result, [])

    def test_sem_alerta_para_poucas_queries_lentas(self):
        from src.alerts import check_slow_queries

        # 3 queries lentas mas nenhuma absurdamente lenta
        queries = [self._make_query(3.0, pid=i) for i in range(3)]
        result = check_slow_queries(queries)
        self.assertEqual(result, [])

    def test_alerta_para_query_muito_lenta(self):
        from src.alerts import check_slow_queries

        # 5x o threshold = 10s
        queries = [self._make_query(12.0)]
        result = check_slow_queries(queries)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["type"], "very_slow_query")

    def test_alerta_critico_para_muitas_queries_lentas(self):
        from src.alerts import check_slow_queries

        # 10 ou mais = alerta crítico
        queries = [self._make_query(3.0, pid=i) for i in range(10)]
        result = check_slow_queries(queries)

        tipos = [a["type"] for a in result]
        self.assertIn("many_slow_queries", tipos)

        critico = next(a for a in result if a["type"] == "many_slow_queries")
        self.assertEqual(critico["severity"], "critical")


class TestDatabaseStatsAlerts(unittest.TestCase):

    def setUp(self):
        self.settings_patch = patch("src.alerts.settings")
        self.mock_settings = self.settings_patch.start()
        self.mock_settings.MIN_CACHE_HIT_RATIO = 0.95
        self.mock_settings.EMAIL_ALERTS_ENABLED = False

    def tearDown(self):
        self.settings_patch.stop()
        import src.alerts as alerts_module
        alerts_module._last_alert_sent.clear()

    def test_sem_alerta_para_cache_hit_ok(self):
        from src.alerts import check_database_stats

        stats = [{"database_name": "app_dev", "cache_hit_ratio": 0.98, "deadlocks": 0}]
        result = check_database_stats(stats)
        self.assertEqual(result, [])

    def test_alerta_para_cache_hit_baixo(self):
        from src.alerts import check_database_stats

        stats = [{"database_name": "app_dev", "cache_hit_ratio": 0.80, "deadlocks": 0}]
        result = check_database_stats(stats)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["type"], "low_cache_hit")

    def test_alerta_critico_para_deadlock(self):
        from src.alerts import check_database_stats

        stats = [{"database_name": "app_dev", "cache_hit_ratio": 0.99, "deadlocks": 2}]
        result = check_database_stats(stats)

        deadlock_alerts = [a for a in result if a["type"] == "deadlock_detected"]
        self.assertEqual(len(deadlock_alerts), 1)
        self.assertEqual(deadlock_alerts[0]["severity"], "critical")

    def test_sem_alerta_para_zero_deadlocks(self):
        from src.alerts import check_database_stats

        stats = [{"database_name": "app_dev", "cache_hit_ratio": 0.99, "deadlocks": 0}]
        result = check_database_stats(stats)
        tipos = [a["type"] for a in result]
        self.assertNotIn("deadlock_detected", tipos)


class TestAlertCooldown(unittest.TestCase):

    def setUp(self):
        self.settings_patch = patch("src.alerts.settings")
        self.mock_settings = self.settings_patch.start()
        self.mock_settings.EMAIL_ALERTS_ENABLED = False

    def tearDown(self):
        self.settings_patch.stop()
        import src.alerts as alerts_module
        alerts_module._last_alert_sent.clear()

    def test_cooldown_bloqueia_segundo_alerta_do_mesmo_tipo(self):
        import src.alerts as alerts_module

        # primeiro: deve alertar
        self.assertTrue(alerts_module._should_alert("high_connections"))

        # registra como enviado
        alerts_module._record_alert_sent("high_connections")

        # segundo imediato: não deve alertar (cooldown)
        self.assertFalse(alerts_module._should_alert("high_connections"))

    def test_cooldown_nao_afeta_outros_tipos(self):
        import src.alerts as alerts_module

        alerts_module._record_alert_sent("high_connections")

        # tipo diferente ainda pode alertar
        self.assertTrue(alerts_module._should_alert("low_cache_hit"))


class TestSettings(unittest.TestCase):
    """Testa a validação de configurações."""

    def test_validate_falha_sem_db_name(self):
        from config import settings
        original = settings.DB_NAME

        try:
            settings.DB_NAME = None
            with self.assertRaises(EnvironmentError):
                settings.validate()
        finally:
            settings.DB_NAME = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
