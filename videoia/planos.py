"""Onde cortar entre os `planos` de uma cena: nos limites da fala, não em partes iguais.

Com N imagens extras a cena tem N cortes. Cada corte cai no começo de uma palavra, escolhida assim:
  - se o plano tem `em: palavra`, na primeira vez que essa palavra é dita depois do corte anterior;
  - senão, no limite de frase (depois de . ! ? …) ou de oração (depois de , ; :) mais perto do ponto proporcional
    da fala (1/(N+1), 2/(N+1)...), com preferência por fim de frase;
  - sem pontuação que sirva, no começo da palavra mais perto, evitando separar um artigo ou preposição do que vem
    depois ("o | corpo");
  - sem palavras (cena sem fala), no ponto proporcional.
Os tempos das palavras são os reais do edge-tts ou, nas outras vozes e nas gravações, estimados: o corte pode errar
por alguns décimos de segundo.
"""
import re


FIM_FRASE = (".", "!", "?", "…")
FIM_ORACAO = (",", ";", ":")
PENALIDADE_ORACAO = 0.6        # s: vírgula só ganha de um fim de frase que esteja mais de 0,6 s mais longe
PENALIDADE_PALAVRA = 1.2       # s: corte no meio de uma oração (sem pontuação): último recurso
LIGACAO = {"o", "a", "os", "as", "um", "uma", "de", "do", "da", "dos", "das", "no", "na", "em", "por", "para", "com",
           "que", "se", "e", "ou", "ao", "à", "seu", "sua", "meu", "minha"}      # cortar logo depois delas separa a frase
ESPACO_MIN = 0.8               # s entre dois cortes
RESPIRO_FIM = 0.5              # s mínimos da última imagem


def _limpa(p: str) -> str:
    return re.sub(r"[^\w]", "", str(p).lower(), flags=re.UNICODE)


def cortes(palavras, n: int, lead: float, antes: float, dur_clipe: float, em=None) -> tuple[list[float], list[str]]:
    """(tempos dos N cortes em segundos DESDE O INÍCIO DO CLIPE, avisos).

    `palavras` = [(inicio, fim, texto)] relativos ao começo da fala; `lead` = silêncio antes da fala na cena;
    `antes` = margem de transição que o clipe tem antes da cena. `em` = palavras-âncora ("" = automático)."""
    avisos = []
    em = list(em or []) + [""] * n
    base = antes + lead
    if not palavras:
        return [dur_clipe * (k + 1) / (n + 1) for k in range(n)], avisos
    ini_fala, fim_fala = palavras[0][0], palavras[-1][1]
    cands = []                                   # (indice da palavra, tempo, custo base)
    for j in range(1, len(palavras)):
        ant = palavras[j - 1][2]
        if ant.endswith(FIM_FRASE):
            cands.append((j, palavras[j][0], 0.0))
        elif ant.endswith(FIM_ORACAO):
            cands.append((j, palavras[j][0], PENALIDADE_ORACAO))
        else:
            cands.append((j, palavras[j][0], PENALIDADE_PALAVRA + (1.0 if _limpa(ant) in LIGACAO else 0.0)))
    saida, ultimo = [], 0.0
    prox = 0                                     # primeira palavra ainda livre (para a âncora)
    for k in range(n):
        alvo = base + ini_fala + (fim_fala - ini_fala) * (k + 1) / (n + 1)
        t = None
        if em[k]:
            ancora = _limpa(em[k])
            for j in range(prox, len(palavras)):
                if _limpa(palavras[j][2]) == ancora and base + palavras[j][0] > ultimo + ESPACO_MIN:
                    t, prox = base + palavras[j][0], j + 1
                    break
            if t is None:
                avisos.append(f"plano {k + 1}: a palavra “{em[k]}” não aparece na fala depois do corte anterior; usei o ponto automático")
        if t is None:
            validos = [(abs(base + tj - alvo) + pen, j, base + tj) for j, tj, pen in cands
                       if j >= prox and base + tj > ultimo + ESPACO_MIN]
            if validos:
                _, j, t = min(validos)
                prox = j
            else:
                t = alvo
        t = min(max(t, ultimo + ESPACO_MIN if saida else 0.3), dur_clipe - RESPIRO_FIM * (n - k))
        saida.append(t)
        ultimo = t
    # sem espaço (cena muito curta): volta para partes iguais, que sempre cabe
    if any(b <= a for a, b in zip([0.0] + saida, saida)) or saida[-1] >= dur_clipe:
        avisos.append("cena curta demais para cortes na fala; dividi o tempo em partes iguais")
        return [dur_clipe * (k + 1) / (n + 1) for k in range(n)], avisos
    return saida, avisos
