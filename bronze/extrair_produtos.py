import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_atualizacao import aplicar_data_atualizacao  # noqa: E402
from utils.log import configurar_log, falhar  # noqa: E402

log = configurar_log("bronze")

URL = "https://real-time-amazon-data.p.rapidapi.com/search"
CONSULTA = "Electronics"
PAGINAS = 3
RAW_PATH = ROOT / "bronze" / "raw" / "all_amazon_products.json"
# Abaixo dessa fração da carga anterior, avisa (a API pode ter devolvido pouco)
LIMITE_QUEDA = 0.5


def buscar_pagina(headers, pagina):
    """Busca uma página da API; registra e encerra em caso de erro."""
    params = {"query": CONSULTA, "country": "US", "language": "en_US", "page": pagina}
    inicio = time.perf_counter()
    try:
        resposta = requests.get(URL, headers=headers, params=params, timeout=30)
    except requests.Timeout:
        falhar(log, "Página %d: a API não respondeu em 30s", pagina)
    except requests.ConnectionError as erro:
        falhar(log, "Página %d: falha de conexão com a API: %s", pagina, erro)
    duracao = time.perf_counter() - inicio

    # Erro HTTP (401 chave inválida, 429 limite, 5xx API fora) para a extração
    # antes de gravar qualquer coisa; o corpo cortado mostra a mensagem da API.
    if not resposta.ok:
        falhar(
            log, "Página %d: HTTP %d %s em %.1fs. Resposta: %s",
            pagina, resposta.status_code, resposta.reason, duracao, resposta.text[:300],
        )

    try:
        produtos = resposta.json()["data"]["products"]
    except (ValueError, KeyError, TypeError) as erro:
        falhar(log, "Página %d: resposta sem data.products (%s): %s",
               pagina, erro, resposta.text[:300])

    nivel = log.warning if not produtos else log.info
    nivel("Página %d/%d: %d produtos (HTTP %d, %.1fs)",
          pagina, PAGINAS, len(produtos), resposta.status_code, duracao)
    return produtos


def tamanho_carga_anterior(anteriores):
    """Quantos produtos vieram na carga anterior (maior ultima_vez_visto)."""
    vistos = [p.get("ultima_vez_visto") for p in anteriores if p.get("ultima_vez_visto")]
    if not vistos:
        return None
    ultima = max(vistos)
    return sum(1 for v in vistos if v == ultima)


def main():
    load_dotenv(ROOT / ".env")
    headers = {
        "X-RapidAPI-Key": os.getenv("RAPIDAPI_KEY"),
        "X-RapidAPI-Host": os.getenv("RAPIDAPI_HOST"),
    }
    if not headers["X-RapidAPI-Key"] or not headers["X-RapidAPI-Host"]:
        falhar(log, "Defina RAPIDAPI_KEY e RAPIDAPI_HOST no arquivo .env")

    log.info("Extração iniciada: busca '%s', %d páginas", CONSULTA, PAGINAS)
    todos = []
    for pagina in range(1, PAGINAS + 1):
        todos.extend(buscar_pagina(headers, pagina))

    if not todos:
        falhar(log, "A API não devolveu nenhum produto; nada foi gravado")

    RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
    anteriores = []
    if RAW_PATH.exists():
        with open(RAW_PATH, encoding="utf-8") as f:
            anteriores = json.load(f)
    log.debug("Acumulado anterior: %d produtos em %s", len(anteriores), RAW_PATH.name)

    momento = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    produtos = aplicar_data_atualizacao(anteriores, todos, momento=momento)

    # Resumo da carga
    asins_antes = {p["asin"] for p in anteriores if p.get("asin")}
    nesta_carga = [p for p in produtos if p.get("ultima_vez_visto") == momento]
    asins_agora = {p["asin"] for p in nesta_carga}
    novos = len(asins_agora - asins_antes)
    alterados = sum(1 for p in nesta_carga
                    if p["asin"] in asins_antes and p["data_atualizacao"] == momento)
    sairam = len(asins_antes - asins_agora)
    log.info(
        "Carga: %d recebidos, %d únicos | %d novos, %d alterados, %d sem mudança | "
        "%d fora da busca | acumulado: %d",
        len(todos), len(asins_agora), novos, alterados,
        len(asins_agora) - novos - alterados, sairam, len(produtos),
    )

    anterior = tamanho_carga_anterior(anteriores)
    if anterior and len(asins_agora) < anterior * LIMITE_QUEDA:
        log.warning("Carga bem menor que a anterior: %d produtos agora, %d antes",
                    len(asins_agora), anterior)

    with open(RAW_PATH, "w", encoding="utf-8") as f:
        json.dump(produtos, f, indent=4, ensure_ascii=False)

    snapshot = RAW_PATH.parent / datetime.fromisoformat(momento).strftime(
        "all_amazon_products_%Y-%m-%d_%H-%M-%S-%f.json"
    )
    with open(snapshot, "w", encoding="utf-8") as f:
        json.dump(produtos, f, indent=4, ensure_ascii=False)

    log.info("Gravados %s e snapshot %s", RAW_PATH.name, snapshot.name)


if __name__ == "__main__":
    main()
