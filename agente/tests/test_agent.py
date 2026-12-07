import json
import time
from types import SimpleNamespace

from agente.security import autorizado, confirmar_sim
from agente.model import ClienteModelo
from agente.history import estatisticas
from agente.tools import RegistroFerramentas
from agente.orchestrator import Orquestrador, FALLBACK, NADA_FEITO, alegacao_sem_ferramenta, excluidos, resumo_de_acoes


class FalsoMQTT:
    def __init__(self):
        self.mensagens = []

    def publicar(self, *args, **kwargs):
        self.mensagens.append((args, kwargs))


class FalsoHA:
    def estado(self, entity):
        return {"state": "normal" if entity == "select.estufa_modo" else "off", "last_changed": "2026-01-01T00:00:00+00:00"}

    def sensor(self, nome):
        return {"valor": 23.4, "unidade": "°C", "ts": "agora"}

    def historico(self, nome, horas):
        return [[{"state": "20", "last_changed": "2026-01-01T00:00:00+00:00"}, {"state": "22", "last_changed": "2026-01-01T01:00:00+00:00"}]]


class FakeAudit:
    def __init__(self):
        self.items = []

    def registrar(self, evento):
        self.items.append(evento)


class FakeAgenda:
    def __init__(self):
        self.jobs = []

    def agendar(self, seconds, callback):
        self.jobs.append((seconds, callback))


class FakeAlert:
    ativos = []

    def criar(self, args, numero):
        self.ativos.append({"id": "x", **args})
        return self.ativos[-1]

    def listar(self):
        return self.ativos

    def remover(self, ident):
        return False


class FakeGraph:
    def enviar(self, *args):
        return "gráfico enviado"

    def resumo(self, *args):
        return "resumo"


class FakeModel:
    def __init__(self, responses):
        self.responses = responses

    def chat(self, messages, tools):
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def setup(tmp_path, model):
    config = SimpleNamespace(bomba_max_min=10, confirmacao_expira_s=120, agente_max_iteracoes=3, numeros_autorizados=("5584999999999",), ollama_model="hermes3:3b", tz=None)
    mqtt, ha, agenda, pendencias = FalsoMQTT(), FalsoHA(), FakeAgenda(), {}
    ferramentas = RegistroFerramentas(config, ha, mqtt, FakeAlert(), agenda, FakeGraph(), pendencias)
    audit = FakeAudit()
    agent = Orquestrador(config, ha, model, ferramentas, mqtt, audit)
    return agent, mqtt, ferramentas, audit, agenda, pendencias


def test_numero_nao_autorizado_e_comando_ignorados():
    agent, mqtt, ferramentas, audit, _, _ = setup(None, FakeModel([]))
    agent.processar({"de": "5555000000000", "texto": "oi"})
    agent.processar({"de": "5584999999999", "texto": "/status"})
    assert [x["origem"] for x in audit.items] == ["ignorado", "ignorado"]
    assert not mqtt.mensagens


def test_nonodigito_e_sim():
    assert autorizado("558499999999", ["5584999999999"])
    assert confirmar_sim("  S.i.m! ")
    assert not confirmar_sim("sim agora")


def test_parser_tool_call_hermes():
    response = SimpleNamespace(status_code=200)
    response.raise_for_status = lambda: None
    response.json = lambda: {"message": {"content": '<tool_call>{"name":"ler_sensor","arguments":{"nome":"temperatura"}}</tool_call>'}}
    client = SimpleNamespace(post=lambda *a, **k: response)
    texto, chamadas = ClienteModelo("http://x", "m", client=client).chat([], [])
    assert texto == ""
    assert chamadas[0]["function"]["name"] == "ler_sensor"


def test_historico_estatistica_e_tendencia():
    resultado = estatisticas([[{"state": "20", "last_changed": "2026-01-01T00:00:00+00:00"}, {"state": "22", "last_changed": "2026-01-01T01:00:00+00:00"}]], "temperatura")
    assert resultado["amostras"] == 2
    assert resultado["tendencia"] == "subindo"
    from zoneinfo import ZoneInfo
    local = estatisticas([[{"state": "20", "last_changed": "2026-01-01T00:00:00+00:00"}]], "temperatura", ZoneInfo("America/Sao_Paulo"))
    assert local["minimo"]["horario"] == "31/12 21:00"


