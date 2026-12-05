"""Narração gravada pelo usuário (`narracao_audio`): leitura do roteiro, texto e tempos das legendas, render.

O Whisper é simulado (o modelo vem da internet): o motor falso devolve palavras com tempos conhecidos.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from _pulo import pular  # noqa: E402
from videoia import cli, roteiro as rot, transcricao, util  # noqa: E402

TEXTO = "Olá pessoal, esta é a minha gravação."


def _dados(**extra):
    d = {"titulo": "G", "formato": "vertical", "legendas": "classico",
         "cenas": [{"visual": "um farol", "narracao": TEXTO, "narracao_audio": "voz.wav"}]}
    d.update(extra)
    return d


def _fala_sintetica(destino: Path, dur=3.0):
    """Um 'áudio gravado': seno com silêncio de 0,4 s no começo (para a estimativa achar onde a voz está)."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f=220:d={dur}",
                    "-af", "adelay=400|400,apad=pad_dur=0.4", str(destino)], check=True)


def _volume(video: Path, inicio: float, dur: float) -> float:
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(inicio), "-t", str(dur), "-i", str(video), "-vn", "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True)
    return float(r.stderr.split("mean_volume:")[1].split("dB")[0])


def test_leitura_do_roteiro():
    r = rot.de_dicionario(_dados(gravacao={"whisper": True, "idioma": "en", "modelo": "tiny"}), Path("."), "g")
    assert r.cenas[0].narracao_audio == "voz.wav" and r.gravacao == {"whisper": True, "idioma": "en", "modelo": "tiny", "tratar": "suave"}
    assert rot.de_dicionario(_dados(), Path("."), "g").gravacao == {}
    assert rot.de_dicionario(_dados(gravacao={"tratar": False}), Path("."), "g").gravacao["tratar"] is False
    assert rot.de_dicionario(_dados(gravacao={"tratar": "Forte"}), Path("."), "g").gravacao["tratar"] == "forte"
    with pytest.raises(ValueError, match="gravacao.tratar"):
        rot.de_dicionario(_dados(gravacao={"tratar": "extremo"}), Path("."), "g")
    for ruim, msg in [({"whisper": "sim"}, "true ou false"), ({"mudo": 1}, "desconhecido"),
                      ({"modelo": "../x"}, "inválidos"), ("whisper", "bloco")]:
        with pytest.raises(ValueError, match=msg):
            rot.de_dicionario(_dados(gravacao=ruim), Path("."), "g")


def test_cena_com_gravacao_exige_visual_e_nao_combina_com_falas():
    d = _dados()
    d["cenas"][0].pop("narracao")
    d["cenas"][0].pop("visual")
    with pytest.raises(ValueError, match="descreva a imagem"):
        rot.de_dicionario(d, Path("."), "g")
    d["cenas"][0]["visual"] = "um farol"
    assert rot.de_dicionario(d, Path("."), "g").cenas[0].narracao == ""            # só a gravação: permitido
    d["cenas"][0]["falas"] = [{"texto": "oi"}]
    with pytest.raises(ValueError, match="não combina com 'falas'"):
        rot.de_dicionario(d, Path("."), "g")
    d["cenas"][0].pop("falas")
    d["cenas"][0]["narracao_audio"] = 5
    with pytest.raises(ValueError, match="nome de um arquivo"):
        rot.de_dicionario(d, Path("."), "g")


def test_validacao_antes_de_gerar(monkeypatch):
    with tempfile.TemporaryDirectory() as t:
        r = rot.de_dicionario(_dados(), Path(t), "g")
        with pytest.raises(ValueError, match="gravação não encontrada"):
            cli.validar_projeto(r)
        (Path(t) / "voz.wav").write_bytes(b"x")
        cli.validar_projeto(r)
        r.cenas[0].narracao_audio = "voz.txt"
        (Path(t) / "voz.txt").write_text("x")
        with pytest.raises(ValueError, match="arquivo de áudio"):
            cli.validar_projeto(r)
        r.cenas[0].narracao_audio = "voz.wav"
        r.gravacao = {"whisper": True, "idioma": "pt", "modelo": "small"}
        monkeypatch.setitem(sys.modules, "faster_whisper", None)
        with pytest.raises(ValueError, match="pip install faster-whisper"):
            cli.validar_projeto(r)


