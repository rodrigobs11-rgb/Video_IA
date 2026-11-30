"""Música e efeitos sonoros sintetizados localmente + mixagem final.

Nada aqui depende de bibliotecas de áudio externas ou de internet: a trilha e os
efeitos são gerados com numpy, então não há problema de direitos autorais.
"""
import math
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.ndimage import uniform_filter1d
from scipy.signal import lfilter, oaconvolve

SR = 44100

# ----------------------------------------------------------------- utilidades


def carregar(caminho, inicio: float = 0.0, duracao: float | None = None) -> np.ndarray:
    """Decodifica qualquer áudio para float32 estéreo 44,1 kHz, shape (n, 2).

    `inicio`/`duracao` (segundos) leem só um trecho do arquivo."""
    cmd = ["ffmpeg", "-v", "error"]
    if inicio:
        cmd += ["-ss", f"{inicio:.3f}"]
    if duracao is not None:
        cmd += ["-t", f"{duracao:.3f}"]
    cmd += ["-i", str(caminho), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"Não consegui ler o áudio de {Path(str(caminho)).name}: "
                           f"{r.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, 2).copy()


def clipe_de_audio(caminho, corte, duracao, volume, fade_in, fade_out, repetir) -> np.ndarray:
    """Prepara um clipe de trilha: trecho, repetição até `duracao`, fades e volume.

    `duracao` None = o tamanho natural do trecho (sem repetir)."""
    ini, fim = corte if corte else (0.0, None)
    trecho = None if fim is None else max(0.05, fim - ini)
    y = carregar(caminho, ini, trecho)
    if len(y) == 0:
        raise RuntimeError(f"{Path(str(caminho)).name} não tem áudio.")
    if duracao is not None:
        n = int(duracao * SR)
        if repetir and len(y) < n:
            y = np.tile(y, (n // len(y) + 1, 1))
        y = y[:n]
    n = len(y)
    for tam, lado in ((fade_in, "in"), (fade_out, "out")):
        k = min(int(tam * SR), n)
        if k > 1:
            rampa = np.linspace(0, 1, k, dtype=np.float32)[:, None]
            if lado == "in":
                y[:k] *= rampa
            else:
                y[-k:] *= rampa[::-1]
    return y * np.float32(volume)


def salvar_wav(caminho, y):
    y = np.clip(y, -1.0, 1.0)
    wavfile.write(str(caminho), SR, (y * 32767).astype(np.int16))


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _t(n):
    return np.arange(n) / SR


def _est(y):
    return np.stack([y, y], axis=1).astype(np.float32)


def _colocar(buf, y, pos):
    """Soma y em buf a partir da amostra pos (recorta se passar do fim)."""
    if pos >= len(buf) or pos + len(y) <= 0:
        return
    ini = max(0, -pos)
    fim = min(len(y), len(buf) - pos)
    buf[pos + ini: pos + fim] += y[ini:fim]


def _lp_variavel(x, alfas, bloco=256):
    """Passa-baixa de um polo com frequência de corte variável no tempo."""
    y = np.empty_like(x)
    ult = 0.0
    for i in range(0, len(x), bloco):
        a = float(alfas[min(i // bloco, len(alfas) - 1)])
        seg = x[i: i + bloco]
        out, _ = lfilter([a], [1, -(1 - a)], seg, zi=[(1 - a) * ult])
        y[i: i + bloco] = out
        ult = out[-1]
    return y


def _norm(y, pico=0.8):
    m = np.abs(y).max()
    return y if m == 0 else y * (pico / m)


# --------------------------------------------------------------------- efeitos


def _whoosh(rng, dur=1.1):
    n = int(dur * SR)
    t = _t(n)
    ruido = rng.standard_normal(n)
    env = np.sin(np.pi * t / dur) ** 2
    blocos = n // 256 + 1
    alfas = 0.015 + 0.5 * np.sin(np.pi * np.linspace(0, 1, blocos)) ** 1.5
    return _est(_norm(_lp_variavel(ruido, alfas) * env, 0.7))


def _riser(rng, dur=2.5):
    n = int(dur * SR)
    t = _t(n)
    ruido = rng.standard_normal(n)
    blocos = n // 256 + 1
    alfas = 0.01 + 0.6 * np.linspace(0, 1, blocos) ** 2
    f = 200 + 1000 * (t / dur) ** 2
    tom = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.4
    y = (_lp_variavel(ruido, alfas) + tom) * (t / dur) ** 2
    y[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))
    return _est(_norm(y, 0.7))


def _ding(rng, dur=1.6):
    t = _t(int(dur * SR))
    y = np.zeros_like(t)
    for mult, amp, queda in ((1, 1.0, 3), (2.76, 0.4, 5), (5.4, 0.15, 8)):
        y += amp * np.sin(2 * np.pi * 880 * mult * t) * np.exp(-queda * t)
    y *= np.minimum(1, t / 0.003)
    return _est(_norm(y, 0.6))


def _click(rng, dur=0.08):
    t = _t(int(dur * SR))
    y = rng.standard_normal(len(t)) * np.exp(-t * 400) * 0.5
    y += np.sin(2 * np.pi * 2200 * t) * np.exp(-t * 250)
    return _est(_norm(y, 0.5))


def _hit(rng, dur=0.9):
    t = _t(int(dur * SR))
    f = 35 + 95 * np.exp(-t * 12)
    y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5)
    ruido = _lp_variavel(rng.standard_normal(len(t)), [0.12]) * np.exp(-t * 25) * 0.5
    return _est(_norm(y + ruido, 0.85))


def _pop(rng, dur=0.14):
    t = _t(int(dur * SR))
    f = 250 + 450 * np.exp(-t * 30)
    y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 28)
    return _est(_norm(y, 0.6))


def _sucesso(rng, dur=1.6):
    n = int(dur * SR)
    buf = np.zeros(n)
    for i, midi in enumerate((72, 76, 79, 84)):
        t = _t(int(1.0 * SR))
        f = _hz(midi)
        nota = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2.01 * f * t)) * np.exp(-t * 4)
        nota *= np.minimum(1, t / 0.004)
        _colocar(buf, nota, int(i * 0.12 * SR))
    return _est(_norm(buf, 0.6))


def _trovao(rng, dur=3.2):
    n = int(dur * SR)
    t = _t(n)
    ruido = rng.standard_normal(n)
    env = np.minimum(1, t / 0.15) * np.exp(-t * 1.1) * (1 + 0.6 * np.sin(2 * np.pi * 3.1 * t) * np.exp(-t))
    y = _lp_variavel(ruido, [0.04 + 0.03 * np.exp(-3 * k * 256 / SR) for k in range(n // 256 + 1)]) * env
    return _est(_norm(y, 0.85))


def _passos(rng, dur=2.4):
    n = int(dur * SR)
    buf = np.zeros(n)
    for i in range(6):
        t = _t(int(0.12 * SR))
        passo = _lp_variavel(rng.standard_normal(len(t)), [0.08]) * np.exp(-t * 45)
        passo += 0.4 * np.sin(2 * np.pi * 90 * t) * np.exp(-t * 35)
        _colocar(buf, passo * (0.8 + 0.2 * rng.random()), int((0.1 + i * 0.4 + rng.uniform(-0.02, 0.02)) * SR))
    return _est(_norm(buf, 0.6))


def _porta(rng, dur=1.4):
    """Porta rangendo: tom que desliza com vibração irregular."""
    n = int(dur * SR)
    t = _t(n)
    f = 180 + 260 * np.sin(np.pi * t / dur) ** 1.5 + 25 * np.sin(2 * np.pi * 23 * t)
    y = (np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.35
         + np.sin(2 * np.pi * np.cumsum(f * 2.01) / SR) * 0.2)
    y = _lp_variavel(y, [0.25]) * np.sin(np.pi * t / dur) ** 0.7
    y += rng.standard_normal(n) * 0.03 * np.sin(np.pi * t / dur)
    return _est(_norm(y, 0.55))


def _sino(rng, dur=3.0):
    t = _t(int(dur * SR))
    y = np.zeros_like(t)
    for mult, amp, queda in ((1, 1.0, 1.4), (2.0, 0.6, 1.9), (2.76, 0.5, 2.4), (4.07, 0.25, 3.2), (5.4, 0.15, 4.5)):
        y += amp * np.sin(2 * np.pi * 392 * mult * t) * np.exp(-queda * t)
    y *= np.minimum(1, t / 0.004)
    return _est(_norm(y, 0.6))


def _explosao(rng, dur=2.6):
    t = _t(int(dur * SR))
    ruido = rng.standard_normal(len(t))
    alfas = [0.5 * np.exp(-2.2 * k * 256 / SR) + 0.02 for k in range(len(t) // 256 + 1)]
    y = _lp_variavel(ruido, alfas) * np.exp(-t * 2.2)
    f = 55 + 40 * np.exp(-t * 6)
    y += 0.8 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 3.5)
    y *= np.minimum(1, t / 0.004)
    return _est(_norm(y, 0.9))


def _vidro(rng, dur=1.3):
    n = int(dur * SR)
    buf = np.zeros(n)
    t = _t(int(0.5 * SR))
    for _ in range(14):
        f = rng.uniform(2200, 7500)
        _colocar(buf, np.sin(2 * np.pi * f * t) * np.exp(-t * rng.uniform(12, 30)) * rng.uniform(0.2, 0.7),
                 int(rng.exponential(0.06) * SR))
    buf[:int(0.01 * SR)] += rng.standard_normal(int(0.01 * SR)) * 0.5
    return _est(_norm(buf, 0.6))


EFEITOS = {
    "whoosh": _whoosh, "transicao": _whoosh, "riser": _riser, "ding": _ding,
    "click": _click, "hit": _hit, "impacto": _hit, "pop": _pop, "sucesso": _sucesso,
    "trovao": _trovao, "passos": _passos, "porta": _porta, "sino": _sino,
    "explosao": _explosao, "vidro": _vidro,
}


# --------------------------------------------------------------------- biblioteca de gravações
# Gravações do usuário substituem (ou ampliam) os sons sintéticos:
#   <pasta do roteiro>/sons/ambientes/chuva.mp3   -> ambiente "chuva"  (ou um nome novo, ex.: taverna.wav)
#   <pasta do roteiro>/sons/efeitos/porta.wav     -> efeito "porta"
# Também vale a pasta indicada na variável de ambiente VIDEOIA_SONS (mesma estrutura).
# O programa NÃO traz gravações: use só arquivos que você tenha direito de usar.

EXT_SOM = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus")
SEM_BIBLIOTECA = {"ambientes": {}, "efeitos": {}}


def _chave_som(arquivo: Path) -> str:
    return arquivo.stem.strip().lower().replace(" ", "_")


def biblioteca_de(pasta_roteiro) -> dict:
    """{'ambientes': {nome: Path}, 'efeitos': {nome: Path}} das pastas sons/ conhecidas."""
    import os
    raizes = [Path(pasta_roteiro) / "sons"]
    if os.environ.get("VIDEOIA_SONS"):
        raizes.insert(0, Path(os.environ["VIDEOIA_SONS"]).expanduser())   # a do roteiro vence (vem depois)
    lib = {"ambientes": {}, "efeitos": {}}
    for raiz in raizes:
        for tipo in lib:
            d = raiz / tipo
            if d.is_dir():
                for f in sorted(d.iterdir()):
                    if f.is_file() and f.suffix.lower() in EXT_SOM:
                        lib[tipo][_chave_som(f)] = f
    return lib


def _ambiente_de_arquivo(arquivo: Path, dur, semente) -> np.ndarray:
    """Ambiente a partir de uma gravação: recorta ou repete (com crossfade) até `dur`, volume padronizado."""
    n = max(1, int(dur * SR))
    y = carregar(arquivo)
    if len(y) < SR // 2:
        raise ValueError(f"O áudio {arquivo.name} é curto demais para ser um ambiente (mínimo 0,5 s).")
    rms = float(np.sqrt(np.mean(y ** 2))) or 1.0
    y = y * np.float32(0.12 / rms)
    if len(y) >= n:
        ini = int(np.random.default_rng(semente).integers(0, len(y) - n + 1))
        return y[ini:ini + n].copy()
    xf = min(int(1.0 * SR), len(y) // 3)
    ang = np.linspace(0, np.pi / 2, xf, dtype=np.float32)[:, None]
    entra, sai = np.sin(ang), np.cos(ang)                    # crossfade de potência constante
    saida = np.zeros((n + len(y), 2), dtype=np.float32)
    pos, k = 0, 0
    while pos < n:
        seg = y.copy()
        if k:
            seg[:xf] *= entra
        seg[-xf:] *= sai
        saida[pos:pos + len(seg)] += seg
        pos += len(y) - xf
        k += 1
    return saida[:n]


def _efeito_de_arquivo(arquivo: Path) -> np.ndarray:
    y = carregar(arquivo, duracao=8.0)
    pico = float(np.abs(y).max()) or 1.0
    y = y * np.float32(0.9 / pico)
    f = min(len(y), int(0.02 * SR))
    y[-f:] *= np.linspace(1, 0, f, dtype=np.float32)[:, None]
    return y


def nomes_de_efeitos(sons=None):
    return sorted(set(EFEITOS) | set((sons or SEM_BIBLIOTECA)["efeitos"]))


def gerar_efeito(nome, semente=0, sons=None):
    chave = nome.lower().replace(" ", "_")
    if sons and chave in sons["efeitos"]:                    # a gravação do usuário vence a sintética
        return _efeito_de_arquivo(sons["efeitos"][chave])
    f = EFEITOS.get(chave)
    if f is None:
        raise ValueError(
            f"Efeito sonoro desconhecido: '{nome}'. Disponíveis: {', '.join(nomes_de_efeitos(sons))}"
        )
    return f(np.random.default_rng(semente))


# --------------------------------------------------------------------- sons ambientes
# Texturas sintéticas (ruído filtrado + eventos aleatórios). Servem de fundo discreto;
# não substituem gravações reais — para isso use uma trilha de áudio com o seu arquivo.


def _suave(rng, n, seg):
    """Curva aleatória lenta (0 a 1), variando em torno de `seg` segundos."""
    pts = rng.random(max(2, int(n / SR / seg) + 2))
    return np.interp(np.linspace(0, len(pts) - 1, n), np.arange(len(pts)), pts)


def _canal_chuva(rng, n):
    r = rng.standard_normal(n)
    y = r - lfilter([0.08], [1, -0.92], r)               # tira os graves: chiado de chuva
    y = lfilter([0.5], [1, -0.5], y)
    gotas = np.zeros(n)
    idx = rng.integers(0, n, int(n / SR * 40))
    gotas[idx] = rng.standard_normal(len(idx)) * 3
    gotas = lfilter([0.3], [1, -0.7], gotas)
    return y * (0.8 + 0.4 * _suave(rng, n, 4)) + 0.5 * gotas


def _canal_vento(rng, n):
    rajada = _suave(rng, n, 3.5)
    alfas = 0.004 + 0.05 * rajada[::256]
    return _lp_variavel(rng.standard_normal(n), alfas) * (0.3 + 1.6 * rajada)


def _canal_mar(rng, n):
    t = _t(n)
    ciclo = rng.uniform(6.5, 8.5)
    onda = (0.5 + 0.5 * np.sin(2 * np.pi * t / ciclo + rng.uniform(0, 6.28))) ** 2.2
    grave = _lp_variavel(rng.standard_normal(n), np.full(n // 256 + 1, 0.012))
    espuma = lfilter([0.25], [1, -0.75], rng.standard_normal(n)) * onda ** 2 * 0.25
    return grave * (0.25 + onda) * 2.5 + espuma


def _canal_fogo(rng, n):
    base = _lp_variavel(rng.standard_normal(n), np.full(n // 256 + 1, 0.02)) * 1.8
    estalos = np.zeros(n)
    for pos in rng.integers(0, max(1, n - 800), int(n / SR * 14)):
        k = int(rng.uniform(0.002, 0.012) * SR)
        estalos[pos:pos + k] += rng.standard_normal(k) * np.exp(-np.arange(k) / (k / 4)) * rng.uniform(0.3, 1.6)
    return base * (0.6 + 0.6 * _suave(rng, n, 1.2)) + estalos


def _gorjeios(rng, n, taxa, graves=False):
    buf = np.zeros(n)
    for pos in rng.integers(0, max(1, n - SR), max(1, int(n / SR * taxa))):
        dur = rng.uniform(0.08, 0.22)
        t = _t(int(dur * SR))
        f0 = rng.uniform(2200, 5200) * (0.5 if graves else 1)
        f = f0 * (1 + rng.uniform(-0.3, 0.4) * t / dur)
        nota = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / dur) ** 2
        for k in range(rng.integers(1, 5)):          # trinados
            _colocar(buf, nota * rng.uniform(0.15, 0.4), int(pos + k * (dur + 0.05) * SR))
    return buf


def _canal_floresta(rng, n):
    return _canal_vento(rng, n) * 0.35 + _gorjeios(rng, n, 0.9)


def _canal_noite(rng, n):
    t = _t(n)
    grilos = np.zeros(n)
    for f in rng.uniform(4200, 5200, 3):
        pulso = (np.sin(2 * np.pi * rng.uniform(22, 30) * t) > 0.2) * (np.sin(2 * np.pi * t / rng.uniform(2, 3.5)) > -0.3)
        grilos += np.sin(2 * np.pi * f * t) * pulso * rng.uniform(0.12, 0.25)
    return grilos + _canal_vento(rng, n) * 0.18


def _canal_cidade(rng, n):
    rumor = _lp_variavel(rng.standard_normal(n), np.full(n // 256 + 1, 0.03)) * 2.0
    carros = np.zeros(n)
    for pos in rng.integers(0, n, max(1, int(n / SR / 5))):
        dur = rng.uniform(2.5, 5.0)
        k = int(dur * SR)
        env = np.sin(np.pi * np.arange(min(k, n - pos)) / k) ** 2
        carros[pos:pos + len(env)] += _lp_variavel(rng.standard_normal(len(env)), [0.07]) * env * rng.uniform(0.8, 2.0)
    return rumor * (0.7 + 0.5 * _suave(rng, n, 6)) + carros


AMBIENTES = {
    "chuva": _canal_chuva, "vento": _canal_vento, "mar": _canal_mar, "fogo": _canal_fogo,
    "floresta": _canal_floresta, "noite": _canal_noite, "cidade": _canal_cidade,
}
ALIASES_AMBIENTE = {"chuvoso": "chuva", "ondas": "mar", "oceano": "mar", "praia": "mar", "fogueira": "fogo",
                    "lareira": "fogo", "mata": "floresta", "natureza": "floresta", "grilos": "noite",
                    "rua": "cidade", "urbano": "cidade", "ventania": "vento"}
SEM_AMBIENTE = ("nenhum", "nenhuma", "sem", "silencio", "none", "")


def nomes_de_ambientes(sons=None):
    return sorted(set(AMBIENTES) | set((sons or SEM_BIBLIOTECA)["ambientes"]))


def nome_ambiente(v, sons=None):
    """Nome canônico do ambiente, "" para nenhum; ValueError se não existir."""
    n = str(v or "").strip().lower().replace(" ", "_")
    if n in SEM_AMBIENTE:
        return ""
    if n in (sons or SEM_BIBLIOTECA)["ambientes"]:
        return n
    n = ALIASES_AMBIENTE.get(n, n)
    if n not in AMBIENTES:
        raise ValueError(f"Ambiente desconhecido: '{v}'. Disponíveis: {', '.join(nomes_de_ambientes(sons))} ou nenhum")
    return n


def gerar_ambiente(nome, dur, semente=0, sons=None) -> np.ndarray:
    """Som ambiente estéreo de `dur` segundos (RMS padronizado, canais independentes)."""
    nome = nome_ambiente(nome, sons)
    if sons and nome in sons["ambientes"]:
        return _ambiente_de_arquivo(sons["ambientes"][nome], dur, semente)
    n = max(1, int(dur * SR))
    rng = np.random.default_rng(semente)
    canais = []
    for _ in range(2):
        c = AMBIENTES[nome](rng, n)
        rms = np.sqrt(np.mean(c ** 2)) or 1.0
        canais.append(c / rms * 0.12)                    # mesmo volume percebido entre ambientes
    return np.stack(canais, axis=1).astype(np.float32)


def montar_ambiente(segmentos, total, semente=1, xf=1.2, sons=None) -> np.ndarray:
    """segmentos: [(inicio, fim, nome)] -> trilha contínua com entrada/saída suaves.

    Cenas seguidas com o mesmo ambiente viram um trecho só (sem emenda)."""
    n = int(total * SR)
    saida = np.zeros((n, 2), dtype=np.float32)
    juntos = []
    for ini, fim, nome in segmentos:
        nome = nome_ambiente(nome, sons)
        if not nome:
            continue
        if juntos and juntos[-1][2] == nome and abs(juntos[-1][1] - ini) < 0.01:
            juntos[-1][1] = fim
        else:
            juntos.append([ini, fim, nome])
    for k, (ini, fim, nome) in enumerate(juntos):
        a, b = max(0.0, ini - xf / 2), min(total, fim + xf / 2)
        y = gerar_ambiente(nome, b - a, semente + 31 * k, sons)
        m = min(int(xf * SR), len(y) // 2)
        rampa = np.linspace(0, 1, m, dtype=np.float32)[:, None]
        if a > 0 or ini > 0:
            y[:m] *= rampa
        if b < total or fim < total:
            y[-m:] *= rampa[::-1]
        _colocar(saida, y, int(a * SR))
    return saida


# --------------------------------------------------------------------- música

ACORDES = {
    "M": [0, 4, 7], "m": [0, 3, 7], "M7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10], "sus2": [0, 2, 7],
}

HUMORES = {
    "calmo": dict(bpm=68, prog=[(48, "M7"), (45, "m7"), (41, "M7"), (43, "sus2")],
                  pad="sine", arp=0.5, drums=None, pulso=False),
    "inspirador": dict(bpm=84, prog=[(50, "M"), (57, "M"), (47, "m"), (55, "M")],
                       pad="saw", arp=0.5, drums="leve", pulso=False),
    "epico": dict(bpm=92, prog=[(45, "m"), (41, "M"), (48, "M"), (43, "M")],
                  pad="saw", arp=None, drums="forte", pulso=True),
    "alegre": dict(bpm=112, prog=[(48, "M"), (43, "M"), (45, "m"), (41, "M")],
                   pad="sine", arp=0.25, drums="leve", pulso=False),
    "tenso": dict(bpm=78, prog=[(50, "m"), (46, "M"), (43, "m"), (45, "M")],
                  pad="saw", arp=None, drums=None, pulso=True),
}
ALIASES = {
    "calm": "calmo", "suave": "calmo", "relaxante": "calmo",
    "epic": "epico", "épico": "epico", "dramatico": "epico", "dramático": "epico",
    "happy": "alegre", "animado": "alegre", "feliz": "alegre",
    "suspense": "tenso", "misterioso": "tenso", "tense": "tenso",
    "inspiring": "inspirador", "motivacional": "inspirador",
}


def humores_disponiveis():
    return sorted(HUMORES)


def _onda(f, n, tipo):
    t = _t(n)
    if tipo == "saw":
        y = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, 7)) * 0.5
        y += sum(np.sin(2 * np.pi * f * 1.004 * k * t) / k for k in range(1, 5)) * 0.4
        return y * 0.6
    return np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * 2 * f * t) \
        + 0.08 * np.sin(2 * np.pi * 3 * f * t)


def _env(n, ataque, rel):
    i = np.arange(n)
    a = max(1, int(ataque * SR))
    r = max(1, int(rel * SR))
    return np.minimum(1.0, i / a) * np.minimum(1.0, (n - 1 - i) / r)


def _pluck(f, dur=0.5):
    t = _t(int(dur * SR))
    y = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t)) * np.exp(-t * 7)
    return y * np.minimum(1, t / 0.004)


def _kick():
    t = _t(int(0.3 * SR))
    f = 45 + 90 * np.exp(-t * 35)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 11)


def _snare(rng):
    t = _t(int(0.2 * SR))
    return (np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-t * 22) * 0.5
            + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25) * 0.4)


def _hat(rng):
    t = _t(int(0.06 * SR))
    return np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-t * 80)


def _reverb(y, rng, seg=1.5, queda=0.45, mistura=0.3):
    t = _t(int(seg * SR))
    ir = rng.standard_normal(len(t)) * np.exp(-t / queda)
    ir /= np.abs(ir).sum() ** 0.5 * 12
    umido = oaconvolve(y, ir)[: len(y)]
    return y * (1 - mistura * 0.5) + umido * mistura * 3


def gerar_musica(humor, dur, semente=1) -> np.ndarray:
    """Gera uma trilha estéreo (n, 2) de `dur` segundos para o humor pedido."""
    humor = ALIASES.get(humor.lower(), humor.lower())
    if humor not in HUMORES:
        raise ValueError(
            f"Humor de música desconhecido: '{humor}'. Use: {', '.join(humores_disponiveis())}"
        )
    cfg = HUMORES[humor]
    rng = np.random.default_rng(semente)
    n = int((dur + 4) * SR)
    buf = np.zeros(n)
    beat = 60.0 / cfg["bpm"]
    compasso = 4 * beat

    n_compassos = int((dur + 4) / compasso) + 1
    for c in range(n_compassos):
        raiz, tipo = cfg["prog"][c % len(cfg["prog"])]
        notas = [raiz + 12 + i for i in ACORDES[tipo]]
        ini = int(c * compasso * SR)

        # pad (acorde sustentado)
        nn = int((compasso + 0.5) * SR)
        for m in notas:
            _colocar(buf, _onda(_hz(m), nn, cfg["pad"]) * _env(nn, 0.5, 0.9) * 0.10, ini)

        # baixo
        if cfg["pulso"]:
            for k in range(8):
                nb = int(beat * 0.5 * SR)
                y = np.sin(2 * np.pi * _hz(raiz - 12) * _t(nb)) * _env(nb, 0.01, 0.08) * 0.32
                _colocar(buf, y, ini + int(k * beat * 0.5 * SR))
        else:
            nb = int((compasso + 0.2) * SR)
            y = np.sin(2 * np.pi * _hz(raiz - 12) * _t(nb)) * _env(nb, 0.2, 0.5) * 0.26
            _colocar(buf, y, ini)

        # arpejo
        if cfg["arp"]:
            passo = cfg["arp"] * beat
            seq = [raiz + 24 + i for i in ACORDES[tipo]]
            seq = seq + seq[-2:0:-1]
            for k in range(int(compasso / passo)):
                _colocar(buf, _pluck(_hz(seq[k % len(seq)])) * 0.17,
                         ini + int(k * passo * SR))

        # bateria (entra a partir do 2º compasso)
        if cfg["drums"] and c >= 1:
            forte = cfg["drums"] == "forte"
            for b in range(4):
                pos = ini + int(b * beat * SR)
                if forte or b in (0, 2):
                    _colocar(buf, _kick() * (0.55 if forte else 0.4), pos)
                if forte and b in (1, 3):
                    _colocar(buf, _snare(rng) * 0.35, pos)
                for meio in (0, 1):
                    _colocar(buf, _hat(rng) * (0.10 if forte else 0.06),
                             pos + int(meio * beat * 0.5 * SR))

    # estéreo + reverb
    esq = _reverb(buf, rng)
    dir_ = _reverb(np.roll(buf, int(0.012 * SR)), rng)
    y = np.stack([esq, dir_], axis=1)[: int(dur * SR)]
    # mesmo volume percebido para todos os humores (RMS fixo + limitador suave)
    y = y * (0.2 / max(1e-9, float(np.sqrt((y ** 2).mean()))))
    return (np.tanh(y * 1.2) / 1.2).astype(np.float32)


# ------------------------------------------------------------------- mixagem


def _sem_musica(humor) -> bool:
    return not humor or str(humor).lower() in ("nenhum", "none", "sem")


def _fundir_segmentos(segmentos):
    """Junta segmentos vizinhos com o mesmo humor: [(ini, fim, humor)]."""
    saida = []
    for ini, fim, humor in segmentos:
        h = None if _sem_musica(humor) else ALIASES.get(str(humor).lower(), str(humor).lower())
        if saida and saida[-1][2] == h:
            saida[-1] = (saida[-1][0], fim, h)
        else:
            saida.append((ini, fim, h))
    return saida


def montar_musica(segmentos, total, semente=1, xf=1.6) -> np.ndarray:
    """Trilha contínua que troca de humor entre cenas com crossfade.

    segmentos: [(inicio_s, fim_s, humor ou None)] cobrindo o vídeo todo.
    """
    n = int(total * SR)
    out = np.zeros((n, 2), dtype=np.float32)
    segs = _fundir_segmentos(segmentos)
    for k, (ini, fim, humor) in enumerate(segs):
        if humor is None:
            continue
        primeiro, ultimo = k == 0, k == len(segs) - 1
        a = max(0.0, ini - (0 if primeiro else xf / 2))
        b = min(total, fim + (0 if ultimo else xf / 2))
        if b - a < 0.2:
            continue
        m = gerar_musica(humor, b - a, semente + 7 * k)

        len_in = 1.5 if primeiro else xf
        len_out = 3.0 if ultimo else xf
        fi = min(int(len_in * SR), len(m) // 2)
        fo = min(int(len_out * SR), len(m) // 2)
        # potência constante: seno/cosseno
        m[:fi] *= np.sin(np.linspace(0, np.pi / 2, fi))[:, None].astype(np.float32)
        m[-fo:] *= np.cos(np.linspace(0, np.pi / 2, fo))[:, None].astype(np.float32)
        _colocar(out, m, int(a * SR))
    return out


def mixar_partes(total, narracoes, efeitos, segmentos, volume_musica, semente=1, extras=None,
                 ambientes=None, mix=None, sons=None) -> dict:
    """As partes da mixagem, já com volumes e ducking, ANTES da soma: voz, musica, efeitos, trilhas
    (clipes do usuário) e ambiente. `mixar` é a soma delas (com limite de pico); aqui dá para medir cada uma."""
    mix = {"voz": 1.0, "efeitos": 1.0, "ambiente": 0.3, "ducking": 0.55, **(mix or {})}
    n = int(total * SR)
    if isinstance(segmentos, str) or segmentos is None:
        segmentos = [(0.0, total, segmentos)]

    voz = np.zeros((n, 2), dtype=np.float32)
    for inicio, arr in narracoes:
        _colocar(voz, arr * np.float32(mix["voz"]), int(inicio * SR))

    sfx = np.zeros((n, 2), dtype=np.float32)
    for k, (inicio, nome, vol) in enumerate(efeitos):
        _colocar(sfx, gerar_efeito(nome, semente + k, sons) * 0.55 * vol * mix["efeitos"], int(inicio * SR))

    # ducking: quanto a fala está "ativa" em cada instante (0 a 1)
    env = np.abs(voz).max(axis=1)
    env = uniform_filter1d(env, size=int(0.15 * SR))
    ativo = uniform_filter1d(np.clip(env / 0.03, 0, 1), size=int(0.45 * SR))
    abaixa = (1 - mix["ducking"] * ativo)[:, None].astype(np.float32)
    abaixa_amb = (1 - 0.6 * mix["ducking"] * ativo)[:, None].astype(np.float32)

    musica = montar_musica(segmentos, total, semente)
    if np.abs(musica).max() > 0:
        musica *= volume_musica * abaixa

    trilhas = np.zeros((n, 2), dtype=np.float32)
    for inicio, arr, duck in extras or []:
        buf = np.zeros((n, 2), dtype=np.float32)
        _colocar(buf, arr, int(inicio * SR))
        trilhas += buf * abaixa if duck else buf

    fundo = np.zeros((n, 2), dtype=np.float32)
    if ambientes:
        fundo = montar_ambiente(ambientes, total, semente, sons=sons) * np.float32(mix["ambiente"]) * abaixa_amb
    return {"voz": voz, "musica": musica, "efeitos": sfx, "trilhas": trilhas, "ambiente": fundo}


def somar_partes(partes: dict) -> np.ndarray:
    """Soma as partes na ordem de sempre e limita o pico a 0,95 (sem mexer no resto)."""
    saida = partes["voz"] + partes["musica"] + partes["efeitos"] + partes["trilhas"] + partes["ambiente"]
    pico = np.abs(saida).max()
    if pico > 0.95:
        saida *= 0.95 / pico
    return saida


def mixar(total, narracoes, efeitos, segmentos, volume_musica, semente=1, extras=None,
          ambientes=None, mix=None, sons=None) -> np.ndarray:
    """Mistura narração, efeitos e música (com 'ducking' automático sob a voz).

    narracoes: [(inicio_s, array estéreo)]
    efeitos:   [(inicio_s, nome, volume)]
    segmentos: [(inicio_s, fim_s, humor)] ou apenas um humor (str) para o vídeo todo
    extras:    [(inicio_s, array estéreo, duck)] clipes das trilhas de áudio do usuário;
               com duck=True o clipe abaixa enquanto há fala
    ambientes: [(inicio_s, fim_s, nome)] sons ambientes por cena
    mix:       {voz, efeitos, ambiente, ducking} volumes (1 = normal) e força do ducking (0 a 1)
    sons:      biblioteca de gravações do usuário (veja `biblioteca_de`)
    """
    return somar_partes(mixar_partes(total, narracoes, efeitos, segmentos, volume_musica, semente,
                                     extras, ambientes, mix, sons))


# ------------------------------------------------------------------------- medidor de mixagem

def _db(x: float) -> float:
    return 20 * math.log10(max(x, 1e-9))


def nivel(y) -> dict | None:
    """Pico e volume médio (RMS) em dBFS, contando só os trechos audíveis (abaixo de -60 dB conta como silêncio,
    para a pausa entre falas não \"diluir\" a conta). None se não há som."""
    y = np.asarray(y, dtype=np.float32)
    if y.size == 0 or float(np.abs(y).max()) < 1e-4:
        return None
    mono = y.mean(axis=1) if y.ndim == 2 else y
    janela = SR // 20
    n = len(mono) // janela
    if n == 0:
        return {"pico": _db(float(np.abs(y).max())), "rms": _db(float(np.sqrt(np.mean(np.square(mono)))))}
    pot = np.square(mono[:n * janela]).reshape(n, janela).mean(axis=1)
    audivel = pot > 1e-6
    rms = math.sqrt(float(pot[audivel].mean())) if audivel.any() else math.sqrt(float(pot.mean()))
    return {"pico": _db(float(np.abs(y).max())), "rms": _db(rms)}


def medir_mixagem(partes: dict, final) -> dict:
    """Níveis de cada parte, da mistura final e quanto a música fica abaixo da voz enquanto a voz fala."""
    out = {nome: nivel(y) for nome, y in partes.items()}
    out["final"] = nivel(final)
    voz = np.asarray(partes["voz"]).mean(axis=1)
    janela = SR // 20
    n = len(voz) // janela
    out["musica_sob_voz"] = None
    if n:
        pv = np.square(voz[:n * janela]).reshape(n, janela).mean(axis=1)
        fala = pv > 1e-5
        if fala.sum() >= 4:
            def rms_na_fala(y):
                m = np.asarray(y).mean(axis=1)[:n * janela]
                return math.sqrt(float(np.square(m).reshape(n, janela).mean(axis=1)[fala].mean()))
            v, m = rms_na_fala(partes["voz"]), rms_na_fala(partes["musica"])
            if m > 1e-6:
                out["musica_sob_voz"] = round(_db(v) - _db(m), 1)       # dB que a música fica abaixo da voz
    out["limitada"] = float(np.abs(sum(partes.values())).max()) > 0.95
    return out


def ajustar_volume(y, lufs_atual: float, alvo: float, pico_max_db: float = -1.0, ganho_max_db: float = 12.0):
    """Ganho simples para levar a mistura ao volume-alvo (LUFS) sem passar do pico máximo.
    Devolve (áudio, ganho_aplicado_em_dB, limitado_pelo_pico). Não comprime nem corta: só multiplica."""
    ganho = min(alvo - lufs_atual, ganho_max_db)
    pico = float(np.abs(y).max())
    limitado = False
    if pico > 0 and ganho > 0:
        teto = pico_max_db - _db(pico)
        if ganho > teto:
            ganho, limitado = max(teto, 0.0), True
    if abs(ganho) < 0.1:
        return y, 0.0, limitado
    return (y * np.float32(10 ** (ganho / 20))).astype(np.float32), ganho, limitado


def avisos_de_mixagem(m: dict, lufs: float | None = None) -> list[str]:
    """Orientações curtas a partir das medidas. São referências comuns, não regras: ouça o resultado."""
    av = []
    voz = m.get("voz")
    if voz and voz["rms"] < -28:
        av.append(f"a voz está baixa ({voz['rms']:.0f} dBFS): suba `mixagem: voz:` ou a velocidade/emoção")
    d = m.get("musica_sob_voz")
    if d is not None and d < 10:
        av.append(f"a música fica só {d:.0f} dB abaixo da voz enquanto ela fala (o usual é 12 a 25 dB): "
                  "baixe `musica.volume` ou suba `mixagem: ducking:`")
    if m.get("limitada"):
        av.append("a soma passou do limite e foi comprimida em 0,95: baixe o volume da música, dos efeitos ou do ambiente")
    if lufs is not None and lufs > -9:
        av.append(f"volume geral alto ({lufs:.1f} LUFS; as plataformas costumam normalizar perto de -14)")
    elif lufs is not None and lufs < -26:
        av.append(f"volume geral baixo ({lufs:.1f} LUFS; as plataformas costumam normalizar perto de -14)")
    return av


def texto_mixagem(m: dict, lufs: float | None = None) -> str:
    rot_ = {"voz": "voz", "musica": "música", "efeitos": "efeitos", "ambiente": "ambiente", "trilhas": "trilhas"}
    partes = [f"{rot_[k]} {m[k]['rms']:.0f}" for k in rot_ if m.get(k)]
    fim = m.get("final")
    s = "Mixagem (dBFS médio): " + (", ".join(partes) or "sem som")
    if fim:
        s += f" | final: média {fim['rms']:.0f}, pico {fim['pico']:.1f}"
    if lufs is not None:
        s += f", {lufs:.1f} LUFS"
    return s
