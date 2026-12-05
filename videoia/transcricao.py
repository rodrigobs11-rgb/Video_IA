"""Transcrição local com Whisper (opcional): legendas a partir da fala de um áudio ou vídeo.

  videoia --transcrever fala.mp3            -> fala.srt   (também .ass, .json ou .txt, pela extensão de -o)
  videoia --legendar video.mp4              -> video_legendado.mp4 (legenda animada gravada no vídeo)

Usa o pacote `faster-whisper` (`pip install faster-whisper`), que roda no computador do usuário, sem enviar
o áudio para nenhum serviço. Na primeira vez ele baixa o modelo escolhido (`--modelo-whisper`, padrão
`small`, uns 480 MB; `tiny`/`base` são mais rápidos e erram mais; `medium`/`large-v3` acertam mais e
pedem mais memória e tempo). Os tempos vêm por palavra, então as legendas animadas (classico, destaque, pop)
funcionam como nos roteiros.

O reconhecimento erra (nomes próprios, sotaques, ruído) e não substitui a revisão: abra o .srt e confira.
"""
import json
import tempfile
from pathlib import Path

from . import legendas, tratamento, util

IDIOMAS_AUTO = ("auto", "", None)
SAIDAS = (".srt", ".ass", ".json", ".txt")
PAUSA_FRASE = 0.8            # silêncio (s) que força uma nova linha de legenda
MAX_LINHA = 42               # caracteres por linha de legenda no .srt
MAX_DURACAO = 6.0            # segundos por linha de legenda no .srt


# ---------------------------------------------------------------- reconhecimento


def _faster_whisper(arquivo: Path, idioma, modelo: str) -> list[tuple[float, float, str]]:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("A transcrição precisa do pacote opcional faster-whisper. Instale com: "
                           "pip install faster-whisper (o modelo é baixado na primeira vez que for usado).") from None
    try:
        m = WhisperModel(modelo, device="auto", compute_type="auto")
        segmentos, _ = m.transcribe(str(arquivo), language=None if idioma in IDIOMAS_AUTO else idioma,
                                    word_timestamps=True, vad_filter=True)
        palavras = []
        for seg in segmentos:
            util.verificar()                                   # permite cancelar entre trechos
            for p in seg.words or []:
                palavras.append((float(p.start), float(p.end), str(p.word)))
    except util.Cancelado:
        raise
    except Exception as e:                                      # modelo não baixou, memória, áudio ilegível…
        raise RuntimeError(f"O Whisper falhou ({modelo}): {e}") from e
    return palavras


def limpar(palavras) -> list[tuple[float, float, str]]:
    """Tira palavras vazias e garante tempos crescentes, com duração positiva."""
    saida, anterior = [], 0.0
    for ini, fim, txt in palavras:
        txt = str(txt).strip()
        if not txt:
            continue
        ini = max(float(ini), anterior)
        fim = max(float(fim), ini + 0.05)
        saida.append((ini, fim, txt))
        anterior = ini
    return saida


def transcrever(arquivo, idioma="pt", modelo="small", motor=None) -> list[tuple[float, float, str]]:
    """[(inicio, fim, palavra)] em segundos. `motor` (arquivo, idioma, modelo) troca o Whisper (testes)."""
    arquivo = Path(arquivo)
    if not arquivo.is_file():
        raise ValueError(f"Arquivo não encontrado: {arquivo}")
    palavras = limpar((motor or _faster_whisper)(arquivo, idioma, modelo))
    if not palavras:
        raise ValueError("Nenhuma fala foi reconhecida nesse arquivo (silêncio, só música ou idioma errado: "
                         "tente --idioma-audio com o código certo, como en ou es).")
    return palavras


# ---------------------------------------------------------------- formatos


def frases(palavras, max_chars=MAX_LINHA, max_dur=MAX_DURACAO, pausa=PAUSA_FRASE) -> list[tuple[float, float, str]]:
    """Agrupa palavras em linhas de legenda: [(inicio, fim, texto)]."""
    saida, atual = [], []

    def fechar():
        if atual:
            saida.append((atual[0][0], atual[-1][1], " ".join(p[2] for p in atual)))
            atual.clear()

    for p in palavras:
        if atual:
            tam = sum(len(x[2]) + 1 for x in atual) + len(p[2])
            if tam > max_chars or p[1] - atual[0][0] > max_dur or p[0] - atual[-1][1] > pausa:
                fechar()
        atual.append(p)
        if p[2].endswith(legendas.FIM_FRASE):
            fechar()
    fechar()
    return saida


