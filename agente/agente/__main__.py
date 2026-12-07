import json
import logging
import threading
import time
import queue
from .config import Config
from .ha import ClienteHA
from .mqtt import ClienteMQTT
from .model import ClienteModelo
from .audit import Auditoria
from .scheduler import Agenda
from .alerts import Alertas
from .graphs import Graficos
from .tools import RegistroFerramentas, TOPICOS_COMANDO
from .orchestrator import Orquestrador
from .voz import Transcritor


def _tentar(funcao):
    try:
        funcao()
    except Exception:
        logging.exception("whisper não carregou; áudios vão pedir texto")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = Config()
    mqtt = ClienteMQTT(config)
    ha = ClienteHA(config.ha_url, config.ha_token)
    modelo = ClienteModelo(config.ollama_url, config.ollama_model, config.ollama_timeout_s, modo=config.ollama_modo, think=config.ollama_think)
    auditoria = Auditoria(mqtt, config.tz)
    agenda, pendencias = Agenda(), {}
    graficos = Graficos(ha, mqtt, modelo, config.tz)
    def executar_acao_alerta(acao):
        topico = TOPICOS_COMANDO.get(acao.get("dispositivo"))
        # ligar a bomba sempre passa pela confirmação; desligar é seguro
        if topico and not (acao.get("dispositivo") == "bomba" and acao.get("acao") == "ligar"):
            mqtt.publicar(topico, "ON" if acao.get("acao") == "ligar" else "OFF")

    alertas = Alertas(mqtt, callback_acao=executar_acao_alerta, timezone=config.tz, ha=ha)
    ferramentas = RegistroFerramentas(config, ha, mqtt, alertas, agenda, graficos, pendencias)
    transcritor = Transcritor(config.whisper_modelo) if config.whisper_modelo else None
    if transcritor:
        # carrega (e na primeira vez baixa) o modelo já na subida, para o primeiro áudio não esperar
        threading.Thread(target=lambda: _tentar(transcritor.carregar), daemon=True).start()
    orquestrador = Orquestrador(config, ha, modelo, ferramentas, mqtt, auditoria, transcritor)
    fila = queue.Queue()

    def worker():
        while True:
            mensagem = fila.get()
            try:
                orquestrador.processar(mensagem)
            except Exception as erro:
                auditoria.registrar({"origem": "ignorado", "de": mensagem.get("de"), "mensagem": mensagem.get("texto", ""), "entendido": "conversa sem ação", "ferramentas": [], "resposta": str(erro), "modelo": config.ollama_model, "duracao_ms": 0})
            finally:
                fila.task_done()

    threading.Thread(target=worker, daemon=True).start()

    def on_message(client, userdata, msg):
        try:
            if msg.topic == "bot/entrada":
                fila.put(json.loads(msg.payload.decode("utf-8")))
            elif msg.topic.startswith("estufa/sensor/") and msg.topic.rsplit("/", 1)[-1] in ("temperatura", "umidade"):
                alertas.avaliar(msg.topic.rsplit("/", 1)[-1], float(msg.payload))
        except Exception:
            logging.exception("mensagem MQTT descartada em %s: %r", msg.topic, msg.payload[:200])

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
    agenda.agendar_diario(config.resumo_hora, config.tz, lambda: graficos.resumo(None))
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
