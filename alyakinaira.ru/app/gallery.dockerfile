FROM python:3.14-alpine

# Отключаем буферизацию вывода Python, чтобы логи мгновенно попадали в kubectl logs
ENV PYTHONUNBUFFERED=1 \
    GALLERY_PORT=8000 \
    GALLERY_IMAGES_DIR=/app/media/nesessary/images \
    GUNICORN_WORKERS=4 \
    GUNICORN_THREADS=2 \
    LOG_LEVEL=info

WORKDIR /app

# Устанавливаем зависимости отдельным слоем (для кэширования при пересборке кода)
RUN pip install --no-cache-dir \
    flask \
    gunicorn \
    flask-cors \
    cerberus \
    requests

# Копируем код приложения и шаблоны
COPY gallery.py .
COPY templates/ ./templates

EXPOSE 8000

# Запуск через sh -c + exec, чтобы подставить переменные окружения и сохранить PID 1 для Gunicorn
CMD ["sh", "-c", "exec gunicorn \
    --workers ${GUNICORN_WORKERS} \
    --threads ${GUNICORN_THREADS} \
    --worker-class gthread \
    --bind 0.0.0.0:${GALLERY_PORT} \
    --error-logfile - \
    --log-level ${LOG_LEVEL} \
    --capture-output \
    gallery:app"]
