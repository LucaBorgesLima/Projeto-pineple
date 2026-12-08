"""
Camada Gold: monta o modelo estrela (dim_produto, dim_data, fact_preco_produto)
a partir da Silver. A fato recebe só os produtos da última carga da Bronze.
"""

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.log import configurar_log, falhar  # noqa: E402

log = configurar_log("gold")
SILVER = ROOT / "silver" / "produtos_atual.parquet"
GOLD = ROOT / "gold"
FUSO = "America/Sao_Paulo"


def vendas_minimas(texto):
    """'10K+ bought in past month' -> 10000; '200+ bought in past month' -> 200."""
    if pd.isna(texto):
        return pd.NA
    m = re.match(r"\s*(\d+)\s*([Kk]?)\+", texto)
    if not m:
        return pd.NA
    return int(m.group(1)) * (1000 if m.group(2) else 1)


def montar_dim_data(data_carga):
    d = pd.Timestamp(data_carga)
    nova = pd.DataFrame({
        "data_key": [int(d.strftime("%Y%m%d"))],
        "data": [d.date()],
        "ano": [d.year],
        "mes": [d.month],
        "dia": [d.day],
        "dia_semana": [d.day_of_week],  # segunda = 0
    })
    caminho = GOLD / "dim_data.parquet"
    if caminho.exists():
        nova = pd.concat([pd.read_parquet(caminho), nova], ignore_index=True)
    return (
        nova.drop_duplicates(subset="data_key", keep="last")
        .sort_values("data_key")
        .reset_index(drop=True)
    )


def montar_dim_produto(silver):
    novos = (
        silver[["asin", "titulo", "url", "data_criacao"]]
        .rename(columns={"data_criacao": "primeira_vez_visto"})
        .set_index("asin")
    )
    caminho = GOLD / "dim_produto.parquet"

    if not caminho.exists():
        dim = novos.sort_index().reset_index()
        dim.insert(0, "produto_key", range(1, len(dim) + 1))
        return dim

    antigo = pd.read_parquet(caminho).set_index("asin")
    comuns = antigo.index.intersection(novos.index)
    antigo.loc[comuns, ["titulo", "url"]] = novos.loc[comuns, ["titulo", "url"]]

    so_novos = novos.loc[novos.index.difference(antigo.index)].copy()
    proximo = int(antigo["produto_key"].max()) + 1
    so_novos.insert(0, "produto_key", range(proximo, proximo + len(so_novos)))

    dim = pd.concat([antigo, so_novos]).reset_index()
    return dim[["produto_key", "asin", "titulo", "url", "primeira_vez_visto"]]


def produtos_da_ultima_carga(silver):
    """Só os produtos que vieram da API na carga mais recente da Bronze.

    A Bronze guarda o acumulado de todos os produtos já vistos; os que saíram
    da busca não podem entrar na fato com o preço antigo como se fosse de hoje.
    Sem ultima_vez_visto (dados de antes dessa coluna), usa todos.
    """
    visto = silver["ultima_vez_visto"] if "ultima_vez_visto" in silver else None
    if visto is None or visto.isna().all():
        return silver
    return silver[visto == visto.max()]


def data_da_ultima_carga(silver):
    """Dia (em Brasília) da carga mais recente da Bronze, ou None."""
    if "ultima_vez_visto" not in silver or silver["ultima_vez_visto"].isna().all():
        return None
    return silver["ultima_vez_visto"].max().tz_convert(FUSO).date()


