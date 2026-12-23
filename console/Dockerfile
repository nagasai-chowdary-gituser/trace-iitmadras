FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=UTC
COPY console/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /app
COPY console /app/console
COPY ui /app/ui
# The same masking code the agent uses, so the console cannot show what the agent would hide.
COPY agent/masking.py /app/console/masking.py
CMD ["uvicorn", "console.app:app", "--host", "0.0.0.0", "--port", "3000", "--log-level", "warning"]
