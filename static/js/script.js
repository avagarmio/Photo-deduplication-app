// Глобальные переменные
let primaryFolder = '';
let additionalFolders = [];
let currentResults = null;
let browseMode = 'primary'; // 'primary' или 'additional'

// Инициализация
document.addEventListener('DOMContentLoaded', function() {
    initializeEventListeners();
    updateMethodVisibility();
    updateSelectedFoldersDisplay();
});

function initializeEventListeners() {
    // Выбор режима работы
    document.getElementById('modeSelect').addEventListener('change', updateMethodVisibility);

    // Кнопки выбора папки
    document.getElementById('browsePrimaryBtn').addEventListener('click', () => openFileBrowser('primary'));
    document.getElementById('browseAddBtn').addEventListener('click', () => openFileBrowser('additional'));

    // Кнопка сканирования
    document.getElementById('scanBtn').addEventListener('click', startScan);

    // Кнопки экспорта
    document.getElementById('exportCsvBtn').addEventListener('click', () => exportResults('csv'));
    document.getElementById('exportScriptBtn').addEventListener('click', () => exportResults('script'));

    // Модальное окно
    document.querySelector('.close').addEventListener('click', closeFileBrowser);
    document.getElementById('cancelBrowseBtn').addEventListener('click', closeFileBrowser);
    document.getElementById('selectFolderBtn').addEventListener('click', selectCurrentFolder);
    document.getElementById('browserBack').addEventListener('click', navigateBrowserBack);

    // Закрытие модального окна по клику вне его
    window.addEventListener('click', function(event) {
        const modal = document.getElementById('fileBrowserModal');
        if (event.target === modal) {
            closeFileBrowser();
        }
    });
}

function updateMethodVisibility() {
    const mode = document.getElementById('modeSelect').value;
    const methodGroup = document.getElementById('methodGroup');
    methodGroup.style.display = mode === '3' ? 'block' : 'none';
}

function openFileBrowser(mode = 'primary') {
    browseMode = mode;
    const modal = document.getElementById('fileBrowserModal');
    modal.style.display = 'block';
    loadBrowserContent();
}

function closeFileBrowser() {
    const modal = document.getElementById('fileBrowserModal');
    modal.style.display = 'none';
}

function loadBrowserContent(path = '') {
    fetch(`/api/browse?path=${encodeURIComponent(path)}`)
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                alert(data.error);
                return;
            }

            const browserContent = document.getElementById('browserContent');
            const currentPath = document.getElementById('currentPath');

            currentPath.textContent = data.path;
            browserContent.innerHTML = '';

            if (data.items) {
                data.items.forEach(item => {
                    const itemElement = document.createElement('div');
                    itemElement.className = `browser-item ${item.type}`;
                    itemElement.innerHTML = `
                        <span class="item-name">${item.name}</span>
                    `;
                    itemElement.addEventListener('click', () => {
                        // Разрешаем переход как в директории, так и в диски (type = 'drive' на некоторых системах)
                        if (item.type === 'directory' || item.type === 'drive') {
                            loadBrowserContent(item.path);
                        }
                    });

                    browserContent.appendChild(itemElement);
                });
            }
        })
        .catch(error => {
            console.error('Error loading browser content:', error);
            alert('Ошибка загрузки содержимого папки');
        });
}

function navigateBrowserBack() {
    const currentPath = document.getElementById('currentPath').textContent;
    // для Windows пути вида "C:\", обработаем аккуратно
    if (currentPath === 'Компьютер' || currentPath === '/') {
        loadBrowserContent('');
        return;
    }
    const sep = currentPath.includes('\\') ? '\\' : '/';
    const parts = currentPath.split(sep);
    parts.pop();
    const parentPath = parts.join(sep) || (sep === '\\' ? `${parts[0]}\\` : '/');
    loadBrowserContent(parentPath);
}

function selectCurrentFolder() {
    const path = document.getElementById('currentPath').textContent;
    if (!path) return;

    if (browseMode === 'primary') {
        primaryFolder = path;
    } else {
        if (!additionalFolders.includes(path) && path !== primaryFolder) {
            additionalFolders.push(path);
        }
    }
    updateSelectedFoldersDisplay();
    closeFileBrowser();
}

function updateSelectedFoldersDisplay() {
    const primaryContainer = document.getElementById('selectedPrimary');
    const container = document.getElementById('selectedFolders');

    primaryContainer.innerHTML = '';
    container.innerHTML = '';

    if (primaryFolder) {
        const primaryElement = document.createElement('div');
        primaryElement.className = 'folder-item';
        primaryElement.innerHTML = `
            <span class="path">${primaryFolder}</span>
            <span class="remove" onclick="clearPrimary()">×</span>
        `;
        primaryContainer.appendChild(primaryElement);
    } else {
        primaryContainer.innerHTML = `<div class="empty-state" style="padding:6px;">Не выбрана</div>`;
    }

    additionalFolders.forEach(folder => {
        const folderElement = document.createElement('div');
        folderElement.className = 'folder-item';
        folderElement.innerHTML = `
            <span class="path">${folder}</span>
            <span class="remove" onclick="removeAdditionalFolder('${folder}')">×</span>
        `;
        container.appendChild(folderElement);
    });
}

