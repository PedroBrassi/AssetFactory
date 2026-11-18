#!/usr/bin/env bash
set -euo pipefail
project_dir="$1"
mode="${2:-}"
install_root=/opt/assetfactory-mia
prefix="$install_root/miniforge"
python="$prefix/envs/assetfactory-mia/bin/python"
if [ "$mode" = --check ]; then
    test -x "$python" || { echo 'MIA gerenciado ausente'; exit 1; }
    exec "$python" -B "$project_dir/scripts/setup_mia_linux.py" "$project_dir" --check
fi
if [ -d "$install_root" ] && [ ! -f "$install_root/.assetfactory-managed" ]; then
    echo 'Destino /opt/assetfactory-mia ja existe sem identificacao. Preservado.'
    exit 1
fi
if [ "$mode" = --no-system-install ]; then
    dpkg-query -W git git-lfs build-essential libegl1-mesa-dev libgl1-mesa-dev libxi6 libxkbcommon-x11-0 libxrender1 libxxf86vm1 libxfixes3 libsm6 libxext6 libglib2.0-0 >/dev/null
else
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y git git-lfs build-essential \
        libegl1-mesa-dev libgl1-mesa-dev libxi6 libxkbcommon-x11-0 \
        libxrender1 libxxf86vm1 libxfixes3 libsm6 libxext6 libglib2.0-0
fi
mkdir -p "$install_root"
touch "$install_root/.assetfactory-managed"
installer="$project_dir/tools/setup/downloads/Miniforge3-Linux-x86_64.sh"
expected=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["miniforge"]["sha256"])' "$project_dir/config/setup-manifest.json")
actual=$(sha256sum "$installer")
test "${actual%% *}" = "$expected" || { echo 'SHA256 Miniforge invalido'; exit 1; }
if [ ! -x "$prefix/bin/conda" ]; then
    bash "$installer" -b -p "$prefix"
fi
if [ ! -x "$python" ]; then
    "$prefix/bin/conda" create -y -p "$prefix/envs/assetfactory-mia" python=3.11.18 pip
fi
exec "$python" -B "$project_dir/scripts/setup_mia_linux.py" "$project_dir"
