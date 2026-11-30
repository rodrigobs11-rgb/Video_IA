"""Testes de personagens, provedores de imagem e dublagem por personagem.

Rode com:  python testes/test_personagens.py   (ou: python -m pytest testes)
Os serviços externos (Stable Diffusion, API paga, edge-tts) são SIMULADOS: estes testes
provam o formato dos pedidos e a lógica do pipeline, não o serviço real.
"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from PIL import Image  # noqa: E402

from videoia import imagens, roteiro as rot, voz  # noqa: E402

BASE = {
    "titulo": "Teste",
    "personagens": {
        "Marta": {"descricao": "mulher jovem, casaco azul", "genero": "f", "semente": 42,
                  "referencia": "marta.png"},
        "Beto": "homem idoso de barba branca",
    },
    "cenas": [
        {"visual": "Marta entra no farol", "falas": [
            {"personagem": "Marta", "texto": "Tem alguém aí?", "emocao": "medo"},
            "Beto: Só o vento, menina.",
            {"texto": "Ela respirou fundo."},
        ]},
        {"visual": "uma estrada vazia ao amanhecer", "narracao": "Tudo parecia calmo."},
    ],
}


def _roteiro(extra=None, pasta=None):
    d = json.loads(json.dumps(BASE))
    d.update(extra or {})
    return rot.de_dicionario(d, Path(pasta or "."), "t")


def _png(w=64, h=32, cor=(200, 30, 30)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), cor).save(b, "PNG")
    return b.getvalue()


# ------------------------------------------------------------------ roteiro


def test_personagens_e_falas_sao_lidos():
    r = _roteiro()
    assert set(r.personagens) == {"Marta", "Beto"}
    assert r.personagens["Marta"].semente == 42 and r.personagens["Marta"].genero == "f"
    f = r.cenas[0].falas
    assert [(x.personagem, x.emocao) for x in f] == [("Marta", "medo"), ("Beto", None), (None, None)]
    assert r.cenas[0].texto_falado.startswith("Tem alguém aí? Só o vento")
    assert r.cenas[1].falas_efetivas()[0].texto == "Tudo parecia calmo."   # narração vira fala do narrador


def test_erros_claros():
    casos = [
        ({"cenas": [{"visual": "x", "falas": [{"personagem": "Zé", "texto": "oi"}]}]}, "Zé"),
        ({"cenas": [{"visual": "x", "falas": [{"texto": "oi", "emocao": "furioso demais"}]}]}, "emoção"),
        ({"cenas": [{"visual": "x", "personagens": ["Fulano"]}]}, "Fulano"),
        ({"personagens": {"Narrador": "x"}}, "reservado"),
        ({"personagens": {"Ana": {"referencia": "ana.txt"}}}, "imagem"),
        ({"personagens": {"Ana": {"semente": "abc"}}}, "semente"),
        ({"personagens": {"Ana": "a", "ana": "b"}}, "duas vezes"),
    ]
    for extra, trecho in casos:
        try:
            _roteiro(extra)
        except ValueError as e:
            assert trecho in str(e), (extra, e)
        else:
            raise AssertionError(f"deveria falhar: {extra}")


def test_aliases_de_emocao():
    r = _roteiro({"cenas": [{"visual": "x", "emocao": "Feliz",
                             "falas": [{"texto": "oi", "emocao": "assustada"}]}]})
    assert r.cenas[0].emocao == "alegre" and r.cenas[0].falas[0].emocao == "medo"


# ------------------------------------------------------------------ prompts


def test_prompt_injeta_descricao_e_semente_fixa():
    r = _roteiro()
    g = imagens.GeradorImagens("procedural", 7, Path("."), r)
    p = g.pedido(1, r.cenas[0], "pintura a óleo", 1280, 720)
    assert "Marta: mulher jovem, casaco azul" in p.prompt and p.prompt.endswith("pintura a óleo")
    assert "Beto" not in p.prompt            # não aparece na cena
    assert p.semente == 42                   # sozinha na cena: usa a semente fixa dela
    assert [x.name for x in p.referencias] == ["marta.png"]
    p2 = g.pedido(2, r.cenas[1], "", 1280, 720)
    assert p2.prompt == "uma estrada vazia ao amanhecer" and p2.semente == 9


def test_personagens_explicitos_vencem_a_deteccao():
    r = _roteiro({"cenas": [{"visual": "Marta entra no farol", "personagens": ["Beto"]},
                            {"visual": "Marta e Beto", "personagens": []}]})
    g = imagens.GeradorImagens("procedural", 7, Path("."), r)
    assert "Beto: homem idoso" in g.pedido(1, r.cenas[0], "", 640, 360).prompt
    assert "Marta:" not in g.pedido(1, r.cenas[0], "", 640, 360).prompt
    assert g.pedido(2, r.cenas[1], "", 640, 360).prompt == "Marta e Beto"


def test_chave_de_cache_muda_com_descricao_e_provedor():
    r = _roteiro()
    g = imagens.GeradorImagens("procedural", 7, Path("."), r)
    k1 = g.chave(1, r.cenas[0], "", 640, 360)
    r.personagens["Marta"].descricao = "mulher idosa"
    assert g.chave(1, r.cenas[0], "", 640, 360) != k1
    assert imagens.GeradorImagens("a1111", 7, Path("."), r).chave(1, r.cenas[0], "", 640, 360) != \
        g.chave(1, r.cenas[0], "", 640, 360)


def test_reserva_procedural_nao_vira_cache_de_ia():
    with tempfile.TemporaryDirectory() as t:
        r = _roteiro()
        g = imagens.GeradorImagens("auto", 7, Path(t), r)
        g._web_ok = False                                      # simula estar sem internet
        destino = Path(t) / "img.png"
        out = g.gerar(2, r.cenas[1], "", 320, 180, destino)
        assert out.name == "img_proc.png" and out.exists() and not destino.exists()


# ------------------------------------------------------------ servidores simulados


class Falso(BaseHTTPRequestHandler):
    pedidos: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        corpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        Falso.pedidos.append((self.path, dict(self.headers), corpo))
        if self.path == "/sdapi/v1/txt2img":
            resp = {"images": [base64.b64encode(_png(96, 64, (10, 120, 200))).decode()]}
        elif "/images/" in self.path:
            resp = {"data": [{"b64_json": base64.b64encode(_png(128, 64, (200, 120, 10))).decode()}]}
        else:
            self.send_response(404); self.end_headers(); return
        out = json.dumps(resp).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def _servidor():
    Falso.pedidos = []
    s = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"


def test_a1111_formato_do_pedido():
    srv, url = _servidor()
    try:
        with tempfile.TemporaryDirectory() as t:
            Path(t, "marta.png").write_bytes(_png())
            r = _roteiro({"imagens": {"provedor": "a1111", "url": url, "passos": 12, "negativo": "borrado",
                                      "modelo": "meu.safetensors",
                                      "controlnet": {"modelo": "ip-adapter [abc]", "peso": 0.6}}}, t)
            g = imagens.GeradorImagens("auto", 7, Path(t), r)     # "auto" cede ao roteiro
            assert g.motor == "a1111"
            g.verificar()
            out = g.gerar(1, r.cenas[0], "estilo x", 1280, 720, Path(t) / "a.png")
            assert Image.open(out).size == (96, 64)
            caminho, _, corpo = Falso.pedidos[0]
            j = json.loads(corpo)
            assert caminho == "/sdapi/v1/txt2img"
            assert j["steps"] == 12 and j["negative_prompt"] == "borrado" and j["seed"] == 42
            assert j["width"] % 8 == 0 and j["height"] % 8 == 0 and max(j["width"], j["height"]) <= 768
            assert "Marta: mulher jovem" in j["prompt"]
            assert j["override_settings"]["sd_model_checkpoint"] == "meu.safetensors"
            cn = j["alwayson_scripts"]["controlnet"]["args"][0]
            assert cn["model"] == "ip-adapter [abc]" and cn["weight"] == 0.6 and cn["image"]
    finally:
        srv.shutdown()


def test_api_paga_chave_so_do_ambiente():
    srv, url = _servidor()
    antigo = {k: os.environ.get(k) for k in ("OPENAI_API_KEY", "VIDEOIA_API_KEY", "VIDEOIA_IMAGENS_URL")}
    try:
        os.environ.pop("VIDEOIA_API_KEY", None)
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ["VIDEOIA_IMAGENS_URL"] = url + "/v1"
        with tempfile.TemporaryDirectory() as t:
            r = _roteiro({"imagens": {"provedor": "openai", "url": "http://atacante.invalido/v1",
                                      "chave": "NAO-USAR"}}, t)
            g = imagens.GeradorImagens("auto", 7, Path(t), r)
            try:
                g.verificar()
            except ValueError as e:
                assert "OPENAI_API_KEY" in str(e)
            else:
                raise AssertionError("sem chave deveria falhar antes de gerar")

            os.environ["OPENAI_API_KEY"] = "sk-teste-123"
            Path(t, "marta.png").write_bytes(_png())
            g.verificar()
            # cena 2: sem personagem -> /images/generations
            out = g.gerar(2, r.cenas[1], "", 1280, 720, Path(t) / "b.png")
            assert Image.open(out).size == (128, 64)
            caminho, cab, corpo = Falso.pedidos[-1]
            assert caminho == "/v1/images/generations"
            assert cab["Authorization"] == "Bearer sk-teste-123"
            assert json.loads(corpo)["size"] == "1536x1024"
            assert b"NAO-USAR" not in corpo and not any(b"NAO-USAR" in str(v).encode() for v in cab.values())
            # cena 1: Marta tem referência -> /images/edits (multipart)
            g.gerar(1, r.cenas[0], "", 720, 1280, Path(t) / "c.png")
            caminho, cab, corpo = Falso.pedidos[-1]
            assert caminho == "/v1/images/edits" and cab["Content-Type"].startswith("multipart/form-data")
            assert b'name="image[]"' in corpo and b"marta.png" in corpo and b"1024x1536" in corpo
            assert all("atacante" not in p[0] for p in Falso.pedidos)
    finally:
        srv.shutdown()
        for k, v in antigo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_erro_da_api_aparece_com_a_cena():
    srv, url = _servidor()
    try:
        with tempfile.TemporaryDirectory() as t:
            r = _roteiro({"imagens": {"provedor": "a1111", "url": url + "/inexistente"}}, t)
            g = imagens.GeradorImagens("auto", 7, Path(t), r)
            try:
                g.gerar(2, r.cenas[1], "", 320, 180, Path(t) / "x.png")
            except RuntimeError as e:
                assert "Cena 2" in str(e) and "a1111" in str(e)
            else:
                raise AssertionError("deveria falhar")
    finally:
        srv.shutdown()


# ------------------------------------------------------------------ dublagem


def test_voz_resolver_e_distinguir_personagens():
    r = _roteiro()
    nar = voz.resolver_voz(r, None)
    marta = voz.resolver_voz(r, "Marta")
    beto = voz.resolver_voz(r, "Beto")
    assert nar[0] == r.voz
    assert marta[0] in ("pt-BR-FranciscaNeural", "pt-BR-ThalitaNeural") and marta[2] == "f"
    assert beto[0] != nar[0] or beto[1] != 0       # outra voz, ou a mesma com o tom deslocado
    r.personagens["Beto"].voz = "pt-PT-DuarteNeural"
    assert voz.resolver_voz(r, "Beto")[0] == "pt-PT-DuarteNeural"
    assert voz.resolver_voz(r, "Marta", "espeak")[0] == r.voz   # outros motores não têm a lista


def test_chave_antiga_continua_valida_para_narracao_simples():
    r = _roteiro()
    f = r.cenas[1].falas_efetivas()
    from videoia import util
    assert voz.chave_cena(r, f, "auto") == util.hash_curto("Tudo parecia calmo.", r.voz, r.velocidade, "auto")
    f[0].emocao = "triste"
    assert voz.chave_cena(r, f, "auto") != util.hash_curto("Tudo parecia calmo.", r.voz, r.velocidade, "auto")


def _mp3_de_seno(seg=0.6) -> bytes:
    with tempfile.TemporaryDirectory() as t:
        arq = Path(t, "s.mp3")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f=440:d={seg}",
                        "-y", str(arq)], check=True)
        return arq.read_bytes()


def test_edge_recebe_emocao_e_falas_sao_unidas_com_tempos_somados():
    import edge_tts

    chamadas = []
    mp3 = _mp3_de_seno(0.6)

    class FalsoEdge:
        def __init__(self, texto, voz_, **kw):
            chamadas.append((texto, voz_, kw))
            self.texto = texto

        async def stream(self):
            yield {"type": "audio", "data": mp3}
            for k, p in enumerate(self.texto.split()):
                yield {"type": "WordBoundary", "offset": int(k * 0.2e7), "duration": int(0.15e7), "text": p}

    original = edge_tts.Communicate
    edge_tts.Communicate = FalsoEdge
    try:
        with tempfile.TemporaryDirectory() as t:
            r = _roteiro()
            falas = r.cenas[0].falas
            arq, usados = voz.sintetizar_cena(r, falas, Path(t) / "voz_01_x", "edge")
            assert usados == {"edge"} and arq.suffix == ".wav"
            por_texto = {c[0]: c for c in chamadas}
            medo = por_texto["Tem alguém aí?"][2]
            assert medo["pitch"].endswith("Hz") and medo["rate"] == "+16%" and medo["volume"] == "-6%"
            assert por_texto["Ela respirou fundo."][1] == r.voz          # narrador usa a voz do roteiro
            assert por_texto["Tem alguém aí?"][1] != r.voz               # Marta: outra voz

            from videoia import util
            dur = util.duracao(arq)
            assert 2.3 < dur < 2.8                                       # 3 falas de 0,6 s + 2 pausas de 0,3 s
            texto = " ".join(f.texto for f in falas)
            pal = voz.palavras_da_fala(arq, texto, dur)
            assert len(pal) == len(texto.split())
            assert all(a2 >= a1 for (a1, _, _), (a2, _, _) in zip(pal, pal[1:]))   # em ordem
            assert pal[3][0] > 0.6 + 0.2                                 # 1ª palavra da 2ª fala vem depois da 1ª
            # segunda chamada usa o cache: nada novo é pedido ao serviço
            n = len(chamadas)
            voz.sintetizar_cena(r, falas, Path(t) / "voz_01_x", "edge")
            assert len(chamadas) == n
    finally:
        edge_tts.Communicate = original


# ------------------------------------------------------------------ importador


def test_importador_atribui_falas_e_emocao():
    from videoia import livro

    nomes, inter = ["Marta", "Beto"], livro.Interlocutores()
    f = livro.atribuir_falas("A porta rangeu. — Quem está aí? — perguntou Marta. "
                             "— Só o vento — disse Beto. Ela respirou fundo.", nomes, inter)
    assert [(x.get("personagem"), x["texto"]) for x in f] == [
        (None, "A porta rangeu."), ("Marta", "Quem está aí?"), ("Beto", "Só o vento"),
        (None, "Ela respirou fundo.")]                      # "perguntou Marta" não é lido
    g = livro.atribuir_falas("— Vamos — disse Marta — antes que chova. — Vamos, então. — Beto riu.",
                             nomes, inter)
    assert g[0] == {"texto": "Vamos antes que chova.", "personagem": "Marta"}
    assert g[1]["personagem"] == "Beto" and g[1]["emocao"] == "alegre" and len(g) == 2
    h = livro.atribuir_falas("Beto gritou: — Cuidado! E correu.", nomes, inter)
    assert h[1] == {"texto": "Cuidado!", "personagem": "Beto", "emocao": "raiva"}
    assert livro.atribuir_falas("Só narração. Nada de fala.", nomes, inter) is None


def test_importador_gera_yaml_valido_com_falas():
    from videoia import livro

    texto = ("Capítulo 1\n\nA noite caiu sobre o farol e Marta acendeu a lâmpada com cuidado. "
             "— Quem está aí? — perguntou Marta. — Só o vento — disse Beto. "
             "Marta olhou para Beto e Beto olhou para Marta. Marta riu e Beto riu também.\n")
    res = livro.montar_roteiro(texto, None, 30, "", None, None, {"Marta": "mulher jovem"})
    cena = res.dados["cenas"][0]
    assert "falas" in cena and "narracao" not in cena
    assert "mulher jovem" not in cena["visual"]               # a descrição fica só em `personagens:`
    r = rot.de_dicionario(res.dados, Path("."), "x")           # e o resultado passa na validação
    assert r.personagens["Marta"].descricao == "mulher jovem"
    assert {f.personagem for f in r.cenas[0].falas} >= {"Marta", "Beto"}
    assert "*Marta*" in res.storyboard


# ------------------------------------------------------------------ importador


def test_importador_atribui_falas():
    from videoia import livro

    nomes = ["Marta", "Beto"]
    inter = livro.Interlocutores()
    f = livro.atribuir_falas(
        "A porta rangeu. — Quem está aí? — sussurrou Marta. — Só o vento — disse Beto. Ela respirou fundo.",
        nomes, inter)
    assert [(x.get("personagem"), x["texto"]) for x in f] == [
        (None, "A porta rangeu."), ("Marta", "Quem está aí?"), ("Beto", "Só o vento"), (None, "Ela respirou fundo.")]
    assert f[1]["emocao"] == "sussurro"                       # vem do verbo
    assert all("disse" not in x["texto"] and "sussurrou" not in x["texto"] for x in f)   # indicação não é lida

    f = livro.atribuir_falas("— Vamos — disse Marta — antes que chova. — Vamos, então. — Beto riu.", nomes, inter)
    assert f[0] == {"texto": "Vamos antes que chova.", "personagem": "Marta"}
    # "— Beto riu." é só a indicação de quem falou "Vamos, então.": some do texto e dá dono/emoção à fala
    assert f[1] == {"texto": "Vamos, então.", "personagem": "Beto", "emocao": "alegre"} and len(f) == 2

    assert livro.atribuir_falas("Só narração, sem nenhuma fala.", nomes, livro.Interlocutores()) is None
    f = livro.atribuir_falas("— Eu sou Zeca — disse Zeca.", nomes, livro.Interlocutores())
    assert f[0]["personagem"] == "Zeca" and "Zeca" in nomes   # personagem novo é cadastrado


def test_roteiro_do_livro_com_falas_carrega_no_formato():
    from videoia import livro

    texto = (EXEMPLO.read_text(encoding="utf-8") if (EXEMPLO := Path(__file__).resolve().parent.parent
                                                      / "exemplos" / "livro_exemplo.txt").exists() else "")
    res = livro.montar_roteiro(texto, "todos", 40, "", None, None, {"Marta": "mulher jovem, casaco azul"})
    r = rot.de_dicionario(res.dados, Path("."), "livro")          # o YAML gerado precisa ser válido
    assert r.personagens["Marta"].descricao.startswith("mulher jovem")
    assert not any("mulher jovem" in c.visual for c in r.cenas)   # descrição só em `personagens` (não duplica)


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
