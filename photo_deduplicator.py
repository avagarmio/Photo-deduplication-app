#!/usr/bin/env python3
"""
Консольное приложение для поиска дубликатов фотографий
"""

import os
import sys
from pathlib import Path
from scanner import FileScanner
from analyzer import DuplicateAnalyzer
from exporter import ResultExporter


def main():
    print("=== Фотоархив: Поиск дубликатов ===\n")

    # 1. Выбор основной папки
    primary = input("Введите путь к основной папке для сканирования: ").strip()
    if not primary:
        print("Не указана основная папка!")
        return
    if not os.path.exists(primary):
        print(f"Ошибка: Папка '{primary}' не существует!")
        return

    # 2. Дополнительные папки (опционально)
    additional_input = input("Введите дополнительные папки через запятую (или нажмите Enter): ").strip()
    additional = []
    if additional_input:
        additional = [p.strip() for p in additional_input.split(',') if p.strip()]
        for directory in additional:
            if not os.path.exists(directory):
                print(f"Ошибка: Дополнительная папка '{directory}' не существует!")
                return

    # 3. Выбор режима работы
    print("\nВыберите режим работы:")
    print("1 - Точные копии (байт-в-байт)")
    print("2 - Дубли по содержанию (RAW ↔ JPEG)")
    print("3 - Схожие кадры (серийная съемка)")

    mode = input("Введите номер режима (1-3): ").strip()
    if mode not in ['1', '2', '3']:
        print("Ошибка: Неверный выбор режима!")
        return

    # 4. Выбор метода сравнения только для режима 3
    method = None
    if mode == '3':
        print("\nВыберите метод сравнения:")
        print("1 - dHash (менее надежный для схожих кадров)")
        print("2 - pHash (менее надежный для схожих кадров)")
        print("3 - aHash (менее надежный для схожих кадров)")
        print("4 - Гистограмма")
        print("5 - Структурное сравнение (SSIM)")
        print("6 - Комбинированный метод (рекомендуется)")

        method_choice = input("Введите номер метода: ").strip()

        method_map = {
            '1': 'dhash',
            '2': 'phash',
            '3': 'ahash',
            '4': 'histogram',
            '5': 'simm',
            '6': 'combined'
        }

        method = method_map.get(method_choice)
        if not method:
            print("Ошибка: Неверный выбор метода!")
            return

    # 5. Сканирование файлов
    print(f"\nСканирование файлов в основной папке: {primary}")
    if additional:
        print(f"и дополнительных: {additional}")

    scanner = FileScanner()
    files_data = scanner.scan_directories([primary] + additional)

    if not files_data:
        print("Не найдено файлов для анализа!")
        return

    print(f"Найдено {len(files_data)} файлов")

    # 6. Анализ дубликатов
    print("\nНачало анализа дубликатов...")
    analyzer = DuplicateAnalyzer()

    if mode == '1':
        results = analyzer.find_exact_duplicates(files_data)
    elif mode == '2':
        results = analyzer.find_content_duplicates(files_data)
    else:  # mode == '3'
        results = analyzer.find_similar_duplicates(files_data, method)

    # 7. Экспорт результатов
    if results:
        exporter = ResultExporter()
        exporter.export_results(results, files_data)
        print("\nАнализ завершен! Результаты экспортированы.")
    else:
        print("\nДубликаты не найдены!")


if __name__ == "__main__":
    main()
