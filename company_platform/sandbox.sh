#!/bin/sh
# Starts the sandbox: a private Postgres, the stand-in payment provider and the replay service.
set -e
initdb -D /work/pg -U "$DB_ADMIN_USER" --auth=trust >/dev/null
pg_ctl -D /work/pg -o "-c listen_addresses=127.0.0.1 -c unix_socket_directories=/work -c fsync=off" -l /work/pg.log -w start >/dev/null
python3 -m uvicorn company_platform.mock_payment_api:app --host 127.0.0.1 --port 4100 --log-level warning &
exec python3 /opt/company/replay_server.py
