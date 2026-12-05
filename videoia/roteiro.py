"""Leitura e validação do roteiro (arquivo YAML)."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import transicoes

FORMATOS = {
    "horizontal": (1920, 1080),
    "vertical": (1080, 1920),
    "quadrado": (1080, 1080),
}

# Presets de plataforma: valores padrão que o seu roteiro pode sobrescrever.
# As margens de legenda são aproximadas (evitam a área coberta pela interface do app).
_SOCIAL = dict(formato="vertical", fps=30, legenda_estilo="destaque",
               legenda_margem=0.20, transicao="deslizar_esq", transicao_duracao=0.3)
PLATAFORMAS = {
    "tiktok": dict(_SOCIAL),
    "reels": dict(_SOCIAL),
    "shorts": dict(_SOCIAL),
    "youtube": dict(formato="horizontal", fps=30, legenda_estilo="classico",
                    legenda_margem=0.08, transicao="fade", transicao_duracao=0.5),
    "instagram_feed": dict(formato="quadrado", fps=30, legenda_estilo="destaque",
                           legenda_margem=0.10, transicao="fade", transicao_duracao=0.4),
    "apresentacao": dict(formato="horizontal", fps=24, legenda_estilo="classico",
                         legenda_margem=0.08, transicao="dissolver", transicao_duracao=0.9),
}

POSICOES_TEXTO = ("topo", "centro", "baixo")
ANIMACOES_TEXTO = ("pop", "fade", "subir", "digitar", "nenhuma")
ESTILOS_LEGENDA = ("classico", "destaque", "pop")


@dataclass
class Efeito:
    nome: str
    em: float = 0.0       # segundos após o início da cena
    volume: float = 1.0


@dataclass
class Texto:
    texto: str
    em: float = 0.3                 # segundos após o início da cena
    duracao: float | None = None    # None = até o fim da cena
    posicao: str = "centro"
    animacao: str = "pop"
    estilo: str = "titulo"          # titulo | destaque (com fundo)
    cor: str | None = None
    tamanho: float = 1.0            # multiplicador


EXT_AUDIO = (".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".opus",
             ".mp4", ".mov", ".mkv", ".webm")            # vídeo também serve: usa só o áudio
EXT_IMAGEM = (".png", ".jpg", ".jpeg", ".webp")
EXT_VIDEO = (".mp4", ".mov", ".mkv", ".webm")
EXT_VISUAL = EXT_IMAGEM + EXT_VIDEO
POSICOES_CAMADA = ("topo_esq", "topo_dir", "baixo_esq", "baixo_dir", "centro", "topo", "baixo")
TIPOS_TRILHA = ("audio", "camada")


@dataclass
class Clipe:
    """Clipe de uma trilha extra. O tempo é relativo à cena `cena` (1 = primeira) ou,
    sem `cena`, absoluto desde o início do vídeo. Sem `duracao`, vai até o fim."""
    arquivo: str
    cena: int | None = None
    em: float = 0.0
    duracao: float | None = None
    corte: tuple[float, float | None] | None = None   # trecho do arquivo de origem
    fade_in: float = 0.0
    fade_out: float = 0.0
    # áudio
    volume: float = 1.0
    repetir: bool = False
    duck: bool = False              # abaixa quando há fala
    # camada visual
    posicao: str = "topo_dir"
    x: float | None = None          # centro da camada (0 a 1); vale mais que `posicao`
    y: float | None = None
    tamanho: float = 0.25           # largura da camada em relação à largura do vídeo
    opacidade: float = 1.0


@dataclass
class Trilha:
    nome: str
    tipo: str                       # audio | camada
    clipes: list[Clipe] = field(default_factory=list)
    volume: float = 1.0             # só áudio
    mudo: bool = False
    solo: bool = False              # com alguma trilha em solo, só as trilhas em solo entram no vídeo
    bloqueada: bool = False         # só afeta o editor (impede mexer nos clipes); o render ignora


@dataclass
class Personagem:
    """Ficha de um personagem: aparência (para manter as imagens consistentes) e voz."""
    nome: str
    descricao: str = ""
    voz: str | None = None          # voz do edge-tts (ou modelo do Piper); vazio = automática
    genero: str | None = None       # "m" | "f": ajuda a escolher a voz automática
    tom: int = 0                    # ajuste de tom da voz em Hz (-100 a 100)
    referencia: str | None = None   # imagem de referência (rosto/figurino)
    semente: int | None = None      # semente fixa das imagens em que ele aparece sozinho


@dataclass
class Fala:
    """Uma fala dublada. `personagem` vazio = narrador."""
    texto: str
    personagem: str | None = None
    emocao: str | None = None


@dataclass
class Cena:
    narracao: str = ""
    visual: str = ""
    imagem: str | None = None       # imagem sua (em vez de gerar por IA)
    busca: str = ""                 # termos para buscar a mídia num banco (Pexels/Pixabay); veja banco.py
    video: str | None = None        # vídeo seu (em vez de imagem)
    corte: tuple[float, float | None] | None = None   # trecho do vídeo; fim None = até o final
    velocidade_video: float = 1.0   # 0.25 (câmera lenta) a 4 (acelerado)
    efeitos: list[Efeito] = field(default_factory=list)
    textos: list[Texto] = field(default_factory=list)
    duracao: float | None = None    # usado só quando não há narração (padrão: 3 s ou o trecho do vídeo)
    pausa: float | None = None      # silêncio depois da fala
    transicao: str | None = None    # transição ao ENTRAR nesta cena
    camera: object = None           # preset (str) ou dict com keyframes
    musica: str | None = None       # humor da música a partir desta cena
    falas: list[Fala] = field(default_factory=list)   # dublagem por personagem (vale mais que `narracao`)
    personagens: list[str] | None = None   # quem aparece na imagem (None = detectar pelo texto)
    emocao: str | None = None       # emoção da narração
    ambiente: str | None = None     # som ambiente a partir desta cena (None = manter; "" = nenhum)
    movimento_ia: bool | None = None   # anima a imagem por IA (None = segue video_ia.todas)
    movimento_prompt: str = ""      # como a imagem deve se mover (vazio = usa o visual da cena)
    semente: int | None = None      # semente desta cena (vale mais que a do personagem e a global)
    narracao_audio: str | None = None   # gravação SUA da narração (em vez da voz sintética); veja cli.gravacoes
    planos: list[str] = field(default_factory=list)   # imagens EXTRAS desta cena (cortes secos durante a fala)
    planos_em: list[str] = field(default_factory=list)   # palavra-âncora de cada corte ("" = automático); veja planos.py
    capitulo: str = ""                  # abre um capítulo do YouTube neste ponto (veja publicar.py)

    def falas_efetivas(self) -> list[Fala]:
        """O que será dublado: as `falas`, ou a `narracao` inteira lida pelo narrador."""
        if self.falas:
            return self.falas
        return [Fala(self.narracao, None, self.emocao)] if self.narracao else []

    @property
    def texto_falado(self) -> str:
        from . import util
        return util.sem_pausas(" ".join(f.texto for f in self.falas_efetivas()))


@dataclass
class Roteiro:
    titulo: str = "video"
    plataforma: str | None = None
    formato: str = "horizontal"
    fps: int = 24
    voz: str = "pt-BR-AntonioNeural"
    velocidade: float = 1.0
    estilo_visual: str = ""
    musica_humor: str | None = "calmo"
    musica_volume: float = 0.22
    legendas: bool = True
    legenda_estilo: str = "classico"
    legenda_cor: str = "#FFD400"
    legenda_posicao: str = "baixo"
    legenda_margem: float | None = None
    pausa: float = 0.7
    transicao: str = "fade"
    transicao_duracao: float = 0.5
    sfx_transicao: str | None = None
    abertura: bool = False
    cenas: list[Cena] = field(default_factory=list)
    trilhas: list[Trilha] = field(default_factory=list)
    personagens: dict[str, Personagem] = field(default_factory=dict)
    mixagem: dict = field(default_factory=lambda: dict(MIXAGEM_PADRAO))   # voz, efeitos, ambiente, ducking
    loudness: float | None = None   # volume geral desejado em LUFS (mixagem: loudness:); None = não mexe
    ambiente: str = ""              # som ambiente inicial ("" = nenhum)
    imagens: dict = field(default_factory=dict)   # configuração do gerador (provedor, modelo, ...)
    tts: dict = field(default_factory=dict)       # voz de serviço (openai/elevenlabs): voz, modelo
    banco: dict = field(default_factory=dict)     # banco de mídia: provedor (pexels|pixabay) e tipo (video|foto)
    video_ia: dict = field(default_factory=dict)  # imagem -> vídeo por IA (workflow do ComfyUI)
    gravacao: dict = field(default_factory=dict)  # narração gravada pelo usuário: whisper, idioma, modelo
    miniatura: dict = field(default_factory=dict)  # capa do vídeo: cena (imagem de fundo) e titulo (veja publicar.py)
    sons: dict = field(default_factory=lambda: {"ambientes": {}, "efeitos": {}})   # gravações do usuário (pasta sons/)
    pasta: Path = Path(".")         # pasta do roteiro (para caminhos relativos)

    def personagem(self, nome) -> "Personagem | None":
        alvo = str(nome or "").strip().casefold()
        for k, p in self.personagens.items():
            if k.strip().casefold() == alvo:
                return p
        return None


def _efeito(item, n_cena) -> Efeito:
    if isinstance(item, str):
        return Efeito(nome=item)
    if isinstance(item, dict):
        nome = item.get("nome") or item.get("efeito")
        if not nome:
            raise ValueError(f"Cena {n_cena}: efeito sem 'nome'.")
        return Efeito(nome=str(nome), em=float(item.get("em", 0)),
                      volume=float(item.get("volume", 1.0)))
    raise ValueError(f"Cena {n_cena}: efeito inválido: {item!r}")


def _texto(item, n_cena) -> Texto:
    if isinstance(item, str):
        return Texto(texto=item)
    if not isinstance(item, dict) or not item.get("texto"):
        raise ValueError(f"Cena {n_cena}: cada texto na tela precisa de 'texto'.")
    t = Texto(
        texto=str(item["texto"]),
        em=float(item.get("em", 0.3)),
        duracao=float(item["duracao"]) if item.get("duracao") is not None else None,
        posicao=str(item.get("posicao", "centro")).lower(),
        animacao=str(item.get("animacao", "pop")).lower(),
        estilo=str(item.get("estilo", "titulo")).lower(),
        cor=item.get("cor"),
        tamanho=float(item.get("tamanho", 1.0)),
    )
    if t.posicao not in POSICOES_TEXTO:
        raise ValueError(f"Cena {n_cena}: posicao do texto deve ser {', '.join(POSICOES_TEXTO)}.")
    if t.animacao not in ANIMACOES_TEXTO:
        raise ValueError(f"Cena {n_cena}: animacao do texto deve ser {', '.join(ANIMACOES_TEXTO)}.")
    if t.estilo not in ("titulo", "destaque"):
        raise ValueError(f"Cena {n_cena}: estilo do texto deve ser 'titulo' ou 'destaque'.")
    return t


MIXAGEM_PADRAO = {"voz": 1.0, "efeitos": 1.0, "ambiente": 0.3, "ducking": 0.55}
NARRADOR = ("narrador", "narradora", "narracao", "narração")
GENEROS = {"m": "m", "masculino": "m", "homem": "m", "f": "f", "feminino": "f", "mulher": "f"}


def _personagens(d) -> dict[str, Personagem]:
    if d is None:
        return {}
    if not isinstance(d, dict):
        raise ValueError("'personagens' deve ser um bloco  nome: descrição  (ou nome: {descricao, voz, ...}).")
    saida = {}
    for nome, v in d.items():
        nome = str(nome).strip()
        if not nome:
            raise ValueError("Há um personagem sem nome em 'personagens'.")
        if nome.casefold() in NARRADOR:
            raise ValueError(f"“{nome}” é reservado para o narrador; escolha outro nome de personagem.")
        if isinstance(v, str) or v is None:
            v = {"descricao": v or ""}
        if not isinstance(v, dict):
            raise ValueError(f"Personagem {nome}: esperado uma descrição ou um bloco com descricao/voz/referencia.")
        onde = f"Personagem {nome}"
        p = Personagem(nome=nome, descricao=str(v.get("descricao") or "").strip())
        if v.get("voz"):
            p.voz = str(v["voz"])
        if v.get("genero"):
            g = GENEROS.get(str(v["genero"]).strip().lower())
            if not g:
                raise ValueError(f"{onde}: 'genero' deve ser m ou f.")
            p.genero = g
        if v.get("tom") is not None:
            p.tom = int(_num(v["tom"], onde, "tom", -100, 100))
        if v.get("referencia"):
            ref = str(v["referencia"])
            if not ref.lower().endswith(EXT_IMAGEM):
                raise ValueError(f"{onde}: a referência deve ser uma imagem ({', '.join(EXT_IMAGEM)}).")
            p.referencia = ref
        if v.get("semente") is not None:
            if isinstance(v["semente"], bool) or not isinstance(v["semente"], int):
                raise ValueError(f"{onde}: 'semente' deve ser um número inteiro.")
            p.semente = v["semente"]
        if any(k.strip().casefold() == nome.casefold() for k in saida):
            raise ValueError(f"Personagem “{nome}” aparece duas vezes (maiúsculas/minúsculas não diferenciam).")
        saida[nome] = p
    return saida


def _fala(item, n_cena, r: "Roteiro", voz_mod) -> Fala:
    onde = f"Cena {n_cena}"
    if isinstance(item, str):
        quem, sep, resto = item.partition(":")
        if sep and r.personagem(quem) and resto.strip():
            item = {"personagem": quem.strip(), "texto": resto.strip()}
        else:
            item = {"texto": item}
    if not isinstance(item, dict) or not str(item.get("texto") or "").strip():
        raise ValueError(f"{onde}: cada fala precisa de 'texto' (e, se não for o narrador, 'personagem').")
    quem = str(item.get("personagem") or "").strip()
    if quem.casefold() in NARRADOR:
        quem = ""
    if quem:
        p = r.personagem(quem)
        if not p:
            nomes = ", ".join(r.personagens) or "nenhum cadastrado"
            raise ValueError(f"{onde}: a fala é de “{quem}”, que não está em 'personagens' (cadastrados: {nomes}).")
        quem = p.nome
    emo = _emocao(item.get("emocao"), onde, voz_mod)
    return Fala(texto=str(item["texto"]).strip(), personagem=quem or None, emocao=emo)


def _ambiente(v, onde, audio_mod, sons=None):
    try:
        return audio_mod.nome_ambiente(v, sons)
    except ValueError as e:
        raise ValueError(f"{onde}: {e}") from None


def _emocao(v, onde, voz_mod):
    if v in (None, ""):
        return None
    e = str(v).strip().lower()
    e = voz_mod.ALIASES_EMOCAO.get(e, e)
    if e not in voz_mod.EMOCOES:
        raise ValueError(f"{onde}: emoção “{v}” não existe. Use: {', '.join(voz_mod.EMOCOES)}.")
    return e


def _num(v, onde, campo, minimo=None, maximo=None) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{onde}: '{campo}' deve ser um número.")
    v = float(v)
    if (minimo is not None and v < minimo) or (maximo is not None and v > maximo):
        faixa = f"entre {minimo} e {maximo}" if None not in (minimo, maximo) else \
            (f"no mínimo {minimo}" if minimo is not None else f"no máximo {maximo}")
        raise ValueError(f"{onde}: '{campo}' deve ficar {faixa}.")
    return v


def _corte(corte, onde):
    """[inicio, fim] em segundos; fim pode ser null (= até o final do arquivo)."""
    if not (isinstance(corte, (list, tuple)) and len(corte) == 2):
        raise ValueError(f"{onde}: 'corte' deve ser [inicio, fim] em segundos.")
    ini = _num(corte[0], onde, "corte[0]", 0)
    fim = None if corte[1] is None else _num(corte[1], onde, "corte[1]", 0)
    if fim is not None and fim <= ini:
        raise ValueError(f"{onde}: 'corte' deve ser [inicio, fim] em segundos, com fim maior que o início.")
    return (ini, fim)


def _clipe(d, tipo, onde, n_cenas) -> Clipe:
    if not isinstance(d, dict) or not d.get("arquivo"):
        raise ValueError(f"{onde}: cada clipe precisa de 'arquivo'.")
    arq = str(d["arquivo"])
    exts = EXT_AUDIO if tipo == "audio" else EXT_VISUAL
    if not arq.lower().endswith(exts):
        raise ValueError(f"{onde}: '{arq}' não é um arquivo de {'áudio' if tipo == 'audio' else 'imagem/vídeo'} "
                         f"suportado ({', '.join(exts)}).")
    c = Clipe(arquivo=arq)
    if d.get("cena") is not None:
        if isinstance(d["cena"], bool) or not isinstance(d["cena"], int) or not 1 <= d["cena"] <= n_cenas:
            raise ValueError(f"{onde}: 'cena' deve ser um número de 1 a {n_cenas}.")
        c.cena = d["cena"]
    c.em = _num(d.get("em", 0), onde, "em", 0)
    if d.get("duracao") is not None:
        c.duracao = _num(d["duracao"], onde, "duracao", 0.1, 3600)
    if d.get("corte") is not None:
        c.corte = _corte(d["corte"], onde)
    fade = d.get("fade")
    c.fade_in = _num(d.get("fade_in", fade if fade is not None else 0), onde, "fade_in", 0, 30)
    c.fade_out = _num(d.get("fade_out", fade if fade is not None else 0), onde, "fade_out", 0, 30)
    if tipo == "audio":
        c.volume = _num(d.get("volume", 1.0), onde, "volume", 0, 4)
        c.repetir = bool(d.get("repetir", False))
        c.duck = bool(d.get("duck", False))
    else:
        c.posicao = str(d.get("posicao", c.posicao)).lower()
        if c.posicao not in POSICOES_CAMADA:
            raise ValueError(f"{onde}: posicao deve ser: {', '.join(POSICOES_CAMADA)}.")
        for k in ("x", "y"):
            if d.get(k) is not None:
                setattr(c, k, _num(d[k], onde, k, 0, 1))
        c.tamanho = _num(d.get("tamanho", c.tamanho), onde, "tamanho", 0.02, 1)
        c.opacidade = _num(d.get("opacidade", 1.0), onde, "opacidade", 0, 1)
    return c


def _trilhas(lista, n_cenas) -> list[Trilha]:
    if lista is None:
        return []
    if not isinstance(lista, list):
        raise ValueError("'trilhas' deve ser uma lista de trilhas.")
    saida = []
    for k, t in enumerate(lista, 1):
        if not isinstance(t, dict):
            raise ValueError(f"Trilha {k}: esperado um bloco com 'tipo' e 'clipes'.")
        tipo = str(t.get("tipo", "")).lower()
        if tipo not in TIPOS_TRILHA:
            raise ValueError(f"Trilha {k}: 'tipo' deve ser {' ou '.join(TIPOS_TRILHA)}.")
        nome = str(t.get("nome") or f"{'Áudio' if tipo == 'audio' else 'Camada'} {k}")
        tr = Trilha(nome=nome, tipo=tipo, mudo=bool(t.get("mudo", False)),
                   solo=bool(t.get("solo", False)), bloqueada=bool(t.get("bloqueada", False)))
        tr.volume = _num(t.get("volume", 1.0), f"Trilha {k} ({nome})", "volume", 0, 4)
        clipes = t.get("clipes") or []
        if not isinstance(clipes, list):
            raise ValueError(f"Trilha {k} ({nome}): 'clipes' deve ser uma lista.")
        for j, cl in enumerate(clipes, 1):
            tr.clipes.append(_clipe(cl, tipo, f"Trilha {k} ({nome}), clipe {j}", n_cenas))
        saida.append(tr)
    return saida


def carregar(caminho, sobrescrever: dict | None = None) -> Roteiro:
    """Lê o YAML. `sobrescrever` troca chaves de topo (ex.: {'plataforma': 'tiktok'})."""
    from . import animacao  # import tardio: só para validar a câmera

    caminho = Path(caminho)
    if not caminho.exists():
        raise ValueError(f"Roteiro não encontrado: {caminho}")
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"YAML inválido em {caminho.name}: {e}") from None
    if isinstance(dados, dict) and sobrescrever:
        sobre = {k: v for k, v in sobrescrever.items() if v is not None}
        if "plataforma" in sobre:
            # a plataforma escolhida na linha de comando vale mais que os valores do
            # arquivo (que, dentro do arquivo, é que sobrescrevem o preset)
            for k in ("formato", "fps", "transicao", "transicao_duracao"):
                dados.pop(k, None)
            leg = dados.get("legendas")
            if isinstance(leg, str):
                dados["legendas"] = True
            elif isinstance(leg, dict):
                dados["legendas"] = {k: v for k, v in leg.items() if k not in ("estilo", "margem")}
        dados.update(sobre)
    return de_dicionario(dados, caminho.parent, caminho.stem, animacao)


AJUSTES_VIDEO_IA = ("vai_e_volta", "congelar", "desacelerar")
_CHAVES_VIDEO_IA = {"provedor", "url", "workflow", "quadros", "fps", "ajuste", "todas", "lado_max",
                    "tempo_limite", "intervalo", "negativo"}


def _video_ia(v) -> dict:
    if not isinstance(v, dict):
        raise ValueError("'video_ia' deve ser um bloco (workflow, quadros, fps, ajuste, ...).")
    for k in v:
        if k not in _CHAVES_VIDEO_IA:
            raise ValueError(f"video_ia: campo desconhecido “{k}”. Use: {', '.join(sorted(_CHAVES_VIDEO_IA))}.")
    out = dict(v)
    if str(out.get("provedor", "comfyui")).lower() != "comfyui":
        raise ValueError("video_ia.provedor: por enquanto só “comfyui”.")
    ajuste = str(out.get("ajuste", "vai_e_volta")).lower()
    if ajuste not in AJUSTES_VIDEO_IA:
        raise ValueError(f"video_ia.ajuste deve ser: {', '.join(AJUSTES_VIDEO_IA)}.")
    out["ajuste"] = ajuste
    out["quadros"] = int(_num(out.get("quadros", 25), "video_ia", "quadros", 2, 400))
    fps = _num(out.get("fps", 12), "video_ia", "fps", 1, 60)
    out["fps"] = int(fps) if fps.is_integer() else fps
    out["todas"] = bool(out.get("todas", False))
    return out


_CHAVES_GRAVACAO = ("whisper", "idioma", "modelo", "tratar")


def _miniatura(v) -> dict:
    if not isinstance(v, dict) or set(v) - {"cena", "titulo"}:
        raise ValueError("'miniatura' deve ser um bloco com cena e/ou titulo.")
    saida = {}
    if v.get("cena") is not None:
        if isinstance(v["cena"], bool) or not isinstance(v["cena"], int) or v["cena"] < 1:
            raise ValueError("miniatura.cena deve ser o número da cena (1, 2, 3...).")
        saida["cena"] = v["cena"]
    if v.get("titulo") is not None:
        saida["titulo"] = " ".join(str(v["titulo"]).split())[:120]
    return saida


def _gravacao(v) -> dict:
    if not isinstance(v, dict):
        raise ValueError("'gravacao' deve ser um bloco (whisper, idioma, modelo, tratar).")
    for k in v:
        if k not in _CHAVES_GRAVACAO:
            raise ValueError(f"gravacao: campo desconhecido “{k}”. Use: {', '.join(_CHAVES_GRAVACAO)}.")
    if "whisper" in v and not isinstance(v["whisper"], bool):
        raise ValueError("gravacao.whisper deve ser true ou false.")
    from . import tratamento
    tratar = v.get("tratar", "suave")
    if tratar is True:
        tratar = "suave"
    if tratar is not False and str(tratar).lower() not in tratamento.NIVEIS:
        raise ValueError(f"gravacao.tratar deve ser false ou um nível: {', '.join(tratamento.NIVEIS)}.")
    out = {"whisper": bool(v.get("whisper", False)), "idioma": str(v.get("idioma", "pt")).strip() or "pt",
           "modelo": str(v.get("modelo", "small")).strip() or "small",
           "tratar": False if tratar is False else str(tratar).lower()}
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{2,40}", out["modelo"]) or not re.fullmatch(r"[A-Za-z\-]{2,10}", out["idioma"]):
        raise ValueError("gravacao: idioma (ex.: pt, en, auto) ou modelo (ex.: small, medium) com caracteres inválidos.")
    return out


def _arquivo_audio(v, i: int) -> str | None:
    if v is None or v == "":
        return None
    if not isinstance(v, str):
        raise ValueError(f"Cena {i}: 'narracao_audio' deve ser o nome de um arquivo de áudio (ex.: gravacoes/cena1.mp3).")
    return v.strip()


MAX_PLANOS = 7


def _planos(v, onde: str) -> tuple[list[str], list[str]]:
    """`planos:` da cena: cada item é a descrição de uma imagem extra (texto) ou {visual: ..., em: palavra}, com a
    palavra da fala em que o corte acontece. A imagem principal é o `visual` da cena."""
    if v is None:
        return [], []
    if not isinstance(v, list):
        raise ValueError(f"{onde}: 'planos' deve ser uma lista; cada item é um texto ou {{visual: ..., em: palavra}}.")
    if len(v) > MAX_PLANOS:
        raise ValueError(f"{onde}: no máximo {MAX_PLANOS} planos extras por cena (divida em cenas).")
    visuais, ancoras = [], []
    for k, x in enumerate(v, 1):
        em = ""
        if isinstance(x, dict):
            extra = set(x) - {"visual", "em"}
            if extra:
                raise ValueError(f"{onde}: plano {k} tem campos desconhecidos ({', '.join(sorted(extra))}); use visual e em.")
            em = " ".join(str(x.get("em") or "").split())[:40]
            x = x.get("visual")
        if not isinstance(x, str):
            raise ValueError(f"{onde}: 'planos' deve ser uma lista de textos (ou blocos com visual), um por imagem extra.")
        x = " ".join(x.split())
        if not x:
            raise ValueError(f"{onde}: o plano {k} está vazio.")
        visuais.append(x[:300])
        ancoras.append(em)
    return visuais, ancoras


def _movimento(v, onde: str):
    """`movimento_ia:` da cena: true | false | "texto do movimento" | {prompt: ...}."""
    if v is None:
        return None, ""
    if isinstance(v, bool):
        return v, ""
    if isinstance(v, str):
        return True, v.strip()
    if isinstance(v, dict):
        extra = set(v) - {"prompt"}
        if extra:
            raise ValueError(f"{onde}: movimento_ia só aceita “prompt” (veio {', '.join(sorted(extra))}).")
        return True, str(v.get("prompt", "")).strip()
    raise ValueError(f"{onde}: movimento_ia deve ser true, false ou um texto descrevendo o movimento.")


def de_dicionario(dados: dict, pasta: Path = Path("."), nome_padrao="video", animacao=None) -> Roteiro:
    if animacao is None:
        from . import animacao
    if not isinstance(dados, dict):
        raise ValueError("O roteiro precisa ser um YAML com chaves (titulo, cenas, ...).")

    plataforma = dados.get("plataforma")
    preset = {}
    if plataforma:
        plataforma = str(plataforma).lower()
        if plataforma not in PLATAFORMAS:
            raise ValueError(f"plataforma deve ser uma destas: {', '.join(PLATAFORMAS)}")
        preset = PLATAFORMAS[plataforma]

    def pega(chave, padrao):
        return dados.get(chave, preset.get(chave, padrao))

    r = Roteiro(pasta=pasta, plataforma=plataforma)
    r.titulo = str(dados.get("titulo", nome_padrao))
    r.formato = str(pega("formato", r.formato)).lower()
    if r.formato not in FORMATOS:
        raise ValueError(f"formato deve ser um destes: {', '.join(FORMATOS)}")
    r.fps = int(_num(pega("fps", r.fps), "roteiro", "fps", 1, 60))
    r.voz = str(dados.get("voz", r.voz))
    r.velocidade = _num(dados.get("velocidade", r.velocidade), "roteiro", "velocidade", 0.5, 2.0)
    r.estilo_visual = str(dados.get("estilo_visual", ""))
    r.pausa = _num(dados.get("pausa", r.pausa), "roteiro", "pausa", 0, 30)
    r.abertura = bool(dados.get("abertura", False))

    # legendas: true | false | "destaque" | {estilo, cor, posicao, margem}
    leg = dados.get("legendas", True)
    r.legenda_estilo = str(preset.get("legenda_estilo", r.legenda_estilo))
    r.legenda_margem = preset.get("legenda_margem")
    if isinstance(leg, str):
        r.legenda_estilo = leg.lower()
    elif isinstance(leg, dict):
        r.legenda_estilo = str(leg.get("estilo", r.legenda_estilo)).lower()
        r.legenda_cor = str(leg.get("cor", r.legenda_cor))
        r.legenda_posicao = str(leg.get("posicao", r.legenda_posicao)).lower()
        if leg.get("margem") is not None:
            r.legenda_margem = float(leg["margem"])
    r.legendas = bool(leg) if not isinstance(leg, (str, dict)) else True
    if r.legenda_estilo not in ESTILOS_LEGENDA:
        raise ValueError(f"estilo de legenda deve ser: {', '.join(ESTILOS_LEGENDA)}")
    if r.legenda_posicao not in POSICOES_TEXTO:
        raise ValueError(f"posicao da legenda deve ser: {', '.join(POSICOES_TEXTO)}")

    musica = dados.get("musica", {})
    if isinstance(musica, str):
        musica = {"humor": musica}
    r.musica_humor = musica.get("humor", r.musica_humor)
    r.musica_volume = float(musica.get("volume", r.musica_volume))

    r.transicao = transicoes.validar(pega("transicao", r.transicao), "")
    r.transicao_duracao = float(pega("transicao_duracao", r.transicao_duracao))
    if not 0.1 <= r.transicao_duracao <= 3:
        raise ValueError("transicao_duracao deve ficar entre 0.1 e 3 segundos.")
    r.sfx_transicao = dados.get("sfx_transicao")

    from . import voz as voz_mod   # import tardio (traz numpy/scipy)

    r.personagens = _personagens(dados.get("personagens"))
    img = dados.get("imagens")
    if img is not None:
        if not isinstance(img, dict):
            raise ValueError("'imagens' deve ser um bloco (provedor, modelo, ...).")
        r.imagens = dict(img)

    tts = dados.get("tts")
    if tts is not None:
        if not isinstance(tts, dict) or set(tts) - {"voz", "modelo"}:
            raise ValueError("'tts' deve ser um bloco com `voz` e/ou `modelo` (usado nos motores openai e elevenlabs).")
        r.tts = {k: str(v) for k, v in tts.items() if v}
    if dados.get("banco") is not None:
        from . import banco as banco_mod
        r.banco = banco_mod.validar_config(dados["banco"])

    vi = dados.get("video_ia")
    if vi is not None:
        r.video_ia = _video_ia(vi)
    if dados.get("gravacao") is not None:
        r.gravacao = _gravacao(dados["gravacao"])
    if dados.get("miniatura") is not None:
        r.miniatura = _miniatura(dados["miniatura"])

    from . import audio as audio_mod

    r.sons = audio_mod.biblioteca_de(pasta)
    mix = dados.get("mixagem")
    if mix is not None:
        if not isinstance(mix, dict):
            raise ValueError("'mixagem' deve ser um bloco: voz, efeitos, ambiente, ducking, loudness.")
        for k, v in mix.items():
            if k == "loudness":
                r.loudness = _num(v, "mixagem", "loudness", -30, -8)
                continue
            if k not in MIXAGEM_PADRAO:
                raise ValueError(f"mixagem: campo desconhecido “{k}”. Use: {', '.join(MIXAGEM_PADRAO)}, loudness.")
            r.mixagem[k] = _num(v, "mixagem", k, 0, 1 if k == "ducking" else 4)
    if dados.get("ambiente") is not None:
        r.ambiente = audio_mod.nome_ambiente(dados["ambiente"], r.sons)

    cenas = dados.get("cenas")
    if not cenas or not isinstance(cenas, list):
        raise ValueError("O roteiro precisa de uma lista 'cenas' com pelo menos uma cena.")
    if len(cenas) > 500:
        raise ValueError(f"O roteiro tem {len(cenas)} cenas; o máximo é 500 (divida em vídeos menores com --lote).")
    for i, c in enumerate(cenas, 1):
        if not isinstance(c, dict):
            raise ValueError(f"Cena {i}: esperado um bloco com 'narracao' e 'visual'.")
        corte = c.get("corte")
        if corte is not None:
            corte = _corte(corte, f"Cena {i}")
        textos = [_texto(t, i) for t in (c.get("textos") or [])]
        if c.get("texto"):
            textos.insert(0, _texto(c["texto"], i))

        cena = Cena(
            narracao=str(c.get("narracao", "")).strip(),
            visual=str(c.get("visual", "")).strip(),
            imagem=c.get("imagem"),
            busca=re.sub(r"\s+", " ", str(c.get("busca") or "")).strip()[:100],
            video=c.get("video"),
            corte=corte,
            velocidade_video=_num(c.get("velocidade_video", 1.0), f"Cena {i}", "velocidade_video", 0.25, 4),
            efeitos=[_efeito(e, i) for e in (c.get("sfx") or [])],
            textos=textos,
            duracao=_num(c["duracao"], f"Cena {i}", "duracao", 0.1, 3600) if c.get("duracao") is not None else None,
            pausa=_num(c["pausa"], f"Cena {i}", "pausa", 0, 30) if "pausa" in c else None,
            transicao=transicoes.validar(c["transicao"], f"Cena {i}: ") if c.get("transicao") else None,
            camera=c.get("camera"),
            musica=c.get("musica"),
            narracao_audio=_arquivo_audio(c.get("narracao_audio"), i),
            emocao=_emocao(c.get("emocao"), f"Cena {i}", voz_mod),
            ambiente=(None if c.get("ambiente") is None
                      else _ambiente(c["ambiente"], f"Cena {i}", audio_mod, r.sons)),
        )
        if c.get("semente") is not None:
            cena.semente = int(_num(c["semente"], f"Cena {i}", "semente", 0, 2**31 - 1))
        cena.movimento_ia, cena.movimento_prompt = _movimento(c.get("movimento_ia"), f"Cena {i}")
        cena.planos, cena.planos_em = _planos(c.get("planos"), f"Cena {i}")
        cena.capitulo = " ".join(str(c.get("capitulo") or "").split())[:100]
        if cena.planos and (cena.video or cena.busca or cena.movimento_ia):
            raise ValueError(f"Cena {i}: 'planos' troca de imagem durante a fala; não combina com 'video', 'busca' nem 'movimento_ia' "
                             "(use cenas separadas para isso).")
        if cena.movimento_ia and (cena.video or c.get("video")):
            raise ValueError(f"Cena {i}: 'movimento_ia' anima uma imagem; esta cena já usa um 'video' seu.")
        falas = c.get("falas")
        if falas is not None:
            if not isinstance(falas, list):
                raise ValueError(f"Cena {i}: 'falas' deve ser uma lista.")
            cena.falas = [_fala(f, i, r, voz_mod) for f in falas]
        quem = c.get("personagens")
        if quem is not None:
            if not isinstance(quem, list):
                raise ValueError(f"Cena {i}: 'personagens' deve ser uma lista de nomes.")
            cena.personagens = []
            for nome in quem:
                p = r.personagem(nome)
                if not p:
                    raise ValueError(f"Cena {i}: personagem “{nome}” não está em 'personagens' "
                                     f"(cadastrados: {', '.join(r.personagens) or 'nenhum'}).")
                cena.personagens.append(p.nome)
        if not 0.25 <= cena.velocidade_video <= 4:
            raise ValueError(f"Cena {i}: velocidade_video deve ficar entre 0.25 e 4.")
        if cena.narracao_audio and cena.falas:
            raise ValueError(f"Cena {i}: 'narracao_audio' é uma gravação inteira da cena e não combina com 'falas' "
                             "(dublagem por personagem). Use uma ou outra.")
        if cena.narracao_audio and not (cena.narracao or cena.visual or cena.imagem or cena.video or cena.busca):
            raise ValueError(f"Cena {i}: com 'narracao_audio', descreva a imagem em 'visual' (ou use 'imagem'/'video'/'busca'): "
                             "sem o texto da narração o programa não tem o que mostrar.")
        if not (cena.narracao or cena.falas or cena.visual or cena.imagem or cena.video or cena.textos
                or cena.narracao_audio):
            raise ValueError(f"Cena {i}: preencha ao menos 'narracao', 'falas', 'visual', 'imagem' ou 'video'.")
        if not (cena.visual or cena.imagem or cena.video):
            cena.visual = cena.texto_falado or " ".join(t.texto for t in cena.textos)
        try:
            animacao.validar_camera(cena.camera)
        except ValueError as e:
            raise ValueError(f"Cena {i}: {e}") from None
        r.cenas.append(cena)

    r.trilhas = _trilhas(dados.get("trilhas"), len(r.cenas))

    if r.abertura and r.cenas:
        r.cenas[0].textos.insert(
            0, Texto(texto=r.titulo, em=0.4, duracao=2.6, posicao="centro",
                     animacao="pop", estilo="titulo", tamanho=1.3)
        )
    return r
