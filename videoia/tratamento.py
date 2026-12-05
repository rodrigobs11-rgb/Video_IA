"""Tratamento de voz embutido: limpa uma gravação sem programa nem serviço externo (só numpy e scipy).

Cadeia, na ordem:
  1. tira o nível contínuo (DC) e os graves abaixo de ~80 Hz (zumbido de rede, vento no microfone, pancadas);
  2. reduz o ruído constante (chiado, ventilador) por subtração espectral: o perfil do ruído vem dos trechos
     mais quietos da própria gravação, então ela precisa ter pelo menos um instante sem fala;
  3. comprime a dinâmica (voz baixa sobe, voz alta desce) para o volume ficar parecido de uma frase à outra;
  4. leva o nível da fala ao alvo da cena e limita o pico, sem estourar.

Os níveis (`suave`, `medio`, `forte`) mudam a força de cada etapa. O `suave` é o padrão para gravações.
O programa MEDE o antes e o depois (ruído, nível, pico, trechos estourados); a conferência de ouvido é sua:
subtração de ruído em excesso deixa a voz "metálica" ou "debaixo d'água", e nenhum tratamento recupera um
trecho que já estourou (clipping) ou uma gravação com ruído de fala ao fundo.
"""
from pathlib import Path

import numpy as np
from scipy import signal

from . import audio, util

NIVEIS = {
    #            ruído: força da subtração; piso: ganho mínimo (resto de ruído deixado de propósito);
    #            razao/limiar: compressor; alvo: nível RMS da fala em dBFS
    "suave": dict(ruido=1.2, piso=0.25, razao=2.0, limiar=-26.0, alvo=-20.0),
    "medio": dict(ruido=1.8, piso=0.15, razao=3.0, limiar=-28.0, alvo=-19.0),
    "forte": dict(ruido=2.5, piso=0.08, razao=4.0, limiar=-30.0, alvo=-18.0),
}
VERSAO = 1                  # sobe quando a cadeia muda (invalida o cache das gravações tratadas)
TETO_DBFS = -1.0            # pico máximo depois do tratamento
GRAVES_HZ = 80.0
QUADRO_S = 0.02             # janela das medidas de nível (20 ms)


def _db(x: float) -> float:
    return float(20 * np.log10(max(float(x), 1e-9)))


def _mono(y: np.ndarray) -> np.ndarray:
    return y.mean(axis=1) if y.ndim == 2 else y


def _quadros_db(y: np.ndarray, sr: int) -> np.ndarray:
    """RMS (dBFS) de cada janela de 20 ms."""
    n = max(1, int(QUADRO_S * sr))
    k = len(y) // n
    if k == 0:
        return np.array([_db(np.sqrt(np.mean(y ** 2)) if len(y) else 0.0)])
    q = np.sqrt((y[:k * n].reshape(k, n) ** 2).mean(axis=1))
    return 20 * np.log10(np.maximum(q, 1e-9))


