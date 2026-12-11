FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src ./src
RUN mkdir -p /data
EXPOSE 8080
CMD ["python3", "-m", "baytape", "--db", "/data/desk.sqlite", "serve", "--host", "0.0.0.0", "--port", "8080"]