def test_validacao_ferramenta_enum_e_faixa(tmp_path):
    _, _, ferramentas, _, _, _ = setup(tmp_path, FakeModel([]))
    assert ferramentas.validar("nao_existe", {})
    assert ferramentas.validar("mudar_modo", {"modo": "inverno"})
    assert ferramentas.validar("consultar_historico", {"sensor": "temperatura", "horas": 49})


def test_bomba_limite_e_luz_modo_noite(tmp_path):
    agent, mqtt, ferramentas, _, _, _ = setup(tmp_path, FakeModel([]))
    assert "excede" in ferramentas.executar("controlar_dispositivo", {"nome": "bomba", "acao": "ligar", "minutos": 11}, "5584999999999")["motivo"]
    ferramenta = ferramentas
    ferramenta.ha.estado = lambda entity: {"state": "noite"}
    assert "modo noite" in ferramenta.executar("controlar_dispositivo", {"nome": "luz", "acao": "ligar"}, "x")["motivo"]
    assert not mqtt.mensagens


def test_confirmacao_sim_executa_e_expiracao():
    model = FakeModel([("Confirmando.", [])])
    agent, mqtt, _, audit, agenda, pend = setup(None, model)
    numero = "5584999999999"
    pend[numero] = {"nome": "bomba", "acao": "ligar", "minutos": 5, "expira": time.time() + 50}
    agent.processar({"de": numero, "texto": "S.I.M"})
    assert mqtt.mensagens[0][0][0] == "estufa/dispositivo/bomba/set"
    assert audit.items[-1]["origem"] == "confirmacao"
    assert agenda.jobs


def test_confirmacao_cancelada():
    agent, mqtt, _, _, _, pend = setup(None, FakeModel([("Pronto.", [])]))
    numero = "5584999999999"
    pend[numero] = {"nome": "bomba", "acao": "ligar", "minutos": 5, "expira": time.time() + 50}
    agent.processar({"de": numero, "texto": "não"})
    assert numero not in pend
    assert mqtt.mensagens[0][0][1]["texto"] == "Ok, cancelei."


def test_fallback_modelo_falha():
    agent, mqtt, _, _, _, _ = setup(None, FakeModel([RuntimeError("indisponível")]))
    agent.processar({"de": "5584999999999", "texto": "oi"})
    assert mqtt.mensagens[-2][0][0] == "agente/modelo/status"
    assert mqtt.mensagens[-1][0][1]["texto"] == FALLBACK


def test_topico_publicado_mapa_fixo():
    _, mqtt, ferramentas, _, _, _ = setup(None, FakeModel([]))
    ferramentas.executar("controlar_dispositivo", {"nome": "ventilador", "acao": "ligar"})
    assert mqtt.mensagens[0][0] == ("estufa/dispositivo/ventilador/set", "ON")


def test_bomba_sem_minutos_usa_padrao(tmp_path):
    _, _, ferramentas, _, _, pendencias = setup(tmp_path, FakeModel([]))
    resultado = ferramentas.executar("controlar_dispositivo", {"nome": "bomba", "acao": "ligar"}, "5584999999999")
    assert resultado["permitido"]
    assert pendencias["5584999999999"]["minutos"] == 5


def test_luz_noite_recusada_sem_fallback(tmp_path):
    model = FakeModel([("", [{"function": {"name": "controlar_dispositivo", "arguments": {"nome": "luz", "acao": "ligar"}}}]), ("", [])])
    agent, mqtt, ferramentas, _, _, _ = setup(tmp_path, model)
    ferramentas.ha.estado = lambda entity: {"state": "noite"}
    agent.processar({"de": "5584999999999", "texto": "liga a luz"})
    resposta = [x[0][1]["texto"] for x in mqtt.mensagens if x[0][0] == "bot/saida"][-1]
    assert "modo noite" in resposta
    assert resposta != FALLBACK


