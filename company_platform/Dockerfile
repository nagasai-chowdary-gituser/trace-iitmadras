FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=UTC
COPY company_platform/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY company_platform /opt/company/company_platform
COPY fault_injector /opt/company/fault_injector
COPY ui /opt/company/ui
WORKDIR /opt/company
HEALTHCHECK --interval=5s --timeout=3s --start-period=60s --retries=12 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:4000/healthz', timeout=2)"
CMD ["python", "-m", "company_platform.entrypoint"]
