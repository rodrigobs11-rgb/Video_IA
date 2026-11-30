"""Testes do vídeo por IA (imagem -> clipe via ComfyUI) contra um servidor SIMULADO.
Prova o encaixe na linha do tempo (vai-e-volta, congelar, desacelerar), cache e reserva em caso de falha;
não prova a qualidade do vídeo que o SEU workflow produz."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from test_comfy import Falso, _servidor  # noqa: E402
from videoia import animacao, cli, imagens, movimento, roteiro as rot, util  # noqa: E402

WF_VIDEO = {
    "1": {"class_type": "LoadImage", "inputs": {"image": "{{imagem}}"}},
    "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{prompt}}"}},
    "3": {"class_type": "Sampler", "inputs": {"seed": "{{semente}}", "frames": "{{quadros}}", "w": "{{largura}}"}},
    "12": {"class_type": "VHS_VideoCombine", "inputs": {"frame_rate": "{{fps}}", "format": "video/h264-mp4"}},
}
N_QUADROS = 8                                   # o clipe de teste: 8 quadros a 8 fps = 1 s; uma barra andando


def _clipe_barra(destino: Path):
    """Barra branca que anda para a direita 10 px por quadro: a posição diz qual quadro é."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "nullsrc=s=128x72:r=8:d=1,format=gray,geq=lum='if(between(X,N*12,N*12+11),255,20)'",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "5", str(destino)], check=True)


