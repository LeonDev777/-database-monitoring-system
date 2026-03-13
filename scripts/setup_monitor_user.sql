-- Script de setup do usuário de monitoramento
--
-- Roda isso como superusuário (postgres) uma vez antes de começar.
-- Substitua 'senha_segura_aqui' por uma senha real antes de rodar.
--
-- Uso:
--   psql -U postgres -d meu_banco -f scripts/setup_monitor_user.sql

DO $$
BEGIN
    -- cria o usuário se ainda não existir
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'monitor_user') THEN
        CREATE USER monitor_user WITH PASSWORD 'senha_segura_aqui' NOCREATEDB NOCREATEROLE;
        RAISE NOTICE 'Usuário monitor_user criado';
    ELSE
        RAISE NOTICE 'Usuário monitor_user já existe, pulando criação';
    END IF;
END
$$;

-- pg_monitor agrupa as permissões necessárias pras views de sistema
-- disponível a partir do PostgreSQL 10
GRANT pg_monitor TO monitor_user;

-- permissões no schema de monitoramento (precisa existir antes)
-- se rodar antes do create_tables.sql, vai dar erro aqui - é intencional
GRANT USAGE ON SCHEMA monitoring TO monitor_user;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA monitoring TO monitor_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA monitoring TO monitor_user;

-- garante que tabelas futuras no schema também tenham permissão
ALTER DEFAULT PRIVILEGES IN SCHEMA monitoring
    GRANT SELECT, INSERT, UPDATE ON TABLES TO monitor_user;

ALTER DEFAULT PRIVILEGES IN SCHEMA monitoring
    GRANT USAGE, SELECT ON SEQUENCES TO monitor_user;

RAISE NOTICE 'Setup do monitor_user concluído.';
RAISE NOTICE 'Próximo passo: rode sql/setup/create_tables.sql pra criar as tabelas de monitoramento.';
