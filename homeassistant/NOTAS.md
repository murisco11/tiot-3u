# Estufa Home Assistant

## Primeiro uso

O serviço `ha-setup` do compose (`homeassistant/setup/configurar.py`) faz os passos 2 a 5 sozinho na primeira subida. O passo a passo abaixo vale para quem preferir configurar à mão.

1. Inicie o stack do projeto e abra o Home Assistant em `http://localhost:8123`.
2. Conclua o onboarding e crie a conta administradora.
3. Em **Configurações > Dispositivos e serviços**, adicione a integração **MQTT**. Use host `mosquitto`, porta `1883`, usuário `ha` e a senha `MQTT_PASS_HA` definida no `.env` da raiz.
4. **Reinicie o Home Assistant uma vez** (Configurações > Sistema > Reiniciar, ou `docker compose restart homeassistant`). Sem isso, a automação dos comandos com `/` fica sem assinatura em `bot/entrada`: ela falha ao iniciar quando o MQTT ainda não existe e a recarga das automações não refaz a assinatura (visto no teste de 2026-11-30).
5. No perfil do usuário, crie um token de acesso de longa duração e configure-o como `HA_TOKEN` no `.env` da raiz para o agente.
6. O painel YAML **Estufa** aparece na barra lateral. O dashboard está em `config/dashboards/estufa.yaml` e a planta baixa em `config/www/estufa.svg`.

## Decisões e uso

- Os entity_ids solicitados são fixados com `default_entity_id`, documentado pela integração MQTT atual. Todas as entidades usam o identificador do dispositivo `estufa`.
- O banco do Recorder vai para `/data/home-assistant_v2.db`, conforme o volume de dados do Compose, com retenção de dez dias.
- O contador `counter.regas_ferias` é persistente do HA e a automação o zera diariamente. A rega ocorre após um minuto abaixo de 40%, por três minutos, até quatro vezes ao dia.
- As mensagens de saída das automações usam JSON serializado por `tojson`, `origem: ha` e respondem ao número indicado em `de` quando há comando recebido.
- Para exportar a configuração do trabalho, entregue/versione esta pasta `homeassistant/`, preservando `config/configuration.yaml`, `config/automations.yaml`, `config/scripts.yaml`, `config/scenes.yaml`, `config/dashboards/estufa.yaml` e `config/www/estufa.svg`. O HA cria dados próprios em execução; esses dados não fazem parte deste entregável.

## Automações

- Alerta de temperatura acima de 30 °C, no máximo uma vez a cada 15 minutos.
- Alerta de umidade abaixo de 30%, no máximo uma vez a cada 15 minutos.
- Aviso após 30 segundos sem sensor de temperatura e aviso de retorno.
- Desligamento de segurança da bomba após dez minutos.
- Apagar a luz ao entrar no modo noite, e bloquear novo acionamento com aviso.
- Rega controlada no modo férias e reinício diário do limite.
- Aviso quando o agente permanece offline por um minuto.
- Comandos `/status`, `/ligar`, `/desligar`, `/modo` e ajuda pelo tópico `bot/entrada`, independentemente do agente.

## Desvios do contrato e limitações

- Nenhum desvio intencional nos tópicos ou entity_ids.
- O modo de falha do sensor depende do comportamento do simulador para publicar `offline` e então `online` em `estufa/sensor/disponibilidade`.
- A repetição dos alertas de limiar depende de novo cruzamento do limite; o bloqueio de quinze minutos evita disparos próximos quando houver novo cruzamento.

## Validação e itens sem testar

- `check_config` da imagem `home-assistant:stable` rodou numa cópia da pasta, sem erros (2026-11-30).
- Um HA temporário subiu com essa configuração: os YAML carregaram; os únicos avisos foram as entidades MQTT inexistentes e a assinatura de `bot/entrada`, esperados sem broker configurado.
- Ajustes de revisão: texto do alerta de umidade (não sugere mais `/ligar bomba`, que é recusado), `/status` com "ligado/desligado", `para` sempre como texto no JSON e `lovelace` sem `mode: yaml` no topo (o painel inicial do HA continua no modo padrão).
- Teste integrado (2026-11-30, broker + HA + simulador no compose, HA com cópia da config): as 13 entidades do contrato existem com os entity_ids exatos; `/status`, `/ligar bomba` (recusado) e `/LIGAR   Ventilador` responderam em `bot/saida` com JSON válido e `para` como texto; onda de calor gerou o alerta de 30 °C e o ventilador baixou a temperatura; modo noite apagou a luz e avisou; falha de sensor gerou o aviso de 30 s e o de retorno.
- Não testados ainda: limite de 10 min da bomba, rega do modo férias, aviso de agente fora do ar, o visual do dashboard no navegador e a entrega real no WhatsApp.

## Pedidos para fora da pasta

- Nenhum pedido obrigatório. Para executar o passo a passo, o `.env` da raiz precisa conter as variáveis de broker definidas no contrato, sem adicionar segredos a esta pasta.

## Dashboard

- **Agora:** visão para acompanhar a estufa ao vivo. A seção Avisos só aparece quando há calor, baixa umidade, sensor sem sinal, agente offline ou falha do modelo. Clima reúne os medidores e luminosidade; Controles permite alternar dispositivos e escolher modo; Planta da estufa sobrepõe estados e leituras ao desenho; Sistema resume agente, bot, modelo e alertas.
- **Histórico:** compara temperatura nas últimas 6 horas, umidade nas últimas 6 horas e as duas variáveis nas últimas 24 horas. A seção de estatísticas mostra mínimo, média e máximo diários dos últimos 7 dias; Atividade registra mudanças nos dispositivos e modo nas últimas 24 horas.
- **Agente IA:** apresenta atributos da última auditoria com telefone mascarado, ferramentas autorizadas ou bloqueadas e resposta; lista alertas ativos; explica as seis camadas de segurança e mostra a tabela de comandos sem IA.
- **Simulação:** permite escolher o cenário e explica o resultado esperado de normal, onda de calor, seca e falha do sensor. O gráfico de uma hora acompanha temperatura e umidade durante a demonstração.
- **Roteiro de vídeo:** comece em Agora para mostrar os avisos e controles, abra Planta da estufa para relacionar ícones e componentes, use Simulação para acompanhar a onda de calor e o efeito do ventilador, e finalize em Histórico e Agente IA para apresentar evidências e segurança.
- A planta SVG usa proporção 16:9, cores suaves e elementos de alto contraste; estados dos dispositivos e leituras são apresentados pelo card picture-elements.

