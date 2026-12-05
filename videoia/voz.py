"""Dublagem / narração (text-to-speech) com vários motores.

Motores:
  edge      -> edge-tts (vozes neurais da Microsoft, grátis, precisa de internet)
  piper     -> Piper local/offline (você informa o modelo .onnx em 'voz')
  espeak    -> eSpeak NG local/offline (voz robótica, mas funciona sem internet)
  silencio  -> sem voz (só estima a duração; útil para testar o pipeline)
  openai    -> servidor de voz "estilo OpenAI" (POST /audio/speech): a API da OpenAI ou servidores locais
               como Kokoro-FastAPI; endereço/chave só em VIDEOIA_TTS_URL, VIDEOIA_TTS_KEY (ou OPENAI_API_KEY)
  elevenlabs-> ElevenLabs (ELEVENLABS_API_KEY; a voz é o voice_id, em `tts: {voz: ...}` ou na fala/personagem)
  auto      -> tenta edge, depois espeak, depois silencio (os serviços pagos nunca entram sozinhos)

Pausas: "[pausa: 1.5s]" no texto da fala (ou [pause: 1s]) insere silêncio exato naquele ponto, em qualquer motor.

Emoções (`emocao` na fala) mexem em velocidade, tom e volume. No edge-tts e no eSpeak
o efeito é real, mas sutil: são ajustes de prosódia, não atuação. O Piper ignora.
Vozes por personagem: cada personagem pode ter `voz`; sem ela, escolhemos uma voz
pt-BR diferente da do narrador (edge-tts).
"""
import asyncio
import dataclasses
import json
import threading
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from . import util

MOTORES = ("auto", "kokoro", "edge", "piper", "espeak", "silencio", "openai", "elevenlabs")
SERVICOS = ("openai", "elevenlabs")      # pagos/externos: só entram quando pedidos
URL_TTS = "https://api.openai.com/v1"
URL_ELEVEN = "https://api.elevenlabs.io"
VOZES_OPENAI = ("alloy", "nova", "onyx", "shimmer", "echo", "fable", "ash", "sage")
GAP_FALAS = 0.30          # pausa entre falas de personagens diferentes (s)
GAP_MESMO = 0.18          # pausa entre falas seguidas do mesmo personagem

# emoção -> ajustes: taxa (% de velocidade), tom (Hz), volume (%)
EMOCOES = {
    "neutra":   dict(taxa=0,   tom=0,   volume=0),
    "alegre":   dict(taxa=8,   tom=18,  volume=5),
    "triste":   dict(taxa=-16, tom=-22, volume=-12),
    "raiva":    dict(taxa=10,  tom=-5,  volume=25),
    "medo":     dict(taxa=16,  tom=28,  volume=-6),
    "surpresa": dict(taxa=6,   tom=34,  volume=12),
    "sussurro": dict(taxa=-10, tom=-8,  volume=-45),
    "calma":    dict(taxa=-10, tom=-6,  volume=-5),
    "misterio": dict(taxa=-12, tom=-14, volume=-15),
}
ALIASES_EMOCAO = {
    "normal": "neutra", "neutro": "neutra", "feliz": "alegre", "alegria": "alegre",
    "animado": "alegre", "animada": "alegre", "tristeza": "triste", "chorando": "triste",
    "bravo": "raiva", "brava": "raiva", "irritado": "raiva", "irritada": "raiva", "grito": "raiva",
    "assustado": "medo", "assustada": "medo", "surpreso": "surpresa", "surpresa": "surpresa",
    "sussurrando": "sussurro", "baixinho": "sussurro", "tranquilo": "calma", "tranquila": "calma",
    "suspense": "misterio", "misterioso": "misterio", "misteriosa": "misterio", "mistério": "misterio",
}


def _estimar(texto: str, velocidade: float) -> float:
    return max(1.2, len(texto.split()) / (2.6 * velocidade))


