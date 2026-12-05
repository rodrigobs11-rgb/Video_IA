"""Tratamento de voz embutido: medidas antes e depois num sinal parecido com fala, sem ruído e com ruído.

Usa fala SINTÉTICA (harmônicos com sílabas) + ruído branco + zumbido de 50 Hz + nível contínuo. Os números provam que a
cadeia reduz o que ela diz reduzir num sinal conhecido; como uma voz humana soa depois dela só se confere de ouvido.
"""
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _pulo import pular  # noqa: E402
from videoia import audio, cli, roteiro as rot, tratamento as T, transcricao  # noqa: E402

SR = audio.SR


def _fala(dur=8.0):
    t = np.arange(int(dur * SR)) / SR
    ph = 2 * np.pi * np.cumsum(120 + 10 * np.sin(2 * np.pi * 0.7 * t)) / SR
    v = sum(np.sin(h * ph) / h for h in range(1, 12))
    env = np.clip(np.sin(2 * np.pi * 4 * t), 0, 1) ** 2
    mask = np.ones_like(t)
    mask[t < 1] = 0
    mask[(t > 3) & (t < 3.8)] = 0
    mask[t > 7] = 0
    nivel = np.where(t < 4, 0.5, 1.0)                                  # primeira metade bem mais baixa
    return t, (v * env * mask * nivel * 0.12).astype(np.float32)


def _suja(seed=1):
    t, v = _fala()
    rng = np.random.default_rng(seed)
    y = v + rng.normal(0, 0.012, len(t)) + 0.02 * np.sin(2 * np.pi * 50 * t) + 0.01     # chiado, zumbido e DC
    return t, v, np.repeat(y.astype(np.float32)[:, None], 2, axis=1)


def _rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-12)


def _potencia_em(x, hz, sr=SR, banda=3.0):
    espectro = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    return 10 * np.log10(espectro[(f > hz - banda) & (f < hz + banda)].sum() + 1e-12)


def test_analisar_mede_pico_nivel_e_ruido():
    t, v, y = _suja()
    a = T.analisar(y)
    assert -13 < a["pico_dbfs"] < -10 and a["piso_ruido_dbfs"] < a["nivel_fala_dbfs"] and a["estourado_pct"] == 0
    with pytest.raises(ValueError):
        T.analisar(np.zeros((0, 2), dtype=np.float32))


def test_tratar_reduz_ruido_zumbido_e_dc_e_nivela_sem_estourar():
    t, v, y = _suja()
    x, rel = T.tratar(y, SR, "suave")
    assert x.shape == y.shape and x.dtype == np.float32
    q = slice(int(0.1 * SR), int(0.9 * SR))                            # trecho sem fala
    assert _rms_db(x[q, 0]) < _rms_db(y[q, 0]) - 5                    # chiado e zumbido caem
    assert _potencia_em(x[:, 0], 50) < _potencia_em(y[:, 0], 50) - 15  # o zumbido de 50 Hz some
    assert abs(float(x[q, 0].mean())) < 1e-3 and abs(float(y[q, 0].mean())) > 5e-3     # sem nível contínuo
    assert rel["depois"]["snr_db"] > rel["antes"]["snr_db"] + 10
    assert abs(rel["depois"]["nivel_fala_dbfs"] - T.NIVEIS["suave"]["alvo"]) < 2.0       # nível da fala no alvo
    assert float(np.abs(x).max()) <= 10 ** (T.TETO_DBFS / 20) + 1e-6                       # nunca passa do teto
    seg = slice(int(4.2 * SR), int(6.8 * SR))                          # a voz continua a mesma, só mais limpa
    assert np.corrcoef(x[seg, 0], v[seg])[0, 1] > np.corrcoef(y[seg, 0], v[seg])[0, 1]


def test_a_dinamica_fica_mais_uniforme():
    t, v, y = _suja()
    x, _ = T.tratar(y, SR, "medio")
    baixa, alta = slice(int(1.2 * SR), int(2.9 * SR)), slice(int(4.2 * SR), int(6.9 * SR))
    antes = _rms_db(y[alta, 0]) - _rms_db(y[baixa, 0])
    depois = _rms_db(x[alta, 0]) - _rms_db(x[baixa, 0])
    assert 0 < depois < antes - 1, (antes, depois)                     # a diferença entre baixo e alto encolheu


def test_niveis_mais_fortes_limpam_mais():
    t, v, y = _suja()
    q = slice(int(0.1 * SR), int(0.9 * SR))
    ruido = {n: _rms_db(T.tratar(y, SR, n)[0][q, 0]) for n in T.NIVEIS}
    assert ruido["forte"] < ruido["medio"] < ruido["suave"]
    with pytest.raises(ValueError, match="desconhecido"):
        T.tratar(y, SR, "extremo")