def montar_fato(silver, dim_produto, data_key):
    f = produtos_da_ultima_carga(silver).merge(dim_produto[["asin", "produto_key"]], on="asin", how="left")
    f["data_key"] = data_key
    f["desconto_pct"] = ((1 - f["preco_usd"] / f["preco_original_usd"]) * 100).round(2)
    f["vendas_mes_min"] = f["volume_vendas"].map(vendas_minimas).astype("Int64")
    f = f.rename(columns={"data_atualizacao": "atualizado_em"})
    f = f[[
        "produto_key", "data_key", "atualizado_em",
        "preco_usd", "preco_original_usd", "menor_oferta_usd", "desconto_pct",
        "nota", "qtd_avaliacoes", "qtd_ofertas", "prime", "vendas_mes_min",
    ]]

    log.info("Fato do dia %d: %d produtos", data_key, len(f))
    sem_preco = int(f["preco_usd"].isna().sum())
    if sem_preco:
        log.info("%d produtos do dia sem preço (preco_usd nulo)", sem_preco)
    negativos = f[f["desconto_pct"] < 0]
    if len(negativos):
        log.warning("%d produtos com preço acima do original (desconto negativo), produto_key: %s",
                    len(negativos), negativos["produto_key"].tolist()[:5])
    nao_lidos = f["vendas_mes_min"].isna() & produtos_da_ultima_carga(silver)["volume_vendas"].notna().to_numpy()
    if nao_lidos.any():
        log.warning("%d textos de volume de vendas não reconhecidos, ex.: %s", int(nao_lidos.sum()),
                    produtos_da_ultima_carga(silver)["volume_vendas"][nao_lidos.to_numpy()].tolist()[:3])

    caminho = GOLD / "fact_preco_produto.parquet"
    if caminho.exists():
        antiga = pd.read_parquet(caminho)
        ja_existia = int((antiga["data_key"] == data_key).sum())
        if ja_existia:
            log.warning("Dia %d já estava na fato (%d linhas): reprocessando, as linhas do dia "
                        "serão substituídas", data_key, ja_existia)
        f = pd.concat([antiga, f], ignore_index=True)
    return (
        f.drop_duplicates(subset=["produto_key", "data_key"], keep="last")
        .sort_values(["data_key", "produto_key"])
        .reset_index(drop=True)
    )


def main(data_carga=None):
    if not SILVER.exists():
        falhar(log, "Silver não encontrada: %s. Rode silver/limpeza.py antes.", SILVER)
    silver = pd.read_parquet(SILVER)
    log.info("Lidos %d produtos da Silver", len(silver))
    repetidos = silver.loc[silver["asin"].duplicated(), "asin"]
    if len(repetidos):
        falhar(log, "A Silver tem %d ASIN repetidos (ex.: %s); corrija antes de montar a Gold.",
               len(repetidos), repetidos.tolist()[:5])

    # Sem --data: usa o dia em que a Bronze foi extraída, não o dia de hoje,
    # para a fato não receber a data errada se a Gold rodar outro dia.
    if data_carga is not None:
        log.info("Data da carga: %s (informada com --data)", data_carga)
    elif (data_carga := data_da_ultima_carga(silver)) is not None:
        log.info("Data da carga: %s (dia da última extração da Bronze)", data_carga)
    else:
        data_carga = pd.Timestamp.now(tz=FUSO).date()
        log.warning("Data da carga: %s (hoje). A Silver não tem ultima_vez_visto, então não dá "
                    "para saber o dia da extração; confira se é o dia certo ou use --data.",
                    data_carga)

    GOLD.mkdir(exist_ok=True)
    data_key = int(pd.Timestamp(data_carga).strftime("%Y%m%d"))

    produtos_antes = len(pd.read_parquet(GOLD / "dim_produto.parquet"))         if (GOLD / "dim_produto.parquet").exists() else 0

    dim_data = montar_dim_data(data_carga)
    dim_produto = montar_dim_produto(silver)
    fato = montar_fato(silver, dim_produto, data_key)

    if fato["produto_key"].isna().any():
        falhar(log, "%d linhas da fato sem produto_key; nada foi gravado.",
               int(fato["produto_key"].isna().sum()))

    dim_data.to_parquet(GOLD / "dim_data.parquet", index=False)
    dim_produto.to_parquet(GOLD / "dim_produto.parquet", index=False)
    fato.to_parquet(GOLD / "fact_preco_produto.parquet", index=False)

    log.info("dim_produto: %d produtos (%d novos)", len(dim_produto), len(dim_produto) - produtos_antes)
    log.info("dim_data: %d dia(s)", len(dim_data))
    log.info("fact_preco_produto: %d linhas em %d dia(s) de carga",
             len(fato), fato["data_key"].nunique())
    log.debug("Arquivos gravados em %s", GOLD)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data",
        help="data da carga, AAAA-MM-DD (padrão: dia da última extração da Bronze, em Brasília)",
    )
    args = parser.parse_args()
    main(pd.Timestamp(args.data).date() if args.data else None)