def analisar(y: np.ndarray, sr: int = audio.SR) -> dict:
    """Medidas da gravação: pico, nível da fala, piso de ruído, relação sinal/ruído e trechos estourados (%).

    A fala é o conjunto de janelas de 20 ms a até 25 dB do trecho mais alto; o ruído é a média das 10% mais
    quietas. Numa gravação sem nenhuma pausa o piso medido é o da própria fala, e o SNR sai pequeno."""
    m = _mono(y)
    if len(m) == 0:
        raise ValueError("áudio vazio")
    q = _quadros_db(m, sr)
    alto = float(np.percentile(q, 95))
    fala = q[q >= alto - 25.0]
    quietos = np.sort(q)[:max(1, len(q) // 10)]
    pico = float(np.max(np.abs(y)))
    return dict(duracao=len(m) / sr, pico_dbfs=_db(pico),
                nivel_fala_dbfs=float(10 * np.log10(np.mean(10 ** (fala / 10)))),
                piso_ruido_dbfs=float(10 * np.log10(np.mean(10 ** (quietos / 10)))),
                snr_db=float(10 * np.log10(np.mean(10 ** (fala / 10))) - 10 * np.log10(np.mean(10 ** (quietos / 10)))),
                estourado_pct=float(100.0 * np.mean(np.abs(y) >= 0.999)))


def _passa_alta(y: np.ndarray, sr: int) -> np.ndarray:
    y = y - y.mean(axis=0, keepdims=True)
    sos = signal.butter(4, GRAVES_HZ, btype="highpass", fs=sr, output="sos")
    return signal.sosfiltfilt(sos, y, axis=0).astype(np.float32)


def _reduzir_ruido(y: np.ndarray, sr: int, forca: float, piso: float) -> np.ndarray:
    """Subtração espectral (ganho tipo Wiener) com o perfil do ruído tirado dos quadros mais quietos."""
    n_fft, salto = 2048, 512
    if y.shape[0] < n_fft * 2:
        return y
    saida = np.empty_like(y)
    for c in range(y.shape[1]):
        _, _, Z = signal.stft(y[:, c], fs=sr, nperseg=n_fft, noverlap=n_fft - salto, window="hann")
        mag = np.abs(Z)
        energia = (mag ** 2).mean(axis=0)
        k = max(3, int(0.1 * mag.shape[1]))
        quietos = np.argsort(energia)[:k]
        ruido = mag[:, quietos].mean(axis=1, keepdims=True)           # perfil de ruído por frequência
        ganho = np.clip(1.0 - forca * ruido / np.maximum(mag, 1e-9), piso, 1.0)
        # alisa no tempo e na frequência: evita o "chiado musical" de ganhos que piscam
        ganho = signal.convolve2d(ganho, np.ones((3, 3)) / 9.0, mode="same", boundary="symm")
        ganho = np.clip(ganho, piso, 1.0)
        _, x = signal.istft(Z * ganho, fs=sr, nperseg=n_fft, noverlap=n_fft - salto, window="hann")
        x = x[:y.shape[0]]
        saida[:len(x), c] = x
        if len(x) < y.shape[0]:
            saida[len(x):, c] = 0.0
    return saida.astype(np.float32)


def _comprimir(y: np.ndarray, sr: int, limiar_db: float, razao: float) -> np.ndarray:
    """Compressor simples: ganho calculado a cada 10 ms (ataque 10 ms, soltura 150 ms), interpolado por amostra."""
    n = int(0.01 * sr)
    k = len(y) // n
    if k < 4:
        return y
    m = _mono(y)[:k * n]
    nivel = 20 * np.log10(np.maximum(np.sqrt((m.reshape(k, n) ** 2).mean(axis=1)), 1e-9))
    alvo = np.where(nivel > limiar_db, (nivel - limiar_db) * (1.0 / razao - 1.0), 0.0)     # dB de redução (<= 0)
    a_ataque, a_solta = np.exp(-1.0 / 1.0), np.exp(-1.0 / 15.0)     # em quadros de 10 ms
    g = np.empty(k)
    atual = 0.0
    for i in range(k):
        a = a_ataque if alvo[i] < atual else a_solta
        atual = a * atual + (1 - a) * alvo[i]
        g[i] = atual
    gan = 10 ** (g / 20.0)
    centros = (np.arange(k) + 0.5) * n
    por_amostra = np.interp(np.arange(len(y)), centros, gan).astype(np.float32)
    return y * por_amostra[:, None]


def _nivelar(y: np.ndarray, sr: int, alvo_db: float) -> np.ndarray:
    """Leva o nível da fala (RMS das janelas faladas) ao alvo e limita o pico em TETO_DBFS sem corte seco."""
    m = _mono(y)
    q = _quadros_db(m, sr)
    fala = q[q >= np.percentile(q, 95) - 25.0]
    atual = float(10 * np.log10(np.mean(10 ** (fala / 10))))
    gan = 10 ** ((alvo_db - atual) / 20.0)
    gan = min(gan, 10 ** (24 / 20.0))                                # nunca sobe mais de 24 dB (gravação quase muda)
    y = y * np.float32(gan)
    teto = 10 ** (TETO_DBFS / 20.0)
    joelho = teto * 0.8
    forte = np.abs(y) > joelho
    if forte.any():                                                  # curva suave acima do joelho (tanh), sem cortar
        s = np.sign(y[forte])
        a = np.abs(y[forte])
        y[forte] = s * (joelho + (teto - joelho) * np.tanh((a - joelho) / (teto - joelho)))
    return np.clip(y, -teto, teto).astype(np.float32)


def tratar(y: np.ndarray, sr: int = audio.SR, nivel: str = "suave") -> tuple[np.ndarray, dict]:
    """Aplica a cadeia. Devolve (áudio tratado, relatório com as medidas de antes e depois e avisos)."""
    if nivel not in NIVEIS:
        raise ValueError(f"Nível de tratamento desconhecido: “{nivel}”. Use: {', '.join(NIVEIS)}.")
    if y.ndim == 1:
        y = y[:, None]
    y = np.nan_to_num(y, nan=0.0, posinf=1.0, neginf=-1.0)         # arquivo corrompido não pode virar NaN no mix
    p = NIVEIS[nivel]
    antes = analisar(y, sr)
    util.verificar()
    x = _passa_alta(y.astype(np.float32), sr)
    x = _reduzir_ruido(x, sr, p["ruido"], p["piso"])
    util.verificar()
    x = _comprimir(x, sr, p["limiar"], p["razao"])
    x = _nivelar(x, sr, p["alvo"])
    depois = analisar(x, sr)
    avisos = []
    if antes["estourado_pct"] > 0.05:
        avisos.append(f"{antes['estourado_pct']:.2f}% das amostras da gravação estão estouradas (clipping): o tratamento "
                      "não recupera isso; grave de novo com o microfone mais longe ou o ganho mais baixo.")
    if antes["snr_db"] < 10:
        avisos.append(f"relação sinal/ruído baixa ({antes['snr_db']:.0f} dB): ou há muito ruído, ou a gravação não tem "
                      "pausas (o perfil do ruído sai da fala). O resultado pode soar artificial: confira de ouvido.")
    if antes["nivel_fala_dbfs"] < -45:
        avisos.append(f"a gravação é muito baixa ({antes['nivel_fala_dbfs']:.0f} dBFS): o ruído sobe junto com a voz.")
    return x, dict(nivel=nivel, antes=antes, depois=depois, avisos=avisos)


def texto(rel: dict) -> str:
    a, d = rel["antes"], rel["depois"]
    linhas = [f"Tratamento “{rel['nivel']}”: fala {a['nivel_fala_dbfs']:.1f} → {d['nivel_fala_dbfs']:.1f} dBFS, "
              f"ruído de fundo {a['piso_ruido_dbfs']:.1f} → {d['piso_ruido_dbfs']:.1f} dBFS, "
              f"pico {a['pico_dbfs']:.1f} → {d['pico_dbfs']:.1f} dBFS, relação sinal/ruído {a['snr_db']:.0f} → {d['snr_db']:.0f} dB"]
    linhas += [f"  AVISO: {x}" for x in rel["avisos"]]
    return "\n".join(linhas)


def tratar_arquivo(origem, destino, nivel: str = "suave") -> dict:
    """Lê qualquer áudio (ou o áudio de um vídeo), trata e grava um WAV em `destino`. Devolve o relatório."""
    origem = Path(origem)
    if not origem.is_file():
        raise ValueError(f"Arquivo não encontrado: {origem}")
    util.exigir_ffmpeg()
    y = audio.carregar(origem)
    if len(y) < audio.SR // 4:
        raise ValueError("Áudio curto demais para tratar (menos de 0,25 s).")
    x, rel = tratar(y, audio.SR, nivel)
    util.escrever_atomico(destino, lambda t: audio.salvar_wav(t, x))
    return rel
