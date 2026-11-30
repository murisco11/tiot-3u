# Agente da estufa

## Como rodar

No compose, construa e inicie o serviço `agente` a partir da raiz do repositório com `docker compose up --build agente`. O serviço usa as variáveis definidas no `.env` e o volume `./agente/dados:/app/dados`.

Fora do compose, use Python 3.12, instale `pip install -r agente/requirements.txt`, defina `MQTT_HOST=localhost`, `HA_URL=http://localhost:8123`, `OLLAMA_URL=http://localhost:11434`, `NUMEROS_AUTORIZADOS` e as credenciais/token correspondentes, então rode `python -m agente` no diretório `agente`. Para conversa interativa use `python -m agente.console`. Para avaliação use `python -m agente.avaliar agente/avaliacao/mensagens.jsonl --modelo hermes3:3b`.

## Decisões e desvios

Os tópicos de comandos são montados exclusivamente a partir dos mapas fixos de dispositivo e modo. O cliente de modelo usa a API HTTP do Ollama diretamente, sem framework de agentes. A biblioteca Matplotlib usa backend Agg.

Ainda não implementei o resumo agendado diário às `RESUMO_HORA`, a composição de 3 a 4 frases pelo modelo, nem a leitura do sensor ao criar alerta para avisar quando a condição já está verdadeira. O método de resumo sob demanda envia valores atuais reais e gráfico de 24 horas. A avaliação compara chamadas do modelo, mas não substitui HA por servidor falso nesta CLI; os testes unitários usam doubles sem rede.

## Testes

Os testes foram escritos para pytest e não devem usar rede. A tentativa de execução `python -m pytest agente/tests -q` falhou antes de coletar os testes porque o Python local 3.14 não tem `pytest` instalado (`No module named pytest`). O contrato e configuração foram lidos pelo caminho real do repositório após o shell abrir em `C:\` e falhar com caminhos relativos.

## Pedidos para fora da pasta

Nenhum.
