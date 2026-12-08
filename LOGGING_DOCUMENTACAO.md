# Documentação de logs

Todas as etapas usam o módulo `logging` do Python, configurado em um só lugar:
[`utils/log.py`](utils/log.py).

## Como funciona

| Item | Comportamento |
|---|---|
| Onde aparecem | No console (stdout) **e** em `logs/pipeline_AAAA-MM-DD.log` (um arquivo por dia, em UTF-8). A pasta `logs/` está no `.gitignore`. |
| Nível | Variável `LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`). Padrão: `INFO`. |
| Id da execução | O `pipeline.py` gera um id de 8 caracteres e o repassa às etapas pela variável `PIPELINE_EXECUCAO`. Todas as linhas de uma rodada (bronze, silver, gold, mysql) têm o mesmo id. Rodando um script sozinho, ele gera o próprio id. |
| Erros não tratados | Viram uma linha `CRITICAL` com o traceback completo no arquivo de log. |
| Falhas previstas | Viram uma linha `ERROR` com a explicação, e o processo sai com código 1 (função `falhar`). |
| Segredos | A `DATABASE_URL` aparece sempre com a senha trocada por `***`. A chave da RapidAPI nunca é registrada. |

Formato de cada linha:

```
2026-12-08 18:50:46 | INFO     | a921e083 | gold   | dim_produto: 62 produtos (0 novos)
data e hora local   | nível    | execução | etapa  | mensagem
```

Para achar tudo de uma execução que falhou:

```powershell
Select-String -Path logs\pipeline_2026-12-08.log -Pattern "a921e083"
```

### Quando usar cada nível

- **DEBUG**: detalhes para investigar (tipos das colunas, cada produto que mudou, contagens internas). Desligado por padrão.
- **INFO**: o andamento normal (quantos produtos, quais arquivos, quanto tempo).
- **WARNING**: algo estranho que **não** impede a execução, mas pede atenção.
- **ERROR**: a etapa não pôde continuar; o processo sai com código 1 e o pipeline para.
- **CRITICAL**: erro inesperado (bug ou situação não prevista), com traceback.

---

## pipeline.py (etapa `pipe`)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| INFO | `Pipeline iniciado: silver -> gold \| log em logs/pipeline_….log` | Sempre, no início | Mostra quais etapas vão rodar (depois do `--pular`) e onde fica o arquivo de log. |
| INFO | `=== Etapa gold iniciada (transform/gold.py)` | Antes de cada etapa | Separa visualmente as etapas e mostra qual script rodou. |
| INFO | `Etapa gold concluída em 1.7s` | Etapa terminou com código 0 | Tempo de cada etapa: mostra qual está ficando lenta. |
| ERROR | `Etapa mysql falhou (código 1) após 3.6s. Etapas seguintes não foram executadas…` | Etapa terminou com erro | Diz onde o pipeline parou. A causa está na linha `ERROR` logo acima, da própria etapa, com o mesmo id. |
| INFO | `Pipeline concluído em 4.9s` | Todas as etapas deram certo | Confirma o fim e o tempo total. |

