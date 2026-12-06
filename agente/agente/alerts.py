import json
import os
import threading
import uuid
from datetime import datetime


class Alertas:
    def __init__(self, mqtt, pasta="dados", callback_acao=None, timezone=None, ha=None):
        self.mqtt, self.pasta, self.callback_acao, self.timezone, self.ha = mqtt, pasta, callback_acao, timezone, ha
        self.trava = threading.Lock()
        self.ultimas = {}
        os.makedirs(pasta, exist_ok=True)
        self.arquivo = os.path.join(pasta, "alertas.json")
        try:
            with open(self.arquivo, encoding="utf-8") as f:
                self.ativos = json.load(f)
        except (OSError, json.JSONDecodeError):
            self.ativos = []
        self.anteriores = {a["id"]: False for a in self.ativos}

    def publicar(self):
        with open(self.arquivo, "w", encoding="utf-8") as f:
            json.dump(self.ativos, f, ensure_ascii=False)
        self.mqtt.publicar("agente/alertas", {"ativos": self.ativos}, True)

    def criar(self, args, numero):
        with self.trava:
            if len(self.ativos) >= 10:
                raise RuntimeError("Limite de 10 alertas ativos atingido")
            registro = {"id": uuid.uuid4().hex[:8], **args, "criado_em": datetime.now(self.timezone).isoformat() if self.timezone else datetime.now().astimezone().isoformat(), "criado_por": numero}
            valor = self.ultimas.get(args["sensor"])
            if valor is None and self.ha:
                try:
                    valor = self.ha.sensor(args["sensor"])["valor"]
                except Exception:
                    pass
            atual = valor is not None and (valor > args["valor"] if args["condicao"] == "acima" else valor < args["valor"])
            self.anteriores[registro["id"]] = atual
            registro["ja_verdadeiro"] = atual
            self.ativos.append(registro)
            self.publicar()
            return registro

    def remover(self, identificador):
        with self.trava:
            anterior = len(self.ativos)
            self.ativos = [a for a in self.ativos if a["id"] != identificador]
            if len(self.ativos) != anterior:
                self.publicar()
            return len(self.ativos) != anterior

    def avaliar(self, sensor, valor):
        with self.trava:
            self.ultimas[sensor] = valor
            for alerta in list(self.ativos):
                if alerta["sensor"] != sensor:
                    continue
                atual = valor > alerta["valor"] if alerta["condicao"] == "acima" else valor < alerta["valor"]
                chave = alerta["id"]
                if atual and not self.anteriores.get(chave, False):
                    unidade = "°C" if sensor == "temperatura" else "%"
                    verbo = "subiu" if alerta["condicao"] == "acima" else "caiu"
                    limite = "acima de" if alerta["condicao"] == "acima" else "abaixo de"
                    texto = f"🔔 Alerta: {sensor} {verbo} para {valor:.1f} {unidade} (limite: {limite} {alerta['valor']} {unidade})."
                    acao = alerta.get("acao")
                    if acao and acao.get("dispositivo") == "luz" and acao.get("acao") == "ligar":
                        try:
                            noite = self.ha.estado("select.estufa_modo")["state"] == "noite"
                        except Exception:
                            noite = True
                        if noite:
                            texto += " Não liguei a luz porque não consegui garantir que o modo permite." if not self.ha else " Não liguei a luz porque o modo noite mantém as plantas no escuro."
                            acao = None
                    if acao:
                        artigo = "a" if acao["dispositivo"] in ("luz", "bomba") else "o"
                        texto += f" {'Liguei' if acao['acao'] == 'ligar' else 'Desliguei'} {artigo} {acao['dispositivo']}."
                    self.mqtt.publicar("bot/saida", {"texto": texto, "imagem": None, "origem": "agente", "para": alerta.get("criado_por")})
                    if acao and self.callback_acao:
                        self.callback_acao(acao)
                    self.ativos = [a for a in self.ativos if a["id"] != chave]
                    self.publicar()
                self.anteriores[chave] = atual
