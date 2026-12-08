

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]                 # raiz do projeto
sys.path.insert(0, str(ROOT))

from utils.log import configurar_log, falhar  # noqa: E402

log = configurar_log("silver")
BRONZE_RAW = ROOT / "bronze" / "raw" / "all_amazon_products.json"
SILVER_DIR = ROOT / "silver"
FUSO = "America/Sao_Paulo"
# Acima dessa fração de produtos sem preço na última carga, avisa
LIMITE_SEM_PRECO = 0.2


def carregar_bronze(caminho: Path = BRONZE_RAW) -> pd.DataFrame:
    """Carrega o JSON bruto da Bronze e retorna um DataFrame."""
    if not caminho.exists():
        falhar(log, "Arquivo da Bronze não encontrado: %s. Rode bronze/extrair_produtos.py antes.", caminho)
    with open(caminho, "r", encoding="utf-8") as f:
        dados = json.load(f)
    if not dados:
        falhar(log, "Arquivo da Bronze está vazio: %s", caminho)
    df = pd.DataFrame(dados)
    log.info("Lidos %d produtos de %s (%d colunas)", len(df), caminho.name, df.shape[1])
    return df


def selecionar_colunas(df: pd.DataFrame) -> pd.DataFrame:
    colunas = [
        "asin",
        "product_title",
        "product_url",
        "product_price",
        "product_original_price",
        "product_minimum_offer_price",
        "product_star_rating",
        "product_num_ratings",
        "product_num_offers",
        "sales_volume",
        "is_prime",
        "data_atualizacao",
        "data_criacao",
        "ultima_vez_visto",
    ]
    # Cargas antigas da Bronze não têm ultima_vez_visto: a coluna entra vazia.
    if "ultima_vez_visto" not in df.columns:
        log.warning("Bronze sem ultima_vez_visto (carga antiga): a Gold vai usar todos os produtos")
        df = df.assign(ultima_vez_visto=None)

    faltando = [c for c in colunas if c not in df.columns]
    if faltando:
        falhar(log, "A Bronze não tem as colunas esperadas: %s (a API mudou o formato?)",
               ", ".join(faltando))

    sem_asin = int(df["asin"].isna().sum())
    if sem_asin:
        log.warning("%d produtos sem ASIN descartados", sem_asin)
        df = df[df["asin"].notna()]

    antes = len(df)
    df = df[colunas].drop_duplicates(subset="asin").copy()
    if len(df) < antes:
        log.warning("%d linhas com ASIN repetido removidas", antes - len(df))
    return df


def renomear_colunas(df: pd.DataFrame) -> pd.DataFrame:
    """Renomeia as colunas do ingles para portugues."""
    novos_nomes = {
        "asin": "asin",
        "product_title": "titulo",
        "product_url": "url",
        "product_price": "preco_usd",
        "product_original_price": "preco_original_usd",
        "product_minimum_offer_price": "menor_oferta_usd",
        "currency": "moeda",
        "unit_price": "preco_unitario_usd",
        "unit_count": "qtd_unidades",
        "product_star_rating": "nota",
        "product_num_ratings": "qtd_avaliacoes",
        "product_num_offers": "qtd_ofertas",
        "product_photo": "url_foto",
        "is_best_seller": "mais_vendido",
        "is_amazon_choice": "escolha_amazon",
        "is_prime": "prime",
        "climate_pledge_friendly": "selo_sustentavel",
        "sales_volume": "volume_vendas",
        "delivery": "entrega",
        "has_variations": "tem_variacoes",
        "product_byline": "descricao_curta",
        "book_format": "formato",
        "product_availability": "disponibilidade",
    }
    return df.rename(columns=novos_nomes)


