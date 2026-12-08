# Rastreador de preços Amazon

Pipeline de dados que coleta produtos da busca "Electronics" da Amazon (EUA)
pela API Real-Time Amazon Data (RapidAPI) e monta um histórico diário de preços
em arquitetura medalhão: **Bronze → Silver → Gold → MySQL**.

## Estrutura

```
bronze/
  extrair_produtos.py   busca 3 páginas na API e atualiza raw/
  data_atualizacao.py   colunas de controle por produto (ASIN)
  extrair_cambio.py     cotação USD/BRL (ainda não integrada)
  raw/                  all_amazon_products.json (acumulado) + um snapshot por execução
silver/
  limpeza.py            seleciona/renomeia colunas, converte tipos -> Parquet
transform/
  gold.py               modelo estrela: dim_produto, dim_data, fact_preco_produto
  mysql.py              cria o banco/tabelas e faz upsert da Gold no MySQL
utils/
  log.py                configuração de logging compartilhada
pipeline.py             roda todas as etapas em ordem
```

## Configuração

Requer Python 3.15 e MySQL 8.0.19+ (o upsert usa `INSERT ... AS novo`).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Crie um arquivo `.env` na raiz (ele está no `.gitignore`):

```
RAPIDAPI_KEY=sua_chave
RAPIDAPI_HOST=real-time-amazon-data.p.rapidapi.com
DATABASE_URL=mysql+pymysql://usuario:senha@localhost:3306/amazon
```

O banco indicado na `DATABASE_URL` é criado automaticamente se não existir.

## Como rodar

```powershell
python pipeline.py                      # tudo (chama a API: 3 requisições)
python pipeline.py --pular mysql        # sem carregar no banco
python pipeline.py --pular bronze       # reprocessa sem chamar a API
python pipeline.py --pular bronze mysql --data 2026-12-03
```

O pipeline para na primeira etapa que falhar. Cada etapa também pode ser
rodada sozinha (`python silver/limpeza.py`, etc.).

## Logs

Cada execução grava no console e em `logs/pipeline_AAAA-MM-DD.log`, com um id
comum a todas as etapas. Para ver mais detalhes:

```powershell
$env:LOG_LEVEL = "DEBUG"; python pipeline.py --pular bronze mysql
```

O significado de cada mensagem está em [LOGGING_DOCUMENTACAO.md](LOGGING_DOCUMENTACAO.md).

## Colunas de controle (Bronze)

| Coluna | Significado |
|---|---|
| `data_criacao` | primeira carga em que o produto apareceu |
| `data_atualizacao` | última carga em que título, preço ou nota mudaram |
| `ultima_vez_visto` | última carga em que o produto veio da API |

A Bronze guarda o acumulado de todos os produtos já vistos. A Gold só grava na
`fact_preco_produto` os produtos da **última carga** (maior `ultima_vez_visto`),
para que produtos que saíram da busca não tenham o preço antigo registrado
como se fosse do dia.

## Modelo Gold

- `dim_produto` — `produto_key` (chave estável), `asin`, `titulo`, `url`, `primeira_vez_visto`
- `dim_data` — `data_key` (AAAAMMDD), ano, mês, dia, dia da semana (segunda = 0)
- `fact_preco_produto` — uma linha por produto por dia: preços em USD, desconto,
  nota, avaliações, ofertas, Prime e vendas mínimas no mês

A data da carga é o dia da extração no horário de Brasília. Rodar o pipeline
mais de uma vez no mesmo dia sobrescreve as linhas daquele dia.

## Dados no Git

- `bronze/raw/` e `gold/` são versionados: o histórico de preços depende das
  cargas passadas e não pode ser recriado a partir da API.
- `silver/*.parquet` é ignorado: é recriado a partir da Bronze com
  `python silver/limpeza.py`.
