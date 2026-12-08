"""
Carga no MySQL: cria o banco e as tabelas se não existirem e faz upsert da
Gold por meio de tabelas de passagem (stg_*).
"""

import os
import re
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, ProgrammingError

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "gold"
sys.path.insert(0, str(ROOT))

from utils.log import configurar_log, falhar  # noqa: E402

log = configurar_log("mysql")
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")
TABELAS = ("dim_data", "dim_produto", "fact_preco_produto")

DDL = [
    """
    CREATE TABLE IF NOT EXISTS dim_produto (
        produto_key        INT PRIMARY KEY,
        asin               VARCHAR(20) NOT NULL UNIQUE,
        titulo             TEXT,
        url                TEXT,
        primeira_vez_visto DATETIME
    ) CHARACTER SET utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS dim_data (
        data_key   INT PRIMARY KEY,
        data       DATE NOT NULL,
        ano        SMALLINT,
        mes        SMALLINT,
        dia        SMALLINT,
        dia_semana SMALLINT
    ) CHARACTER SET utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS fact_preco_produto (
        produto_key        INT NOT NULL,
        data_key           INT NOT NULL,
        atualizado_em      DATETIME,
        preco_usd          DECIMAL(10,2),
        preco_original_usd DECIMAL(10,2),
        menor_oferta_usd   DECIMAL(10,2),
        desconto_pct       DECIMAL(5,2),
        nota               DECIMAL(2,1),
        qtd_avaliacoes     INT,
        qtd_ofertas        INT,
        prime              TINYINT(1),
        vendas_mes_min     INT,
        PRIMARY KEY (produto_key, data_key),
        FOREIGN KEY (produto_key) REFERENCES dim_produto (produto_key),
        FOREIGN KEY (data_key) REFERENCES dim_data (data_key)
    ) CHARACTER SET utf8mb4
    """,
]

UPSERT = [
    """
    INSERT IGNORE INTO dim_data (data_key, data, ano, mes, dia, dia_semana)
    SELECT data_key, data, ano, mes, dia, dia_semana FROM stg_dim_data
    """,
    """
    INSERT INTO dim_produto (produto_key, asin, titulo, url, primeira_vez_visto)
    SELECT produto_key, asin, titulo, url, primeira_vez_visto FROM stg_dim_produto AS novo
    ON DUPLICATE KEY UPDATE
        titulo = novo.titulo,
        url = novo.url,
        primeira_vez_visto = COALESCE(LEAST(dim_produto.primeira_vez_visto, novo.primeira_vez_visto),
                                      dim_produto.primeira_vez_visto, novo.primeira_vez_visto)
    """,
    """
    INSERT INTO fact_preco_produto (
        produto_key, data_key, atualizado_em, preco_usd, preco_original_usd,
        menor_oferta_usd, desconto_pct, nota, qtd_avaliacoes, qtd_ofertas,
        prime, vendas_mes_min
    )
    SELECT produto_key, data_key, atualizado_em, preco_usd, preco_original_usd,
           menor_oferta_usd, desconto_pct, nota, qtd_avaliacoes, qtd_ofertas,
           prime, vendas_mes_min
    FROM stg_fato AS novo
    ON DUPLICATE KEY UPDATE
        atualizado_em      = novo.atualizado_em,
        preco_usd          = novo.preco_usd,
        preco_original_usd = novo.preco_original_usd,
        menor_oferta_usd   = novo.menor_oferta_usd,
        desconto_pct       = novo.desconto_pct,
        nota               = novo.nota,
        qtd_avaliacoes     = novo.qtd_avaliacoes,
        qtd_ofertas        = novo.qtd_ofertas,
        prime              = novo.prime,
        vendas_mes_min     = novo.vendas_mes_min
    """,
]


