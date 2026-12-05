# AGENTS.md — TikTok Pulse

Инструкции и карта кодовой базы для агентов (включая OpenCode), работающих в
репозитории **TikTok Pulse** — форке открытой базы `narezany/MargyT` v2.4.1.
Автор форка — `pushistoe`; атрибуция базы и `narezany` сохраняется.

## 1. Инварианты и правила работы

1. **Приоритет №1 — плавность и стабильность**: никаких новых фич и редизайнов, пока базовая сборка не работает без фризов ленты/плеера, лишней нагрузки на главный поток (UI thread) и утечек памяти.
2. **Строго одна задача на шаг**: не смешивай в одном изменении оптимизацию, ребрендинг, серверную часть и новые функции.
3. **Неприкосновенность базовых функций**:
   - спуфинг региона (`Region`);
   - вырезание рекламы (`Feed.advert`, `SponsorBlock`);
   - сохранение без водяных знаков (`Download*`, `Watermark`);
   - звук и управление плеером (`Sound`, `PlayerTools`, `TitleSound`);
   - палитра / `--accent` (`Accent`, `Palette`, `AppearanceColors`, `MaterialAccents`, `Heart`);
   - бейджи и градиенты (`Badge`, `Badges`, `TabBadges`, `Looks`, `Gradient`, `Frames`).
4. **Лицензии и атрибуция**: никогда не изменять и не удалять `LICENSE`, `ADDITIONAL-TERMS.md` и атрибуцию автора (`narezany`). Не использовать закрытые исходники.
5. **Дизайн-ориентир (на последующие этапы)**: основной визуал держать чистым и собранным; маскот с кошкодевочкой и пресет в честь `@narezany` (тилкайо-кошкодевочка) оформлять только как отдельный пресет или пасхалку.
6. **Проверка после каждого шага**: запускай `git status -sb` и релевантные клиентские/build-тесты из `tests/`.

---

## 2. Карта архитектуры

### Сборка и патчер APK (Python)
- `build.sh` — обёртка запуска (`exec python3 -m margyt "$@"`), требует universal APK TikTok (`arm64-v8a`, `nodpi`), JDK и Python 3; инструменты кэшируются в `tools/`.
- `margyt/` (23 модуля `.py`):
  - `margyt/__main__.py` — CLI сборки APK и выдачи бейджей (`--badge`).
  - `margyt/build.py` — оркестратор пайплайна: манифест → accent → dex → иконки → ресурсы → выходной APK.
  - `margyt/axml.py`, `margyt/arsc.py`, `margyt/apkzip.py`, `margyt/manifest.py` — бинарный XML, `resources.arsc`, zip-пересборка с выравниванием, `AndroidManifest.xml`.
  - `margyt/dexpatch.py`, `margyt/dexcache.py`, `margyt/delta.py` — байткод-патчи, параллельный кэш dex, дельта-формат `.mpatch`.
  - `margyt/accent.py`, `margyt/palette.py`, `margyt/nightly.py`, `margyt/prerecolour.py` — акцентные цвета, темы и предварительная перекраска анимаций.
  - `margyt/icon.py`, `margyt/png.py`, `margyt/vector.py`, `margyt/resadd.py`, `margyt/widget.py`, `margyt/artwork.py` — иконки, PNG/векторные drawable, ресурсы и виджеты.
  - `margyt/toolchain.py`, `margyt/grant.py`, `margyt/plugin.py` — инструменты сборки, выдача бейджей (`badges.json`), упаковка плагинов `.mtp`.

### Android-патчер (Kotlin)
- `patcher/` — приложение «TikTok Pulse Патчер»:
  - `patcher/core/.../Patch.kt`, `Cli.kt` — движок применения `.mpatch`.
  - `patcher/app/.../work/` (`Engine.kt`, `News.kt`, `Notify.kt`, `WorkService.kt`) — скачивание, патчинг, уведомления.
  - `patcher/app/.../data/` и `ui/` — каталог релизов, настройки, Compose-экраны (`MainActivity`, `Home`, `ModScreen`, `Settings`, `Shelf`, `Theme`, `Bits`).