def _taxa_edge(velocidade: float, extra_pct: int = 0) -> str:
    pct = round((velocidade - 1.0) * 100) + extra_pct
    return f"{max(-50, min(100, pct)):+d}%"


def _ajustes(emocao):
    return EMOCOES.get(emocao or "neutra", EMOCOES["neutra"])


def _edge(texto, voz, velocidade, destino: Path, emocao=None, tom=0):
    """Gera o MP3 e devolve os tempos de cada palavra [[inicio, duracao, palavra], ...]."""
    import edge_tts

    aj = _ajustes(emocao)
    hz = max(-100, min(100, aj["tom"] + int(tom)))
    vol = max(-90, min(50, aj["volume"]))

    async def _go():
        com = edge_tts.Communicate(texto, voz, rate=_taxa_edge(velocidade, aj["taxa"]),
                                   volume=f"{vol:+d}%", pitch=f"{hz:+d}Hz",
                                   boundary="WordBoundary")
        palavras = []
        with open(destino, "wb") as f:
            async for ch in com.stream():
                if ch["type"] == "audio":
                    f.write(ch["data"])
                elif ch["type"] == "WordBoundary":
                    # edge-tts informa tempos em unidades de 100 ns
                    palavras.append([ch["offset"] / 1e7, ch["duration"] / 1e7, ch["text"]])
        return palavras

    ultimo = None
    for tentativa in range(3):
        try:
            palavras = asyncio.run(asyncio.wait_for(_go(), timeout=60))
            if destino.exists() and destino.stat().st_size > 0:
                return palavras
        except Exception as e:  # rede, timeout, voz inexistente...
            ultimo = e
            time.sleep(1.5 * (tentativa + 1))
    raise RuntimeError(f"edge-tts falhou: {ultimo}")


def palavras_da_fala(arquivo: Path, texto: str, dur_fala: float) -> list[tuple[float, float, str]]:
    """[(inicio, fim, palavra)] relativos ao começo da fala.

    Usa os tempos reais do edge-tts quando existem; senão estima pelo tamanho
    de cada palavra (com pausa extra após vírgulas e pontos).
    """
    tokens = texto.split()
    js = arquivo.with_suffix(".palavras.json")
    if js.exists():
        try:
            reais = json.loads(js.read_text(encoding="utf-8"))
            if reais:
                if len(reais) == len(tokens):   # mantém a pontuação original
                    textos = tokens
                else:
                    textos = [p[2] for p in reais]
                return [(p[0], p[0] + p[1], t) for p, t in zip(reais, textos)]
        except (ValueError, OSError, IndexError):
            pass

    if not tokens:
        return []
    base, span = _extensao_da_voz(arquivo, dur_fala)     # onde a voz realmente está no arquivo
    pesos = []
    for t in tokens:
        extra = 6 if t.endswith((".", "!", "?", "…")) else 3 if t.endswith((",", ";", ":")) else 0
        pesos.append(len(t) + 1 + extra)
    pesos[-1] = len(tokens[-1]) + 1                       # a pausa depois da última palavra não conta
    total, acum, saida = sum(pesos), 0.0, []
    for t, p in zip(tokens, pesos):
        ini = base + span * acum / total
        fim = base + span * (acum + len(t) + 1) / total   # a pausa vem depois da palavra
        saida.append((ini, min(fim, base + span), t))
        acum += p
    return saida


def _extensao_da_voz(arquivo: Path, dur_fala: float) -> tuple[float, float]:
    """(início, duração) da parte falada do arquivo, ignorando silêncio nas pontas.

    O eSpeak/Piper não informam o tempo das palavras; estimamos espalhando-as pelo trecho em
    que há voz de verdade, em vez do arquivo inteiro (que tem silêncio antes e depois)."""
    try:
        import numpy as np
        from . import audio
        y = audio.carregar(arquivo).mean(axis=1)
        hop = int(0.01 * audio.SR)
        n = len(y) // hop
        if n < 5:
            return 0.0, dur_fala
        env = np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
        if env.max() < 1e-4:                               # arquivo mudo (motor "silencio")
            return 0.0, dur_fala
        ativo = np.flatnonzero(env > 0.04 * env.max())
        ini, fim = ativo[0] * 0.01, (ativo[-1] + 1) * 0.01
        if fim - ini < 0.2 * dur_fala:
            return 0.0, dur_fala
        return float(ini), float(min(fim, dur_fala) - ini)
    except Exception:
        return 0.0, dur_fala


