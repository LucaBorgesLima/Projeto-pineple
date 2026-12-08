

import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.log import configurar_log, falhar  # noqa: E402

log = configurar_log("cambio")

URL = "https://economia.awesomeapi.com.br/last/USD-BRL,EUR-BRL"


def main():
    try:
        resposta = requests.get(URL, timeout=30)
    except requests.RequestException as erro:
        falhar(log, "Falha ao consultar a cotação: %s", erro)

    if not resposta.ok:
        falhar(log, "API de câmbio respondeu HTTP %d: %s",
               resposta.status_code, resposta.text[:300])

    dados = resposta.json()
    log.info("Cotação: USD/BRL %s | EUR/BRL %s",
             dados["USDBRL"]["bid"], dados["EURBRL"]["bid"])
    return dados


if __name__ == "__main__":
    main()
