import json
import math
from datetime import datetime

from .ha import DISPOSITIVOS, SENSORES


def definicoes(config):
    def tool(nome, descricao, props, obrigatorios=()):
        return {"type": "function", "function": {"name": nome, "description": descricao, "parameters": {"type": "object", "properties": props, "required": list(obrigatorios), "additionalProperties": False}}}
    enum = lambda vals: {"type": "string", "enum": vals}
    inteiro = lambda minimo, maximo: {"type": "integer", "minimum": minimo, "maximum": maximo}
    return [
        tool("ler_sensor", "Lê valores atuais reais da estufa.", {"nome": enum(["temperatura", "umidade", "luminosidade", "todos"])}, ["nome"]),
        tool("consultar_historico", "Resume leituras reais recentes.", {"sensor": enum(list(SENSORES)), "horas": inteiro(1, 48)}, ["sensor", "horas"]),
        tool("controlar_dispositivo", "Controla apenas um dispositivo permitido.", {"nome": enum(list(DISPOSITIVOS)), "acao": enum(["ligar", "desligar"]), "minutos": inteiro(1, config.bomba_max_min)}, ["nome", "acao"]),
        tool("listar_dispositivos", "Lista estados atuais dos dispositivos e modo.", {}),
        tool("criar_alerta", "Cria um alerta de limiar de temperatura ou umidade.", {"sensor": enum(["temperatura", "umidade"]), "condicao": enum(["acima", "abaixo"]), "valor": {"type": "number", "minimum": 0, "maximum": 100}, "acao": enum(["ligar_ventilador", "desligar_ventilador", "ligar_luz", "desligar_luz"])}, ["sensor", "condicao", "valor"]),
        tool("listar_alertas", "Lista alertas ativos.", {}),
        tool("remover_alerta", "Remove um alerta ativo pelo identificador.", {"id": {"type": "string"}}, ["id"]),
        tool("mudar_modo", "Muda o modo da estufa.", {"modo": enum(["normal", "noite", "ferias"])}, ["modo"]),
        tool("enviar_grafico", "Envia gráfico de histórico real.", {"sensor": enum(list(SENSORES)), "horas": inteiro(1, 48)}, ["sensor", "horas"]),
        tool("resumo_do_dia", "Envia o resumo diário e gráfico.", {}),
    ]


class RegistroFerramentas:
    def __init__(self, config, ha, mqtt, alertas, agenda, graficos, pendencias):
        self.config, self.ha, self.mqtt = config, ha, mqtt
        self.alertas, self.agenda, self.graficos, self.pendencias = alertas, agenda, graficos, pendencias
        self.esquemas = definicoes(config)

    def validar(self, nome, args):
        byname = {x["function"]["name"]: x["function"]["parameters"] for x in self.esquemas}
        if nome not in byname:
            return "ferramenta inexistente"
        if not isinstance(args, dict):
            return "argumentos devem ser objeto JSON"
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
        if nome == "criar_alerta" and args["sensor"] == "temperatura" and args["valor"] > 50:
            return "valor fora da faixa permitida para temperatura"
        return None

    def executar(self, nome, args, numero=None):
        motivo = self.validar(nome, args)
        if motivo:
            return {"permitido": False, "motivo": motivo, "resultado": motivo}
        try:
            if nome == "ler_sensor":
                nomes = list(SENSORES) if args["nome"] == "todos" else [args["nome"]]
                return {"permitido": True, "resultado": json.dumps({n: self.ha.sensor(n) for n in nomes}, ensure_ascii=False)}
            if nome == "consultar_historico":
                from .history import estatisticas
                return {"permitido": True, "resultado": json.dumps(estatisticas(self.ha.historico(args["sensor"], args["horas"]), args["sensor"]), ensure_ascii=False)}
            if nome == "controlar_dispositivo":
                n, acao = args["nome"], args["acao"]
                if n == "luz" and acao == "ligar" and self.ha.estado("select.estufa_modo")["state"] == "noite":
                    return {"permitido": False, "motivo": "modo noite: as plantas precisam de escuro", "resultado": "modo noite: as plantas precisam de escuro"}
                if n == "bomba" and acao == "ligar":
                    self.pendencias[numero] = {"nome": n, "acao": acao, "minutos": args["minutos"], "expira": __import__("time").time() + self.config.confirmacao_expira_s}
                    return {"permitido": True, "resultado": "aguardando confirmação", "motivo": "ação sensível"}
                self.mqtt.publicar(f"estufa/dispositivo/{n}/set", "ON" if acao == "ligar" else "OFF")
                if "minutos" in args and acao == "ligar":
                    self.agenda.agendar(args["minutos"] * 60, lambda: self.mqtt.publicar(f"estufa/dispositivo/{n}/set", "OFF"))
                return {"permitido": True, "resultado": f"{n} {acao}"}
            if nome == "listar_dispositivos":
                estados = {n: self.ha.estado(e)["state"] for n, e in DISPOSITIVOS.items()}
                estados["modo"] = self.ha.estado("select.estufa_modo")["state"]
                return {"permitido": True, "resultado": json.dumps(estados, ensure_ascii=False)}
            if nome == "criar_alerta":
                dados = dict(args)
                acao = dados.get("acao")
                if acao:
                    dispositivo, comando = acao.split("_")
                    dados["acao"] = {"dispositivo": dispositivo, "acao": comando}
                alert = self.alertas.criar(dados, numero)
                return {"permitido": True, "resultado": json.dumps(alert, ensure_ascii=False)}
            if nome == "listar_alertas":
                return {"permitido": True, "resultado": json.dumps(self.alertas.ativos, ensure_ascii=False)}
            if nome == "remover_alerta":
                return {"permitido": True, "resultado": str(self.alertas.remover(args["id"]))}
            if nome == "mudar_modo":
                self.mqtt.publicar("estufa/modo/set", args["modo"])
                return {"permitido": True, "resultado": f"modo {args['modo']} solicitado"}
            if nome == "enviar_grafico":
                return {"permitido": True, "resultado": self.graficos.enviar(args["sensor"], args["horas"], numero)}
            if nome == "resumo_do_dia":
                return {"permitido": True, "resultado": self.graficos.resumo(numero)}
        except Exception as erro:
            return {"permitido": False, "motivo": str(erro), "resultado": f"erro: {erro}"}