def _espeak(texto, velocidade, destino: Path, emocao=None, tom=0, genero=None):
    exe = shutil.which("espeak-ng") or shutil.which("espeak")
    if not exe:
        raise RuntimeError("espeak-ng não está instalado")
    aj = _ajustes(emocao)
    vel = int(max(80, min(400, 165 * velocidade * (1 + aj["taxa"] / 100))))
    pitch = int(max(0, min(99, 50 + (aj["tom"] + tom))))   # no eSpeak 1 ponto de tom ≈ 1 Hz, como no edge
    amp = int(max(10, min(200, 100 + aj["volume"])))
    util.rodar([exe, "-v", "pt-br+f3" if genero == "f" else "pt-br",
                "-s", vel, "-p", pitch, "-a", amp, "-w", destino, texto])


# ------------------------------------------------------------ kokoro (voz neural offline, pt-BR)

VOZES_PT_GENERO = {"pf_dora": "f", "pm_alex": "m", "pm_santa": "m"}
_TRAVA_KOKORO = threading.Lock()
_KOKORO: dict = {}            # pasta -> modelo carregado (carregar leva ~1 s; fica em memória durante a execução)
# voz do edge-tts -> voz do Kokoro de mesmo gênero (só há 1 feminina e 2 masculinas em pt-BR)
_PAR_KOKORO = {"pt-BR-AntonioNeural": "pm_alex", "pt-BR-FranciscaNeural": "pf_dora", "pt-BR-ThalitaNeural": "pf_dora",
               "pt-PT-DuarteNeural": "pm_santa", "pt-PT-RaquelNeural": "pf_dora"}


def kokoro_disponivel(pasta=None) -> bool:
    """Pacote kokoro-onnx importável e modelo instalado (`videoia --instalar-voz`)."""
    from . import voz_baixar
    return voz_baixar.pacote_ok() and voz_baixar.instalado(pasta)


def kokoro_liberar():
    _KOKORO.clear()


def _modelo_kokoro(pasta=None):
    from . import voz_baixar
    chave = str(Path(pasta) if pasta else voz_baixar.pasta_padrao())
    with _TRAVA_KOKORO:                                      # cenas dubladas em paralelo não carregam o modelo duas vezes
        if chave not in _KOKORO:
            if not voz_baixar.pacote_ok():
                raise RuntimeError("o pacote kokoro-onnx não está instalado (pip install kokoro-onnx)")
            modelo, vozes = voz_baixar.arquivos(pasta)
            if not (modelo.is_file() and vozes.is_file()):
                raise RuntimeError("o modelo Kokoro não está instalado: rode `videoia --instalar-voz`")
            from kokoro_onnx import Kokoro
            _KOKORO[chave] = Kokoro(str(modelo), str(vozes))
    return _KOKORO[chave]


def voz_kokoro(voz, genero=None, tom=0) -> str:
    """Nome da voz do Kokoro para o pedido: nome já do Kokoro, par de uma voz do edge-tts ou, pelo gênero, a padrão.
    Masculino com `tom` negativo usa pm_santa (a outra masculina), para dois personagens não soarem iguais."""
    from . import voz_baixar
    if voz in voz_baixar.VOZES_PT:
        return voz
    g = genero or _genero_da_voz(voz)
    par = _PAR_KOKORO.get(voz)
    if par and (genero is None or genero == VOZES_PT_GENERO[par]):
        base = par                                     # o personagem pediu o mesmo gênero da voz: usa o par dela
    else:
        base = "pf_dora" if g == "f" else "pm_alex"
    if base == "pm_alex" and tom < 0:
        return "pm_santa"
    return base


