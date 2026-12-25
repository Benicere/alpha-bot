#!/bin/bash
# Agrega 2 GB de swap al VPS. CORRER COMO ROOT desde la consola web de DigitalOcean.
#
# Por que hace falta:
# El VPS tiene 961 MB de RAM y cero swap. Cuando la memoria se llena, el kernel
# no tiene donde descargar paginas y mata el proceso que mas consume — que es
# el bot. Con el carry pasaron 30 kills en 54 dias.
#
# Estado al 06/09/2026: el bot lleva 3 dias de uptime y 29 dias sin un solo
# OOM kill (la mitigacion de agosto —sacar pandas, achicar la whitelist— bajo
# el consumo de 397 a 364 MB). O sea: esto YA NO es urgente. Es red de
# seguridad, porque quedan ~70 MB libres y cualquier pico se los come.
#
# Por que no lo puede correr Claude ni el bot:
# `deploy` solo tiene sudo para systemctl del bot (se restringio a proposito
# en la auditoria de seguridad del 29/05/2026). Esto necesita root de verdad.
#
# COMO CORRERLO:
#   1. digitalocean.com -> Droplets -> alpha-bot -> Console (arriba a la derecha)
#   2. Entrar como root
#   3. Pegar de una:
#        curl -s -o /tmp/swap.sh https://... # (no hace falta: pega el bloque de abajo)
#      o simplemente copiar y pegar las lineas de este archivo desde "set -e".
#
# Es idempotente: si el swap ya existe, avisa y no hace nada.

set -e

echo "=== Estado ANTES ==="
free -m
echo

if swapon --show | grep -q '/swapfile'; then
    echo "Ya hay swap activo en /swapfile. No hago nada."
    swapon --show
    exit 0
fi

if [ -f /swapfile ]; then
    echo "Existe /swapfile pero no esta activo. Lo activo."
else
    echo "--- Creando /swapfile de 2 GB ---"
    # fallocate es instantaneo; si el filesystem no lo soporta, dd es el plan B.
    fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048
    # 600 = solo root puede leerlo. El swap puede contener datos de memoria del
    # bot (claves de API incluidas): dejarlo legible seria un agujero.
    chmod 600 /swapfile
    mkswap /swapfile
fi

swapon /swapfile

# Que sobreviva a un reinicio del VPS. El grep evita duplicar la linea si el
# script se corre dos veces.
if ! grep -q '^/swapfile' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
    echo "Agregado a /etc/fstab (sobrevive reinicios)."
fi

# swappiness 10: usar swap solo cuando de verdad hace falta, no de rutina.
# El default (60) haria que el kernel mande a disco paginas que todavia sirven,
# y el disco es ~1000x mas lento que la RAM. Con 10 el swap queda de red de
# emergencia, que es para lo que lo queremos.
sysctl vm.swappiness=10
if ! grep -q '^vm.swappiness' /etc/sysctl.conf; then
    echo 'vm.swappiness=10' >> /etc/sysctl.conf
fi

echo
echo "=== Estado DESPUES ==="
free -m
echo
swapon --show
echo
echo "Listo. Tiene que aparecer una fila 'Swap:' con 2048 MB."
