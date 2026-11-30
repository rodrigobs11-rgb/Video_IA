"""Cliente mínimo da API HTTP do ComfyUI (https://github.com/comfyanonymous/ComfyUI).

O ComfyUI roda no seu computador (ou numa máquina sua) e executa "workflows": grafos de nós que
você monta na interface dele (modelos, LoRAs, IP-Adapter, AnimateDiff, SVD, Wan...). Em vez de
escolher o modelo por você, o videoia só pede que o SEU workflow rode:

  1. No ComfyUI, monte e teste o workflow, e exporte com  "Save (API Format)"  (modo dev ligado).
  2. No JSON, troque os valores que mudam por marcadores:  {{prompt}} {{negativo}} {{semente}}
     {{largura}} {{altura}} {{referencia}} {{imagem}} {{quadros}} {{fps}}
  3. Aponte o roteiro para o arquivo (veja imagens.py e movimento.py).

Marcador sozinho num valor ("{{semente}}") vira número; dentro de um texto ("a photo of {{prompt}}")
é substituído como texto. Imagens (referência / imagem de entrada) são enviadas para o ComfyUI
com /upload/image e o marcador recebe o nome do arquivo enviado.

Só usa endpoints documentados: POST /prompt, GET /history/<id>, GET /view, POST /upload/image,
POST /interrupt. Nada foi testado contra um ComfyUI real, só contra um servidor simulado.
"""
import copy
import json
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from . import util

URL_PADRAO = "http://127.0.0.1:8188"
MARCADOR = re.compile(r"\{\{\s*(\w+)\s*\}\}")
EXT_IMAGEM = (".png", ".jpg", ".jpeg", ".webp")
EXT_VIDEO = (".mp4", ".webm", ".mov", ".mkv", ".gif", ".webp")   # .webp pode ser animado


def url_base(cfg: dict) -> str:
    url = str(cfg.get("url") or os.environ.get("VIDEOIA_COMFY_URL") or URL_PADRAO).rstrip("/")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"url do ComfyUI inválida: {url!r} (use http://endereço:porta)")
    return url


def carregar_workflow(pasta: Path, caminho) -> dict:
    arq = (Path(pasta) / str(caminho)).expanduser()
    if not arq.is_file():
        raise ValueError(f"Workflow do ComfyUI não encontrado: {arq}")
    try:
        wf = json.loads(arq.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ValueError(f"{arq.name} não é um JSON válido: {e}") from None
    if not isinstance(wf, dict) or "nodes" in wf or not wf:
        raise ValueError(f"{arq.name} está no formato da interface. No ComfyUI use “Save (API Format)” "
                         "(ligue o modo dev nas configurações) e exporte de novo.")
    return wf


def marcadores_de(wf) -> set[str]:
    achados = set()

    def andar(o):
        if isinstance(o, str):
            achados.update(MARCADOR.findall(o))
        elif isinstance(o, dict):
            for v in o.values():
                andar(v)
        elif isinstance(o, list):
            for v in o:
                andar(v)
    andar(wf)
    return achados


def preencher(wf: dict, variaveis: dict) -> dict:
    """Cópia do workflow com os marcadores trocados pelos valores (número continua número)."""
    desconhecidos = marcadores_de(wf) - set(variaveis)
    if desconhecidos:
        raise ValueError("O workflow usa marcadores que o videoia não conhece: "
                         + ", ".join("{{%s}}" % m for m in sorted(desconhecidos))
                         + ". Disponíveis: " + ", ".join("{{%s}}" % m for m in sorted(variaveis)))

    def troca(o):
        if isinstance(o, str):
            inteiro = MARCADOR.fullmatch(o.strip())
            if inteiro:
                return variaveis[inteiro.group(1)]
            return MARCADOR.sub(lambda m: str(variaveis[m.group(1)]), o)
        if isinstance(o, dict):
            return {k: troca(v) for k, v in o.items()}
        if isinstance(o, list):
            return [troca(v) for v in o]
        return o
    return troca(copy.deepcopy(wf))


def enviar_imagem(cfg: dict, arquivo: Path) -> str:
    """Sobe uma imagem para a pasta de entrada do ComfyUI e devolve o nome que ele guardou."""
    import requests
    with open(arquivo, "rb") as f:
        r = requests.post(url_base(cfg) + "/upload/image", files={"image": (Path(arquivo).name, f)},
                          data={"type": "input", "overwrite": "true"}, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(f"o ComfyUI recusou a imagem {Path(arquivo).name} ({r.status_code})")
    j = r.json()
    return (j["subfolder"] + "/" if j.get("subfolder") else "") + j["name"]


def _erro_do_prompt(r) -> str:
    try:
        j = r.json()
    except ValueError:
        return f"{r.status_code}: {r.text[:200]}"
    msg = (j.get("error") or {}).get("message") or j.get("error") or ""
    nos = []
    for no, d in (j.get("node_errors") or {}).items():
        for e in d.get("errors", []):
            nos.append(f"nó {no} ({d.get('class_type', '?')}): {e.get('message', '')} {e.get('details', '')}".strip())
    return f"{r.status_code}: {msg} " + " | ".join(nos[:3])


def executar(cfg: dict, wf: dict, timeout: float = 900, intervalo: float | None = None) -> list[dict]:
    """Envia o workflow, espera terminar e devolve os arquivos de saída [{filename, subfolder, type}]."""
    import requests
    base = url_base(cfg)
    intervalo = float(intervalo if intervalo is not None else cfg.get("intervalo", 1.0))
    r = requests.post(base + "/prompt", json={"prompt": wf, "client_id": str(uuid.uuid4())}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError("o ComfyUI recusou o workflow — " + _erro_do_prompt(r))
    pid = r.json().get("prompt_id")
    if not pid:
        raise RuntimeError("o ComfyUI não devolveu o número do trabalho (prompt_id)")
    limite = time.monotonic() + timeout
    while True:
        try:
            util.verificar()
        except util.Cancelado:
            try:
                requests.post(base + "/interrupt", timeout=10)
            except Exception:
                pass
            raise
        h = requests.get(f"{base}/history/{pid}", timeout=60)
        h.raise_for_status()
        info = (h.json() or {}).get(pid)
        if info:
            st = info.get("status") or {}
            if st.get("status_str") == "error":
                msgs = [m[1].get("exception_message", "") for m in st.get("messages", [])
                        if isinstance(m, list) and len(m) > 1 and isinstance(m[1], dict)
                        and m[1].get("exception_message")]
                raise RuntimeError("o ComfyUI falhou ao executar o workflow: " + (" ".join(msgs)[:300] or "erro sem detalhe"))
            if st.get("completed", True) and info.get("outputs") is not None:
                return _saidas(info["outputs"])
        if time.monotonic() > limite:
            raise RuntimeError(f"o ComfyUI não terminou em {int(timeout)} s")
        time.sleep(intervalo)


def _saidas(outputs: dict) -> list[dict]:
    finais, temporarias = [], []
    for no in sorted(outputs, key=str):
        for chave in ("images", "gifs", "videos"):
            for item in outputs[no].get(chave) or []:
                (finais if item.get("type", "output") == "output" else temporarias).append(item)
    achados = finais or temporarias
    if not achados:
        raise RuntimeError("o workflow terminou sem gerar imagem nem vídeo "
                           "(falta um nó SaveImage / SaveVideo / VHS_VideoCombine?)")
    return achados


def baixar(cfg: dict, item: dict) -> bytes:
    import requests
    r = requests.get(url_base(cfg) + "/view", timeout=300,
                     params={"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                             "type": item.get("type", "output")})
    r.raise_for_status()
    return r.content
