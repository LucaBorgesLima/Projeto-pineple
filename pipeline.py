"""
Roda o pipeline completo, na ordem: bronze -> silver -> gold -> mysql.

Para na primeira etapa que falhar, para não carregar dados incoerentes.

Exemplos:
  python pipeline.py                         # tudo
  python pipeline.py --pular mysql           # sem carregar no banco
  python pipeline.py --pular bronze          # reprocessa sem chamar a API
  python pipeline.py --pular bronze mysql --data 2026-12-03

Logs: console e logs/pipeline_AAAA-MM-DD.log. Todas as etapas de uma execução
compartilham o mesmo id (coluna depois do nível). LOG_LEVEL=DEBUG mostra mais.
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from utils.log import configurar_log, id_execucao  # noqa: E402

log = configurar_log("pipe")

ETAPAS = {
    "bronze": ROOT / "bronze" / "extrair_produtos.py",
    "silver": ROOT / "silver" / "limpeza.py",
    "gold": ROOT / "transform" / "gold.py",
    "mysql": ROOT / "transform" / "mysql.py",
}


def rodar(nome, script, args_extras):
    log.info("=== Etapa %s iniciada (%s)", nome, script.relative_to(ROOT).as_posix())
    inicio = time.perf_counter()
    # Cada etapa roda num processo próprio, com o mesmo Python deste script,
    # do mesmo jeito que rodaria à mão. O ambiente herdado leva o id da execução.
    resultado = subprocess.run([sys.executable, str(script), *args_extras], cwd=ROOT)
    duracao = time.perf_counter() - inicio
    if resultado.returncode != 0:
        log.error("Etapa %s falhou (código %d) após %.1fs. Etapas seguintes não foram "
                  "executadas; veja as linhas acima com o mesmo id.",
                  nome, resultado.returncode, duracao)
        sys.exit(resultado.returncode)
    log.info("Etapa %s concluída em %.1fs", nome, duracao)


def main():
    parser = argparse.ArgumentParser(description="Roda o pipeline bronze -> silver -> gold -> mysql")
    parser.add_argument(
        "--pular", nargs="+", choices=ETAPAS, default=[], metavar="ETAPA",
        help=f"etapas a pular: {', '.join(ETAPAS)}",
    )
    parser.add_argument(
        "--data",
        help="data da carga para a gold, AAAA-MM-DD (padrão: dia da última extração da bronze)",
    )
    args = parser.parse_args()

    a_rodar = [nome for nome in ETAPAS if nome not in args.pular]
    if not a_rodar:
        parser.error("nenhuma etapa para rodar")
    id_execucao()  # garante o id no ambiente antes de criar os subprocessos
    log.info("Pipeline iniciado: %s | log em logs/pipeline_%s.log",
             " -> ".join(a_rodar), time.strftime("%Y-%m-%d"))

    inicio = time.perf_counter()
    for nome in a_rodar:
        extras = ["--data", args.data] if nome == "gold" and args.data else []
        rodar(nome, ETAPAS[nome], extras)

    log.info("Pipeline concluído em %.1fs", time.perf_counter() - inicio)


if __name__ == "__main__":
    main()
