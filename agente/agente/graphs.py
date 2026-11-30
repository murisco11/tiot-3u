import json
import io
import base64
from datetime import datetime, time
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from .ha import SENSORES


class Graficos:
    def __init__(self, ha, mqtt, modelo=None, timezone=None):
        self.ha, self.mqtt, self.modelo, self.timezone = ha, mqtt, modelo, timezone

    def _pontos(self, sensor, horas=24):
        historico = self.ha.historico(sensor, horas)
        registros = historico[0] if historico and isinstance(historico[0], list) else historico
        pontos = []
        for item in registros:
            try:
                pontos.append((datetime.fromisoformat(item["last_changed"].replace("Z", "+00:00")).astimezone(self.timezone), float(item["state"])))
            except (ValueError, TypeError, KeyError):
                continue
        return pontos

    def _figura(self, pontos, sensor, titulo):
        if not pontos:
            raise RuntimeError("Sem dados reais para o gráfico")
        fig, ax = plt.subplots(figsize=(8, 4.5), dpi=120)
        ax.plot([p[0] for p in pontos], [p[1] for p in pontos])
        ax.set_title(titulo)
        ax.set_ylabel(SENSORES[sensor][1])
        ax.set_xlabel("Horário local")
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=self.timezone))
        if sensor == "temperatura":
            ax.axhline(30, linestyle="--", color="red")
        fig.autofmt_xdate()
        output = io.BytesIO()
        fig.tight_layout()
        fig.savefig(output, format="png")
        plt.close(fig)
        return base64.b64encode(output.getvalue()).decode()

    def png(self, sensor, horas=None, hoje=False):
        return self._figura(self._pontos(sensor, horas or 24), sensor, f"{sensor.capitalize()} da estufa")

    def enviar(self, sensor, horas, numero):
        imagem = {"mimetype": "image/png", "base64": self.png(sensor, horas), "nome": "grafico.png"}
        self.mqtt.publicar("bot/saida", {"texto": f"Histórico de {sensor} nas últimas {horas} h.", "imagem": imagem, "origem": "agente", "para": numero})
        return "gráfico enviado"

    def _dados_dia(self):
        inicio = datetime.combine(datetime.now(self.timezone).date(), time.min, self.timezone)
        dados = {s: self._pontos(s, 48) for s in ("temperatura", "umidade")}
        dados = {s: [(t, v) for t, v in pts if t >= inicio] for s, pts in dados.items()}
        estat = {}
        for sensor, pontos in dados.items():
            if not pontos:
                estat[sensor] = None
                continue
            minimo, maximo = min(pontos, key=lambda x: x[1]), max(pontos, key=lambda x: x[1])
            estat[sensor] = {"min": minimo, "max": maximo, "media": sum(v for _, v in pontos) / len(pontos)}
        acima = 0
        temperaturas = dados["temperatura"]
        for i, (ts, valor) in enumerate(temperaturas):
            fim = temperaturas[i + 1][0] if i + 1 < len(temperaturas) else datetime.now(self.timezone)
            if valor > 30:
                acima += max(0, int((fim - ts).total_seconds() / 60))
        try:
            modo = self.ha.estado("select.estufa_modo")["state"]
        except Exception:
            modo = "desconhecido"
        return dados, estat, acima, modo

    def resumo(self, numero=None):
        dados, estat, acima, modo = self._dados_dia()
        def linha(sensor):
            item = estat[sensor]
            unidade = "°C" if sensor == "temperatura" else "%"
            if not item:
                return f"{sensor}: sem leituras"
            return f"{sensor}: mínima {item['min'][1]:.1f} {unidade} às {item['min'][0].strftime('%H:%M')}, média {item['media']:.1f} {unidade}, máxima {item['max'][1]:.1f} {unidade} às {item['max'][0].strftime('%H:%M')}"
        numeros = f"{linha('temperatura')}; {linha('umidade')}; acima de 30 °C: {acima} min; modo: {modo}."
        frase = numeros
        if self.modelo:
            try:
                texto, _ = self.modelo.chat([{"role": "system", "content": "Escreva 3 a 4 frases curtas em português usando somente os números fornecidos. Não invente valores."}, {"role": "user", "content": numeros}], [])
                if texto.strip():
                    frase = texto.strip()
            except Exception:
                pass
        fig, axes = plt.subplots(2, 1, figsize=(8, 4.5), dpi=120, sharex=True)
        for ax, sensor, titulo in zip(axes, ("temperatura", "umidade"), ("Temperatura do dia", "Umidade do dia")):
            pts = dados[sensor]
            ax.set_title(titulo)
            ax.set_ylabel("°C" if sensor == "temperatura" else "%")
            if pts:
                ax.plot([t for t, _ in pts], [v for _, v in pts])
            if sensor == "temperatura":
                ax.axhline(30, linestyle="--", color="red")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=self.timezone))
        axes[-1].set_xlabel("Horário local")
        fig.tight_layout()
        output = io.BytesIO()
        fig.savefig(output, format="png")
        plt.close(fig)
        imagem = {"mimetype": "image/png", "base64": base64.b64encode(output.getvalue()).decode(), "nome": "resumo.png"}
        self.mqtt.publicar("bot/saida", {"texto": frase, "imagem": imagem, "origem": "agente", "para": numero})
        return frase
