import hashlib
from collections import defaultdict
import cv2
import numpy as np
from PIL import Image
import imagehash
from skimage.metrics import structural_similarity as ssim
import exifread
import os
from datetime import datetime


class DuplicateAnalyzer:
    """Класс для анализа дублей изображений.

    Поддерживает три основных направления поиска дублей:
    - точные копии (по MD5 хешу файла);
    - RAW-JPEG пары (по имени и ключевым EXIF-тегам);
    - схожие кадры (серийная съёмка) разными методами (ahash/phash/dhash/гистограмма/SSIM/комбинированный).

    Предназначен для пакетной обработки словаря файлов с метаданными (files_data), где
    каждому файлу соответствует словарь с ключами вроде 'path', 'format', 'date_taken' и т.п.
    """

    def __init__(self):
        # results может использоваться для сохранения итогов между вызовами,
        # сейчас инициализируем пустым словарём.
        self.results = {}

    def find_exact_duplicates(self, files_data):
        """Поиск точных копий по хешу файла (MD5).

        Вход: files_data — словарь {file_id: {'path': ..., 'format': ..., ...}}
        Выход: словарь группированных по MD5 хешу файлов, у которых есть дубликаты.
        """
        print("Поиск точных копий...")
        # defaultdict(list) автоматически создаёт пустой список при обращении к новому ключу
        hash_groups = defaultdict(list)

        # Проходим по всем файлам и вычисляем MD5 для каждого файла
        for file_id, file_info in files_data.items():
            # _compute_file_hash читает файл блочно и возвращает hex-строку MD5
            file_hash = self._compute_file_hash(file_info['path'])
            # группируем идентификаторы файлов по значению MD5
            hash_groups[file_hash].append(file_id)

        # Возвращаем только те хеши, у которых больше одного файла (т.е. дубликаты)
        return {hash_val: files for hash_val, files in hash_groups.items() if len(files) > 1}

    def find_content_duplicates(self, files_data):
        """Поиск дублей по содержанию для RAW+JPEG пар на основе имени файла и EXIF.

        Подразумевается, что многие фотокамеры сохраняют одновременно RAW и JPEG с одним и тем же
        именем (или с близкими EXIF-параметрами). Этот метод пытается обнаружить пары таких файлов.
        """
        print("Поиск дублей по содержанию (RAW+JPEG) на основе EXIF...")

        # Разделяем входной словарь на RAW и JPEG для более целенаправленного сравнения
        raw_files = {}
        jpeg_files = {}

        for file_id, file_info in files_data.items():
            # format ожидается быть расширением файла (например, '.CR2' или '.jpg')
            ext = file_info['format'].lower()
            # Список распространённых RAW-расширений — можно расширить при необходимости
            if ext in ['.cr2', '.nef', '.arw', '.dng', '.raw']:
                raw_files[file_id] = file_info
            elif ext in ['.jpg', '.jpeg']:
                jpeg_files[file_id] = file_info

        # Логируем сколько файлов найдено в каждой категории — полезно для отладки
        print(f"Найдено RAW файлов: {len(raw_files)}, JPEG файлов: {len(jpeg_files)}")

        # Список найденных пар (raw_id, jpeg_id)
        pairs = []
        # Множество обработанных JPEG, чтобы не привязывать один JPEG к нескольким RAW
        processed_jpegs = set()

        # Для каждого RAW пытаемся найти соответствующий ему JPEG
        for raw_id, raw_info in raw_files.items():
            raw_path = raw_info['path']
            # Базовое имя файла без расширения — часто совпадает между RAW и JPG
            raw_name = os.path.splitext(os.path.basename(raw_path))[0]

            # Проходим по всем JPEG и ищем совпадение (останавливаясь при первом найденном)
            for jpeg_id, jpeg_info in jpeg_files.items():
                if jpeg_id in processed_jpegs:
                    # Если JPEG уже сопоставляли с каким-то RAW, пропускаем
                    continue

                jpeg_path = jpeg_info['path']
                jpeg_name = os.path.splitext(os.path.basename(jpeg_path))[0]

                # _is_raw_jpg_pair — вспомогательная функция, сравнивающая RAW и JPG
                if self._is_raw_jpg_pair(raw_path, jpeg_path, raw_name, jpeg_name):
                    pairs.append((raw_id, jpeg_id))
                    processed_jpegs.add(jpeg_id)
                    print(f"Найдена пара: {raw_name} -> {jpeg_name}")
                    # прерываем внутренний цикл, т.к. RAW уже сопоставлен
                    break

        # Переводим список пар в словарь групп для единообразного формата вывода
        groups = {}
        for i, (raw_id, jpeg_id) in enumerate(pairs):
            groups[f"pair_{i}"] = [raw_id, jpeg_id]

        print(f"Найдено пар RAW+JPEG: {len(pairs)}")
        return groups

    def _is_raw_jpg_pair(self, raw_path, jpg_path, raw_name, jpg_name):
        """Проверяет, соответствуют ли RAW и JPG одному снимку.

        Алгоритм:
        1) Быстрая проверка по имени файла (если совпадают — почти наверняка пара).
        2) Если имена разные, читаем EXIF для обоих файлов и сравниваем набор ключевых тегов
           (время съёмки, выдержка, диафрагма, ISO). Если они совпадают — считаем парой.
        3) В случае ошибки чтения EXIF или отсутствия файлов — считаем, что пара не найдена.
        """
        try:
            # Проверяем, что оба файла существуют на диске (защитный код)
            if not all(os.path.exists(p) for p in [raw_path, jpg_path]):
                return False

            # Сначала быстрая проверка по имени — экономит время и не требует чтения EXIF
            if raw_name == jpg_name:
                return True

            # Читаем EXIF с помощью библиотеки exifread — она работает как с RAW, так и с JPEG
            with open(raw_path, 'rb') as f1, open(jpg_path, 'rb') as f2:
                raw_tags = exifread.process_file(f1, details=False)
                jpg_tags = exifread.process_file(f2, details=False)

            # Набор ключевых тегов, которые обычно совпадают для одного кадра
            key_tags = ['EXIF DateTimeOriginal', 'EXIF ExposureTime',
                        'EXIF FNumber', 'EXIF ISOSpeedRatings']

            # Проверяем совпадение всех доступных ключевых тегов: если какой-то тег отсутствует
            # у одного из файлов, он просто пропускается (это позволяет быть робастным к разным форматам).
            return all(
                str(raw_tags.get(tag, '')) == str(jpg_tags.get(tag, ''))
                for tag in key_tags
                if str(raw_tags.get(tag, '')) and str(jpg_tags.get(tag, ''))
            )

        except Exception as e:
            # Любая ошибка при чтении EXIF или файлов не должна ломать обработку — логируем и
            # считаем, что пара не найдена.
            print(f"Ошибка проверки пары {raw_path} и {jpg_path}: {e}")
            return False

    def find_similar_duplicates(self, files_data, method):
        """Поиск схожих изображений (серийные кадры) с использованием указанного метода.

        Параметры:
        - files_data: словарь с описанием файлов (должен содержать 'date_taken' — datetime в секундах или datetime-объект)
        - method: строка: 'ahash', 'phash', 'dhash', 'histogram', 'simm', 'combined'

        Для метода 'combined' используется отдельная логика, объединяющая SSIM и гистограммы.
        """
        print(f"Поиск схожих кадров (метод: {method})...")

        # Получаем оптимальные пороги/параметры для выбранного метода
        params = self._get_similarity_params(method)
        print(f"Параметры: порог={params['threshold']}")

        # Для удобства работаем со списком (file_id, file_info) — упрощает индексацию
        file_list = list(files_data.items())

        # Создаём временные группы на основе EXIF даты съёмки — это ключевая эвристика
        # для поиска серийных кадров: кадры из одной серии обычно сделаны близко во времени.
        time_groups = self._group_by_shooting_time(file_list)
        print(f"Создано временных групп: {len(time_groups)}")

        # В зависимости от метода вызываем соответствующую функцию
        if method == 'combined':
            return self._find_similar_combined(file_list, time_groups, params)
        else:
            return self._find_similar_standard(file_list, time_groups, method, params)

    def _group_by_shooting_time(self, file_list):
        """Группировка файлов по времени съёмки из EXIF.

        Логика:
        - Берём каждый файл с указанной датой съёмки (date_taken).
        - Добавляем к текущей группе все файлы, у которых разница по времени <= 120 секунд.
        - Возвращаем список групп, где каждая группа содержит >1 файлов.

        Замечание: метод ожидает, что date_taken — это числовая метка времени (секунды) или
        объект datetime, с которым можно выполнять вычитание.
        """
        time_groups = []
        processed = set()

        for i, (file_id1, file_info1) in enumerate(file_list):
            if file_id1 in processed:
                continue

            current_time_group = [file_id1]
            time1 = file_info1.get('date_taken')

            # Если у файла нет метки времени — пропускаем его для этой эвристики
            if not time1:
                continue

            for j, (file_id2, file_info2) in enumerate(file_list[i + 1:], i + 1):
                if file_id2 in processed:
                    continue

                time2 = file_info2.get('date_taken')

                if not time2:
                    continue

                # Нормализуем типы: если date_taken — datetime, переводим в timestamp
                try:
                    # Если это объект datetime, получаем количество секунд (POSIX)
                    t1 = time1.timestamp() if isinstance(time1, datetime) else time1
                    t2 = time2.timestamp() if isinstance(time2, datetime) else time2
                except Exception:
                    # Если не получилось получить timestamp, просто пропускаем сравнение
                    continue

                # Группируем файлы, сделанные в пределах 120 секунд
                if abs(t1 - t2) <= 120:  # 120 секунд = 2 минуты
                    current_time_group.append(file_id2)
                    processed.add(file_id2)

            # Добавляем группу только если в ней больше одного файла
            if len(current_time_group) > 1:
                time_groups.append(current_time_group)
                processed.add(file_id1)

        return time_groups

    def _find_similar_standard(self, file_list, time_groups, method, params):
        """Стандартный поиск схожих изображений внутри временных групп.

        Для хеш-методов (ahash/phash/dhash) используются perceptual-хеши из imagehash;
        для histogram — сравнение гистограмм; для simm — SSIM между изображениями.
        """
        similar_groups = []
        processed = set()

        # Предварительно вычисляем сигнатуры для всех файлов (экономит повторные чтения диска)
        file_signatures = {}
        for file_id, file_info in file_list:
            signature = self._compute_signature(file_info['path'], method, params)
            if signature is not None:
                file_signatures[file_id] = signature

        # Проходим по временным группам и сравниваем файлы попарно
        for time_group in time_groups:
            if len(time_group) < 2:
                continue

            for i in range(len(time_group)):
                file_id1 = time_group[i]
                # Пропускаем уже включённые в найденную группу файлы
                if file_id1 in processed or file_id1 not in file_signatures:
                    continue

                current_group = [file_id1]
                sig1 = file_signatures[file_id1]

                for j in range(i + 1, len(time_group)):
                    file_id2 = time_group[j]
                    if file_id2 in processed or file_id2 not in file_signatures:
                        continue

                    sig2 = file_signatures[file_id2]

                    # _compare_signatures реализует сравнение в зависимости от метода
                    if self._compare_signatures(sig1, sig2, method, params['threshold']):
                        current_group.append(file_id2)
                        processed.add(file_id2)

                if len(current_group) > 1:
                    similar_groups.append(current_group)
                    processed.add(file_id1)

        # Возвращаем словарь групп в удобном формате
        return {f"group_{i}": group for i, group in enumerate(similar_groups)}

    def _find_similar_combined(self, file_list, time_groups, params):
        """Комбинированный поиск внутри временных групп: SSIM + гистограмма.

        Здесь для каждой пары внутри временной группы выполняется более тяжёлое сравнение:
        - предварительная загрузка и нормализация изображений;
        - вычисление SSIM (структурного сходства);
        - вычисление корреляции гистограмм HSV;
        - объединение оценок в взвешенную сумму и сравнение с порогом.
        """
        print("Использование комбинированного метода (SSIM + гистограмма)...")

        similar_groups = []
        processed = set()

        # Важно: file_list — список кортежей (file_id, file_info). В предыдущей функции мы
        # работали с тем же представлением; тут требуется получать путь по file_list[i][1]['path'].
        for time_group in time_groups:
            if len(time_group) < 2:
                continue

            for i in range(len(time_group)):
                file_id1 = time_group[i]
                if file_id1 in processed:
                    continue

                current_group = [file_id1]
                # Получаем путь первого файла; обращаем внимание на структуру file_list
                path1 = file_list[file_id1][1]['path']

                for j in range(i + 1, len(time_group)):
                    file_id2 = time_group[j]
                    if file_id2 in processed:
                        continue

                    path2 = file_list[file_id2][1]['path']

                    # Комбинированное сравнение (SSIM + гистограмма)
                    if self._compare_combined(path1, path2, params['threshold']):
                        current_group.append(file_id2)
                        processed.add(file_id2)

                if len(current_group) > 1:
                    similar_groups.append(current_group)
                    processed.add(file_id1)

        return {f"group_{i}": group for i, group in enumerate(similar_groups)}

    def _compare_combined(self, path1, path2, threshold):
        """Выполняет комбинированное сравнение двух файлов: SSIM + гистограмма.

        Возвращает True, если комбинированная оценка >= threshold.
        """
        try:
            # Загружаем и приводим изображения к единому виду
            img1 = self._load_and_preprocess_image(path1)
            img2 = self._load_and_preprocess_image(path2)

            if img1 is None or img2 is None:
                return False

            # SSIM даёт значение в диапазоне [-1, 1] (в библиотеке skimage обычно [-1,1] или [0,1]),
            # в нашей функции _compute_ssim мы нормализуем в [0,1]
            ssim_score = self._compute_ssim(img1, img2)

            # Гистограммная схожесть нормализуется в [0,1] в _compute_histogram_similarity
            hist_score = self._compute_histogram_similarity(img1, img2)

            # Объединяем оценки взвешенно — веса 0.6 и 0.4 эмпирически подобраны
            combined_score = 0.6 * ssim_score + 0.4 * hist_score

            return combined_score >= threshold

        except Exception as e:
            print(f"Ошибка комбинированного сравнения: {e}")
            return False

    def _compute_ssim(self, img1, img2):
        """Вычисление SSIM между двумя OpenCV-изображениями (BGR numpy arrays).

        Особенности реализации:
        - Приводим изображения к минимальному общему размеру (чтобы избежать искажений при resize).
        - Переводим в grayscale — SSIM лучше работает на яркостном канале.
        - Используем win_size=7 — размер окна для вычисления локального SSIM; увеличение даёт
          более гладкую и устойчивую оценку, но требует, чтобы изображение было не слишком маленьким.
        - Возвращаем значение в диапазоне [0,1] (минимум 0, максимум 1).
        """
        try:
            # Приводим к одному размеру — берём минимальные ширину и высоту
            min_height = min(img1.shape[0], img2.shape[0])
            min_width = min(img1.shape[1], img2.shape[1])

            img1_resized = cv2.resize(img1, (min_width, min_height))
            img2_resized = cv2.resize(img2, (min_width, min_height))

            # Конвертируем в grayscale для SSIM
            img1_gray = cv2.cvtColor(img1_resized, cv2.COLOR_BGR2GRAY)
            img2_gray = cv2.cvtColor(img2_resized, cv2.COLOR_BGR2GRAY)

            # ssim из skimage возвращает кортеж (score, full_map) если full=True
            score, _ = ssim(img1_gray, img2_gray, full=True, win_size=7)
            # Защита: ограничиваем значение в [0,1]
            return max(0, min(1, score))

        except Exception as e:
            print(f"Ошибка вычисления SSIM: {e}")
            return 0

    def _compute_histogram_similarity(self, img1, img2):
        """Вычисление схожести гистограмм между двумя изображениями.

        Реализация:
        - Конвертируем в HSV и считаем двумерные гистограммы для каналов H и S
        - Нормализуем гистограммы и сравниваем корреляцией (cv2.HISTCMP_CORREL)
        - Приводим значение корреляции к диапазону [0,1] через линейное преобразование
          (т.к. cv2.compareHist с CORREL возвращает значения в диапазоне [-1,1]).
        """
        try:
            min_height = min(img1.shape[0], img2.shape[0])
            min_width = min(img1.shape[1], img2.shape[1])

            img1_resized = cv2.resize(img1, (min_width, min_height))
            img2_resized = cv2.resize(img2, (min_width, min_height))

            # Переводим в HSV — цветовой тон и насыщенность важнее для восприятия сцены
            img1_hsv = cv2.cvtColor(img1_resized, cv2.COLOR_BGR2HSV)
            img2_hsv = cv2.cvtColor(img2_resized, cv2.COLOR_BGR2HSV)

            # Вычисление 2D-гистограмм по каналам H и S (50 и 60 бинов)
            hist1 = cv2.calcHist([img1_hsv], [0, 1], None, [50, 60], [0, 180, 0, 256])
            hist2 = cv2.calcHist([img2_hsv], [0, 1], None, [50, 60], [0, 180, 0, 256])

            # Нормализация важна, чтобы сравнение было инвариантно к размеру изображения
            cv2.normalize(hist1, hist1, 0, 1, cv2.NORM_MINMAX)
            cv2.normalize(hist2, hist2, 0, 1, cv2.NORM_MINMAX)

            # Сравниваем гистограммы методом корреляции — результат в [-1,1]
            similarity = cv2.compareHist(hist1, hist2, cv2.HISTCMP_CORREL)
            # Приводим в [0,1]
            return max(0, min(1, (similarity + 1) / 2))

        except Exception as e:
            print(f"Ошибка вычисления гистограммы: {e}")
            return 0

    def _load_and_preprocess_image(self, image_path):
        """Загружает изображение через PIL и подготавливает его для сравнения.

        Преобразования:
        - Открытие через PIL позволяет корректнее работать с RAW и разными цветовыми пространствами;
        - Приведение к RGB (если требуется) и затем в BGR для совместимости с OpenCV;
        - Ресайз до стандартного размера (400x400) для ускорения и унификации вычислений.
        """
        try:
            # Открываем изображение в контекстном менеджере — файл закрывается автоматически
            with Image.open(image_path) as pil_img:
                # Если изображение не в RGB — приводим его (например, некоторые RAW могут иметь другое представление)
                if pil_img.mode != 'RGB':
                    pil_img = pil_img.convert('RGB')
                img = np.array(pil_img)
                # Конвертируем из формата PIL (RGB) в OpenCV (BGR)
                img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)

            # Стандартный размер для сравнения — фиксируем ради воспроизводимости
            standard_size = (400, 400)
            img = cv2.resize(img, standard_size)

            return img

        except Exception as e:
            print(f"Ошибка загрузки изображения {image_path}: {e}")
            return None

    def _get_similarity_params(self, method):
        """Возвращает рекомендованные значения порога для разных методов сравнения.

        Значения подобраны эмпирически и могут не подходить для всех наборов данных.
        """
        params = {
            'ahash': {'threshold': 0.80},  # Перцепционный average hash
            'phash': {'threshold': 0.82},  # Перцепционный pHash (чаще надёжнее)
            'dhash': {'threshold': 0.78},  # dHash — разницы по градиентам
            'histogram': {'threshold': 0.75},  # Гистограммы — чувствительны к цвету
            'simm': {'threshold': 0.65},  # SSIM — сравнивает структуру/яркость
            'combined': {'threshold': 0.60}  # Комбинированный метод обычно гибче
        }

        # Возвращаем значение по умолчанию, если метод не распознан
        return params.get(method, {'threshold': 0.75})

    def _compute_signature(self, image_path, method, params):
        """Вычисление «сигнатуры» изображения в зависимости от метода.

        Для хешей возвращаем объект imagehash; для histogram — numpy-матрицу гистограммы;
        для simm — загруженное изображение (тк _compare_signatures вызовет _compute_ssim).
        """
        try:
            if method in ['ahash', 'phash', 'dhash']:
                return self._compute_hash(image_path, method)
            elif method == 'histogram':
                return self._compute_histogram_signature(image_path)
            elif method == 'simm':
                # Для simm возвращаем заранее загруженное и предобработанное изображение
                return self._load_and_preprocess_image(image_path)
        except Exception as e:
            print(f"Ошибка вычисления сигнатуры для {image_path}: {e}")
            return None

    def _compute_hash(self, image_path, method):
        """Вычисление перцепционного хеша через библиотеку imagehash.

        Возвращает объект imagehash (который можно вычитать друг из друга для получения Hamming distance).
        """
        try:
            with Image.open(image_path) as img:
                if img.mode != 'RGB':
                    img = img.convert('RGB')

                if method == 'ahash':
                    return imagehash.average_hash(img)
                elif method == 'phash':
                    return imagehash.phash(img)
                elif method == 'dhash':
                    return imagehash.dhash(img)
        except Exception as e:
            print(f"Ошибка вычисления хеша для {image_path}: {e}")
            return None

    def _compute_histogram_signature(self, image_path):
        """Вычисление гистограммы (3D по HSV) для изображения.

        Возвращает нормализованную гистограмму в виде numpy-матрицы.
        """
        try:
            img = self._load_and_preprocess_image(image_path)
            if img is None:
                return None

            # Конвертируем в HSV и считаем 3D-гистограмму с малым числом бинов (8x8x8)
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 8, 8], [0, 180, 0, 256, 0, 256])
            cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)

            return hist

        except Exception as e:
            print(f"Ошибка вычисления гистограммы для {image_path}: {e}")
            return None

    def _compare_signatures(self, sig1, sig2, method, threshold):
        """Сравнение двух сигнатур в зависимости от метода.

        Для hash-методов считаем Hamming distance и сравниваем с допуском, выведенным из threshold.
        Для histogram — используем сравнение гистограмм.
        Для simm — используем SSIM между изображениями (sig1 и sig2 уже содержат изображения).
        """
        if method in ['ahash', 'phash', 'dhash']:
            # Для imagehash объекты имеют .hash.size (общее число бит в хеше)
            max_distance = int((1 - threshold) * sig1.hash.size)
            # Оператор '-' у imagehash возвращает количество отличающихся битов (Hamming distance)
            distance = sig1 - sig2
            return distance <= max_distance

        elif method == 'histogram':
            # cv2.compareHist возвращает корреляцию/другие метрики; для CORREL выше — лучше
            similarity = cv2.compareHist(sig1, sig2, cv2.HISTCMP_CORREL)
            return similarity >= threshold

        elif method == 'simm':
            # В этом случае сигнатуры — это предобработанные изображения
            similarity = self._compute_ssim(sig1, sig2)
            return similarity >= threshold

        return False

    def _compute_file_hash(self, file_path, chunk_size=8192):
        """Вычисление MD5 хеша файла чтением блоками.

        Используется для поиска точных побайтовых копий — надёжный, но не выявляет похожие,
        но отличающиеся по метаданным/формату изображения.
        """
        hash_md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            # Читаем файл блоками, чтобы не загружать весь файл в память
            for chunk in iter(lambda: f.read(chunk_size), b""):
                hash_md5.update(chunk)
        return hash_md5.hexdigest()
