"""Câmera virtual (zoom/pan com keyframes e easing) e cenas com vídeo do usuário.

Coordenadas de câmera:
  zoom : 1.0 = enquadramento inteiro; 1.5 = aproxima 50%
  x, y : posição dentro do espaço disponível para mover a câmera,
         0 = esquerda/topo, 0.5 = centro, 1 = direita/base
"""
import math
import os
import signal
import subprocess
import tempfile
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from PIL import Image

from . import util

PRESETS = ("zoom_in", "zoom_out", "pan_esq", "pan_dir", "pan_cima", "pan_baixo", "estatico")
CICLO = ("zoom_in", "pan_dir", "zoom_out", "pan_esq")  # usado quando a cena não define câmera
EASINGS = ("linear", "suave", "acelerar", "desacelerar")


# ------------------------------------------------------------------ validação


def validar_camera(spec):
    if spec is None:
        return
    if isinstance(spec, str):
        if spec.lower() not in PRESETS:
            raise ValueError(f"camera '{spec}' não existe. Use: {', '.join(PRESETS)}")
        return
    if not isinstance(spec, dict):
        raise ValueError("camera deve ser um nome de preset ou um bloco com 'keyframes'.")
    extras = set(spec) - {"preset", "zoom", "easing", "keyframes"}
    if extras:
        raise ValueError(f"camera: campos desconhecidos {sorted(extras)}")
    if spec.get("preset") and str(spec["preset"]).lower() not in PRESETS:
        raise ValueError(f"camera.preset deve ser um destes: {', '.join(PRESETS)}")
    if spec.get("easing") and str(spec["easing"]).lower() not in EASINGS:
        raise ValueError(f"camera.easing deve ser um destes: {', '.join(EASINGS)}")
    if "zoom" in spec and not 1.0 <= float(spec["zoom"]) <= 3.0:
        raise ValueError("camera.zoom deve ficar entre 1.0 e 3.0")
    kfs = spec.get("keyframes")
    if kfs is not None:
        if not isinstance(kfs, list) or len(kfs) < 2:
            raise ValueError("camera.keyframes precisa de ao menos 2 pontos.")
        for k in kfs:
            if not isinstance(k, dict) or "t" not in k:
                raise ValueError("cada keyframe precisa de 't' (0 a 1) e, opcionalmente, zoom/x/y.")
            if not 0 <= float(k["t"]) <= 1:
                raise ValueError("keyframe.t deve ficar entre 0 e 1.")
            if "zoom" in k and not 1.0 <= float(k["zoom"]) <= 3.0:
                raise ValueError("keyframe.zoom deve ficar entre 1.0 e 3.0")


# ---------------------------------------------------------------- interpolação


def _ease(u, nome):
    u = min(1.0, max(0.0, u))
    if nome == "linear":
        return u
    if nome == "acelerar":
        return u * u
    if nome == "desacelerar":
        return 1 - (1 - u) ** 2
    return u * u * (3 - 2 * u)  # suave (smoothstep)


def montar_keyframes(spec, idx):
    """Devolve ([(t, zoom, x, y), ...], easing)."""
    easing = "suave"
    preset, intens = None, 0.15
    if spec is None:
        preset = CICLO[(idx - 1) % len(CICLO)]
    elif isinstance(spec, str):
        preset = spec.lower()
    else:
        easing = str(spec.get("easing", easing)).lower()
        if spec.get("keyframes"):
            kfs, zoom, x, y = [], 1.0, 0.5, 0.5
            for k in sorted(spec["keyframes"], key=lambda k: float(k["t"])):
                zoom = float(k.get("zoom", zoom))
                x = float(k.get("x", x))
                y = float(k.get("y", y))
                kfs.append((float(k["t"]), zoom, x, y))
            if kfs[0][0] > 0:
                kfs.insert(0, (0.0, *kfs[0][1:]))
            if kfs[-1][0] < 1:
                kfs.append((1.0, *kfs[-1][1:]))
            return kfs, easing
        preset = str(spec.get("preset", CICLO[(idx - 1) % len(CICLO)])).lower()
        if "zoom" in spec:
            intens = float(spec["zoom"]) - 1.0

    z = 1.0 + intens
    mapa = {
        "zoom_in": [(0, 1.0, .5, .5), (1, z, .5, .5)],
        "zoom_out": [(0, z, .5, .5), (1, 1.0, .5, .5)],
        "pan_dir": [(0, z, 0.0, .5), (1, z, 1.0, .5)],
        "pan_esq": [(0, z, 1.0, .5), (1, z, 0.0, .5)],
        "pan_cima": [(0, z, .5, 1.0), (1, z, .5, 0.0)],
        "pan_baixo": [(0, z, .5, 0.0), (1, z, .5, 1.0)],
        "estatico": [(0, 1.0, .5, .5), (1, 1.0, .5, .5)],
    }
    return mapa[preset], easing


