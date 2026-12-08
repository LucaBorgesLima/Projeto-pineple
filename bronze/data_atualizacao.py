import logging
from datetime import datetime, timezone

# Logger sem configuração própria: quem chama (extrair_produtos.py) configura.
log = logging.getLogger("bronze")

# data_criacao: primeira carga em que o produto apareceu
# data_atualizacao: última carga em que um campo relevante mudou
# ultima_vez_visto: última carga em que o produto veio da API (produtos que
#   saíram da busca continuam no acumulado, mas com valor antigo aqui)
CAMPOS_CONTROLE = ("data_criacao", "data_atualizacao", "ultima_vez_visto")
CAMPOS_RELEVANTES = ("product_title", "product_price", "product_star_rating")  # ajuste


def agora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sem_controle(produto):
    return {k: v for k, v in produto.items() if k not in CAMPOS_CONTROLE}


def _campos_alterados(anterior, atual):
    return [c for c in CAMPOS_RELEVANTES if anterior.get(c) != atual.get(c)]


def aplicar_data_atualizacao(anteriores, atuais, momento=None):
    momento = momento or agora()
    resultado = {p["asin"]: p for p in anteriores if p.get("asin")}
    vistos_nesta_carga = set()

    for produto in atuais:
        registro = _sem_controle(produto)
        asin = registro.get("asin")
        if not asin:
            log.warning("Produto sem ASIN ignorado: %s", str(registro.get("product_title"))[:80])
            continue
        if asin in vistos_nesta_carga:
            log.debug("ASIN %s veio repetido na mesma carga; fica a última ocorrência", asin)
        vistos_nesta_carga.add(asin)

        anterior = resultado.get(asin)
        if anterior is None:
            registro["data_criacao"] = momento
            registro["data_atualizacao"] = momento
            log.debug("Novo produto %s: %s", asin, str(registro.get("product_title"))[:60])
        else:
            criacao = anterior.get("data_criacao") or momento
            registro["data_criacao"] = criacao
            alterados = _campos_alterados(anterior, registro)
            if alterados:
                registro["data_atualizacao"] = momento
                log.debug(
                    "Produto %s mudou: %s", asin,
                    ", ".join(f"{c} {anterior.get(c)!r} -> {registro.get(c)!r}" for c in alterados),
                )
            else:
                registro["data_atualizacao"] = anterior.get("data_atualizacao") or criacao
        registro["ultima_vez_visto"] = momento
        resultado[asin] = registro

    return list(resultado.values())
