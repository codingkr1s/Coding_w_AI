FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt uvicorn
COPY . .
ENV BATTLESHIPS_DB_PATH=/data/battleships.db
ENV BATTLESHIPS_HOST=0.0.0.0
ENV BATTLESHIPS_PORT=8000
RUN useradd --system --uid 10001 app && mkdir -p /data && chown app /data
VOLUME ["/data"]
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status == 200 else 1)"
CMD ["uvicorn", "battleships_hot_seat.main:app", "--host", "0.0.0.0", "--port", "8000"]