def _tempo_srt(s: float) -> str:
    ms = int(round(max(0.0, s) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    sec, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"


def para_srt(palavras) -> str:
    blocos = []
    for i, (ini, fim, txt) in enumerate(frases(palavras), 1):
        blocos.append(f"{i}\n{_tempo_srt(ini)} --> {_tempo_srt(fim)}\n{txt}\n")
    return "\n".join(blocos)


def para_ass(palavras, w: int, h: int, cfg: legendas.CfgLegenda, destino: Path) -> int:
    """Escreve o .ass animado (classico, destaque ou pop). Devolve o número de eventos."""
    return legendas.escrever(destino, w, h, cfg, [(palavras, palavras[-1][1] + 0.5)], [])


def escrever(palavras, destino: Path, w: int = 1920, h: int = 1080, cfg: legendas.CfgLegenda | None = None) -> Path:
    """Grava no formato da extensão de `destino`: .srt, .ass, .json (palavra a palavra) ou .txt."""
    destino = Path(destino)
    ext = destino.suffix.lower()
    if ext not in SAIDAS:
        raise ValueError(f"Formato de saída não suportado: '{destino.suffix}'. Use {', '.join(SAIDAS)}.")
    if ext == ".srt":
        destino.write_text(para_srt(palavras), encoding="utf-8")
    elif ext == ".ass":
        para_ass(palavras, w, h, cfg or legendas.CfgLegenda(), destino)
    elif ext == ".json":
        destino.write_text(json.dumps([[round(a, 3), round(b, 3), t] for a, b, t in palavras],
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        destino.write_text("\n".join(t for _, _, t in frases(palavras)) + "\n", encoding="utf-8")
    return destino


# ---------------------------------------------------------------- vídeo


def _sonda(video: Path) -> tuple[int, int, bool]:
    """(largura, altura, tem_audio) do vídeo, pelo ffprobe."""
    r = util.rodar(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                    "-of", "json", video])
    try:
        fluxos = json.loads(r.stdout).get("streams", [])
    except ValueError:
        fluxos = []
    vid = next((f for f in fluxos if f.get("codec_type") == "video" and f.get("width")), None)
    if vid is None:
        raise ValueError(f"'{video.name}' não tem imagem: --legendar precisa de um vídeo (para só o texto, use --transcrever).")
    return int(vid["width"]), int(vid["height"]), any(f.get("codec_type") == "audio" for f in fluxos)


def legendar_video(video, saida=None, idioma="pt", modelo="small", cfg: legendas.CfgLegenda | None = None,
                   motor=None, codificacao=("veryfast", "21")) -> Path:
    """Transcreve a fala do vídeo e grava a legenda animada nele. O vídeo original não é alterado."""
    video = Path(video)
    if not video.is_file():
        raise ValueError(f"Vídeo não encontrado: {video}")
    util.exigir_ffmpeg()
    w, h, tem_audio = _sonda(video)
    if not tem_audio:
        raise ValueError(f"'{video.name}' não tem áudio, então não há fala para legendar.")
    saida = (Path(saida) if saida else video.with_name(video.stem + "_legendado.mp4")).resolve()
    if saida.resolve() == video.resolve():
        raise ValueError("A saída não pode ser o próprio vídeo de entrada.")
    palavras = transcrever(video, idioma, modelo, motor)
    with tempfile.TemporaryDirectory(prefix="videoia_leg_") as tmp:
        tmp = Path(tmp)
        para_ass(palavras, w, h, cfg or legendas.CfgLegenda(), tmp / "leg.ass")
        preset, crf = codificacao
        util.escrever_atomico(saida, lambda t: util.rodar(
            ["ffmpeg", "-y", "-v", "error", "-i", video.resolve(), "-vf", "subtitles=leg.ass",
             "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", preset, "-crf", crf,
             "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", "-f", "mp4", t], cwd=tmp))
    return saida


# ---------------------------------------------------------------- gravação própria numa cena


def preparar_gravacao(r, i: int, cena, trabalho: Path, log=print, motor=None) -> tuple[Path, str]:
    """Prepara a gravação do usuário (`narracao_audio`) de uma cena: (wav, texto).

    Converte o arquivo para WAV no cache e grava os tempos das palavras ao lado (`.palavras.json`), no formato
    que as legendas já usam. Com `gravacao: {whisper: true}` os tempos e, se a cena não tem `narracao`, o próprio
    texto vêm do Whisper; sem ele, a legenda usa o texto da `narracao` com tempos estimados (como no eSpeak) e,
    sem texto, a cena fica sem legenda. O texto devolvido é "" quando não há nenhum."""
    from . import audio
    src = (r.pasta / cena.narracao_audio).expanduser()
    if not src.is_file():
        raise ValueError(f"Cena {i}: gravação não encontrada: {src}")
    cfg = getattr(r, "gravacao", None) or {}
    whisper = bool(cfg.get("whisper"))
    nivel = cfg.get("tratar", "suave")                       # False = usa a gravação como está
    texto = cena.texto_falado
    st = src.stat()
    chave = util.hash_curto(src.name, st.st_size, st.st_mtime_ns, texto, whisper, cfg.get("idioma"), cfg.get("modelo"),
                            nivel, tratamento.VERSAO if nivel else "")
    wav = trabalho / f"voz_{i:02d}_g{chave}.wav"
    js = wav.with_suffix(".palavras.json")
    if not (wav.exists() and wav.stat().st_size > 0):
        y = audio.carregar(src)
        if nivel:
            y, rel = tratamento.tratar(y, audio.SR, nivel)
            log(f"   cena {i}: " + tratamento.texto(rel).replace("\n", "\n   "))
        util.escrever_atomico(wav, lambda t: audio.salvar_wav(t, y))
    if whisper:
        if not js.exists():
            log(f"   cena {i}: transcrevendo a gravação com o Whisper ({cfg.get('modelo', 'small')})...")
            palavras = transcrever(src, cfg.get("idioma", "pt"), cfg.get("modelo", "small"), motor)
            util.escrever_atomico(js, lambda t: Path(t).write_text(
                json.dumps([[round(a, 3), round(b - a, 3), w] for a, b, w in palavras], ensure_ascii=False), encoding="utf-8"))
        if not texto:
            texto = " ".join(p[2] for p in json.loads(js.read_text(encoding="utf-8")))
    return wav, texto