## bronze/extrair_produtos.py (etapa `bronze`)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| INFO | `Extração iniciada: busca 'Electronics', 3 páginas` | Início | Registra o que foi pedido à API. |
| INFO | `Página 1/3: 16 produtos (HTTP 200, 0.8s)` | Cada página com produtos | Quantos produtos cada página trouxe e o tempo de resposta da API. |
| WARNING | `Página 2/3: 0 produtos (HTTP 200, …)` | A página veio vazia | A API respondeu, mas sem produtos: a busca pode ter mudado ou a cota estar degradada. |
| ERROR | `Página 2: HTTP 429 Too Many Requests em 0.3s. Resposta: {"message": …}` | A API respondeu com erro (4xx/5xx) | Mostra o código e a mensagem da API (até 300 caracteres). 401/403 = chave inválida; 429 = limite de requisições; 5xx = problema na API. Nada é gravado. |
| ERROR | `Página 1: a API não respondeu em 30s` | Tempo esgotado | A API está lenta ou fora do ar. |
| ERROR | `Página 1: falha de conexão com a API: …` | Sem rede, DNS, etc. | Problema de conexão na sua máquina ou na API. |
| ERROR | `Página 1: resposta sem data.products (…)` | A resposta veio em outro formato | A API mudou o formato do JSON. |
| ERROR | `Defina RAPIDAPI_KEY e RAPIDAPI_HOST no arquivo .env` | Variáveis ausentes | Configuração faltando. |
| ERROR | `A API não devolveu nenhum produto; nada foi gravado` | As 3 páginas vieram vazias | Evita gravar uma carga vazia na Bronze. |
| DEBUG | `Acumulado anterior: 62 produtos em all_amazon_products.json` | Antes de juntar | Tamanho do acumulado antes desta carga. |
| INFO | `Carga: 48 recebidos, 48 únicos \| 2 novos, 19 alterados, 27 sem mudança \| 14 fora da busca \| acumulado: 62` | Depois de juntar com o acumulado | **Resumo principal da Bronze**: quantos produtos são novos, quantos mudaram de título, preço ou nota, quantos saíram da busca e o tamanho do acumulado. |
| WARNING | `Carga bem menor que a anterior: 10 produtos agora, 48 antes` | Esta carga tem menos da metade da anterior | Sinal de problema na API ou na busca; a fato do dia vai ficar com poucos produtos. |
| INFO | `Gravados all_amazon_products.json e snapshot all_amazon_products_….json` | Fim | Confirma os arquivos gravados e o nome do snapshot da execução. |

### bronze/data_atualizacao.py (etapa `bronze`, chamado pela extração)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| DEBUG | `Novo produto B0…: Apple AirPods Pro 3…` | Produto nunca visto antes | Lista os produtos que entraram no acumulado. |
| DEBUG | `Produto B0FQFB8FMG mudou: product_price '$149.00' -> '$1.00'` | Título, preço ou nota mudou | Mostra exatamente o que mudou. Responde "por que a `data_atualizacao` deste produto mudou?". |
| DEBUG | `ASIN B0… veio repetido na mesma carga; fica a última ocorrência` | O mesmo produto em duas páginas | Explica por que "recebidos" é maior que "únicos". |
| WARNING | `Produto sem ASIN ignorado: …` | A API mandou um item sem ASIN | O item é descartado; o título ajuda a identificar o que veio errado. |

### bronze/extrair_cambio.py (etapa `cambio`, fora do pipeline)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| INFO | `Cotação: USD/BRL 5.43 \| EUR/BRL 6.31` | Consulta deu certo | Registra a cotação obtida. |
| ERROR | `API de câmbio respondeu HTTP 500: …` | A API respondeu com erro | Código e mensagem da API. |
| ERROR | `Falha ao consultar a cotação: …` | Sem conexão ou tempo esgotado | Problema de rede. |

## silver/limpeza.py (etapa `silver`)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| INFO | `Lidos 62 produtos de all_amazon_products.json (28 colunas)` | Início | Confere o que veio da Bronze. Uma mudança no número de colunas indica que a API mudou. |
| ERROR | `Arquivo da Bronze não encontrado: … Rode bronze/extrair_produtos.py antes.` | Arquivo ausente | Ordem errada das etapas. |
| ERROR | `Arquivo da Bronze está vazio: …` | JSON vazio | Evita gerar uma Silver vazia. |
| DEBUG | `Tipos lidos da Bronze: asin=str, product_price=str, …` | Sempre (em DEBUG) | Tipos das colunas antes da limpeza. |
| WARNING | `Bronze sem ultima_vez_visto (carga antiga): a Gold vai usar todos os produtos` | Bronze anterior à coluna `ultima_vez_visto` | Avisa que a Gold não consegue separar a última carga e vai usar todos os produtos. |
| ERROR | `A Bronze não tem as colunas esperadas: product_price, … (a API mudou o formato?)` | Falta alguma coluna usada | Em vez de um `KeyError` sem explicação, diz quais colunas sumiram. |
| WARNING | `1 produtos sem ASIN descartados` | Linhas sem ASIN | Dados incompletos descartados. |
| WARNING | `3 linhas com ASIN repetido removidas` | Duplicatas | Não deveria acontecer, porque a Bronze é indexada por ASIN. |
| WARNING | `preco_usd: 1 valores não numéricos viraram nulos, ex.: ['See price in cart']` | Preço ou nota em texto | Antes isso derrubava a Silver; agora vira nulo e mostra exemplos. |
| INFO | `Produtos da última carga: 48 de 62 no acumulado` | Sempre | Quantos produtos vão para a fato do dia. |
| INFO / WARNING | `2 produtos da última carga sem preço (4%)` | Há produtos sem preço | INFO até 20%, **WARNING acima de 20%** (`LIMITE_SEM_PRECO`). Muitos nulos indicam um problema na extração. |
| WARNING | `2 produtos com nota fora de 0-5: […]` | Nota inválida | Problema na conversão da nota. |
| INFO | `62 linhas salvas em silver (produtos_atual e produtos_2026-12-07)` | Fim | Confirma a gravação e o dia do snapshot. |
| DEBUG | `Tipos após limpeza: …` | Fim (em DEBUG) | Confere se preços e datas viraram número e data. |
| DEBUG | `Nulos por coluna: preco_usd=2, preco_original_usd=22, …` | Fim (em DEBUG) | Visão geral dos valores ausentes. |