def test_preparar_gravacao_sem_whisper_usa_o_texto_da_cena():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _fala_sintetica(t / "voz.wav")
        r = rot.de_dicionario(_dados(), t, "g")
        (t / "trab_").mkdir()
        wav, texto = transcricao.preparar_gravacao(r, 1, r.cenas[0], t / "trab_", log=lambda *_: None)
        assert texto == TEXTO and wav.name.startswith("voz_01_g") and wav.stat().st_size > 1000
        assert not wav.with_suffix(".palavras.json").exists()               # estimativa: sem arquivo de tempos
        antes = wav.stat().st_mtime_ns
        wav2, _ = transcricao.preparar_gravacao(r, 1, r.cenas[0], t / "trab_", log=lambda *_: None)
        assert wav2 == wav and wav2.stat().st_mtime_ns == antes             # cache
        # mudou a gravação -> outro arquivo no cache
        _fala_sintetica(t / "voz.wav", dur=3.5)
        wav3, _ = transcricao.preparar_gravacao(r, 1, r.cenas[0], t / "trab_", log=lambda *_: None)
        assert wav3 != wav


def test_preparar_gravacao_com_whisper_grava_tempos_e_preenche_o_texto():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    palavras = [(0.5, 0.9, "Oi"), (0.9, 1.4, "gente."), (1.6, 2.2, "Tudo"), (2.2, 2.6, "bem?")]
    chamadas = []

    def motor(arq, idioma, modelo):
        chamadas.append((idioma, modelo))
        return palavras

    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _fala_sintetica(t / "voz.wav")
        (t / "trab").mkdir()
        d = _dados(gravacao={"whisper": True, "idioma": "en", "modelo": "tiny"})
        d["cenas"][0].pop("narracao")
        r = rot.de_dicionario(d, t, "g")
        wav, texto = transcricao.preparar_gravacao(r, 2, r.cenas[0], t / "trab", log=lambda *_: None, motor=motor)
        assert texto == "Oi gente. Tudo bem?" and chamadas == [("en", "tiny")]
        js = json.loads(wav.with_suffix(".palavras.json").read_text(encoding="utf-8"))
        assert js[0] == [0.5, 0.4, "Oi"] and js[-1][2] == "bem?"
        transcricao.preparar_gravacao(r, 2, r.cenas[0], t / "trab", log=lambda *_: None, motor=motor)
        assert len(chamadas) == 1                                            # tempos em cache: não transcreve de novo


def test_render_completo_com_gravacao_propria():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return pular("ffmpeg não instalado")
    util.reiniciar()
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _fala_sintetica(t / "voz.wav", dur=3.0)
        d = _dados()
        d["cenas"].append({"visual": "outra cena", "duracao": 2})
        d["musica"] = "nenhum"
        r = rot.de_dicionario(d, t, "g")
        log = []
        res = cli.construir(r, t / "s.mp4", "silencio", "procedural", True, 7, t / "trab", log=log.append, trabalhadores=1)
        assert any("gravação própria (voz.wav)" in l for l in log)
        assert not any("SEM fala" in l for l in log)                         # o motor "silencio" nem foi usado na cena 1
        # a cena 1 dura gravação (3,8 s) + folgas; a 2 tem 2 s fixos
        assert res["duracoes"][0] > 3.8 and res["duracoes"][1] == pytest.approx(2.0, abs=0.6)
        # a legenda foi escrita com as palavras do texto, dentro da parte falada (0,4 s a 3,4 s da gravação)
        ass = (t / "trab" / "legendas.ass").read_text(encoding="utf-8")
        assert "Olá" in ass and "gravação" in ass
        assert (t / "trab" / "legendas.ass").exists() and res["saida"].stat().st_size > 1000
        # a gravação foi mesmo para o áudio do vídeo: som durante a cena 1, silêncio na cena 2 (sem música)
        assert _volume(res["saida"], 1.0, 2.0) > -40
        assert _volume(res["saida"], res["duracoes"][0] + 0.8, 0.8) < -60


