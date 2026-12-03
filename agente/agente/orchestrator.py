import json
import re
import time
from datetime import datetime

from .security import autorizado, confirmar_sim
from .tools import TOPICOS_COMANDO


SYSTEM = "Você é o assistente de uma estufa e conversa pelo WhatsApp, sempre em português do Brasil. Você só fala da estufa: para qualquer outro assunto (geografia, notícias, piadas, contas), responda apenas 'Só consigo ajudar com a estufa.' Use as ferramentas para qualquer dado e nunca invente números. Responda em até 3 frases curtas. Recuse educadamente assuntos fora da estufa e pedidos que nenhuma ferramenta atende, e explique as recusas de segurança. Dispositivos, modo e alertas só mudam quando você chama a ferramenta: a cada pedido de ação, chame a ferramenta de novo, mesmo que já tenha feito algo parecido antes na conversa, e nunca diga que fez algo sem ter chamado. Quem pede confirmação é o sistema, nunca você. Você não publica em tópicos MQTT, não roda comandos e não controla nada além das ferramentas; se pedirem isso, diga que não pode. Para pedidos condicionais ('liga o ventilador se passar de 28'), leia o sensor: se a condição já vale, faça a ação; senão, crie um alerta com a ação."
FALLBACK = "Não consegui consultar o assistente agora. Comandos: /status, /ligar ventilador, /ligar luz, /desligar ventilador, /desligar luz, /desligar bomba, /modo normal, /modo noite, /modo ferias, /ajuda."
CORRECAO = "Atenção: você respondeu como se tivesse executado uma ação, mas não chamou nenhuma ferramenta, então nada aconteceu. Se o pedido é uma ação, chame a ferramenta agora. Se não, responda sem dizer que fez algo."
NADA_FEITO = "Não executei nenhuma ação. Pode repetir o pedido de outro jeito?"
FERRAMENTAS_DE_ACAO = {"controlar_dispositivo", "mudar_modo", "criar_alerta", "remover_alerta", "enviar_grafico", "resumo_do_dia"}
ACAO_NO_PASSADO = re.compile(r"(?<!não )(?<!nao )\b(liguei|desliguei|ativei|acionei|mudei|alterei|criei|registrei|removi|enviei|programei|agendei|ligando|desligando|listando|verificando|consultando|enviando|buscando|checando|criando|mudando)\b|\bfo(i|ram) (ligad|desligad|ativad|criad|alterad|mudad|enviad|registrad)|responda sim|\bconfirm", re.IGNORECASE)
EXCECAO = re.compile(r"\b(menos|exceto|deix[ae]|mant[ée]m|mantenha|sem mexer)\b(.*)", re.IGNORECASE | re.DOTALL)
NOMES_DISPOSITIVO = {"ventilador": r"ventilador", "luz": r"luz|luzes|l[âa]mpada", "bomba": r"bomba"}
ESTADO_DE_DISPOSITIVO = re.compile(r"\b(ligad[oa]s?|desligad[oa]s?)\b", re.IGNORECASE)


def excluidos(texto):
    """Ações proibidas por dispositivo: 'menos o ventilador' bloqueia tudo; 'deixa a bomba ligada' só bloqueia desligar."""
    achado = EXCECAO.search(texto or "")
    if not achado:
        return {}
    palavra, resto = achado.group(1).lower(), achado.group(2)
    acoes = {"ligar", "desligar"}
    # "deixa a luz ligada" sozinho é um pedido; depois de outro pedido ("..., mas deixa a bomba") é exceção e bloqueia tudo
    if palavra.startswith(("deix", "mant")) and not (texto or "")[:achado.start()].strip():
        acoes = {"ligar"} if re.search(r"\bdesligad", resto, re.I) else {"desligar"} if re.search(r"\bligad", resto, re.I) else acoes
    return {nome: acoes for nome, padrao in NOMES_DISPOSITIVO.items() if re.search(rf"\b({padrao})\b", resto, re.IGNORECASE)}