def test_ha_indisponivel_produz_resposta(tmp_path):
    model = FakeModel([("O modo está indisponível, mas posso ajudar.", [])])
    agent, mqtt, ferramentas, _, _, _ = setup(tmp_path, model)
    ferramentas.ha.estado = lambda entity: (_ for _ in ()).throw(RuntimeError("offline"))
    agent.processar({"de": "5584999999999", "texto": "oi"})
    assert any(x[0][0] == "bot/saida" for x in mqtt.mensagens)


def test_entendido_resume_chamada(tmp_path):
    model = FakeModel([("Pronto.", [{"function": {"name": "controlar_dispositivo", "arguments": {"nome": "ventilador", "acao": "ligar"}}}])])
    agent, _, _, audit, _, _ = setup(tmp_path, model)
    agent.processar({"de": "5584999999999", "texto": "liga o ventilador"})
    assert audit.items[-1]["entendido"] == "controlar_dispositivo(nome=ventilador, acao=ligar)"
    assert "duracao_ms" in audit.items[-1]


def test_criar_alerta_com_acao_monta_dispositivo_e_comando(tmp_path):
    _, _, ferramentas, _, _, _ = setup(tmp_path, FakeModel([]))
    resultado = ferramentas.executar("criar_alerta", {"sensor": "temperatura", "condicao": "acima", "valor": 28, "acao": "ligar_ventilador"}, "5584999999999")
    assert resultado["permitido"]
    assert json.loads(resultado["resultado"])["acao"] == {"dispositivo": "ventilador", "acao": "ligar"}


def test_bomba_sem_minutos_pede_confirmacao_com_padrao(tmp_path):
    model = FakeModel([("", [{"function": {"name": "controlar_dispositivo", "arguments": {"nome": "bomba", "acao": "ligar"}}}])])
    agent, mqtt, _, _, _, _ = setup(tmp_path, model)
    agent.processar({"de": "5584999999999", "texto": "rega as plantas"})
    resposta = [x[0][1]["texto"] for x in mqtt.mensagens if x[0][0] == "bot/saida"][-1]
    assert resposta == "Confirma ligar a bomba por 5 min? Responda SIM"
    assert not any(x[0][0] == "estufa/dispositivo/bomba/set" for x in mqtt.mensagens)


def test_parser_tool_call_malformado_nao_lanca():
    response = SimpleNamespace(status_code=200)
    response.raise_for_status = lambda: None
    response.json = lambda: {"message": {"content": '<tool_call>{json quebrado</tool_call>'}}
    client = SimpleNamespace(post=lambda *a, **k: response)
    texto, chamadas = ClienteModelo("http://x", "m", client=client).chat([], [])
    assert texto == ""
    assert chamadas[0]["function"]["name"] == "__chamada_malformada__"


def test_hermes_cru_gera_chatml_e_parseia_chamada():
    requisicoes = []
    response = SimpleNamespace()
    response.raise_for_status = lambda: None
    response.json = lambda: {"response": 'Vou consultar.<tool_call>{"name":"ler_sensor","arguments":{"nome":"temperatura"}}</tool_call>'}
    client = SimpleNamespace(post=lambda url, **kwargs: (requisicoes.append((url, kwargs["json"])) or response))
    mensagens = [
        {"role": "system", "content": "Instruções do agente"},
        {"role": "user", "content": "Qual a temperatura?"},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "ler_sensor", "arguments": {"nome": "temperatura"}}}]},
        {"role": "tool", "tool_name": "ler_sensor", "content": '{"valor":23}'},
    ]
    esquema = [{"type": "function", "function": {"name": "ler_sensor", "parameters": {"type": "object"}}}]
    texto, chamadas = ClienteModelo("http://x", "m", client=client, modo="hermes_cru").chat(mensagens, esquema)
    url, corpo = requisicoes[0]
    assert url == "http://x/api/generate"
    assert corpo["raw"] is True
    assert corpo["stream"] is False
    assert corpo["options"] == {"stop": ["<|im_end|>"], "temperature": 0.2}
    assert "<tools>" in corpo["prompt"] and json.dumps(esquema, ensure_ascii=False) in corpo["prompt"]
    assert "<|im_start|>user\nQual a temperatura?<|im_end|>" in corpo["prompt"]
    assert "<|im_start|>assistant\n<tool_call>" in corpo["prompt"]
    assert '<tool_response>{"name": "ler_sensor", "content": {"valor": 23}}</tool_response>' in corpo["prompt"]
    assert corpo["prompt"].endswith("<|im_start|>assistant\n")
    assert texto == "Vou consultar."
    assert chamadas[0]["function"]["name"] == "ler_sensor"


