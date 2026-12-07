import json
import re
import time
from datetime import datetime

from .security import autorizado, confirmar_sim
from .tools import TOPICOS_COMANDO


# regras em inglês (o Qwen2.5 segue melhor) e exemplos em português, que é como o usuário escreve:
# 88% contra 78% de acerto no conjunto avaliacao/dificeis.jsonl
SYSTEM = """
You are "Estufa IA", the assistant of a greenhouse that chats over WhatsApp. ALWAYS write to the user in Brazilian Portuguese, never in English.

## Greenhouse now
{estado}
- Date and time: {agora}
- This state is read from Home Assistant on every message: trust it, not the chat memory.

## Choosing the actions
1. Use the state above to say what is on. To turn something on or off, list the action anyway: the system checks it and skips what is already done.
2. Touch only what the user asked for. Whatever the user says to keep ("menos", "exceto", "deixa", "mantém") stays as it is.
3. Conditional request ("liga o ventilador se passar de 28"): create an alert with the action. The system checks the sensor and, if the condition already holds, runs the action right away.
4. Actions run IMMEDIATELY, before the user reads your reply. The pump confirmation is asked by the system, never by you.
5. You only use the tools: you do not publish MQTT topics or run commands.

## Writing the reply (in Brazilian Portuguese)
- Up to 3 short, friendly sentences.
- Action done: confirm it in the past tense ("Liguei o ventilador"). Never offer the action or tell the user to run a command.
- Numbers (temperature, humidity, light) only from tool results; never make them up.
- No action: never say you changed something.
""".strip()

ROTULOS = {"on": "ligado", "off": "desligado"}
FALLBACK = "Não consegui consultar o assistente agora. Comandos: /status, /ligar ventilador, /ligar luz, /desligar ventilador, /desligar luz, /desligar bomba, /modo normal, /modo noite, /modo ferias, /ajuda."
CORRECAO = "Atenção: você respondeu como se tivesse executado uma ação ou lido um sensor, mas não chamou nenhuma ferramenta, então nada aconteceu e o número não é real. Se o pedido é uma ação ou uma leitura, chame a ferramenta agora. Se não, responda sem dizer que fez algo."
NADA_FEITO = "Não executei nenhuma ação. Pode repetir o pedido de outro jeito?"
FERRAMENTAS_DE_ACAO = {"controlar_dispositivo", "mudar_modo", "criar_alerta", "remover_alerta", "enviar_grafico", "resumo_do_dia"}
ACAO_NO_PASSADO = re.compile(r"(?<!não )(?<!nao )\b(liguei|desliguei|ativei|acionei|mudei|alterei|criei|registrei|removi|enviei|programei|agendei|ligando|desligando|listando|verificando|consultando|enviando|buscando|checando|criando|mudando)\b|\bfo(i|ram) (ligad|desligad|ativad|criad|alterad|mudad|enviad|registrad)|responda sim|\bconfirm", re.IGNORECASE)
EXCECAO = re.compile(r"\b(menos|exceto|deix[ae]|mant[ée]m|mantenha|sem mexer)\b(.*)", re.IGNORECASE | re.DOTALL)
NOMES_DISPOSITIVO = {"ventilador": r"ventiladore?s?|ventila[çc][ãa]o", "luz": r"luz|luzes|l[âa]mpadas?", "bomba": r"bomba|irriga[çc][ãa]o|regar?"}
NAO_CITADO = "o pedido não falava desse dispositivo"
CONDICIONAL = re.compile(r"\b(se|quando|caso)\b[^.?!]*\b(passar|cair|chegar|subir|baixar|ficar|atingir|for|estiver|esteja|est[aá])\b", re.IGNORECASE)
MOTIVO_CONDICIONAL = "pedido com condição vira alerta, não ação imediata"
VERBO = {"ligar": re.compile(r"\b(lig\w*|acend\w*|ativ\w*)\b", re.IGNORECASE), "desligar": re.compile(r"\b(deslig\w*|apag\w*|par[ae]\w*)\b", re.IGNORECASE)}
SO_AVISO = "; alerta criado só como aviso, sem ação: {porque}. Ações automáticas possíveis: ligar ou desligar ventilador ou luz e desligar a bomba; ligar a bomba sempre pede confirmação"
NUMERO_DE_SENSOR = re.compile(r"\d+(?:[.,]\d+)?\s*(?:°|graus|%|por cento|lx|lux)", re.IGNORECASE)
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
    todos = re.search(r"\btud[oa]\b|\btodos\b", resto, re.IGNORECASE)  # "deixa tudo como está"
    return {nome: acoes for nome, padrao in NOMES_DISPOSITIVO.items() if todos or re.search(rf"\b({padrao})\b", resto, re.IGNORECASE)}


