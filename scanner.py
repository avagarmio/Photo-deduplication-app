import os

from pathlib import Path

from PIL import Image, ImageOps  # Импорт библиотек для обработки изображений (Pillow)
import PIL.ExifTags  # Импорт словаря имён EXIF-тегов из Pillow

from datetime import datetime  # Импорт для работы с датой и временем

import exifread  # Импорт библиотеки для чтения EXIF-метаданных (особенно RAW)

class FileScanner:  # Объявление класса для сканирования файлов

    def __init__(self):  # Конструктор класса
        # Расширяем список поддерживаемых форматов изображений
        self.supported_formats = {
            '.jpg', '.jpeg', '.png', '.tiff', '.tif',
            '.nef', '.cr2', '.arw', '.dng', '.webp',
            '.bmp', '.heic', '.heif'
        }

    def scan_directories(self, directories):  # Метод для рекурсивного сканирования папок
        """Рекурсивное сканирование папок и сбор информации о файлах"""
        files_data = {}  # Словарь для хранения информации обо всех файлах
        for directory in directories:  # Перебираем каждую директорию из списка
            for root, dirs, files in os.walk(directory):  # Рекурсивно обходим все папки
                for file in files:  # Перебираем каждый файл в текущей папке
                    file_path = Path(root) / file  # Получаем полный путь к файлу
                    if file_path.suffix.lower() in self.supported_formats:  # Если расширение поддерживается
                        file_id = len(files_data)  # Уникальный идентификатор файла
                        file_info = self._get_file_info(file_path)  # Получаем всю информацию о файле
                        if file_info:  # Если получение информации прошло успешно
                            files_data[file_id] = file_info  # Сохраняем информацию в словарь
        return files_data  # Возвращаем собранные данные

    def _get_file_info(self, file_path):  # Вспомогательный метод для извлечения информации о конкретном файле
        """Получение базовой информации о файле с улучшенной обработкой EXIF"""
        try:
            stat = file_path.stat()  # Получаем общую информацию о файле (размер, дата изменения и т.д.)
            file_info = {
                'path': str(file_path),                     # Путь к файлу
                'name': file_path.name,                     # Имя файла
                'size': stat.st_size,                       # Размер в байтах
                'modified': stat.st_mtime,                  # Дата последнего изменения (timestamp)
                'format': file_path.suffix.lower(),         # Расширение файла (например, .jpg)
                'exif_data': {}                             # Пустой EXIF (заполним ниже)
            }

            # Получаем информацию об изображении и EXIF-данные через Pillow
            try:
                with Image.open(file_path) as img:  # Открываем изображение
                    file_info['resolution'] = img.size  # Размер изображения (ширина, высота)
                    file_info['mode'] = img.mode        # Режим цвета (RGB, L, и др.)

                    exif_data = {}
                    if hasattr(img, '_getexif') and img._getexif():  # Проверяем, есть ли EXIF
                        for tag, value in img._getexif().items():    # Перебираем все EXIF-теги
                            decoded = PIL.ExifTags.TAGS.get(tag, tag)  # Получаем имя тега
                            exif_data[decoded] = value  # Сохраняем в словарь
                    file_info['exif_data'] = exif_data  # Добавляем EXIF-данные в итоговый словарь

            except Exception as img_error:  # Обработка ошибок чтения картинки или EXIF
                print(f"Не удалось обработать изображение {file_path}: {img_error}")
                file_info['resolution'] = (0, 0)   # Если ошибка — задаём значения по умолчанию
                file_info['mode'] = 'unknown'      # Цветовой режим неизвестен

            # Получаем дату съёмки: приоритет — EXIF, иначе берём дату изменения
            file_info['date_taken'] = self._get_date_taken(file_path, stat.st_mtime)

            return file_info  # Возвращаем всю собранную информацию об изображении

        except Exception as e:  # Любые ошибки на этом уровне (например, проблемы с доступом)
            print(f"Ошибка получения информации о файле {file_path}: {e}")
            return None  # Если что-то пошло не так — возвращаем None

    def _get_date_taken(self, file_path, fallback_date):  # Метод для получения даты съёмки из EXIF
        """Извлечение даты съемки из EXIF данных с использованием exifread"""
        try:
            # Сначала пробуем через exifread — хорошо работает с RAW
            with open(file_path, 'rb') as f:
                tags = exifread.process_file(f, details=False)  # Читаем EXIF-теги

            # Перебираем разные возможные ключи для даты съёмки
            date_tags = ['EXIF DateTimeOriginal', 'Image DateTime', 'DateTime']
            for tag in date_tags:
                if tag in tags and tags[tag]:
                    date_str = str(tags[tag])
                    # Пробуем распарсить строку по стандартному EXIF-формату
                    if len(date_str) >= 19:
                        try:
                            return datetime.strptime(date_str[:19], "%Y:%m:%d %H:%M:%S").timestamp()
                        except ValueError:
                            # Если не получилось — пробуем другой формат
                            try:
                                return datetime.strptime(date_str[:19], "%Y-%m-%d %H:%M:%S").timestamp()
                            except ValueError:
                                continue

            # Если через exifread не получилось — пробуем через PIL
            try:
                with Image.open(file_path) as img:
                    if hasattr(img, '_getexif') and img._getexif():
                        exif_data = img._getexif()
                        # Стандартные номера EXIF-тегов для даты
                        date_tags_pil = [36867, 306, 36868]  # DateTimeOriginal, DateTime, DateTimeDigitized
                        for tag in date_tags_pil:
                            if tag in exif_data and exif_data[tag]:
                                date_str = exif_data[tag]
                                if isinstance(date_str, str) and len(date_str) >= 19:
                                    try:
                                        return datetime.strptime(date_str[:19], "%Y:%m:%d %H:%M:%S").timestamp()
                                    except ValueError:
                                        continue
            except:
                pass

        except Exception as e:
            print(f"Ошибка парсинга даты EXIF для {file_path}: {e}")

        return fallback_date  # Если не удалось найти дату, возвращаем базовую (дату изменения файла)