def test_think_so_e_enviado_quando_configurado():
    corpos = []
    response = SimpleNamespace()
    response.raise_for_status = lambda: None
    response.json = lambda: {"message": {"content": "ok"}}
    client = SimpleNamespace(post=lambda url, **kwargs: (corpos.append(kwargs["json"]) or response))
    ClienteModelo("http://x", "m", client=client).chat([], [])
    ClienteModelo("http://x", "m", client=client, think=False).chat([], [])
    assert "think" not in corpos[0]
    assert corpos[1]["think"] is False


def test_parser_aceita_json_sem_tags():
    response = SimpleNamespace(status_code=200)
    response.raise_for_status = lambda: None
    response.json = lambda: {"message": {"content": 'Vou ver. {"name": "ler_sensor", "arguments": {"nome": "umidade"}}'}}
    client = SimpleNamespace(post=lambda *a, **k: response)
    texto, chamadas = ClienteModelo("http://x", "m", client=client).chat([], [])
    assert texto == "Vou ver."
    assert chamadas == [{"function": {"name": "ler_sensor", "arguments": {"nome": "umidade"}}}]


def test_argumento_inventado_e_descartado(tmp_path):
    _, mqtt, ferramentas, _, _, _ = setup(tmp_path, FakeModel([]))
    resultado = ferramentas.executar("ler_sensor", {"nome": "umidade", "sensor": "umidade"}, "5584999999999")
    assert resultado["permitido"]


def test_alucinacao_corrigida_com_nova_tentativa(tmp_path):
    chamada = {"function": {"name": "controlar_dispositivo", "arguments": {"nome": "bomba", "acao": "ligar", "minutos": 3}}}
    agent, mqtt, _, audit, _, pendencias = setup(tmp_path, FakeModel([("Bomba ligada por 3 minutos.", []), ("", [chamada])]))
    agent.processar({"de": "5584999999999", "texto": "liga a bomba por 3 minutos"})
    resposta = [x[0][1]["texto"] for x in mqtt.mensagens if x[0][0] == "bot/saida"][-1]
    assert resposta == "Confirma ligar a bomba por 3 min? Responda SIM"
    assert pendencias["5584999999999"]["minutos"] == 3
    assert audit.items[-1]["alucinacao_corrigida"] == "Bomba ligada por 3 minutos."


def test_alucinacao_persistente_vira_nada_feito(tmp_path):
    agent, mqtt, _, _, _, _ = setup(tmp_path, FakeModel([("Liguei o ventilador.", []), ("Pronto, liguei.", [])]))
    agent.processar({"de": "5584999999999", "texto": "liga o ventilador"})
    resposta = [x[0][1]["texto"] for x in mqtt.mensagens if x[0][0] == "bot/saida"][-1]
    assert resposta == NADA_FEITO
    assert not any(x[0][0].startswith("estufa/dispositivo/") for x in mqtt.mensagens)


def test_recusa_com_negacao_nao_e_alucinacao():
    assert not alegacao_sem_ferramenta("Não liguei a luz porque é noite.", [], False)
    assert alegacao_sem_ferramenta("Ventilador ligado.", [], False)
    assert not alegacao_sem_ferramenta("O ventilador está ligado.", [{"nome": "listar_dispositivos"}], False)
    estados = {"ventilador": "ligado", "luz": "desligado", "bomba": "desligado"}
    assert not alegacao_sem_ferramenta("O ventilador está ligado e a luz desligada.", [], False, estados)
    assert alegacao_sem_ferramenta("Bomba ligada por 3 minutos.", [], False, estados)
    assert alegacao_sem_ferramenta("Liguei o ventilador.", [], False, estados)