function removeAdditionalFolder(folder) {
    additionalFolders = additionalFolders.filter(f => f !== folder);
    updateSelectedFoldersDisplay();
}

function clearPrimary() {
    primaryFolder = '';
    updateSelectedFoldersDisplay();
}

function startScan() {
    if (!primaryFolder) {
        alert('Выберите основную папку для сканирования');
        return;
    }

    const mode = document.getElementById('modeSelect').value;
    const method = mode === '3' ? document.getElementById('methodSelect').value : null;

    // Показать прогресс
    const progressSection = document.getElementById('progressSection');
    progressSection.style.display = 'block';
    updateProgress(0, 0, 'Запуск...');

    // Запуск сканирования
    fetch('/api/scan', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            primary: primaryFolder,
            additional: additionalFolders,
            mode: mode,
            method: method
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.error) {
            alert(data.error);
            return;
        }

        // Запуск опроса прогресса
        pollProgress();
    })
    .catch(error => {
        console.error('Error starting scan:', error);
        alert('Ошибка запуска сканирования');
    });
}

function pollProgress() {
    const interval = setInterval(() => {
        fetch('/api/progress')
            .then(response => response.json())
            .then(progress => {
                updateProgress(progress.current, progress.total, progress.status);

                if (progress.status === 'Завершено' || progress.status.startsWith('Ошибка')) {
                    clearInterval(interval);
                    if (progress.status === 'Завершено') {
                        loadResults();
                    }
                }
            })
            .catch(error => {
                console.error('Error polling progress:', error);
                clearInterval(interval);
            });
    }, 1000);
}

function updateProgress(current, total, status) {
    const progressBar = document.getElementById('progressBar');
    const progressStatus = document.getElementById('progressStatus');
    const progressText = document.getElementById('progressText');

    progressStatus.textContent = status;
    progressText.textContent = total > 0 ? `${current}/${total}` : '';

    if (total > 0) {
        const percentage = (current / total) * 100;
        progressBar.style.width = `${percentage}%`;
    } else {
        progressBar.style.width = `0%`;
    }
}

function loadResults() {
    fetch('/api/results')
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                alert(data.error);
                return;
            }

            currentResults = data.results;
            displayResults(data.results);
            document.getElementById('exportSection').style.display = 'block';
        })
        .catch(error => {
            console.error('Error loading results:', error);
            alert('Ошибка загрузки результатов');
        });
}

function displayResults(results) {
    const container = document.getElementById('resultsContainer');

    if (!results || results.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <p>Дубликаты не найдены</p>
            </div>
        `;
        return;
    }

    let html = '';
    results.forEach(group => {
        html += `
            <div class="group-item">
                <div class="group-header" onclick="toggleGroup(this)">
                    <span>Группа ${group.group_id}</span>
                    <span>${group.files.length} файлов</span>
                </div>
                <div class="group-content" style="display: none;">
                    ${group.files.map(file => `
                        <div class="file-item ${file.role === 'original' ? 'original' : ''}">
                            <input type="checkbox" class="file-checkbox"
                                   ${file.keep ? 'checked' : ''}
                                   onchange="toggleFileKeep('${group.group_id}', ${file.id}, this.checked)"
                                   ${file.role === 'original' ? 'disabled' : ''}>
                            <div class="file-info">
                                <div class="file-name">${file.name}</div>
                                <div class="file-details">
                                    ${file.format} • ${file.resolution} • ${formatFileSize(file.size)}
                                </div>
                            </div>
                            <span class="file-role ${file.role === 'original' ? 'role-original' : 'role-duplicate'}">
                                ${file.role === 'original' ? 'Оригинал' : 'Дубликат'}
                            </span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    });

    container.innerHTML = html;
}

function toggleGroup(header) {
    const content = header.nextElementSibling;
    content.style.display = content.style.display === 'none' ? 'block' : 'none';
}

function toggleFileKeep(groupId, fileId, keep) {
    if (!currentResults) return;

    const group = currentResults.find(g => g.group_id === groupId);
    if (group) {
        const file = group.files.find(f => f.id === fileId);
        if (file) {
            file.keep = keep;
        }
    }
}

function formatFileSize(bytes) {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

function exportResults(type) {
    if (!currentResults) {
        alert('Нет результатов для экспорта');
        return;
    }

    // Собираем файлы для удаления
    const filesToRemove = [];
    currentResults.forEach(group => {
        group.files.forEach(file => {
            if (file.role === 'duplicate' && !file.keep) {
                filesToRemove.push(file.id);
            }
        });
    });

    fetch('/api/export', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            type: type,
            files_to_remove: filesToRemove
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.error) {
            alert(data.error);
            return;
        }

        // Создаем и скачиваем файл
        const blob = new Blob([data.content], { type: 'text/plain' });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = data.filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
    })
    .catch(error => {
        console.error('Error exporting results:', error);
        alert('Ошибка экспорта');
    });
}
