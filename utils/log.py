

from __future__ import annotations

import logging
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs"
VAR_EXECUCAO = "PIPELINE_EXECUCAO"
FORMATO = "%(asctime)s | %(levelname)-8s | %(execucao)s | %(name)-6s | %(message)s"
FORMATO_DATA = "%Y-%m-%d %H:%M:%S"


def id_execucao() -> str:
    """Id da execução atual; cria um (e guarda no ambiente) se não houver."""
    if not os.environ.get(VAR_EXECUCAO):
        os.environ[VAR_EXECUCAO] = uuid.uuid4().hex[:8]
    return os.environ[VAR_EXECUCAO]


class _FiltroExecucao(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.execucao = id_execucao()
        return True


def configurar_log(nome: str) -> logging.Logger:
    """Configura o logging do processo (uma vez) e devolve o logger da etapa."""
    raiz = logging.getLogger()
    if not getattr(raiz, "_pineple_configurado", False):
        nivel = os.environ.get("LOG_LEVEL", "INFO").upper()
        raiz.setLevel(getattr(logging, nivel, logging.INFO))

        formato = logging.Formatter(FORMATO, FORMATO_DATA)
        filtro = _FiltroExecucao()

        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(formato)
        console.addFilter(filtro)
        raiz.addHandler(console)

        # Um arquivo por dia, sem rotação: as etapas rodam em processos
        # separados e, no Windows, renomear um arquivo aberto por outro
        # processo falha.
        LOG_DIR.mkdir(exist_ok=True)
        arquivo = logging.FileHandler(
            LOG_DIR / f"pipeline_{datetime.now():%Y-%m-%d}.log", encoding="utf-8"
        )
        arquivo.setFormatter(formato)
        arquivo.addFilter(filtro)
        raiz.addHandler(arquivo)

        # Bibliotecas barulhentas só aparecem a partir de WARNING
        for lib in ("urllib3", "sqlalchemy"):
            logging.getLogger(lib).setLevel(logging.WARNING)

        def _excecao_nao_tratada(tipo, valor, tb):
            if issubclass(tipo, KeyboardInterrupt):
                sys.__excepthook__(tipo, valor, tb)
                return
            logging.getLogger(nome).critical(
                "Erro não tratado: %s: %s", tipo.__name__, valor, exc_info=(tipo, valor, tb)
            )

        sys.excepthook = _excecao_nao_tratada
        raiz._pineple_configurado = True

    return logging.getLogger(nome)


def falhar(log: logging.Logger, mensagem: str, *args) -> None:
    """Registra um ERROR e encerra o processo com código 1."""
    log.error(mensagem, *args)
    raise SystemExit(1)
