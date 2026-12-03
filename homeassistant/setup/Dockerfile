FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir "httpx>=0.27,<1" "websocket-client>=1.8,<2"
WORKDIR /app
COPY configurar.py .
CMD ["python", "configurar.py"]
