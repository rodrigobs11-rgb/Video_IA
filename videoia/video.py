"""Montagem final: transições entre cenas, legendas, fade e áudio."""
from pathlib import Path

from . import transicoes, util


def planejar_transicoes(roteiro, duracoes):
    """Calcula as transições entre cenas.

    duracoes: duração (s) de cada cena na linha do tempo.
    Devolve lista com um item por cena (o item 0 é None):
        (nome_xfade, duracao, nome_no_roteiro) para a transição que ENTRA na cena.
    A duração é limitada para nunca passar de ~90% da cena mais curta envolvida.
    """
    plano = [None]
    for i in range(1, len(roteiro.cenas)):
        nome = roteiro.cenas[i].transicao or roteiro.transicao
        d = transicoes.DURACAO_CORTE if nome == "corte" else roteiro.transicao_duracao
        d = min(d, 0.9 * duracoes[i - 1], 0.9 * duracoes[i])
        plano.append((transicoes.TRANSICOES[nome], max(d, 0.04), nome))
    return plano


def margens_dos_clipes(plano):
    """Quanto cada clipe precisa durar a mais, antes e depois, para as transições.

    Devolve [(antes, depois)]: o clipe i começa `antes` s antes da sua cena e termina
    `depois` s depois dela, porque a transição fica centrada na fronteira das cenas.
    """
    n = len(plano)
    margens = []
    for i in range(n):
        antes = plano[i][1] / 2 if plano[i] else 0.0
        depois = plano[i + 1][1] / 2 if i + 1 < n and plano[i + 1] else 0.0
        margens.append((antes, depois))
    return margens


def _posicao_camada(c) -> tuple[str, str]:
    """Expressões x, y do filtro overlay para uma camada (c.x/c.y = centro, em 0..1)."""
    if c["x"] is not None or c["y"] is not None:
        x = c["x"] if c["x"] is not None else 0.5
        y = c["y"] if c["y"] is not None else 0.5
        return f"main_w*{x:.4f}-overlay_w/2", f"main_h*{y:.4f}-overlay_h/2"
    m = "main_w*0.04"
    return {
        "topo_esq": (m, m), "topo_dir": (f"main_w-overlay_w-{m}", m),
        "baixo_esq": (m, f"main_h-overlay_h-{m}"),
        "baixo_dir": (f"main_w-overlay_w-{m}", f"main_h-overlay_h-{m}"),
        "centro": ("(main_w-overlay_w)/2", "(main_h-overlay_h)/2"),
        "topo": ("(main_w-overlay_w)/2", m), "baixo": ("(main_w-overlay_w)/2", f"main_h-overlay_h-{m}"),
    }[c["posicao"]]


def montar(clipes: list[Path], plano, inicios: list[float], audio: Path,
           legendas: Path | None, saida: Path, total: float, trabalho: Path,
           crf: int = 20, camadas=None, largura: int = 0, fps: int = 24,
           preset: str = "veryfast"):
    """Junta os clipes com xfade, sobrepõe as camadas, queima legendas/textos, aplica
    fade e muxa o áudio.

    camadas: [dict(fonte, imagem, ini, dur, corte, posicao, x, y, tamanho, opacidade,
                   fade_in, fade_out)] em tempo absoluto do vídeo."""
    n = len(clipes)
    entradas = []
    for c in clipes:
        entradas += ["-i", c.name]
    entradas += ["-i", audio.name]          # índice n: sempre o áudio; as camadas vêm depois
    camadas = camadas or []

    partes, atual = [], "[0:v]"
    for i in range(1, n):
        nome_xfade, d, _ = plano[i]
        offset = max(0.0, inicios[i] - d / 2)
        rot = f"[v{i}]"
        partes.append(
            f"{atual}[{i}:v]xfade=transition={nome_xfade}:duration={d:.3f}:offset={offset:.3f}{rot}"
        )
        atual = rot

    # camadas visuais (logo, picture-in-picture...): entradas depois do áudio
    for k, c in enumerate(camadas):
        if c["imagem"]:
            entradas += ["-loop", "1", "-framerate", str(fps), "-t", f"{c['dur']:.3f}", "-i", str(c["fonte"])]
        else:
            ini_src = c["corte"][0] if c["corte"] else 0.0
            entradas += ["-ss", f"{ini_src:.3f}", "-t", f"{c['dur']:.3f}", "-i", str(c["fonte"])]
        idx = n + 1 + k
        larg = max(16, int(largura * c["tamanho"]) // 2 * 2)
        f = [f"scale={larg}:-2", "format=rgba"]
        if c["opacidade"] < 1:
            f.append(f"colorchannelmixer=aa={c['opacidade']:.3f}")
        if c["fade_in"] > 0:
            f.append(f"fade=t=in:st=0:d={c['fade_in']:.3f}:alpha=1")
        if c["fade_out"] > 0:
            f.append(f"fade=t=out:st={max(0.0, c['dur'] - c['fade_out']):.3f}:d={c['fade_out']:.3f}:alpha=1")
        f.append(f"setpts=PTS-STARTPTS+{c['ini']:.3f}/TB")
        partes.append(f"[{idx}:v]{','.join(f)}[ly{k}]")
        x, y = _posicao_camada(c)
        rot = f"[ov{k}]"
        partes.append(
            f"{atual}[ly{k}]overlay=x='{x}':y='{y}':eof_action=pass:"
            f"enable='between(t,{c['ini']:.3f},{c['ini'] + c['dur']:.3f})'{rot}"
        )
        atual = rot

    pos = []
    if legendas is not None:
        pos.append(f"subtitles={legendas.name}")
    pos.append("fade=t=in:st=0:d=0.5")
    pos.append(f"fade=t=out:st={max(0.0, total - 0.9):.2f}:d=0.9")
    partes.append(f"{atual}{','.join(pos)}[saida]")

    util.rodar(
        ["ffmpeg", "-y", "-v", "error", *entradas,
         "-filter_complex", ";".join(partes),
         "-map", "[saida]", "-map", f"{n}:a",
         "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart",
         saida.resolve()],
        cwd=trabalho,
    )
