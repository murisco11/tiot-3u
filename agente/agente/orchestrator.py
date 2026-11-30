import json
import time
from datetime import datetime

from .security import autorizado, confirmar_sim


SYSTEM = "Você é o assistente da estufa. Use ferramentas para qualquer dado e nunca invente números. Responda curto para WhatsApp, recuse assuntos fora da estufa e explique recusas de segurança. Para pedidos condicionais, leia o sensor e aja ou crie um alerta com ação."
FALLBACK = "Não consegui consultar o assistente agora. Comandos: /status, /ligar ventilador, /ligar luz, /desligar ventilador, /desligar luz, /desligar bomba, /modo normal, /modo noite, /modo ferias, /ajuda."


class Orquestrador:
    def __init__(self, config, ha, modelo, ferramentas, mqtt, auditoria):
        self.config, self.ha, self.modelo, self.ferramentas = config, ha, modelo, ferramentas
        self.mqtt, self.auditoria = mqtt, auditoria
        self.pendencias = ferramentas.pendencias
        self.historicos = {}

    def responder(self, texto, para, origem="agente", imagem=None):
        payload = {"texto": (texto or "").strip()[:600], "imagem": imagem, "origem": origem, "para": para}
        self.mqtt.publicar("bot/saida", payload)

    def processar(self, mensagem):
        inicio = time.monotonic()
        numero, texto = mensagem.get("de", ""), mensagem.get("texto", "") or ""
        auditoria = {"origem": "whatsapp", "de": numero, "mensagem": texto, "entendido": "", "ferramentas": [], "resposta": "", "modelo": self.config.ollama_model}
        if not autorizado(numero, self.config.numeros_autorizados):
            auditoria["origem"] = "ignorado"
            auditoria["resposta"] = "ignorado"
            self.auditoria.registrar(auditoria)
            return
        if texto.startswith("/"):
            auditoria["origem"] = "ignorado"
            auditoria["resposta"] = "comando tratado pelo Home Assistant"
            self.auditoria.registrar(auditoria)
            return
        if mensagem.get("audio"):
            resposta = "Ainda não entendo áudio, mande em texto."
            self.responder(resposta, numero)
            auditoria["resposta"] = resposta
            self.auditoria.registrar(auditoria)
            return
        pendente = self.pendencias.get(numero)
        if pendente:
            if time.time() <= pendente["expira"] and confirmar_sim(texto):
                self.mqtt.publicar(f"estufa/dispositivo/{pendente['nome']}/set", "ON")
                self.ferramentas.agenda.agendar(pendente["minutos"] * 60, lambda: self.mqtt.publicar("estufa/dispositivo/bomba/set", "OFF"))
                resposta = f"Bomba ligada por {pendente['minutos']} min."
                auditoria["origem"] = "confirmacao"
                auditoria["ferramentas"].append({"nome": "controlar_dispositivo", "args": pendente, "permitido": True, "resultado": "executado"})
                del self.pendencias[numero]
                self.responder(resposta, numero)
                auditoria["resposta"] = resposta
                self.auditoria.registrar(auditoria)
                return
            del self.pendencias[numero]
            if time.time() <= pendente["expira"]:
                self.responder("Ok, cancelei.", numero)
        now = datetime.now(self.config.tz)
        modo = self.ha.estado("select.estufa_modo")["state"]
        hist = self.historicos.setdefault(numero, [])
        cutoff = time.time() - 1800
        hist[:] = [x for x in hist if x[0] >= cutoff][-6:]
        messages = [{"role": "system", "content": f"{SYSTEM}\nModo atual: {modo}. Data e hora local: {now.isoformat()}."}]
        for _, user, assistant in hist:
            messages.extend([{"role": "user", "content": user}, {"role": "assistant", "content": assistant}])
        messages.append({"role": "user", "content": texto})
        calls_auditoria, resposta, falha = [], "", False
        try:
            for _ in range(self.config.agente_max_iteracoes):
                resposta, chamadas = self.modelo.chat(messages, self.ferramentas.esquemas)
                if not chamadas:
                    break
                messages.append({"role": "assistant", "content": resposta, "tool_calls": chamadas})
                for chamada in chamadas:
                    fn = chamada.get("function", {})
                    nome, args = fn.get("name", ""), fn.get("arguments", {})
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = None
                    saida = self.ferramentas.executar(nome, args, numero)
                    calls_auditoria.append({"nome": nome, "args": args, **saida})
                    messages.append({"role": "tool", "content": json.dumps(saida, ensure_ascii=False)})
                    if saida.get("resultado") == "aguardando confirmação":
                        resposta = f"Confirma ligar a bomba por {args['minutos']} min? Responda SIM"
                        break
                if resposta.startswith("Confirma ligar a bomba"):
                    break
            if not resposta or not resposta.strip() or (calls_auditoria and all(not x["permitido"] for x in calls_auditoria)):
                falha = True
        except Exception:
            falha = True
        if falha:
            resposta = FALLBACK
            self.mqtt.publicar("agente/modelo/status", "falha", True)
        else:
            self.mqtt.publicar("agente/modelo/status", "ok", True)
        self.responder(resposta, numero)
        hist.append((time.time(), texto, resposta))
        auditoria.update({"entendido": texto, "ferramentas": calls_auditoria, "resposta": resposta, "duracao_ms": int((time.monotonic() - inicio) * 1000)})
        self.auditoria.registrar(auditoria)