def garantir_banco(url_texto):
    """Cria o banco indicado na DATABASE_URL se ele ainda não existir."""
    url = make_url(url_texto)
    nome = url.database
    if not nome:
        falhar(log, "A DATABASE_URL precisa informar o nome do banco (.../nome_do_banco)")
    if not re.fullmatch(r"[A-Za-z0-9_]+", nome):
        falhar(log, "Nome de banco inválido: %r. Use só letras, números e _", nome)
    # Nunca registrar a URL crua: ela contém a senha
    log.info("Conectando a %s", url.render_as_string(hide_password=True))

    # Conecta sem escolher banco, para poder criar o banco desejado
    admin = create_engine(url._replace(database=None), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            existe = conn.execute(
                text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :nome"),
                {"nome": nome},
            ).scalar()
            if existe:
                log.debug("Banco '%s' já existe", nome)
            else:
                conn.execute(text(f"CREATE DATABASE `{nome}` CHARACTER SET utf8mb4"))
                log.info("Banco '%s' criado", nome)
    except OperationalError as erro:
        # 1044/1045 = sem permissão / acesso negado; 2003 etc. = servidor inacessível
        codigo = getattr(erro.orig, "args", [None])[0]
        if codigo in (1044, 1045, 1227):
            falhar(log, "Acesso negado ou sem permissão para criar o banco '%s'. Confira usuário e "
                   "senha da DATABASE_URL, ou crie o banco manualmente (CREATE DATABASE %s;). "
                   "Erro do MySQL: %s", nome, nome, erro.orig)
        falhar(log, "Não foi possível conectar ao MySQL. Confira se o servidor está ligado e se "
               "usuário, senha, host e porta da DATABASE_URL estão certos. Erro: %s", erro.orig)
    except ProgrammingError as erro:
        falhar(log, "O usuário da DATABASE_URL não tem permissão para criar o banco '%s'. Crie-o "
               "manualmente (CREATE DATABASE %s;) ou use um usuário com permissão. Erro: %s",
               nome, nome, erro.orig)
    finally:
        admin.dispose()


def ler(nome):
    caminho = GOLD / f"{nome}.parquet"
    if not caminho.exists():
        falhar(log, "Arquivo não encontrado: %s. Rode transform/gold.py antes.", caminho)
    df = pd.read_parquet(caminho)
    log.debug("Lido %s: %d linhas", caminho.name, len(df))
    return df


def para_utc_ingenuo(df, colunas):
    """DATETIME do MySQL não tem fuso: converte para UTC e remove o fuso."""
    df = df.copy()
    for c in colunas:
        df[c] = pd.to_datetime(df[c], utc=True).dt.tz_localize(None)
    return df


def contar(conn):
    return {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in TABELAS}


def main():
    if not DATABASE_URL:
        falhar(log, "Defina DATABASE_URL no arquivo .env")

    dim_produto = para_utc_ingenuo(ler("dim_produto"), ["primeira_vez_visto"])
    dim_data = ler("dim_data")
    fato = para_utc_ingenuo(ler("fact_preco_produto"), ["atualizado_em"])

    garantir_banco(DATABASE_URL)
    engine = create_engine(DATABASE_URL)

    with engine.begin() as conn:
        for comando in DDL:
            conn.execute(text(comando))
        antes = contar(conn)
    log.debug("Tabelas garantidas. Linhas antes da carga: %s", antes)

    # Tabelas de passagem. CREATE/DROP fazem commit implícito no MySQL, então
    # só os três upserts abaixo são de fato atômicos.
    try:
        with engine.begin() as conn:
            dim_data.to_sql("stg_dim_data", conn, if_exists="replace", index=False)
            dim_produto.to_sql("stg_dim_produto", conn, if_exists="replace", index=False)
            fato.to_sql("stg_fato", conn, if_exists="replace", index=False)
            log.debug("Passagem enviada: dim_data=%d, dim_produto=%d, fato=%d linhas",
                      len(dim_data), len(dim_produto), len(fato))
            for tabela, comando in zip(TABELAS, UPSERT):
                afetadas = conn.execute(text(comando)).rowcount
                # No MySQL, rowcount conta 1 por linha inserida e 2 por linha alterada
                log.debug("Upsert %s: rowcount %d", tabela, afetadas)
    except Exception:
        log.exception("Falha na carga; os upserts foram desfeitos (as tabelas stg_* podem ter ficado)")
        raise SystemExit(1)

    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS stg_dim_data, stg_dim_produto, stg_fato"))
        depois = contar(conn)

    for tabela in TABELAS:
        log.info("%s: %d linhas (+%d novas)", tabela, depois[tabela], depois[tabela] - antes[tabela])


if __name__ == "__main__":
    main()