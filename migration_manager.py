import psycopg2
import yaml

class MigrationManager:
    def __init__(self, db_config):
        self.db_config = db_config
        self.conn = None
        
    def connect(self):
        #Подключение к базе данных
        try:
            self.conn = psycopg2.connect(**self.db_config)
            self.conn.autocommit = True
            return True
        except Exception as e:
            print(f"Ошибка подключения к БД: {e}")
            return False
    
    def load_changelog(self):
        #Загрузка changelog файла
        try:
            with open('changelog.yaml', 'r', encoding='utf-8') as file:
                data = yaml.safe_load(file)
                migrations = data.get('migrations', [])
                print(f"Загружено {len(migrations)} миграций из changelog")
                return migrations
        except FileNotFoundError:
            print("Файл changelog.yaml не найден")
            return []
    
    def get_applied_migrations(self):
        #Получение списка примененных миграций
        cursor = self.conn.cursor()
        try:
            cursor.execute("SELECT migration_id, file_path FROM migrations_log ORDER BY migration_id")
            applied = {}
            for row in cursor.fetchall():
                applied[row[0]] = row[1]
            return applied
        except psycopg2.Error as e:
            # Таблица migrations_log еще не создана
            if 'relation "migrations_log" does not exist' in str(e):
                print("Таблица migrations_log не найдена, будет создана")
                return {}
            raise e
    
    def execute_migration(self, file_path):
        #Выполнение SQL миграции
        try:
            with open(file_path, 'r', encoding='utf-8') as file:
                sql_script = file.read()
            
            cursor = self.conn.cursor()
            cursor.execute(sql_script)
            print(f"Миграция {file_path} выполнена успешно")
            return True
        except Exception as e:
            print(f"Ошибка выполнения миграции {file_path}: {e}")
            return False
    
    def log_migration(self, migration_id, file_path):
        #Запись миграции в лог
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT INTO migrations_log (migration_id, file_path) VALUES (%s, %s)",
            (migration_id, file_path)
        )
    
    def run_migrations(self):
        #Основной метод запуска миграций
        if not self.connect():
            return False
        
        try:
            #Загружаем changelog
            changelog_migrations = self.load_changelog()
            if not changelog_migrations:
                print("Нет миграций для выполнения")
                return True
            
            #Получаем примененные миграции
            applied_migrations = self.get_applied_migrations()
            
            #Проверяем целостность
            for migration in changelog_migrations:
                mig_id = migration['id']
                file_path = migration['file_path']
                
                if mig_id in applied_migrations:
                    if applied_migrations[mig_id] != file_path:
                        print(f"ОШИБКА: Несоответствие для миграции {mig_id}")
                        print(f"В БД: {applied_migrations[mig_id]}")
                        print(f"В changelog: {file_path}")
                        print("База данных находится в несогласованном состоянии!")
                        return False
                    print(f"Миграция {mig_id} уже применена, пропускаем")
            
            #Применяем новые миграции
            for migration in changelog_migrations:
                mig_id = migration['id']
                file_path = migration['file_path']
                
                if mig_id not in applied_migrations:
                    print(f"Применяем миграцию {mig_id}: {file_path}")
                    if not self.execute_migration(file_path):
                        return False
                    self.log_migration(mig_id, file_path)
            
            print("Все миграции успешно применены")
            return True
            
        except Exception as e:
            print(f"Ошибка миграции: {e}")
            return False
        finally:
            if self.conn:
                self.conn.close()