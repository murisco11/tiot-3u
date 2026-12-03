from dataclasses import replace

from .config import Config
from .ha import ClienteHA
from .model import ClienteModelo
from .scheduler import Agenda
from .alerts import Alertas
from .graphs import Graficos
from .tools import RegistroFerramentas
from .orchestrator import Orquestrador


class Saida:
    def publicar(self, topico, payload, retain=False):
        print(payload.get("texto", payload) if isinstance(payload, dict) else payload)


def main():
    config, saida = Config(), Saida()
    numero = config.numeros_autorizados[0] if config.numeros_autorizados else "0"
    config = replace(config, numeros_autorizados=(numero,))  # quem digita no console é sempre autorizado
    ha = ClienteHA(config.ha_url, config.ha_token)
    modelo = ClienteModelo(config.ollama_url, config.ollama_model, config.ollama_timeout_s, modo=config.ollama_modo, think=config.ollama_think)
    alertas, agenda, pendencias = Alertas(saida, ha=ha), Agenda(), {}
    graficos = Graficos(ha, saida, modelo, config.tz)
    ferramentas = RegistroFerramentas(config, ha, saida, alertas, agenda, graficos, pendencias)
    agente = Orquestrador(config, ha, modelo, ferramentas, saida, type("Audit", (), {"registrar": lambda self, x: print(x)})())
    while True:
        try:
            texto = input("Você: ")
        except (EOFError, KeyboardInterrupt):
            break
        agente.processar({"de": numero, "texto": texto, "audio": None})


if __name__ == "__main__":
    main()
