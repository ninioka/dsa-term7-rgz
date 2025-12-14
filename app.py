from flask import Flask, render_template, request, redirect, url_for, session
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta
from migration_manager import MigrationManager
import os 

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'secret-key-for-development-only')

# Конфигурация БД
DB_CONFIG = {
    'dbname': 'subscription_db',
    'user': 'postgres',          
    'password': 'postgres',      
    'host': 'localhost',
    'port': '5432'
}

def get_db_connection():
    #Создание подключения к БД
    conn = psycopg2.connect(**DB_CONFIG)
    return conn

# Роуты страниц

@app.route('/')
def index():
    #Главная страница
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    #Страница входа#
    if request.method == 'GET':
        return render_template('login.html')
    
    # POST запрос
    username = request.form['username']
    password = request.form['password']
    
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        cursor.execute(
            "SELECT id, username, password_hash FROM users WHERE username = %s", 
            (username,)
        )
        user = cursor.fetchone()
        
        if not user or user['password_hash'] != password:
            return render_template('login.html', error='Неверное имя пользователя или пароль')
        
        session['user_id'] = user['id']
        session['username'] = user['username']
        
        return redirect(url_for('dashboard'))
        
    except Exception as e:
        return render_template('login.html', error=f'Ошибка: {str(e)}')
    finally:
        cursor.close()
        conn.close()

@app.route('/register', methods=['GET', 'POST'])
def register():
    #Страница регистрации
    if request.method == 'GET':
        return render_template('register.html')
    
    # POST запрос
    username = request.form['username']
    password = request.form['password']
    confirm_password = request.form['confirm_password']
    
    if len(username) < 3:
        return render_template('register.html', error='Имя пользователя должно быть не менее 3 символов')
    
    if len(password) < 6:
        return render_template('register.html', error='Пароль должен быть не менее 6 символов')
    
    if password != confirm_password:
        return render_template('register.html', error='Пароли не совпадают')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
        if cursor.fetchone():
            return render_template('register.html', error='Пользователь с таким именем уже существует')
        
        cursor.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id",
            (username, password)
        )
        
        user_id = cursor.fetchone()[0]
        
        cursor.execute(
            "INSERT INTO audit_log (user_id, action_type, details) VALUES (%s, %s, %s)",
            (user_id, 'REGISTER', f'Зарегистрирован пользователь: {username}')
        )
        
        conn.commit()
        
        session['user_id'] = user_id
        session['username'] = username
        
        return redirect(url_for('dashboard'))
        
    except Exception as e:
        conn.rollback()
        return render_template('register.html', error=f'Ошибка: {str(e)}')
    finally:
        cursor.close()
        conn.close()

@app.route('/dashboard')
def dashboard():
    #Панель управления#
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        # Статистика
        cursor.execute("""
            SELECT 
                COUNT(*) as total_subscriptions,
                COUNT(CASE WHEN periodicity = 'ежемесячно' THEN 1 END) as monthly_subscriptions,
                COUNT(CASE WHEN periodicity = 'ежегодно' THEN 1 END) as yearly_subscriptions,
                COALESCE(SUM(CASE WHEN periodicity = 'ежемесячно' THEN amount END), 0) as monthly_total,
                COALESCE(SUM(CASE WHEN periodicity = 'ежегодно' THEN amount END), 0) as yearly_total
            FROM subscriptions 
            WHERE user_id = %s AND is_active = TRUE
        """, (user_id,))
        
        stats = cursor.fetchone() or {}
        
        # Ближайшие подписки
        cursor.execute("""
            SELECT name, amount, periodicity, next_charge_date
            FROM subscriptions 
            WHERE user_id = %s AND is_active = TRUE 
            ORDER BY next_charge_date 
            LIMIT 5
        """, (user_id,))
        
        upcoming = cursor.fetchall()
        
        return render_template('dashboard.html', 
                             username=session['username'],
                             stats=stats,
                             upcoming=upcoming)
        
    except Exception as e:
        return render_template('dashboard.html', 
                             username=session['username'],
                             error=str(e))
    finally:
        cursor.close()
        conn.close()

