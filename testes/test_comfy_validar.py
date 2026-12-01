"""--validar-workflow: confere o JSON do ComfyUI (arquivo e, com o servidor ligado, nós/modelos/saída)."""
import copy
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from videoia import cli, comfy_validar  # noqa: E402
from videoia.diagnostico import AVISO, FALHA, OK, PULADO  # noqa: E402

EXEMPLO = Path(__file__).resolve().parent.parent / "exemplos" / "workflows"
CKPTS = ["realvis.safetensors", "dream.safetensors"]


def _info(modelos=CKPTS, combo_novo=False):
    def lista(v):
        return ["COMBO", {"options": v}] if combo_novo else [v]
    return {
        "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": lista(modelos)}}, "output_node": False},
        "EmptyLatentImage": {"input": {"required": {"width": ["INT", {}], "height": ["INT", {}], "batch_size": ["INT", {}]}}},
        "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}], "clip": ["CLIP"]}}},
        "KSampler": {"input": {"required": {"sampler_name": lista(["euler", "dpmpp_2m"]), "scheduler": lista(["normal", "karras"]),
                                            "seed": ["INT", {}], "steps": ["INT", {}]}}},
        "VAEDecode": {"input": {"required": {}}},
        "SaveImage": {"input": {"required": {"filename_prefix": ["STRING", {}]}}, "output_node": True},
    }


class Falso(BaseHTTPRequestHandler):
    info: dict = {}

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/system_stats":
            corpo, codigo = b"{}", 200
        elif self.path.startswith("/object_info/"):
            nome = self.path.rsplit("/", 1)[1]
            corpo, codigo = (json.dumps({nome: Falso.info[nome]}).encode(), 200) if nome in Falso.info else (b"{}", 200)
        else:
            corpo, codigo = b"{}", 404
        self.send_response(codigo); self.send_header("Content-Length", str(len(corpo))); self.end_headers(); self.wfile.write(corpo)


@pytest.fixture
def comfy_falso():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Falso.info = _info()
    antigo = os.environ.get("VIDEOIA_COMFY_URL")
    os.environ["VIDEOIA_COMFY_URL"] = f"http://127.0.0.1:{srv.server_address[1]}"
    yield os.environ["VIDEOIA_COMFY_URL"]
    srv.shutdown()
    if antigo is None:
        os.environ.pop("VIDEOIA_COMFY_URL", None)
    else:
        os.environ["VIDEOIA_COMFY_URL"] = antigo


def _wf():
    return json.loads((EXEMPLO / "imagem_basico.json").read_text(encoding="utf-8"))


def _por_nome(res):
    return {r.nome: r for r in res}


def test_arquivo_do_exemplo_esta_certo_sem_comfyui():
    r = _por_nome(comfy_validar.validar(_wf(), "imagem", ao_vivo=False))
    assert r["Formato"].estado == OK and r["Ligações"].estado == OK and r["Marcadores"].estado == OK


def test_arquivo_pega_marcador_desconhecido_ligacao_solta_e_o_que_falta():
    wf = _wf()
    wf["6"]["inputs"]["text"] = "{{prompt}} {{estilo}}"
    wf["3"]["inputs"]["model"] = ["99", 0]
    r = _por_nome(comfy_validar.validar(wf, "imagem", ao_vivo=False))
    assert r["Marcadores"].estado == FALHA and "{{estilo}}" in r["Marcadores"].detalhe
    assert r["Ligações"].estado == FALHA and "nó 99" in r["Ligações"].detalhe
    wf = _wf()
    wf["6"]["inputs"]["text"] = "texto fixo"; wf["3"]["inputs"]["seed"] = 5
    m = [x for x in comfy_validar.validar(wf, "imagem", ao_vivo=False) if x.nome == "Marcadores"][0]
    assert m.estado == AVISO and "{{prompt}}" in m.detalhe and "{{semente}}" in m.detalhe
    # formato da interface (sem class_type) e vídeo sem {{imagem}}
    assert comfy_validar.validar({"1": {"foo": 1}}, "imagem", ao_vivo=False)[0].estado == FALHA
    v = [x for x in comfy_validar.validar(_wf(), "video", ao_vivo=False) if x.nome == "Marcadores"]
    assert any(x.estado == FALHA and "{{imagem}}" in x.detalhe for x in v)
    with pytest.raises(ValueError):
        comfy_validar.validar(_wf(), "audio")


def test_exemplos_de_video_do_repositorio_passam_na_conferencia_do_arquivo():
    wf = json.loads((EXEMPLO / "video_svd_vhs.json").read_text(encoding="utf-8"))
    r = comfy_validar.validar(wf, "video", ao_vivo=False)
    assert all(x.estado in (OK, AVISO) for x in r), r


