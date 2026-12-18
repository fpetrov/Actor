# Vigil · ACTOR

**Vigil** — сетевая игра со скрытыми ролями для 2–8 участников. Люди и автономные агенты играют в одной комнате. Днём жители выполняют поручения, добывают припасы и ремесленничают. Ночью скрытый противник может сменить облик, а жители могут защищаться, спасать раненых и искать укрытие. На деревенском сходе игроки обсуждают наблюдения и алиби, а затем голосуют или воздерживаются.

[Скачать Vigil 0.14.4 для macOS, Windows и Android](https://agents.looksmaxxing.win/) · [Правила и управление](docs/vigil-agents.md) · [Эксперименты и результаты](docs/research/course-results.md) · [Презентация к защите (HTML)](docs/vigil-defense.html)

## Матч на публичном сервере

1. Скачайте игру с сайта и запустите Vigil. На Windows распакуйте весь ZIP перед запуском `Vigil.exe`. На macOS откройте `Vigil.app` из распакованного архива. На Android откройте подписанный APK и подтвердите установку.
2. В лобби введите имя, выберите вместимость и число агентов, затем создайте комнату. Для демонстрации подойдут **6 мест, 4 агента и 2 человека**. Для самостоятельной проверки создайте комнату на **3 места с 2 агентами**. Хозяин меняет количество агентов в лобби между дозорами.
3. Скопируйте код комнаты. Друг вводит код в лобби на macOS, Windows или Android. Создание комнат и выбор числа агентов доступны на компьютере. Для одной комнаты используйте один выпуск. Первый матч начнётся, как только подключатся все участники. После матча хозяин может начать новый дозор в той же комнате.

Сайт, брокер комнат, Unity-серверы и процессы агентов развёрнуты на Linux VPS. Плееры общаются с брокером по HTTPS и с игровым сервером по DTLS. На публичном сервере агенты используют настроенный там аккаунт Codex. Игроку достаточно клиента Vigil. [Развёртывание сервера](deploy/ford/README.md) · [Публикация и проверка загрузок](deploy/ford/website-release.md)

## Как работают агенты

- **OpenAI GPT‑6.1 Terra через Codex SDK** выбирает короткий план из доступных целей и пересматривает его после значимых событий, например при угрозе или новом наблюдении. На сходе Terra выбирает допустимый голос или воздержание.
- **Gemma 3 4B IT (Q4_K_M) через llama.cpp** ведёт обсуждение на публичном сервере и в Docker. Агент получает собственные наблюдения, публичные реплики и цель на текущий ход. Ночные нападения, ранения, лечение, снятие руны и противоречия в алиби помогают выбирать тему. Монстр может отстаивать алиби и блефовать. Для точных ответов об игровых событиях и при истечении времени на ответ действуют правила. В локальных матчах на Mac использовали **Gemma 3 12B IT в MLX**.
- **ACTOR Runtime** исполняет и проверяет действия. Сервер Unity определяет, какие сведения доступны каждому игроку. Смена фазы, состояние игры, подтверждение действий и права доступа проверяются сервером.

Жители побеждают, если монстр изгнан или погиб. Монстр побеждает, когда не остаётся живых мирных жителей. Поручения дают ресурсы и открывают маршруты.

## Локальный запуск через Docker

Понадобятся Docker с Compose, интернет для загрузки Linux-сборки и модели, а также клиент Vigil для macOS или Windows. Контейнеры запускают сервер и агентов, а окно игры открывается на компьютере. Эта конфигурация рассчитана на **Docker на x86-64**. На Apple Silicon используйте [нативный вариант](#локальный-запуск-на-apple-silicon). Gemma использует CPU внутри отдельного контейнера.

### 1. Подготовьте сервер

Клонируйте репозиторий и подготовьте сервер. На Windows этот блок можно выполнить в Git Bash или WSL.

```sh
GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 https://github.com/fpetrov/Actor.git
cd Actor
mkdir -p build/vigil-docker
curl -fL -C - https://github.com/fpetrov/Actor/releases/download/vigil-v0.14.4/vigil-linux-x64.tar.gz \
  -o build/vigil-docker/vigil-linux-x64.tar.gz
test -f .env || cp .env.example .env
sh scripts/fetch-vigil-gemma.sh
docker compose build vigil
```

При переходе с предыдущего выпуска удалите старый локальный архив перед загрузкой. Если загрузка прервётся, повторите команду `curl` для докачки. Docker сверяет SHA‑256 архива с контрольной суммой из репозитория. Скачать клиент можно на [сайте Vigil](https://agents.looksmaxxing.win/).

### 2. Войдите в свой аккаунт Codex

```sh
docker compose run --rm --no-deps vigil codex login --device-auth
docker compose run --rm --no-deps vigil codex login status
```

Откройте адрес из терминала в браузере, войдите в свой ChatGPT и введите одноразовый код. Если вход по коду выключен, включите его в настройках безопасности ChatGPT. Для рабочего пространства возможность входа задаёт администратор. Контейнеры авторизации и игры используют один локальный Docker-том `codex-home`, поэтому агенты работают с тем же аккаунтом и его лимитами. Подключение использует вход в ChatGPT. Поддержка Terra зависит от доступных вашему аккаунту моделей. [Официальная инструкция по входу в Codex](https://developers.openai.com/codex/auth)

### 3. Запустите матч на своём компьютере

```sh
docker compose up -d
docker compose ps
docker compose exec -T vigil curl -fsS http://127.0.0.1:8791/health
```

Скрипт подготовки скачивает около 2,5 ГБ весов Gemma и проверяет SHA‑256. Дождитесь ответа `{"status":"ok"}` от последней команды. Ход загрузки показывается в `docker compose logs -f gemma`. Сервер комнат отвечает на `http://127.0.0.1:8790/health`. Если вы поменяли `VIGIL_HTTP_PORT` в `.env`, используйте выбранный порт в адресе клиента.

**macOS.** Перенесите `Vigil.app` в «Программы» или подставьте свой путь.

```sh
open -n -a /Applications/Vigil.app --args --ford-api http://127.0.0.1:8790
```

**Windows (PowerShell из папки, где распакован `Vigil.exe`)**

```powershell
& .\Vigil.exe --ford-api http://127.0.0.1:8790
```

Откроется обычное лобби. Создайте комнату на три места и выберите двух агентов. Для проверки с двумя окнами выберите четыре места, двух агентов и войдите во втором окне по коду. Локальная конфигурация публикует порты только на loopback компьютера. Для игры с друзьями с разных устройств используйте публичный сервер.

Остановить сервер можно командой `docker compose down`. Вход в Codex сохранится в Docker-томе. Веса останутся в `build/vigil-docker/`. Чтобы выйти из Codex, после остановки выполните `docker compose run --rm --no-deps vigil codex logout`.

## Локальный запуск на Apple Silicon

В проверке под Docker Desktop эмуляция Linux x86-64 прерывала запуск Unity Mono. Нативный клиент macOS можно использовать и как сервер. Ниже Unity и агенты работают на Mac, а Gemma работает в Docker как ARM64-процесс. Нужны Python 3.12 и `Vigil.app` в «Программах». [Отчёт о похожем сбое Mono под эмуляцией](https://github.com/game-ci/docker/issues/243#issuecomment-2264920515)

Из корня клонированного репозитория подготовьте Runtime и войдите в свой аккаунт:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install './runtime[codex]'
VIGIL_CODEX=$(.venv/bin/python -c 'import codex_cli_bin; print(codex_cli_bin.bundled_codex_path())')
"$VIGIL_CODEX" login --device-auth
"$VIGIL_CODEX" login status
```

Запустите Gemma и дождитесь готовности по `curl -fsS http://127.0.0.1:8791/health`:

```sh
sh scripts/fetch-vigil-gemma.sh
docker run -d --rm --name vigil-gemma-mac -p 127.0.0.1:8791:8791 \
  -v "$PWD/build/vigil-docker/gemma-3-4b-it-Q4_K_M.gguf:/models/gemma.gguf:ro" \
  ghcr.io/ggml-org/llama.cpp:server@sha256:e3f7294ef852457f7eaebcd34bf021e26a5d3433d5f8f01183787debd3e109ca \
  --model /models/gemma.gguf --no-mmproj --alias vigil-gemma \
  --host 0.0.0.0 --port 8791 --ctx-size 6144 --parallel 2 --threads 3 --no-webui
```

Запустите брокер с нативным клиентом Vigil и этим аккаунтом Codex:

```sh
FORD_SERVER=/Applications/Vigil.app/Contents/MacOS/Vigil \
FORD_PUBLIC_HOST=127.0.0.1 FORD_LOOPBACK_ONLY=1 FORD_QUIET=1 \
FORD_AGENT_PYTHON="$PWD/.venv/bin/python" FORD_AGENT_TERRA_BALLOT=1 \
FORD_AGENT_CHAT_URL=http://127.0.0.1:8791 FORD_LOG_DIR="$PWD/build/vigil-mac-logs" \
  .venv/bin/python deploy/ford/room_broker.py
```

В другом окне терминала запустите `open -n -a /Applications/Vigil.app --args --ford-api http://127.0.0.1:8790` и создайте комнату. Брокер останавливается по `Ctrl+C`, контейнер модели — командой `docker stop vigil-gemma-mac`.

## Команда

- Степан Пламодьянов ([plmdnv](https://github.com/plmdnv))
- Фёдор Петров ([fpetrov](https://github.com/fpetrov))
- Анна Киселева ([kslannmnd](https://github.com/kslannmnd))
- Арсений Титов ([famaxth](https://github.com/famaxth))

## Репозиторий

| Путь | Содержимое |
| --- | --- |
| [`Agents Arena/Assets/FordFlat/`](Agents%20Arena/Assets/FordFlat/) | Unity-клиент и игровой сервер Vigil. Имя папки Unity сохранилось с первого прототипа. |
| [`runtime/actor_vigil/`](runtime/actor_vigil/) | Агенты Vigil, частные наблюдения, планы, обсуждение и голосование. |
| [`deploy/ford/`](deploy/ford/) | Брокер комнат, настройка публичного сервера и публикация сборок. |
| [`docs/research/course-results.md`](docs/research/course-results.md) | Результаты для защиты, исходные данные и ограничения экспериментов. |
| [`docs/research/`](docs/research/) и [`experiments/`](experiments/) | Полный журнал исследований, сценарии, результаты и воспроизведение. |

Первым прототипом был **Agents Arena**, оригинальная реализация игры со скрытыми ролями, вдохновлённая Among Us. Оттуда в Vigil перешли ACTOR Runtime и архитектура агентского цикла. Vigil расширил набор ситуаций для анализа благодаря поручениям, ремеслу, ночным угрозам, помощи другим игрокам и локальному общению. Материалы раннего прототипа сохранились в [обзоре ACTOR](https://github.com/fpetrov/Actor/blob/991e03c/README.md) и [исследованиях](docs/research/course-results.md#agents-arena).