## transform/gold.py (etapa `gold`)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| INFO | `Lidos 62 produtos da Silver` | Início | Confere a entrada. |
| ERROR | `Silver não encontrada: … Rode silver/limpeza.py antes.` | Arquivo ausente | Ordem errada das etapas. |
| ERROR | `A Silver tem 2 ASIN repetidos (ex.: […]); corrija antes de montar a Gold.` | Duplicatas | Evita linhas duplicadas na fato; mostra quais ASINs. |
| INFO | `Data da carga: 2026-12-07 (dia da última extração da Bronze)` | Sem `--data` | Mostra o dia gravado como `data_key` e de onde ele veio. |
| INFO | `Data da carga: 2026-12-03 (informada com --data)` | Com `--data` | Idem, quando o dia é forçado. |
| WARNING | `Data da carga: … (hoje). A Silver não tem ultima_vez_visto…` | Silver antiga, sem `--data` | **Risco de gravar o dia errado**: confira ou use `--data`. |
| INFO | `Fato do dia 20261207: 48 produtos` | Sempre | Quantas linhas entram na fato neste dia. |
| INFO | `2 produtos do dia sem preço (preco_usd nulo)` | Há produtos sem preço | Linhas da fato sem preço. |
| WARNING | `1 produtos com preço acima do original (desconto negativo), produto_key: […]` | `preco_usd > preco_original_usd` | Dado estranho vindo da API. |
| WARNING | `1 textos de volume de vendas não reconhecidos, ex.: ['1.5K+ bought…']` | `vendas_minimas` não entendeu o texto | O campo `vendas_mes_min` fica vazio; mostra o formato novo para ajustar a regex. |
| WARNING | `Dia 20261207 já estava na fato (48 linhas): reprocessando…` | Gold rodada de novo no mesmo dia | Avisa que as linhas do dia serão substituídas. É esperado se você rodou de novo de propósito. |
| ERROR | `3 linhas da fato sem produto_key; nada foi gravado.` | Falha de integridade | Nenhum arquivo é gravado. |
| INFO | `dim_produto: 62 produtos (2 novos)` | Fim | Total de produtos e quantos entraram agora. |
| INFO | `dim_data: 2 dia(s)` | Fim | Dias com carga. |
| INFO | `fact_preco_produto: 96 linhas em 2 dia(s) de carga` | Fim | Tamanho do histórico. |
| DEBUG | `Arquivos gravados em …\gold` | Fim (em DEBUG) | Caminho dos arquivos. |