def converter_precos(df: pd.DataFrame) -> pd.DataFrame:
    """Converte colunas de preco/nota de string (ex: '$199,00') para float."""
    colunas_price = ["preco_usd", "preco_original_usd", "menor_oferta_usd", "nota"]
    for col in colunas_price:
        if col not in df.columns:
            continue
        # So converte se a coluna ainda estiver como texto (object ou string dtype).
        # Valores ausentes (None/NaN) viram NaN.
        if pd.api.types.is_string_dtype(df[col]):
            texto = (
                df[col]
                .astype(str)
                .str.replace("$", "", regex=False)
                .str.replace(",", "", regex=False)
                .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
            )
            numero = pd.to_numeric(texto, errors="coerce")
            # Valores que existiam mas não viraram número (ex.: "See price in cart")
            invalidos = texto.notna() & numero.isna()
            if invalidos.any():
                log.warning("%s: %d valores não numéricos viraram nulos, ex.: %s",
                            col, int(invalidos.sum()), df.loc[invalidos, col].unique()[:3].tolist())
            df[col] = numero.astype(float)
    return df


def converter_datas(df: pd.DataFrame) -> pd.DataFrame:
    colunas_datetime = ["data_criacao", "data_atualizacao", "ultima_vez_visto"]
    for col in colunas_datetime:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], utc=True, format="ISO8601")
    return df


def salvar_silver(df: pd.DataFrame, diretorio: Path = SILVER_DIR) -> None:
    """Grava os arquivos Parquet na camada Silver."""
    diretorio.mkdir(parents=True, exist_ok=True)

    visto = df["ultima_vez_visto"] if "ultima_vez_visto" in df else None
    if visto is not None and visto.notna().any():
        dia = visto.max().tz_convert(FUSO)
    else:
        dia = pd.Timestamp.now(tz=FUSO)

    df.to_parquet(diretorio / "produtos_atual.parquet", index=False)
    df.to_parquet(diretorio / f"produtos_{dia:%Y-%m-%d}.parquet", index=False)

    log.info("%d linhas salvas em %s (produtos_atual e produtos_%s)",
             len(df), diretorio.name, f"{dia:%Y-%m-%d}")


def limpar(caminho_bronze: Path = BRONZE_RAW, diretorio_silver: Path = SILVER_DIR) -> pd.DataFrame:
    """Executa o pipeline completo de limpeza da camada Silver."""
    df = carregar_bronze(caminho_bronze)
    log.debug("Tipos lidos da Bronze: %s", _tipos(df))

    df = selecionar_colunas(df)
    df = renomear_colunas(df)
    df = converter_precos(df)
    df = converter_datas(df)
    validar(df)

    salvar_silver(df, diretorio_silver)

    log.debug("Tipos após limpeza: %s", _tipos(df))
    nulos = df.isna().sum()
    log.debug("Nulos por coluna: %s",
              ", ".join(f"{c}={n}" for c, n in nulos.items() if n) or "nenhum")

    return df


def _tipos(df: pd.DataFrame) -> str:
    return ", ".join(f"{c}={t}" for c, t in df.dtypes.astype(str).items())


def validar(df: pd.DataFrame) -> None:
    """Confere a qualidade dos produtos da última carga (os que vão para a fato)."""
    visto = df["ultima_vez_visto"]
    ultima = df[visto == visto.max()] if visto.notna().any() else df
    log.info("Produtos da última carga: %d de %d no acumulado", len(ultima), len(df))

    sem_preco = int(ultima["preco_usd"].isna().sum())
    if sem_preco:
        fracao = sem_preco / len(ultima)
        nivel = log.warning if fracao > LIMITE_SEM_PRECO else log.info
        nivel("%d produtos da última carga sem preço (%.0f%%)", sem_preco, fracao * 100)

    fora = ultima[(ultima["nota"] < 0) | (ultima["nota"] > 5)]
    if len(fora):
        log.warning("%d produtos com nota fora de 0-5: %s", len(fora), fora["asin"].tolist()[:5])


def main() -> None:
    limpar()


if __name__ == "__main__":
    main()
