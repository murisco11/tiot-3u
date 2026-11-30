import json
import os
import uuid
from datetime import datetime


class Alertas:
    def __init__(self, mqtt, pasta="dados", callback_acao=None, timezone=None):
        self.mqtt, self.pasta, self.callback_acao, self.timezone = mqtt, pasta, callback_acao, timezone
        os.makedirs(pasta, exist_ok=True)
        self.arquivo = os.path.join(pasta, "alertas.json")
        try:
            with open(self.arquivo, encoding="utf-8") as f:
                self.ativos = json.load(f)
        except (OSError, json.JSONDecodeError):
            self.ativos = []
        self.anteriores = {}

    def publicar(self):
        with open(self.arquivo, "w", encoding="utf-8") as f:
            json.dump(self.ativos, f, ensure_ascii=False)
        self.mqtt.publicar("agente/alertas", {"ativos": self.ativos}, True)

    def criar(self, args, numero):
        if len(self.ativos) >= 10:
            raise RuntimeError("Limite de 10 alertas ativos atingido")
        nome = args["sensor"]
        registro = {"id": uuid.uuid4().hex[:8], **args, "criado_em": datetime.now(self.timezone).isoformat() if self.timezone else datetime.now().astimezone().isoformat(), "criado_por": numero}
        self.ativos.append(registro)
        self.publicar()
        return registro

    def remover(self, identificador):
        anterior = len(self.ativos)
        self.ativos = [a for a in self.ativos if a["id"] != identificador]
        if len(self.ativos) != anterior:
            self.publicar()
        return len(self.ativos) != anterior

    def avaliar(self, sensor, valor):
        for alerta in list(self.ativos):
            if alerta["sensor"] != sensor:
                continue
            condicao = valor > alerta["valor"] if alerta["condicao"] == "acima" else valor < alerta["valor"]
            chave = alerta["id"]
            if condicao and not self.anteriores.get(chave, False):
                self.mqtt.publicar("bot/saida", {"texto": f"🔔 {sensor} chegou a {valor}; condição {alerta['condicao']} {alerta['valor']}.", "imagem": None, "origem": "agente", "para": alerta.get("criado_por")})
                if alerta.get("acao") and self.callback_acao:
                    self.callback_acao(alerta["acao"])
                self.remover(chave)
            self.anteriores[chave] = condicao
