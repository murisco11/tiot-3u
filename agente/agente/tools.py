import json
import time

from .ha import DISPOSITIVOS, SENSORES

TOPICOS_COMANDO = {
    "ventilador": "estufa/dispositivo/ventilador/set",
    "luz": "estufa/dispositivo/luz/set",
    "bomba": "estufa/dispositivo/bomba/set",
}


def definicoes(config):
    def tool(nome, descricao, props, obrigatorios=()):
        return {"type": "function", "function": {"name": nome, "description": descricao, "parameters": {"type": "object", "properties": props, "required": list(obrigatorios), "additionalProperties": False}}}
    enum = lambda vals: {"type": "string", "enum": vals}
    inteiro = lambda minimo, maximo: {"type": "integer", "minimum": minimo, "maximum": maximo}
    return [
        tool("ler_sensor", "Lê o valor atual de um sensor da estufa. Use nome='todos' para ver temperatura, umidade e luminosidade de uma vez (ex.: 'mostre os sensores', 'como está a estufa?').", {"nome": enum(["temperatura", "umidade", "luminosidade", "todos"])}, ["nome"]),
        tool("consultar_historico", "Média, mínimo, máximo e tendência de um sensor nas últimas horas (ex.: 'como foi a temperatura nas últimas 3 horas?' -> sensor=temperatura, horas=3).", {"sensor": enum(list(SENSORES)), "horas": inteiro(1, 48)}, ["sensor", "horas"]),
        tool("controlar_dispositivo", "Liga ou desliga o ventilador, a luz de cultivo ou a bomba de irrigação. 'minutos' é opcional: chame sem ele quando o usuário não disser tempo (ex.: 'liga a luz' -> nome=luz, acao=ligar; 'liga a bomba' -> nome=bomba, acao=ligar). Use 'minutos' só se o usuário disser o tempo (ex.: 'liga a bomba por 5 minutos'). O sistema pede a confirmação da bomba sozinho.", {"nome": enum(list(DISPOSITIVOS)), "acao": enum(["ligar", "desligar"]), "minutos": inteiro(1, config.bomba_max_min)}, ["nome", "acao"]),
        tool("listar_dispositivos", "Diz quais dispositivos estão ligados ou desligados e o modo atual da estufa.", {}),
        tool("criar_alerta", "Avisa o usuário quando a temperatura ou a umidade cruzar um valor. Pedido só de aviso não tem 'acao' (ex.: 'me avisa se a umidade cair abaixo de 40' -> sensor=umidade, condicao=abaixo, valor=40). Use 'acao' apenas se o usuário pedir para ligar ou desligar algo nesse momento (ex.: 'liga o ventilador se passar de 28' -> sensor=temperatura, condicao=acima, valor=28, acao=ligar_ventilador; 'desliga a bomba quando a umidade passar de 70' -> sensor=umidade, condicao=acima, valor=70, acao=desligar_bomba). Ligar a bomba sozinho não existe: sem 'acao' nesse caso.", {"sensor": enum(["temperatura", "umidade"]), "condicao": enum(["acima", "abaixo"]), "valor": {"type": "number", "minimum": 0, "maximum": 100}, "acao": enum(["ligar_ventilador", "desligar_ventilador", "ligar_luz", "desligar_luz", "desligar_bomba"])}, ["sensor", "condicao", "valor"]),
        tool("listar_alertas", "Lista os alertas que o usuário criou e ainda estão ativos.", {}),
        tool("remover_alerta", "Remove um alerta ativo pelo id mostrado em listar_alertas, ou todos com id='todos'.", {"id": {"type": "string"}}, ["id"]),
        tool("mudar_modo", "Muda o modo da estufa: normal, noite (luz sempre apagada) ou ferias (rega automática). Só use quando o usuário pedir um modo pelo nome.", {"modo": enum(["normal", "noite", "ferias"])}, ["modo"]),
        tool("enviar_grafico", "Envia pelo WhatsApp a imagem de um gráfico do histórico de um sensor (ex.: 'me manda o gráfico da temperatura das últimas 6 horas').", {"sensor": enum(list(SENSORES)), "horas": inteiro(1, 48)}, ["sensor", "horas"]),
        tool("resumo_do_dia", "Envia o resumo do dia com números e gráfico (o mesmo das 18h).", {}),
    ]


