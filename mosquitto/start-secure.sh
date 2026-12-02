#!/bin/sh
set -eu
umask 077
runtime=$(mktemp -d /tmp/mqtt-secure.XXXXXX)
cp /mosquitto/config/passwd "$runtime/passwd"
cp /mosquitto/config/acl.conf "$runtime/acl.conf"
sed "s|/mosquitto/config/|$runtime/|g" /mosquitto/config/mosquitto.conf > "$runtime/mosquitto.conf"
printf '\nuser mosquitto\n' >> "$runtime/mosquitto.conf"
chown -R mosquitto:mosquitto "$runtime"
chmod 700 "$runtime"
chmod 600 "$runtime/passwd" "$runtime/acl.conf" "$runtime/mosquitto.conf"
exec mosquitto -c "$runtime/mosquitto.conf"