def test_gravacao_sem_texto_avisa_que_nao_ha_legenda():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return pular("ffmpeg não instalado")
    util.reiniciar()
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _fala_sintetica(t / "voz.wav", dur=2.0)
        d = _dados()
        d["cenas"][0].pop("narracao")
        r = rot.de_dicionario(d, t, "g")
        log = []
        cli.construir(r, t / "s.mp4", "silencio", "procedural", True, 7, t / "trab", log=log.append, trabalhadores=1)
        assert any("gravação sem texto" in l for l in log)


def test_editor_mostra_edita_e_salva_narracao_audio_e_gravacao():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return pular("Playwright não instalado")
    import yaml
    from test_editor import Site
    s = Site()
    try:
        s.arq.write_text(yaml.safe_dump(_dados(gravacao={"whisper": False, "idioma": "pt", "extra_novo": 1}), allow_unicode=True))
        (s.pasta / "gravacoes").mkdir(exist_ok=True)
        (s.pasta / "gravacoes" / "cena1.mp3").write_bytes(b"x")
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page()
            pg.goto(f"http://127.0.0.1:{s.porta}/")
            pg.wait_for_selector(".bloco")
            out = pg.evaluate("exportar()")                                   # lê e devolve sem mexer
            assert out["cenas"][0]["narracao_audio"] == "voz.wav" and out["gravacao"] == {"idioma": "pt", "extra_novo": 1}
            # a cena mostra o campo preenchido e a lista oferece o áudio da pasta
            assert pg.locator("label.campo:has-text('Arquivo de áudio') input").input_value() == "voz.wav"
            assert "gravacoes/cena1.mp3" in pg.evaluate("[...document.querySelectorAll('#dl-aud option')].map(o => o.value)")
            assert "pf_dora" in pg.evaluate("[...document.querySelectorAll('#dl-vozes option')].map(o => o.value)")
            pg.locator("label.campo:has-text('Arquivo de áudio') input").fill("gravacoes/cena1.mp3")
            pg.locator("label.campo:has-text('Arquivo de áudio') input").dispatch_event("change")
            assert pg.evaluate("exportar()")["cenas"][0]["narracao_audio"] == "gravacoes/cena1.mp3"
            # projeto: correção desligada e Whisper ligado mostram idioma/modelo e exportam
            pg.click("button[data-aba=projeto]")
            pg.locator("label.campo:has-text('Correção do áudio') select").select_option("desligado")
            assert pg.locator("label.campo:has-text('Modelo')").count() == 0       # Whisper desligado: sem idioma/modelo
            pg.locator("label.linha-chk:has-text('Reconhecer a fala') input").check()
            pg.locator("label.campo:has-text('Modelo') input").fill("tiny")
            pg.locator("label.campo:has-text('Modelo') input").dispatch_event("change")
            g = pg.evaluate("exportar()")["gravacao"]
            assert g == {"idioma": "pt", "modelo": "tiny", "whisper": True, "tratar": False, "extra_novo": 1}, g
            pg.locator("label.campo:has-text('Correção do áudio') select").select_option("forte")
            assert pg.evaluate("exportar()")["gravacao"]["tratar"] == "forte"
            pg.locator("label.campo:has-text('Correção do áudio') select").select_option("")      # padrão: sai do arquivo
            assert "tratar" not in pg.evaluate("exportar()")["gravacao"]
            # o que o editor exporta, o roteiro aceita
            final = pg.evaluate("exportar()")
            final["gravacao"].pop("extra_novo")                                   # o editor guarda o desconhecido; o roteiro o recusa
            rot.de_dicionario(final, Path("."), "g")
            b.close()
    finally:
        s.fechar()


if __name__ == "__main__":
    print("rode com: python -m pytest testes/test_gravacao.py")