class RegistroFerramentas:
    def __init__(self, config, ha, mqtt, alertas, agenda, graficos, pendencias):
        self.config, self.ha, self.mqtt = config, ha, mqtt
        self.alertas, self.agenda, self.graficos, self.pendencias = alertas, agenda, graficos, pendencias
        self.esquemas = definicoes(config)
        self.nomes = {x["function"]["name"]: set(x["function"]["parameters"]["properties"]) for x in self.esquemas}

    def validar(self, nome, args):
        byname = {x["function"]["name"]: x["function"]["parameters"] for x in self.esquemas}
        if nome not in byname:
            return "ferramenta inexistente"
        if not isinstance(args, dict):
            return "argumentos devem ser objeto JSON"
        if nome == "controlar_dispositivo" and isinstance(args.get("minutos"), int) and args["minutos"] > self.config.bomba_max_min:
            return f"minutos excede BOMBA_MAX_MIN ({self.config.bomba_max_min})"
        schema = byname[nome]
        faltam = set(schema.get("required", [])) - args.keys()
        if faltam:
            return "faltam argumentos: " + ", ".join(sorted(faltam))
        for chave, valor in args.items():
            regra = schema["properties"].get(chave)
            if regra is None:
                return f"argumento desconhecido: {chave}"
            if "enum" in regra and valor not in regra["enum"]:
                return f"{chave} fora das opções permitidas"
            if "minimum" in regra:
                tipo_invalido = isinstance(valor, bool) or not isinstance(valor, (int, float))
                if regra["type"] == "integer":
                    tipo_invalido = tipo_invalido or not isinstance(valor, int)
                if tipo_invalido or not regra["minimum"] <= valor <= regra["maximum"]:
                    return f"{chave} fora da faixa permitida"
        if nome == "controlar_dispositivo":
            if args["nome"] == "bomba" and args["acao"] == "ligar" and "minutos" not in args:
                return "minutos obrigatórios para ligar a bomba"
            if "minutos" in args and args["minutos"] > self.config.bomba_max_min:
                return f"minutos excede BOMBA_MAX_MIN ({self.config.bomba_max_min})"
        if nome == "criar_alerta" and args["valor"] > (50 if args["sensor"] == "temperatura" else 100):
            return f"valor fora da faixa permitida para {args['sensor']}"
        return None

    def executar(self, nome, args, numero=None):
        if nome == "__chamada_malformada__":
            return {"permitido": False, "motivo": "chamada malformada", "resultado": "chamada malformada"}
        if nome == "controlar_dispositivo" and isinstance(args, dict) and args.get("nome") == "bomba" and args.get("acao") == "ligar":
            args = {"minutos": 5, **args}
        if isinstance(args, dict) and nome in self.nomes:
            permitidos = self.nomes[nome]
            args = {k: v for k, v in args.items() if k in permitidos}
        motivo = self.validar(nome, args)
        if motivo:
            return {"permitido": False, "motivo": motivo, "resultado": motivo}
        try:
            if nome == "ler_sensor":
                nomes = list(SENSORES) if args["nome"] == "todos" else [args["nome"]]
                return {"permitido": True, "resultado": json.dumps({n: self.ha.sensor(n) for n in nomes}, ensure_ascii=False)}
            if nome == "consultar_historico":
                from .history import estatisticas
                return {"permitido": True, "resultado": json.dumps(estatisticas(self.ha.historico(args["sensor"], args["horas"]), args["sensor"], self.config.tz), ensure_ascii=False)}
            if nome == "controlar_dispositivo":
                n, acao = args["nome"], args["acao"]
                if n == "luz" and acao == "ligar" and self.ha.estado("select.estufa_modo")["state"] == "noite":
                    return {"permitido": False, "motivo": "modo noite: as plantas precisam de escuro", "resultado": "modo noite: as plantas precisam de escuro"}
                if n == "bomba" and acao == "ligar":
                    self.pendencias[numero] = {"nome": n, "acao": acao, "minutos": args["minutos"], "expira": time.time() + self.config.confirmacao_expira_s}
                    return {"permitido": True, "resultado": "aguardando confirmação", "motivo": "ação sensível"}
                topico = TOPICOS_COMANDO[n]
                self.mqtt.publicar(topico, "ON" if acao == "ligar" else "OFF")
                if "minutos" in args and acao == "ligar":
                    self.agenda.agendar(args["minutos"] * 60, lambda: self.mqtt.publicar(topico, "OFF"))
                estado = ("ligad" if acao == "ligar" else "desligad") + ("a" if n in ("luz", "bomba") else "o")
                prazo = f" por {args['minutos']} min" if "minutos" in args and acao == "ligar" else ""
                return {"permitido": True, "resultado": f"feito agora: {n} {estado}{prazo}"}
            if nome == "listar_dispositivos":
                estados = {n: self.ha.estado(e)["state"] for n, e in DISPOSITIVOS.items()}
                estados["modo"] = self.ha.estado("select.estufa_modo")["state"]
                return {"permitido": True, "resultado": json.dumps(estados, ensure_ascii=False)}
            if nome == "criar_alerta":
                dados = dict(args)
                acao = dados.get("acao")
                chave = lambda a: (a.get("sensor"), a.get("condicao"), a.get("valor"), (a.get("acao") or {}).get("dispositivo") if isinstance(a.get("acao"), dict) else a.get("acao"))
                if any(chave(a) == chave({**dados, "acao": acao.split("_", 1)[1] if acao else None}) for a in self.alertas.ativos):
                    return {"permitido": True, "resultado": "esse alerta já existe; nada criado"}
                if acao:
                    comando, dispositivo = acao.split("_", 1)
                    dados["acao"] = {"dispositivo": dispositivo, "acao": comando}
                alert = self.alertas.criar(dados, numero)
                if alert.get("ja_verdadeiro") and acao:
                    # "liga o ventilador se passar de 28" com 29 °C agora: faz a ação já, sem esperar o próximo cruzamento
                    feito = self.executar("controlar_dispositivo", {"nome": dados["acao"]["dispositivo"], "acao": dados["acao"]["acao"]}, numero)
                    return {"permitido": True, "resultado": f"condição já vale agora; {feito['resultado']}; alerta criado para os próximos cruzamentos"}
                return {"permitido": True, "resultado": json.dumps(alert, ensure_ascii=False), "motivo": "condição já verdadeira agora; o alerta dispara no próximo cruzamento" if alert.get("ja_verdadeiro") else ""}
            if nome == "listar_alertas":
                return {"permitido": True, "resultado": json.dumps(self.alertas.ativos, ensure_ascii=False)}
            if nome == "remover_alerta":
                ids = [a["id"] for a in self.alertas.ativos] if args["id"] == "todos" else [args["id"]]
                removidos = sum(bool(self.alertas.remover(i)) for i in ids)
                if removidos:
                    return {"permitido": True, "resultado": f"feito agora: {removidos} alerta(s) removido(s)"}
                # o modelo inventa ids ("umidade_alert"): devolve a lista para ele escolher o certo
                return {"permitido": True, "resultado": "id não encontrado; alertas ativos: " + json.dumps(self.alertas.ativos, ensure_ascii=False)}
            if nome == "mudar_modo":
                self.mqtt.publicar("estufa/modo/set", args["modo"])
                return {"permitido": True, "resultado": f"feito agora: modo alterado para {args['modo']}"}
            if nome == "enviar_grafico":
                return {"permitido": True, "resultado": self.graficos.enviar(args["sensor"], args["horas"], numero)}
            if nome == "resumo_do_dia":
                return {"permitido": True, "resultado": self.graficos.resumo(numero)}
        except Exception as erro:
            return {"permitido": False, "motivo": str(erro), "resultado": f"erro: {erro}"}
