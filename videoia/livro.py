"""Roteiro inteligente (100% offline): livro ou capítulo -> cenas, storyboard e prompts.

Não usa IA generativa: são heurísticas de texto em português (capítulos, frases, diálogos,
humor por palavras-chave, local e clima). O resultado é um ponto de partida para você
revisar no editor, não um roteiro final.
"""
import html
import re
import shutil
import subprocess
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

EXT_TEXTO = (".txt", ".md", ".docx", ".epub", ".pdf")
PALAVRAS_POR_SEGUNDO = 2.6          # mesma estimativa usada pelo editor
LIMITE_ARQUIVO = 60 * 1024 * 1024   # entrada (bytes) e total descompactado de docx/epub


# --------------------------------------------------------------------------- leitura
def _decodificar(b: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", errors="replace")


def _zip_seguro(caminho: Path) -> zipfile.ZipFile:
    z = zipfile.ZipFile(caminho)
    if sum(i.file_size for i in z.infolist()) > LIMITE_ARQUIVO * 3:
        raise ValueError("Arquivo compactado grande demais.")
    return z


def _ler_docx(caminho: Path) -> str:
    with _zip_seguro(caminho) as z:
        try:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        except KeyError:
            raise ValueError("Este .docx não tem texto legível (word/document.xml ausente).") from None
    paragrafos = []
    for p in xml.split("</w:p>"):
        p = re.sub(r"<w:tab\s*/>", "\t", p)
        p = re.sub(r"<w:br\s*/>", "\n", p)
        partes = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", p, re.S)
        # parágrafos de estilo "Heading" viram títulos markdown
        titulo = re.search(r'<w:pStyle w:val="(?:Heading|Titulo|Título)[^"]*"', p)
        txt = html.unescape("".join(partes)).strip()
        if txt:
            paragrafos.append(("# " + txt) if titulo else txt)
    return "\n\n".join(paragrafos)


def _html_para_texto(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", "", h)
    h = re.sub(r"(?is)<h[1-3][^>]*>(.*?)</h[1-3]>",
               lambda m: "\n\n# " + re.sub(r"<[^>]+>", "", m.group(1)).strip() + "\n\n", h)
    h = re.sub(r"(?i)</(p|div|li|blockquote|h[4-6])>|<br\s*/?>", "\n\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    return html.unescape(h)


def _ler_epub(caminho: Path) -> str:
    with _zip_seguro(caminho) as z:
        nomes = set(z.namelist())
        try:
            cont = z.read("META-INF/container.xml").decode("utf-8", errors="replace")
            opf_nome = re.search(r'full-path="([^"]+)"', cont).group(1)
            opf = z.read(opf_nome).decode("utf-8", errors="replace")
            base = opf_nome.rsplit("/", 1)[0] + "/" if "/" in opf_nome else ""
            itens = {}
            for tag in re.findall(r"<item\b[^>]*>", opf):
                i = re.search(r'\bid="([^"]+)"', tag)
                hr = re.search(r'\bhref="([^"]+)"', tag)
                if i and hr:
                    itens[i.group(1)] = hr.group(1)
            ordem = [itens[r] for r in re.findall(r'<itemref\b[^>]*\bidref="([^"]+)"', opf) if r in itens]
            ordem = [base + o for o in ordem]
        except (KeyError, AttributeError):
            ordem = sorted(n for n in nomes if n.lower().endswith((".xhtml", ".html", ".htm")))
        blocos = []
        for n in ordem:
            n = re.sub(r"%20", " ", n)
            if n in nomes and n.lower().endswith((".xhtml", ".html", ".htm")):
                blocos.append(_html_para_texto(z.read(n).decode("utf-8", errors="replace")))
    if not blocos:
        raise ValueError("Não encontrei texto neste .epub.")
    return "\n\n".join(blocos)


def _ler_pdf(caminho: Path) -> str:
    if not shutil.which("pdftotext"):
        raise ValueError("Para ler PDF é preciso o programa pdftotext (pacote poppler-utils). "
                         "Ou converta o arquivo para .txt / .docx / .epub.")
    r = subprocess.run(["pdftotext", "-enc", "UTF-8", str(caminho), "-"], capture_output=True, timeout=180)
    if r.returncode != 0:
        raise ValueError("Não consegui extrair o texto do PDF (ele pode ser só imagens digitalizadas).")
    return r.stdout.decode("utf-8", errors="replace")


def ler_texto(caminho) -> str:
    """Lê .txt, .md, .docx, .epub ou .pdf e devolve o texto bruto."""
    caminho = Path(caminho)
    if not caminho.is_file():
        raise ValueError(f"Arquivo não encontrado: {caminho}")
    if caminho.stat().st_size > LIMITE_ARQUIVO:
        raise ValueError("Arquivo grande demais (limite de 60 MB).")
    ext = caminho.suffix.lower()
    if ext not in EXT_TEXTO:
        raise ValueError(f"Formato não suportado ({ext}). Use: {', '.join(EXT_TEXTO)}.")
    if ext in (".txt", ".md"):
        return _decodificar(caminho.read_bytes())
    try:
        if ext == ".docx":
            return _ler_docx(caminho)
        if ext == ".epub":
            return _ler_epub(caminho)
        return _ler_pdf(caminho)
    except zipfile.BadZipFile:
        raise ValueError(f"{caminho.name} não parece um arquivo {ext} válido.") from None


# --------------------------------------------------------------------------- capítulos
_NUM = (r"[0-9]{1,4}|[ivxlcdm]{1,8}|um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|"
        r"quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|primeiro|segundo|terceiro|quarto|quinto|"
        r"sexto|s[eé]timo|oitavo|nono|d[eé]cimo|one|two|three|four|five|six|seven|eight|nine|ten|first|second|third")
_CAP = re.compile(rf"^(cap[ií]tulo|cap\.|chapter)\s+({_NUM})\b[\s.:\-–—]*(.*)$", re.I)
_ESPECIAL = re.compile(r"^(pr[óo]logo|ep[íi]logo|pref[áa]cio|introdu[çc][ãa]o|prel[úu]dio|pos[- ]?f[áa]cio)\b[\s.:\-–—]*(.*)$", re.I)
_MD = re.compile(r"^#{1,3}\s+(\S.*)$")
_NUMERAL = re.compile(r"^([0-9]{1,3}|[IVXLCDM]{1,7})\.?$")
_DIALOGO = re.compile(r"^\s*[—–]|^\s*-\s+\S")


@dataclass
class Capitulo:
    indice: int
    titulo: str
    texto: str
    palavras: int = 0


def _titulo_cabecalho(linha: str):
    """(é_cabecalho, título_ou_None, só_rótulo) para uma linha curta."""
    s = linha.strip()
    if not s or len(s) > 80:
        return False, None, False
    m = _MD.match(s)
    if m:
        t = m.group(1).strip(); c2 = _CAP.match(t) or _ESPECIAL.match(t)
        return True, t, bool(c2 and not c2.groups()[-1].strip())
    m = _CAP.match(s)
    if m:
        resto = m.group(3).strip()
        rotulo = f"{m.group(1).capitalize().rstrip('.')} {m.group(2)}".replace("Cap ", "Capítulo ")
        return True, (f"{rotulo} — {resto}" if resto else rotulo), not resto
    m = _ESPECIAL.match(s)
    if m and len(s) <= 40:
        resto = m.group(2).strip()
        return True, (f"{m.group(1).capitalize()} — {resto}" if resto else m.group(1).capitalize()), not resto
    return False, None, False


_FIM_DE_FRASE = re.compile(r'[.!?…:;,"”»)\]]\s*$')


def _chave_pagina(s: str) -> str:
    return re.sub(r"\d+", "#", s.strip().lower())


def _limpar_paginas(linhas: list[str]) -> list[str]:
    """Tira cabeçalhos/rodapés de página que o PDF repete ("Dom Casmurro — 23", "Página 5", "- 7 -") e
    reúne a frase que atravessa a quebra de página. Só remove linhas curtas, sem pontuação final, que se
    repetem 4+ vezes a intervalos regulares e longos (uma por página): uma frase de efeito repetida fica."""
    pos: dict[str, list[int]] = {}
    nao_vazias = 0
    for l in linhas:
        t = l.strip()
        if t:
            if len(t) <= 60 and not _FIM_DE_FRASE.search(t):
                pos.setdefault(_chave_pagina(t), []).append(nao_vazias)
            nao_vazias += 1

    def regular(v: list[int]) -> bool:
        """Um por página: poucas ocorrências, afastadas e a intervalos parecidos."""
        if len(v) < 4:
            return False
        g = [b - a for a, b in zip(v, v[1:])]
        mediana = sorted(g)[len(g) // 2]
        return min(g) >= 6 and max(g) <= 3 * mediana

    chaves = {k for k, v in pos.items() if regular(v)}

    def cabecalho(t: str) -> bool:
        if not t or len(t) > 60 or _FIM_DE_FRASE.search(t) or _NUMERAL.match(t) or _titulo_cabecalho(t)[0]:
            return False
        return _chave_pagina(t) in chaves

    if not chaves or sum(len(pos[k]) for k in chaves) > nao_vazias * 0.2:
        return linhas
    saida, removeu = [], False
    for l in linhas:
        if cabecalho(l.strip()):
            removeu = True
            saida.append("\x00")                          # marca: aqui havia um cabeçalho de página
        else:
            saida.append(l)
    if not removeu:
        return linhas
    # a frase que continua depois da quebra de página volta a ser um parágrafo só
    res, i, n = [], 0, len(saida)
    while i < n:
        if saida[i] != "\x00":
            res.append(saida[i]); i += 1; continue
        j = i
        while j < n and (saida[j] == "\x00" or not saida[j].strip()):
            j += 1
        ant = next((x for x in reversed(res) if x.strip()), "")
        prox = saida[j].strip() if j < n else ""
        if ant and prox and not _FIM_DE_FRASE.search(ant.strip()) and prox[:1].islower():
            while res and not res[-1].strip():
                res.pop()
        else:
            res.append("")
        i = j
    return res


def normalizar(texto: str, desfazer_hifen: bool = False):
    """Junta linhas quebradas em parágrafos. Devolve lista de ('t', texto) e ('h', título)."""
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n\n").replace("\u00a0", " ")
    linhas = _limpar_paginas(texto.split("\n"))
    itens, atual = [], []

    def fechar():
        if atual:
            itens.append(("t", re.sub(r"[ \t]+", " ", " ".join(atual)).strip()))
            atual.clear()

    i, n = 0, len(linhas)
    while i < n:
        bruta = linhas[i]; s = bruta.strip()
        if not s:
            fechar(); i += 1; continue
        cab, titulo, rotulo = _titulo_cabecalho(s)
        antes_vazia = i == 0 or not linhas[i - 1].strip()
        depois_vazia = i + 1 >= n or not linhas[i + 1].strip()
        if not cab and antes_vazia and depois_vazia and _NUMERAL.match(s):
            cab, titulo, rotulo = True, f"Capítulo {s.rstrip('.')}", True   # numeral solto (candidato)
            itens_extra = "numeral"
        else:
            itens_extra = None
        if cab:
            fechar()
            if rotulo:                                     # "Capítulo 1" + linha curta (talvez após 1 linha em branco) = título
                j = i + 1
                if j < n and not linhas[j].strip():
                    j += 1
                prox = linhas[j].strip() if j < n else ""
                if prox and len(prox) <= 60 and not re.search(r"[.!?…,;:]$", prox) and not _DIALOGO.match(prox) \
                        and not _titulo_cabecalho(prox)[0] and not _NUMERAL.match(prox) \
                        and (j + 1 >= n or not linhas[j + 1].strip() or len(prox) <= 30):
                    titulo = f"{titulo} — {prox}"; i = j
            itens.append(("h", titulo) if itens_extra is None else ("n", titulo + "\x00" + s))
            i += 1; continue
        if _DIALOGO.match(bruta) and atual:                # cada fala começa um parágrafo
            fechar()
        if atual and desfazer_hifen and atual[-1].endswith("-") and atual[-1][-2:-1].isalpha() and s[:1].islower():
            atual[-1] = atual[-1][:-1] + s
        else:
            atual.append(s)
        i += 1
    fechar()
    # numerais soltos muito próximos entre si (poucas centenas de palavras) são números de página, não capítulos
    pos, acum = [], 0
    for t, x in itens:
        if t == "n":
            pos.append(acum)
        elif t == "t":
            acum += _palavras(x)
    if len(pos) >= 5 and sorted(b - a for a, b in zip(pos, pos[1:]))[len(pos) // 2] < 600:
        itens = [(t, x) for t, x in itens if t != "n"]
    # numerais soltos só valem como capítulos se houver pelo menos 2
    if sum(1 for t, _ in itens if t == "n") < 2:
        itens = [("t", x.split("\x00")[1]) if t == "n" else (t, x) for t, x in itens]
    else:
        itens = [("h", x.split("\x00")[0]) if t == "n" else (t, x) for t, x in itens]
    return itens


def _palavras(t: str) -> int:
    return len(re.findall(r"\S+", t))


def detectar_capitulos(texto: str, desfazer_hifen: bool = False) -> list[Capitulo]:
    """Divide o texto em capítulos pelos cabeçalhos (Capítulo N, Prólogo, # Título, numerais soltos)."""
    itens = normalizar(texto, desfazer_hifen)
    caps, titulo, paragrafos = [], None, []

    def fechar():
        corpo = "\n\n".join(paragrafos).strip()
        if corpo or titulo:
            caps.append((titulo, corpo))

    for tipo, valor in itens:
        if tipo == "h":
            if titulo is not None or paragrafos:
                fechar()
            titulo, paragrafos = valor, []
        else:
            paragrafos.append(valor)
    fechar()
    saida = []
    for titulo, corpo in caps:
        p = _palavras(corpo)
        if titulo is None:
            if p < 150 and len(caps) > 1:            # folha de rosto, dedicatória...
                continue
            titulo = "Abertura" if len(caps) > 1 else "Texto"
        if p == 0:
            continue
        saida.append(Capitulo(len(saida) + 1, titulo, corpo, p))
    if not saida:
        raise ValueError("Não encontrei texto para importar.")
    return saida


# --------------------------------------------------------------------------- frases e cenas
_ABREV = r"(?:Sr|Sra|Srta|Dr|Dra|Prof|Profa|Exmo|Exma|etc|ex|cf|pág|págs|av|nº|Sta|St|vs|Mr|Mrs|Ms)"
_FIM_FRASE = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…][\"”»']))\s+(?=[\"“«'(—–-]?\s?[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ0-9])")


_ASPAS = re.compile(r'"([^"\n]{2,700})"|“([^“”\n]{2,700})”|«([^«»\n]{2,700})»')


def _aspas_equilibradas(t: str) -> bool:
    return t.count('"') % 2 == 0 and t.count("“") == t.count("”") and t.count("«") == t.count("»")


def frases(par: str) -> list[str]:
    t = re.sub(rf"\b({_ABREV})\.", lambda m: m.group(1) + "\u0001", par)
    t = re.sub(r"(\d)\.(\d)", "\\1\u0001\\2", t)
    if _aspas_equilibradas(t):                    # "Viu? Eu vi." é uma fala só: não corta por dentro
        t = _ASPAS.sub(lambda m: re.sub(r"(?<=[.!?…])(\s+)", lambda e: "\u0002" * len(e.group(1)), m.group(0)), t)
    partes = _FIM_FRASE.split(t)
    return [p.replace("\u0001", ".").replace("\u0002", " ").strip() for p in partes if p.strip()]


def _quebrar_longa(f: str, maximo: int) -> list[str]:
    if _palavras(f) <= maximo:
        return [f]
    pedacos, atual = [], []
    for trecho in re.split(r"(?<=[;:,])\s+", f):
        if atual and _palavras(" ".join(atual + [trecho])) > maximo:
            pedacos.append(" ".join(atual)); atual = []
        atual.append(trecho)
    if atual:
        pedacos.append(" ".join(atual))
    final = []
    for p in pedacos:                                       # trecho sem pontuação: corta por palavras
        pal = p.split()
        while len(pal) > maximo:
            final.append(" ".join(pal[:maximo])); pal = pal[maximo:]
        if pal:
            final.append(" ".join(pal))
    return final


def limpar_narracao(t: str) -> str:
    """Tira marcas de formatação e travessões de diálogo, que atrapalham a leitura em voz alta."""
    t = re.sub(r"\[\d+\]|\(\d+\)", "", t)                   # notas de rodapé
    t = re.sub(r"[*_`#~]+", "", t)
    t = re.sub(r"(^|(?<=[.!?…]\s))\s*[—–-]\s+", r"\1", t)   # travessão que abre uma fala
    t = re.sub(r"\s+[—–]\s+", ", ", t)                      # incisos: "— disse ela —"
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r"\s+([,.!?;:])", r"\1", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def separar_cenas(texto: str, palavras: int = 45, limpar: bool = True) -> list[str]:
    """Agrupa frases em cenas de ~`palavras` palavras, preferindo cortar no fim de parágrafos."""
    palavras = max(10, int(palavras))
    minimo, maximo = max(10, int(palavras * 0.45)), int(palavras * 1.7)
    cenas, atual, n = [], [], 0

    def fechar():
        nonlocal atual, n
        if atual:
            cenas.append(" ".join(atual)); atual, n = [], 0

    for par in re.split(r"\n{2,}", texto):
        if not par.strip():
            continue
        for f in frases(par):
            for parte in _quebrar_longa(f, maximo):
                w = _palavras(parte)
                if atual and n + w > maximo:
                    fechar()
                atual.append(parte); n += w
                if n >= palavras:
                    fechar()
        if n >= palavras * 0.6:                             # fim de parágrafo: bom lugar para cortar
            fechar()
    fechar()
    if len(cenas) > 1 and _palavras(cenas[-1]) < minimo and _palavras(cenas[-2]) + _palavras(cenas[-1]) <= maximo * 1.3:
        ultima = cenas.pop()
        cenas[-1] = cenas[-1] + " " + ultima
    return [limpar_narracao(c) if limpar else c for c in cenas if c.strip()]


# --------------------------------------------------------------------------- análise da cena
def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()


HUMORES = {
    "tenso": r"medo|terror|escur|sombr|grit|sangue|mort[eo]|perig|ameac|fug[ia]|corr(?:eu|er|ia|endo)|trem(?:eu|er|ia)|suspeit|"
             r"pavor|assust|sussurr|armadilh|angusti|desesper|socorro|ofeg|pânico|panico",
    "epico": r"batalh|guerr|exercit|rei\b|reino|espada|gloria|heroi|imperio|vitoria|lutar|luta\b|dragao|conquist|honra|lenda|"
             r"tempestade|trovao|muralha|cavaleir",
    "alegre": r"ri(?:u|am|so)\b|risad|sorri|festa|feliz|alegr|danc|abrac|brincad|brincar|gargalh|comemor|divert|cant(?:ou|ar|ava)",
    "inspirador": r"esperanc|sonho|sonhar|futuro|acredit|superar|amanhec|\bluz\b|recomec|confianc|perseveran|transform|"
                  r"descobr|aprend|renasc|coragem|farol",
    "calmo": r"\bpa[zs]\b|calm|suave|\bvento\b|brisa|serena|tranquil|quiet|silenc|lent[oa]|manso|descans|dormi|sossego|ondas",
}
_HUMORES_RE = {k: re.compile(r"\b(?:" + v + ")") for k, v in HUMORES.items()}

LOCAIS = [
    (r"floresta|\bmata\b|bosque|selva", "floresta densa"),
    (r"praia|litoral", "praia ao fundo"),
    (r"\bmar\b|oceano|ondas|navio|barco|veleiro", "mar aberto"),
    (r"montanha|serra\b|penhasco|\bpico\b", "montanhas"),
    (r"deserto|dunas", "deserto"),
    (r"\brio\b|cachoeira|\blago\b|lagoa", "rio e vegetação"),
    (r"cidade|metro\b|avenida|arranha", "cidade"),
    (r"\brua\b|calcada|esquina|\bbeco\b", "rua"),
    (r"quarto|\bcama\b|travesseiro", "quarto"),
    (r"cozinha|fogao|panela", "cozinha"),
    (r"\bsala\b|\bsofa\b|poltrona", "interior de uma sala"),
    (r"castelo|muralha|\btrono\b", "castelo medieval"),
    (r"farol", "farol de pedra à beira-mar"),
    (r"igreja|catedral|templo|altar", "interior de igreja antiga"),
    (r"escola|sala de aula|colegio", "escola"),
    (r"taverna|estalagem", "taverna rústica"),
    (r"estrada|caminho|trilha|\bponte\b", "estrada"),
    (r"\bcampo\b|fazenda|plantacao|pasto|\broca\b", "campo aberto"),
    (r"biblioteca", "biblioteca"),
    (r"hospital|enfermaria", "hospital"),
    (r"espaco sideral|\bnave\b|planeta", "espaço sideral"),
    (r"caverna|gruta|tunel", "caverna"),
    (r"\bporto\b|\bcais\b", "porto"),
    (r"mercado|\bfeira\b|\bpraca\b", "praça de mercado"),
    (r"\bcasa\b|\blar\b|varanda|jardim", "casa e jardim"),
]
CLIMAS = [
    (r"amanhec|alvorada|madrugada|\bmanha\b", "luz dourada do amanhecer"),
    (r"entardec|poente|por do sol|crepusculo|\btarde\b", "luz quente do entardecer"),
    (r"\bnoite\b|escuro|\blua\b|luar|estrelas|meia-noite", "noite, luz do luar"),
    (r"chuva|tempestade|trovao|relampago", "chuva e céu carregado"),
    (r"\bneve\b|inverno|\bgelo\b", "neve e frio"),
    (r"nevoa|neblina|bruma", "névoa densa"),
    (r"meio-dia|sol forte|\bcalor\b|verao", "sol forte de verão"),
]
EFEITOS_ACAO = [
    ("trovao", r"trovao|trovej|relampago"),
    ("explosao", r"explo|estrondo|detona"),
    ("impacto", r"golpe|\bsoco\b|\bqueda\b|\bcaiu\b|bateu|batida|desabou|colidiu"),
    ("vidro", r"vidro|\bjanela\b.*(?:quebr|estilha)|estilha|espelho.*quebr"),
    ("porta", r"\bporta\b|rangeu|rangendo|rangido"),
    ("click", r"fechadura|trinco|\bchave\b|clique|\btecla\b|interruptor|gaveta"),
    ("passos", r"passos|caminhou|andou|subiu\b.*(?:escada|degrau)|degraus"),
    ("sino", r"\bsino\b|badalou|badalad"),
    ("whoosh", r"\bvento\b|correu|disparou|\bvoou\b|saltou|arremess|lancou"),
    ("ding", r"campainha|telefone|celular|alarme"),
    ("sucesso", r"venceu|conseguiu|ganhou|triunf|solucion"),
    ("hit", r"de repente|subitamente|surpres|inesperad|sobressalt"),
]
ATMOSFERA = {
    "tenso": "atmosfera tensa, sombras marcadas",
    "epico": "composição épica, grande escala",
    "alegre": "cores vibrantes, atmosfera alegre",
    "inspirador": "luz esperançosa, atmosfera inspiradora",
    "calmo": "atmosfera serena, tons suaves",
}
_NAO_NOMES = set("""A O As Os Um Uma Mas E Ou Se Que Quando Como Porque Depois Então Entao Ainda Já Ja Nada Tudo Ele Ela Eles Elas Eu Tu
Você Voce Nós Nos Meu Minha Seu Sua Isso Isto Aquilo Aqui Ali Lá La Hoje Ontem Amanhã Amanha Sim Não Nao Dona Dom Senhor Senhora
Seu Rei Rainha Doutor Doutora Professor Professora Capitão Capitao Janeiro Fevereiro Março Marco Abril Maio Junho Julho Agosto
Setembro Outubro Novembro Dezembro Segunda Terça Terca Quarta Quinta Sexta Sábado Sabado Domingo Deus Brasil Portugal Capítulo
Capitulo Pai Mãe Mae Tio Tia Vovó Vovô Para Por Com Sem Sobre Entre Até Ate Mesmo Mesma Todo Toda Todos Todas Cada Outro Outra
Nem Pois Porém Porem Contudo Então Logo Talvez Também Tambem Só So Era Foi Havia Estava Disse Perguntou Respondeu""".split())
_NOME_RE = re.compile(r"\b([A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]{2,})\b")


def humor_da(texto: str, anterior: str | None = None) -> str:
    t = _sem_acento(texto)
    pontos = {k: len(r.findall(t)) for k, r in _HUMORES_RE.items()}
    melhor = max(pontos, key=lambda k: (pontos[k], k == anterior))
    return melhor if pontos[melhor] > 0 else (anterior or "calmo")


def _primeiro(tabela, texto: str):
    t = _sem_acento(texto); achado = None
    for padrao, desc in tabela:
        m = re.search(padrao, t)
        if m and (achado is None or m.start() < achado[0]):
            achado = (m.start(), desc)
    return achado[1] if achado else None


def detectar_personagens(texto: str, maximo: int = 8) -> list[str]:
    """Nomes próprios: palavras com inicial maiúscula no meio da frase (peso 2) ou no começo
    da frase quando a palavra nunca aparece em minúscula no texto (peso 1)."""
    meio, inicio = Counter(), Counter()
    minusculas = set(re.findall(r"\b[a-záéíóúâêôãõç]{3,}\b", texto))
    for par in re.split(r"\n{2,}", texto):
        for f in frases(par):
            f = re.sub(r"^[\"“«'(—–-]\s*", "", f.strip())
            for m in _NOME_RE.finditer(f):
                nome = m.group(1)
                if nome in _NAO_NOMES:
                    continue
                if m.start() > 0:
                    meio[nome] += 1
                elif nome.lower() not in minusculas:
                    inicio[nome] += 1
    pontos = {n: meio[n] * 2 + inicio[n] for n in set(meio) | set(inicio)}
    return [n for n, p in sorted(pontos.items(), key=lambda x: (-x[1], x[0])) if p >= 3][:maximo]


def _sem_dialogo(t: str) -> str:
    """Texto sem as falas (aspas ou travessão), para descrever só a cena."""
    t = re.sub(r"[\"“«][^\"”»]*[\"”»]", " ", t)
    manter = [f for f in frases(t) if not re.match(r"^\s*[—–]|^\s*-\s+\S", f)]
    return re.sub(r"\s+", " ", " ".join(manter)).strip()


def _resumo_acao(t: str, limite: int = 120) -> str:
    desc = [f for f in frases(_sem_dialogo(t)) if _palavras(f) >= 5] or frases(t)
    base = (desc[0] if desc else t).strip().rstrip(".!?…;:, ")
    if len(base) > limite:
        base = base[:limite].rsplit(" ", 1)[0].rstrip(",;: ")
    return base


@dataclass
class AnaliseCena:
    humor: str = "calmo"
    local: str | None = None
    clima: str | None = None
    personagens: list = field(default_factory=list)
    dialogo: float = 0.0
    plano: str = "plano médio"
    camera: str | None = None
    sfx: str | None = None
    ambiente: str | None = None     # som ambiente sugerido (chuva, mar, floresta...)
    interior: bool = False          # cena em ambiente fechado (o ambiente externo deve parar)
    prompt: str = ""


AMBIENTES_SOM = [   # (padrão no texto sem acento, ambiente) — o primeiro que casar vence
    (r"chuva|chuvisc|tempestade|temporal|goteira", "chuva"),
    (r"fogueira|lareira|\bfogo\b|chamas|crepit", "fogo"),
    (r"\bmar\b|oceano|ondas|praia|\bcais\b|\bporto\b|\bfarol\b|navio|\bbarco\b|litoral", "mar"),
    (r"floresta|\bmata\b|bosque|selva|passaros|pássaros|\blago\b|\brio\b|cachoeira", "floresta"),
    (r"\bcidade\b|avenida|\brua\b|transito|metro\b|buzina|multidao|\bpraca\b|\bfeira\b|mercado", "cidade"),
    (r"\bnoite\b|luar|grilos|madrugada|escuridao|meia-noite", "noite"),
    (r"\bvento\b|ventania|brisa|rajada|montanha|deserto|penhasco", "vento"),
]
_INTERIOR = re.compile(r"quarto|cozinha|\bsala\b|igreja|escola|biblioteca|hospital|caverna|taverna|\bcasa\b|dentro de|interior")


def _ambiente_da(foco_sem_acento: str, a) -> tuple[str | None, bool]:
    """Ambiente sonoro sugerido pelo texto e se a cena é interna (para cortar o som de fora)."""
    interno = bool(_INTERIOR.search(foco_sem_acento)) and not re.search(r"chuva|tempestade|fogueira|lareira", foco_sem_acento)
    for padrao, nome in AMBIENTES_SOM:
        if re.search(padrao, foco_sem_acento):
            return (None if interno and nome not in ("fogo", "chuva") else nome), interno
    return None, interno


def analisar_cena(texto: str, humor_anterior: str | None = None, nomes: list[str] | None = None,
                  descricoes: dict | None = None) -> AnaliseCena:
    a = AnaliseCena()
    a.humor = humor_da(texto, humor_anterior)
    sem = _sem_dialogo(texto)
    a.dialogo = max(0.0, 1 - (_palavras(sem) / max(1, _palavras(re.sub(r'^\s*[—–-]\s*', '', texto)))))
    foco = sem or limpar_narracao(texto)
    # clima só das duas primeiras frases (o resto costuma ser lembrança/comparação); local pode vir de toda a cena
    topo = " ".join(frases(foco)[:2]) or foco
    a.local, a.clima = _primeiro(LOCAIS, topo) or _primeiro(LOCAIS, foco), _primeiro(CLIMAS, topo)
    a.personagens = [n for n in (nomes or []) if re.search(rf"\b{re.escape(n)}\b", texto)]
    a.sfx = next((nome for nome, padrao in EFEITOS_ACAO if re.search(padrao, _sem_acento(foco))), None)
    a.ambiente, a.interior = _ambiente_da(_sem_acento(foco), a)
    a.camera = {"tenso": "zoom_in", "epico": "zoom_out"}.get(a.humor)
    if a.dialogo > 0.5:
        a.plano = "close-up expressivo"
    elif len(a.personagens) >= 2:
        a.plano = "plano médio com personagens"
    elif not a.personagens and a.local:
        a.plano = "plano aberto, paisagem"
    acao = _resumo_acao(texto) if sem else _resumo_acao(limpar_narracao(texto))
    quem = []
    for n in a.personagens:                                  # descrição fixa mantém o personagem coerente
        desc = (descricoes or {}).get(n)
        rotulo = f"{n} ({desc})" if desc else n
        if re.search(rf"\b{re.escape(n)}\b", acao):
            acao = re.sub(rf"\b{re.escape(n)}\b", rotulo, acao, count=1)
        elif desc:
            quem.append(rotulo)
    partes = [acao, ", ".join(quem) if quem else None, a.local, a.clima, a.plano, ATMOSFERA[a.humor]]
    a.prompt = ", ".join(p for p in partes if p)
    return a


# --------------------------------------------------------------------------- falas dos personagens
# verbo de fala -> emoção sugerida (None = neutra)
_VERBOS_FALA = {
    "disse": None, "falou": None, "perguntou": None, "respondeu": None, "replicou": None, "retrucou": None,
    "completou": None, "acrescentou": None, "indagou": None, "ordenou": None, "pediu": None, "explicou": None,
    "comentou": None, "anunciou": None, "avisou": None, "contou": None, "insistiu": None, "continuou": None,
    "concluiu": None, "declarou": None, "observou": None, "confessou": None, "lembrou": None,
    "gritou": "raiva", "berrou": "raiva", "rosnou": "raiva", "bradou": "raiva", "resmungou": "raiva",
    "sussurrou": "sussurro", "murmurou": "sussurro", "cochichou": "sussurro",
    "exclamou": "surpresa", "riu": "alegre", "sorriu": "alegre",
    "suspirou": "triste", "chorou": "triste", "gemeu": "triste",
    "gaguejou": "medo", "implorou": "medo", "suplicou": "medo",
}
_VERBOS_RE = "|".join(sorted(_VERBOS_FALA, key=len, reverse=True))
_VERBO = re.compile(rf"\b({_VERBOS_RE})\b", re.I)
_NOME_APOS_VERBO = re.compile(rf"(?i:\b(?:{_VERBOS_RE})\b)\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]{{2,}})")
_ABRE_FALA = re.compile(r"^\s*[—–]\s*")
_DOIS_PONTOS_FALA = re.compile(r":\s*[—–]\s*")
_INCISO = re.compile(r"\s[—–]\s")


_GEN_F = re.compile(r"\b(?:mulher|menina|garota|senhora|moca|dona|rainha|princesa|bruxa|velha|mae|irma|filha|feminin[oa]|"
                    r"atriz|professora|medica|enfermeira|vovo|tia|esposa|namorada)\b")
_GEN_M = re.compile(r"\b(?:homem|menino|garoto|senhor|rapaz|rei|principe|bruxo|velho|pai|irmao|filho|masculin[oa]|"
                    r"ator|professor|medico|enfermeiro|tio|esposo|namorado|padre|soldado|capitao)\b")
_PRON_APOS_VERBO = re.compile(rf"(?i:\b(?:{_VERBOS_RE})\b)\s+(ele|ela)\b", re.I)
_PRON_ANTES_VERBO = re.compile(rf"(?i:\b(ele|ela)\s+(?:{_VERBOS_RE})\b)", re.I)


def genero_do_personagem(nome: str, descricao: str = "") -> str | None:
    """'f' ou 'm' pela descrição (mulher, senhor…) e, na falta dela, pelo fim do nome (-a/-o). None se incerto."""
    d = _sem_acento(descricao or "").lower()
    f, m = bool(_GEN_F.search(d)), bool(_GEN_M.search(d))
    if f != m:
        return "f" if f else "m"
    n = _sem_acento(nome).lower()
    if n in {"luca", "mica", "nuno", "bruno"}:
        return "m" if n != "mica" else None
    if n.endswith("a"):
        return "f"
    if n.endswith("o"):
        return "m"
    return None


class Interlocutores:
    """Lembra quem falou por último, para distribuir falas sem indicação de quem fala."""

    def __init__(self, descricoes: dict | None = None):
        self.recentes: list[str] = []
        self.descricoes = descricoes or {}

    def genero(self, nome: str):
        return genero_do_personagem(nome, self.descricoes.get(nome, ""))

    def por_pronome(self, pronome: str, conhecidos: list[str]):
        """"disse ela" → quem, entre os últimos a falar, tem esse gênero; senão, o único do gênero entre os
        conhecidos. Com mais de um candidato não chuta (devolve None)."""
        g = "f" if pronome.lower() == "ela" else "m"
        for grupo in (self.recentes, conhecidos):
            cands = []
            for n in grupo:
                if n not in cands and self.genero(n) == g:
                    cands.append(n)
            if len(cands) == 1:
                return cands[0]
        return None

    def registrar(self, nome):
        if nome:
            if nome in self.recentes:
                self.recentes.remove(nome)
            self.recentes.append(nome)
            del self.recentes[:-2]

    def outro(self):
        """Em um diálogo entre dois, quem NÃO falou por último."""
        return self.recentes[0] if len(self.recentes) == 2 else None


def _quem_fala(inciso: str, nomes: list[str], inter: "Interlocutores | None" = None):
    if inter is not None:                                   # "disse ele" / "ela respondeu"
        mp = _PRON_APOS_VERBO.search(inciso) or _PRON_ANTES_VERBO.search(inciso)
        if mp and not _NOME_APOS_VERBO.search(inciso):
            quem = inter.por_pronome(mp.group(1), nomes)
            if quem:
                return quem
    for n in nomes:
        if re.search(rf"\b{re.escape(n)}\b", inciso):
            return n
    m = _NOME_APOS_VERBO.search(inciso)
    if m and m.group(1) not in _NAO_NOMES:
        return m.group(1)
    return None


def _emocao_do_verbo(inciso: str):
    m = _VERBO.search(inciso)
    return _VERBOS_FALA.get(m.group(1).lower()) if m else None


def atribuir_falas(bruto: str, nomes: list[str], inter: Interlocutores):
    """Separa narração e falas (com travessão) de uma cena e tenta descobrir quem fala.

    Devolve None se a cena não tiver diálogo; senão uma lista de dicts
    {personagem?, texto, emocao?}. Heurística: "— fala — disse Marta." atribui a Marta
    (a indicação não é lida, pois o personagem já fala); sem indicação, alterna entre os
    dois últimos que falaram; sem nenhuma pista, fica com o narrador. Revise no editor."""
    saida: list[dict] = []
    novos: list[str] = []

    def narrar(txt):
        txt = limpar_narracao(txt)
        if not txt:
            return
        if saida and not saida[-1].get("personagem"):
            saida[-1]["texto"] += " " + txt
        else:
            saida.append({"texto": txt})

    def falar(txt, quem, emocao):
        txt = limpar_narracao(txt)
        if not txt:
            return
        chute = quem is None and inter.outro() is not None
        if quem is None:
            quem = inter.outro()
        inter.registrar(quem)
        if quem and quem not in nomes and quem not in novos:
            novos.append(quem)
        item = {"texto": txt, "_fala": True, "_chute": chute}
        if quem:
            item["personagem"] = quem
        if emocao:
            item["emocao"] = emocao
        saida.append(item)

    def so_indicacao(corpo):
        """"— Beto riu." sozinho é indicação de quem falou, não uma fala."""
        ini = " ".join(corpo.split()[:3])
        if not _VERBO.search(ini):
            return False
        quem = _quem_fala(ini, nomes + novos, inter)
        if not quem:
            return False
        ant = saida[-1] if saida else None
        if ant and ant.get("_fala") and ("personagem" not in ant or ant.get("_chute")):   # sem dono ou só palpite
            ant["personagem"] = quem
            if _emocao_do_verbo(ini):
                ant["emocao"] = _emocao_do_verbo(ini)
            inter.registrar(quem)
        return True

    def por_aspas():
        """Fala entre aspas ("— " não é usado): "Vi sim", respondeu Tomás, "e tive medo." """
        segs, pos = [], 0
        for m in _ASPAS.finditer(bruto):
            if m.start() > pos:
                segs.append(["n", bruto[pos:m.start()]])
            segs.append(["f", next(g for g in m.groups() if g is not None)])
            pos = m.end()
        if pos < len(bruto):
            segs.append(["n", bruto[pos:]])
        ev = []                                             # eventos: [tipo, texto, atrib_antes, atrib_depois, junta]
        for i, (t, x) in enumerate(segs):
            if t == "f":
                ev.append(["f", x, None, None, False])
                continue
            resto, junta = x, False
            if ev and ev[-1][0] == "f":                     # logo depois de uma fala: ", perguntou Marta."
                r = re.sub(r"^[\s,;:\-–—]+", "", resto)
                m = re.match(r"([^.!?…]*[.!?…]?)(.*)$", r, re.S)
                cl, sobra = m.group(1).strip(), m.group(2)
                if cl and _VERBO.search(cl) and len(cl.split()) <= 10:
                    ev[-1][3] = cl
                    resto = sobra
                    junta = not re.search(r"[.!?…]$", cl) and not sobra.strip() and i + 1 < len(segs)
            if i + 1 < len(segs) and resto.strip():         # logo antes de uma fala: "Marta disse: "
                m = re.search(r"(?:^|(?<=[.!?…]))([^.!?…]*)$", resto)
                cl = m.group(1).strip() if m else ""
                if cl and _VERBO.search(cl) and len(cl.split()) <= 10 and not re.search(r"\bque\b", cl, re.I):   # "disse que…" é discurso indireto
                    resto = resto[: m.start(1)]
                    ev.append(["n", resto, None, None, False])
                    ev.append(["a", cl, None, None, False])  # atribuição que vale para a próxima fala
                    continue
            if resto.strip():
                ev.append(["n", resto, None, None, False])
            if junta:
                ev.append(["j", "", None, None, False])      # a próxima fala continua esta
        pend, ultima = None, None
        for k, (t, x, _, dep, _) in enumerate(ev):
            if t == "a":
                pend = x
            elif t == "j":
                ultima = "junta"
            elif t == "n":
                narrar(x)
                ultima = None
            else:
                antes = ev[k - 1] if k else None
                inicio = antes is None or antes[0] in ("a", "j") or (antes[0] == "n" and re.search(r"[.!?…:]\s*$", antes[1])) \
                    or antes[0] == "f"
                atrib = pend or dep
                if len(x.split()) < 2 and not atrib or not (atrib or inicio):
                    narrar(x)                              # palavra entre aspas no meio da frase: é narração
                    pend = None
                    continue
                if ultima == "junta" and saida and saida[-1].get("_fala"):
                    ant = saida[-1]["texto"]
                    saida[-1]["texto"] = ant + ("" if re.search(r"[,.!?…]$", ant) else ",") + " " + limpar_narracao(x)
                else:
                    falar(x, _quem_fala(atrib, nomes + novos, inter) if atrib else None, _emocao_do_verbo(atrib) if atrib else None)
                pend, ultima = None, None

    if not _ABRE_FALA.search(bruto) and not _DOIS_PONTOS_FALA.search(bruto) and _ASPAS.search(bruto) \
            and _aspas_equilibradas(bruto):
        por_aspas()
        frases_da_cena = []
    else:
        frases_da_cena = frases(bruto)
    for f in frases_da_cena:
        f = f.strip()
        if _ABRE_FALA.match(f) and so_indicacao(_ABRE_FALA.sub("", f, count=1)):
            continue
        if _ABRE_FALA.match(f):
            partes = _INCISO.split(_ABRE_FALA.sub("", f, count=1))
            fala, quem, emo = partes[0], None, None
            if len(partes) > 1 and _VERBO.search(partes[1]) and len(partes[1].split()) <= 10:
                quem, emo = _quem_fala(partes[1], nomes + novos, inter), _emocao_do_verbo(partes[1])
                fala = " ".join([partes[0]] + partes[2:])    # "— A — disse X — B": fala é A + B
            else:
                fala = " ".join(partes)
            falar(fala, quem, emo)
        elif _DOIS_PONTOS_FALA.search(f):                    # Marta disse: — Venha.
            antes, depois = _DOIS_PONTOS_FALA.split(f, maxsplit=1)
            narrar(antes + ":")
            quem = _quem_fala(antes, nomes + novos, inter) if _VERBO.search(antes) else None
            falar(depois, quem, _emocao_do_verbo(antes))
        else:
            narrar(f)
    if not any(i.get("personagem") for i in saida):
        return None
    nomes.extend(novos)
    for i in saida:
        i.pop("_fala", None)
        i.pop("_chute", None)
    return saida


# --------------------------------------------------------------------------- roteiro e storyboard
@dataclass
class Resultado:
    dados: dict
    storyboard: str
    capitulos: list
    escolhidos: list
    personagens: list
    duracao: float
    cenas: int


_MINUSCULAS = {"de", "da", "do", "das", "dos", "e", "a", "o", "as", "os", "em", "no", "na", "nos", "nas", "um", "uma", "por", "para", "com"}


def titulo_do_livro(texto: str) -> str | None:
    """Primeira linha do arquivo, se parecer um título (curta, sem ponto final, não é cabeçalho de capítulo)."""
    for linha in texto.replace("\r", "").split("\n")[:15]:
        s = linha.strip().lstrip("#").strip()
        if not s:
            continue
        if _titulo_cabecalho(linha)[0] and not linha.lstrip().startswith("#"):
            return None
        if len(s) <= 60 and _palavras(s) <= 8 and not re.search(r"[.!?…,;:]$", s):
            if s.isupper():
                pal = s.lower().split()
                s = " ".join(w if (i and w in _MINUSCULAS) else w.capitalize() for i, w in enumerate(pal))
            return s
        return None
    return None


def _fmt(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def _selecionar(capitulos: list[Capitulo], escolha) -> list[Capitulo]:
    """escolha: None | 'todos' | 3 | '2-4' | '1,3'"""
    if escolha in (None, "", "todos", "all"):
        if escolha is None and len(capitulos) > 1:
            raise ValueError(f"O texto tem {len(capitulos)} capítulos. Escolha um (ex.: capítulo 2, ou 2-4, ou 'todos').")
        return capitulos
    ids = set()
    for parte in str(escolha).replace(" ", "").split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", parte)
        if not m:
            raise ValueError(f"Capítulo inválido: “{parte}”. Use um número, uma faixa (2-4) ou 'todos'.")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        ids.update(range(min(a, b), max(a, b) + 1))
    sel = [c for c in capitulos if c.indice in ids]
    faltam = sorted(ids - {c.indice for c in sel})
    if faltam:
        raise ValueError(f"Capítulo inexistente: {faltam[0]} (o texto tem {len(capitulos)}).")
    return sel


def montar_roteiro(texto: str, capitulo=None, palavras: int = 45, estilo: str = "", titulo: str | None = None,
                   plataforma: str | None = None, descricoes: dict | None = None, abertura: bool = True,
                   desfazer_hifen: bool = False) -> Resultado:
    if not texto or not texto.strip():
        raise ValueError("O texto está vazio.")
    caps = detectar_capitulos(texto, desfazer_hifen)
    sel = _selecionar(caps, capitulo)
    corpo = "\n\n".join(c.texto for c in sel)
    nomes = detectar_personagens(corpo)
    for n in (descricoes or {}):
        if n not in nomes:
            nomes.append(n)

    cenas, humor_ant, humor0, cursor, linhas = [], None, None, 0.0, []
    inter = Interlocutores(descricoes)
    amb_atual = ""
    for c in sel:
        for k, bruto in enumerate(separar_cenas(c.texto, palavras, limpar=False)):
            # a descrição fixa dos personagens vai em `personagens:` e é aplicada na hora de gerar a
            # imagem; aqui o prompt do storyboard a mostra, mas o YAML guarda só a cena
            a = analisar_cena(bruto, humor_ant, nomes, descricoes)
            solta = analisar_cena(bruto, humor_ant, nomes, None).prompt
            trecho = limpar_narracao(bruto)
            falas = atribuir_falas(bruto, nomes, inter)
            cena = {"visual": solta}
            if falas:
                cena["falas"] = falas
                trecho = " ".join(f["texto"] for f in falas)
            else:
                cena["narracao"] = trecho
            if humor0 is None:
                humor0 = a.humor
            elif a.humor != humor_ant:
                cena["musica"] = a.humor
            if a.camera:
                cena["camera"] = a.camera
            if a.sfx:
                cena["sfx"] = [a.sfx]
            novo_amb = a.ambiente if a.ambiente else ("" if a.interior else amb_atual)
            if novo_amb != amb_atual:
                cena["ambiente"] = novo_amb or "nenhum"
                amb_atual = novo_amb
            if k == 0 and len(sel) > 1:
                tt = {"texto": c.titulo, "duracao": 2.5, "estilo": "titulo", "posicao": "centro"}
                if abertura and not cenas:                  # depois do título de abertura (que ocupa até ~3 s)
                    tt["em"] = 3.1
                cena["textos"] = [tt]
            humor_ant = a.humor
            dur = max(1.2, _palavras(trecho) / PALAVRAS_POR_SEGUNDO) + 0.4 + 0.7
            if falas:
                dur += 0.3 * (len(falas) - 1)
                trecho = "\n  ".join(f"*{f.get('personagem') or 'Narrador'}*"
                                     + (f" ({f['emocao']})" if f.get("emocao") else "") + f": {f['texto']}"
                                     for f in falas)
            linhas.append((len(cenas) + 1, c.titulo, cursor, dur, a, trecho))
            cursor += dur
            cenas.append(cena)
    if not cenas:
        raise ValueError("Não consegui montar cenas a partir deste texto.")

    nome = titulo or (sel[0].titulo if len(sel) == 1 else (titulo_do_livro(texto) or "Vídeo do livro"))
    dados = {"titulo": nome}
    if plataforma:
        dados["plataforma"] = plataforma
    dados["estilo_visual"] = estilo or "ilustração digital cinematográfica, iluminação suave, alta qualidade"
    dados["musica"] = {"humor": humor0 or "calmo", "volume": 0.2}
    dados["legendas"] = "destaque"
    dados["transicao"] = "dissolver"
    if abertura:
        dados["abertura"] = True
    if nomes:
        dados["personagens"] = {n: (descricoes or {}).get(n, "") for n in nomes}
    dados["cenas"] = cenas

    sb = [f"# Storyboard — {nome}", "",
          f"{len(cenas)} cenas · duração estimada {_fmt(cursor)} · "
          f"capítulos: {', '.join(c.titulo for c in sel)}"]
    if nomes:
        sb.append("Personagens: " + ", ".join(f"{n}" + (f" ({descricoes[n]})" if descricoes and descricoes.get(n) else "")
                                              for n in nomes))
    sb.append("")
    cap_atual = None
    for num, cap, ini, dur, a, trecho in linhas:
        if len(sel) > 1 and cap != cap_atual:
            sb += [f"## {cap}", ""]; cap_atual = cap
        sb.append(f"### Cena {num} · {_fmt(ini)}–{_fmt(ini + dur)} · {a.humor}")
        sb.append(f"- **{'Falas' if trecho.startswith('*') else 'Narração'}:** " + (("\n  " + trecho) if trecho.startswith("*") else trecho))
        sb.append(f"- **Prompt da imagem:** {a.prompt}")
        extra = [f"plano: {a.plano}"]
        if a.personagens:
            extra.append("personagens: " + ", ".join(a.personagens))
        if a.camera:
            extra.append(f"câmera: {a.camera}")
        if a.sfx:
            extra.append(f"efeito: {a.sfx}")
        sb.append("- " + " · ".join(extra)); sb.append("")
    return Resultado(dados, "\n".join(sb), caps, [c.indice for c in sel], nomes, cursor, len(cenas))
