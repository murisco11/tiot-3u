import base64
import io
from datetime import datetime, time
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from .ha import SENSORES


class Graficos:
    def __init__(self, ha, mqtt, modelo=None, timezone=None):
        self.ha, self.mqtt, self.modelo, self.timezone = ha, mqtt, modelo, timezone

    def png(self, sensor, horas=None, hoje=False):
        historico = self.ha.historico(sensor, horas or 24)
        registros = historico[0] if historico and isinstance(historico[0], list) else historico
        xs, ys = [], []
        for item in registros:
            try:
                xs.append(datetime.fromisoformat(item["last_changed"].replace("Z", "+00:00")).astimezone(self.timezone))
                ys.append(float(item["state"]))
            except (ValueError, TypeError, KeyError):
                pass
        if not ys:
            raise RuntimeError("Sem dados reais para o gráfico")
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.plot(xs, ys)
        ax.set_title(f"{sensor.capitalize()} da estufa")
        ax.set_ylabel(SENSORES[sensor][1])
        ax.set_xlabel("Horário local")
        if sensor == "temperatura":
            ax.axhline(30, linestyle="--", color="red")
        fig.autofmt_xdate()
        output = io.BytesIO()
        fig.tight_layout()
        fig.savefig(output, format="png")
        plt.close(fig)
        return base64.b64encode(output.getvalue()).decode()

    def enviar(self, sensor, horas, numero):
        imagem = {"mimetype": "image/png", "base64": self.png(sensor, horas), "nome": "grafico.png"}
        self.mqtt.publicar("bot/saida", {"texto": f"Histórico de {sensor} nas últimas {horas} h.", "imagem": imagem, "origem": "agente", "para": numero})
        return "gráfico enviado"

    def resumo(self, numero=None):
        dados = {s: self.ha.sensor(s) for s in SENSORES}
        frase = "Resumo da estufa: " + ", ".join(f"{s} {d['valor']} {d['unidade']}" for s, d in dados.items()) + "."
        modo = self.ha.estado("select.estufa_modo")["state"]
        frase += f" Modo {modo}."
        imagem = {"mimetype": "image/png", "base64": self.png("temperatura", 24), "nome": "resumo.png"}
        self.mqtt.publicar("bot/saida", {"texto": frase, "imagem": imagem, "origem": "agente", "para": numero})
        return frase
