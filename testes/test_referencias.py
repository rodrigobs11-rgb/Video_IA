"""Retratos de referência dos personagens, semente por cena, estimativa e prévia de uma cena (módulo 3).
Servidor ComfyUI SIMULADO: prova o fluxo, não que o seu modelo mantenha o rosto igual."""
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from PIL import Image  # noqa: E402

from test_comfy import WF_IMAGEM, Falso, _servidor  # noqa: E402
from videoia import cli, imagens, roteiro as rot  # noqa: E402


def _roteiro(t: Path, url, extra=None, personagens=None):
    wf_ref = json.loads(json.dumps(WF_IMAGEM))
    wf_ref["20"] = {"class_type": "LoadImage", "inputs": {"image": "{{referencia}}"}}
    (t / "imagem.json").write_text(json.dumps(WF_IMAGEM))
    (t / "com_ref.json").write_text(json.dumps(wf_ref))
    d = {"titulo": "x", "estilo_visual": "aquarela", "musica": "nenhum",
         "personagens": personagens or {"José da Silva": {"descricao": "homem de barba, casaco verde"},
                                        "Sem Desc": {"voz": "pt-BR-AntonioNeural"}},
         "imagens": {"provedor": "comfyui", "url": url, "workflow": "imagem.json",
                     "workflow_referencia": "com_ref.json", "intervalo": 0.02, **(extra or {})},
         "cenas": [{"visual": "José da Silva no porto", "duracao": 2},
                   {"visual": "rua vazia", "duracao": 2, "semente": 999}]}
    return rot.de_dicionario(d, t, "t")


def test_slug():
    assert imagens.slug("José da Silva") == "jose_da_silva" and imagens.slug("???") == "personagem"


def test_retrato_vira_referencia_automatica_nas_cenas():
    srv, url = _servidor(esperar=0)
    try:
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            r = _roteiro(t, url)
            g = imagens.GeradorImagens("auto", 7, t, r)
            jose = r.personagem("José da Silva")
            assert g.referencia_de(jose) is None
            arq = g.gerar_referencia(jose)
            assert arq == t / "personagens" / "jose_da_silva.png" and Image.open(arq).size == (96, 64)
            texto = Falso.estado["prompts"][0]["6"]["inputs"]["text"]
            assert "retrato" in texto and "casaco verde" in texto and "aquarela" in texto
            assert not Falso.estado["uploads"]                         # o retrato não usa referência
            assert not list((t / "personagens").glob("*.tmp.*"))
            # sem refazer, não gasta outra geração
            assert g.gerar_referencia(jose) == arq and len(Falso.estado["prompts"]) == 1
            # agora a cena 1 enxerga a referência sozinha e usa o workflow com referência
            assert g.referencia_de(jose) == arq
            g.gerar(1, r.cenas[0], r.estilo_visual, 640, 360, t / "c1.png")
            assert Falso.estado["prompts"][1]["20"]["inputs"]["image"] == "ref_enviada.png"
            assert b"jose_da_silva.png" in Falso.estado["uploads"][0]
            # trocar a imagem de referência muda a chave do cache
            k1 = g.chave(1, r.cenas[0], r.estilo_visual, 640, 360)
            Image.new("RGB", (50, 50), (1, 2, 3)).save(arq)
            assert g.chave(1, r.cenas[0], r.estilo_visual, 640, 360) != k1
            # refazer = gera de novo
            g.gerar_referencia(jose, refazer=True)
            assert len(Falso.estado["prompts"]) == 3
    finally:
        srv.shutdown()


def test_retrato_exige_ia_de_verdade_e_descricao():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        r = _roteiro(t, "http://127.0.0.1:1")
        g = imagens.GeradorImagens("procedural", 7, t, r)
        for nome, tipo, trecho in (("José da Silva", RuntimeError, "provedor de IA"), ("Sem Desc", ValueError, "descricao")):
            try:
                g.gerar_referencia(r.personagem(nome))
            except tipo as e:
                assert trecho in str(e), str(e)
            else:
                raise AssertionError(nome)
        assert not (t / "personagens").exists() or not list((t / "personagens").glob("*.png"))


def test_semente_da_cena_vence_a_do_personagem_e_a_global():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        r = _roteiro(t, "http://127.0.0.1:1", personagens={"José da Silva": {"descricao": "x", "semente": 42}})
        g = imagens.GeradorImagens("auto", 7, t, r)
        assert g.pedido(1, r.cenas[0], "", 64, 64).semente == 42       # personagem sozinho
        assert g.pedido(2, r.cenas[1], "", 64, 64).semente == 999      # semente da cena
        r.cenas[0].semente = 5
        assert g.pedido(1, r.cenas[0], "", 64, 64).semente == 5


