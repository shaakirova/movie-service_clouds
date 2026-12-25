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

## Вывод

В ходе работы подготовлены два Dockerfile и проведено сравнение размеров, времени сборки и привилегий пользователя. Оптимизированный образ занимает меньше места и быстрее пересобирается благодаря кешированию. Сервис My Movies развёрнут через Docker Compose, проверены взаимодействие контейнеров, сохранение данных при пересоздании БД и сетевая изоляция. Основная часть лабораторной выполнена.