def _posicoes(video: Path) -> list[int]:
    """Posição (x) da barra em cada quadro do vídeo."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", "scale=128:72,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    q = np.frombuffer(raw, np.uint8).reshape(-1, 72, 128)
    return [int(np.argmax(f.mean(axis=0))) for f in q]


def _duracao(v):
    return util.duracao(v)


def _projeto(t: Path, url, extra_vi=None, cena_extra=None, n=2):
    (t / "video.json").write_text(json.dumps(WF_VIDEO))
    Image.new("RGB", (160, 90), (40, 90, 160)).save(t / "foto.png")
    cenas = [{"imagem": "foto.png", "visual": "farol", "duracao": 3, "movimento_ia": "ondas se movendo", **(cena_extra or {})}]
    cenas += [{"imagem": "foto.png", "visual": "estrada", "duracao": 2} for _ in range(n - 1)]
    d = {"titulo": "ia", "musica": "nenhum", "legendas": False, "cenas": cenas,
         "video_ia": {"url": url, "workflow": "video.json", "quadros": 8, "fps": 8, "intervalo": 0.02,
                      **(extra_vi or {})}}
    return rot.de_dicionario(d, t, "t")


def test_validacao_do_bloco_e_da_cena():
    base = {"cenas": [{"visual": "x", "narracao": "a"}]}
    for extra, trecho in (({"video_ia": {"ajuste": "girar"}}, "vai_e_volta"),
                          ({"video_ia": {"nome_errado": 1}}, "nome_errado"),
                          ({"video_ia": {"provedor": "x"}}, "comfyui"),
                          ({"video_ia": {"quadros": 1}}, "quadros"),
                          ({"cenas": [{"visual": "x", "movimento_ia": {"outro": 1}}]}, "prompt"),
                          ({"cenas": [{"video": "a.mp4", "movimento_ia": True}]}, "já usa")):
        try:
            rot.de_dicionario({**base, **extra}, Path("."), "t")
        except ValueError as e:
            assert trecho in str(e), (extra, str(e))
        else:
            raise AssertionError(extra)
    r = rot.de_dicionario({**base, "cenas": [{"visual": "x", "movimento_ia": "câmera avança"}, {"visual": "y"}]},
                          Path("."), "t")
    assert (r.cenas[0].movimento_ia, r.cenas[0].movimento_prompt, r.cenas[1].movimento_ia) == (True, "câmera avança", None)


def test_ativo_cena_manda_e_todas_vale_para_o_resto():
    r = rot.de_dicionario({"video_ia": {"workflow": "a.json", "todas": True},
                           "cenas": [{"visual": "a"}, {"visual": "b", "movimento_ia": False}, {"visual": "c", "movimento_ia": True}]},
                          Path("."), "t")
    assert [movimento.ativo(r, c) for c in r.cenas] == [True, False, True]
    r2 = rot.de_dicionario({"cenas": [{"visual": "a", "movimento_ia": True}]}, Path("."), "t")
    try:
        movimento.GeradorMovimento(r2, imagens.GeradorImagens("procedural", 7, Path("."), r2)).verificar()
    except ValueError as e:
        assert "video_ia" in str(e)
    else:
        raise AssertionError


def test_gera_clipe_usa_cache_e_workflow_certo():
    srv, url = _servidor(esperar=1)
    try:
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            _clipe_barra(t / "clip.mp4")
            Falso.estado["arquivos"]["clip.mp4"] = (t / "clip.mp4").read_bytes()
            r = _projeto(t, url)
            g = imagens.GeradorImagens("procedural", 7, t, r)
            m = movimento.GeradorMovimento(r, g)
            m.verificar()
            foto = t / "foto.png"
            dest = t / f"ia_01_{m.chave(1, r.cenas[0], foto, 640, 360)}.mp4"
            out = m.gerar(1, r.cenas[0], foto, 640, 360, dest)
            assert out == dest and abs(_duracao(out) - 1.0) < 0.2
            wf = Falso.estado["prompts"][0]
            assert wf["1"]["inputs"]["image"] == "ref_enviada.png"            # imagem da cena foi enviada
            assert wf["2"]["inputs"]["text"].startswith("ondas se movendo")   # prompt de movimento, não o visual
            assert wf["3"]["inputs"]["frames"] == 8 and wf["12"]["inputs"]["frame_rate"] == 8
            assert len(Falso.estado["uploads"]) == 1
            assert m.gerar(1, r.cenas[0], foto, 640, 360, dest) == dest and len(Falso.estado["prompts"]) == 1   # cache
            assert not list(t.glob("*.bruto*")) and not list(t.glob("*.tmp.*"))
            k1 = m.chave(1, r.cenas[0], foto, 640, 360)
            wf2 = json.loads(json.dumps(WF_VIDEO)); wf2["3"]["inputs"]["steps"] = 30
            (t / "video.json").write_text(json.dumps(wf2))
            assert m.chave(1, r.cenas[0], foto, 640, 360) != k1               # editar o workflow invalida
            r.cenas[0].movimento_prompt = "outra coisa"
            assert m.chave(1, r.cenas[0], foto, 640, 360) != k1
    finally:
        srv.shutdown()


def test_workflow_sem_imagem_ou_sem_saida_de_video():
    srv, url = _servidor()
    try:
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            r = _projeto(t, url)
            wf = {"1": {"class_type": "X", "inputs": {"a": "{{prompt}}"}}}
            (t / "video.json").write_text(json.dumps(wf))
            m = movimento.GeradorMovimento(r, imagens.GeradorImagens("procedural", 7, t, r))
            try:
                m.verificar()
            except ValueError as e:
                assert "{{imagem}}" in str(e)
            else:
                raise AssertionError
            # o workflow devolve só imagem (sem nó de vídeo): vira aviso + reserva, não erro fatal
            (t / "video.json").write_text(json.dumps({k: v for k, v in WF_VIDEO.items() if k != "12"}))
            Falso.estado["esperar"] = 0
            foto = t / "foto.png"
            assert m.gerar(1, r.cenas[0], foto, 640, 360, t / "x.mp4") is None
            assert "VHS_VideoCombine" in m.avisos[0] and "Cena 1" in m.avisos[0]
    finally:
        srv.shutdown()


def test_ajustes_de_duracao():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _clipe_barra(t / "c.mp4")
        # congelar: anda e segura o último quadro
        animacao.renderizar_video(t / "c.mp4", None, 1.0, 2.0, 8, 128, 72, t / "cong.mp4")
        pos = _posicoes(t / "cong.mp4")
        assert abs(_duracao(t / "cong.mp4") - 2.0) < 0.15 and len(pos) == 16
        assert pos[7] > pos[0] and len(set(pos[8:])) <= 2 and pos[-1] >= pos[7] - 2, pos
        # vai e volta: sobe, desce, sobe de novo, sem repetir os quadros das pontas
        animacao.renderizar_video(t / "c.mp4", None, 1.0, 4.0, 8, 128, 72, t / "vv.mp4", "vai_e_volta")
        pos = _posicoes(t / "vv.mp4")
        assert abs(_duracao(t / "vv.mp4") - 4.0) < 0.15 and len(pos) == 32
        pico = max(range(len(pos)), key=pos.__getitem__)
        assert 5 <= pico <= 9, pos                                  # a barra chega ao fim (~quadro 7) e volta
        assert pos[pico + 3] < pos[pico] and pos[0] < pos[pico]
        assert pos[14] < pos[10] and min(pos[12:17]) <= pos[0] + 14  # voltou para perto do início
        assert max(pos[16:24]) > pos[16] + 40                       # e foi de novo para a direita (laço)
        # sem repetição das pontas: nenhum par de quadros iguais em sequência no laço
        assert sum(1 for a, b in zip(pos, pos[1:]) if a == b) <= 2, pos
    assert movimento.velocidade_para("desacelerar", 2.0, 3.0) == 2.0 / 3.0
    assert movimento.velocidade_para("desacelerar", 1.0, 5.0) == 0.5          # no máximo 2x mais lento
    assert movimento.velocidade_para("desacelerar", 4.0, 3.0) == 1.0
    assert movimento.velocidade_para("vai_e_volta", 1.0, 5.0) == 1.0


def test_pipeline_completo_com_movimento_ia_e_reserva():
    util.reiniciar()
    srv, url = _servidor(esperar=0)
    try:
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            _clipe_barra(t / "clip.mp4")
            Falso.estado["arquivos"]["clip.mp4"] = (t / "clip.mp4").read_bytes()
            r = _projeto(t, url, {"ajuste": "vai_e_volta"})
            log = []
            res = cli.construir(r, t / "s.mp4", "silencio", "procedural", False, 7, t / "trab", log=log.append)
            assert abs(res["duracao"] - 5.0) < 0.5 and Path(res["saida"]).stat().st_size > 2000
            assert len(Falso.estado["prompts"]) == 1                      # só a cena 1 pediu movimento
            ia = list((t / "trab").glob("ia_01_*.mp4")); clipe = list((t / "trab").glob("clipe_01_*.mp4"))
            assert len(ia) == 1 and len(clipe) == 1
            assert max(_posicoes(clipe[0])) > 60                           # o clipe da cena 1 tem a barra da IA
            # segunda rodada: tudo em cache, o ComfyUI não é chamado de novo
            cli.construir(r, t / "s.mp4", "silencio", "procedural", False, 7, t / "trab", log=lambda *_: None)
            assert len(Falso.estado["prompts"]) == 1

            # prévia rápida e --sem-movimento-ia não chamam a IA
            cli.construir(r, t / "p.mp4", "silencio", "procedural", True, 7, t / "trab2", log=log.append)
            cli.construir(r, t / "q.mp4", "silencio", "procedural", False, 7, t / "trab3", log=log.append, movimento_ia=False)
            assert len(Falso.estado["prompts"]) == 1 and any("prévia rápida" in m for m in log)

            # ComfyUI recusa o pedido: o vídeo sai mesmo assim, com a câmera virtual e um aviso
            Falso.estado.update(recusar=True)
            log2 = []
            res = cli.construir(r, t / "f.mp4", "silencio", "procedural", False, 7, t / "trab4", log=log2.append)
            assert Path(res["saida"]).stat().st_size > 2000
            assert any("movimento por IA falhou" in m and "Cena 1" in m for m in log2), log2
            assert not list((t / "trab4").glob("ia_*.mp4"))
    finally:
        util.reiniciar()
        srv.shutdown()


def test_exemplos_de_workflow_e_roteiro_da_pasta_exemplos_sao_validos():
    from videoia import comfy
    raiz = Path(__file__).resolve().parent.parent / "exemplos"
    img = comfy.carregar_workflow(raiz, "workflows/imagem_basico.json")
    vid = comfy.carregar_workflow(raiz, "workflows/video_svd_vhs.json")
    assert {"prompt", "negativo", "semente", "largura", "altura"} <= comfy.marcadores_de(img)
    assert {"imagem", "quadros", "fps", "semente"} <= comfy.marcadores_de(vid)
    comfy.preencher(img, {"prompt": "x", "negativo": "", "semente": 1, "largura": 512, "altura": 512})
    comfy.preencher(vid, {"imagem": "a.png", "quadros": 25, "fps": 12, "semente": 1, "largura": 768, "altura": 432})
    r = rot.carregar(str(raiz / "geracao_visual.yaml"), {})
    assert r.video_ia["ajuste"] == "vai_e_volta" and r.cenas[0].movimento_ia is True and r.cenas[2].semente == 1234
    ger = imagens.GeradorImagens("auto", 7, r.pasta, r)
    ger.verificar()
    movimento.GeradorMovimento(r, ger).verificar()
    assert movimento.ativo(r, r.cenas[0]) and not movimento.ativo(r, r.cenas[1])


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