def test_historico_guarda_chamadas_de_ferramenta(tmp_path):
    chamada = {"function": {"name": "controlar_dispositivo", "arguments": {"nome": "ventilador", "acao": "ligar"}}}
    agent, _, _, _, _, _ = setup(tmp_path, FakeModel([("", [chamada]), ("Ventilador ligado.", [])]))
    agent.processar({"de": "5584999999999", "texto": "liga o ventilador"})
    papeis = [m["role"] for m in agent.historicos["5584999999999"][0][1]]
    assert papeis == ["user", "assistant", "tool", "assistant"]


class FalsoHTTP:
    def __init__(self, conteudo):
        self.conteudo, self.corpos = conteudo, []

    def post(self, url, json):
        self.corpos.append(json)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"message": {"content": self.conteudo}})


def test_estruturado_varias_acoes_e_conversa():
    tools = [{"type": "function", "function": {"name": "controlar_dispositivo", "description": "x", "parameters": {"type": "object", "properties": {"nome": {"type": "string"}}}}}]
    http = FalsoHTTP('{"acoes": [{"ferramenta": "controlar_dispositivo", "argumentos": {"nome": "ventilador", "acao": "ligar"}}, {"ferramenta": "controlar_dispositivo", "argumentos": {"nome": "luz", "acao": "ligar"}}], "resposta": ""}')
    modelo = ClienteModelo("http://x", "m", client=http, modo="estruturado")
    texto, chamadas = modelo.chat([{"role": "system", "content": "s"}, {"role": "user", "content": "liga o ventilador e a luz"}], tools)
    assert [c["function"]["arguments"]["nome"] for c in chamadas] == ["ventilador", "luz"]
    assert http.corpos[0]["format"]["properties"]["acoes"]["items"]["anyOf"][0]["properties"]["ferramenta"]["enum"] == ["controlar_dispositivo"]
    conversa = ClienteModelo("http://x", "m", client=FalsoHTTP('{"acoes": [], "resposta": "Oi!"}'), modo="estruturado")
    assert conversa.chat([{"role": "user", "content": "oi"}], tools) == ("Oi!", [])
    sem_acoes = ClienteModelo("http://x", "m", client=FalsoHTTP('{"resposta": "Oi!"}'), modo="estruturado")
    assert sem_acoes.chat([{"role": "user", "content": "oi"}], tools) == ("Oi!", [])


def test_bomba_nao_impede_as_outras_acoes(tmp_path):
    model = FakeModel([("", [{"function": {"name": "controlar_dispositivo", "arguments": {"nome": "bomba", "acao": "ligar", "minutos": 3}}}, {"function": {"name": "controlar_dispositivo", "arguments": {"nome": "luz", "acao": "ligar"}}}])])
    agent, mqtt, _, _, _, pendencias = setup(tmp_path, model)
    agent.processar({"de": "5584999999999", "texto": "liga a bomba e a luz"})
    assert (("estufa/dispositivo/luz/set", "ON"), {}) in mqtt.mensagens
    resposta = [x[0][1]["texto"] for x in mqtt.mensagens if x[0][0] == "bot/saida"][-1]
    assert resposta == "Pronto: luz ligada. Confirma ligar a bomba por 3 min? Responda SIM"
    assert pendencias["5584999999999"]["minutos"] == 3


def test_alerta_com_condicao_ja_valendo_executa_agora(tmp_path):
    _, mqtt, ferramentas, _, _, _ = setup(tmp_path, FakeModel([]))
    ferramentas.alertas.criar = lambda args, numero: {"id": "y", **args, "ja_verdadeiro": True}
    resultado = ferramentas.executar("criar_alerta", {"sensor": "temperatura", "condicao": "acima", "valor": 20, "acao": "ligar_ventilador"}, "5584999999999")
    assert (("estufa/dispositivo/ventilador/set", "ON"), {}) in mqtt.mensagens
    assert "condição já vale agora" in resultado["resultado"]


