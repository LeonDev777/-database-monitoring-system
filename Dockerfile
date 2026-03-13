FROM python:3.11-slim

WORKDIR /app

# dependências do sistema (libpq pra o psycopg2)
RUN apt-get update && apt-get install -y \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# dependências Python primeiro (aproveita cache do Docker)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# copia o código
COPY . .

# cria o diretório de logs
RUN mkdir -p /app/logs

# não roda como root
RUN useradd -m -u 1000 monitor && chown -R monitor:monitor /app
USER monitor

CMD ["python", "scripts/run_monitor.py"]
