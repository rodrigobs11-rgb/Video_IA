"""Transições entre cenas (mapeadas para o filtro xfade do FFmpeg)."""

# nome no roteiro -> nome do xfade
TRANSICOES = {
    "corte": "fade",          # corte seco (fade quase instantâneo)
    "fade": "fade",
    "escurecer": "fadeblack",
    "clarear": "fadewhite",
    "dissolver": "dissolve",
    "deslizar_esq": "slideleft",
    "deslizar_dir": "slideright",
    "deslizar_cima": "slideup",
    "deslizar_baixo": "slidedown",
    "cortina": "wipeleft",
    "circulo": "circleopen",
    "zoom": "zoomin",
    "pixelar": "pixelize",
    "radial": "radial",
    "fatias": "hlslice",
}

DURACAO_CORTE = 0.04  # duração usada para o "corte"


def validar(nome: str, onde: str = "") -> str:
    n = str(nome).lower()
    if n not in TRANSICOES:
        raise ValueError(
            f"{onde}transição '{nome}' não existe. Use: {', '.join(TRANSICOES)}"
        )
    return n
