"""Transcrição com Whisper: formatos, legenda gravada no vídeo e a ponte com o faster-whisper.

O reconhecimento em si NÃO é testado (o modelo vem da internet e não roda aqui): o motor é trocado por um falso
que devolve palavras com tempos conhecidos, e o faster-whisper por um módulo falso com o mesmo formato de resposta.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

from _pulo import pular  # noqa: E402
from videoia import cli, legendas, transcricao, util  # noqa: E402

PALAVRAS = [(0.2, 0.5, "Olá"), (0.5, 0.9, "pessoal,"), (0.9, 1.3, "este"), (1.3, 1.6, "é"), (1.6, 2.1, "um"),
            (2.1, 2.6, "teste."), (4.0, 4.4, "Segunda"), (4.4, 4.9, "frase.")]


def _motor(arquivo, idioma, modelo):
    return list(PALAVRAS)


def test_frases_quebram_por_pontuacao_e_pausa():
    f = transcricao.frases(PALAVRAS)
    assert [x[2] for x in f] == ["Olá pessoal, este é um teste.", "Segunda frase."]
    assert f[0][0] == 0.2 and f[0][1] == 2.6
    # sem pontuação final, a pausa longa separa; linhas longas também
    f = transcricao.frases([(0, 1, "a"), (1, 2, "b"), (4, 5, "c")])
    assert [x[2] for x in f] == ["a b", "c"]
    longa = [(i * 0.3, i * 0.3 + 0.3, "palavra") for i in range(20)]
    assert all(len(x[2]) <= 42 for x in transcricao.frases(longa))


def test_srt_tem_numeracao_e_tempos_no_formato():
    srt = transcricao.para_srt(PALAVRAS)
    assert srt.startswith("1\n00:00:00,200 --> 00:00:02,600\nOlá pessoal, este é um teste.\n")
    assert "\n2\n00:00:04,000 --> 00:00:04,900\nSegunda frase.\n" in srt
    assert transcricao._tempo_srt(3661.5) == "01:01:01,500"


def test_limpar_ordena_e_descarta_vazias():
    r = transcricao.limpar([(1, 2, " oi "), (0.5, 0.6, "  "), (0.8, 0.8, "tchau")])
    assert [p[2] for p in r] == ["oi", "tchau"]
    assert all(p[1] > p[0] for p in r) and r[1][0] >= r[0][0]


def test_escrever_cada_formato():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for ext in (".srt", ".ass", ".json", ".txt"):
            d = transcricao.escrever(PALAVRAS, t / f"x{ext}", 1080, 1920, legendas.CfgLegenda("destaque"))
            assert d.stat().st_size > 20
        assert "Dialogue:" in (t / "x.ass").read_text(encoding="utf-8")
        assert json.loads((t / "x.json").read_text(encoding="utf-8"))[0] == [0.2, 0.5, "Olá"]
        assert (t / "x.txt").read_text(encoding="utf-8").splitlines()[1] == "Segunda frase."
        with pytest.raises(ValueError):
            transcricao.escrever(PALAVRAS, t / "x.docx")


def test_transcrever_valida_arquivo_e_fala_vazia():
    with tempfile.TemporaryDirectory() as t:
        with pytest.raises(ValueError, match="não encontrado"):
            transcricao.transcrever(Path(t) / "nada.mp3", motor=_motor)
        f = Path(t) / "a.wav"
        f.write_bytes(b"x")
        with pytest.raises(ValueError, match="Nenhuma fala"):
            transcricao.transcrever(f, motor=lambda *a: [(0, 1, "  ")])
        assert transcricao.transcrever(f, motor=_motor)[0][2] == "Olá"


def test_sem_faster_whisper_o_erro_diz_como_instalar(monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)             # força o ImportError
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "a.wav"
        f.write_bytes(b"x")
        with pytest.raises(RuntimeError, match="pip install faster-whisper"):
            transcricao.transcrever(f)


def test_ponte_com_faster_whisper_usa_palavras_e_idioma(monkeypatch):
    """Módulo falso no formato do faster-whisper: segmentos com .words (espaço na frente, start/end)."""
    chamadas = {}

    class Palavra:
        def __init__(self, w, a, b):
            self.word, self.start, self.end = w, a, b

    class Modelo:
        def __init__(self, nome, **kw):
            chamadas["modelo"] = (nome, kw)

        def transcribe(self, arq, **kw):
            chamadas["transcribe"] = kw
            seg1 = types.SimpleNamespace(words=[Palavra(" Olá", 0.1, 0.4), Palavra(" mundo.", 0.4, 0.9)])
            seg2 = types.SimpleNamespace(words=None)
            return iter([seg1, seg2]), types.SimpleNamespace(language="pt")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Modelo))
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "a.wav"
        f.write_bytes(b"x")
        r = transcricao.transcrever(f, "en", "tiny")
        assert r == [(0.1, 0.4, "Olá"), (0.4, 0.9, "mundo.")]
        assert chamadas["modelo"][0] == "tiny" and chamadas["transcribe"]["language"] == "en"
        assert chamadas["transcribe"]["word_timestamps"] is True
        transcricao.transcrever(f, "auto", "tiny")
        assert chamadas["transcribe"]["language"] is None                 # auto = detectar

        class Quebrado(Modelo):
            def transcribe(self, *a, **k):
                raise OSError("sem rede para baixar o modelo")

        monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Quebrado))
        with pytest.raises(RuntimeError, match="Whisper falhou.*sem rede"):
            transcricao.transcrever(f)


def _video(destino: Path, audio=True, w=320, h=568, dur=5):
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x303060:s={w}x{h}:d={dur}:r=15"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=f=330:d={dur}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p"] + (["-c:a", "aac"] if audio else []) + ["-shortest", str(destino)]
    subprocess.run(cmd, check=True)


def _quadro(video: Path, t: float, destino: Path) -> Image.Image:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", str(destino)], check=True)
    return Image.open(destino).convert("RGB")


def test_legendar_video_grava_a_legenda_e_mantem_o_audio():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return pular("ffmpeg não instalado")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _video(t / "v.mp4")
        saida = transcricao.legendar_video(t / "v.mp4", None, motor=_motor, cfg=legendas.CfgLegenda("classico"))
        assert saida == (t / "v_legendado.mp4").resolve() and saida.stat().st_size > 1000
        w, h, tem_audio = transcricao._sonda(saida)
        assert (w, h, tem_audio) == (320, 568, True)
        assert abs(util.duracao(saida) - util.duracao(t / "v.mp4")) < 0.3
        # com fala (t=1.5) a metade de baixo muda; sem fala (t=3.3) o quadro fica igual ao original
        a = _quadro(t / "v.mp4", 1.5, t / "a.png")
        b = _quadro(saida, 1.5, t / "b.png")
        assert ImageChops.difference(a, b).crop((0, h // 2, w, h)).getbbox() is not None
        c = _quadro(t / "v.mp4", 3.3, t / "c.png")
        d = _quadro(saida, 3.3, t / "d.png")
        diff = ImageChops.difference(c, d).convert("L").point(lambda v: 255 if v > 40 else 0)
        assert diff.getbbox() is None
        assert not list(t.glob("*.tmp*"))                                 # nada pela metade


def test_legendar_video_recusa_sem_audio_sem_imagem_e_mesma_saida():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return pular("ffmpeg não instalado")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _video(t / "mudo.mp4", audio=False)
        with pytest.raises(ValueError, match="não tem áudio"):
            transcricao.legendar_video(t / "mudo.mp4", motor=_motor)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(t / "so.mp3")], check=True)
        with pytest.raises(ValueError, match="não tem imagem"):
            transcricao.legendar_video(t / "so.mp3", motor=_motor)
        _video(t / "v.mp4")
        with pytest.raises(ValueError, match="próprio vídeo"):
            transcricao.legendar_video(t / "v.mp4", t / "v.mp4", motor=_motor)
        with pytest.raises(ValueError, match="não encontrado"):
            transcricao.legendar_video(t / "nao.mp4", motor=_motor)


def test_cli_transcrever_e_legendar(monkeypatch, capsys):
    monkeypatch.setattr(transcricao, "_faster_whisper", lambda a, i, m: list(PALAVRAS))
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        f = t / "fala.mp3"
        f.write_bytes(b"x")
        assert cli.main(["--transcrever", str(f)]) == 0
        assert "Segunda frase." in (t / "fala.srt").read_text(encoding="utf-8")
        assert cli.main(["--transcrever", str(f), "-o", str(t / "p.json")]) == 0
        assert len(json.loads((t / "p.json").read_text(encoding="utf-8"))) == len(PALAVRAS)
        assert cli.main(["--transcrever", str(f), "-o", str(t / "p.docx")]) == 2
        assert cli.main(["--transcrever", str(t / "nada.mp3")]) == 2
        assert cli.main(["--transcrever", str(f), "--cor-legenda", "vermelho"]) == 2      # antes de rodar o Whisper
        if shutil.which("ffmpeg") and shutil.which("ffprobe"):
            _video(t / "v.mp4")
            assert cli.main(["--legendar", str(t / "v.mp4"), "-o", str(t / "l.mp4"), "--estilo-legenda", "pop"]) == 0
            assert (t / "l.mp4").stat().st_size > 1000
    assert "reconhecimento erra" in capsys.readouterr().out


def test_cli_sem_faster_whisper_devolve_erro_1(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "fala.mp3"
        f.write_bytes(b"x")
        assert cli.main(["--transcrever", str(f)]) == 1
    assert "pip install faster-whisper" in capsys.readouterr().err


if __name__ == "__main__":
    print("rode com: python -m pytest testes/test_transcricao.py")
