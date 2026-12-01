# ClutchCS2 Web — Мобильная веб-версия статистики CS2

Полноценный адаптивный веб-клиент и сервер синхронизации для десктопного приложения **ClutchCS2 (v1.8.0)**.
Открывается на смартфоне через браузер (поддерживается установка как PWA на главный экран) и показывает **только реальные данные** из вашей локальной SQLite-базы `%LocalAppData%\Clutch\clutch.db` — без фиктивных или тестовых цифр в production.

Репозиторий сайта: `https://github.com/daytepoigratvasphalt8-prog/ClutchCS2-wevsite`

---

## Архитектура системы

GitHub Pages — статический хостинг, он не может напрямую читать файл SQLite на вашем компьютере. Поэтому система состоит из трёх чётко разделённых частей:

```text
[Десктоп Windows: ClutchCS2 1.8.0]
   %LocalAppData%\Clutch\clutch.db (SQLite: Matches, Rounds, MatchPlayerStats, PlayerProfiles, Coach*)
                │
                │  1. Безопасная копия (sqlite3.backup, IsDemoData = 0)
                ▼
[sync-agent/clutch_sync.py]  ──(HTTPS + gzip + X-Sync-Key)──▶  [backend/ REST API (Python WSGI)]
   (--once / --watch / --export)                                  • Хранит реальные данные в SQLite
                                                                  • Портированы Cs2AnalyticsEngine,
                                                                    CoachEngine, ZoneClusterer (K-Means),
                                                                    PersonalTrainingEngine, AiCoachOrchestrator
                                                                  • Авторизация: PBKDF2-SHA256 + HS256 JWT
                                                                               ▲
                                                                               │ HTTPS JSON + Bearer Token
                                                                               │
                                                               [frontend/ Mobile-First PWA]
                                                                 GitHub Pages / браузер смартфона
```

Дополнительно backend поддерживает **Direct Read-Only режим** (`CLUTCH_DIRECT_DB_PATH`): если запустить сервер прямо на ПК с ClutchCS2 (например, через домашний Wi-Fi, Tailscale или Cloudflare Tunnel), он читает `%LocalAppData%\Clutch\clutch.db` напрямую в режиме `mode=ro` без промежуточной выгрузки.

---

## Реализованные разделы

1. **Dashboard** — профиль Steam / рейтинги Leetify (если синхронизированы), количество матчей, W/L/T, Win Rate, K/D, ADR, KAST, HS%, Rating, текущая серия побед, сравнение последних 5 vs предыдущих 5 матчей, блок «Что проседает», мини-график динамики и последние матчи.
2. **Матчи** — полная история с поиском, фильтрацией по карте и результату, сортировкой (Дата, K/D, ADR, KAST, HS%, Rating, Kills) и экраном детального разбора:
   - метрики матча, CT/T-разбор, пошаговая лента раундов (`Rounds`), полная таблица всех 10 игроков (`MatchPlayerStats`);
   - для матчей с `.dem`-событиями: оценка `CoachEngine`, находки (ошибки и удачные решения), клатчи, гранаты и **интерактивный Canvas-радар** с маршрутами (`CoachTracks`), точками убийств/смертей, гранатами и K-Means-зонами.
3. **Clutch Review** — агрегация **1v1, 1v2, 1v3, 1v4, 1v5** (попытки, победы, поражения, Win Rate %), фильтры по типу/исходу/карте и подробная история каждого клатча (`DoneWell`, `Mistakes`, `Improve`, длительность, пройденный путь в метрах, брошенные гранаты). Честно сообщает, если `.dem`-разборы ещё не загружены.
4. **Карты** — сильные и слабые карты, Win Rate, K/D и `Δ K/D` к среднему, ADR, KAST, HS%, разбор по сторонам **CT и T** по каждой карте, быстрый переход к матчам карты.
5. **Прогресс** — динамика за последние 10 / 20 / 50 / все матчи: интерактивные SVG-графики `K/D` (+ скользящее среднее 5), `ADR` (+ скользящее среднее 5), накопленного `Win Rate %`, таблица сравнения последних 5 матчей с предыдущими 5.
6. **Ошибки и рекомендации (Coach)** — три вкладки:
   - *Статистика (AiCoachOrchestrator)*: слабые места, повторяющиеся проблемы, дисбаланс сторон, тренды и мап-вето;
   - *Разбор .dem (CoachEngine + PersonalTrainingEngine)*: повторяющиеся и исправленные ошибки, персональные задания (от 3 проанализированных матчей), лента находок;
   - *Grenade Review*: оценка флешей, HE, Molotov и справка по смокам.
