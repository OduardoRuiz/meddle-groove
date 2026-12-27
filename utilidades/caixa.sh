#!/bin/bash
# Põe ou atualiza o servidor numa caixa Linux ARM de 32 bits (Debian 13), a partir deste PC. Só o código que já está no commit vai.
#   bash utilidades/caixa.sh ENDEREÇO          instala ou atualiza, e religa. Não mexe nos dados nem na configuração de lá
# Antes: a chave SSH do root, e o meddle_olaf_arm compilado (servidor/olaf/compilar.sh).
# Na primeira vez, copie para /opt/meddle-groove/dados o que está em dados/ (menos backups e registros) e rode de novo.
set -e
C="$1"; [ -n "$C" ] || { echo "falta o endereço da caixa"; exit 2; }
cd "$(dirname "$0")/.."
S="ssh -o BatchMode=yes -o ConnectTimeout=10 -o HostKeyAlias=$C root@$C"
git archive HEAD servidor utilidades requisitos.txt configuracao.exemplo.toml LICENSE | $S 'mkdir -p /opt/meddle-groove/ferramentas /opt/meddle-groove/dados && cd /opt/meddle-groove && rm -rf servidor.novo && mkdir servidor.novo && tar x -C servidor.novo'
$S 'cat > /opt/meddle-groove/ferramentas/meddle_olaf.novo' < ferramentas/meddle_olaf_arm
$S "ENDERECO=$C bash -s" <<'CAIXA'
set -e
cd /opt/meddle-groove
id meddle >/dev/null 2>&1 || useradd --system --home-dir /opt/meddle-groove --shell /usr/sbin/nologin meddle
dpkg -s python3-venv libopenblas0-pthread >/dev/null 2>&1 || { apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends python3-venv libopenblas0-pthread; }
[ -x .venv/bin/python ] || python3 -m venv .venv
# O shazamio pede o shazamio_core 2.0.0, que não existe pronto para 32 bits. Com o 1.2.0 ele reconhece igual (provado em 27/12/2026).
if ! .venv/bin/python -c 'import numpy, aiohttp, shazamio' 2>/dev/null; then
  P=".venv/bin/pip install -q --no-cache-dir --only-binary :all: --extra-index-url https://www.piwheels.org/simple"
  $P aiohttp==3.14.5 numpy==2.5.5 aiohttp-retry==2.9.1 pydantic==2.14.4 shazamio-core==1.2.0
  $P --no-deps shazamio==0.9.0
fi
[ -f configuracao.toml ] || cat > configuracao.toml <<FIM
# Ajustes desta caixa. O resto vale como no configuracao.exemplo.toml
[servidor]
endereco = "$ENDERECO"      # só o endereço dela na rede de casa

[microfone]
ligado = false

[biblioteca]
combinacoes = 2

[letra]
no_pc = true
FIM
cat > /etc/systemd/system/meddle-groove.service <<FIM
[Unit]
Description=Meddle Groove
Wants=network-online.target
After=network-online.target time-sync.target
StartLimitIntervalSec=0

[Service]
User=meddle
WorkingDirectory=/opt/meddle-groove
ExecStart=/opt/meddle-groove/.venv/bin/python -X utf8 -m servidor
Environment=OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
Restart=always
RestartSec=10
TimeoutStopSec=30
# Com os 4 núcleos cheios ela passa de 85 °C em 3 minutos: aqui, no máximo 2
CPUQuota=200%
MemoryMax=600M
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/opt/meddle-groove/dados
ProtectHome=true
PrivateTmp=true
PrivateDevices=true

[Install]
WantedBy=multi-user.target
FIM
systemctl stop meddle-groove 2>/dev/null || true
for p in servidor utilidades; do rm -rf "$p"; mv "servidor.novo/$p" "$p"; done
mv servidor.novo/* . ; rm -rf servidor.novo
mv ferramentas/meddle_olaf.novo ferramentas/meddle_olaf; chmod 755 ferramentas/meddle_olaf
chown -R meddle:meddle dados; chmod 700 dados
systemctl daemon-reload
if [ -f dados/meddle.db ]; then systemctl enable -q --now meddle-groove; sleep 6; systemctl is-active meddle-groove; else echo "instalado. Falta levar os dados"; fi
CAIXA
