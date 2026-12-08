import json
import os
from datetime import datetime, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv
from data_atualizacao import aplicar_data_atualizacao
import logging

url = "https://real-time-amazon-data.p.rapidapi.com/search"
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


headers = {
    "X-RapidAPI-Key": os.getenv("RAPIDAPI_KEY"),
    "X-RapidAPI-Host": os.getenv("RAPIDAPI_HOST")
}

if not headers["X-RapidAPI-Key"] or not headers["X-RapidAPI-Host"]:
    raise RuntimeError("Defina RAPIDAPI_KEY e RAPIDAPI_HOST no arquivo .env")
all_products = []


for page in range(1, 4):
    querystring = {
    "query": "Electronics",
    "country": "US",
    "language": "en_US",
    "page": page
    }

    response = requests.get(url, headers=headers, params=querystring, timeout=30)
    logging.info(f"request Get ok. Status code: {response.status_code}")
    response_json = response.json()

    products = response_json["data"]["products"]
    all_products.extend(products)

raw_path = ROOT / "bronze" / "raw" / "all_amazon_products.json"
raw_path.parent.mkdir(parents=True, exist_ok=True)

anteriores = []
if raw_path.exists():
    with open(raw_path, encoding="utf-8") as f:
        anteriores = json.load(f)

momento = datetime.now(timezone.utc).isoformat(timespec="microseconds")
produtos_atualizados = aplicar_data_atualizacao(
    anteriores,
    all_products,
    momento=momento,
)

with open(raw_path, "w", encoding="utf-8") as f:
    json.dump(produtos_atualizados, f, indent=4, ensure_ascii=False)

momento_snapshot = datetime.fromisoformat(momento)
nome_snapshot = momento_snapshot.strftime(
    "all_amazon_products_%Y-%m-%d_%H-%M-%S-%f.json"
)
snapshot_path = raw_path.parent / nome_snapshot

with open(snapshot_path, "w", encoding="utf-8") as f:
    json.dump(produtos_atualizados, f, indent=4, ensure_ascii=False)

logging.info(f"Snapshot criado em: {snapshot_path}")












