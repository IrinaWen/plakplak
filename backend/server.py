import json
import os
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
import urllib.request
import urllib.error

# 🔐 ВАРИАНТ 1: токен из переменной окружения (рекомендуется)
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')

# 🔐 ВАРИАНТ 2: токен напрямую (ТОЛЬКО для локального теста!)
# TELEGRAM_BOT_TOKEN = "8417938581:AAF1JcHSALi3U7SDtg7zmSHrj-TVj_4blC8"

def send_telegram_message(chat_id, text):
    if not chat_id or not TELEGRAM_BOT_TOKEN:
        print("⚠️ Нет TELEGRAM_BOT_TOKEN или chat_id — уведомление не отправлено")
        return False
    try:
        # ❗ УБРАТЬ пробелы в URL! Было: "https://api.telegram.org/bot  {TOKEN}"
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML"
        }
        data = urllib.parse.urlencode(payload).encode()
        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.getcode() == 200
    except urllib.error.URLError as e:
        print(f"❌ Ошибка сети Telegram: {e}")
        return False
    except Exception as e:
        print(f"❌ Ошибка отправки Telegram: {e}")
        return False

DATABASE_FILE = 'database.json'
DB = {
    'users': {},       # user_id -> { "role", "family_code", "telegram_chat_id" }
    'tasks': [],
    'rewards': []
}

