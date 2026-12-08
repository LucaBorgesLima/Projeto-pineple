

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]                 # raiz do projeto
BRONZE_RAW = ROOT / "bronze" / "raw" / "all_amazon_products.json"
SILVER_DIR = ROOT / "silver"
FUSO = "America/Sao_Paulo"


def carregar_bronze(caminho: Path = BRONZE_RAW) -> pd.DataFrame:
    """Carrega o JSON bruto da Bronze e retorna um DataFrame."""
    with open(caminho, "r", encoding="utf-8") as f:
        dados = json.load(f)
    return pd.DataFrame(dados)


def selecionar_colunas(df: pd.DataFrame) -> pd.DataFrame:
    """Mantem so as colunas relevantes e remove duplicatas por ASIN."""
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
        df = df.assign(ultima_vez_visto=None)
    return df[colunas].drop_duplicates(subset="asin").copy()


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
        # Valores ausentes (None/NaN) viram NaN apos o astype(float).
        if pd.api.types.is_string_dtype(df[col]):
            df[col] = (
                df[col]
                .astype(str)
                .str.replace("$", "", regex=False)
                .str.replace(",", "", regex=False)
                .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
                .astype(float)
            )
    return df


def converter_datas(df: pd.DataFrame) -> pd.DataFrame:
    """Converte colunas de data/hora para datetime com fuso UTC."""
    # Sem checar o dtype: no pandas 3 texto não é mais "object", e
    # to_datetime já não faz nada com colunas que já são datetime.
    # ISO8601 porque a Bronze grava horários com e sem fração de segundo.
    colunas_datetime = ["data_criacao", "data_atualizacao", "ultima_vez_visto"]
    for col in colunas_datetime:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], utc=True, format="ISO8601")
    return df


def salvar_silver(df: pd.DataFrame, diretorio: Path = SILVER_DIR) -> None:
    """Grava os arquivos Parquet na camada Silver."""
    diretorio.mkdir(parents=True, exist_ok=True)

    # O snapshot leva o dia da extração da Bronze em Brasília (o mesmo dia que
    # a Gold usa como data_key), não o dia em que a Silver rodou.
    visto = df["ultima_vez_visto"] if "ultima_vez_visto" in df else None
    if visto is not None and visto.notna().any():
        dia = visto.max().tz_convert(FUSO)
    else:
        dia = pd.Timestamp.now(tz=FUSO)

    df.to_parquet(diretorio / "produtos_atual.parquet", index=False)
    df.to_parquet(diretorio / f"produtos_{dia:%Y-%m-%d}.parquet", index=False)

    print(f"{len(df)} linhas salvas em {diretorio.resolve()}")


def limpar(caminho_bronze: Path = BRONZE_RAW, diretorio_silver: Path = SILVER_DIR) -> pd.DataFrame:
    """Executa o pipeline completo de limpeza da camada Silver."""
    df = carregar_bronze(caminho_bronze)
    print("Colunas e tipos apos leitura do bronze:")
    print(df.dtypes)

    df = selecionar_colunas(df)
    df = renomear_colunas(df)
    df = converter_precos(df)
    df = converter_datas(df)

    salvar_silver(df, diretorio_silver)

    print("\nColunas e tipos apos limpeza:")
    print(df.dtypes)
    print("\nContagem de valores ausentes por coluna:")
    print(df.isna().sum())

    return df


def main() -> None:
    limpar()


if __name__ == "__main__":
    main()
