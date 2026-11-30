from agente.alerts import Alertas


class BrokerFalso:
    def __init__(self):
        self.events = []

    def publicar(self, *args, **kwargs):
        self.events.append((args, kwargs))


def test_alerta_dispara_uma_vez_na_borda_e_executa_acao(tmp_path):
    broker, acao = BrokerFalso(), []
    alertas = Alertas(broker, str(tmp_path), callback_acao=acao.append)
    alerta = alertas.criar({"sensor": "temperatura", "condicao": "acima", "valor": 30, "acao": {"dispositivo": "ventilador", "acao": "ligar"}}, "5584999999999")
    alertas.avaliar("temperatura", 29)
    alertas.avaliar("temperatura", 31)
    alertas.avaliar("temperatura", 32)
    notificacoes = [event for event in broker.events if event[0][0] == "bot/saida"]
    assert len(notificacoes) == 1
    assert acao == [alerta["acao"]]
    assert alertas.ativos == []


def test_alerta_verdadeiro_na_criacao_espera_novo_cruzamento(tmp_path):
    broker = BrokerFalso()
    alertas = Alertas(broker, str(tmp_path))
    alertas.avaliar("umidade", 35)
    registro = alertas.criar({"sensor": "umidade", "condicao": "abaixo", "valor": 40}, "5584999999999")
    assert registro["ja_verdadeiro"]
    alertas.avaliar("umidade", 34)
    assert not [e for e in broker.events if e[0][0] == "bot/saida"]
    alertas.avaliar("umidade", 41)
    alertas.avaliar("umidade", 39)
    assert len([e for e in broker.events if e[0][0] == "bot/saida"]) == 1
