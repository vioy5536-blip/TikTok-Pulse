# TikTok Pulse — сервер

Серверная часть проекта: бейджи, каталог обновлений, панель и Telegram-бот.
Она обслуживает установленные сборки TikTok Pulse и остаётся совместимой с
открытой базой [MargyT](https://git.narez.xyz/narezany/MargyT).

Каталог собран из модулей, которые импортируют тесты и сборка. Переименование
пакетов, файлов и ключей окружения здесь не делается: на них завязаны уже
развёрнутые сервисы.

## Модули

| Файл | Назначение |
|---|---|
| `badges.py` | выдача и проверка бейджей, API для мода |
| `admin_mod.py` | админ-панель и модерация |
| `bot.py` | Telegram-бот: вход, справка, отчёты |
| `chatter.py` | болталка в группе |
| `margyai.py` | ИИ-помощник, см. [docs/helper-ai.md](../docs/helper-ai.md) |
| `margychat.py` | бейдж «Выжил в Margy Chat» |
| `mc.py` | доступ к Minecraft-серверу MargyCraft |
| `panel.py` | сессии админ-панели |
| `patcher.py` | выдача каталога патчеру |
| `sponsor.py` | поддержка проекта |
| `tiktok.py` | чтение публичных данных TikTok |
| `guard.py` | защита панели от подбора пароля |
| `icons/` | картинки бейджей |

`seed.py` и `badgectl` удалены: они не импортировались ни тестами, ни сборкой.

## Настройка

Возьмите переменные из `.env.example` и передайте их в окружение процесса
(systemd, Docker, `set -a; . ./.env`). Заполняйте только нужные.
Токен Telegram-бота кладётся в `server/bot.txt` (права `600`), ключ ИИ — в
`server/ai.key`, базы данных создаются рядом и не коммитятся.

## Запуск и проверка

Сервер рассчитан на Python 3 и SQLite. Секреты, ключи и базы данных лежат вне
репозитория и в него не коммитятся.

```bash
python3 -B -m unittest \
  tests.test_mc_server tests.test_dep_server tests.test_server_silly \
  tests.test_admin_mod tests.test_margyai tests.test_chatter \
  tests.test_margychat_badge tests.test_panel_guard
```

Часть серверных тестов требует пакет `cryptography`; без него падают только
эти тесты, сборка APK и клиентские тесты не затрагиваются.

## Что важно не менять

- Имена таблиц, cookie (`margyt`, `margyt_seen`) и префиксы ключей —
  совместимость с уже работающими базами и панелью.
- Формат ответов API бейджей: его читает установленный мод.
- Переменные окружения с префиксом `MARGYT_` — на них настроены боевые
  сервисы.
- `server/margyai_knowledge.md` — публичная справка для бота.

Публичные ссылки проекта: [канал](https://t.me/Pulse_TikTok),
[форум](https://t.me/pulseforumm),
[исходники](https://github.com/vioy5536-blip/TikTok-Pulse).
