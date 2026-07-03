import time

from flask import Flask, render_template, request, jsonify
import json
import os
import sys
import subprocess
import platform
from datetime import datetime
import logging
from logging.handlers import TimedRotatingFileHandler


# ---------- Функция для получения пути к ресурсам (для PyInstaller) ----------
def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


# ---------- Инициализация Flask с правильными путями ----------
template_dir = resource_path('templates')
static_dir = resource_path('static')
app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)

# ---------- Логгер ----------
LOG_DIR = "logs"
if not os.path.exists(LOG_DIR):
    os.makedirs(LOG_DIR)

logger = logging.getLogger("app_logger")
logger.setLevel(logging.INFO)
log_file = os.path.join(LOG_DIR, "app.log")
handler = TimedRotatingFileHandler(log_file, when="midnight", interval=1, backupCount=30)
handler.setLevel(logging.INFO)
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
handler.setFormatter(formatter)
logger.addHandler(handler)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(formatter)
logger.addHandler(console_handler)

# ---------- Конфигурация ----------
CONFIG_FILE = "config.json"
BACKUP_DIR = "backups"
DEFAULT_AREAS_FILE = "areas.json"

areas_file_path = None


@app.route('/shutdown', methods=['POST'])
def shutdown():
    logger.info("Получен запрос на завершение приложения")

    def shutdown_server():
        time.sleep(0.5)
        os._exit(0)  # принудительно завершаем процесс

    threading.Thread(target=shutdown_server).start()
    return jsonify({'success': True, 'message': 'Сервер завершает работу'})


def normalize_path_for_json(path):
    """Заменяет обратные слеши на прямые для корректного JSON"""
    return path.replace('\\', '/')

def load_config():
    global areas_file_path
    logger.info("Загрузка конфигурации...")
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                areas_file_path = config.get('areas_file')
                if areas_file_path:
                    # Приводим к абсолютному пути, если он относительный
                    if not os.path.isabs(areas_file_path):
                        areas_file_path = os.path.join(os.getcwd(), areas_file_path)
                    logger.info(f"Загружен путь к areas.json: {areas_file_path}")
                else:
                    logger.warning("В config.json не указан 'areas_file', используем по умолчанию.")
                    areas_file_path = os.path.join(os.getcwd(), DEFAULT_AREAS_FILE)
        except json.JSONDecodeError:
            # Если JSON сломан из-за обратных слешей, пробуем исправить
            logger.warning("Ошибка парсинга config JSON, пытаемся заменить слеш")
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    content = f.read()
                    # Заменяем все обратные слеши на прямые (делаем валидный JSON)
                    content = content.replace('\\', '/')
                    config = json.loads(content)
                    areas_file_path = config.get('areas_file')
                    if areas_file_path:
                        if not os.path.isabs(areas_file_path):
                            areas_file_path = os.path.join(os.getcwd(), areas_file_path)
                        logger.info(f"Исправленный путь: {areas_file_path}")
                    else:
                        areas_file_path = os.path.join(os.getcwd(), DEFAULT_AREAS_FILE)
            except Exception as e2:
                logger.error(f"Не удалось исправить JSON: {e2}")
                areas_file_path = os.path.join(os.getcwd(), DEFAULT_AREAS_FILE)
        except Exception as e:
            logger.error(f"Ошибка чтения config.json: {e}")
            areas_file_path = os.path.join(os.getcwd(), DEFAULT_AREAS_FILE)
    else:
        # Создаём config с путём по умолчанию (с прямыми слешами)
        default_path = normalize_path_for_json(os.path.join(os.getcwd(), DEFAULT_AREAS_FILE))
        config = {'areas_file': default_path}
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info(f"Создан config.json с путём по умолчанию: {default_path}")
            areas_file_path = default_path
        except Exception as e:
            logger.error(f"Ошибка создания config.json: {e}")
            areas_file_path = default_path

def save_config(areas_path):
    global areas_file_path
    try:
        # Нормализуем путь для JSON (заменяем \ на /)
        normalized_path = normalize_path_for_json(areas_path)
        config = {'areas_file': normalized_path}
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        areas_file_path = areas_path  # сохраняем оригинальный путь (с системным разделителем)
        logger.info(f"Конфиг обновлён: {normalized_path}")
        return True
    except Exception as e:
        logger.error(f"Ошибка сохранения config.json: {e}")
        return False


