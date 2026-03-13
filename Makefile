# Makefile do database-monitoring-system
# Atalhos pra comandos comuns de desenvolvimento

.PHONY: help install setup run run-once report test lint clean

# variáveis (sobrescreva na linha de comando se necessário)
PYTHON  = python
PG_USER = postgres
PG_DB   = meu_banco

help:
	@echo ""
	@echo "Database Monitoring System - comandos disponíveis:"
	@echo ""
	@echo "  make install       Instala dependências Python"
	@echo "  make setup         Cria tabelas de monitoramento no banco"
	@echo "  make setup-user    Cria o usuário monitor_user no banco"
	@echo "  make run           Inicia o monitoramento contínuo"
	@echo "  make run-once      Executa uma coleta e sai"
	@echo "  make report        Gera relatório das últimas 24h"
	@echo "  make report-48h    Gera relatório das últimas 48h"
	@echo "  make test          Roda os testes"
	@echo "  make lint          Verifica o código com flake8"
	@echo "  make clean         Remove arquivos temporários"
	@echo ""

install:
	pip install -r requirements.txt

setup-user:
	@echo "Criando usuário monitor_user (vai pedir senha do $(PG_USER))..."
	psql -U $(PG_USER) -d $(PG_DB) -f scripts/setup_monitor_user.sql

setup:
	@echo "Criando tabelas de monitoramento..."
	@if [ ! -f .env ]; then \
		echo "Erro: arquivo .env não encontrado. Copie o .env.example e configure."; \
		exit 1; \
	fi
	$(eval DB_HOST := $(shell grep DB_HOST .env | cut -d= -f2))
	$(eval DB_PORT := $(shell grep DB_PORT .env | cut -d= -f2))
	$(eval DB_NAME := $(shell grep DB_NAME .env | cut -d= -f2))
	$(eval DB_USER := $(shell grep DB_USER .env | cut -d= -f2))
	psql -h $(DB_HOST) -p $(DB_PORT) -U $(DB_USER) -d $(DB_NAME) \
		-f sql/setup/create_tables.sql
	@echo "Setup concluído."

run:
	$(PYTHON) scripts/run_monitor.py

run-once:
	$(PYTHON) scripts/run_monitor.py --once

report:
	$(PYTHON) scripts/run_monitor.py --report --hours 24

report-48h:
	$(PYTHON) scripts/run_monitor.py --report --hours 48

test:
	$(PYTHON) -m pytest tests/ -v

lint:
	flake8 src/ scripts/ config/ --max-line-length=100 --ignore=E501,W503

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	find . -name "*.pyo" -delete 2>/dev/null || true
	@echo "Arquivos temporários removidos."
