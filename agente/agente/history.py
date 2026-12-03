from datetime import datetime
import numpy as np


def estatisticas(resposta, sensor, tz=None):
    registros = resposta[0] if resposta and isinstance(resposta[0], list) else resposta
    pontos = []
    for item in registros:
        valor = item.get("state")
        try:
            pontos.append((datetime.fromisoformat(item["last_changed"].replace("Z", "+00:00")), float(valor)))
        except (ValueError, TypeError, KeyError):
            continue
    if not pontos:
        raise RuntimeError("Sem amostras válidas no histórico")
    valores = [p[1] for p in pontos]
    unidade = {"temperatura": "°C", "umidade": "%", "luminosidade": "lx"}[sensor]
    x = [(p[0] - pontos[0][0]).total_seconds() / 3600 for p in pontos]
    slope = float(np.polyfit(x, valores, 1)[0]) if len(pontos) > 1 and max(x) > 0 else 0
    limite = {"temperatura": .3, "umidade": 1, "luminosidade": 500}[sensor]
    tendencia = "estável" if abs(slope) < limite else "subindo" if slope > 0 else "descendo"
    menor, maior = min(pontos, key=lambda p: p[1]), max(pontos, key=lambda p: p[1])
    # horário local e curto: com ISO em UTC o modelo repetia a hora com 3 h a mais
    hora = lambda momento: momento.astimezone(tz).strftime("%d/%m %H:%M")
    return {"amostras": len(pontos), "media": f"{sum(valores) / len(valores):.1f} {unidade}", "minimo": {"valor": menor[1], "horario": hora(menor[0])}, "maximo": {"valor": maior[1], "horario": hora(maior[0])}, "tendencia": tendencia}
