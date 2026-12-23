FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=UTC INSIDE_AGENT_CONTAINER=1
COPY agent/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /app
COPY investigate.py /app/
COPY agent /app/agent
RUN mkdir -p /app/incidents
CMD ["python", "-m", "agent.watcher"]