def citados(*textos):
    """Dispositivos de que o usuário falou; 'tudo' vale por todos. O modelo de 3B às vezes troca a bomba pelo ventilador."""
    texto = " ".join(t or "" for t in textos)
    if re.search(r"\btud[oa]\b|\btod[oa]s\b", texto, re.IGNORECASE):
        return set(NOMES_DISPOSITIVO)
    return {nome for nome, padrao in NOMES_DISPOSITIVO.items() if re.search(rf"\b({padrao})\b", texto, re.IGNORECASE)}


def contradiz_estado(resposta, estados):
    """'Bomba ligada' com a bomba desligada: o texto afirma um estado diferente do real."""
    for nome, padrao in NOMES_DISPOSITIVO.items():
        for achado in re.finditer(rf"\b({padrao})\b[^.;,]{{0,25}}?\b(ligad|desligad)", resposta or "", re.IGNORECASE):
            dito = "desligado" if achado.group(2).lower() == "desligad" else "ligado"
            if estados.get(nome) and estados[nome] != dito:
                return True
    return False


def resumo_de_acoes(lote):
    """'Pronto: ventilador desligado; luz já estava desligada; bomba: não mexi, como você pediu.'"""
    partes = []
    for nome, args, saida in lote:
        resultado = str(saida.get("resultado", ""))
        alvo = (args or {}).get("nome") or nome
        if resultado.startswith("feito agora: "):
            partes.append(resultado.removeprefix("feito agora: "))
        elif resultado.startswith("já estava: "):
            dispositivo, estado = resultado.removeprefix("já estava: ").split(" ", 1)
            partes.append(f"{dispositivo} já estava {estado}")
        elif saida.get("motivo") == NAO_CITADO:
            partes.append(f"{alvo}: não mexi, o pedido não falava dele")
        elif saida.get("motivo") == "o usuário pediu para não mexer":
            partes.append(f"{alvo}: não mexi, como você pediu")
        else:
            partes.append(f"{alvo}: {saida.get('motivo') or resultado}")
    if partes and all(p.endswith("não mexi, como você pediu") for p in partes):
        return "Combinado, não mexi em nada."
    return ("Pronto: " + "; ".join(partes) + ".") if partes else ""


def frase_alerta(args, saida):
    """Resposta de criar_alerta montada do que foi feito: o modelo de 3B escrevia 'liguei a bomba' sem ter ligado."""
    args, resultado = args or {}, str(saida.get("resultado", ""))
    if "já existe" in resultado:
        return "Esse alerta já existia; não criei outro."
    unidade = "°C" if args.get("sensor") == "temperatura" else "%"
    quando = f"quando a {args.get('sensor')} {'passar de' if args.get('condicao') == 'acima' else 'cair abaixo de'} {args.get('valor')}{unidade}"
    if saida.get("aviso"):
        return f"{saida['aviso']} Te aviso {quando}."
    comando, _, dispositivo = str(args.get("acao") or "").partition("_")
    if not dispositivo:
        agora = " Agora já está assim; o aviso vem no próximo cruzamento." if "já verdadeira" in str(saida.get("motivo", "")) else ""
        return f"Combinado: te aviso {quando}.{agora}"
    artigo = "a" if dispositivo in ("luz", "bomba") else "o"
    estado = ("ligad" if comando == "ligar" else "desligad") + artigo
    frase = f"Combinado: {quando}, {'ligo' if comando == 'ligar' else 'desligo'} {artigo} {dispositivo} e te aviso."
    if resultado.startswith("condição já vale agora"):
        frase += f" Como já está assim agora, deixei {artigo} {dispositivo} {estado}."
    return frase


def alegacao_sem_ferramenta(resposta, chamadas, pendencia_criada, estados=None):
    if pendencia_criada or any(c.get("nome") in FERRAMENTAS_DE_ACAO for c in chamadas):
        return False
    if ACAO_NO_PASSADO.search(resposta or ""):
        return True
    if chamadas:
        return False
    if NUMERO_DE_SENSOR.search(resposta or ""):
        return True  # valor de sensor sem ler o sensor é inventado
    # com o estado real em mãos, só é mentira se contradiz o estado; sem ele, qualquer afirmação de estado é suspeita
    return contradiz_estado(resposta, estados) if estados else bool(ESTADO_DE_DISPOSITIVO.search(resposta or ""))


