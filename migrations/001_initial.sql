-- Создание таблицы для отслеживания выполненных миграций
CREATE TABLE IF NOT EXISTS migrations_log (
    id SERIAL PRIMARY KEY,
    migration_id INTEGER NOT NULL UNIQUE,
    file_path VARCHAR(500) NOT NULL,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);