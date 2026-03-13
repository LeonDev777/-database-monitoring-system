# Database Monitoring System
https://leondev777.github.io/-database-monitoring-system/
Sistema de monitoramento para PostgreSQL desenvolvido em Python. Coleta métricas de performance, identifica gargalos e registra logs de atividade do banco de dados.

Esse projeto nasceu de uma necessidade real: ficávamos descobrindo problemas de performance apenas quando o usuário reclamava. A ideia foi automatizar a coleta de métricas e ter visibilidade proativa do que está acontecendo no banco.

---

## O que o sistema faz

- Monitora conexões ativas em tempo real
- Detecta queries lentas acima de um threshold configurável
- Rastreia tamanho e crescimento de tabelas
- Registra uso de recursos (CPU, memória, I/O via pg_stat)
- Salva tudo em tabelas de log para análise histórica
- Gera alertas quando métricas passam de limites críticos

## Stack

| Componente | Tecnologia |
|------------|------------|
| Banco de dados | PostgreSQL 14+ |
| Backend/coleta | Python 3.10+ |
| Driver | psycopg2 |
| Agendamento | APScheduler |
| Configuração | python-dotenv |
| Logs | logging (stdlib) |

---

## Estrutura do projeto

```
database-monitoring-system/
│
├── config/
│   └── settings.py           # Configurações centralizadas
│
├── sql/
│   ├── setup/
│   │   └── create_tables.sql # Schema das tabelas de monitoramento
│   ├── monitoring/
│   │   ├── active_connections.sql
│   │   ├── slow_queries.sql
│   │   ├── table_sizes.sql
│   │   └── resource_usage.sql
│   └── analysis/
│       └── example_queries.sql  # Queries prontas para análise
│
├── src/
│   ├── db.py          # Conexão e pool com o banco
│   ├── collector.py   # Coleta das métricas
│   ├── metrics.py     # Processamento e normalização
│   ├── alerts.py      # Lógica de alertas
│   └── reporter.py    # Geração de relatórios
│
├── scripts/
│   └── run_monitor.py  # Entry point principal
│
├── docs/
│   └── architecture.md
│
├── logs/               # Logs da aplicação (gitignored)
├── .env.example
├── requirements.txt
└── README.md
```

---

## Instalação

### Pré-requisitos

- PostgreSQL 14 ou superior rodando localmente ou acessível via rede
- Python 3.10+
- Usuário com permissão de leitura nas views de sistema (`pg_stat_*`)

### Passo a passo

```bash
# Clone o repositório
git clone https://github.com/seu-usuario/database-monitoring-system.git
cd database-monitoring-system

# Crie um virtualenv (sempre faça isso)
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Instale as dependências
pip install -r requirements.txt

# Configure as variáveis de ambiente
cp .env.example .env
# Edite o .env com suas credenciais

# Rode o setup do banco (cria as tabelas de monitoramento)
psql -U seu_usuario -d seu_banco -f sql/setup/create_tables.sql

# Inicie o monitoramento
python scripts/run_monitor.py
```

### Configuração do .env

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=seu_banco
DB_USER=monitor_user
DB_PASSWORD=sua_senha

# Threshold em segundos para considerar uma query "lenta"
SLOW_QUERY_THRESHOLD=2.0

# Intervalo de coleta em segundos
COLLECTION_INTERVAL=60

# Alertas por e-mail (opcional)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
ALERT_EMAIL=seu@email.com
```

---

## Criando o usuário de monitoramento

Por boas práticas, use um usuário com permissões mínimas:

```sql
CREATE USER monitor_user WITH PASSWORD 'senha_segura';

-- Permissões nas views de sistema
GRANT pg_monitor TO monitor_user;

-- Permissão nas tabelas de log (criadas pelo setup)
GRANT INSERT, SELECT ON ALL TABLES IN SCHEMA monitoring TO monitor_user;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA monitoring TO monitor_user;
```

---

## Como funciona

O sistema roda em loop com intervalos configuráveis. A cada ciclo:

1. **Coleta** — executa as queries SQL de monitoramento
2. **Processa** — normaliza os dados e calcula métricas derivadas
3. **Persiste** — salva nos logs internos
4. **Avalia** — verifica se algum threshold foi ultrapassado
5. **Alerta** — dispara notificação se necessário

```
[Scheduler] → [Collector] → [Metrics Processor] → [DB Logger]
                                                 ↘ [Alert Engine]
```

---

## Exemplos de uso

### Rodar coleta única (sem o scheduler)

```bash
python scripts/run_monitor.py --once
```

### Gerar relatório das últimas 24h

```bash
python scripts/run_monitor.py --report --hours 24
```

### Ver queries lentas do dia

```sql
SELECT * FROM monitoring.slow_queries_log
WHERE captured_at > NOW() - INTERVAL '1 day'
ORDER BY duration_seconds DESC
LIMIT 20;
```

---

## Métricas coletadas

| Métrica | Fonte | Frequência |
|---------|-------|-----------|
| Conexões ativas | pg_stat_activity | 1 min |
| Queries lentas | pg_stat_activity | 1 min |
| Tamanho de tabelas | pg_stat_user_tables | 10 min |
| Cache hit ratio | pg_stat_database | 5 min |
| Locks e bloqueios | pg_locks | 1 min |
| Uso de índices | pg_stat_user_indexes | 10 min |

---

## Contribuindo

Esse é um projeto de portfólio mas PRs são bem-vindos. Se encontrar algum bug ou tiver sugestão, abre uma issue.

---

## Licença

MIT