7. **Настройки / Синхронизация** — статус синхронизации, адрес API, ручная загрузка JSON-снапшота прямо с телефона и выход из аккаунта.

---

## Быстрое развёртывание (Production)

### Шаг 1. Загрузка на GitHub и публикация Frontend (GitHub Pages)

1. Распакуйте архив и запустите `push_to_github.bat` (или загрузите файлы в `https://github.com/daytepoigratvasphalt8-prog/ClutchCS2-wevsite`).
2. В GitHub откройте **Settings → Pages → Build and deployment → Source** и выберите **GitHub Actions**.
3. Workflow `.github/workflows/deploy-pages.yml` автоматически опубликует папку `frontend/` на:
   `https://daytepoigratvasphalt8-prog.github.io/ClutchCS2-wevsite/`

### Шаг 2. Развёртывание Backend API

#### Вариант A — Облако Render.com (рекомендуется для доступа с телефона из любой сети)
1. Зарегистрируйтесь на [render.com](https://render.com), нажмите **New → Blueprint** и выберите ваш репозиторий `ClutchCS2-wevsite` (файл `render.yaml` уже настроен).
2. Задайте секретные переменные окружения:
   - `CLUTCH_ADMIN_USER` — логин для входа с телефона (например, `player`)
   - `CLUTCH_ADMIN_PASSWORD` — надёжный пароль
   - `CLUTCH_SYNC_KEY` — длинная случайная строка (ключ синхронизации для вашего ПК)
3. После деплоя получите HTTPS-адрес вида `https://clutchcs2-web-api.onrender.com`.
4. (Опционально) Укажите этот адрес в `frontend/config.js` (`DEFAULT_API_URL`), чтобы не вводить его на телефоне вручную.

#### Вариант B — Свой VPS / Docker
```bash
cp backend/.env.example backend/.env
# Отредактируйте backend/.env: задайте CLUTCH_JWT_SECRET, CLUTCH_ADMIN_PASSWORD, CLUTCH_SYNC_KEY
docker compose up -d --build
```

#### Вариант C — Локально на ПК в Direct-режиме (без облака, по Wi-Fi или Tailscale)
```powershell
cd backend
pip install -r requirements.txt
python -m app.cli init-user --username player --password YOUR_PASSWORD
python -m app.cli serve --host 0.0.0.0 --port 8080 --direct-db "%LocalAppData%\Clutch\clutch.db" --frontend-dir "../frontend"
```
Откройте с телефона `http://<IP-вашего-ПК>:8080`.

---

## Подключение десктопного ClutchCS2

Никаких изменений в самом приложении ClutchCS2 не требуется (все модели и миграции сохраняются нетронутыми).

1. Перейдите в папку `sync-agent/`.
2. Скопируйте `sync_config.example.json` в `sync_config.json` (файл добавлен в `.gitignore` и не попадёт в GitHub).
3. Укажите URL вашего развёрнутого backend и `sync_key` (тот же, что `CLUTCH_SYNC_KEY` на сервере):
   ```json
   {
     "api_url": "https://clutchcs2-web-api.onrender.com",
     "sync_key": "ваш_длинный_секретный_ключ",
     "db_path": "%LocalAppData%\\Clutch\\clutch.db",
     "poll_interval_seconds": 15
   }
   ```
4. Запустите:
   - `run_sync_once.bat` — для разовой выгрузки текущей статистики;
   - `run_sync_watch.bat` — для постоянной фоновой синхронизации при каждом обновлении `clutch.db` (можно добавить ярлык в автозагрузку Windows или собрать `ClutchCS2Sync.exe` через `build_exe.bat`).
5. Для ручного переноса без агента выполните `python clutch_sync.py --export snapshot.json` и загрузите файл на вкладке **Настройки** прямо в браузере.

*Для разработчиков ClutchCS2*: в папке `desktop-integration/WebSyncService.cs` лежит готовый C#-класс для .NET 10, если захотите встроить кнопку отправки прямо в WPF-приложение.

---

## Безопасность

- В репозиторий **не добавлены** реальные пароли, JWT-секреты, токены и `clutch.db`.
- Пароли хранятся в хеше `PBKDF2-HMAC-SHA256` (200 000 итераций), `X-Sync-Key` — в `SHA-256`.
- Все запросы чтения данных и синхронизации фильтруют `IsDemoData = 0 AND Source != 3`, полностью исключая демонстрационные матчи из рабочей статистики.