def kokoro_gerar(texto, voz, velocidade, emocao=None, genero=None, tom=0, pasta=None):
    """(áudio float32 mono, taxa) falado pelo Kokoro. A emoção muda velocidade e volume (o modelo não tem tom)."""
    m = _modelo_kokoro(pasta)
    aj = _ajustes(emocao)
    vel = float(max(0.5, min(2.0, velocidade * (1 + aj["taxa"] / 100))))
    try:
        y, sr = m.create(texto, voice=voz_kokoro(voz, genero, tom), speed=vel, lang="pt-br")
    except ValueError as e:                                  # texto sem nada para falar (só pontuação/símbolos)
        raise RuntimeError(f"o Kokoro não achou o que falar em {texto[:40]!r}: {e}") from None
    y = np.asarray(y, dtype=np.float32)
    if aj["volume"]:
        y = np.clip(y * np.float32(10 ** (aj["volume"] * 0.2 / 20)), -1.0, 1.0)      # ±% do edge -> poucos dB
    return y, int(sr)


def _kokoro(texto, voz, velocidade, destino: Path, emocao=None, tom=0, genero=None):
    y, sr = kokoro_gerar(texto, voz, velocidade, emocao, genero, tom)
    if len(y) == 0:
        raise RuntimeError("o Kokoro devolveu áudio vazio")
    wavfile.write(str(destino), sr, (np.clip(y, -1, 1) * 32767).astype(np.int16))


def _piper(texto, modelo, destino: Path):
    exe = shutil.which("piper")
    if not exe:
        raise RuntimeError("piper não está instalado (pip install piper-tts)")
    r = subprocess.run([exe, "--model", modelo, "--output_file", str(destino)],
                       input=texto, text=True, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"piper falhou: {r.stderr[-500:]}")


def _url_servico(var: str, padrao: str) -> str:
    from urllib.parse import urlparse
    url = (os.environ.get(var) or padrao).rstrip("/")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"{var} inválida: {url!r}")
    return url


def _escrever_resposta(r, destino: Path, quem: str):
    if r.status_code >= 400:
        try:
            det = r.json()
            det = (det.get("error") or det.get("detail") or det)
            det = det.get("message", det) if isinstance(det, dict) else det
        except ValueError:
            det = r.text[:200]
        raise RuntimeError(f"{quem} respondeu {r.status_code}: {str(det)[:200]}")
    if not r.content:
        raise RuntimeError(f"{quem} devolveu áudio vazio")
    Path(destino).write_bytes(r.content)


INSTRUCAO_EMOCAO = {"alegre": "alegre e animada", "triste": "triste e abatida", "raiva": "irritada, firme",
                    "medo": "assustada, trêmula", "surpresa": "surpresa", "sussurro": "sussurrando",
                    "calma": "calma e suave", "misterio": "misteriosa e baixa"}


