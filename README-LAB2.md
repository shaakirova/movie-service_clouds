# Lab 2: Docker for My Movies

Отчёт с результатами экспериментов: [reports/lab2/lab2.md](reports/lab2/lab2.md).

В проекте уже подготовлены два Dockerfile, Compose и конфигурация nginx.
Backend слушает `0.0.0.0:5000` в контейнере и предоставляет маршрут `/api/health`, проверяющий соединение с базой данных.

## Запуск

1. Установите и запустите Docker Desktop или Docker Engine с Compose.
2. В корне проекта скопируйте `.env.example` в `.env` (если файла ещё нет) и задайте собственный пароль `POSTGRES_PASSWORD`. Не публикуйте файл `.env`.
3. Выполните:

```bash
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
```

4. Откройте http://localhost:8080.

## Проверки

```bash
docker compose exec backend whoami
curl -i http://localhost:8080/api/health
curl -i http://localhost:8080/api/movies
docker compose exec frontend nc -z -w 2 db 5432
docker compose exec backend python -c 'import socket; socket.create_connection(("db",5432),2).close(); print("Backend can reach DB")'
```

Ошибка доступа frontend к БД ожидаема. Backend должен успешно подключаться к БД.
Для проверки тома добавьте фильм, выполните `docker compose rm -sf db`, затем `docker compose up -d` и обновите страницу. Не используйте `docker compose down -v`: эта команда удалит том и данные.

## Сравнение сборок

```bash
time docker build -f Dockerfile.bad -t movies-backend-bad .
time docker build -f Dockerfile.good -t movies-backend-good .
docker image ls
docker run --rm --entrypoint whoami movies-backend-bad
docker run --rm --entrypoint whoami movies-backend-good
```

Для проверки кеша измените комментарий в backend/app.py и повторите обе сборки.

## Задание со звёздочкой

Файл [compose.override.yaml](compose.override.yaml) автоматически дополняет базовую конфигурацию при обычном запуске Compose: включает автоматический перезапуск, проверку frontend и рабочие ограничения ресурсов. Чтобы запустить только базовый вариант без override, используйте `docker compose -f compose.yaml up --build -d`.

В [разделе 5 отчёта](reports/lab2/lab2.md) приведены команды и реальные результаты проверок самовосстановления, троттлинга, OOM и стабильности под нагрузкой. Эксперименты с тесными лимитами намеренно нарушают работу локального учебного сервиса; для обычного запуска используйте рабочую конфигурацию.
