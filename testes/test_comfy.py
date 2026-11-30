"""Testes do cliente ComfyUI e dos provedores que o usam, contra um servidor SIMULADO.

Rode com:  python testes/test_comfy.py   (ou: python -m pytest testes)
Prova o formato dos pedidos (/prompt, /history, /view, /upload/image, /interrupt) como o ComfyUI
os documenta; não prova que um ComfyUI real aceite o seu workflow — isso depende dos seus modelos.
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from PIL import Image  # noqa: E402

from videoia import comfy, imagens, roteiro as rot, util  # noqa: E402

WF_IMAGEM = {
    "3": {"class_type": "KSampler", "inputs": {"seed": "{{semente}}", "steps": 20, "positive": ["6", 0]}},
    "5": {"class_type": "EmptyLatentImage", "inputs": {"width": "{{largura}}", "height": "{{altura}}"}},
    "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{prompt}}, alta qualidade"}},
    "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{negativo}}"}},
    "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "videoia"}},
}


def _png(w=96, h=64, cor=(20, 120, 220)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), cor).save(b, "PNG")
    return b.getvalue()


class Falso(BaseHTTPRequestHandler):
    estado: dict = {}

    def log_message(self, *a):
        pass

    def _json(self, obj, codigo=200):
        corpo = json.dumps(obj).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_POST(self):
        E = Falso.estado
        corpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/prompt":
            wf = json.loads(corpo)["prompt"]
            E["prompts"].append(wf)
            if E.get("recusar"):
                return self._json({"error": {"message": "Prompt outputs failed validation"},
                                   "node_errors": {"4": {"class_type": "CheckpointLoaderSimple", "errors": [
                                       {"message": "Value not in list", "details": "ckpt_name: 'x.safetensors'"}]}}}, 400)
            pid = f"p{len(E['prompts'])}"
            E["polls"][pid] = 0
            return self._json({"prompt_id": pid, "number": len(E["prompts"]), "node_errors": {}})
        if self.path == "/upload/image":
            E["uploads"].append(corpo)
            return self._json({"name": "ref_enviada.png", "subfolder": "", "type": "input"})
        if self.path == "/interrupt":
            E["interrompido"] = True
            return self._json({})
        self._json({}, 404)

    def do_GET(self):
        E = Falso.estado
        u = urlparse(self.path)
        if u.path.startswith("/history/"):
            pid = u.path.rsplit("/", 1)[1]
            E["polls"][pid] += 1
            if E.get("nunca") or E["polls"][pid] <= E.get("esperar", 2):
                return self._json({})
            if E.get("erro_execucao"):
                return self._json({pid: {"outputs": {}, "status": {"status_str": "error", "completed": False, "messages": [
                    ["execution_error", {"exception_message": "CUDA out of memory"}]]}}})
            if E.get("sem_saida"):
                return self._json({pid: {"outputs": {"3": {}}, "status": {"status_str": "success", "completed": True}}})
            wf = E["prompts"][int(pid[1:]) - 1]
            if any(n.get("class_type") == "VHS_VideoCombine" for n in wf.values()):
                saida = {"12": {"gifs": [{"filename": "clip.mp4", "subfolder": "", "type": "output"}]}}
            else:
                saida = {"8": {"images": [{"filename": "prev.png", "subfolder": "", "type": "temp"}]},
                         "9": {"images": [{"filename": "final.png", "subfolder": "sub", "type": "output"}]}}
            return self._json({pid: {"outputs": saida, "status": {"status_str": "success", "completed": True}}})
        if u.path == "/view":
            q = parse_qs(u.query)
            E["vistos"].append({k: v[0] for k, v in q.items()})
            nome = q["filename"][0]
            dados = E["arquivos"].get(nome) or (E["png"] if q.get("type", [""])[0] != "temp" else b"PREVIA")
            self.send_response(200)
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
            return
        self._json({}, 404)


def _servidor(**estado):
    Falso.estado = {"prompts": [], "uploads": [], "polls": {}, "vistos": [], "arquivos": {}, "png": _png(), **estado}
    s = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"


def _projeto(t: Path, url, extra=None, workflows=None):
    for nome, wf in (workflows or {"imagem.json": WF_IMAGEM}).items():
        (t / nome).write_text(json.dumps(wf))
    d = {"titulo": "x", "personagens": {"Marta": {"descricao": "mulher de casaco azul", "semente": 42, "referencia": "marta.png"}},
         "imagens": {"provedor": "comfyui", "url": url, "workflow": "imagem.json", "intervalo": 0.02, **(extra or {})},
         "cenas": [{"visual": "Marta no farol", "narracao": "a"}, {"visual": "estrada vazia", "narracao": "b"}]}
    (t / "marta.png").write_bytes(_png(40, 40, (200, 50, 50)))
    return rot.de_dicionario(d, t, "t")


def test_preencher_tipos_e_marcadores_desconhecidos():
    wf = comfy.preencher(WF_IMAGEM, {"prompt": "um gato", "negativo": "", "semente": 7, "largura": 512, "altura": 768})
    assert wf["3"]["inputs"]["seed"] == 7 and isinstance(wf["3"]["inputs"]["seed"], int)      # número continua número
    assert wf["5"]["inputs"] == {"width": 512, "height": 768}
    assert wf["6"]["inputs"]["text"] == "um gato, alta qualidade"                              # dentro de texto
    assert WF_IMAGEM["3"]["inputs"]["seed"] == "{{semente}}"                                   # original intacto
    try:
        comfy.preencher({"1": {"inputs": {"a": "{{cor}}"}}}, {"prompt": ""})
    except ValueError as e:
        assert "{{cor}}" in str(e) and "{{prompt}}" in str(e)
    else:
        raise AssertionError


def test_workflow_no_formato_da_interface_e_recusado():
    with tempfile.TemporaryDirectory() as t:
        Path(t, "ui.json").write_text(json.dumps({"nodes": [], "links": []}))
        Path(t, "quebrado.json").write_text("{nao e json")
        for nome, trecho in (("ui.json", "Save (API Format)"), ("quebrado.json", "JSON"), ("nao_existe.json", "não encontrado")):
            try:
                comfy.carregar_workflow(Path(t), nome)
            except ValueError as e:
                assert trecho in str(e), (nome, e)
            else:
                raise AssertionError(nome)


def test_imagem_pelo_workflow_do_usuario():
    srv, url = _servidor(esperar=3)
    try:
        with tempfile.TemporaryDirectory() as t:
            r = _projeto(Path(t), url, {"negativo": "borrado"})
            g = imagens.GeradorImagens("auto", 7, Path(t), r)
            g.verificar()
            out = g.gerar(1, r.cenas[0], "pintura", 1920, 1080, Path(t) / "i.png")
            assert Image.open(out).size == (96, 64)
            wf = Falso.estado["prompts"][0]
            assert wf["3"]["inputs"]["seed"] == 42                                  # semente fixa da Marta
            assert wf["5"]["inputs"]["width"] == 1024 and wf["5"]["inputs"]["height"] == 576   # lado_max 1024, múltiplo de 8
            assert "Marta: mulher de casaco azul" in wf["6"]["inputs"]["text"] and wf["7"]["inputs"]["text"] == "borrado"
            assert Falso.estado["polls"]["p1"] >= 4                                 # esperou o trabalho terminar
            assert [v["filename"] for v in Falso.estado["vistos"]] == ["final.png"]   # ignorou a prévia temporária
            assert Falso.estado["vistos"][0]["subfolder"] == "sub"
            assert not Falso.estado["uploads"]                                      # workflow sem {{referencia}}
    finally:
        srv.shutdown()


def test_referencia_envia_imagem_e_escolhe_o_workflow():
    srv, url = _servidor(esperar=0)
    wf_ref = json.loads(json.dumps(WF_IMAGEM))
    wf_ref["20"] = {"class_type": "LoadImage", "inputs": {"image": "{{referencia}}"}}
    try:
        with tempfile.TemporaryDirectory() as t:
            r = _projeto(Path(t), url, {"workflow_referencia": "com_ref.json"},
                         {"imagem.json": WF_IMAGEM, "com_ref.json": wf_ref})
            g = imagens.GeradorImagens("auto", 7, Path(t), r)
            g.gerar(2, r.cenas[1], "", 640, 360, Path(t) / "a.png")              # sem personagem -> workflow comum
            assert "20" not in Falso.estado["prompts"][0] and not Falso.estado["uploads"]
            g.gerar(1, r.cenas[0], "", 640, 360, Path(t) / "b.png")              # Marta tem referência -> com_ref.json
            assert Falso.estado["prompts"][1]["20"]["inputs"]["image"] == "ref_enviada.png"
            assert len(Falso.estado["uploads"]) == 1 and b"marta.png" in Falso.estado["uploads"][0]

            # só um workflow que exige referência + cena sem personagem: erro que explica o que fazer
            r2 = _projeto(Path(t), url, None, {"imagem.json": wf_ref})
            g2 = imagens.GeradorImagens("auto", 7, Path(t), r2)
            try:
                g2.gerar(2, r2.cenas[1], "", 640, 360, Path(t) / "c.png")
            except ValueError as e:
                assert "{{referencia}}" in str(e) and "workflow_referencia" in str(e)
            else:
                raise AssertionError
    finally:
        srv.shutdown()


def test_erros_do_comfyui_ficam_claros():
    for estado, trecho in (({"recusar": True}, "CheckpointLoaderSimple"), ({"erro_execucao": True, "esperar": 0}, "CUDA out of memory"),
                           ({"sem_saida": True, "esperar": 0}, "sem gerar imagem")):
        srv, url = _servidor(**estado)
        try:
            with tempfile.TemporaryDirectory() as t:
                r = _projeto(Path(t), url)
                g = imagens.GeradorImagens("auto", 7, Path(t), r)
                try:
                    g.gerar(2, r.cenas[1], "", 320, 180, Path(t) / "x.png")
                except RuntimeError as e:
                    assert "Cena 2" in str(e) and "comfyui" in str(e) and trecho in str(e), (estado, str(e))
                else:
                    raise AssertionError(estado)
        finally:
            srv.shutdown()


def test_cancelar_interrompe_o_comfyui_e_propaga():
    srv, url = _servidor(nunca=True)
    try:
        util.reiniciar()
        with tempfile.TemporaryDirectory() as t:
            r = _projeto(Path(t), url)
            g = imagens.GeradorImagens("auto", 7, Path(t), r)
            threading.Timer(0.4, util.cancelar).start()
            t0 = time.time()
            try:
                g.gerar(2, r.cenas[1], "", 320, 180, Path(t) / "x.png")
            except util.Cancelado:
                pass
            else:
                raise AssertionError("deveria propagar Cancelado (e não virar erro do provedor)")
            assert time.time() - t0 < 5 and Falso.estado.get("interrompido")      # mandou /interrupt
    finally:
        util.reiniciar()
        srv.shutdown()


def test_editar_o_workflow_invalida_o_cache():
    with tempfile.TemporaryDirectory() as t:
        r = _projeto(Path(t), "http://127.0.0.1:1")
        g = imagens.GeradorImagens("auto", 7, Path(t), r)
        k1 = g.chave(1, r.cenas[0], "", 640, 360)
        assert g.chave(1, r.cenas[0], "", 640, 360) == k1
        wf = json.loads(json.dumps(WF_IMAGEM)); wf["3"]["inputs"]["steps"] = 40
        Path(t, "imagem.json").write_text(json.dumps(wf))
        assert g.chave(1, r.cenas[0], "", 640, 360) != k1


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
