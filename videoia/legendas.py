"""Legendas animadas (estilo CapCut) e textos na tela, gerados como arquivo ASS.

Estilos de legenda:
  classico -> blocos de até 2 linhas, sincronizados com a fala
  destaque -> 3-4 palavras por vez, a palavra falada muda de cor
  pop      -> uma palavra por vez, grande, com efeito de "estouro"
"""
import math
import textwrap
from dataclasses import dataclass
from pathlib import Path

FONTE = "Arial"
FIM_FRASE = (".", "!", "?", "…")
PAUSA = FIM_FRASE + (",", ";", ":")


@dataclass
class CfgLegenda:
    estilo: str = "classico"
    cor: str = "#FFD400"
    posicao: str = "baixo"
    margem: float | None = None     # fração da altura


# ------------------------------------------------------------------ utilidades


def _tempo(s: float) -> str:
    cs = int(round(max(0.0, s) * 100))
    h, resto = divmod(cs, 360000)
    m, resto = divmod(resto, 6000)
    seg, cent = divmod(resto, 100)
    return f"{h}:{m:02d}:{seg:02d}.{cent:02d}"


def _cor(hex_: str, alfa: int = 0) -> str:
    """'#RRGGBB' -> '&HAABBGGRR' (formato ASS)."""
    h = hex_.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"cor inválida: {hex_!r} (use #RRGGBB)")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alfa:02X}{b}{g}{r}".upper()


def _esc(txt: str) -> str:
    return txt.replace("\\", "").replace("{", "(").replace("}", ")")


def _termina_em(palavra: str, marcas) -> bool:
    return palavra.rstrip("\"'»”)").endswith(marcas)


def _agrupar(palavras, max_pal, max_chars, marcas):
    grupos, atual, chars = [], [], 0
    for p in palavras:
        tam = len(p[2])
        nova = chars + tam + (1 if atual else 0)
        if atual and (len(atual) >= max_pal or nova > max_chars):
            grupos.append(atual)
            atual, nova = [], tam
        atual.append(p)
        chars = nova
        if _termina_em(p[2], marcas):
            grupos.append(atual)
            atual, chars = [], 0
    if atual:
        grupos.append(atual)
    return grupos


def _linhas(palavras_txt, largura):
    """Quebra uma lista de palavras em linhas de até `largura` caracteres."""
    linhas, atual = [], []
    for p in palavras_txt:
        if atual and len(" ".join(atual + [p])) > largura:
            linhas.append(atual)
            atual = []
        atual.append(p)
    if atual:
        linhas.append(atual)
    return linhas


# ----------------------------------------------------------------------- estilos


