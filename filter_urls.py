import json
import os
import requests  # se não usar, pode remover

PASTA_JSON = "json_urls"

lista_urls_novos = []

for arquivo in os.listdir(PASTA_JSON):
    if arquivo.endswith(".json"):
        caminho_arquivo = os.path.join(PASTA_JSON, arquivo)
        print(caminho_arquivo)
        # garante que é arquivo, não pasta
        if not os.path.isfile(caminho_arquivo):
            continue

        with open(caminho_arquivo, "r", encoding="utf-8") as f:
            try:
                json_data = json.load(f)
                json_data = json_data['backlinks']
            except json.JSONDecodeError:
                print(f"Erro ao ler JSON: {arquivo}")
                continue
            except KeyError:
                print(f"Erro de chave: {arquivo}")
                print("Pulando pro proximo")
                continue
            except TypeError:
                print(f"Erro de tipo: {arquivo}")
                print("Pulando pro proximo")
                continue
        print(len(json_data))
        for url in json_data:
            url = url['url_to']
            if "SearchJobs/" in url:
                base = url.split("SearchJobs/")[0] + "SearchJobs/"
                if base not in lista_urls_novos:
                    lista_urls_novos.append(base)
                continue
                
            if "careers/" in url:
                base = url.split("careers/")[0] + "careers/"
                if base not in lista_urls_novos:
                    lista_urls_novos.append(base)
                continue

with open("json_urls\\novas_urls.json", "w", encoding="utf-8") as f:
    json.dump(lista_urls_novos, f, indent=4, ensure_ascii=False)