@app.route('/subscriptions', methods=['GET', 'POST'])
def subscriptions():
    #Страница с подписками и добавлением новых
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    username = session['username']
    error = None
    success = None
    
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        if request.method == 'POST':
            # Добавление новой подписки
            name = request.form.get('name', '').strip()
            amount_str = request.form.get('amount', '').strip()
            periodicity = request.form.get('periodicity', '').strip()
            start_date = request.form.get('start_date', '').strip()
            
            # Валидация
            if not name or not amount_str or not periodicity or not start_date:
                error = "Все поля обязательны для заполнения"
            elif periodicity not in ['ежемесячно', 'ежегодно']:
                error = "Периодичность должна быть 'ежемесячно' или 'ежегодно'"
            else:
                try:
                    amount = float(amount_str)
                    if amount <= 0:
                        error = "Сумма должна быть положительной"
                    else:
                        # Расчет следующего списания
                        try:
                            start = datetime.strptime(start_date, '%Y-%m-%d')
                            if periodicity == 'ежемесячно':
                                next_charge = start + timedelta(days=30)
                            else:  # ежегодно
                                next_charge = start + timedelta(days=365)
                            next_charge_str = next_charge.date().isoformat()
                            
                            # Вставка в БД
                            insert_cursor = conn.cursor()
                            insert_cursor.execute("""
                                INSERT INTO subscriptions 
                                (user_id, name, amount, periodicity, start_date, next_charge_date) 
                                VALUES (%s, %s, %s, %s, %s, %s)
                            """, (user_id, name, amount, periodicity, start_date, next_charge_str))
                            
                            # Логирование
                            insert_cursor.execute("""
                                INSERT INTO audit_log (user_id, action_type, details) 
                                VALUES (%s, %s, %s)
                            """, (user_id, 'CREATE_SUBSCRIPTION', f'Создана подписка: {name}'))
                            
                            conn.commit()
                            insert_cursor.close()
                            success = f'Подписка "{name}" успешно добавлена!'
                            
                        except ValueError:
                            error = "Неверный формат даты. Используйте ГГГГ-ММ-ДД"
                except ValueError:
                    error = "Сумма должна быть числом"
        
        # Получаем все подписки пользователя (всегда, после POST тоже)
        cursor.execute("""
            SELECT *
            FROM subscriptions 
            WHERE user_id = %s AND is_active = TRUE 
            ORDER BY next_charge_date
        """, (user_id,))
        
        subscriptions_data = []
        for row in cursor.fetchall():
            # Форматируем даты для отображения
            sub = dict(row)
            
            # Форматируем start_date
            if row['start_date']:
                sub['start_date_formatted'] = row['start_date'].strftime('%d.%m.%Y')
            else:
                sub['start_date_formatted'] = ''
            
            # Форматируем next_charge_date
            if row['next_charge_date']:
                sub['next_charge_date_formatted'] = row['next_charge_date'].strftime('%d.%m.%Y')
            else:
                sub['next_charge_date_formatted'] = ''
            
            # Форматируем created_at
            if row['created_at']:
                sub['created_at_formatted'] = row['created_at'].strftime('%d.%m.%Y %H:%M')
            else:
                sub['created_at_formatted'] = ''
            
            subscriptions_data.append(sub)
        
        return render_template('subscriptions.html', 
                             subscriptions=subscriptions_data,
                             username=username,
                             error=error,
                             success=success)
        
    except Exception as e:
        conn.rollback()
        print(f"Ошибка в subscriptions: {e}")
        return render_template('subscriptions.html', 
                             subscriptions=[],
                             username=username,
                             error=f'Ошибка: {str(e)}',
                             success=None)
    finally:
        cursor.close()
        conn.close()