def test_com_comfyui_ligado_pega_modelo_de_exemplo_e_depois_aprova(comfy_falso):
    r = _por_nome(comfy_validar.validar(_wf(), "imagem", comfy_falso))
    assert r["ComfyUI"].estado == OK and r["Nós"].estado == OK
    assert r["Valores"].estado == FALHA and "TROQUE" in r["Valores"].detalhe and "realvis.safetensors" in r["Valores"].detalhe
    wf = _wf(); wf["4"]["inputs"]["ckpt_name"] = "realvis.safetensors"
    r = _por_nome(comfy_validar.validar(wf, "imagem", comfy_falso))
    assert r["Valores"].estado == OK and r["Saída"].estado == OK and "SaveImage" in r["Saída"].detalhe
    wf["3"]["inputs"]["sampler_name"] = "nao_existe"
    assert "sampler_name" in _por_nome(comfy_validar.validar(wf, "imagem", comfy_falso))["Valores"].detalhe


def test_no_que_nao_existe_no_comfyui_e_workflow_sem_saida(comfy_falso):
    wf = _wf(); wf["4"]["inputs"]["ckpt_name"] = "realvis.safetensors"
    wf["20"] = {"class_type": "NoDeOutroPacote", "inputs": {}}
    r = _por_nome(comfy_validar.validar(wf, "imagem", comfy_falso))
    assert r["Nós"].estado == FALHA and "NoDeOutroPacote" in r["Nós"].detalhe
    wf = _wf(); wf["4"]["inputs"]["ckpt_name"] = "realvis.safetensors"; del wf["9"]
    r = _por_nome(comfy_validar.validar(wf, "imagem", comfy_falso))
    assert r["Saída"].estado == FALHA


def test_formato_novo_de_lista_do_object_info_e_modelos_nenhum_instalado(comfy_falso):
    Falso.info = _info(combo_novo=True)
    wf = _wf(); wf["4"]["inputs"]["ckpt_name"] = "dream.safetensors"
    assert _por_nome(comfy_validar.validar(wf, "imagem", comfy_falso))["Valores"].estado == OK
    Falso.info = _info(modelos=[])
    r = _por_nome(comfy_validar.validar(wf, "imagem", comfy_falso))
    assert r["Valores"].estado == FALHA and "nenhum instalado" in r["Valores"].detalhe


def test_comfyui_desligado_so_confere_o_arquivo():
    antigo = os.environ.get("VIDEOIA_COMFY_URL")
    os.environ["VIDEOIA_COMFY_URL"] = "http://127.0.0.1:1"
    try:
        r = _por_nome(comfy_validar.validar(_wf(), "imagem", "http://127.0.0.1:1"))
        assert r["ComfyUI"].estado == PULADO and r["Formato"].estado == OK
        assert cli.main(["--validar-workflow", str(EXEMPLO / "imagem_basico.json")]) == 0    # só o arquivo: sem falha
    finally:
        if antigo is None:
            os.environ.pop("VIDEOIA_COMFY_URL", None)
        else:
            os.environ["VIDEOIA_COMFY_URL"] = antigo


def test_cli_codigo_de_saida_e_erros_de_arquivo(comfy_falso, tmp_path, capsys):
    assert cli.main(["--validar-workflow", str(EXEMPLO / "imagem_basico.json")]) == 1      # modelo de exemplo não existe
    saida = capsys.readouterr().out
    assert "[FALHA] Valores" in saida and "Conferência do workflow" in saida
    ok = copy.deepcopy(_wf()); ok["4"]["inputs"]["ckpt_name"] = "realvis.safetensors"
    arq = tmp_path / "meu.json"; arq.write_text(json.dumps(ok), encoding="utf-8")
    assert cli.main(["--validar-workflow", str(arq)]) == 0
    assert cli.main(["--validar-workflow", str(tmp_path / "nao_existe.json")]) == 2
    (tmp_path / "ui.json").write_text(json.dumps({"nodes": [], "links": []}), encoding="utf-8")
    assert cli.main(["--validar-workflow", str(tmp_path / "ui.json")]) == 2                 # formato da interface


def test_diagnostico_com_roteiro_confere_o_workflow_de_imagem_e_o_de_video(comfy_falso, tmp_path):
    from videoia import diagnostico, roteiro as rot
    (tmp_path / "wf.json").write_text((EXEMPLO / "imagem_basico.json").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "vid.json").write_text((EXEMPLO / "video_svd_vhs.json").read_text(encoding="utf-8"), encoding="utf-8")
    dados = {"titulo": "t", "imagens": {"provedor": "comfyui", "workflow": "wf.json"},
             "video_ia": {"workflow": "vid.json"}, "cenas": [{"narracao": "a", "visual": "b"}]}
    r = rot.de_dicionario(dados, tmp_path)
    res = {x.nome: x for x in diagnostico._imagens(r)}
    assert res["Workflow de imagem"].estado == FALHA and "TROQUE" in res["Workflow de imagem"].detalhe     # modelo de exemplo
    assert res["Workflow de vídeo"].estado == FALHA                                                     # o fake não tem os nós do SVD/VHS
    ok = _wf(); ok["4"]["inputs"]["ckpt_name"] = "realvis.safetensors"
    (tmp_path / "wf.json").write_text(json.dumps(ok), encoding="utf-8")
    res = {x.nome: x for x in diagnostico._imagens(r)}
    assert res["Workflow de imagem"].estado == OK
    # sem roteiro, ou sem ComfyUI no roteiro, nada é acrescentado
    assert not [x for x in diagnostico._imagens(None) if x.nome.startswith("Workflow")]
