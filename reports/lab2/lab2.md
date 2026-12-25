# Лабораторная работа № 2. Docker и Docker Compose

**Дисциплина:** Введение в облачные технологии  
**Обучающиеся:** Шакирова Алия Ильшатовна, Козьменко Ульяна Сергеевна  
**Группа:** К3262  
**Университет:** НИУ ИТМО

## Цель работы

Контейнеризировать сервис My Movies, сравнить два варианта сборки образа backend и развернуть приложение из трёх сервисов с сохранением данных и сетевой изоляцией.

## 1. Сборка Docker-образов

### Плохой Dockerfile

```dockerfile
# Intentional anti-patterns for comparison only.
FROM python:3.11
WORKDIR /app
COPY . .
RUN pip install -r backend/requirements.txt
EXPOSE 5000
CMD ["python", "backend/app.py"]
```

В данном варианте использован полный образ Python с тегом без фиксации patch-версии. Приложение запускается от root. Команда `COPY . .` копирует весь не исключённый из контекста проект до установки зависимостей, поэтому изменение исходного кода приводит к повторной установке библиотек. Сборка одноэтапная, кеш pip не отключён, проверка работоспособности отсутствует.

```bash
time docker build -f Dockerfile.bad -t movies-backend-bad .
```

![Сборка плохого образа](images/bad-build.webp)

### Хороший Dockerfile

```dockerfile
# Build dependencies into an isolated virtual environment.
FROM python:3.11.11-slim-bookworm AS builder
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Keep the runtime image smaller and run without root privileges.
FROM python:3.11.11-slim-bookworm
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=5000
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY backend ./backend
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=3s --start-period=25s --retries=3 \
 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/api/health',timeout=2)" || exit 1
CMD ["python", "backend/app.py"]
```

Исправления:

- Использован компактный базовый образ `python:3.11.11-slim-bookworm` с фиксированной версией Python.
- Сборка разделена на два этапа: создание виртуального окружения и подготовка runtime-образа.
- Файл зависимостей копируется отдельно от исходного кода, что позволяет повторно использовать слой установки библиотек.
- Кеш pip не сохраняется в образе благодаря `--no-cache-dir`.
- Приложение запускается от пользователя `appuser` (UID 10001).
- Добавлен `HEALTHCHECK`, проверяющий endpoint `/api/health`.

Файл `.dockerignore` исключает из контекста сборки секреты, служебные файлы и отчёты. Он применяется к обоим образам:

```text
.git
.gitignore
.env
.venv
__pycache__
*.pyc
.idea
.DS_Store
reports
README.md
check.sh
*.log
```

В `backend/app.py` добавлен маршрут `/api/health`, проверяющий подключение к БД. Flask настроен на прослушивание `0.0.0.0`, чтобы принимать запросы из другого контейнера.

```bash
time docker build -f Dockerfile.good -t movies-backend-good .
docker image ls
docker run --rm --entrypoint whoami movies-backend-bad
docker run --rm --entrypoint whoami movies-backend-good
```

![Сборка хорошего образа, размеры и пользователи](images/good-build.webp)

### Сравнение результатов

| Параметр | Плохой образ | Хороший образ |
|---|---:|---:|
| Disk usage | 1,67 ГБ | 286 МБ |
| Content size | 419 МБ | 62,9 МБ |
| Первая сборка (total) | 104,83 с | 26,69 с |
| Пользователь | root | appuser |

Занимаемое место на диске уменьшилось примерно на 82,9%. На время первой сборки также влияет скачивание базовых образов.

### Проверка кеширования

В исходный код добавлен комментарий, после чего оба образа пересобраны:

```bash
printf '\n# Docker cache test\n' >> backend/app.py
time docker build -f Dockerfile.bad -t movies-backend-bad .
time docker build -f Dockerfile.good -t movies-backend-good .
```

![Повторная сборка](images/cache.webp)

| Параметр | Плохой образ | Хороший образ |
|---|---:|---:|
| Повторная сборка (total) | 11,976 с | 0,928 с |
| Установка зависимостей | 8,9 с | CACHED |

