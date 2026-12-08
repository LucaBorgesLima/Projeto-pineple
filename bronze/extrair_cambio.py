import requests

url = "https://economia.awesomeapi.com.br/last/USD-BRL,EUR-BRL"


resposta = requests.get(url)

if resposta.status_code == 200:
    dados = resposta.json()
    dolar = dados['USDBRL']['bid']
    print(f"O valor do dólar em reais é: R$ {dolar}")

else:
    print(resposta.status_code)