@app.route('/add-subscription', methods=['GET', 'POST'])
def add_subscription():
    #Добавление подписки
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'GET':
        return render_template('add_subscription.html', username=session['username'])
    
    # POST запрос
    user_id = session['user_id']
    name = request.form['name']
    amount = request.form['amount']
    periodicity = request.form['periodicity']
    start_date = request.form['start_date']
    
    try:
        amount = float(amount)
        if amount <= 0:
            return render_template('add_subscription.html', 
                                 error='Сумма должна быть положительной',
                                 username=session['username'])
    except ValueError:
        return render_template('add_subscription.html', 
                             error='Неверная сумма',
                             username=session['username'])
    
    if periodicity not in ['ежемесячно', 'ежегодно']:
        return render_template('add_subscription.html', 
                             error='Неверная периодичность',
                             username=session['username'])
    
    try:
        start = datetime.strptime(start_date, '%Y-%m-%d')
        if periodicity == 'ежемесячно':
            next_charge = start + timedelta(days=30)
        else:
            next_charge = start + timedelta(days=365)
        next_charge_str = next_charge.date().isoformat()
    except ValueError:
        return render_template('add_subscription.html', 
                             error='Неверный формат даты',
                             username=session['username'])
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO subscriptions 
            (user_id, name, amount, periodicity, start_date, next_charge_date) 
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (user_id, name, amount, periodicity, start_date, next_charge_str))
        
        cursor.execute("""
            INSERT INTO audit_log (user_id, action_type, details) 
            VALUES (%s, %s, %s)
        """, (user_id, 'CREATE_SUBSCRIPTION', f'Создана подписка: {name}'))
        
        conn.commit()
        
        return render_template('add_subscription.html', 
                             success=f'Подписка "{name}" добавлена!',
                             username=session['username'])
        
    except Exception as e:
        conn.rollback()
        return render_template('add_subscription.html', 
                             error=str(e),
                             username=session['username'])
    finally:
        cursor.close()
        conn.close()

@app.route('/edit-subscription/<int:subscription_id>', methods=['GET', 'POST'])
def edit_subscription(subscription_id):
    #Редактирование подписки
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    
    conn = get_db_connection()
    cursor = conn.cursor(cursor_factory=RealDictCursor)
    
    try:
        if request.method == 'GET':
            cursor.execute("""
                SELECT id, name, amount, periodicity, start_date, next_charge_date
                FROM subscriptions 
                WHERE id = %s AND user_id = %s AND is_active = TRUE
            """, (subscription_id, user_id))
            
            subscription = cursor.fetchone()
            
            if not subscription:
                return redirect(url_for('subscriptions'))
            
            return render_template('edit_subscription.html', 
                                 subscription=subscription,
                                 username=session['username'])
        
        # POST запрос
        name = request.form['name']
        amount = request.form['amount']
        periodicity = request.form['periodicity']
        next_charge_date = request.form['next_charge_date']
        
        cursor.execute("""
            UPDATE subscriptions 
            SET name = %s, amount = %s, periodicity = %s, 
                next_charge_date = %s, updated_at = CURRENT_TIMESTAMP 
            WHERE id = %s AND user_id = %s
        """, (name, float(amount), periodicity, next_charge_date, subscription_id, user_id))
        
        cursor.execute("""
            INSERT INTO audit_log (user_id, action_type, subscription_id, details) 
            VALUES (%s, %s, %s, %s)
        """, (user_id, 'UPDATE_SUBSCRIPTION', subscription_id, f'Обновлена подписка: {name}'))
        
        conn.commit()
        
        return redirect(url_for('subscriptions'))
        
    except Exception as e:
        conn.rollback()
        return render_template('edit_subscription.html', 
                             error=str(e),
                             username=session['username'],
                             subscription={'id': subscription_id})
    finally:
        cursor.close()
        conn.close()

@app.route('/delete-subscription/<int:subscription_id>')
def delete_subscription(subscription_id):
    #Удаление подписки
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user_id = session['user_id']
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("UPDATE subscriptions SET is_active = FALSE WHERE id = %s AND user_id = %s", 
                      (subscription_id, user_id))
        
        cursor.execute("""
            INSERT INTO audit_log (user_id, action_type, subscription_id, details) 
            VALUES (%s, %s, %s, %s)
        """, (user_id, 'DELETE_SUBSCRIPTION', subscription_id, 'Подписка удалена'))
        
        conn.commit()
        
        return redirect(url_for('subscriptions'))
        
    except Exception as e:
        conn.rollback()
        return redirect(url_for('subscriptions'))
    finally:
        cursor.close()
        conn.close()

@app.route('/logout')
def logout():
    #Выход из системы
    session.clear()
    return render_template('index.html')

# ЗАПУСК ПРИЛОЖЕНИЯ

if __name__ == '__main__':
    print("Запуск мигратора...")
    
    migrator = MigrationManager(DB_CONFIG)
    
    if migrator.run_migrations():
        print("Миграции успешно выполнены")
        print("Запуск Flask приложения...")
        app.run(debug=True, host='0.0.0.0', port=5000)
    else:
        print("ОШИБКА: Миграции не выполнены")
        print("Приложение не будет запущено")
        import sys
        sys.exit(1)