def interpolar(kfs, u, easing):
    """Câmera (zoom, x, y) no instante u (0 a 1)."""
    u = min(1.0, max(0.0, u))
    for a, b in zip(kfs, kfs[1:]):
        if u <= b[0] or b is kfs[-1]:
            span = max(1e-9, b[0] - a[0])
            e = _ease((u - a[0]) / span, easing)
            return tuple(a[i] + (b[i] - a[i]) * e for i in (1, 2, 3))
    return kfs[-1][1:]


# ----------------------------------------------------------------- renderização


def _ffmpeg_stdin(w, h, fps, destino, crf=16):
    err = tempfile.TemporaryFile()
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
         "-pix_fmt", "yuv420p", str(destino)],
        stdin=subprocess.PIPE, stderr=err,
    )
    util.acompanhar(proc)
    return proc, err


def renderizar_imagem(imagem: Path, dur: float, fps: int, w: int, h: int,
                      spec, idx: int, destino: Path):
    """Imagem parada -> clipe com câmera virtual (subpixel, sem tremer)."""
    img = Image.open(imagem).convert("RGB")
    # limita imagens enormes (mantém 2x o alvo, o suficiente para o zoom)
    teto = max(w, h) * 2
    if max(img.size) > teto:
        img.thumbnail((teto, teto), Image.LANCZOS)
    iw, ih = img.size

    # região base: recorte "cover" centralizado na proporção do vídeo
    alvo = w / h
    if iw / ih > alvo:
        bh, bw = ih, ih * alvo
    else:
        bw, bh = iw, iw / alvo
    bx0, by0 = (iw - bw) / 2, (ih - bh) / 2

    kfs, easing = montar_keyframes(spec, idx)
    n = max(1, math.ceil(dur * fps))
    proc, err = _ffmpeg_stdin(w, h, fps, destino)
    try:
        for k in range(n):
            if k % 16 == 0:
                util.verificar()
            z, x, y = interpolar(kfs, k / max(1, n - 1), easing)
            vw, vh = bw / z, bh / z
            x0 = bx0 + min(1, max(0, x)) * (bw - vw)
            y0 = by0 + min(1, max(0, y)) * (bh - vh)
            frame = img.resize((w, h), Image.BICUBIC, box=(x0, y0, x0 + vw, y0 + vh))
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        proc.wait()
    except BrokenPipeError:
        proc.wait()
    finally:
        if proc.poll() is None:          # saída por erro/cancelamento: não deixa o ffmpeg para trás
            proc.kill()
            proc.wait()
        util.liberar(proc)
    util.verificar()
    if proc.returncode != 0:
        err.seek(0)
        raise RuntimeError("ffmpeg falhou ao animar a imagem:\n" + err.read().decode(errors="replace")[-1500:])


def trecho_video(caminho: Path, corte, velocidade: float) -> float:
    """Duração (em segundos de tela) do trecho escolhido, já com a velocidade."""
    total = util.duracao(caminho)
    ini, fim = corte if corte else (0.0, total)
    fim = total if fim is None else min(fim, total)   # fim None = até o final do arquivo
    if fim <= ini:
        raise ValueError(f"corte inválido para {caminho.name}: o vídeo tem {total:.1f}s")
    return (fim - ini) / velocidade


