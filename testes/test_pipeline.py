"""Testes de fumaça do pipeline completo (precisam do FFmpeg) e do cancelamento.

Rode com:  python testes/test_pipeline.py   (ou: python -m pytest testes)
Sem internet: usa imagens procedurais e voz "silencio", então NÃO exercita o edge-tts nem
geradores de imagem reais — isso só dá para conferir na sua máquina.
"""
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from videoia import cli, roteiro as rot, util  # noqa: E402


from _pulo import pular  # noqa: E402


def _projeto(n_cenas=2, dur=2, personagens=True):
    d = {"titulo": "Fumaça", "formato": "vertical", "fps": 24, "musica": "calmo", "legendas": "destaque",
         "cenas": [{"visual": f"cena {i} no farol", "duracao": dur} for i in range(n_cenas)]}
    if personagens:
        d["personagens"] = {"Marta": {"descricao": "mulher jovem", "genero": "f"}, "Beto": "homem idoso"}
        d["cenas"][0] = {"visual": "Marta e Beto no farol", "falas": [
            {"personagem": "Marta", "texto": "Tem alguém aí?", "emocao": "medo"},
            {"personagem": "Beto", "texto": "Só o vento, menina."},
            {"texto": "Ela respirou fundo."}]}
    return rot.de_dicionario(d, Path("."), "t")


def _ffprobe(arq, *campos):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", ",".join(campos), "-of", "json", "-show_streams",
                        str(arq)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def _processos_ffmpeg() -> int:
    r = subprocess.run(["ps", "-eo", "stat=,comm="], capture_output=True, text=True)
    return sum(1 for l in r.stdout.splitlines()                  # zumbis (Z) já morreram
               if l.split(None, 1)[-1].strip() == "ffmpeg" and not l.split()[0].startswith("Z"))


def test_render_completo_com_falas_de_personagens():
    util.reiniciar()
    with tempfile.TemporaryDirectory() as t:
        r = _projeto()
        log = []
        res = cli.construir(r, Path(t) / "saida.mp4", "silencio", "procedural", True, 7,
                            Path(t) / "trab", log=log.append, trabalhadores=2)
        info = _ffprobe(res["saida"])
        tipos = sorted(s["codec_type"] for s in info["streams"])
        assert tipos == ["audio", "video"], tipos
        assert abs(res["duracao"] - float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(res["saida"])],
            capture_output=True, text=True).stdout)) < 0.3
        assert any("3 falas" in l for l in log)                 # a cena 1 foi dublada com 3 falas
        # cena 1 (3 falas + pausas) é mais longa que a cena 2 (2 s fixos)
        assert res["duracoes"][0] != res["duracoes"][1]
        assert not list((Path(t) / "trab").glob("*.tmp.*"))      # nada temporário sobrou


def test_paralelo_e_serie_geram_o_mesmo_video():
    util.reiniciar()
    with tempfile.TemporaryDirectory() as t:
        r = _projeto(4, 2, personagens=False)
        frames = []
        for n in (1, 2):
            res = cli.construir(r, Path(t) / f"s{n}.mp4", "silencio", "procedural", True, 7,
                                Path(t) / f"t{n}", log=lambda *_: None, trabalhadores=n)
            out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                                  "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(res["saida"])],
                                 capture_output=True, text=True).stdout.strip()
            frames.append((out, res["duracao"]))
        assert frames[0] == frames[1], frames


