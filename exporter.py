import csv
from datetime import datetime
import io  # Работа с потоками в памяти (строки и байты)

class ResultExporter:
    def __init__(self):
        # Формируем метку времени для названий файлов экспорта
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    def export_to_csv(self, results, files_data):
        """
        Экспорт результатов в CSV строку с BOM и английскими типами групп
        """
        output = io.StringIO()  # Создаем поток для записи текста в памяти
        writer = csv.writer(output)  # Создаем CSV-запись в этот поток

        # Записываем заголовок CSV-файла
        writer.writerow([
            'Group_ID', 'File_Path', 'File_Name', 'Format',
            'Resolution', 'Size_Bytes', 'Modified_Date', 'Role', 'Group_Type'
        ])

        group_id = 0  # Счетчик групп дубликатов
        for group_key, file_ids in results.items():
            group_id += 1  # Увеличиваем номер группы
            group_type = self._determine_group_type(group_key)  # Определяем тип группы

            for i, file_id in enumerate(file_ids):
                file_info = files_data[file_id]
                role = 'original' if i == 0 else 'duplicate'  # Первый файл - оригинал, остальные - дубликаты

                # Записываем строку с информацией о файле
                writer.writerow([
                    group_id,
                    file_info['path'],
                    file_info['name'],
                    file_info['format'],
                    f"{file_info['resolution'][0]}x{file_info['resolution'][1]}",
                    file_info['size'],
                    file_info['modified'],
                    role,
                    group_type
                ])

        # Добавляем BOM (метка порядка байтов) для корректного распознавания UTF-8 в Excel
        csv_bytes = '\ufeff' + output.getvalue()
        return csv_bytes  # Возвращаем строку CSV с BOM

    def generate_cleanup_script(self, results, files_data, files_to_remove):
        """
        Генерация скрипта для очистки дубликатов (bash script)
        """
        script_content = "#!/bin/bash\n"
        script_content += "# Duplicate removal script\n"
        script_content += "# WARNING: Review before running!\n\n"  # Предупреждение пользователю

        for file_id in files_to_remove:
            if file_id in files_data:
                file_path = files_data[file_id]['path']
                # Команды удаления файлов закомментированы для безопасности
                script_content += f"# rm \"{file_path}\"\n"

        return script_content  # Возвращаем текст скрипта

    def export_results(self, results, files_data):
        """
        Экспорт результатов в CSV файл с BOM (сохранение на диск)
        """
        output_file = f"duplicates_report_{self.timestamp}.csv"  # Имя файла с временной меткой

        with open(output_file, 'w', newline='', encoding='utf-8-sig') as csvfile:
            writer = csv.writer(csvfile)
            # Заголовок CSV файла
            writer.writerow([
                'Group_ID', 'File_Path', 'File_Name', 'Format',
                'Resolution', 'Size_Bytes', 'Modified_Date', 'Role', 'Group_Type'
            ])

            group_id = 0
            for group_key, file_ids in results.items():
                group_id += 1
                group_type = self._determine_group_type(group_key)
                for i, file_id in enumerate(file_ids):
                    file_info = files_data[file_id]
                    role = 'original' if i == 0 else 'duplicate'
                    writer.writerow([
                        group_id,
                        file_info['path'],
                        file_info['name'],
                        file_info['format'],
                        f"{file_info['resolution'][0]}x{file_info['resolution'][1]}",
                        file_info['size'],
                        file_info['modified'],
                        role,
                        group_type
                    ])

        return output_file  # Возвращаем имя созданного файла

    def _determine_group_type(self, group_key):
        """
        Определение типа группы по ключу (возвращает короткое английское имя)
        """
        if isinstance(group_key, str):
            if group_key.startswith('pair_'):
                return 'Content'  # Дубли по содержимому (RAW+JPEG)
            if group_key.startswith('group_'):
                return 'Scene'    # Схожие кадры (серийные снимки)
        return 'Exact'          # Точные копии (байт-в-байт)
