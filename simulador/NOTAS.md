# Simulador da estufa

## Como executar

No Docker Compose, configure no `.env` da raiz as variáveis exigidas pelo compose e execute `docker compose up --build simulador`. O serviço recebe `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASS`, `SIM_INTERVALO_S` e `SIM_ACELERACAO` do compose.

Fora do compose, com Python 3.12: `python -m venv .venv`, ative o ambiente, instale `pip install -r requirements.txt` e execute `python -m simulador`. Defina `MQTT_HOST=localhost`, `MQTT_PORT=1883`, `MQTT_USER=simulador`, `MQTT_PASS` com a credencial local, `TZ=America/Sao_Paulo` e, se necessário, `SIM_INTERVALO_S` e `SIM_ACELERACAO`.

Para testar, execute `pytest` na pasta `simulador/`.

## Decisões

O modelo ajusta temperatura e umidade exponencialmente com constante de tempo de 90 segundos dividida pela aceleração. O incremento instantâneo é pequeno e reproduzível em testes por injeção de gerador aleatório. A base diária usa curvas cossenoidais entre os horários de mínimo e máximo especificados. Luminosidade chega a 25.000 lx ao meio-dia e segue meia senoide durante o dia; a luz soma 8.000 lx.

A camada MQTT usa paho-mqtt 2.x com callbacks API v2, define o LWT retained offline, reconecta com atraso crescente e reaplica assinaturas e estados atuais em cada conexão. Estados de cenário, modo, dispositivos, disponibilidade e sensores são retained conforme contrato. A dependência `tzdata` permite resolver o fuso IANA também no Windows.

## Desvios do contrato com motivo

Nenhum desvio intencional identificado.

## Pedidos para fora da pasta

Nenhum.

## O que ficou sem testar

O worker não conseguiu rodar o `pytest` (a sandbox bloqueou o PyPI). O coordenador rodou depois: 11 de 11 passando (Python 3.14, 2026-11-30).

## Ajustes do coordenador (2026-11-30)

- O cenário é aplicado antes dos dispositivos. Antes, na onda de calor, o alvo era fixado depois dos dispositivos e o ventilador não fazia efeito, o que estragaria a demonstração.
- Onda de calor: alvo `max(base + 7, 33)` °C (era `max(base + 10, 34)`). Ventilador: -6 °C (era -4). Resultado: a onda passa de 30 °C em 2 a 3 minutos a qualquer hora, e o ventilador traz a temperatura para cerca de 28 °C em menos de 3 minutos.
- Dois testes novos: onda de calor de madrugada passa de 30 °C em 5 minutos; ventilador na onda de calor das 15h traz para menos de 30 °C em 3 minutos.