def test_cancelar_interrompe_limpo_e_permite_refazer():
    util.reiniciar()
    antes = _processos_ffmpeg()
    with tempfile.TemporaryDirectory() as t:
        r = _projeto(6, 4, personagens=False)
        trab = Path(t) / "trab"
        animando = threading.Event()
        resultado = {}

        def log(m):
            if "[3/5]" in m:
                animando.set()

        def rodar():
            try:
                cli.construir(r, Path(t) / "c.mp4", "silencio", "procedural", False, 7, trab,
                              log=log, trabalhadores=2)
                resultado["fim"] = "terminou"
            except util.Cancelado:
                resultado["fim"] = "cancelado"
            except Exception as e:                              # noqa: BLE001
                resultado["fim"] = f"erro: {e!r}"

        th = threading.Thread(target=rodar)
        th.start()
        assert animando.wait(60)
        time.sleep(1.2)                                          # deixa os clipes começarem
        t0 = time.time()
        util.cancelar()
        th.join(20)
        assert not th.is_alive(), "o cancelamento não encerrou o trabalho"
        assert resultado["fim"] == "cancelado", resultado
        assert time.time() - t0 < 10
        time.sleep(0.5)
        assert _processos_ffmpeg() <= antes, "sobrou ffmpeg rodando"
        assert not list(trab.glob("*.tmp.*"))
        assert not (Path(t) / "c.mp4").exists()

        # depois de cancelar, uma nova geração funciona (clipes prontos ficam em cache)
        util.reiniciar()
        res = cli.construir(r, Path(t) / "c.mp4", "silencio", "procedural", True, 7, trab,
                            log=lambda *_: None, trabalhadores=2)
        assert Path(res["saida"]).stat().st_size > 1000


def test_render_com_som_ambiente_troca_de_mar_para_chuva():
    import numpy as np
    util.reiniciar()
    d = {"titulo": "Amb", "musica": "nenhum", "ambiente": "mar", "mixagem": {"ambiente": 1.0},
         "cenas": [{"visual": "praia", "duracao": 4}, {"visual": "janela", "duracao": 4, "ambiente": "chuva"}]}
    r = rot.de_dicionario(d, Path("."), "t")
    with tempfile.TemporaryDirectory() as t:
        res = cli.construir(r, Path(t) / "a.mp4", "silencio", "procedural", True, 7, Path(t) / "trab",
                            log=lambda *_: None, trabalhadores=1)
        wav = Path(t) / "a.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(res["saida"]), "-ac", "1", "-ar", "44100", str(wav)],
                       check=True)
        from scipy.io import wavfile
        sr, y = wavfile.read(str(wav))
        y = y.astype(float) / 32768

        def agudos(a, b):
            seg = y[int(a * sr):int(b * sr)]
            p = np.abs(np.fft.rfft(seg)) ** 2
            return p[np.fft.rfftfreq(len(seg), 1 / sr) > 2000].sum() / p.sum()
        assert agudos(0.5, 3.0) < 0.2 and agudos(5.0, 7.5) > 0.5     # mar (grave) e depois chuva (chiado)


def _f0(y, sr):
    """Tom médio (Hz) por autocorrelação nos trechos com voz."""
    import numpy as np
    y = y.astype(float)
    fr, hop, vals = int(0.04 * sr), int(0.02 * sr), []
    for i in range(0, len(y) - fr, hop):
        seg = y[i:i + fr]
        if np.sqrt((seg ** 2).mean()) < 0.05 * np.abs(y).max():
            continue
        seg = seg - seg.mean()
        ac = np.correlate(seg, seg, "full")[fr - 1:]
        lo, hi = int(sr / 450), int(sr / 70)
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.4 * ac[0]:
            vals.append(sr / k)
    return float(np.median(vals))


