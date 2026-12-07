"""Refuse shared-service updates unless the local Celery queues are drained."""
import argparse
import socket

from redis import Redis
from worker import app, REDIS_URL

QUEUES = ("celery", "cerebro", "audio", "render")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", nargs="+", required=True,
                        help="Expected Celery worker names, or 'none' when legacy workers are disabled.")
    args = parser.parse_args()
    with Redis.from_url(REDIS_URL, socket_connect_timeout=4, socket_timeout=4) as redis:
        if any(redis.llen(queue) for queue in QUEUES):
            raise SystemExit("Redis aún tiene trabajo pendiente.")
    inspector = app.control.inspect(timeout=3)
    expected = set() if args.workers == ["none"] else {name.replace("%h", socket.gethostname()) for name in args.workers}
    for query in (inspector.active, inspector.reserved, inspector.scheduled):
        observed = query() or {}
        if set(observed) != expected or any(observed.values()):
            raise SystemExit("Hay trabajo Celery o falta confirmar los trabajadores esperados.")


if __name__ == "__main__":
    main()