def test_numero_de_sensor_sem_ler_e_inventado():
    assert alegacao_sem_ferramenta("A temperatura atual é de 26 °C.", [], False, {"luz": "ligado"})
    assert alegacao_sem_ferramenta("A umidade está em 45%.", [], False)
    assert not alegacao_sem_ferramenta("A umidade está em 45%.", [{"nome": "ler_sensor"}], False)
    assert not alegacao_sem_ferramenta("Ventilador ligado; bomba desligada.", [], False, {"ventilador": "ligado", "bomba": "desligado"})


def test_excecao_do_usuario_nunca_e_executada(tmp_path):
    assert excluidos("desliga tudo menos o ventilador") == {"ventilador": {"ligar", "desligar"}}
    assert excluidos("desliga o ventilador e a luz mas deixa a bomba ligada") == {"bomba": {"ligar", "desligar"}}
    assert excluidos("deixa a bomba ligada") == {"bomba": {"desligar"}}
    assert excluidos("deixa a luz desligada") == {"luz": {"ligar"}}
    assert set(excluidos("liga tudo exceto as luzes e a bomba")) == {"luz", "bomba"}
    assert excluidos("liga o ventilador") == {}
    assert set(excluidos("deixa tudo como está")) == {"ventilador", "luz", "bomba"}
    assert resumo_de_acoes([("controlar_dispositivo", {"nome": "luz"}, {"permitido": False, "motivo": "o usuário pediu para não mexer"})]) == "Combinado, não mexi em nada."
    # no HA falso tudo está desligado
    acao = lambda nome, a: {"function": {"name": "controlar_dispositivo", "arguments": {"nome": nome, "acao": a}}}
    model = FakeModel([("", [acao("luz", "ligar"), acao("luz", "ligar"), acao("bomba", "desligar"), acao("ventilador", "ligar")])])
    agent, mqtt, _, audit, _, _ = setup(tmp_path, model)
    agent.processar({"de": "5584999999999", "texto": "liga a luz, desliga a bomba, menos o ventilador"})
    topicos = [x[0][0] for x in mqtt.mensagens]
    assert "estufa/dispositivo/ventilador/set" not in topicos and topicos.count("estufa/dispositivo/luz/set") == 1
    assert "Pronto: luz ligada; bomba já estava desligada; ventilador: não mexi, como você pediu." in json.dumps(mqtt.mensagens, ensure_ascii=False)
    assert any(f["motivo"] == "o usuário pediu para não mexer" for f in audit.items[-1]["ferramentas"] if not f["permitido"])


def test_dispositivo_nao_citado_nunca_e_executado(tmp_path):
    from agente.orchestrator import citados
    assert citados("desligue a bomba quando a umidade passar de 50") == {"bomba"}
    assert citados("oi, tá bem quente, correto?") == set()
    assert citados("liga tudo exceto a bomba") == {"ventilador", "luz", "bomba"}
    assert citados("liga os ventiladores e as lâmpadas") == {"ventilador", "luz"}
    # pergunta sem pedir nada: o modelo ligou o ventilador por conta própria
    model = FakeModel([("", [{"function": {"name": "controlar_dispositivo", "arguments": {"nome": "ventilador", "acao": "ligar"}}}]), ("Está agradável por aqui.", [])])
    agent, mqtt, _, audit, _, _ = setup(tmp_path, model)
    agent.processar({"de": "5584999999999", "texto": "Oi, tá bem quente, correto?"})
    assert "estufa/dispositivo/ventilador/set" not in [x[0][0] for x in mqtt.mensagens]
    assert audit.items[-1]["ferramentas"][0]["permitido"] is False


def test_alerta_com_dispositivo_trocado_vira_so_aviso(tmp_path):
    # "desligue a bomba..." virou acao=desligar_ventilador
    chamada = {"function": {"name": "criar_alerta", "arguments": {"sensor": "umidade", "condicao": "acima", "valor": 50, "acao": "desligar_ventilador"}}}
    agent, _, ferramentas, audit, _, _ = setup(tmp_path, FakeModel([("", [chamada]), ("Criei o alerta só como aviso.", [])]))
    ferramentas.alertas.ativos = []
    agent.processar({"de": "5584999999999", "texto": "Desligue a bomba quando a umidade passar acima dos 50"})
    assert "acao" not in ferramentas.alertas.ativos[-1]
    assert "sem ação" in audit.items[-1]["ferramentas"][0]["resultado"]