def load_areas():
    global areas_file_path
    # Всегда перечитываем config перед загрузкой данных
    load_config()
    if os.path.exists(areas_file_path):
        try:
            with open(areas_file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                logger.info(f"Загружено {len(data)} участков из {areas_file_path}")
                return data
        except Exception as e:
            logger.error(f"Ошибка чтения {areas_file_path}: {e}")
            return []
    else:
        logger.warning(f"Файл {areas_file_path} не найден, создаём пустой.")
        save_areas([])
        return []


def save_areas(areas_data):
    global areas_file_path
    # Всегда перечитываем config перед сохранением
    load_config()
    try:
        with open(areas_file_path, 'w', encoding='utf-8') as f:
            json.dump(areas_data, f, indent=2, ensure_ascii=False)
        logger.info(f"Данные сохранены в {areas_file_path} (всего {len(areas_data)} участков)")
        create_backup(areas_data)
        return True
    except Exception as e:
        logger.error(f"Ошибка сохранения {areas_file_path}: {e}")
        return False


def create_backup(areas_data):
    try:
        if not os.path.exists(BACKUP_DIR):
            os.makedirs(BACKUP_DIR)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        backup_filename = f"areas_{timestamp}.json"
        backup_path = os.path.join(BACKUP_DIR, backup_filename)
        with open(backup_path, 'w', encoding='utf-8') as f:
            json.dump(areas_data, f, indent=2, ensure_ascii=False)
        logger.info(f"Бэкап создан: {backup_path}")
        return True
    except Exception as e:
        logger.error(f"Ошибка создания бэкапа: {e}")
        return False


# Инициализация
load_config()
areas = load_areas()
logger.info("Приложение запущено")


# ---------- Маршруты ----------
@app.route('/')
def index():
    return render_template('map.html', areas=json.dumps(areas, ensure_ascii=False),
                           areas_file=areas_file_path)


@app.route('/save', methods=['POST'])
def save():
    global areas
    try:
        data = request.get_json()
        logger.info(f"Получен запрос на сохранение: {data.get('name')}")
        new_area = {
            'id': len(areas) + 1,
            'year': data.get('year'),
            'coordinates': data.get('coordinates'),
            'link': data.get('link'),
            'name': data.get('name', f'Участок {len(areas) + 1}')
        }
        areas.append(new_area)
        if save_areas(areas):
            logger.info(f"Участок '{new_area['name']}' (ID {new_area['id']}) сохранён")
            return jsonify({'success': True, 'id': new_area['id']})
        else:
            logger.error("Ошибка сохранения файла")
            return jsonify({'success': False, 'error': 'Ошибка сохранения файла'})
    except Exception as e:
        logger.error(f"Ошибка сохранения: {e}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/delete_area', methods=['POST'])
def delete_area():
    global areas
    try:
        data = request.get_json()
        area_id = data.get('id')
        logger.info(f"Запрос на удаление участка ID {area_id}")
        deleted_name = next((a['name'] for a in areas if a['id'] == area_id), f"ID {area_id}")
        areas = [a for a in areas if a['id'] != area_id]
        if save_areas(areas):
            logger.info(f"Участок '{deleted_name}' удалён")
            return jsonify({'success': True})
        else:
            logger.error("Ошибка сохранения файла при удалении")
            return jsonify({'success': False, 'error': 'Ошибка сохранения файла'})
    except Exception as e:
        logger.error(f"Ошибка удаления: {e}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/open_path', methods=['POST'])
def open_path():
    try:
        data = request.get_json()
        path = data.get('path')
        logger.info(f"Запрос на открытие пути: {path}")
        if path.startswith('file://'):
            path = path[7:]
        path = path.replace('/', '\\')
        if not os.path.exists(path):
            path = os.path.dirname(path)
            if not os.path.exists(path):
                logger.warning(f"Путь не существует: {path}")
                return jsonify({'success': False, 'error': 'Путь не существует'})
        if platform.system() == 'Windows':
            os.startfile(path)
        elif platform.system() == 'Darwin':
            subprocess.run(['open', path])
        else:
            subprocess.run(['xdg-open', path])
        logger.info(f"Путь открыт: {path}")
        return jsonify({'success': True})
    except Exception as e:
        logger.error(f"Ошибка открытия пути: {e}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/get_config', methods=['GET'])
def get_config():
    return jsonify({'areas_file': areas_file_path})


# ---------- Запуск ----------
def open_browser():
    import webbrowser
    webbrowser.open('http://127.0.0.1:5000')


if __name__ == '__main__':
    # Открываем браузер автоматически через 1 секунду
    import threading

    threading.Timer(1.0, open_browser).start()

    # Запускаем сервер (без debug и reloader, чтобы не открывалась вторая вкладка)
    app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)