def _estilos(w, h, cfg: CfgLegenda):
    base = min(w, h)
    margem = cfg.margem if cfg.margem is not None else (0.08 if w >= h else 0.14)
    if cfg.posicao == "baixo":
        alin, mv = 2, round(h * margem)
    elif cfg.posicao == "topo":
        alin, mv = 8, round(h * 0.10)
    else:
        alin, mv = 5, 0

    def est(nome, tam, bord, alinh, mvert, bold=-1, borda=1, back="&H80000000",
            prim="&H00FFFFFF", sec="&H000000FF", contorno="&H00000000"):
        # BorderStyle 3 (caixa): o libass pinta o fundo com a cor do CONTORNO
        return (f"Style: {nome},{FONTE},{tam},{prim},{sec},{contorno},{back},"
                f"{bold},0,0,0,100,100,0,0,{borda},{bord},2,{alinh},60,60,{mvert},1")

    t_cl, t_dest, t_pop = round(base * 0.048), round(base * 0.068), round(base * 0.11)
    t_tit = round(base * 0.085)
    estilos = [
        est("Classico", t_cl, max(2, t_cl // 14), alin, mv),
        est("Destaque", t_dest, max(3, t_dest // 11), alin, mv),
        est("Pop", t_pop, max(4, t_pop // 12), alin, mv),
        est("Titulo", t_tit, max(3, t_tit // 14), 5, 0, sec="&HFF000000"),
        est("Caixa", round(base * 0.06), 14, 5, 0, borda=3, back="&H99000000",
            sec="&HFF000000", contorno="&H8C000000"),
    ]
    return estilos, dict(classico=t_cl, destaque=t_dest, pop=t_pop, titulo=t_tit,
                         caixa=round(base * 0.06)), (alin, mv)


# ------------------------------------------------------------------- legendas


def _eventos_fala(palavras, fim_limite, w, h, cfg: CfgLegenda):
    """palavras: [(ini, fim, texto)] em tempo absoluto. Devolve [(ini, fim, estilo, texto)]."""
    if not palavras:
        return []
    vertical = h > w
    estilo = cfg.estilo
    cor_dest = _cor(cfg.cor)
    ev = []

    if estilo == "classico":
        largura = 34 if w > h else 24
        for g in _agrupar(palavras, 99, largura * 2, FIM_FRASE):
            txt = " ".join(p[2] for p in g)
            n = max(1, math.ceil(len(txt) / largura))
            lin = textwrap.fill(_esc(txt), width=math.ceil(len(txt) / n) + 3)
            ev.append([g[0][0], g[-1][1] + 0.15, "Classico", lin.replace("\n", r"\N")])

    elif estilo == "destaque":
        max_pal = 3 if vertical else 4
        larg = 18 if vertical else (20 if w == h else 30)
        for g in _agrupar(palavras, max_pal, larg * 2, PAUSA):
            textos = [_esc(p[2]) for p in g]
            for i, p in enumerate(g):
                partes = [
                    (f"{{\\c{cor_dest}&}}{t}{{\\r}}" if j == i else t)
                    for j, t in enumerate(textos)
                ]
                # reconstrói linhas respeitando a largura
                linhas, atual, tam = [], [], 0
                for t_cru, t_fmt in zip(textos, partes):
                    if atual and tam + 1 + len(t_cru) > larg:
                        linhas.append(" ".join(atual))
                        atual, tam = [], 0
                    atual.append(t_fmt)
                    tam += len(t_cru) + (1 if tam else 0)
                linhas.append(" ".join(atual))
                ini = p[0]
                fim = g[i + 1][0] if i + 1 < len(g) else p[1] + 0.25
                ev.append([ini, fim, "Destaque", r"\N".join(linhas)])

    else:  # pop
        for i, p in enumerate(palavras):
            fim = palavras[i + 1][0] if i + 1 < len(palavras) else p[1] + 0.25
            anim = (r"{\fscx60\fscy60\t(0,90,\fscx112\fscy112)\t(90,160,\fscx100\fscy100)"
                    + f"\\c{cor_dest}&" + "}")
            ev.append([p[0], fim, "Pop", anim + _esc(p[2].strip(".,;:!?…\"'"))])

    # sem sobreposição e nunca além do fim da cena
    for i, e in enumerate(ev):
        if i + 1 < len(ev) and e[1] > ev[i + 1][0]:
            e[1] = ev[i + 1][0]
        e[1] = max(e[0] + 0.08, min(e[1], fim_limite))
    return [tuple(e) for e in ev]


# ---------------------------------------------------------------- textos na tela


def _eventos_texto(t0, t1, texto, w, h, tamanhos, cfg: CfgLegenda, com_legendas=False):
    estilo_nome = "Titulo" if texto.estilo == "titulo" else "Caixa"
    tam = tamanhos["titulo" if texto.estilo == "titulo" else "caixa"] * texto.tamanho
    max_chars = max(8, int(w * 0.84 / (tam * 0.52)))
    cru = _esc(texto.texto)
    # linhas equilibradas (evita uma palavra solta na última linha); nunca corta palavras
    n_lin = max(1, math.ceil(len(cru) / max_chars))
    linhas = textwrap.wrap(cru, width=math.ceil(len(cru) / n_lin) + 2,
                           break_long_words=False, break_on_hyphens=False) or [cru]
    corpo_cr = r"\N".join(linhas)

    x = w / 2
    y = {"topo": h * 0.14, "centro": h * 0.5, "baixo": h * 0.80}[texto.posicao]
    if com_legendas and texto.posicao == cfg.posicao:
        # a legenda ocupa a mesma faixa: o texto fica acima/abaixo dela em vez de ficar por cima
        margem = cfg.margem if cfg.margem is not None else (0.08 if w >= h else 0.14)
        y = {"baixo": h * (1 - margem - 0.15), "topo": h * 0.28, "centro": h * 0.36}[texto.posicao]
    cor = f"\\c{_cor(texto.cor)}&" if texto.cor else ""
    fs = f"\\fs{round(tam)}"

    if texto.animacao == "pop":
        tag = (f"{{\\an5\\pos({x:.0f},{y:.0f}){fs}{cor}\\fscx60\\fscy60\\alpha&HFF&"
               f"\\t(0,160,\\fscx108\\fscy108\\alpha&H00&)\\t(160,280,\\fscx100\\fscy100)"
               f"\\fad(0,250)}}")
        corpo = corpo_cr
    elif texto.animacao == "fade":
        tag = f"{{\\an5\\pos({x:.0f},{y:.0f}){fs}{cor}\\fad(350,350)}}"
        corpo = corpo_cr
    elif texto.animacao == "subir":
        tag = (f"{{\\an5\\move({x:.0f},{y + h * 0.05:.0f},{x:.0f},{y:.0f},0,400){fs}{cor}"
               f"\\fad(300,300)}}")
        corpo = corpo_cr
    elif texto.animacao == "digitar":
        total_chars = max(1, sum(len(l) for l in linhas))
        ms_por_char = max(25, min(90, int(1500 / total_chars)))
        k = max(1, ms_por_char // 10)  # centésimos
        tag = f"{{\\an5\\pos({x:.0f},{y:.0f}){fs}{cor}\\fad(0,250)}}"
        corpo = r"\N".join(
            "".join(f"{{\\k{k}}}{c}" for c in linha) for linha in linhas
        )
    else:
        tag = f"{{\\an5\\pos({x:.0f},{y:.0f}){fs}{cor}}}"
        corpo = corpo_cr
    return (t0, t1, estilo_nome, tag + corpo)


# ------------------------------------------------------------------------ saída


def escrever(destino: Path, w: int, h: int, cfg: CfgLegenda, falas, textos, legendas_ativas=True):
    """
    falas : [(palavras_abs, fim_limite)]   palavras_abs = [(ini, fim, texto)] em segundos absolutos
    textos: [(ini_abs, fim_abs, Texto)]
    """
    estilos, tamanhos, _ = _estilos(w, h, cfg)
    linhas = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *estilos, "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    eventos = []
    if legendas_ativas:
        for palavras, fim_limite in falas:
            eventos += _eventos_fala(palavras, fim_limite, w, h, cfg)
    for t0, t1, texto in textos:
        eventos.append(_eventos_texto(t0, t1, texto, w, h, tamanhos, cfg, bool(legendas_ativas and falas)))

    for ini, fim, estilo, txt in sorted(eventos, key=lambda e: e[0]):
        camada = 1 if estilo in ("Titulo", "Caixa") else 0
        linhas.append(f"Dialogue: {camada},{_tempo(ini)},{_tempo(fim)},{estilo},,0,0,0,,{txt}")
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return len(eventos)