def test_estimar_conta_sem_gerar_e_enxerga_o_cache():
    srv, url = _servidor(esperar=0)
    try:
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            r = _roteiro(t, url)
            r.cenas[1].imagem = None
            saida, trab = t / "s.mp4", t / "trab"
            e = cli.estimar(r, saida, trab, "auto", 7)
            assert (e["cenas"], e["imagens_novas"], e["imagens_prontas"]) == (2, 2, 0)
            assert e["referencias_faltando"] == ["José da Silva"] and not Falso.estado["prompts"]
            # gera só a cena 2 (prévia de uma cena): o cache passa a contar
            w, h = cli._tamanho(r, True)
            vis = cli.gerar_cena(r, 2, trab, "auto", 7, rapido=True, log=lambda *_: None)
            assert vis.exists() and len(Falso.estado["prompts"]) == 1
            e = cli.estimar(r, saida, trab, "auto", 7, rapido=True)
            assert (e["imagens_novas"], e["imagens_prontas"]) == (1, 1)
            txt = cli.texto_estimativa(e)
            assert "a gerar: 1" in txt and "--referencias" in txt and "Nada foi gerado" in txt
            try:
                cli.gerar_cena(r, 9, trab)
            except ValueError as ex:
                assert "Cena 9" in str(ex)
            else:
                raise AssertionError
    finally:
        srv.shutdown()


def test_linha_de_comando_referencias_e_estimar():
    srv, url = _servidor(esperar=0)
    try:
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            _roteiro(t, url)
            import yaml
            d = {"titulo": "x", "personagens": {"José da Silva": {"descricao": "homem de barba"}},
                 "imagens": {"provedor": "comfyui", "url": url, "workflow": "imagem.json", "intervalo": 0.02},
                 "cenas": [{"visual": "José da Silva no porto", "duracao": 2}]}
            (t / "r.yaml").write_text(yaml.safe_dump(d, allow_unicode=True))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert cli.main([str(t / "r.yaml"), "--estimar"]) == 0
            assert "imagens por IA a gerar: 1" in out.getvalue() and not Falso.estado["prompts"]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert cli.main([str(t / "r.yaml"), "--referencias"]) == 0
            assert (t / "personagens" / "jose_da_silva.png").exists() and "1 retrato(s)" in out.getvalue()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert cli.main([str(t / "r.yaml"), "--referencias"]) == 0     # de novo: não regera
            assert "já tem referência" in out.getvalue() and len(Falso.estado["prompts"]) == 1
    finally:
        srv.shutdown()


def _http(porta, rota, corpo=None, metodo="POST"):
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{porta}{rota}", method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _esperar(porta, jid):
    import time
    for _ in range(200):
        _, j = _http(porta, f"/api/job?id={jid}", metodo="GET")
        if j["estado"] != "rodando":
            return j
        time.sleep(0.05)
    raise AssertionError("trabalho não terminou")


def test_servidor_previa_de_uma_cena_e_retrato():
    import threading
    from http.server import ThreadingHTTPServer
    from videoia import servidor
    srv, url = _servidor(esperar=0)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        _roteiro(t, url)
        dados = {"titulo": "x", "personagens": {"José da Silva": {"descricao": "homem de barba"}},
                 "imagens": {"provedor": "comfyui", "url": url, "workflow": "imagem.json", "intervalo": 0.02},
                 "cenas": [{"visual": "José da Silva no porto", "duracao": 2}, {"visual": "rua", "duracao": 2}]}
        servidor.E.arquivo, servidor.E.pasta, servidor.E.jobs = t / "p.yaml", t, {}
        web = ThreadingHTTPServer(("127.0.0.1", 0), servidor.Handler)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        porta = servidor.E.porta = web.server_address[1]
        try:
            st, j = _http(porta, "/api/gerar-cena", {"dados": dados, "cena": 2})
            assert st == 200, j
            fim = _esperar(porta, j["id"])
            assert fim["estado"] == "ok", fim
            res = fim["resultado"]
            assert res["cena"] == 2 and res["miniatura"] and res["arquivo"].startswith("img_02_") and not res["video"]
            assert len(Falso.estado["prompts"]) == 1                         # só a cena 2
            assert (t / ".videoia_trabalho" / res["arquivo"]).exists()
            # a imagem é servida ao navegador
            import urllib.request
            with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/arquivo?id={j['id']}&n={res['miniatura']}") as f:
                assert f.read(3) == b"\xff\xd8\xff"

            st, j = _http(porta, "/api/gerar-cena", {"dados": dados, "cena": 7})
            assert st == 422 and "não existe" in j["erro"]
            st, j = _http(porta, "/api/referencia", {"dados": dados})
            assert st == 422

            st, j = _http(porta, "/api/referencia", {"dados": dados, "personagem": "José da Silva"})
            fim = _esperar(porta, j["id"])
            assert fim["estado"] == "ok" and fim["resultado"]["referencia"] == "personagens/jose_da_silva.png", fim
            assert (t / "personagens" / "jose_da_silva.png").exists()
            st, j = _http(porta, "/api/referencia", {"dados": dados, "personagem": "Fulano"})
            fim = _esperar(porta, j["id"])
            assert fim["estado"] == "erro" and "Fulano" in fim["erro"]
        finally:
            web.shutdown()
            srv.shutdown()


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
