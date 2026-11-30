from agente.agente.alerts import Alertas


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