def _openai_tts(texto, voz_srv, velocidade, destino: Path, emocao=None, modelo="gpt-4o-mini-tts"):
    import requests
    base = _url_servico("VIDEOIA_TTS_URL", URL_TTS)
    chave = os.environ.get("VIDEOIA_TTS_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    if not chave and not re.match(r"https?://(127\.0\.0\.1|localhost|\[::1\])", base):
        raise ValueError("Defina a chave da voz na variável de ambiente VIDEOIA_TTS_KEY (ou OPENAI_API_KEY). "
                         "Ela nunca é lida do roteiro. Servidor local (ex.: Kokoro) dispensa a chave.")
    corpo = {"model": modelo, "input": texto, "voice": voz_srv, "response_format": "mp3",
             "speed": round(max(0.25, min(4.0, float(velocidade))), 3)}
    if emocao in INSTRUCAO_EMOCAO and "gpt-4o" in modelo:
        corpo["instructions"] = f"Fale em português do Brasil, de forma {INSTRUCAO_EMOCAO[emocao]}."
    cab = {"Content-Type": "application/json", **({"Authorization": f"Bearer {chave}"} if chave else {})}
    try:
        r = requests.post(base + "/audio/speech", headers=cab, json=corpo, timeout=180)
    except requests.RequestException as e:
        raise RuntimeError(f"sem conexão com o servidor de voz ({type(e).__name__})") from None
    _escrever_resposta(r, destino, "o servidor de voz")


def _elevenlabs_tts(texto, voice_id, velocidade, destino: Path, modelo="eleven_multilingual_v2"):
    import requests
    chave = os.environ.get("ELEVENLABS_API_KEY")
    if not chave:
        raise ValueError("Defina a chave na variável de ambiente ELEVENLABS_API_KEY. Ela nunca é lida do roteiro.")
    base = _url_servico("VIDEOIA_ELEVENLABS_URL", URL_ELEVEN)
    if not re.fullmatch(r"[A-Za-z0-9]{8,64}", str(voice_id or "")):
        raise ValueError("ElevenLabs precisa do voice_id: escreva `tts: {voz: <voice_id>}` no roteiro "
                         "(ou `voz:` no personagem). Veja os ids na sua conta.")
    corpo = {"text": texto, "model_id": modelo, "voice_settings": {"speed": round(max(0.7, min(1.2, float(velocidade))), 3)}}
    try:
        r = requests.post(f"{base}/v1/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                          headers={"xi-api-key": chave, "Content-Type": "application/json"}, json=corpo, timeout=180)
    except requests.RequestException as e:
        raise RuntimeError(f"sem conexão com a ElevenLabs ({type(e).__name__})") from None
    _escrever_resposta(r, destino, "a ElevenLabs")


def _silencio(texto, velocidade, destino: Path):
    n = int(_estimar(texto, velocidade) * 44100)
    wavfile.write(str(destino), 44100, np.zeros(n, dtype=np.int16))


def sintetizar(texto, base: Path, motor, voz, velocidade, emocao=None, tom=0,
               genero=None, tts=None) -> tuple[Path, str]:
    """Gera a fala e devolve (arquivo, motor realmente usado).

    `base` é o caminho sem extensão; o resultado fica em cache e é reutilizado.
    """
    for ext in (".mp3", ".wav"):
        existente = base.with_suffix(ext)
        if existente.exists() and existente.stat().st_size > 0:
            return existente, motor

    ordem = {
        # offline primeiro: com o modelo Kokoro instalado, a voz não depende de internet
        "auto": (["kokoro"] if kokoro_disponivel() else []) + ["edge", "espeak", "silencio"],
        "kokoro": ["kokoro"], "edge": ["edge"], "piper": ["piper"],
        "espeak": ["espeak"], "silencio": ["silencio"], "openai": ["openai"], "elevenlabs": ["elevenlabs"],
    }[motor]
    tts = tts or {}

    erros = []
    for m in ordem:
        try:
            util.verificar()
            destino = base.with_suffix(".mp3" if m in ("edge", "openai", "elevenlabs") else ".wav")
            achado = {}

            def escrever(tmp, m=m, achado=achado):
                tmp = Path(tmp)
                if m == "edge":
                    achado["palavras"] = _edge(texto, voz, velocidade, tmp, emocao, tom)
                elif m == "openai":
                    _openai_tts(texto, voz, velocidade, tmp, emocao, str(tts.get("modelo") or "gpt-4o-mini-tts"))
                elif m == "elevenlabs":
                    _elevenlabs_tts(texto, voz, velocidade, tmp, str(tts.get("modelo") or "eleven_multilingual_v2"))
                elif m == "kokoro":
                    _kokoro(texto, voz, velocidade, tmp, emocao, tom, genero)
                elif m == "piper":
                    _piper(texto, voz, tmp)
                elif m == "espeak":
                    _espeak(texto, velocidade, tmp, emocao, tom, genero)
                else:
                    _silencio(texto, velocidade, tmp)

            util.escrever_atomico(destino, escrever)
            if m == "edge":
                base.with_suffix(".palavras.json").write_text(
                    json.dumps(achado["palavras"], ensure_ascii=False), encoding="utf-8")
            return destino, m
        except util.Cancelado:
            raise
        except ValueError as e:
            if m in SERVICOS:
                raise                               # chave/voz/endereço errados: outro motor esconderia o erro
            erros.append(f"{m}: {e}" if str(e) else f"{m}: erro de valor")
            continue
        except Exception as e:
            erros.append(f"{m}: {e}")
            continue
    raise RuntimeError("Nenhum motor de voz funcionou:\n  " + "\n  ".join(erros))


# ------------------------------------------------------------ vozes por personagem


def _genero_da_voz(nome):
    for v, g in VOZES_CONHECIDAS:
        if v == nome:
            return "f" if g == "Female" else "m"
    return None


def resolver_voz(r, nome_personagem, motor="auto"):
    """(voz, tom, genero) usados para um personagem (None = narrador)."""
    if motor in SERVICOS:
        return _voz_servico(r, nome_personagem, motor), 0, None
    if not nome_personagem:
        return r.voz, 0, None
    p = r.personagem(nome_personagem)
    if p is None:
        return r.voz, 0, None
    if p.voz:
        return p.voz, p.tom, p.genero or _genero_da_voz(p.voz)
    if motor in ("piper", "espeak", "silencio", "kokoro"):   # esses motores não usam a nossa lista de vozes do edge
        return r.voz, p.tom, p.genero
    ordem = [x.nome for x in r.personagens.values() if not x.voz]
    pos = ordem.index(p.nome) if p.nome in ordem else 0
    genero = p.genero
    pool = [v for v, g in VOZES_CONHECIDAS if v.startswith("pt-BR")
            and (genero is None or ("f" if g == "Female" else "m") == genero)]
    livres = [v for v in pool if v != r.voz]
    escolha = (livres or pool)[pos % len(livres or pool)]
    tom = p.tom
    if escolha == r.voz and not tom:   # só há a voz do narrador: afasta o tom para soar diferente
        tom = 25 if pos % 2 == 0 else -25
    return escolha, tom, genero or _genero_da_voz(escolha)


def _nome_edge(v) -> bool:
    return bool(re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}-\w+Neural", str(v or "")))


def _voz_servico(r, nome_personagem, motor) -> str:
    """Voz do serviço: a do personagem (`voz:`), senão `tts.voz` do roteiro, senão (openai) uma da lista."""
    tts = getattr(r, "tts", None) or {}
    padrao = tts.get("voz") or (r.voz if not _nome_edge(r.voz) else None)
    if nome_personagem:
        p = r.personagem(nome_personagem)
        if p is not None and p.voz and not _nome_edge(p.voz):
            return p.voz
        if p is not None and motor == "openai":
            ordem = list(r.personagens)
            pos = ordem.index(p.nome) if p.nome in ordem else 0
            livres = [v for v in VOZES_OPENAI if v != padrao]
            return livres[pos % len(livres)]
    return padrao or ("alloy" if motor == "openai" else "")


def chave_cena(r, falas, motor):
    """Texto-chave do cache das vozes de uma cena (muda se algo audível mudar)."""
    extra = (motor, sorted((getattr(r, "tts", None) or {}).items())) if motor in SERVICOS else None
    if extra:
        partes = [(f.texto, f.emocao, resolver_voz(r, f.personagem, motor)[0]) for f in falas]
        return util.hash_curto(partes, r.velocidade, extra)
    if len(falas) == 1 and not falas[0].personagem and not falas[0].emocao:
        return util.hash_curto(falas[0].texto, r.voz, r.velocidade, motor)   # igual ao formato antigo
    partes = []
    for f in falas:
        voz, tom, gen = resolver_voz(r, f.personagem, motor)
        partes.append((f.texto, f.emocao, voz, tom, gen))
    return util.hash_curto(partes, r.velocidade, motor)


def _plano_de_falas(falas) -> list:
    """[("fala", Fala) | ("pausa", s)]: as marcas [pausa: Ns] viram silêncio exato no meio da fala."""
    plano = []
    for f in falas:
        for tipo, v in util.partir_pausas(f.texto):
            plano.append(("pausa", v) if tipo == "pausa" else ("fala", dataclasses.replace(f, texto=v)))
    return plano


def sintetizar_cena(r, falas, base: Path, motor):
    """Dubla todas as falas da cena. Devolve (arquivo, motores_usados).

    Uma fala só: arquivo direto. Várias (ou com marcas de pausa): cada trecho é gerado (e guardado em
    cache) separadamente e depois unido com uma pequena pausa; os tempos das palavras são somados
    para as legendas.
    """
    tts = getattr(r, "tts", None) or {}
    com_pausa = any(util.tem_pausas(f.texto) for f in falas)
    if len(falas) == 1 and not com_pausa:
        f = falas[0]
        voz, tom, gen = resolver_voz(r, f.personagem, motor)
        arq, usado = sintetizar(f.texto, base, motor, voz, r.velocidade, f.emocao, tom, gen, tts)
        return arq, {usado}

    final = base.with_suffix(".wav")
    usados = set()
    if final.exists() and final.stat().st_size > 0:
        return final, {motor}
    from . import audio   # import tardio

    pedacos, palavras, t, anterior, canais = [], [], 0.0, None, 2
    for tipo, item in _plano_de_falas(falas):
        if tipo == "pausa":
            pedacos.append(np.zeros((int(item * audio.SR), canais), dtype=np.float32))
            t += item
            anterior = None                      # depois de uma pausa marcada, sem pausa extra
            continue
        f = item
        voz, tom, gen = resolver_voz(r, f.personagem, motor)
        extra = (sorted(tts.items()),) if motor in SERVICOS else ()       # nome igual ao de antes nos outros motores
        sub = base.parent / ("fala_" + util.hash_curto(f.texto, f.emocao, voz, tom, gen,
                                                        r.velocidade, motor, *extra))
        arq, usado = sintetizar(f.texto, sub, motor, voz, r.velocidade, f.emocao, tom, gen, tts)
        usados.add(usado)
        y = audio.carregar(arq)
        canais = y.shape[1]
        dur = len(y) / audio.SR
        if anterior is not None:
            gap = GAP_MESMO if anterior == f.personagem else GAP_FALAS
            pedacos.append(np.zeros((int(gap * audio.SR), y.shape[1]), dtype=y.dtype))
            t += gap
        for a, b, w in palavras_da_fala(arq, f.texto, dur):
            palavras.append([t + a, max(0.01, b - a), w])
        pedacos.append(y)
        t += dur
        anterior = f.personagem
    if not pedacos:
        raise ValueError("a fala está vazia")
    audio.salvar_wav(final, np.concatenate([p.astype(pedacos[0].dtype, copy=False) for p in pedacos]))
    final.with_suffix(".palavras.json").write_text(json.dumps(palavras, ensure_ascii=False),
                                                   encoding="utf-8")
    return final, usados


# vozes pt conhecidas do edge-tts, usadas quando não há internet para consultar a lista
VOZES_CONHECIDAS = [
    ("pt-BR-AntonioNeural", "Male"), ("pt-BR-FranciscaNeural", "Female"),
    ("pt-BR-ThalitaNeural", "Female"),
    ("pt-PT-DuarteNeural", "Male"), ("pt-PT-RaquelNeural", "Female"),
]


def listar_vozes_pt():
    """Devolve ([(nome, genero)], online). Sem internet, usa a lista conhecida."""
    try:
        import edge_tts

        vozes = asyncio.run(asyncio.wait_for(edge_tts.list_voices(), timeout=15))
        achadas = sorted(
            (v["ShortName"], v["Gender"]) for v in vozes if v["Locale"].startswith("pt-")
        )
        if achadas:
            return achadas, True
    except Exception:
        pass
    return VOZES_CONHECIDAS, False