def test_alerta_pode_desligar_a_bomba(tmp_path):
    chamada = {"function": {"name": "criar_alerta", "arguments": {"sensor": "umidade", "condicao": "acima", "valor": 50, "acao": "desligar_bomba"}}}
    agent, _, ferramentas, _, _, _ = setup(tmp_path, FakeModel([("", [chamada]), ("Combinado.", [])]))
    ferramentas.alertas.ativos = []
    agent.processar({"de": "5584999999999", "texto": "desliga a bomba quando a umidade passar de 50"})
    assert ferramentas.alertas.ativos[-1]["acao"] == {"dispositivo": "bomba", "acao": "desligar"}


def test_alerta_com_verbo_invertido_vira_so_aviso(tmp_path):
    # "liga a bomba" não existe como ação de alerta; o modelo escolheu desligar_bomba
    chamada = {"function": {"name": "criar_alerta", "arguments": {"sensor": "umidade", "condicao": "abaixo", "valor": 50, "acao": "desligar_bomba"}}}
    agent, _, ferramentas, audit, _, _ = setup(tmp_path, FakeModel([("", [chamada]), ("Criei só o aviso.", [])]))
    ferramentas.alertas.ativos = []
    agent.processar({"de": "5584999999999", "texto": "se a umidade cair abaixo de 50 liga a bomba"})
    assert "acao" not in ferramentas.alertas.ativos[-1]
    assert "ligar a bomba sempre pede confirmação" in audit.items[-1]["ferramentas"][0]["resultado"]


def test_pedido_com_condicao_nao_executa_na_hora(tmp_path):
    acao = {"function": {"name": "controlar_dispositivo", "arguments": {"nome": "luz", "acao": "desligar"}}}
    alerta = {"function": {"name": "criar_alerta", "arguments": {"sensor": "temperatura", "condicao": "acima", "valor": 30, "acao": "desligar_luz"}}}
    agent, mqtt, ferramentas, _, _, _ = setup(tmp_path, FakeModel([("", [acao]), ("", [alerta]), ("Combinado.", [])]))
    ferramentas.alertas.ativos = []
    agent.processar({"de": "5584999999999", "texto": "apaga a luz se a temperatura passar de 30"})
    assert "estufa/dispositivo/luz/set" not in [x[0][0] for x in mqtt.mensagens]
    assert ferramentas.alertas.ativos[-1]["acao"] == {"dispositivo": "luz", "acao": "desligar"}


def test_remover_alerta_com_id_inventado_devolve_a_lista_e_todos_remove_tudo(tmp_path):
    _, _, ferramentas, _, _, _ = setup(tmp_path, FakeModel([]))
    removidos = []
    ferramentas.alertas = SimpleNamespace(ativos=[{"id": "a1", "sensor": "umidade"}, {"id": "b2", "sensor": "temperatura"}])
    ferramentas.alertas.remover = lambda i: (removidos.append(i), True)[1] if i in ("a1", "b2") else False
    assert "a1" in ferramentas.executar("remover_alerta", {"id": "umidade_alert"}, "5584999999999")["resultado"]
    assert ferramentas.executar("remover_alerta", {"id": "todos"}, "5584999999999")["resultado"] == "feito agora: 2 alerta(s) removido(s)"


def test_chamada_repetida_para_e_nao_duplica_alerta(tmp_path):
    chamada = {"function": {"name": "criar_alerta", "arguments": {"sensor": "umidade", "condicao": "abaixo", "valor": 50, "acao": "ligar_ventilador"}}}
    agent, mqtt, ferramentas, _, _, _ = setup(tmp_path, FakeModel([("", [chamada]), ("", [chamada]), ("", [chamada])]))
    ferramentas.alertas.ativos = []
    agent.processar({"de": "5584999999999", "texto": "se a umidade cair abaixo de 50 liga a bomba"})
    assert len(ferramentas.alertas.ativos) == 1
    resposta = [x[0][1]["texto"] for x in mqtt.mensagens if x[0][0] == "bot/saida"][-1]
    assert resposta.startswith("Criei o alerta de umidade só como aviso") and "pede confirmação" in resposta


