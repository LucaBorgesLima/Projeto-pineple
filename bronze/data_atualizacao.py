from datetime import datetime, timezone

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


def _mudou(anterior, atual):
    return any(anterior.get(c) != atual.get(c) for c in CAMPOS_RELEVANTES)


def aplicar_data_atualizacao(anteriores, atuais, momento=None):
    momento = momento or agora()
    resultado = {p["asin"]: p for p in anteriores if p.get("asin")}

    for produto in atuais:
        registro = _sem_controle(produto)
        asin = registro.get("asin")
        if not asin:
            continue

        anterior = resultado.get(asin)
        if anterior is None:
            registro["data_criacao"] = momento
            registro["data_atualizacao"] = momento
        else:
            criacao = anterior.get("data_criacao") or momento
            registro["data_criacao"] = criacao
            registro["data_atualizacao"] = (
                momento if _mudou(anterior, registro)
                else anterior.get("data_atualizacao") or criacao
            )
        registro["ultima_vez_visto"] = momento
        resultado[asin] = registro

    return list(resultado.values())