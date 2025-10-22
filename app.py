#!/usr/bin/env python3  # Указывает системе запускать как скрипт Python 3

from flask import Flask, render_template, request, jsonify, send_file
import os
from scanner import FileScanner
from analyzer import DuplicateAnalyzer
from exporter import ResultExporter
import threading  # Модуль для параллельного запуска задач (потоки)

app = Flask(__name__)  # Создание экземпляра веб-приложения Flask

current_results = {}  # Хранит результаты поиска дубликатов (группы)
current_files_data = {}  # Хранит всю информацию о найденных файлах
scan_progress = {'current': 0, 'total': 0, 'status': ''}  # Отслеживает прогресс сканирования

class ScanThread(threading.Thread):  # Класс отдельного потока для сканирования
    def __init__(self, primary, additional, mode, method=None):
        threading.Thread.__init__(self)  # Инициализация базового класса потока

        self.primary = primary  # Основная папка
        self.additional = additional or []  # Список дополнительных папок
        self.directories = [primary] + self.additional  # Все папки одной строкой
        self.mode = mode  # Режим работы (1,2,3)
        self.method = method  # Метод сравнения для поиска схожих кадров
        self.results = None  # Результаты поиска (пока нет)
        self.files_data = None  # Данные о файлах (пока нет)

    def run(self):  # Основная функция потока, запускается при start()
        global current_results, current_files_data, scan_progress  # Даем доступ к глобальным переменным
        try:
            # Сканирование файлов
            scan_progress['status'] = 'Сканирование файлов...'
            scanner = FileScanner()  # Создать экземпляр сканера
            files_data = scanner.scan_directories(self.directories)  # Получить данные обо всех фото
            if not files_data:  # Если файлов не найдено
                scan_progress['status'] = 'Файлы не найдены'
                return  # Остановить поток
            self.files_data = files_data  # Сохраняем результат сканирования
            scan_progress['total'] = len(files_data)  # Записываем общее количество файлов

            analyzer = DuplicateAnalyzer()  # Создаём анализатор дубликатов
            if self.mode == '1':  # Если выбран режим точных копий
                scan_progress['status'] = 'Поиск точных копий...'
                self.results = analyzer.find_exact_duplicates(files_data)  # Поиск по хешу
            elif self.mode == '2':  # Если выбран режим поиска по содержанию (RAW ↔ JPEG)
                scan_progress['status'] = 'Поиск дублей по содержанию...'
                self.results = analyzer.find_content_duplicates(files_data)  # Поиск пар
            else:  # Если выбран режим поиска похожих кадров (серийная съемка)
                scan_progress['status'] = f'Поиск схожих кадров ({self.method})...'
                self.results = analyzer.find_similar_duplicates(files_data, self.method)
            current_results = self.results  # Запоминаем результаты в глобальную переменную
            current_files_data = self.files_data  # Запоминаем инфу о файлах
            scan_progress['status'] = 'Завершено'  # Отмечаем завершение
        except Exception as e:  # Если есть ошибка – отмечаем её
            scan_progress['status'] = f'Ошибка: {str(e)}'

@app.route('/')  # Корневая страница (главная)
def index():
    return render_template('index.html')  # Отдаёт HTML шаблон интерфейса

@app.route('/api/scan', methods=['POST'])  # API-запрос на запуск сканирования
def start_scan():
    global scan_progress  # Даем доступ к глобальной переменной прогресса
    data = request.json or {}  # Получаем данные из запроса в формате JSON
    # Извлекаем параметры сканирования из запроса
    primary = data.get('primary', '').strip()  # Основная папка
    additional = data.get('additional', []) or []  # Дополнительные папки
    mode = data.get('mode', '1')  # Режим работы
    method = data.get('method', 'combined')  # Метод сравнения фото
    if not primary:  # Если основная папка не указана
        return jsonify({'error': 'Не указана основная папка для сканирования'}), 400
    # Проверяем существование основной и дополнительных папок
    if not os.path.exists(primary):
        return jsonify({'error': f'Основная папка не найдена: {primary}'}), 400
    for p in additional:
        if not os.path.exists(p):
            return jsonify({'error': f'Дополнительная папка не найдена: {p}'}), 400
    # Сброс прогресса (новый запуск)
    scan_progress = {'current': 0, 'total': 0, 'status': 'Запуск...'}
    # Запуск сканирования в отдельном потоке
    scan_thread = ScanThread(primary, additional, mode, method)
    scan_thread.start()  # Запуск потока
    return jsonify({'message': 'Сканирование запущено'})  # Подтверждение для клиента

@app.route('/api/progress')  # API для получения прогресса сканирования
def get_progress():
    return jsonify(scan_progress)  # Возвращает текущий статус и счетчики

