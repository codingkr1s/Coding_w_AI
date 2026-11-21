FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV WINGMAN_TASKS_DB=/data/tasks.db
RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
VOLUME ["/data"]
USER app
CMD ["python", "-m", "wingman_task_cli"]
