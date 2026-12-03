import json
import re
import time
from datetime import datetime

from .security import autorizado, confirmar_sim
from .tools import TOPICOS_COMANDO


SYSTEM = """
Você é a "Estufa IA", assistente de uma estufa que conversa pelo WhatsApp, sempre em português do Brasil.

## Estufa agora
{estado}
- Data e hora: {agora}
- Este estado é lido do Home Assistant a cada mensagem: confie nele, não na memória da conversa.

## Escolhendo as ações
1. Use o estado acima para dizer o que está ligado. Para ligar ou desligar, liste a ação mesmo assim: o sistema confere e não repete o que já está feito.
2. Mexa só no que o usuário pediu. O que ele mandar deixar ("menos", "exceto", "deixa") fica como está.
3. Pedido condicional ("liga o ventilador se passar de 28"): crie um alerta com a ação. O sistema confere o sensor e, se a condição já valer, faz a ação na hora.
4. As ações rodam NA HORA, antes de o usuário ler a resposta. Quem pede a confirmação da bomba é o sistema, nunca você.
5. Você só usa as ferramentas: não publica em tópicos MQTT nem roda comandos. Assunto fora da estufa: responda "Só consigo ajudar com a estufa."

## Escrevendo a resposta
- Até 3 frases curtas, em tom amigável.
- Ação feita: confirme no passado ("Liguei o ventilador"). Nunca ofereça a ação nem mande o usuário rodar comando.
- Números (temperatura, umidade, luz) só do resultado das ferramentas; nunca invente.
- Sem ação: nunca diga que mudou algo.
""".strip()

ROTULOS = {"on": "ligado", "off": "desligado"}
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
        elif saida.get("motivo") == "o usuário pediu para não mexer":
            partes.append(f"{alvo}: não mexi, como você pediu")
        else:
            partes.append(f"{alvo}: {saida.get('motivo') or resultado}")
    return ("Pronto: " + "; ".join(partes) + ".") if partes else ""


def alegacao_sem_ferramenta(resposta, chamadas, pendencia_criada, estados=None):
    if pendencia_criada or any(c.get("nome") in FERRAMENTAS_DE_ACAO for c in chamadas):
        return False
    if ACAO_NO_PASSADO.search(resposta or ""):
        return True
    if chamadas:
        return False
    # com o estado real em mãos, só é mentira se contradiz o estado; sem ele, qualquer afirmação de estado é suspeita
    return contradiz_estado(resposta, estados) if estados else bool(ESTADO_DE_DISPOSITIVO.search(resposta or ""))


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
        calls_auditoria, resposta, falha = [], "", False
        try:
            resposta = self._rodar(messages, turno, calls_auditoria, numero, excluidos(texto), estados)
            if alegacao_sem_ferramenta(resposta, calls_auditoria, numero in self.pendencias, estados):
                auditoria["alucinacao_corrigida"] = resposta
                messages.extend([{"role": "assistant", "content": resposta}, {"role": "user", "content": CORRECAO}])
                resposta = self._rodar(messages, turno, calls_auditoria, numero, excluidos(texto), estados)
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

    def _executar(self, nome, args, numero, proibidos, estados):
        """Regras no código antes da ferramenta: exceções do usuário e o que já está como foi pedido."""
        if nome == "controlar_dispositivo" and isinstance(args, dict) and args.get("nome") in estados | proibidos:
            alvo, acao = args["nome"], args.get("acao")
            if acao in proibidos.get(alvo, ()):
                # o modelo de 3B às vezes mexe no que o usuário mandou deixar
                return {"permitido": False, "motivo": "o usuário pediu para não mexer", "resultado": f"não mexi: o usuário pediu para deixar {alvo} como está"}
            if estados.get(alvo) == ("ligado" if acao == "ligar" else "desligado") and "minutos" not in args:
                return {"permitido": True, "resultado": f"já estava: {alvo} {acao.removesuffix('r')}d{'a' if alvo in ('luz', 'bomba') else 'o'}"}
        return self.ferramentas.executar(nome, args, numero)

    def _rodar(self, messages, turno, calls_auditoria, numero, proibidos=None, estados=None):
        proibidos, estados = proibidos or {}, estados or {}
        resposta = ""
        for _ in range(self.config.agente_max_iteracoes):
            resposta, chamadas = self.modelo.chat(messages, self.ferramentas.esquemas)
            if not chamadas:
                return resposta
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
                saida = self._executar(nome, args, numero, proibidos, estados)
                calls_auditoria.append({"nome": nome, "args": args, **saida})
                lote.append((nome, args, saida))
                retorno = {"role": "tool", "tool_name": nome, "content": json.dumps(saida, ensure_ascii=False)}
                messages.append(retorno)
                turno.append(retorno)
            # as outras ações do pedido rodam antes de pedir a confirmação da bomba
            if any(saida.get("resultado") == "aguardando confirmação" for _, _, saida in lote):
                outros = resumo_de_acoes([x for x in lote if x[2].get("resultado") != "aguardando confirmação"])
                return (outros + " " if outros else "") + f"Confirma ligar a bomba por {self.pendencias[numero]['minutos']} min? Responda SIM"
            if all(nome in ("controlar_dispositivo", "mudar_modo") for nome, _, _ in lote):
                # só ligar/desligar/modo: a resposta sai do que de fato aconteceu, sem o modelo reescrever
                return resumo_de_acoes(lote)
        return resposta