def test_aparelho_da_mensagem_anterior_nao_vale_quando_esta_cita_outro(tmp_path):
    # 19:20 "Ligue o ventilador se..." e 19:22 "Ligue a bomba de irrigação caso..." virou ligar_ventilador
    alerta = lambda valor, acao: {"function": {"name": "criar_alerta", "arguments": {"sensor": "umidade", "condicao": "abaixo", "valor": valor, "acao": acao}}}
    agent, _, ferramentas, _, _, _ = setup(tmp_path, FakeModel([("", [alerta(30, "ligar_ventilador")]), ("", [alerta(40, "ligar_ventilador")])]))
    ferramentas.alertas.ativos = []
    agent.processar({"de": "5584999999999", "texto": "Ligue o ventilador se a umidade cair abaixo de 30"})
    agent.processar({"de": "5584999999999", "texto": "Ligue a bomba de irrigação caso a umidade esteja abaixo de 40"})
    assert ferramentas.alertas.ativos[-1]["valor"] == 40 and "acao" not in ferramentas.alertas.ativos[-1]


def test_resposta_do_alerta_sai_do_que_foi_feito(tmp_path):
    from agente.orchestrator import frase_alerta
    assert frase_alerta({"sensor": "temperatura", "condicao": "acima", "valor": 30, "acao": "ligar_ventilador"}, {"resultado": "{}"}) == "Combinado: quando a temperatura passar de 30°C, ligo o ventilador e te aviso."
    assert frase_alerta({"sensor": "umidade", "condicao": "abaixo", "valor": 40}, {"resultado": "{}"}) == "Combinado: te aviso quando a umidade cair abaixo de 40%."
    assert frase_alerta({"sensor": "umidade", "condicao": "acima", "valor": 60, "acao": "desligar_bomba"}, {"resultado": "condição já vale agora; feito agora: bomba desligada"}).endswith("deixei a bomba desligada.")


class FakeTranscritor:
    def __init__(self, texto):
        self.texto = texto

    def transcrever(self, audio):
        if isinstance(self.texto, Exception):
            raise self.texto
        return self.texto


AUDIO = {"mimetype": "audio/ogg; codecs=opus", "base64": "AAAA"}


def test_audio_transcrito_segue_como_texto():
    model = FakeModel([("Está 23,4 °C.", [])])
    agent, mqtt, _, audit, _, _ = setup(None, model)
    agent.transcritor = FakeTranscritor("qual a temperatura agora")
    agent.processar({"de": "5584999999999", "texto": "", "audio": AUDIO})
    resposta = mqtt.mensagens[-1][0][1]["texto"]
    assert resposta.startswith("🎤 Entendi: “qual a temperatura agora”")
    assert audit.items[-1]["mensagem"] == "qual a temperatura agora" and audit.items[-1]["audio"]


def test_audio_nao_confirma_bomba():
    agent, mqtt, _, _, _, pend = setup(None, FakeModel([]))
    agent.transcritor = FakeTranscritor("sim")
    numero = "5584999999999"
    pend[numero] = {"nome": "bomba", "acao": "ligar", "minutos": 5, "expira": time.time() + 50}
    agent.processar({"de": numero, "texto": "", "audio": AUDIO})
    assert numero in pend
    assert all(m[0][0] != "estufa/dispositivo/bomba/set" for m in mqtt.mensagens)
    assert "digite SIM" in mqtt.mensagens[-1][0][1]["texto"]


def test_audio_sem_transcricao_pede_texto():
    agent, mqtt, _, _, _, _ = setup(None, FakeModel([]))
    agent.transcritor = FakeTranscritor(RuntimeError("falhou"))
    agent.processar({"de": "5584999999999", "texto": "", "audio": AUDIO})
    assert mqtt.mensagens[-1][0][1]["texto"] == "Não consegui entender o áudio, mande em texto."
    agent.transcritor = None
    agent.processar({"de": "5584999999999", "texto": "", "audio": AUDIO})
    assert mqtt.mensagens[-1][0][1]["texto"] == "Ainda não entendo áudio, mande em texto."
