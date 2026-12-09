"""
Execução em segundo plano: o transporte entre "tem trabalho" e "alguém
executa". Não sabe o que é o trabalho.

    app de negócio                         workers
    ─────────────────────────────          ─────────────────────────────────
    ready(): register("nome", drain)  ──▶  registro de funções de drenagem
    pôs algo na fila: notify()        ──▶  backend configurado
                                           (WORKERS_BACKEND nos settings)
                                             • polling: o comando run_worker
                                               chama os drains a cada N s
                                             • outro (ex.: Celery): notify()
                                               manda uma mensagem, e a tarefa
                                               chama os drains

O estado da fila fica com o app de negócio (no ingestion, a tabela
IngestionRun). Um "drain" processa o que estiver pronto e devolve quantos
itens processou; ele precisa ser seguro para rodar em mais de um processo
ao mesmo tempo, porque o backend não garante exclusividade.

API pública (o que os outros apps podem usar): `register`, `notify`,
`drain_all` e `Drain`. Os backends (`workers.backends.*`) são detalhe de
implementação, escolhidos pela configuração.

Não importa nenhum app do projeto.
"""

from __future__ import annotations

from workers.registry import Drain, drain_all, notify, register, registered

__all__ = ["Drain", "drain_all", "notify", "register", "registered"]