## transform/mysql.py (etapa `mysql`)

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| ERROR | `Defina DATABASE_URL no arquivo .env` | Variável ausente | Configuração faltando. |
| ERROR | `Arquivo não encontrado: … Rode transform/gold.py antes.` | Gold ausente | Ordem errada das etapas. |
| DEBUG | `Lido dim_produto.parquet: 62 linhas` | Cada tabela da Gold | O que vai ser enviado. |
| INFO | `Conectando a mysql+pymysql://usuario:***@localhost:3306/amazon` | Antes de conectar | Mostra servidor, porta e banco, **com a senha escondida**. |
| DEBUG | `Banco 'amazon' já existe` | Banco existe | — |
| INFO | `Banco 'amazon' criado` | Primeira execução | Registra que o banco foi criado agora. |
| ERROR | `Acesso negado ou sem permissão para criar o banco … Erro do MySQL: (1045, …)` | Usuário ou senha errados, ou sem permissão | Inclui o código do MySQL (1044, 1045, 1227). |
| ERROR | `Não foi possível conectar ao MySQL. … Erro: (2003, "Can't connect…")` | Servidor desligado, porta ou host errados | Inclui o erro original. |
| ERROR | `O usuário da DATABASE_URL não tem permissão para criar o banco …` | Sem permissão de `CREATE DATABASE` | Sugere criar o banco manualmente. |
| DEBUG | `Tabelas garantidas. Linhas antes da carga: {…}` | Depois do `CREATE TABLE IF NOT EXISTS` | Contagem antes do upsert. |
| DEBUG | `Passagem enviada: dim_data=2, dim_produto=62, fato=96 linhas` | Depois de criar as `stg_*` | O que foi enviado ao banco. |
| DEBUG | `Upsert fact_preco_produto: rowcount 48` | Cada upsert | No MySQL, conta 1 por linha inserida e 2 por linha alterada. |
| ERROR | `Falha na carga; os upserts foram desfeitos…` + traceback | Erro durante a carga | Os upserts voltam atrás; as tabelas `stg_*` podem ficar no banco até a próxima execução. |
| INFO | `fact_preco_produto: 96 linhas (+48 novas)` | Fim, uma linha por tabela | Total no banco e quantas linhas são novas nesta carga. |

## utils/log.py

| Nível | Mensagem | Quando aparece | Para que serve |
|---|---|---|---|
| CRITICAL | `Erro não tratado: KeyError: 'x'` + traceback | Qualquer exceção não prevista em qualquer etapa | Garante que até bugs inesperados fiquem registrados no arquivo, com o traceback e o id da execução. |

---

## Como os logs foram testados

Os testes rodaram numa cópia do projeto, sem `.env`, sem chamar a API e sem conectar ao MySQL de verdade.

| Cenário | Logs confirmados |
|---|---|
| `pipeline.py --pular bronze mysql` | Início e fim do pipeline e das etapas, mesmo id em todas as linhas, resumo da Silver e da Gold, aviso de reprocessamento do dia |
| Bronze com a API simulada | Páginas, resumo da carga (novos, alterados, fora da busca), arquivos gravados, DEBUG com o produto que mudou de preço |
| API respondendo 429 na página 2 | ERROR com código e mensagem da API; saída com código 1; nada gravado |
| API devolvendo poucos produtos | WARNING de página vazia e de carga menor que a anterior |
| MySQL em porta fechada | INFO com a senha escondida; ERROR 2003; ERROR do pipeline com o mesmo id |
| Sem `DATABASE_URL` / sem arquivo da Bronze | ERROR com a orientação |
| Bronze com preço em texto, item sem ASIN e sem `ultima_vez_visto` | Os três WARNING da Silver e o da Bronze |
| Exceção não tratada | CRITICAL com traceback no arquivo |
| Busca pela senha no arquivo de log | Nenhuma ocorrência |

Não foram acionados nos testes: timeout e falha de conexão da API, resposta sem `data.products`, `Banco … criado`, os erros 1045 e de permissão do MySQL, o ERROR de falha durante o upsert e os logs do câmbio. Todos dependem de um serviço real ou de forçar uma falha específica.

## Limitações conhecidas

- Os arquivos de log não são apagados automaticamente: apague os antigos de `logs/` quando quiser.
- Não há formato JSON nem envio para um sistema externo (Datadog, Loki etc.). O formato em texto com `|` já permite filtrar por nível, etapa e execução.
- O câmbio ainda não faz parte do pipeline.