def test_fala_real_do_espeak_emocoes_vozes_e_legendas():
    """Só roda se houver `espeak-ng` no PATH (fala sintetizada de verdade, sem internet)."""
    import shutil
    if not shutil.which("espeak-ng"):
        pular("espeak-ng não instalado")
        return
    from scipy.io import wavfile
    from videoia import voz
    util.reiniciar()
    texto = "Eu não acredito que você voltou depois de tanto tempo."
    with tempfile.TemporaryDirectory() as t:
        medidas = {}
        for emo in ("neutra", "triste", "medo"):
            arq = Path(t) / f"{emo}.wav"
            voz._espeak(texto, 1.0, arq, emo, 0, None)
            sr, y = wavfile.read(str(arq))
            medidas[emo] = (_f0(y, sr), len(y) / sr)
        assert medidas["triste"][0] < medidas["neutra"][0] < medidas["medo"][0]      # tom: triste < neutra < medo
        assert medidas["triste"][1] > medidas["neutra"][1] > medidas["medo"][1]      # ritmo: triste mais lenta

        r = rot.de_dicionario({"titulo": "x", "personagens": {"Marta": {"genero": "f"}, "Beto": {"genero": "m", "tom": -20}},
                               "cenas": [{"visual": "a", "falas": [
                                   {"personagem": "Marta", "texto": "Tem alguém aí? Eu ouvi um barulho na escada."},
                                   {"personagem": "Beto", "texto": "Só o vento, menina. Fique calma."},
                                   {"texto": "Ela respirou fundo e sorriu."}]}]}, Path("."), "t")
        arq, usados = voz.sintetizar_cena(r, r.cenas[0].falas, Path(t) / "voz_01_x", "espeak")
        assert usados == {"espeak"}
        sr, y = wavfile.read(str(arq))
        y = y.astype(float) / 32768
        if y.ndim > 1:
            y = y.mean(axis=1)
        pal = voz.palavras_da_fala(arq, r.cenas[0].texto_falado, len(y) / sr)
        # onde cada fala realmente está no arquivo unido: pelos arquivos de cada fala + pausas conhecidas
        from videoia import util as _u
        achados, pos = [], 0.0
        for k, f in enumerate(r.cenas[0].falas):
            v, tom, gen = voz.resolver_voz(r, f.personagem, "espeak")
            parte = Path(t) / ("fala_" + _u.hash_curto(f.texto, f.emocao, v, tom, gen, r.velocidade, "espeak") + ".wav")
            dur_k = _u.duracao(parte)
            if k:
                pos += voz.GAP_FALAS if f.personagem != r.cenas[0].falas[k - 1].personagem else voz.GAP_MESMO
            janela = y[int(pos * sr):int((pos + dur_k) * sr)]
            ativo = [i for i, e in enumerate(_envelope(janela, sr)) if e > 0.1]    # 10% do pico (limiar do teste)
            achados.append((pos + ativo[0] * 0.01, pos + (ativo[-1] + 1) * 0.01))
            pos += dur_k
        n = [len(f.texto.split()) for f in r.cenas[0].falas]
        ini = 0
        for k, quantas in enumerate(n):
            grupo = pal[ini:ini + quantas]
            ini += quantas
            a, b = achados[k]
            assert abs(grupo[0][0] - a) < 0.2, (k, grupo[0][0], a)          # começo da legenda ~ começo da voz
            assert abs(grupo[-1][1] - b) < 0.2, (k, grupo[-1][1], b)        # fim da legenda ~ fim da voz
            assert grupo[-1][1] <= (achados[k + 1][0] if k < 2 else len(y) / sr) + 0.05   # não invade a seguinte
        marta, beto = (_f0(y[int(a * sr):int(b * sr)], sr) for a, b in achados[:2])
        assert marta > beto + 40, (marta, beto)                              # voz feminina bem mais aguda


def _envelope(y, sr):
    """Volume de cada 10 ms, de 0 a 1 (relativo ao pico)."""
    import numpy as np
    hop = int(0.01 * sr)
    n = len(y) // hop
    e = np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    return e / (e.max() or 1.0)


def test_arquivo_atomico_nao_deixa_pela_metade():
    with tempfile.TemporaryDirectory() as t:
        destino = Path(t) / "x.mp3"

        def quebra(tmp):
            Path(tmp).write_bytes(b"meio")
            raise RuntimeError("caiu")

        try:
            util.escrever_atomico(destino, quebra)
        except RuntimeError:
            pass
        assert not destino.exists() and not list(Path(t).iterdir())
        util.escrever_atomico(destino, lambda tmp: Path(tmp).write_bytes(b"inteiro"))
        assert destino.read_bytes() == b"inteiro"