### Инжектируемый код мода (Java)
- `inject/java/` — 249 `.java` файлов (226 в корне `cat/narezany/margyt/`, остальные в подпакетах `plugin/` и `textanim/`):
  - **Старт и жизненный цикл**: `MargyProvider`, `Margy`, `Watch`, `SettingsRow`, `Launcher`.
  - **Лента и фильтры**: `Feed`, `FeedBlacklist`, `FeedDates`, `FeedRail`, `Tags`, `SimpleFeed`, `Repost`, `RepostPurge`, `Comments`/`Comment*`.
  - **Плеер, видео и звук**: `PlayerTools`, `GlassVideo`, `GlassShader`, `LiveGlass`, `Sound`, `SponsorBlock`, `MediaQueue`, `TitleSound`, `Seekbar`, `WavySeek`, `VideoStats`, `VideoActions`.
  - **Регион, реклама, загрузки**: `Region`, `Feed.advert`, `SponsorBlock`, `Download*`, `Watermark`.
  - **Палитра и перекраска**: `Accent`, `Palette`, `AppearanceColors`, `MaterialAccents`, `MaterialSeeds`, `LikeColors`, `Heart`, `RecolourCache`, `Baked`.
  - **Бейджи, имена и градиенты**: `Badge`, `Badges`, `TabBadges`, `TabCount`, `Looks`, `Gradient`, `Frames`, `Emblem`, `ChatFolders`.
  - **UI и покадровая отрисовка**: `MotionBlur`, `Motion`, `MotionCues`, `NavBar`, `BottomChrome`, `Panel`, `Screen`, `Dim`, `Md3`, `Sliced`, `Corners`, `PinkButtons`, `Particles*`, `Plexus*`, `Glass*`.
  - **Сеть, I/O и рефлексия**: `Net`, `LiteNet`, `NativeRead`, `NativeJson`, `NativeBio`, `Diary`, `CrashReports`, `Updater`, `Backup`, `AccountAppearance`, `MediaFiles`.
  - **Плагины**: `Plugins`, `Plugin*`, `MargyPlugin`, `ScriptPlugins`, `TtcuzPlugin`, `plugin/`.

### Тесты и фикстуры
- `tests/` — модули `test_*.py` + фикстуры (`tests/fixture/`, `tests/data/fixture.apk`, `tests/make_fixture.sh`):
  - Клиентские runtime-тесты (`test_*_runtime.py`): компилируют фрагменты Java через `javac` против тестовых даблов (`android_doubles.py`, `animation_doubles.py`, `heart_doubles.py`).
  - Build/tooling тесты: `test_margyt.py`, `test_dexcache.py`, `test_palette_parity.py`, `test_secondary_accent_runtime.py`.
  - Серверные тесты (`test_mc_server.py`, `test_dep_server.py`, `test_server_silly.py`, `test_admin_mod.py`, `test_margyai.py`, `test_chatter.py`, `test_margychat_badge.py`, `test_panel_guard.py`).

---

## 3. Карта hot-path и зон риска производительности

- **Покадровые слушатели (`OnPreDrawListener` / `Choreographer` / `postInvalidateOnAnimation`)**: присутствуют в ~34 файлах (`OnPreDrawListener` в 16), в т.ч. `MotionBlur.java`, `NavBar.java`, `TabBadges.java`, `Dim.java`, `DateOverlay.java`, `LikeColors.java`, `BurnEye.java`.
- **Фильтрация ленты и рефлексия**: `Feed.java`, `NativeRead.java`, `FeedBlacklist.java`, `FeedDates.java`, `Tags.java`.
- **Bitmap / Color / перекраска**: `Accent.java`, `Palette.java`, `RecolourCache.java`, `AvatarShape.java`, `Avatars.java`.
- **Статические ссылки на `View`/`Context`/`Activity`**:
  - `NavBar.bars` (`static View[]`, переиспользуется между кадрами — проверять очистку);
  - `Ghost.shown` (`static Activity`), `WavySeek.original` (`static Drawable`), `Streaks.timerContext` (`static Context`), кэши `Bitmap` (`Loading.probe`, `LockArt`, `NativeRepostVisual.fallback`, `Screamer.cat`).
- **Синхронный I/O на UI-потоке**: `Badges.start()` (`Net.read`), `Badges.picture()` при промахе кэша, часть путей дискового кэша `Accent`.

---

## 4. Команды проверки

```bash
# Статус рабочей ветки
git status -sb

# Полный набор тестов: 354 теста, 1 skip; в окружении без cryptography/Pillow
# падают только 3 серверных теста (это ограничение окружения)
python3 -B -m unittest discover -s tests

# Пример точечного прогона
python3 -B -m unittest tests.test_palette_parity tests.test_nav_plan_runtime tests.test_feed_features_runtime
```
