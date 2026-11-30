"""Instala um FFmpeg estático (com libx264 e AAC) a partir das releases do projeto FFmpeg-Builds.

    python -m videoia --instalar-ffmpeg        (ou: videoia --instalar-ffmpeg)

Baixa o pacote "gpl" da versão estável mais nova para o seu sistema (Windows e Linux, x86_64 e arm64; não há
build para macOS: use `brew install ffmpeg`), confere o SHA-256 da lista publicada junto, extrai só `ffmpeg` e
`ffprobe` para ~/.videoia/ffmpeg e testa. Depois disso o videoia o usa sozinho quando não houver FFmpeg no PATH.

Segurança: o endereço de download vem só da variável de ambiente VIDEOIA_FFMPEG_BUILDS_URL (nunca de um roteiro) e
precisa ser https (http só para localhost, nos testes). O SHA-256 vem do mesmo site que o arquivo: protege contra
download corrompido, não contra um site comprometido. Os arquivos do pacote nunca são extraídos por caminho: só
`bin/ffmpeg` e `bin/ffprobe` são lidos e gravados com nome fixo.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse

URL_PADRAO = "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/latest"
LIMITE = 700 * 1024 * 1024          # o maior pacote tem ~250 MB; acima disso algo está errado
LOCAIS = ("127.0.0.1", "localhost", "::1")
NOTA = """FFmpeg instalado pelo videoia a partir de FFmpeg-Builds (https://github.com/FFmpeg-Builds/FFmpeg-Builds).
Variante "gpl": inclui libx264 e outras bibliotecas sob GPL. Uso pessoal ou local: sem obrigações extras. Se você
distribuir estes arquivos a outras pessoas, a GPL exige oferecer o código-fonte (veja o repositório acima e
https://ffmpeg.org/legal.html). Isto não é aconselhamento jurídico.
"""


def pasta_padrao() -> Path:
    env = os.environ.get("VIDEOIA_FFMPEG_DIR")
    return Path(env).expanduser() if env else Path.home() / ".videoia" / "ffmpeg"


def alvo(sistema=None, maquina=None):
    """win64, winarm64, linux64 ou linuxarm64; None quando não há build (macOS, 32 bits...)."""
    s, m = (sistema or platform.system()).lower(), (maquina or platform.machine()).lower()
    arm = m in ("arm64", "aarch64")
    x64 = m in ("x86_64", "amd64")
    if s == "windows" and (arm or x64):
        return "winarm64" if arm else "win64"
    if s == "linux" and (arm or x64):
        return "linuxarm64" if arm else "linux64"
    return None


def escolher(checksums: str, alvo_: str):
    """(nome_do_arquivo, sha256) da versão estável mais nova (n8.1, n9.0...) da variante gpl; sem ela, a master."""
    ext = r"zip" if alvo_.startswith("win") else r"tar\.xz"
    pad = re.compile(rf"^([0-9a-f]{{64}})\s+\*?(ffmpeg-(master|n(\d+)\.(\d+))-latest-{alvo_}-gpl-?(?:\d+\.\d+)?\.{ext})\s*$", re.M)
    achados = []
    for sha, nome, ramo, ma, mi in pad.findall(checksums):
        achados.append(((int(ma), int(mi)) if ma else (-1, -1), nome, sha))
    if not achados:
        raise RuntimeError(f"a lista de arquivos não tem um FFmpeg gpl para {alvo_}")
    _, nome, sha = max(achados)
    return nome, sha


def _base(url=None) -> str:
    base = (url or os.environ.get("VIDEOIA_FFMPEG_BUILDS_URL") or URL_PADRAO).rstrip("/")
    p = urlparse(base)
    if p.scheme == "https" and p.hostname or (p.scheme == "http" and p.hostname in LOCAIS):
        return base
    raise ValueError(f"VIDEOIA_FFMPEG_BUILDS_URL inválida: {base!r} (use https://…)")


def _baixar_para(url: str, destino: Path, progresso) -> str:
    import requests
    h, total = hashlib.sha256(), 0
    try:
        with requests.get(url, stream=True, timeout=60) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"o servidor respondeu {r.status_code} para {url}")
            tam = int(r.headers.get("Content-Length") or 0)
            if tam > LIMITE:
                raise RuntimeError("arquivo grande demais para ser um FFmpeg; abortei")
            marca = 0
            with open(destino, "wb") as f:
                for pedaco in r.iter_content(1 << 20):
                    total += len(pedaco)
                    if total > LIMITE:
                        raise RuntimeError("arquivo grande demais para ser um FFmpeg; abortei")
                    h.update(pedaco); f.write(pedaco)
                    if total - marca >= 25 * (1 << 20):
                        marca = total
                        progresso(f"  {total / 1e6:.0f} MB" + (f" de {tam / 1e6:.0f} MB" if tam else ""))
    except requests.RequestException as e:
        raise RuntimeError(f"sem conexão para baixar o FFmpeg ({type(e).__name__}); confira a internet") from None
    return h.hexdigest()


def _extrair(arq: Path, destino: Path, win: bool):
    """Grava só bin/ffmpeg e bin/ffprobe, com nome fixo (nada do pacote decide onde um arquivo vai parar)."""
    exe = ".exe" if win else ""
    quero = {f"ffmpeg{exe}", f"ffprobe{exe}"}
    achou = set()
    if win:
        with zipfile.ZipFile(arq) as z:
            for info in z.infolist():
                partes = info.filename.split("/")
                if len(partes) >= 2 and partes[-2] == "bin" and partes[-1] in quero and not info.is_dir():
                    with z.open(info) as o, open(destino / partes[-1], "wb") as f:
                        shutil.copyfileobj(o, f)
                    achou.add(partes[-1])
    else:
        with tarfile.open(arq, "r:xz") as t:
            for m in t:
                partes = m.name.split("/")
                if len(partes) >= 2 and partes[-2] == "bin" and partes[-1] in quero and m.isfile():
                    with t.extractfile(m) as o, open(destino / partes[-1], "wb") as f:
                        shutil.copyfileobj(o, f)
                    (destino / partes[-1]).chmod(0o755)
                    achou.add(partes[-1])
    if achou != quero:
        raise RuntimeError(f"o pacote não trouxe {', '.join(sorted(quero - achou))}")


def testar(pasta: Path):
    """(ok, mensagem): roda o ffmpeg instalado e confere libx264 e aac."""
    exe = pasta / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    try:
        v = subprocess.run([str(exe), "-hide_banner", "-version"], capture_output=True, text=True, timeout=30).stdout.splitlines()[0]
        enc = subprocess.run([str(exe), "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError, IndexError) as e:
        return False, f"o FFmpeg baixado não roda neste computador ({type(e).__name__})"
    falta = [n for n in ("libx264", "aac") if n not in enc]
    return (not falta), (v.split(" Copyright")[0] if not falta else f"{v}: sem {', '.join(falta)}")


def instalar(destino=None, forcar=False, progresso=print, url=None, validar=True, sistema=None, maquina=None) -> Path:
    destino = Path(destino) if destino else pasta_padrao()
    a = alvo(sistema, maquina)
    if not a:
        raise RuntimeError("não há FFmpeg pronto para este sistema no FFmpeg-Builds (macOS: use `brew install ffmpeg`).")
    win = a.startswith("win")
    exe = destino / ("ffmpeg.exe" if win else "ffmpeg")
    if exe.exists() and not forcar:
        ok, msg = testar(destino) if validar else (True, "instalado")
        if ok:
            progresso(f"FFmpeg já instalado em {destino} ({msg}). Use --refazer para baixar de novo.")
            return destino
    base = _base(url)
    import requests
    try:
        r = requests.get(base + "/checksums.sha256", timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(f"não consegui a lista de arquivos do FFmpeg-Builds ({type(e).__name__}); confira a internet") from None
    nome, sha = escolher(r.text, a)
    progresso(f"Baixando {nome} ...")
    destino.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destino) as tmp:
        arq = Path(tmp) / nome
        real = _baixar_para(f"{base}/{nome}", arq, progresso)
        if real != sha:
            raise RuntimeError("o arquivo baixado não confere com o SHA-256 publicado (download corrompido?); tente de novo")
        progresso("SHA-256 confere. Extraindo ffmpeg e ffprobe ...")
        novo = Path(tmp) / "novo"; novo.mkdir()
        _extrair(arq, novo, win)
        (novo / "ORIGEM.txt").write_text(f"{nome}\nsha256 {sha}\n\n{NOTA}", encoding="utf-8")
        if validar:
            ok, msg = testar(novo)
            if not ok:
                raise RuntimeError(msg)
        else:
            msg = "não testado"
        for f in novo.iterdir():                      # só troca depois de tudo certo
            alvo_f = destino / f.name
            if alvo_f.exists():
                alvo_f.unlink()
            shutil.move(str(f), str(alvo_f))
    progresso(f"Pronto: {destino}  ({msg})")
    return destino


def garantir_no_path() -> str | None:
    """Se não há ffmpeg/ffprobe no PATH mas há um instalado por --instalar-ffmpeg, põe essa pasta no fim do PATH.
    Devolve a pasta usada (ou None). Um FFmpeg do sistema sempre tem prioridade."""
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return None
    pasta = pasta_padrao()
    nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    if (pasta / nome).exists():
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + str(pasta)
        return str(pasta)
    return None


def principal() -> int:
    try:
        instalar()
        return 0
    except (RuntimeError, ValueError, OSError) as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