def test_nao_estraga_uma_gravacao_ja_limpa():
    t, v = _fala()
    y = np.repeat((v * 4).astype(np.float32)[:, None], 2, axis=1)       # sem ruído nenhum
    x, rel = T.tratar(y, SR, "suave")
    seg = slice(int(4.2 * SR), int(6.8 * SR))
    assert np.corrcoef(x[seg, 0], y[seg, 0])[0, 1] > 0.98 and not rel["avisos"]


def test_avisos_de_estouro_ruido_alto_e_gravacao_muito_baixa():
    t, v, y = _suja()
    estourada = np.clip(y * 40, -1, 1)
    assert any("estouradas" in a for a in T.tratar(estourada, SR)[1]["avisos"])
    ruim = np.repeat(np.random.default_rng(3).normal(0, 0.05, len(t)).astype(np.float32)[:, None], 2, axis=1)
    assert any("sinal/ruído" in a for a in T.tratar(ruim, SR)[1]["avisos"])
    baixa = (y * 0.001).astype(np.float32)
    assert any("muito baixa" in a for a in T.tratar(baixa, SR)[1]["avisos"])


def test_arquivo_corrompido_com_nan_nao_contamina_o_resultado():
    t, v, y = _suja()
    y = y.copy()
    y[1000:1200] = np.nan
    y[5000] = np.inf
    x, _ = T.tratar(y, SR)
    assert np.isfinite(x).all() and float(np.abs(x).max()) <= 1.0


def test_mono_e_audio_curto():
    t, v, y = _suja()
    x, _ = T.tratar(y[:, 0], SR)                                       # mono vira (n, 1)
    assert x.shape == (len(y), 1)
    x2, _ = T.tratar(y[: int(0.3 * SR)], SR)                           # curto: não quebra (sem redução de ruído)
    assert len(x2) == int(0.3 * SR)


def _wav(destino: Path, y):
    wavfile.write(str(destino), SR, (np.clip(y, -1, 1) * 32767).astype(np.int16))


def test_tratar_arquivo_e_comando():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return pular("ffmpeg não instalado")
    t, v, y = _suja()
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _wav(d / "voz.wav", y)
        assert cli.main(["--tratar-audio", str(d / "voz.wav")]) == 0
        saida = d / "voz_tratado.wav"
        assert saida.exists()
        sr, x = wavfile.read(str(saida))
        assert sr == SR and abs(len(x) - len(y)) < 10
        assert cli.main(["--tratar-audio", str(d / "voz.wav"), "-o", str(d / "forte.wav"), "--nivel-tratamento", "forte"]) == 0
        assert cli.main(["--tratar-audio", str(d / "voz.wav"), "-o", str(d / "voz.wav")]) == 2          # não sobrescreve a origem
        assert cli.main(["--tratar-audio", str(d / "voz.wav"), "-o", str(d / "x.mp3")]) == 2
        assert cli.main(["--tratar-audio", str(d / "nada.wav")]) == 2
        _wav(d / "curto.wav", y[: SR // 10])
        assert cli.main(["--tratar-audio", str(d / "curto.wav")]) == 2


def test_gravacao_da_cena_e_tratada_por_padrao_e_pode_desligar():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    t, v, y = _suja()
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        _wav(d / "voz.wav", y)
        (d / "trab").mkdir()
        base = {"titulo": "g", "legendas": False, "cenas": [{"visual": "x", "narracao": "texto da gravação", "narracao_audio": "voz.wav"}]}
        logs = []
        r = rot.de_dicionario(base, d, "g")
        wav, _ = transcricao.preparar_gravacao(r, 1, r.cenas[0], d / "trab", log=logs.append)
        assert any("Tratamento “suave”" in l for l in logs)
        tratado = audio.carregar(wav)
        original = audio.carregar(d / "voz.wav")
        assert _rms_db(tratado[: SR // 2, 0]) < _rms_db(original[: SR // 2, 0]) - 5          # o chiado do começo caiu
        base["gravacao"] = {"tratar": False}
        logs.clear()
        r2 = rot.de_dicionario(base, d, "g")
        wav2, _ = transcricao.preparar_gravacao(r2, 1, r2.cenas[0], d / "trab", log=logs.append)
        assert wav2 != wav and not logs                                  # outro arquivo no cache, sem tratamento
        assert np.allclose(audio.carregar(wav2), original, atol=2e-3)    # como gravado
        base["gravacao"] = {"tratar": "forte"}
        r3 = rot.de_dicionario(base, d, "g")
        wav3, _ = transcricao.preparar_gravacao(r3, 1, r3.cenas[0], d / "trab", log=logs.append)
        assert wav3 not in (wav, wav2)


if __name__ == "__main__":
    print("rode com: python -m pytest testes/test_tratamento.py")
