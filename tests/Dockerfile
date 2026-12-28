FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 TZ=UTC PYTHONPATH=/app:/app/tests
COPY agent/requirements.txt /tmp/requirements.txt
COPY console/requirements.txt /tmp/console.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt -r /tmp/console.txt pytest==9.2.0
WORKDIR /app
COPY . /app
CMD ["pytest", "-q", "-p", "no:cacheprovider", "tests"]