Повторная сборка хорошего образа оказалась примерно в 12,9 раза быстрее. В плохом образе изменение файла инвалидирует слой `COPY` и следующий слой установки зависимостей. В хорошем образе зависимости не изменились, поэтому слой установки повторно использован.

## 2. Развёртывание приложения через Docker Compose

```yaml
services:
  db:
    image: postgres:16.6-alpine
    environment:
      POSTGRES_DB: movies_db
      POSTGRES_USER: movies_user
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env}
    volumes:
      - movies_data:/var/lib/postgresql/data
    networks:
      - db_network
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U movies_user -d movies_db"]
      interval: 5s
      timeout: 3s
      retries: 12

  backend:
    build:
      context: .
      dockerfile: Dockerfile.good
    environment:
      DB_HOST: db
      DB_NAME: movies_db
      DB_USER: movies_user
      DB_PASSWORD: ${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env}
      INSTANCE_ID: docker-backend
      PORT: "5000"
    depends_on:
      db:
        condition: service_healthy
    networks:
      - db_network
      - web_network

  frontend:
    build:
      context: .
      dockerfile: frontend/Dockerfile
    ports:
      - "8080:80"
    depends_on:
      backend:
        condition: service_healthy
    networks:
      - web_network

volumes:
  movies_data:

networks:
  db_network:
    internal: true
  web_network:
```

Стек состоит из nginx (frontend), Flask (backend) и PostgreSQL (db). Внешний порт 8080 перенаправляется на порт 80 nginx. Backend и БД не публикуют свои порты на хосте. Пароль БД передаётся через переменную окружения из локального `.env`.

```bash
docker compose up --build -d
docker compose ps
```

![Запуск трёх сервисов](images/startup.webp)

Backend и БД получили статус `healthy`, frontend запущен. Приложение доступно по адресу `http://localhost:8080`. Через интерфейс добавлен фильм «Интерстеллер».

![Работающий сайт](images/website.webp)

## 3. Проверка сохранения данных

Для PostgreSQL подключён именованный том `movies_data`. После добавления фильма выполнены команды:

```bash
curl http://localhost:8080/api/movies
docker compose rm -sf db
docker compose up -d
docker compose ps
curl http://localhost:8080/api/movies
```

![Удаление и пересоздание контейнера БД](images/volume.webp)

После удаления и пересоздания контейнера запись с `id: 1` сохранилась, ответы API совпали. Данные хранятся в томе, жизненный цикл которого не зависит от контейнера.

## 4. Проверка сетевой изоляции

Frontend подключён только к `web_network`, БД — только к внутренней `db_network`. Backend подключён к обеим сетям.

```bash
docker compose exec frontend nc -z -w 2 db 5432
docker compose exec backend python -c 'import socket; socket.create_connection(("db",5432),2).close(); print("Backend can reach DB")'
docker network inspect movie-service_clouds_web_network --format '{{range .Containers}}{{println .Name}}{{end}}'
docker network inspect movie-service_clouds_db_network --format '{{range .Containers}}{{println .Name}}{{end}}'
docker compose exec backend whoami
```

![Проверка сетей и пользователя](images/networks.webp)

При обращении frontend к БД получена ошибка `nc: bad address 'db'`. Backend успешно установил TCP-соединение с БД (`Backend can reach DB`). Проверка состава сетей подтвердила отсутствие общей сети у frontend и БД. Команда `whoami` в работающем backend вернула `appuser`.

## 5. Задание со звёздочкой — устойчивый стек

### 5.1. Самовосстановление

В дополнение к базовому `compose.yaml` создан `compose.override.yaml`. Для всех сервисов добавлена политика `restart: unless-stopped`, у frontend — проверка доступности nginx с помощью `wget`. У backend уже был `HEALTHCHECK` маршрута `/api/health` с проверкой БД, у PostgreSQL — `pg_isready`. Условия `depends_on: condition: service_healthy` в основном Compose-файле обеспечивают правильный порядок первоначального запуска.

После применения настроек командой `docker compose up -d` все три контейнера перешли в состояние `healthy`.

