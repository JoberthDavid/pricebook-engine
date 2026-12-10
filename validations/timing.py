"""
Medição dos pedidos de validação: tempo médio por composição, ritmo e
previsão de término, em texto para o admin e a tela de filas.

O tempo médio vem de `elapsed_seconds` (soma do tempo das chamadas ao
composition-engine, também entre pausas do worker) dividido pelas
composições já processadas.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone


def duration(seconds: float | None) -> str:
    """3 s, 2 min 05 s, 1 h 07 min."""
    if seconds is None:
        return "-"
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {seconds:02d} s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min"


def number(value: float, places: int = 1) -> str:
    return f"{value:,.{places}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def moment(value: datetime | None) -> str:
    return f"{timezone.localtime(value):%d/%m/%Y %H:%M:%S}" if value else "-"


def average(request) -> float | None:
    """Segundos por composição."""
    if not request.processed or not request.elapsed_seconds:
        return None
    return request.elapsed_seconds / request.processed


def remaining(request) -> float | None:
    """Segundos que faltam, pelo tempo médio até aqui."""
    avg = average(request)
    if avg is None or not request.total:
        return None
    return max(request.total - request.processed, 0) * avg


def eta(request, now: datetime | None = None) -> datetime | None:
    left = remaining(request)
    if left is None:
        return None
    return (now or timezone.now()) + timedelta(seconds=left)


def progress(request, now: datetime | None = None) -> str:
    """'1.230/6.022 (20%) · 2,1 s por composição · faltam 2 h 48 min, término por volta de 19:40'."""
    if not request.total:
        return "-"
    text = f"{number(request.processed, 0)}/{number(request.total, 0)} ({100 * request.processed // request.total}%)"
    avg = average(request)
    if avg is None:
        return text
    text += f" · {number(avg)} s por composição"
    if request.status == request.EM_ANDAMENTO and request.processed < request.total:
        finish = eta(request, now)
        text += f" · faltam {duration(remaining(request))}, término por volta de {timezone.localtime(finish):%H:%M}"
        if timezone.localtime(finish).date() != timezone.localtime(now or timezone.now()).date():
            text += f" de {timezone.localtime(finish):%d/%m}"
    return text


def wall_time(request) -> float | None:
    """Do início ao fim (ou até agora, se em andamento), em segundos."""
    if not request.started_at:
        return None
    end = request.finished_at or timezone.now()
    return (end - request.started_at).total_seconds()
