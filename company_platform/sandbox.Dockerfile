FROM postgres:16-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git python3 python3-pip && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=UTC PATH=/usr/lib/postgresql/16/bin:/usr/local/bin:/usr/bin:/bin
COPY company_platform/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --break-system-packages -r /tmp/requirements.txt
COPY company_platform /opt/company/company_platform
COPY agent/replay/server.py /opt/company/replay_server.py
WORKDIR /opt/company
USER postgres
ENTRYPOINT []
CMD ["sh", "company_platform/sandbox.sh"]
