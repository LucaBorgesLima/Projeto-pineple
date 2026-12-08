"""
Roda o pipeline completo, na ordem: bronze -> silver -> gold -> mysql.

Para na primeira etapa que falhar, para não carregar dados incoerentes.

Exemplos:
  python pipeline.py                         # tudo
  python pipeline.py --pular mysql           # sem carregar no banco
  python pipeline.py --pular bronze          # reprocessa sem chamar a API
  python pipeline.py --pular bronze mysql --data 2026-12-03
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

ETAPAS = {
    "bronze": ROOT / "bronze" / "extrair_produtos.py",
    "silver": ROOT / "silver" / "limpeza.py",
    "gold": ROOT / "transform" / "gold.py",
    "mysql": ROOT / "transform" / "mysql.py",
}


def rodar(nome, script, args_extras):
    print(f"\n=== {nome.upper()} ({script.relative_to(ROOT)}) ===", flush=True)
    inicio = time.perf_counter()
    # Cada etapa roda num processo próprio, com o mesmo Python deste script,
    # do mesmo jeito que rodaria à mão.
    resultado = subprocess.run([sys.executable, str(script), *args_extras], cwd=ROOT)
    duracao = time.perf_counter() - inicio
    if resultado.returncode != 0:
        print(f"\n[ERRO] Etapa '{nome}' falhou (código {resultado.returncode}) "
              f"após {duracao:.1f}s. Etapas seguintes não foram executadas.")
        sys.exit(resultado.returncode)
    print(f"[OK] {nome} em {duracao:.1f}s")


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
    print("Etapas:", " -> ".join(a_rodar))

    inicio = time.perf_counter()
    for nome in a_rodar:
        extras = ["--data", args.data] if nome == "gold" and args.data else []
        rodar(nome, ETAPAS[nome], extras)

    print(f"\nPipeline concluído em {time.perf_counter() - inicio:.1f}s.")


if __name__ == "__main__":
    main()