def _quadros(video: Path) -> int:
    r = util.rodar(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                    "-show_entries", "stream=nb_read_frames", "-of", "default=nw=1:nk=1", video])
    return int(r.stdout.strip() or 0)


def _vai_e_volta(video: Path, destino: Path):
    """Ida + volta sem repetir o quadro das pontas, para dar um laço sem tranco."""
    n = _quadros(video)
    if n < 3:                                   # nada para inverter
        util.rodar(["ffmpeg", "-y", "-v", "error", "-i", video, "-an", "-c:v", "libx264",
                    "-crf", 16, "-pix_fmt", "yuv420p", destino])
        return
    fc = (f"[0:v]split[a][b];[b]reverse,trim=start_frame=1:end_frame={n - 1},setpts=PTS-STARTPTS[r];"
          f"[a][r]concat=n=2:v=1:a=0,format=yuv420p")
    util.rodar(["ffmpeg", "-y", "-v", "error", "-i", video, "-filter_complex", fc, "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, destino])


def renderizar_video(video: Path, corte, velocidade: float, dur: float,
                     fps: int, w: int, h: int, destino: Path, ajuste: str = "congelar"):
    """Vídeo -> clipe do tamanho exato da cena (com corte e velocidade).

    Se o trecho for mais curto que a cena: `congelar` (padrão) segura o último quadro;
    `vai_e_volta` repete o trecho indo e voltando (ignora `corte`). O áudio original é descartado."""
    total = util.duracao(video)
    ini, fim = corte if corte else (0.0, total)
    fim = total if fim is None else min(fim, total)
    acabamento = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    saida = ["-an", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, destino]

    if ajuste == "vai_e_volta" and not corte and (total / velocidade) < dur:
        pp = destino.with_name(destino.stem + ".pp.mp4")
        try:
            _vai_e_volta(video, pp)
            vf = f"setpts=(PTS-STARTPTS)/{velocidade},{acabamento},format=yuv420p"
            util.rodar(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", pp, "-vf", vf] + saida)
        finally:
            pp.unlink(missing_ok=True)
        return

    vf = (f"trim=start={ini}:end={fim},setpts=(PTS-STARTPTS)/{velocidade},{acabamento},"
          f"tpad=stop_mode=clone:stop_duration={dur + 1:.3f},format=yuv420p")
    util.rodar(["ffmpeg", "-y", "-v", "error", "-i", video, "-vf", vf] + saida)


# ----------------------------------------------------------- clipes em paralelo


def quadros_dos_planos(dur: float, fps: int, n: int, cortes=None) -> list[int]:
    """Quadros de cada imagem (n imagens): em partes iguais, ou até os instantes `cortes` (n-1 tempos crescentes,
    em segundos). A soma é sempre o total de quadros do clipe, com ao menos 1 quadro por imagem."""
    total = max(1, math.ceil(dur * fps))
    n = min(n, total)
    if cortes and len(cortes) >= n - 1:
        limites, ant = [], 0
        for k, c in enumerate(cortes[:n - 1]):
            f = min(max(round(c * fps), ant + 1), total - (n - 1 - k))
            limites.append(f)
            ant = f
        pontos = [0] + limites + [total]
        return [b - a for a, b in zip(pontos, pontos[1:])]
    base, sobra = divmod(total, n)
    return [base + (1 if k < sobra else 0) for k in range(n)]


def renderizar_planos(fontes: list[Path], dur: float, fps: int, w: int, h: int, spec, idx: int, destino: Path,
                      cortes=None):
    """Várias imagens numa cena: cortes secos, em partes iguais ou nos instantes `cortes` (quadros inteiros, para o
    clipe ter a duração exata da cena). Cada imagem tem a própria câmera (a do roteiro, ou o ciclo padrão)."""
    quadros = quadros_dos_planos(dur, fps, len(fontes), cortes)
    partes = len(quadros)
    arquivos = [destino.with_name(f"{destino.name}.p{k}.mp4") for k in range(partes)]
    lista = destino.with_name(destino.name + ".txt")
    try:
        for k, (fonte, q, arq) in enumerate(zip(fontes, quadros, arquivos)):
            util.verificar()
            renderizar_imagem(Path(fonte), (q - 0.001) / fps, fps, w, h, spec, idx + k, arq)
        lista.write_text("".join(f"file '{a.name}'\n" for a in arquivos), encoding="utf-8")
        util.rodar(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lista, "-c", "copy",
                    "-f", "mp4", destino])
    finally:
        for a in arquivos + [lista]:
            a.unlink(missing_ok=True)


def gerar_clipe(t: dict) -> str:
    """Renderiza UM clipe de cena. `t` só tem tipos simples (precisa ir para outro processo).
    Escreve num arquivo temporário e renomeia no fim: nunca sobra clipe pela metade no cache."""
    def escrever(tmp):
        tmp = Path(tmp)
        if t["tipo"] == "video":
            renderizar_video(Path(t["fonte"]), t["corte"], t["velocidade"], t["dur"],
                             t["fps"], t["w"], t["h"], tmp, t.get("ajuste", "congelar"))
        elif t["tipo"] == "planos":
            renderizar_planos([Path(f) for f in t["fontes"]], t["dur"], t["fps"], t["w"], t["h"],
                              t["camera"], t["idx"], tmp, t.get("cortes"))
        else:
            renderizar_imagem(Path(t["fonte"]), t["dur"], t["fps"], t["w"], t["h"],
                              t["camera"], t["idx"], tmp)
    util.escrever_atomico(t["destino"], escrever)
    return str(t["destino"])


def _iniciar_trabalhador():
    if hasattr(os, "setsid"):            # grupo próprio: dá para encerrar o ffmpeg junto
        try:
            os.setsid()
        except OSError:
            pass


def _encerrar(ex):
    # a lista de processos precisa ser lida ANTES do shutdown, que a esvazia
    procs = list((getattr(ex, "_processes", None) or {}).values())
    ex.shutdown(wait=False, cancel_futures=True)
    for p in procs:
        try:
            if hasattr(os, "killpg") and p.pid:
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
        except (OSError, ProcessLookupError):
            pass


def renderizar_todos(tarefas: list[dict], progresso=None, trabalhadores: int | None = None):
    """Renderiza os clipes, vários ao mesmo tempo quando há mais de um núcleo.

    progresso(tarefa, feitos, total) é chamado a cada clipe pronto. Cancelável via util.cancelar()."""
    total = len(tarefas)
    if not total:
        return
    n = trabalhadores or min(total, os.cpu_count() or 1, 4)

    def em_serie(lista, ja=0):
        for k, t in enumerate(lista, ja + 1):
            util.verificar()
            gerar_clipe(t)
            if progresso:
                progresso(t, k, total)

    if n <= 1 or total == 1:
        return em_serie(tarefas)
    import multiprocessing
    try:
        ex = ProcessPoolExecutor(max_workers=n, mp_context=multiprocessing.get_context("spawn"),
                                 initializer=_iniciar_trabalhador)
        futuros = {ex.submit(gerar_clipe, t): t for t in tarefas}
    except (OSError, NotImplementedError, PermissionError):
        return em_serie(tarefas)            # ambiente sem multiprocessamento: segue em série
    pend, feitos = set(futuros), 0
    try:
        while pend:
            prontos, pend = wait(pend, timeout=0.25, return_when=FIRST_COMPLETED)
            util.verificar()
            for f in prontos:
                f.result()                   # repassa o erro do trabalhador, se houve
                feitos += 1
                if progresso:
                    progresso(futuros[f], feitos, total)
    except BrokenProcessPool:               # o ambiente não deixa criar processos: refaz em série
        _encerrar(ex)
        falta = [t for t in tarefas if not Path(t["destino"]).exists()]
        return em_serie(falta, total - len(falta))
    except BaseException:
        _encerrar(ex)
        for t in tarefas:                    # trabalhadores mortos não limpam o que estavam escrevendo
            try:
                os.remove(util.caminho_temporario(t["destino"]))
            except OSError:
                pass
        raise
    ex.shutdown()
