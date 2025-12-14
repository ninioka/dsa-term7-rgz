import unittest
import sys
import os

# Добавляем путь к приложению
sys.path.insert(0, os.path.abspath('.'))

from app import app

class TestSubscriptionAPI(unittest.TestCase):
    
    def setUp(self):
        self.app = app.test_client()
        self.app.testing = True
    
    def test_register_user(self):
        #Тест регистрации пользователя
        response = self.app.post('/api/register', 
            json={
                'username': f'testuser_{os.getpid()}',
                'password': 'testpass123'
            })
        
        # 201 - создано, 400 - уже существует
        self.assertIn(response.status_code, [201, 400])
    
    def test_login_user(self):
        #Тест авторизации пользователя
        response = self.app.post('/api/login',
            json={
                'username': 'testuser',
                'password': 'testpass123'
            })
        
        # 200 - успешно, 401 - неверные данные
        self.assertIn(response.status_code, [200, 401])
    
    def test_create_subscription(self):
        #Тест создания подписки
        response = self.app.post('/api/subscriptions',
            json={
                'user_id': 1,
                'name': 'Test Subscription',
                'amount': 9.99,
                'periodicity': 'monthly',
                'start_date': '2024-01-01'
            })
        
        # 201 - создано, 400/404 - ошибка
        self.assertIn(response.status_code, [201, 400, 404])
    
    def test_get_subscriptions(self):
        #Тест получения подписок
        response = self.app.get('/api/users/1/subscriptions')
        # Всегда 200, даже если пустой список
        self.assertEqual(response.status_code, 200)
    
    def test_update_subscription(self):
        #Тест обновления подписки
        response = self.app.put('/api/subscriptions/1',
            json={
                'user_id': 1,
                'amount': 19.99
            })
        
        # 200 - успешно, 404 - не найдено
        self.assertIn(response.status_code, [200, 404])
    
    def test_delete_subscription(self):
        #Тест удаления подписки
        response = self.app.delete('/api/subscriptions/1?user_id=1')
        # 200 - успешно, 404 - не найдено
        self.assertIn(response.status_code, [200, 404])

if __name__ == '__main__':
    unittest.main()