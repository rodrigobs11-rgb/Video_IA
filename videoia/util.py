"""Funções auxiliares: ffmpeg/ffprobe, hash para cache."""
import hashlib
import os
import shutil
import re
import subprocess
import sys
import threading


class Cancelado(Exception):
    """A geração foi cancelada pelo usuário."""


# --- cancelamento cooperativo: o servidor chama cancelar(); o pipeline confere com verificar()
_evento = threading.Event()
_procs: set = set()
_trava = threading.Lock()


def reiniciar():
    """Limpa um cancelamento anterior (chame ao começar um novo trabalho)."""
    _evento.clear()


def cancelado() -> bool:
    return _evento.is_set()


def verificar():
    if _evento.is_set():
        raise Cancelado("Geração cancelada.")


def cancelar():
    """Pede o cancelamento e encerra os processos (ffmpeg...) em andamento."""
    _evento.set()
    with _trava:
        vivos = list(_procs)
    for p in vivos:
        try:
            p.terminate()
        except OSError:
            pass


def acompanhar(proc):
    """Registra um subprocesso para que cancelar() possa encerrá-lo."""
    with _trava:
        _procs.add(proc)
    if _evento.is_set():          # o cancelamento chegou antes do registro
        try:
            proc.terminate()
        except OSError:
            pass
    return proc


def liberar(proc):
    with _trava:
        _procs.discard(proc)


def caminho_temporario(destino) -> str:
    base, ext = os.path.splitext(os.fspath(destino))
    return f"{base}.tmp{ext}"


def escrever_atomico(destino, escrever):
    """Chama escrever(caminho_temporario) e só então renomeia para `destino`: uma execução
    interrompida (cancelamento, queda de energia) nunca deixa arquivo pela metade no cache."""
    destino = os.fspath(destino)
    tmp = caminho_temporario(destino)
    try:
        escrever(tmp)
        os.replace(tmp, destino)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def exigir_ffmpeg():
    for exe in ("ffmpeg", "ffprobe"):
        if shutil.which(exe) is None:
            sys.exit(
                f"ERRO: '{exe}' não foi encontrado.\n"
                "Rode `videoia --instalar-ffmpeg` (baixa um FFmpeg pronto, Windows/Linux) ou instale o FFmpeg "
                "(https://ffmpeg.org/download.html) e deixe-o no PATH."
            )


def rodar(cmd, cwd=None):
    """Executa um comando e levanta erro com o final do stderr se falhar."""
    verificar()
    p = acompanhar(subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, cwd=cwd))
    try:
        out, err = p.communicate()
    finally:
        liberar(p)
    verificar()                   # um ffmpeg encerrado por cancelar() não é "falha"
    if p.returncode != 0:
        raise RuntimeError(
            "Comando falhou: " + " ".join(str(c) for c in cmd) + "\n" + err[-2500:]
        )
    return subprocess.CompletedProcess(p.args, p.returncode, out, err)


def duracao(caminho) -> float:
    r = rodar(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", caminho]
    )
    return float(r.stdout.strip())


def hash_curto(*partes) -> str:
    h = hashlib.sha1("|".join(str(p) for p in partes).encode("utf-8"), usedforsecurity=False).hexdigest()
    return h[:10]


# --- pausas marcadas no texto da narração: "Primeiro ponto. [pausa: 1.5s] Segundo ponto."
import re as _re

_PAUSA = _re.compile(r"\[\s*(?:pausa|pause)\s*:\s*(\d+(?:[.,]\d+)?)\s*(?:s|seg|segundos?)?\s*\]", _re.IGNORECASE)
PAUSA_MAX = 10.0          # segundos por marca (o resto é cortado)


def tem_pausas(texto: str) -> bool:
    return bool(_PAUSA.search(texto or ""))


def sem_pausas(texto: str) -> str:
    """O texto sem as marcas de pausa (é o que as legendas e o motor de voz devem ver)."""
    return _re.sub(r"[ \t]{2,}", " ", _PAUSA.sub(" ", texto or "")).strip()


def partir_pausas(texto: str) -> list:
    """Divide em [("texto", str) | ("pausa", segundos)]. Marcas coladas se somam; texto vazio some."""
    saida, pos = [], 0
    for m in _PAUSA.finditer(texto or ""):
        trecho = texto[pos:m.start()].strip()
        if trecho:
            saida.append(("texto", trecho))
        seg = min(float(m.group(1).replace(",", ".")), PAUSA_MAX)
        if saida and saida[-1][0] == "pausa":
            saida[-1] = ("pausa", saida[-1][1] + seg)
        else:
            saida.append(("pausa", seg))
        pos = m.end()
    resto = (texto or "")[pos:].strip()
    if resto:
        saida.append(("texto", resto))
    return saida


def volume_integrado(caminho) -> float | None:
    """Volume integrado (LUFS, EBU R128) de um áudio, medido pelo ffmpeg; None se não der para medir."""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(caminho), "-af", "ebur128", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        return None
    achou = re.findall(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS", r.stderr)
    return float(achou[-1]) if achou else None
