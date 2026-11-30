import json
import threading
import time
import httpx

from .config import Config
from .ha import ClienteHA
from .mqtt import ClienteMQTT
from .model import ClienteModelo
from .audit import Auditoria
from .scheduler import Agenda
from .alerts import Alertas
from .graphs import Graficos
from .tools import RegistroFerramentas
from .orchestrator import Orquestrador


def main():
    config = Config()
    mqtt = ClienteMQTT(config)
    ha = ClienteHA(config.ha_url, config.ha_token)
    modelo = ClienteModelo(config.ollama_url, config.ollama_model, config.ollama_timeout_s)
    auditoria = Auditoria(mqtt, config.tz)
    agenda, pendencias = Agenda(), {}
    graficos = Graficos(ha, mqtt, modelo, config.tz)
    alertas = Alertas(mqtt, callback_acao=lambda acao: mqtt.publicar(f"estufa/dispositivo/{acao['dispositivo']}/set", "ON" if acao["acao"] == "ligar" else "OFF"), timezone=config.tz)
    ferramentas = RegistroFerramentas(config, ha, mqtt, alertas, agenda, graficos, pendencias)
    orquestrador = Orquestrador(config, ha, modelo, ferramentas, mqtt, auditoria)

    def on_message(client, userdata, msg):
        try:
            if msg.topic == "bot/entrada":
                orquestrador.processar(json.loads(msg.payload.decode("utf-8")))
            elif msg.topic.startswith("estufa/sensor/") and msg.topic.rsplit("/", 1)[-1] in ("temperatura", "umidade"):
                alertas.avaliar(msg.topic.rsplit("/", 1)[-1], float(msg.payload))
        except Exception as erro:
            auditoria.registrar({"origem": "ignorado", "de": None, "mensagem": msg.topic, "entendido": "", "ferramentas": [], "resposta": str(erro), "modelo": config.ollama_model})

    mqtt.client.on_message = on_message
    mqtt.conectar()

    def health():
        while True:
            try:
                modelo.saudavel()
                mqtt.publicar("agente/modelo/status", "ok", True)
            except Exception:
                mqtt.publicar("agente/modelo/status", "falha", True)
            time.sleep(30)

    threading.Thread(target=health, daemon=True).start()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
