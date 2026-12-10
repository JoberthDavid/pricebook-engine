"""
Sinal de vida dos workers.

Cada processo `run_worker` grava aqui, a cada poucos segundos, que está
vivo. A tela "Filas de processamento" usa isso para dizer se há worker
rodando: sem worker, a fila não anda. É estado do próprio transporte;
o estado das filas continua nos apps donos delas.
"""

from django.db import models


class WorkerHeartbeat(models.Model):
    worker_id = models.CharField(verbose_name='Worker', max_length=200, unique=True)
    hostname = models.CharField(verbose_name='Máquina', max_length=200)
    pid = models.IntegerField(verbose_name='Processo')
    backend = models.CharField(verbose_name='Backend', max_length=100)
    started_at = models.DateTimeField(verbose_name='Iniciado em')
    last_seen = models.DateTimeField(verbose_name='Último sinal', db_index=True)

    class Meta:
        verbose_name = 'Fila de processamento'
        verbose_name_plural = 'Filas de processamento'
        ordering = ['-last_seen']

    def __str__(self):
        return self.worker_id
