#!/usr/bin/env bash
# Gera o executável (precisa de Python 3.10+; sem FFmpeg no PATH ele baixa um no Linux): ./construir_linux_mac.sh
set -e
cd "$(dirname "$0")"
python3 construir_executavel.py
echo "Pronto: dist/videoia/videoia"
