"""--teste-real: uma cena de verdade com os serviços configurados, relatório e confirmação."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
import yaml  # noqa: E402
from PIL import Image  # noqa: E402

from videoia import cli, teste_real, util  # noqa: E402
from videoia.diagnostico import AVISO, FALHA, OK  # noqa: E402


from _pulo import pular  # noqa: E402


def _estados(ver):
    return {v.nome: v.estado for v in ver}


def test_dados_do_teste_usa_so_a_primeira_cena_sem_musica():
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "r.yaml"
        f.write_text(yaml.safe_dump({"titulo": "X", "musica": {"humor": "epico"}, "trilhas": [], "mixagem": {"loudness": -16},
                                     "imagens": {"provedor": "a1111"},
                                     "cenas": [{"narracao": "um", "visual": "a"}, {"narracao": "dois", "visual": "b"}]}), encoding="utf-8")
        dados, pasta = teste_real.dados_do_teste(f)
        assert len(dados["cenas"]) == 1 and dados["cenas"][0]["narracao"] == "um"
        assert "musica" not in dados and "mixagem" not in dados and dados["imagens"] == {"provedor": "a1111"} and pasta == Path(t).resolve()
        f.write_text("cenas: []\n", encoding="utf-8")
        with pytest.raises(ValueError):
            teste_real.dados_do_teste(f)
        with pytest.raises(ValueError):
            teste_real.dados_do_teste(Path(t) / "nao_existe.yaml")
    dados, _ = teste_real.dados_do_teste(None)
    assert len(dados["cenas"]) == 1                                    # sem roteiro: um exemplo pronto


def test_avaliar_quadro_pega_imagem_em_branco_e_aceita_imagem_com_conteudo():
    with tempfile.TemporaryDirectory() as t:
        branca = Path(t) / "b.png"; Image.new("RGB", (200, 200), "white").save(branca)
        assert teste_real.avaliar_quadro(branca).estado == FALHA
        cheia = Path(t) / "c.png"
        im = Image.new("RGB", (200, 200))
        im.putdata([((x * 5) % 256, (y * 7) % 256, (x * y) % 256) for y in range(200) for x in range(200)])
        im.save(cheia)
        assert teste_real.avaliar_quadro(cheia).estado == OK


def test_avaliar_le_os_avisos_do_log():
    res = dict(duracao=4.0, largura=360, altura=640, mixagem=dict(voz=dict(rms=-22.0), lufs=-20.0))
    v = _estados(teste_real.avaliar(res, [], None, False))
    assert v["Vídeo"] == OK and v["Imagem"] == AVISO and v["Voz"] == OK
    v = _estados(teste_real.avaliar(res, ["   AVISO: Geração de imagem por IA indisponível (x). Usando imagens procedurais (abstratas) como reserva."], None, False))
    assert v["Imagem"] == FALHA and "Aviso do programa" not in v
    v = _estados(teste_real.avaliar(res, ["   AVISO: nenhum motor de voz disponível; o vídeo saiu SEM fala."], None, False))
    assert v["Voz"] == FALHA
    v = _estados(teste_real.avaliar(dict(res, mixagem=dict(voz=None, lufs=None)), [], None, False))
    assert v["Voz"] == AVISO
    v = _estados(teste_real.avaliar(res, ["   AVISO: edge-tts indisponível; usei o eSpeak (voz robótica)."], None, False))
    assert v["Voz"] == AVISO
    erro = teste_real.avaliar(None, ["ERRO: Cena 1: o provedor a1111 falhou: recusado"], None, False)
    assert erro[0].estado == FALHA and "a1111 falhou" in erro[0].detalhe


def test_cena_real_com_imagem_procedural_e_voz_gera_mp4_quadro_e_relatorio():
    if not (shutil.which("ffmpeg") and (shutil.which("espeak-ng") or shutil.which("espeak"))):
        pular("sem ffmpeg ou eSpeak"); return
    with tempfile.TemporaryDirectory() as t:
        ver, pasta = teste_real.executar(None, Path(t) / "saida", motor_voz="espeak", motor_img="procedural", rapido=True,
                                         sim=True, log=lambda m: None)
        v = _estados(ver)
        assert v["Vídeo"] == OK and v["Imagem"] == OK and v["Voz"] in (OK, AVISO), ver
        assert (pasta / "teste_real.mp4").stat().st_size > 1000 and (pasta / "quadro.png").exists()
        rel = (pasta / "relatorio.txt").read_text(encoding="utf-8")
        assert "[ OK  ] Vídeo" in rel and "ASSISTA e OUÇA" in rel


def test_pergunta_antes_de_gerar_e_cancela_com_nao():
    with tempfile.TemporaryDirectory() as t:
        with pytest.raises(util.Cancelado):
            teste_real.executar(None, Path(t) / "s", motor_img="procedural", entrada=lambda p: "n", log=lambda m: None)
        assert not (Path(t) / "s" / "teste_real.mp4").exists()
        with pytest.raises(util.Cancelado):                 # sem terminal (EOF): também não gera
            def eof(_):
                raise EOFError
            teste_real.executar(None, Path(t) / "s2", motor_img="procedural", entrada=eof, log=lambda m: None)


def test_falha_do_provedor_de_imagem_vira_relatorio_claro_e_codigo_de_saida_1():
    if not shutil.which("ffmpeg"):
        pular("sem ffmpeg"); return
    antigo = os.environ.get("VIDEOIA_A1111_URL")
    os.environ["VIDEOIA_A1111_URL"] = "http://127.0.0.1:1"
    try:
        with tempfile.TemporaryDirectory() as t:
            ant = os.getcwd(); os.chdir(t)
            try:
                code = cli.main(["--teste-real", "--sim", "--imagens", "a1111", "--voz-motor", "silencio", "--rapido",
                                 "--saida", str(Path(t) / "tr")])
            finally:
                os.chdir(ant)
            assert code == 1
            rel = (Path(t) / "tr" / "relatorio.txt").read_text(encoding="utf-8")
            assert "[FALHA] Vídeo" in rel and "a1111" in rel and "quadro.png" not in rel
    finally:
        if antigo is None:
            os.environ.pop("VIDEOIA_A1111_URL", None)
        else:
            os.environ["VIDEOIA_A1111_URL"] = antigo