![Healthcheck всех трёх сервисов](images/star-health.webp)

Для проверки самовосстановления выполнили запрос к API, проверили счётчик перезапусков и имитировали аварийную остановку PostgreSQL. Использовали режим `immediate`, а не `docker stop`, который считается намеренной остановкой контейнера.

```bash
curl -i http://localhost:8080/api/movies
docker inspect --format 'Restarts: {{.RestartCount}}' movie-service_clouds-db-1
docker compose exec -T -u postgres db sh -c 'pg_ctl -D "$PGDATA" -m immediate stop'
sleep 10
docker compose ps
docker inspect --format 'Restarts: {{.RestartCount}}' movie-service_clouds-db-1
curl -i http://localhost:8080/api/movies
```

![Автоматический перезапуск БД и ответ API после восстановления](images/star-recovery.webp)

После аварийного завершения PostgreSQL контейнер автоматически запустился снова без ручного `docker compose up`. В выводе `docker inspect` зафиксирован `Restarts: 1`. Возраст контейнера составлял около 4 минут, а время работы PostgreSQL после перезапуска — 17 секунд. Все три сервиса имели статус `healthy`. API вернул `HTTP/1.1 200 OK` и прежнюю запись «Интерстеллер» с идентификатором 1.

Автоматический перезапуск происходит при завершении процесса контейнера благодаря политике restart, а не непосредственно из-за статуса healthcheck. Backend восстанавливает подключение к БД при следующем запросе: соединение создаётся заново через `get_db_connection()`. Именованный том сохраняет данные при перезапуске.

### 5.2. Эксперимент с ограничением CPU

Временно ограничили backend до 0,05 CPU (5% одного логического ядра). Нагрузку создавали ApacheBench (`ab`) на локальном API. Перед и после проверки читали счётчики cgroup, во время теста — `docker stats`.

```bash
docker update --cpus 0.05 movie-service_clouds-backend-1
docker compose exec -T backend cat /sys/fs/cgroup/cpu.stat
ab -t 15 -n 5000 -c 8 http://localhost:8080/api/movies > /tmp/movies-load.txt &
sleep 4
docker stats --no-stream movie-service_clouds-backend-1
wait
grep -E 'Complete requests|Failed requests|Requests per second|Time per request' /tmp/movies-load.txt
docker compose exec -T backend cat /sys/fs/cgroup/cpu.stat
```

![Нагрузочный тест с ограничением CPU и счётчики cgroup](images/star-cpu-throttle.webp)

| Показатель | Результат |
|---|---:|
| Лимит CPU | 0,05 ядра |
| CPU в снимке docker stats | 4,75% |
| Память в снимке docker stats | 27,64 MiB |
| Завершённые запросы | 32 |
| Неудачные запросы | 0 |
| Пропускная способность | 2,02 запроса/с |
| Среднее время запроса (ab) | 3964,089 мс |
| nr_periods | 205 |
| nr_throttled | 193 |
| throttled_usec | 71645916 мкс |

CPU практически достиг установленного лимита; после теста счётчики cgroup зафиксировали 193 периода троттлинга из 205. Это накопленные счётчики, а не вычисленные приращения. При ограничении CPU запросы обрабатывались медленно, хотя все 32 завершившихся запроса были успешны. Таким образом, слишком тесный лимит процессора привёл к троттлингу.

### 5.3. Эксперимент с ограничением памяти (OOM)

Вернули лимит CPU до одного ядра, ограничили память backend до 30 MiB, запретили дополнительное использование swap и временно отключили автоматический перезапуск, чтобы состояние упавшего контейнера сохранилось для диагностики.

```bash
docker update --cpus 1 --memory 30m --memory-swap 30m --restart=no movie-service_clouds-backend-1
ab -t 15 -n 5000 -c 24 -s 3 http://localhost:8080/api/movies
docker inspect --format 'OOMKilled: {{.State.OOMKilled}}, ExitCode: {{.State.ExitCode}}, Status: {{.State.Status}}' movie-service_clouds-backend-1
```

![OOM при лимите памяти 30 MiB](images/star-oom.webp)