@app.route('/api/results')  # API для получения результатов поиска
def get_results():
    global current_results, current_files_data  # Даем доступ к глобальным переменным
    if not current_results:  # Если результатов нет
        return jsonify({'error': 'Результаты не найдены'}), 404
    # Формируем данные для отображения клиенту
    results_data = []
    for group_id, file_ids in current_results.items():  # Каждый найденный набор дубликатов
        group_files = []
        for i, file_id in enumerate(file_ids):  # Каждый файл из группы
            file_info = current_files_data[file_id]  # Берёт инфу об этом файле
            group_files.append({
                'id': file_id,
                'path': file_info['path'],
                'name': file_info['name'],
                'format': file_info['format'],
                'resolution': f"{file_info['resolution'][0]}x{file_info['resolution'][1]}",
                'size': file_info['size'],
                'role': 'original' if i == 0 else 'duplicate',  # Первый — оригинал
                'keep': i == 0  # По умолчанию сохраняем оригинал
            })
        results_data.append({
            'group_id': group_id,
            'files': group_files
        })
    return jsonify({'results': results_data})  # Возвращаем клиенту все группы

@app.route('/api/browse')  # API для выбора папки (браузер файлов)
def browse_directory():
    path = request.args.get('path', '')  # Получаем путь из запроса
    if not path or not os.path.exists(path):
        # Если путь не указан — возвращаем корневые диски/директории
        if os.name == 'nt':  # Windows
            import string
            drives = []
            for drive in string.ascii_uppercase:
                drive_path = f"{drive}:\\"
                if os.path.exists(drive_path):
                    drives.append({'name': drive_path, 'path': drive_path, 'type': 'directory'})
            return jsonify({'path': 'Компьютер', 'items': drives})
        else:  # Linux/Mac
            root_items = []
            for item in os.listdir('/'):
                item_path = os.path.join('/', item)
                if os.path.isdir(item_path) and os.access(item_path, os.R_OK):
                    root_items.append({
                        'name': item,
                        'path': item_path,
                        'type': 'directory'
                    })
            return jsonify({'path': '/', 'items': root_items})
    items = []
    try:
        for item in os.listdir(path):  # Сканируем текущую директорию
            item_path = os.path.join(path, item)
            if os.path.isdir(item_path) and os.access(item_path, os.R_OK):
                items.append({
                    'name': item,
                    'path': item_path,
                    'type': 'directory'
                })
    except PermissionError:
        return jsonify({'error': 'Нет доступа к папке'}), 403
    items.sort(key=lambda x: x['name'])  # Сортируем по названию
    return jsonify({'path': path, 'items': items})  # Возвращаем список директорий

@app.route('/api/export', methods=['POST'])  # API для экспорта результатов (CSV, скрипт удаления)
def export_results():
    global current_results, current_files_data  # Даем доступ к глобальным переменным
    if not current_results:
        return jsonify({'error': 'Нет результатов для экспорта'}), 404
    data = request.json
    export_type = data.get('type', 'csv')  # Тип экспорта: csv или script
    files_to_remove = data.get('files_to_remove', [])
    try:
        exporter = ResultExporter()  # Экземпляр класса экспорта
        if export_type == 'csv':
            # Экспорт в одну строку CSV
            csv_content = exporter.export_to_csv(current_results, current_files_data)
            return jsonify({
                'type': 'csv',
                'content': csv_content,
                'filename': f'duplicates_report.csv'
            })
        else:
            # Генерация bash-скрипта для удаления дубликатов
            script_content = exporter.generate_cleanup_script(current_results, current_files_data, files_to_remove)
            return jsonify({
                'type': 'script',
                'content': script_content,
                'filename': f'remove_duplicates.sh'
            })
    except Exception as e:
        return jsonify({'error': f'Ошибка экспорта: {str(e)}'}), 500

@app.route('/api/preview/')  # API для показа информации о выбранном файле
def get_file_preview(file_id):
    global current_files_data
    if file_id not in current_files_data:
        return jsonify({'error': 'Файл не найден'}), 404
    file_info = current_files_data[file_id]
    file_path = file_info['path']
    # Здесь можно добавить генерацию превью (иконка, миниатюра)
    # Пока возвращаем инфу о файле без превью
    return jsonify({
        'path': file_path,
        'name': file_info['name'],
        'format': file_info['format'],
        'resolution': f"{file_info['resolution'][0]}x{file_info['resolution'][1]}",
        'size': file_info['size'],
        'has_preview': False  # Указывает, что превью временно отсутствует
    })

if __name__ == '__main__':  # Точка входа при запуске напрямую
    app.run(debug=True, host='0.0.0.0', port=5000)  # Запуск Flask-сервера на любом интерфейсе, порт 5000