def load_db():
    global DB
    if os.path.exists(DATABASE_FILE):
        try:
            with open(DATABASE_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
                DB['users'] = loaded.get('users', {})
                DB['tasks'] = loaded.get('tasks', [])
                DB['rewards'] = loaded.get('rewards', [])
        except Exception as e:
            print("⚠️ Ошибка загрузки БД:", e)

def save_db():
    try:
        with open(DATABASE_FILE, 'w', encoding='utf-8') as f:
            json.dump(DB, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("⚠️ Ошибка сохранения БД:", e)

def create_reward(family_code, task_title):
    reward = {
        'id': len(DB['rewards']) + 1,
        'family_code': family_code,
        'type': 'star',
        'reason': f'Выполнено: {task_title}',
        'created_at': datetime.now().isoformat()
    }
    DB['rewards'].append(reward)

def find_user_by_role_and_family(role, family_code):
    for user_id, user in DB['users'].items():
        if user.get('role') == role and user.get('family_code') == family_code:
            return user
    return None

class Handler(BaseHTTPRequestHandler):
    def _set_cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self._set_cors()
        self.end_headers()

    def _send_json(self, data, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self._set_cors()
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == '/':
            self._send_json({'status': 'ok', 'message': 'FamilySchedule MVP API'})
            return

        elif path == '/api/tasks':
            family_code = query.get('family_code', [None])[0]
            if not family_code:
                self._send_json({'ok': True, 'tasks': []})
                return
            tasks = [t for t in DB['tasks'] if t.get('family_code') == family_code]
            self._send_json({'ok': True, 'tasks': tasks})
            return

        elif path == '/api/rewards':
            family_code = query.get('family_code', [None])[0]
            if not family_code:
                self._send_json({'ok': True, 'rewards': []})
                return
            rewards = [r for r in DB['rewards'] if r.get('family_code') == family_code]
            self._send_json({'ok': True, 'rewards': rewards})
            return

        else:
            self._send_json({'error': 'Not found'}, 404)

    def do_POST(self):
        content_len = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_len).decode('utf-8') if content_len else '{}'
        try:
            data = json.loads(body)
        except:
            data = {}

        parsed = urlparse(self.path)
        path = parsed.path

        if path == '/api/family/join':
            user_id = data.get('user_id')
            role = data.get('role')
            family_code = data.get('family_code')
            telegram_chat_id = data.get('telegram_chat_id')

            if not user_id or role not in ('parent', 'child') or not family_code:
                self._send_json({'ok': False, 'error': 'Неверные данные'}, 400)
                return

            family_exists = any(
                u.get('family_code') == family_code for u in DB['users'].values()
            )

            if not family_exists:
                if role == 'child':
                    self._send_json({'ok': False, 'error': 'Семья не найдена'}, 404)
                    return

            DB['users'][user_id] = {
                'role': role,
                'family_code': family_code,
                'telegram_chat_id': telegram_chat_id
            }
            save_db()
            self._send_json({'ok': True})
            return

        elif path == '/api/tasks/create':
            family_code = data.get('family_code')
            created_by = data.get('created_by')
            if not family_code or not created_by:
                self._send_json({'ok': False, 'error': 'Не хватает данных'}, 400)
                return

            user = DB['users'].get(created_by)
            if not user or user.get('role') != 'parent' or user.get('family_code') != family_code:
                self._send_json({'ok': False, 'error': 'Доступ запрещён'}, 403)
                return

            task = {
                'id': len(DB['tasks']) + 1,
                'title': data.get('title', 'Без названия'),
                'description': data.get('description', ''),
                'time': data.get('time', '12:00'),
                'date': data.get('date', datetime.now().date().isoformat()),
                'family_code': family_code,
                'created_by': created_by,
                'status': 'pending',
                'created_at': datetime.now().isoformat()
            }
            DB['tasks'].append(task)
            save_db()
            self._send_json({'ok': True, 'task': task})
            return

        elif '/api/tasks/' in path and path.endswith('/complete'):
            try:
                task_id = int(path.split('/')[3])
            except (ValueError, IndexError):
                self._send_json({'ok': False, 'error': 'Неверный ID задачи'}, 400)
                return

            task = next((t for t in DB['tasks'] if t.get('id') == task_id), None)
            if not task:
                self._send_json({'ok': False, 'error': 'Задача не найдена'}, 404)
                return

            task['status'] = 'waiting_confirmation'
            save_db()

            # 🔔 Уведомление родителю
            parent = find_user_by_role_and_family('parent', task['family_code'])
            if parent and parent.get('telegram_chat_id'):
                send_telegram_message(
                    parent['telegram_chat_id'],
                    f"🔔 <b>Новое задание на проверку!</b>\nРебёнок выполнил:\n<b>{task['title']}</b>\n\nЗайдите в FamilySchedule, чтобы подтвердить."
                )

            self._send_json({'ok': True})
            return

        elif '/api/tasks/' in path and path.endswith('/confirm'):
            try:
                task_id = int(path.split('/')[3])
            except (ValueError, IndexError):
                self._send_json({'ok': False, 'error': 'Неверный ID задачи'}, 400)
                return

            task = next((t for t in DB['tasks'] if t.get('id') == task_id), None)
            if not task:
                self._send_json({'ok': False, 'error': 'Задача не найдена'}, 404)
                return

            if task.get('status') != 'waiting_confirmation':
                self._send_json({'ok': False, 'error': 'Задача не ожидает подтверждения'}, 400)
                return

            task['status'] = 'completed'
            create_reward(task['family_code'], task['title'])
            save_db()

            # 🔔 Уведомление ребёнку
            child = find_user_by_role_and_family('child', task['family_code'])
            if child and child.get('telegram_chat_id'):
                send_telegram_message(
                    child['telegram_chat_id'],
                    f"🏆 <b>Отличная работа!</b>\nРодитель подтвердил задачу:\n<b>{task['title']}</b>\nВам начислена награда! 💫"
                )

            self._send_json({'ok': True})
            return

        else:
            self._send_json({'error': 'Not found'}, 404)

def run():
    load_db()
    # Если токен не задан — предупредим
    if not TELEGRAM_BOT_TOKEN:
        print("⚠️ TELEGRAM_BOT_TOKEN не задан — уведомления не будут работать")
    else:
        print("✅ Telegram-уведомления включены")
    port = 5000
    server = HTTPServer(('', port), Handler)
    print(f"✅ Сервер запущен: http://127.0.0.1:{port}")
    print("📁 База: database.json")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n🛑 Сервер остановлен.")

if __name__ == '__main__':
    run()
