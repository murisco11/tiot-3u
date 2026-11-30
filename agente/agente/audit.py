import json
import os
from datetime import datetime


class Auditoria:
    def __init__(self, mqtt=None, timezone=None, pasta="dados"):
        self.mqtt = mqtt
        self.timezone = timezone
        self.pasta = pasta
        os.makedirs(pasta, exist_ok=True)

    def registrar(self, evento):
        evento.setdefault("ts", datetime.now(self.timezone).isoformat())
        linha = json.dumps(evento, ensure_ascii=False)
        with open(os.path.join(self.pasta, "auditoria.jsonl"), "a", encoding="utf-8") as arquivo:
            arquivo.write(linha + "\n")
        if self.mqtt:
            self.mqtt.publicar("agente/auditoria", linha)
