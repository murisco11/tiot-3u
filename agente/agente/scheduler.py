import threading
from datetime import datetime, timedelta


class Agenda:
    def __init__(self):
        self.timers = []

    def agendar(self, segundos, funcao):
        timer = threading.Timer(segundos, funcao)
        timer.daemon = True
        timer.start()
        self.timers.append(timer)
        return timer

    def agendar_diario(self, horario, timezone, funcao):
        def planejar():
            agora = datetime.now(timezone)
            hora, minuto = map(int, horario.split(":"))
            alvo = agora.replace(hour=hora, minute=minuto, second=0, microsecond=0)
            if alvo <= agora:
                alvo += timedelta(days=1)
            def executar():
                try:
                    funcao()
                finally:
                    planejar()
            self.agendar((alvo - agora).total_seconds(), executar)
        planejar()
