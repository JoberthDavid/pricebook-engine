"""
Trava por data-base no Redis (o mesmo do Celery).

Impede que duas execuções processem a mesma data-base ao mesmo tempo
(o worker roda com concurrency=2). Data-bases diferentes seguem em
paralelo. A trava expira sozinha depois de LOCK_TIMEOUT, para não
prender a data-base se o worker morrer no meio.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import redis
from django.conf import settings

LOCK_TIMEOUT = 60 * 60  # segundos; o analítico mais lento leva minutos


class DataBaseBusy(Exception):
    pass


def lock_name(methodology: str, data_base: date) -> str:
    return f"pricebook:{methodology}:{data_base.isoformat()}"


def _client() -> redis.Redis:
    return redis.Redis.from_url(settings.CELERY_BROKER_URL)


@contextmanager
def data_base_lock(methodology: str, data_base: date):
    name = lock_name(methodology, data_base)
    lock = _client().lock(name, timeout=LOCK_TIMEOUT, blocking=False)
    if not lock.acquire():
        raise DataBaseBusy(f"a data-base {methodology} {data_base:%m/%Y} já está sendo processada")
    try:
        yield
    finally:
        try:
            lock.release()
        except redis.exceptions.LockError:
            pass  # expirou antes do fim; nada a liberar
