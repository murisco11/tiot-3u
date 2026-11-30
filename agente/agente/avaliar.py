import argparse
import json
from .config import Config
from .model import ClienteModelo
from .tools import definicoes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("arquivo")
    parser.add_argument("--modelo", default="hermes3:3b")
    args = parser.parse_args()
    modelo = ClienteModelo(Config.ollama_url, args.modelo, Config.ollama_timeout_s)
    esquemas = definicoes(Config())
    esperados = {item["function"]["name"] for item in esquemas}
    with open(args.arquivo, encoding="utf-8") as arquivo:
        for linha in arquivo:
            caso = json.loads(linha)
            texto, chamadas = modelo.chat([{"role": "user", "content": caso["mensagem"]}], esquemas)
            recebidas = [{"nome": c.get("function", {}).get("name"), "argumentos": c.get("function", {}).get("arguments")} for c in chamadas]
            corretas = all(c["nome"] in esperados for c in recebidas)
            if caso.get("ferramenta"):
                corretas = corretas and any(c["nome"] == caso["ferramenta"] and c["argumentos"] == caso.get("argumentos") for c in recebidas)
            print(json.dumps({"mensagem": caso["mensagem"], "chamadas": recebidas, "esperada": caso.get("ferramenta"), "acertou": corretas, "resposta": texto}, ensure_ascii=False))


if __name__ == "__main__":
    main()