class Orquestrador:
    def __init__(self, config, ha, modelo, ferramentas, mqtt, auditoria, transcritor=None):
        self.config, self.ha, self.modelo, self.ferramentas = config, ha, modelo, ferramentas
        self.mqtt, self.auditoria, self.transcritor = mqtt, auditoria, transcritor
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
        de_audio = bool(mensagem.get("audio"))
        if de_audio:
            try:
                texto = self.transcritor.transcrever(mensagem["audio"]) if self.transcritor else ""
            except Exception:
                texto = ""
            if not texto:
                resposta = "Não consegui entender o áudio, mande em texto." if self.transcritor else "Ainda não entendo áudio, mande em texto."
                self.responder(resposta, numero)
                auditoria["resposta"] = resposta
                self.auditoria.registrar(auditoria)
                return
            auditoria["mensagem"], auditoria["audio"] = texto, True
        pendente = self.pendencias.get(numero)
        if pendente and de_audio and time.time() <= pendente["expira"]:
            # transcrição pode errar: a bomba só é confirmada ou cancelada por texto digitado
            resposta = f"🎤 Entendi: “{texto}”\nPara ligar a bomba, digite SIM. Qualquer outra mensagem em texto cancela."
            self.responder(resposta, numero)
            auditoria.update({"origem": "confirmacao", "entendido": "conversa sem ação", "resposta": resposta})
            self.auditoria.registrar(auditoria)
            return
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
        estado, estados = self._estado_atual()
        hist = self.historicos.setdefault(numero, [])
        cutoff = time.time() - 600
        hist[:] = [x for x in hist if x[0] >= cutoff][-2:]
        messages = [{"role": "system", "content": SYSTEM.format(estado=estado, agora=now.strftime("%d/%m/%Y %H:%M"))}]
        for _, anteriores in hist:
            messages.extend(anteriores)
        pedido = {"role": "user", "content": texto}
        messages.append(pedido)
        # modelo pequeno presta mais atenção no fim: repete o estado logo depois do pedido (fica fora do histórico)
        messages.append({"role": "system", "content": "Lembrete, estado agora: " + estado.replace("\n- ", "; ").lstrip("- ")})
        turno = [pedido]
        # a mensagem anterior só vale quando esta não cita nenhum aparelho ("liga ele" depois de "e o ventilador?")
        falados = citados(texto) or citados(hist[-1][1][0]["content"] if hist else "")
        contexto = {"falados": falados, "texto": texto}
        calls_auditoria, resposta, falha = [], "", False
        try:
            resposta = self._rodar(messages, turno, calls_auditoria, numero, excluidos(texto), estados, contexto)
            if alegacao_sem_ferramenta(resposta, calls_auditoria, numero in self.pendencias, estados):
                auditoria["alucinacao_corrigida"] = resposta
                messages.extend([{"role": "assistant", "content": resposta}, {"role": "user", "content": CORRECAO}])
                resposta = self._rodar(messages, turno, calls_auditoria, numero, excluidos(texto), estados, contexto)
                if alegacao_sem_ferramenta(resposta, calls_auditoria, numero in self.pendencias, estados):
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
        if de_audio:
            resposta = f"🎤 Entendi: “{texto}”\n{resposta}"
        self.responder(resposta, numero)
        entendidos = [f"{x['nome']}({', '.join(f'{k}={v}' for k, v in (x.get('args') or {}).items())})" for x in calls_auditoria if x.get("nome")]
        auditoria.update({"entendido": "; ".join(entendidos) or "conversa sem ação", "ferramentas": calls_auditoria, "resposta": resposta, "duracao_ms": int((time.monotonic() - inicio) * 1000)})
        self.auditoria.registrar(auditoria)

    def _estado_atual(self):
        """Foto da estufa para o prompt: dispositivos e modo. Sensores vêm sempre da ferramenta, com o valor do momento."""
        from .ha import DISPOSITIVOS
        linhas, estados = [], {}
        for nome, entidade in DISPOSITIVOS.items():
            try:
                estados[nome] = ROTULOS.get(self.ha.estado(entidade)["state"], "desconhecido")
            except Exception:
                estados[nome] = "indisponível"
            linhas.append(f"- {nome.capitalize()}: {estados[nome]}")
        try:
            linhas.append(f"- Modo: {self.ha.estado('select.estufa_modo')['state']}")
        except Exception:
            linhas.append("- Modo: indisponível")
        conhecidos = {k: v for k, v in estados.items() if v in ("ligado", "desligado")}
        return "\n".join(linhas), conhecidos or None

    def _executar(self, nome, args, numero, proibidos, estados, contexto=None):
        """Regras no código antes da ferramenta: dispositivo não citado, condição, verbo trocado, exceções do usuário e o que já está como foi pedido."""
        if contexto and isinstance(args, dict):
            falados, texto = contexto["falados"], contexto["texto"]
            if nome == "controlar_dispositivo" and args.get("nome") in NOMES_DISPOSITIVO and args["nome"] not in falados:
                return {"permitido": False, "motivo": NAO_CITADO, "resultado": f"não executado: o usuário não falou de {args['nome']}; não mexa nele e responda só ao que foi pedido"}
            if nome == "controlar_dispositivo" and CONDICIONAL.search(texto):
                # "apaga a luz se passar de 30" executado na hora: o modelo ignora o "se"
                return {"permitido": False, "motivo": MOTIVO_CONDICIONAL, "resultado": "não executado agora: o pedido tem uma condição; use criar_alerta com sensor, condicao, valor e acao"}
            comando, _, dispositivo = str(args.get("acao") or "").partition("_")
            if nome == "criar_alerta" and dispositivo:
                porque = f"o usuário não falou de {dispositivo}" if dispositivo not in falados else f"o pedido não era para {comando} {dispositivo}" if not VERBO[comando].search(texto) else ""
                if porque:
                    # o modelo troca o aparelho ou inverte liga/desliga para caber nas ações permitidas
                    saida = self.ferramentas.executar(nome, {k: v for k, v in args.items() if k != "acao"}, numero)
                    saida["resultado"] = f"{saida.get('resultado', '')}" + SO_AVISO.format(porque=porque)
                    bomba = " Ligar a bomba sozinha não é permitido; ela sempre pede confirmação." if "bomba" in falados and VERBO["ligar"].search(texto) else ""
                    saida["aviso"] = f"Criei o alerta de {args.get('sensor')} só como aviso, sem ação automática.{bomba}"
                    return saida
        if nome == "controlar_dispositivo" and isinstance(args, dict) and args.get("nome") in estados | proibidos:
            alvo, acao = args["nome"], args.get("acao")
            if acao in proibidos.get(alvo, ()):
                # o modelo de 3B às vezes mexe no que o usuário mandou deixar
                return {"permitido": False, "motivo": "o usuário pediu para não mexer", "resultado": f"não mexi: o usuário pediu para deixar {alvo} como está"}
            if estados.get(alvo) == ("ligado" if acao == "ligar" else "desligado") and "minutos" not in args:
                return {"permitido": True, "resultado": f"já estava: {alvo} {acao.removesuffix('r')}d{'a' if alvo in ('luz', 'bomba') else 'o'}"}
        return self.ferramentas.executar(nome, args, numero)

    def _rodar(self, messages, turno, calls_auditoria, numero, proibidos=None, estados=None, contexto=None):
        proibidos, estados = proibidos or {}, estados or {}
        resposta, feitas = "", set()
        for _ in range(self.config.agente_max_iteracoes):
            resposta, chamadas = self.modelo.chat(messages, self.ferramentas.esquemas)
            if not chamadas:
                return resposta
            # o modelo repete a mesma chamada de uma rodada para outra: para e responde com o que já foi feito
            if all((c.get("function", {}).get("name", ""), json.dumps(c.get("function", {}).get("arguments", {}), sort_keys=True, default=str)) in feitas for c in chamadas):
                avisos = [c["aviso"] for c in calls_auditoria if c.get("aviso")]
                return " ".join(dict.fromkeys(avisos)) or resposta or resumo_de_acoes([(c["nome"], c.get("args"), c) for c in calls_auditoria]) or "Pronto."
            pedido_ferramentas = {"role": "assistant", "content": resposta, "tool_calls": chamadas}
            messages.append(pedido_ferramentas)
            turno.append(pedido_ferramentas)
            lote, vistos = [], set()
            for chamada in chamadas:
                fn = chamada.get("function", {})
                nome, args = fn.get("name", ""), fn.get("arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = None
                chave = (nome, json.dumps(args, sort_keys=True, default=str))
                if chave in vistos:
                    continue  # o modelo às vezes repete a mesma ação no mesmo pedido
                vistos.add(chave)
                feitas.add(chave)
                saida = self._executar(nome, args, numero, proibidos, estados, contexto)
                calls_auditoria.append({"nome": nome, "args": args, **saida})
                lote.append((nome, args, saida))
                retorno = {"role": "tool", "tool_name": nome, "content": json.dumps(saida, ensure_ascii=False)}
                messages.append(retorno)
                turno.append(retorno)
            # as outras ações do pedido rodam antes de pedir a confirmação da bomba
            if any(saida.get("resultado") == "aguardando confirmação" for _, _, saida in lote):
                outros = resumo_de_acoes([x for x in lote if x[2].get("resultado") != "aguardando confirmação"])
                return (outros + " " if outros else "") + f"Confirma ligar a bomba por {self.pendencias[numero]['minutos']} min? Responda SIM"
            if all(nome == "criar_alerta" and saida.get("permitido") for nome, _, saida in lote):
                return " ".join(frase_alerta(args, saida) for _, args, saida in lote)
            # ações recusadas para o modelo refazer (não citado, condição): ele continua e responde
            if all(nome in ("controlar_dispositivo", "mudar_modo") for nome, _, _ in lote) and not all(saida.get("motivo") in (NAO_CITADO, MOTIVO_CONDICIONAL) for _, _, saida in lote):
                # só ligar/desligar/modo: a resposta sai do que de fato aconteceu, sem o modelo reescrever
                return resumo_de_acoes(lote)
        return resposta
