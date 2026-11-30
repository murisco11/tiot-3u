import threading


class Agenda:
    def __init__(self):
        self.timers = []

    def agendar(self, segundos, funcao):
        timer = threading.Timer(segundos, funcao)
        timer.daemon = True
        timer.start()
        self.timers.append(timer)
        return timer
