import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from .config import Config
from .model import ClienteModelo
from .orchestrator import SYSTEM
from .tools import definicoes


def iguais(obtido, esperado):
    if isinstance(esperado, dict):
        return isinstance(obtido, dict) and all(k in obtido and iguais(obtido[k], v) for k, v in esperado.items())
    return obtido == esperado


def argumentos(valor):
    if isinstance(valor, str):
        try:
            return json.loads(valor)
        except json.JSONDecodeError:
            return valor
    return valor


def acertou(caso, recebidas):
    if caso.get("alternativas"):
        return any(acertou(alt, recebidas) for alt in caso["alternativas"])
    esperada = caso.get("ferramenta")
    if not esperada:
        return not recebidas
    return any(c["nome"] == esperada and iguais(c["argumentos"], caso.get("argumentos", {})) for c in recebidas)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("arquivo")
    parser.add_argument("--modelo", default="hermes3:3b")
    parser.add_argument("--modo", choices=("chat", "hermes_cru", "estruturado"))
    parser.add_argument("--think", action="store_true", default=None)
    args = parser.parse_args()
    config = Config()
    modo = args.modo or config.ollama_modo
    think = True if args.think else config.ollama_think
    modelo = ClienteModelo(config.ollama_url, args.modelo, config.ollama_timeout_s, modo=modo, think=think)
    esquemas = definicoes(config)
    # estado fixo de exemplo: a avaliação mede a escolha de ferramenta, sem depender do HA
    estado = "- Ventilador: desligado\n- Luz: desligado\n- Bomba: desligado\n- Modo: normal"
    sistema = SYSTEM.format(estado=estado, agora=datetime.now(config.tz).strftime("%d/%m/%Y %H:%M"))
    casos = [json.loads(linha) for linha in open(args.arquivo, encoding="utf-8") if linha.strip()]
    saidas = []
    for caso in casos:
        inicio = time.monotonic()
        try:
            texto, chamadas = modelo.chat([{"role": "system", "content": sistema}, {"role": "user", "content": caso["mensagem"]}], esquemas)
            recebidas = [{"nome": c.get("function", {}).get("name"), "argumentos": argumentos(c.get("function", {}).get("arguments"))} for c in chamadas]
            resultado = {"mensagem": caso["mensagem"], "chamadas": recebidas, "esperada": caso.get("ferramenta"), "acertou": acertou(caso, recebidas), "resposta": texto}
        except Exception as erro:
            resultado = {"mensagem": caso["mensagem"], "chamadas": [], "esperada": caso.get("ferramenta"), "acertou": False, "erro": str(erro)}
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        saidas.append(resultado)
        print(json.dumps(resultado, ensure_ascii=False))
    destino = Path(__file__).resolve().parent.parent / "avaliacao" / f"resultado-{args.modelo.replace(':', '_')}-{modo}.jsonl"
    destino.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in saidas), encoding="utf-8")
    tempo = sum(x["segundos"] for x in saidas) / len(saidas)
    print(f"acertos {sum(x['acertou'] for x in saidas)} de {len(saidas)}; tempo médio {tempo:.1f} s")


if __name__ == "__main__":
    main()
