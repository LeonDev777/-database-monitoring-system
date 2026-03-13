"""
Avaliação de thresholds e despacho de alertas.

A lógica aqui é deliberadamente simples: verifica os dados coletados
contra os thresholds do settings e dispara alerta se precisar.

Pra não mandar e-mail em loop, tem um controle de cooldown por tipo de alerta.
(sem persistência, reseta quando a aplicação reinicia - ok pra esse uso)
"""

import json
import logging
import smtplib
import socket
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import settings

logger = logging.getLogger(__name__)

# controle de cooldown: evita mandar o mesmo tipo de alerta em menos de X minutos
# { "alert_type": last_sent_datetime }
_last_alert_sent: dict[str, datetime] = {}
ALERT_COOLDOWN_MINUTES = 15


def _should_alert(alert_type: str) -> bool:
    """Checa se o cooldown passou pra esse tipo de alerta."""
    last = _last_alert_sent.get(alert_type)
    if last is None:
        return True
    return datetime.now() - last > timedelta(minutes=ALERT_COOLDOWN_MINUTES)


def _record_alert_sent(alert_type: str):
    _last_alert_sent[alert_type] = datetime.now()


def check_connections(snapshot: dict) -> list[dict]:
    """
    Verifica o snapshot de conexões e retorna lista de alertas se necessário.
    """
    alerts = []
    total = snapshot.get("total_active", 0)
    waiting = snapshot.get("total_waiting", 0)

    if total >= settings.MAX_CONNECTIONS_ALERT:
        alerts.append({
            "type": "high_connections",
            "severity": "critical" if total >= settings.MAX_CONNECTIONS_ALERT * 1.2 else "warning",
            "message": f"Número alto de conexões ativas: {total}",
            "details": json.dumps({
                "total_active": total,
                "total_idle": snapshot.get("total_idle"),
                "total_waiting": waiting,
                "by_database": snapshot.get("by_database"),
            }),
        })

    # muitas queries esperando lock é sinal de problema
    if waiting >= 5:
        alerts.append({
            "type": "queries_waiting_lock",
            "severity": "warning",
            "message": f"{waiting} queries aguardando lock",
            "details": None,
        })

    return alerts


def check_slow_queries(queries: list[dict]) -> list[dict]:
    """Gera alerta se tiver muitas queries lentas de uma vez."""
    alerts = []

    if len(queries) >= 10:
        # muitas queries lentas simultâneas = banco sofrendo
        max_duration = max(q.get("duration_seconds", 0) for q in queries)
        alerts.append({
            "type": "many_slow_queries",
            "severity": "critical",
            "message": f"{len(queries)} queries lentas simultâneas (max: {max_duration:.1f}s)",
            "details": json.dumps({"count": len(queries), "max_duration_sec": float(max_duration)}),
        })
    elif queries:
        # verifica se tem alguma absurdamente lenta (acima de 5x o threshold)
        very_slow = [
            q for q in queries
            if q.get("duration_seconds", 0) > settings.SLOW_QUERY_THRESHOLD * 5
        ]
        if very_slow:
            worst = max(very_slow, key=lambda q: q.get("duration_seconds", 0))
            alerts.append({
                "type": "very_slow_query",
                "severity": "warning",
                "message": f"Query rodando há {worst.get('duration_seconds', 0):.1f}s",
                "details": json.dumps({
                    "pid": worst.get("pid"),
                    "user": worst.get("username"),
                    "duration": float(worst.get("duration_seconds", 0)),
                    "query_preview": (worst.get("query_text") or "")[:200],
                }),
            })

    return alerts


def check_database_stats(stats_list: list[dict]) -> list[dict]:
    """Verifica métricas gerais e gera alertas se necessário."""
    alerts = []

    for stats in stats_list:
        db = stats.get("database_name", "unknown")
        cache_hit = stats.get("cache_hit_ratio")
        deadlocks = stats.get("deadlocks", 0) or 0

        if cache_hit is not None and cache_hit < settings.MIN_CACHE_HIT_RATIO:
            alerts.append({
                "type": "low_cache_hit",
                "severity": "warning",
                "message": (
                    f"Cache hit ratio baixo em '{db}': "
                    f"{cache_hit:.1%} (mínimo: {settings.MIN_CACHE_HIT_RATIO:.1%})"
                ),
                "details": json.dumps({"database": db, "cache_hit_ratio": cache_hit}),
            })

        if deadlocks > 0:
            alerts.append({
                "type": "deadlock_detected",
                "severity": "critical",
                "message": f"Deadlocks detectados em '{db}': {deadlocks}",
                "details": json.dumps({"database": db, "deadlocks": deadlocks}),
            })

    return alerts


def dispatch_alerts(alerts: list[dict], save_fn=None) -> int:
    """
    Processa a lista de alertas: salva no banco e envia e-mail se configurado.
    
    save_fn: função pra salvar o alerta (injetada pra facilitar teste)
    Retorna quantos alertas foram processados.
    """
    if not alerts:
        return 0

    processed = 0
    email_messages = []

    for alert in alerts:
        alert_type = alert["type"]

        # loga sempre
        log_fn = logger.warning if alert["severity"] == "warning" else logger.error
        log_fn(f"[ALERTA {alert['severity'].upper()}] {alert['message']}")

        # salva no banco
        alert_id = None
        if save_fn:
            alert_id = save_fn(
                alert_type=alert_type,
                severity=alert["severity"],
                message=alert["message"],
                details=alert.get("details"),
            )

        # acumula pra e-mail (evita mandar um e-mail por alerta)
        if _should_alert(alert_type) and settings.EMAIL_ALERTS_ENABLED:
            email_messages.append(alert)
            _record_alert_sent(alert_type)

        processed += 1

    # manda um e-mail consolidado se tiver alertas pra enviar
    if email_messages and settings.EMAIL_ALERTS_ENABLED:
        _send_alert_email(email_messages)

    return processed


def _send_alert_email(alerts: list[dict]):
    """Envia e-mail com os alertas consolidados."""
    try:
        hostname = socket.gethostname()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        subject = f"[DB Monitor] {len(alerts)} alerta(s) - {hostname}"

        body_lines = [
            f"Alertas de monitoramento gerados em {now} ({hostname})",
            f"Banco: {settings.DB_NAME} @ {settings.DB_HOST}",
            "",
            "=" * 50,
        ]

        for a in alerts:
            severity_label = "⚠️ WARNING" if a["severity"] == "warning" else "🔴 CRITICAL"
            body_lines.append(f"\n{severity_label}: {a['message']}")
            if a.get("details"):
                try:
                    details = json.loads(a["details"])
                    body_lines.append(f"Detalhes: {json.dumps(details, indent=2)}")
                except Exception:
                    body_lines.append(f"Detalhes: {a['details']}")

        body = "\n".join(body_lines)

        msg = MIMEMultipart()
        msg["Subject"] = subject
        msg["From"] = settings.ALERT_EMAIL_FROM
        msg["To"] = settings.ALERT_EMAIL_TO
        msg.attach(MIMEText(body, "plain", "utf-8"))

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.ALERT_EMAIL_FROM, settings.ALERT_EMAIL_TO, msg.as_string())

        logger.info(f"E-mail de alerta enviado para {settings.ALERT_EMAIL_TO}")

    except Exception as e:
        # não deixa o e-mail derrubar o monitoramento
        logger.error(f"Falha ao enviar e-mail de alerta: {e}")