def test_texto_na_tela_nao_fica_por_cima_da_legenda_da_mesma_faixa(tmp_path):
    from videoia import legendas
    texto = rot.Texto(texto="25 min de foco", posicao="baixo", em=0.0, duracao=2.0)
    falas = [([(0.0, 0.5, "cinco"), (0.5, 1.0, "minutos")], 1.2)]

    def y_do_texto(cfg, ativas, falas_=falas, w=360, h=640):
        arq = tmp_path / "t.ass"
        legendas.escrever(arq, w, h, cfg, falas_, [(0.0, 2.0, texto)], legendas_ativas=ativas)
        linha = [l for l in arq.read_text(encoding="utf-8").splitlines() if "25 min" in l or "\\k" in l][0]
        return float(linha.split("\\pos(")[1].split(")")[0].split(",")[1])

    cfg = legendas.CfgLegenda("destaque", "#FFD400", "baixo", 0.20)
    assert y_do_texto(cfg, True) < 640 * 0.70                 # sobe, acima do bloco da legenda (que termina em 80%)
    assert y_do_texto(cfg, False) == round(640 * 0.80)        # sem legenda, fica onde sempre ficou
    assert y_do_texto(cfg, True, falas_=[]) == round(640 * 0.80)   # legenda ligada mas sem fala: nada a evitar
    topo = rot.Texto(texto="HÁBITO", posicao="topo", em=0.0, duracao=2.0)
    arq = tmp_path / "u.ass"
    legendas.escrever(arq, 360, 640, legendas.CfgLegenda("destaque", "#FFD400", "baixo", 0.20), falas, [(0.0, 2.0, topo)])
    assert f"\\pos(180,{round(640 * 0.14)})" in arq.read_text(encoding="utf-8")   # outras faixas não mudam


def test_loudness_leva_a_mixagem_ao_volume_pedido_e_o_medidor_aparece_no_log():
    import numpy as np
    from videoia import audio
    util.reiniciar()
    # validação do campo
    for ruim in (0, -5, -40, "alto"):
        try:
            rot.de_dicionario({"titulo": "t", "mixagem": {"loudness": ruim}, "cenas": [{"visual": "a"}]}, Path("."), "t")
        except ValueError as e:
            assert "loudness" in str(e), (ruim, str(e))
        else:
            raise AssertionError(f"aceitou loudness {ruim}")
    assert rot.de_dicionario({"titulo": "t", "cenas": [{"visual": "a"}]}, Path("."), "t").loudness is None
    with tempfile.TemporaryDirectory() as t:
        medidas = {}
        for alvo in (None, -16):
            dados = {"titulo": "Volume", "formato": "vertical", "fps": 24, "musica": "calmo", "legendas": False,
                     "cenas": [{"visual": f"cena {i}", "duracao": 3} for i in range(2)]}
            if alvo:
                dados["mixagem"] = {"loudness": alvo}
            r = rot.de_dicionario(dados, Path("."), "t")
            log = []
            res = cli.construir(r, Path(t) / f"s{alvo}.mp4", "silencio", "procedural", True, 7, Path(t) / f"trab{alvo}",
                                log=log.append, trabalhadores=1)
            medidas[alvo] = (res["mixagem"], log)
            assert any(l.strip().startswith("Mixagem (dBFS médio)") and "LUFS" in l for l in log), log
        sem, com = medidas[None], medidas[-16]
        assert sem[0]["lufs"] < -20 and not any("ajustado" in l for l in sem[1])        # sem pedir, não mexe (música baixa)
        assert abs(com[0]["lufs"] - (-16)) < 1.0, com[0]["lufs"]                         # com o pedido, chega perto do alvo
        assert any("Volume geral ajustado" in l for l in com[1])
        # o arquivo final carrega esse volume (confere no MP4 renderizado, não só na trilha)
        from videoia import util as u
        assert abs(u.volume_integrado(Path(t) / "s-16.mp4") - (-16)) < 1.5
        # sem como subir sem estourar, avisa em vez de comprimir
        y = np.zeros((audio.SR * 2, 2), np.float32); y[::50, :] = 0.9
        _, ganho, pelo_pico = audio.ajustar_volume(y, -30.0, -10.0)
        assert pelo_pico and ganho < 1.0


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
