#!/bin/sh
set -e
umask 077

SENHAS=/mosquitto/data/passwd
ACL=/mosquitto/data/acl

rm -f "$SENHAS"
touch "$SENHAS"

for par in "ha:$MQTT_PASS_HA" "simulador:$MQTT_PASS_SIMULADOR" "bot:$MQTT_PASS_BOT" "agente:$MQTT_PASS_AGENTE"; do
  usuario="${par%%:*}"
  senha="${par#*:}"
  # sem senha no .env, usa a gerada pelo serviço segredos
  [ -n "$senha" ] || senha="$(cat "/segredos/mqtt_$usuario" 2>/dev/null || true)"
  if [ -z "$senha" ]; then
    echo "senha vazia para o usuario $usuario" >&2
    exit 1
  fi
  mosquitto_passwd -b "$SENHAS" "$usuario" "$senha"
done

cp /mosquitto/config/acl "$ACL"
chown -R mosquitto:mosquitto /mosquitto/data
chmod 0700 "$SENHAS" "$ACL"

exec mosquitto -c /mosquitto/config/mosquitto.conf