При нагрузке ApacheBench получил ошибку тайм-аута. Docker подтвердил причину завершения backend: `OOMKilled: true`, `ExitCode: 137`, `Status: exited`. Код 137 соответствует завершению посредством SIGKILL; флаг OOMKilled подтверждает, что в этом случае причиной стало исчерпание памяти. Эксперимент затрагивал только backend; настройки PostgreSQL не менялись.

### 5.4. Подбор рабочих лимитов и итоговая нагрузочная проверка

Вместо экспериментальных ограничений установили следующие постоянные параметры в `compose.override.yaml`:

```yaml
services:
  db:
    restart: unless-stopped
    cpus: 1.0
    mem_limit: 256m

  backend:
    restart: unless-stopped
    cpus: 1.0
    mem_limit: 256m

  frontend:
    restart: unless-stopped
    cpus: 0.5
    mem_limit: 128m
    healthcheck:
      test: ["CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1/"]
      interval: 5s
      timeout: 3s
      retries: 5
```

Проверка готовности БД и backend по-прежнему определяется в основном `compose.yaml` и Dockerfile. Политика автоматического перезапуска восстановлена для всех сервисов.

Запустили стек и дождались готовности всех сервисов, затем повторили нагрузочный тест с 24 параллельными запросами. Снимок `docker stats` получен во время нагрузки.

```bash
docker compose up -d --wait
ab -t 15 -n 5000 -c 24 -s 3 http://localhost:8080/api/movies > /tmp/movies-stable.txt &
sleep 4
docker stats --no-stream $(docker compose ps -q)
wait
grep -E 'Complete requests|Failed requests|Requests per second|Time per request|Non-2xx' /tmp/movies-stable.txt
docker compose ps
```

![Итоговый нагрузочный тест, использование ресурсов и состояние контейнеров](images/star-stable.webp)

| Сервис | Лимит CPU (ядра) | Лимит RAM | CPU в снимке | Использовано RAM |
|---|---:|---:|---:|---:|
| Backend | 1,0 | 256 MiB | 100,79% | 29,01 MiB |
| PostgreSQL | 1,0 | 256 MiB | 59,68% | 32,42 MiB |
| Frontend | 0,5 | 128 MiB | 2,76% | 9,031 MiB |

Значения CPU и RAM приведены по одному снимку docker stats во время нагрузки, а не как максимальные значения за тест. Показатель CPU рассчитан Docker относительно одного ядра и может немного колебаться около лимита из-за дискретности измерения.

| Показатель | Тесный лимит CPU | Рабочие лимиты |
|---|---:|---:|
| Параллельность (`-c`) | 8 | 24 |
| Завершённые запросы | 32 | 1918 |
| Неудачные запросы | 0 | 0 |
| Запросов в секунду | 2,02 | 127,43 |
| Среднее время запроса (ab) | 3964,089 мс | 188,338 мс |

Поскольку параллельность в этих двух прогонах различалась, сравнение иллюстрирует работу в двух режимах, а не является строго контролируемым измерением прироста за счёт изменения только CPU. Тест с рабочими лимитами и той же параллельностью 24, при которой возникал OOM, завершился без ошибок: 1918 запросов, 127,43 запроса/с и 0 неудачных запросов. Все три контейнера остались `healthy`. Подобранные ограничения обеспечили стабильность в рамках данного 15-секундного эксперимента; это не гарантия стабильности при любой нагрузке.

## Вывод

В ходе работы подготовлены два Dockerfile и проведено сравнение размеров, времени сборки и привилегий пользователя. Оптимизированный образ занимает меньше места и быстрее пересобирается благодаря кешированию. Сервис My Movies развёрнут через Docker Compose, проверены взаимодействие контейнеров, сохранение данных при пересоздании БД и сетевая изоляция. Основная часть и задание со звёздочкой выполнены: подтверждены автоматический перезапуск PostgreSQL и восстановление API, троттлинг CPU и OOM при слишком тесных лимитах, а затем стабильная работа стека при выбранных ограничениях в итоговой нагрузочной проверке.