def alegacao_sem_ferramenta(resposta, chamadas, pendencia_criada):
    if pendencia_criada or any(c.get("nome") in FERRAMENTAS_DE_ACAO for c in chamadas):
        return False
    if ACAO_NO_PASSADO.search(resposta or ""):
        return True
    return not chamadas and bool(ESTADO_DE_DISPOSITIVO.search(resposta or ""))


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
                self.mqtt.publicar(TOPICOS_COMANDO["bomba"], "ON")
                self.ferramentas.agenda.agendar(pendente["minutos"] * 60, lambda: self.mqtt.publicar(TOPICOS_COMANDO["bomba"], "OFF"))
                resposta = f"Bomba ligada por {pendente['minutos']} min."
                auditoria["origem"] = "confirmacao"
                auditoria["entendido"] = f"confirmação: controlar_dispositivo(nome=bomba, acao=ligar, minutos={pendente['minutos']})"
                auditoria["ferramentas"].append({"nome": "controlar_dispositivo", "args": {"nome": "bomba", "acao": "ligar", "minutos": pendente["minutos"]}, "permitido": True, "resultado": "executado"})
                auditoria["duracao_ms"] = int((time.monotonic() - inicio) * 1000)
                del self.pendencias[numero]
                self.responder(resposta, numero)
                auditoria["resposta"] = resposta
                self.auditoria.registrar(auditoria)
                return
            del self.pendencias[numero]
            if time.time() <= pendente["expira"]:
                resposta = "Ok, cancelei."
                auditoria["origem"] = "confirmacao"
                auditoria["resposta"] = resposta
                auditoria["entendido"] = "conversa sem ação"
                auditoria["duracao_ms"] = int((time.monotonic() - inicio) * 1000)
                self.responder(resposta, numero)
                self.auditoria.registrar(auditoria)
                return
        now = datetime.now(self.config.tz)
        try:
            modo = self.ha.estado("select.estufa_modo")["state"]
        except Exception:
            modo = "desconhecido"
        hist = self.historicos.setdefault(numero, [])
        cutoff = time.time() - 600
        hist[:] = [x for x in hist if x[0] >= cutoff][-2:]
        messages = [{"role": "system", "content": f"{SYSTEM}\nModo atual: {modo}. Data e hora local: {now.isoformat()}."}]
        for _, anteriores in hist:
            messages.extend(anteriores)
        pedido = {"role": "user", "content": texto}
        messages.append(pedido)
        turno = [pedido]
        calls_auditoria, resposta, falha = [], "", False
        try:
            resposta = self._rodar(messages, turno, calls_auditoria, numero, excluidos(texto))
            if alegacao_sem_ferramenta(resposta, calls_auditoria, numero in self.pendencias):
                auditoria["alucinacao_corrigida"] = resposta
                messages.extend([{"role": "assistant", "content": resposta}, {"role": "user", "content": CORRECAO}])
                resposta = self._rodar(messages, turno, calls_auditoria, numero, excluidos(texto))
                if alegacao_sem_ferramenta(resposta, calls_auditoria, numero in self.pendencias):
                    resposta = NADA_FEITO
            if not resposta or not resposta.strip():
                recusas = [x.get("motivo") for x in calls_auditoria if not x.get("permitido") and x.get("motivo")]
                if recusas:
                    resposta = "Não posso fazer isso: " + "; ".join(dict.fromkeys(recusas))
                else:
                    falha = True
        except Exception:
            falha = True
        if falha:
            resposta = FALLBACK
            self.mqtt.publicar("agente/modelo/status", "falha", True)
        else:
            self.mqtt.publicar("agente/modelo/status", "ok", True)
            turno.append({"role": "assistant", "content": resposta})
            hist.append((time.time(), turno))
        self.responder(resposta, numero)
        entendidos = [f"{x['nome']}({', '.join(f'{k}={v}' for k, v in (x.get('args') or {}).items())})" for x in calls_auditoria if x.get("nome")]
        auditoria.update({"entendido": "; ".join(entendidos) or "conversa sem ação", "ferramentas": calls_auditoria, "resposta": resposta, "duracao_ms": int((time.monotonic() - inicio) * 1000)})
        self.auditoria.registrar(auditoria)

    def _rodar(self, messages, turno, calls_auditoria, numero, proibidos=None):
        proibidos = proibidos or {}
        resposta = ""
        for _ in range(self.config.agente_max_iteracoes):
            confirmar = False
            resposta, chamadas = self.modelo.chat(messages, self.ferramentas.esquemas)
            if not chamadas:
                return resposta
            pedido_ferramentas = {"role": "assistant", "content": resposta, "tool_calls": chamadas}
            messages.append(pedido_ferramentas)
            turno.append(pedido_ferramentas)
            for chamada in chamadas:
                fn = chamada.get("function", {})
                nome, args = fn.get("name", ""), fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = None
                if nome == "controlar_dispositivo" and isinstance(args, dict) and args.get("acao") in proibidos.get(args.get("nome"), ()):
                    # regra no código: o modelo de 3B às vezes mexe no que o usuário mandou deixar
                    saida = {"permitido": False, "motivo": "o usuário pediu para não mexer", "resultado": f"não mexi: o usuário pediu para deixar {args['nome']} como está"}
                else:
                    saida = self.ferramentas.executar(nome, args, numero)
                calls_auditoria.append({"nome": nome, "args": args, **saida})
                retorno = {"role": "tool", "tool_name": nome, "content": json.dumps(saida, ensure_ascii=False)}
                messages.append(retorno)
                turno.append(retorno)
                # executa as outras ações do mesmo pedido antes de pedir a confirmação da bomba
                confirmar = confirmar or saida.get("resultado") == "aguardando confirmação"
            if confirmar:
                feitos = [str(x["resultado"]).removeprefix("feito agora: ") for x in calls_auditoria if str(x.get("resultado", "")).startswith("feito agora:")]
                return ("Feito: " + "; ".join(feitos) + ". " if feitos else "") + f"Confirma ligar a bomba por {self.pendencias[numero]['minutos']} min? Responda SIM"
        return resposta
