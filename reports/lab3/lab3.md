# Лабораторная работа №3 — CI/CD

## Цель работы

Настроить автоматическую проверку, сборку, сканирование и развёртывание приложения My Movies через GitHub Actions. Проверить, что ошибочный код или Docker-образ с критическими уязвимостями не проходит к публикации и деплою.

## 1. Исходный проект

Для работы использовалось приложение **My Movies** из лабораторной №0: Flask (backend), HTML/CSS/JavaScript (frontend) и PostgreSQL (база данных). Контейнеризация была подготовлена в лабораторной №2.

Репозиторий: [movie-service_clouds](https://github.com/shaakirova/movie-service_clouds), ветка `lab3`.

Основные файлы:
- Плохой пайплайн — [`bad-ci.yml`](../../.github/workflows/bad-ci.yml).
- Хороший пайплайн — [`good-ci.yml`](../../.github/workflows/good-ci.yml).
- Dockerfile хорошего образа — [`Dockerfile.good`](../../Dockerfile.good).
- Docker Compose — [`compose.yaml`](../../compose.yaml), [`compose.deploy.yaml`](../../compose.deploy.yaml).
- Тесты — [`tests/test_app.py`](../../tests/test_app.py).

## 2. Плохой пайплайн

Сначала был создан `bad-ci.yml`. Он получает код из GitHub, собирает Docker-образ и выводит список образов. Пайплайн запускается при push в ветку `lab3`, но не проверяет качество кода и безопасность образа.

```yaml
name: Bad CI Pipeline

on:
  push:
    branches:
      - lab3
  workflow_dispatch:

jobs:
  build:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout
        uses: actions/checkout@main

      - name: Build Docker image
        run: docker build -f Dockerfile.good -t movies:latest .

      - name: Show image
        run: docker images
```

![Успешный запуск плохого пайплайна](lab3_images/02-bad-pipeline.png)

## 3. Что исправлено в хорошем пайплайне

| Плохая практика | Как исправлено |
|---|---|
| Не запускаются тесты и линтер | Добавлены `ruff check` и `pytest` перед сборкой образа |
| Нет проверки образа на уязвимости | Добавлены отчёт Trivy и отдельный `security gate`, блокирующий CRITICAL |
| Нет кеширования | Используются `cache: pip`, `cache-from` и `cache-to` для Docker |
| Не закреплены версии runner/action | Указаны `ubuntu-24.04` и конкретные версии используемых GitHub Actions |
| Используется только тег `latest` | Образ публикуется с тегом SHA конкретного коммита |
| Нет публикации и автоматического запуска | Добавлены Push в GHCR, Docker Compose и проверка через `curl` |

В хорошем пайплайне этапы выполняются по порядку:

**Lint → Test → Build → Trivy report → Trivy security gate → Push → Deploy → Smoke test.**

Для авторизации в GHCR используется предоставленный GitHub токен `${{ secrets.GITHUB_TOKEN }}`, без открытого пароля в YAML. Пароль для тестовой PostgreSQL создаётся случайно в процессе запуска.

В качестве образа backend используется `Dockerfile.good` из лабораторной №2. Полная конфигурация пайплайна хранится в файле [`good-ci.yml`](../../.github/workflows/good-ci.yml). В нём использованы `actions/checkout@v4.2.2`, `actions/setup-python@v5.6.0`, `docker/setup-buildx-action@v3.11.1`, `docker/build-push-action@v6.18.0`, `aquasecurity/trivy-action@v0.35.0`, `docker/login-action@v3.4.0`.

## 4. Проверка тестов и блокировка плохого кода

В `tests/test_app.py` написаны три теста: открытие главной страницы, успешный ответ `/api/health`, обработка ошибки подключения к базе данных. При обычном запуске все три проходят.

![Три успешных теста в PyCharm](lab3_images/01-tests-passed.png)

Чтобы проверить, остановит ли CI ошибочный код, в тесте `test_health_success` намеренно изменили ожидаемый статус ответа с `200` на `404` и отправили коммит в GitHub. Сервер вернул корректный `200`, поэтому тест упал:

```text
AssertionError: assert 200 == 404
1 failed, 2 passed
Error: Process completed with exit code 1.
```

![Красный пайплайн из-за намеренно падающего теста](lab3_images/05-tests-failed.png)

Пайплайн завершился на этапе `Test`: сборка нового образа, публикация и деплой этого коммита не выполнялись. Затем правильное ожидание `200` восстановили и отправили исправление.

## 5. Проверка безопасности Docker-образа

Первый вариант образа использовал `python:3.11.11-slim-bookworm`. Trivy обнаружил критические и высокие уязвимости в системных библиотеках Debian и инструментах Python. Сканирование завершилось с кодом `1`, а следующие шаги публикации не запускались.

![Неудачная проверка Trivy: security gate заблокировал дальнейшие шаги](lab3_images/03-trivy-failed.png)

Для исправления обновили базовый образ до `python:3.11.18-slim-trixie`, обновили инструменты установки Python-пакетов и удалили из итогового образа ненужные `setuptools` и `wheel`. Используется multi-stage build: зависимости устанавливаются на стадии builder, затем копируются в runtime-образ.

### Trivy: сравнение до и после

| Уровень уязвимости | До исправления | После исправления |
|---|---:|---:|
| CRITICAL | 9 | 0 |
| HIGH | 155 | 54 |
| **Всего HIGH + CRITICAL** | **164** | **54** |

До исправления: Debian — 149 HIGH и 9 CRITICAL; Python-пакеты — ещё 6 HIGH.

После исправления: Debian — 53 HIGH и 0 CRITICAL; Python-пакеты — 1 HIGH и 0 CRITICAL.

![Trivy после исправления: Debian, 53 HIGH и 0 CRITICAL](lab3_images/06-trivy-debian-after.png)

![Trivy после исправления: Python-пакеты, 1 HIGH и 0 CRITICAL](lab3_images/07-trivy-python-after.png)

Количество обнаруженных уязвимостей HIGH и CRITICAL сократилось со 164 до 54 (на 110). Критические уязвимости в повторном сканировании не обнаружены. При этом **54 HIGH остаются**: полная очистка образа от всех HIGH не достигнута, но блокирующая политика для CRITICAL выполняется.

В хорошем пайплайне сначала формируется отчёт для `HIGH,CRITICAL` без остановки (`exit-code: "0"`), а отдельный `Trivy security gate` прерывает выполнение при `CRITICAL` (`exit-code: "1"`). После исправления gate прошёл успешно.

## 6. Публикация, деплой и проверка сервиса

После успешных тестов и сканирования образ публикуется в GitHub Container Registry (GHCR) с тегом по SHA коммита. Это позволяет отличать версии образа друг от друга.

Для деплоя используется `compose.yaml` вместе с `compose.deploy.yaml`: поднимаются PostgreSQL, Flask backend и Nginx frontend. В CI использовался временный GitHub-hosted runner, поэтому это **демонстрационный деплой на время прогона**, а не постоянно работающий сервер.

Последним шагом выполняется запрос:

```bash
curl --fail --show-error --silent \
  http://localhost:8080/api/health
```

Полученный ответ:

```json
{"status":"ok"}
```

![Успешный Smoke test: сервис отвечает status ok](lab3_images/08-smoke-test.png)

После восстановления корректного теста весь хороший пайплайн завершился успешно (Good CI/CD Pipeline #7).

![Полностью успешный Good CI/CD Pipeline](lab3_images/09-pipeline-success.png)

## 7. Вывод

В лабораторной работе были настроены плохой и хороший CI/CD-пайплайны для приложения My Movies. Плохой пайплайн только собирал образ, а хороший последовательно проверял код, запускал тесты, сканировал образ, публиковал его и развёртывал приложение.

На практике продемонстрировано, что ошибочный тест останавливает выполнение до деплоя, а Trivy блокирует публикацию образа с критическими уязвимостями. После исправления образа CRITICAL снизились с 9 до 0, пайплайн прошёл все этапы, а `curl` подтвердил работу запущенного сервиса.

Дополнительное задание со звёздочкой — откат (rollback) — в этом отчёте не рассматривается.
