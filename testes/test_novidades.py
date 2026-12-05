"""Roteiro por LLM, banco de mídia, lote, pausas na fala e vozes por serviço, contra servidores SIMULADOS.

Rode com:  python testes/test_novidades.py   (ou: python -m pytest testes)
Prova o formato dos pedidos e o tratamento das respostas como cada serviço os documenta. NÃO prova que o
serviço real aceite a sua chave/modelo, nem a qualidade do roteiro ou da voz: isso só o uso real mostra.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from videoia import banco, cli, llm, roteiro as rot, util, voz  # noqa: E402

TMP = tempfile.TemporaryDirectory()
ARQ = Path(TMP.name)


from _pulo import pular  # noqa: E402


def _wav_bytes(seg=1.0, sr=22050):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((0.3 * np.sin(2 * np.pi * 330 * np.arange(int(seg * sr)) / sr) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


def _fazer_midia():
    def ff(*args):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)
    ff("-f", "lavfi", "-i", "testsrc=size=320x180:rate=12:duration=1", "-pix_fmt", "yuv420p", str(ARQ / "h.mp4"))
    ff("-f", "lavfi", "-i", "testsrc=size=180x320:rate=12:duration=1", "-pix_fmt", "yuv420p", str(ARQ / "v.mp4"))
    ff("-f", "lavfi", "-i", "testsrc=size=320x180", "-frames:v", "1", str(ARQ / "f.jpg"))


ROTEIRO_LLM = {
    "titulo": "Vida no mar",
    "estilo_visual": "ilustração suave",
    "personagens": [{"nome": "Lia", "descricao": "menina de capa amarela"}],
    "cenas": [
        {"narracao": "**O mar** é grande. [música sobe] Muito grande.", "visual": "ondas ao amanhecer",
         "busca": "ocean waves!!", "emocao": "calma"},
        {"narracao": "## Veja\nLia olha. [pausa: 1s] Ela sorri.", "visual": "Lia na praia", "busca": "girl beach",
         "emocao": "furioso-inexistente", "personagens": ["Lia", "Fantasma"]},
        "Terceira cena só com texto.",
        {"narracao": "", "visual": ""},                       # vazia: descartada
    ],
}


class Falso(BaseHTTPRequestHandler):
    chamadas: list = []
    falhar_llm: list = []          # status HTTP a devolver nas próximas chamadas do /chat/completions
    resposta_llm = None            # texto a devolver (None = automático)
    achados: dict = {}

    def log_message(self, *a):
        pass

    def _enviar(self, corpo: bytes, tipo="application/json", codigo=200):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, obj, codigo=200):
        self._enviar(json.dumps(obj).encode(), codigo=codigo)

    def _registrar(self, corpo=None):
        u = urlparse(self.path)
        Falso.chamadas.append(dict(metodo=self.command, caminho=u.path, q={k: v[0] for k, v in parse_qs(u.query).items()},
                                   cab={k.lower(): v for k, v in self.headers.items()}, corpo=corpo))
        return u

    def do_GET(self):
        u = self._registrar()
        p, h = u.path, self.headers
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        if p.startswith("/files/"):
            arq = ARQ / p.rsplit("/", 1)[1]
            tipo = "image/jpeg" if arq.suffix == ".jpg" else "application/octet-stream"
            return self._enviar(arq.read_bytes(), tipo) if arq.exists() else self._json({}, 404)
        if p in ("/videos/search", "/v1/search"):
            if h.get("Authorization") != "chave-pexels":
                return self._json({"error": "chave"}, 401)
            if Falso.achados.get("vazio"):
                return self._json({"videos": [], "photos": []})
            if p == "/videos/search":
                return self._json({"videos": [
                    {"id": 11, "duration": 1, "url": "https://pexels.test/v/11", "user": {"name": "Ana"}, "image": base + "/files/f.jpg",
                     "video_files": [{"file_type": "video/mp4", "width": 180, "height": 320, "link": base + "/files/v.mp4"}]},
                    {"id": 12, "duration": 1, "url": "https://pexels.test/v/12", "user": {"name": "Beto"}, "image": base + "/files/naoexiste.jpg",
                     "video_files": [{"file_type": "video/webm", "width": 320, "height": 180, "link": base + "/files/h.webm"},
                                     {"file_type": "video/mp4", "width": 320, "height": 180, "link": base + "/files/h.mp4"}]}]})
            return self._json({"photos": [{"id": 21, "photographer": "Cris", "url": "https://pexels.test/p/21",
                                           "width": 320, "height": 180, "src": {"large": base + "/files/f.jpg"}}]})
        if p in ("/api/videos/", "/api/"):
            if u.query and parse_qs(u.query).get("key", [""])[0] != "chave-pixabay":
                return self._json({"error": "chave"}, 403)
            if p == "/api/videos/":
                return self._json({"hits": [{"id": 31, "duration": 1, "user": "Dani", "pageURL": "https://pixabay.test/31",
                                             "videos": {"tiny": {"url": base + "/files/h.mp4", "width": 160},
                                                        "medium": {"url": base + "/files/h.mp4", "width": 320, "height": 180}}}]})
            return self._json({"hits": [{"id": 41, "user": "Edu", "pageURL": "https://pixabay.test/41",
                                         "largeImageURL": base + "/files/f.jpg", "webformatURL": base + "/files/f.jpg",
                                         "imageWidth": 320, "imageHeight": 180}]})
        if p == "/v1/models":
            if h.get("Authorization") not in ("Bearer chave-llm", "Bearer chave-tts"):
                return self._json({"error": "chave"}, 401)
            return self._json({"data": [{"id": "modelo-x"}, {"id": "modelo-y"}]})
        if p == "/v1/voices":
            if h.get("xi-api-key") != "chave-eleven":
                return self._json({"detail": "chave"}, 401)
            return self._json({"voices": []})
        if p == "/system_stats":
            return self._json({"system": {}})
        if p == "/sdapi/v1/options":
            return self._json({})
        self._json({}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        bruto = self.rfile.read(n)
        try:
            corpo = json.loads(bruto) if bruto else None
        except ValueError:
            corpo = None
        u = self._registrar(corpo)
        p = u.path
        if p == "/v1/chat/completions":
            if Falso.falhar_llm:
                cod = Falso.falhar_llm.pop(0)
                return self._json({"error": {"message": f"erro simulado {cod}"}}, cod)
            sistema = corpo["messages"][0]["content"]
            if Falso.resposta_llm is not None:
                texto = Falso.resposta_llm
            elif "texto de publicação" in sistema:
                texto = "Claro!\n```json\n" + json.dumps({"titulo": "Mar " * 40, "descricao": "Um vídeo sobre o mar.",
                                                           "hashtags": ["#mar", "Mar", "oceano azul!", "vida", "praia", "extra"]}) + "\n```"
            else:
                texto = "Aqui está:\n```json\n" + json.dumps(ROTEIRO_LLM) + "\n```\nEspero que goste!"
            return self._json({"choices": [{"message": {"content": texto}}]})
        if p == "/v1/audio/speech":
            if corpo.get("voice") == "quebrada":
                return self._json({"error": {"message": "voz inexistente"}}, 400)
            return self._enviar(_wav_bytes(0.8), "audio/mpeg")
        if p.startswith("/v1/text-to-speech/"):
            if self.headers.get("xi-api-key") != "chave-eleven":
                return self._json({"detail": {"message": "chave inválida"}}, 401)
            return self._enviar(_wav_bytes(0.8), "audio/mpeg")
        self._json({}, 404)


def _servidor():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Falso)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"


class Ambiente:
    """Servidor simulado + variáveis de ambiente apontando para ele; restaura tudo ao sair."""
    VARS = ("VIDEOIA_LLM_URL", "VIDEOIA_LLM_KEY", "OPENAI_API_KEY", "VIDEOIA_LLM_MODELO", "PEXELS_API_KEY",
            "PIXABAY_API_KEY", "VIDEOIA_PEXELS_URL", "VIDEOIA_PIXABAY_URL", "VIDEOIA_TTS_URL", "VIDEOIA_TTS_KEY",
            "ELEVENLABS_API_KEY", "VIDEOIA_ELEVENLABS_URL", "VIDEOIA_API_KEY", "VIDEOIA_COMFY_URL", "VIDEOIA_A1111_URL")

    def __enter__(self):
        self.antigo = {k: os.environ.get(k) for k in self.VARS}
        for k in self.VARS:
            os.environ.pop(k, None)
        self.srv, self.url = _servidor()
        Falso.chamadas, Falso.falhar_llm, Falso.resposta_llm, Falso.achados = [], [], None, {}
        os.environ.update(VIDEOIA_LLM_URL=self.url + "/v1", VIDEOIA_LLM_KEY="chave-llm", VIDEOIA_LLM_MODELO="modelo-x",
                          PEXELS_API_KEY="chave-pexels", VIDEOIA_PEXELS_URL=self.url,
                          PIXABAY_API_KEY="chave-pixabay", VIDEOIA_PIXABAY_URL=self.url,
                          VIDEOIA_TTS_URL=self.url + "/v1", VIDEOIA_TTS_KEY="chave-tts",
                          ELEVENLABS_API_KEY="chave-eleven", VIDEOIA_ELEVENLABS_URL=self.url)
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        for k, v in self.antigo.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def chamadas(self, caminho):
        return [c for c in Falso.chamadas if c["caminho"] == caminho]


_fazer_midia()


# ------------------------------------------------------------------ roteiro por LLM

def test_llm_roteiro_limpa_valida_e_vira_yaml_carregavel():
    with Ambiente() as amb:
        d = llm.gerar_roteiro("a vida no mar", cenas=3, banco="pexels", plataforma="tiktok")
        c = amb.chamadas("/v1/chat/completions")[0]
        assert c["cab"]["authorization"] == "Bearer chave-llm" and c["corpo"]["model"] == "modelo-x"
        assert "a vida no mar" in c["corpo"]["messages"][1]["content"] and "Número de cenas: 3" in c["corpo"]["messages"][1]["content"]
        assert d["titulo"] == "Vida no mar" and d["plataforma"] == "tiktok" and d["banco"] == {"provedor": "pexels"}
        assert len(d["cenas"]) == 3                                   # a vazia caiu, o limite foi respeitado
        c1, c2, c3 = d["cenas"]
        assert c1["narracao"] == "O mar é grande. Muito grande."      # markdown e [direção] saíram
        assert c1["busca"] == "ocean waves" and c1["emocao"] == "calma"
        assert "[pausa: 1s]" in c2["narracao"] and "##" not in c2["narracao"]    # a marca de pausa fica
        assert "emocao" not in c2 and c2["personagens"] == ["Lia"]    # emoção inventada e personagem inexistente saem
        assert c3["narracao"] == "Terceira cena só com texto." and c3["visual"]
        assert d["personagens"] == {"Lia": {"descricao": "menina de capa amarela"}}
        # sem --banco não há `busca` nem bloco banco
        sem = llm.gerar_roteiro("x", cenas=3)
        assert "banco" not in sem and all("busca" not in c for c in sem["cenas"])
        # e o resultado é um roteiro que o videoia aceita
        p = ARQ / "gerado.yaml"
        p.write_text(yaml.safe_dump(d, allow_unicode=True))
        r = rot.carregar(p)
        assert len(r.cenas) == 3 and r.cenas[0].busca == "ocean waves" and r.banco["provedor"] == "pexels"
        assert r.cenas[1].texto_falado == "Veja Lia olha. Ela sorri."       # a legenda não mostra a marca de pausa


def test_llm_erros_claros_repeticao_e_chave_so_do_ambiente():
    with Ambiente() as amb:
        Falso.falhar_llm = [503]                                      # cai uma vez e volta: repete
        assert llm.gerar_roteiro("x")["titulo"]
        assert len(amb.chamadas("/v1/chat/completions")) == 2
        Falso.chamadas.clear(); Falso.falhar_llm = [401, 401]         # chave errada: não adianta repetir
        try:
            llm.gerar_roteiro("x"); assert False
        except RuntimeError as e:
            assert "401" in str(e) and "erro simulado" in str(e)
        assert len(amb.chamadas("/v1/chat/completions")) == 1
        Falso.falhar_llm = []
        for lixo in ("não tenho JSON", json.dumps({"cenas": "x"}), json.dumps({"cenas": [{"narracao": ""}]})):
            Falso.resposta_llm = lixo
            try:
                llm.gerar_roteiro("x"); assert False, lixo
            except ValueError:
                pass
        for ruim in ("", "   "):
            try:
                llm.gerar_roteiro(ruim); assert False
            except ValueError:
                pass
        try:
            llm.gerar_roteiro("x", cenas=999); assert False
        except ValueError:
            pass
        # servidor remoto sem chave: erro explicando; servidor local (Ollama) dispensa a chave
        del os.environ["VIDEOIA_LLM_KEY"]
        os.environ["VIDEOIA_LLM_URL"] = "https://llm.exemplo.com/v1"
        try:
            llm.configuracao(); assert False
        except ValueError as e:
            assert "VIDEOIA_LLM_KEY" in str(e)
        os.environ["VIDEOIA_LLM_URL"] = "ftp://x"
        try:
            llm.configuracao(); assert False
        except ValueError:
            pass
        os.environ["VIDEOIA_LLM_URL"] = amb.url + "/v1"
        Falso.resposta_llm = None
        assert llm.gerar_roteiro("x")["titulo"]                       # 127.0.0.1 sem chave funciona
        assert "authorization" not in amb.chamadas("/v1/chat/completions")[-1]["cab"]


def test_cli_tema_e_metadados_gravam_arquivos():
    with Ambiente():
        saida = ARQ / "tema" / "mar.yaml"
        saida.parent.mkdir()
        assert cli.main(["--tema", "a vida no mar", "--cenas", "3", "--banco", "pixabay", "-o", str(saida), "--metadados",
                         "--personagem", "Lia=menina de capa verde", "--plataforma", "tiktok"]) == 0
        d = yaml.safe_load(saida.read_text())
        assert d["banco"] == {"provedor": "pixabay"} and d["personagens"]["Lia"] == {"descricao": "menina de capa verde"}
        pub = (saida.parent / "mar_publicar.txt").read_text()
        linhas = pub.strip().split("\n")
        assert len(linhas[0]) <= 90 and "Um vídeo sobre o mar." in pub          # título cortado no limite do TikTok
        tags = linhas[-1].split()
        assert tags == ["#mar", "#oceanoazul", "#vida", "#praia", "#extra"], tags   # sem duplicata (#mar/Mar), sem símbolos
        # --metadados num roteiro que já existe
        (saida.parent / "mar_publicar.txt").unlink()
        assert cli.main([str(saida), "--metadados"]) == 0 and (saida.parent / "mar_publicar.txt").exists()
        # erro de rede/serviço vira mensagem e código de saída, sem traceback
        Falso.falhar_llm = [401]
        assert cli.main(["--tema", "x", "-o", str(saida.parent / "x.yaml")]) == 1


# ------------------------------------------------------------------ banco de mídia

def test_banco_pexels_e_pixabay_baixam_guardam_cache_e_creditam():
    with Ambiente() as amb:
        pasta = ARQ / "banco1"; pasta.mkdir()
        # Pexels, vídeo, cena VERTICAL: o clipe vertical (id 11) vem antes do horizontal; o webm é ignorado
        b = banco.Banco({"provedor": "pexels"}, pasta)
        a = b.obter(1, "girl beach", 180, 320)
        assert a.suffix == ".mp4" and util.duracao(a) > 0.5
        req = amb.chamadas("/videos/search")[0]
        assert req["cab"]["authorization"] == "chave-pexels" and req["q"]["query"] == "girl beach" and req["q"]["orientation"] == "portrait"
        # outra cena com termos parecidos não repete o mesmo clipe (id 11 já usado -> pega o 12)
        a2 = b.obter(2, "girl sea", 180, 320)
        assert a2 != a and json.loads(a2.with_suffix(".json").read_text())["id"] == "12"
        # cache: a mesma cena de novo não chama o servidor
        antes = len(Falso.chamadas)
        assert b.obter(1, "girl beach", 180, 320) == a and len(Falso.chamadas) == antes
        cred = b.escrever_creditos([a, a2]).read_text()
        assert "Ana" in cred and "https://pexels.test/v/11" in cred and "Beto" in cred and "licen" in cred.lower()
        # foto do Pexels e do Pixabay
        f = banco.Banco({"provedor": "pexels", "tipo": "foto"}, pasta).obter(3, "sea", 320, 180)
        assert f.suffix == ".jpg" and amb.chamadas("/v1/search")[0]["q"]["orientation"] == "landscape"
        px = banco.Banco({"provedor": "pixabay"}, pasta).obter(4, "sea", 320, 180)
        assert px.suffix == ".mp4" and amb.chamadas("/api/videos/")[0]["q"]["key"] == "chave-pixabay"
        pf = banco.Banco({"provedor": "pixabay", "tipo": "foto"}, pasta).obter(5, "sea", 320, 180)
        assert pf.suffix == ".jpg" and amb.chamadas("/api/")[0]["q"]["image_type"] == "photo"
        # nenhum resultado: devolve None, avisa e não deixa lixo
        Falso.achados = {"vazio": True}
        sem = banco.Banco({"provedor": "pexels"}, pasta)
        assert sem.obter(9, "nada", 320, 180) is None and "nada encontrado" in sem.avisos[0]
        Falso.achados = {}
        # chave errada: erro de configuração (ValueError), não "sem resultado"
        os.environ["PEXELS_API_KEY"] = "errada"
        try:
            banco.Banco({"provedor": "pexels"}, pasta).obter(10, "x", 320, 180); assert False
        except ValueError as e:
            assert "PEXELS_API_KEY" in str(e)
        del os.environ["PEXELS_API_KEY"]
        try:
            banco.Banco({"provedor": "pexels"}, pasta).verificar(); assert False
        except ValueError as e:
            assert "PEXELS_API_KEY" in str(e)
        # o bloco `banco:` é validado
        for ruim in ({"provedor": "xpto"}, {"tipo": "gif"}, {"chave": "segredo"}, "pexels"):
            try:
                banco.validar_config(ruim); assert False, ruim
            except ValueError:
                pass


def test_video_do_banco_entra_no_pipeline_e_cena_sem_resultado_cai_na_imagem():
    with Ambiente():
        pasta = ARQ / "pipe"; pasta.mkdir()
        (pasta / "p.yaml").write_text(yaml.safe_dump({
            "titulo": "Banco", "musica": "nenhum", "legendas": False,
            "banco": {"provedor": "pexels"},
            "cenas": [{"narracao": "Uma cena com vídeo do banco.", "visual": "praia", "busca": "beach"},
                      {"narracao": "Outra com foto.", "visual": "mar", "busca": "sea"},
                      {"visual": "sem busca", "duracao": 1.5}]}, allow_unicode=True))
        r = rot.carregar(pasta / "p.yaml")
        assert r.cenas[0].busca == "beach" and r.cenas[2].busca == ""
        est = cli.estimar(r, pasta / "o.mp4", pasta / "t", "procedural", 7, True, False)
        assert est["banco_novos"] == 2 and "mídia de banco" in cli.texto_estimativa(est)
        log = []
        res = cli.construir(r, pasta / "o.mp4", "silencio", "procedural", rapido=True, trabalho=pasta / "t", log=log.append)
        assert res["saida"].exists() and res["duracao"] > 3
        assert len(list((pasta / "t").glob("banco_*.mp4"))) == 2      # o 2º trecho (id 12) para a cena de outra busca
        cred = (pasta / "t" / "banco_creditos.txt").read_text()
        assert "Pexels" in cred and any("créditos" in l for l in log)
        # um clipe curtinho (1 s) cobre a cena inteira repetindo, e o vídeo final tem a duração certa
        assert abs(util.duracao(res["saida"]) - res["duracao"]) < 0.3
        # sem resultado no banco: a cena usa a imagem de reserva e o programa avisa
        Falso.achados = {"vazio": True}
        (pasta / "t2").mkdir()
        log2 = []
        cli.construir(r, pasta / "o2.mp4", "silencio", "procedural", rapido=True, trabalho=pasta / "t2", log=log2.append)
        assert any("nada encontrado no banco" in l for l in log2) and (pasta / "o2.mp4").exists()
        # sem chave: o erro aparece ANTES de gastar tempo
        Falso.achados = {}
        del os.environ["PEXELS_API_KEY"]
        try:
            cli.construir(r, pasta / "o3.mp4", "silencio", "procedural", rapido=True, trabalho=pasta / "t3", log=lambda *_: None)
            assert False
        except ValueError as e:
            assert "PEXELS_API_KEY" in str(e)
        # imagem/vídeo seu vale mais que a busca
        (pasta / "foto.jpg").write_bytes((ARQ / "f.jpg").read_bytes())
        r.cenas[0].imagem = "foto.jpg"
        assert cli.estimar(r, pasta / "o.mp4", pasta / "t", "procedural", 7, True, False)["banco_novos"] + \
            cli.estimar(r, pasta / "o.mp4", pasta / "t", "procedural", 7, True, False)["banco_prontos"] == 1


# ------------------------------------------------------------------ lote

def _roteiro_simples(pasta: Path, nome: str, titulo: str, extra=None):
    d = {"titulo": titulo, "musica": "nenhum", "legendas": False, "cenas": [{"visual": "x", "duracao": 1.0}]}
    d.update(extra or {})
    (pasta / nome).write_text(yaml.safe_dump(d, allow_unicode=True))


def test_lote_valida_antes_gera_em_sequencia_e_nao_para_na_falha():
    with Ambiente():
        pasta = ARQ / "lote"; pasta.mkdir()
        _roteiro_simples(pasta, "a.yaml", "Mesmo Titulo")
        _roteiro_simples(pasta, "b.yaml", "Mesmo Titulo")
        _roteiro_simples(pasta, "c.yaml", "Outro")
        (pasta / "lote.json").write_text(json.dumps([
            "a.yaml", {"roteiro": "b.yaml"}, {"roteiro": "c.yaml", "imagens": "openai", "saida": "falha.mp4"}]))
        os.chdir(pasta)
        padroes = dict(voz_motor="silencio", imagens="procedural", rapido=True)
        res = cli.rodar_lote(pasta / "lote.json", padroes, log=lambda *_: None)
        assert (res["total"], res["ok"], res["falhas"]) == (3, 2, 1)
        s = [t["status"] for t in res["tarefas"]]
        assert s == ["ok", "ok", "falhou"] and "OPENAI_API_KEY" in res["tarefas"][2]["erro"]
        assert Path(res["tarefas"][0]["saida"]).name == "mesmo-titulo.mp4" and Path(res["tarefas"][0]["saida"]).exists()
        assert Path(res["tarefas"][1]["saida"]).name == "mesmo-titulo_2.mp4" and Path(res["tarefas"][1]["saida"]).exists()
        # um erro na tarefa 2 é pego ANTES de gerar a 1ª
        (pasta / "ruim.json").write_text(json.dumps(["a.yaml", "nao_existe.yaml"]))
        for f in pasta.glob("*.mp4"):
            f.unlink()
        try:
            cli.rodar_lote(pasta / "ruim.json", padroes, log=lambda *_: None); assert False
        except (ValueError, FileNotFoundError) as e:
            assert "Tarefa 2" in str(e)
        assert not list(pasta.glob("*.mp4"))
        # campos desconhecidos, lista vazia e excesso de tarefas
        for conteudo in ('[{"roteiro": "a.yaml", "chave_api": "x"}]', "[]", json.dumps(["a.yaml"] * 101), '{"x": 1}'):
            (pasta / "r.json").write_text(conteudo)
            try:
                cli.ler_lote(pasta / "r.json"); assert False, conteudo
            except ValueError:
                pass
        (pasta / "l.jsonl").write_text('"a.yaml"\n{"roteiro": "c.yaml"}\n')
        assert len(cli.ler_lote(pasta / "l.jsonl")) == 2
        # pela linha de comando: resumo em arquivo e código de saída 1 quando algo falha
        assert cli.main(["--lote", str(pasta / "lote.json"), "--voz-motor", "silencio", "--imagens", "procedural",
                         "--rapido", "--resumo", str(pasta / "resumo.json")]) == 1
        assert json.loads((pasta / "resumo.json").read_text())["ok"] == 2


# ------------------------------------------------------------------ pausas

def test_pausas_na_fala_silencio_exato_legendas_sem_marca_e_cache():
    assert util.partir_pausas("Um. [pausa: 1.5s] Dois. [pause: 2s][pausa: 1] Três.") == [
        ("texto", "Um."), ("pausa", 1.5), ("texto", "Dois."), ("pausa", 3.0), ("texto", "Três.")]
    assert util.partir_pausas("[pausa: 99s] oi") == [("pausa", util.PAUSA_MAX), ("texto", "oi")]
    assert util.sem_pausas("Um.  [pausa: 2s]  Dois.") == "Um. Dois." and not util.tem_pausas("sem marcas")
    pasta = ARQ / "pausas"; pasta.mkdir()
    r = rot.Roteiro(pasta=pasta)
    sem = [rot.Fala("Olá pessoal. Tudo bem?")]
    com = [rot.Fala("Olá pessoal. [pausa: 2s] Tudo bem?")]
    arq0, _ = voz.sintetizar_cena(r, sem, pasta / "a", "silencio")
    arq1, _ = voz.sintetizar_cena(r, com, pasta / "b", "silencio")
    assert voz.chave_cena(r, sem, "silencio") != voz.chave_cena(r, com, "silencio")
    d0, d1 = util.duracao(arq0), util.duracao(arq1)
    # o motor mudo estima cada trecho com um mínimo próprio, então só dá para afirmar que os 2 s entraram
    assert d1 - d0 > 1.9, (d0, d1)
    palavras = json.loads(arq1.with_suffix(".palavras.json").read_text())
    ws = [p[2] for p in palavras]
    assert ws == ["Olá", "pessoal.", "Tudo", "bem?"]                         # nenhuma palavra “[pausa:”
    assert palavras[2][0] - (palavras[1][0] + palavras[1][1]) >= 1.9          # o silêncio aparece entre as palavras
    # uma fala que é só pausa vira um silêncio do tamanho pedido (sem palavras para legendar)
    arq2, _ = voz.sintetizar_cena(r, [rot.Fala("[pausa: 1s]")], pasta / "c", "silencio")
    assert abs(util.duracao(arq2) - 1.0) < 0.1 and json.loads(arq2.with_suffix(".palavras.json").read_text()) == []


def test_pausa_no_video_completo():
    pasta = ARQ / "pausa_video"; pasta.mkdir()
    (pasta / "p.yaml").write_text(yaml.safe_dump({
        "titulo": "P", "musica": "nenhum", "legendas": True,
        "cenas": [{"narracao": "Primeiro. [pausa: 1.5s] Segundo.", "visual": "x"}]}, allow_unicode=True))
    r = rot.carregar(pasta / "p.yaml")
    res = cli.construir(r, pasta / "o.mp4", "silencio", "procedural", rapido=True, trabalho=pasta / "t", log=lambda *_: None)
    assert res["duracao"] > 1.5 + 0.7
    ass = (pasta / "t" / "legendas.ass").read_text()
    assert "pausa" not in ass.lower() and "Primeiro" in ass


# ------------------------------------------------------------------ vozes por serviço

def test_voz_openai_compativel_pedido_voz_velocidade_emocao_e_erros():
    with Ambiente() as amb:
        pasta = ARQ / "voz1"; pasta.mkdir()
        r = rot.Roteiro(pasta=pasta, velocidade=1.2, tts={"voz": "nova", "modelo": "gpt-4o-mini-tts"},
                        personagens={"Beto": rot.Personagem(nome="Beto"), "Ana": rot.Personagem(nome="Ana", voz="onyx")})
        arq, motores = voz.sintetizar_cena(r, [rot.Fala("Olá mundo.", None, "alegre")], pasta / "a", "openai")
        assert motores == {"openai"} and arq.suffix == ".mp3" and 0.5 < util.duracao(arq) < 1.2
        c = amb.chamadas("/v1/audio/speech")[0]
        assert c["cab"]["authorization"] == "Bearer chave-tts"
        assert c["corpo"]["voice"] == "nova" and c["corpo"]["speed"] == 1.2 and c["corpo"]["input"] == "Olá mundo."
        assert "alegre" in c["corpo"]["instructions"] and c["corpo"]["response_format"] == "mp3"
        # personagens: o que tem voz própria usa a dele; o outro ganha uma voz diferente do narrador
        assert voz.resolver_voz(r, "Ana", "openai")[0] == "onyx"
        assert voz.resolver_voz(r, "Beto", "openai")[0] not in ("nova", "")
        # com várias falas e a mesma frase de volta, o cache não chama o servidor de novo
        voz.sintetizar_cena(r, [rot.Fala("Um."), rot.Fala("Dois.", "Ana")], pasta / "b", "openai")
        n = len(amb.chamadas("/v1/audio/speech"))
        voz.sintetizar_cena(r, [rot.Fala("Olá mundo.", None, "alegre")], pasta / "a", "openai")
        assert len(amb.chamadas("/v1/audio/speech")) == n
        # voz inexistente: o erro do servidor aparece (não vira "motor indisponível")
        r.tts = {"voz": "quebrada"}
        try:
            voz.sintetizar_cena(r, [rot.Fala("Falha.")], pasta / "c", "openai"); assert False
        except RuntimeError as e:
            assert "voz inexistente" in str(e)
        # servidor remoto sem chave: pede a chave; local dispensa
        del os.environ["VIDEOIA_TTS_KEY"]
        os.environ["VIDEOIA_TTS_URL"] = "https://voz.exemplo.com/v1"
        try:
            voz.sintetizar_cena(r, [rot.Fala("Sem chave.")], pasta / "d", "openai"); assert False
        except ValueError as e:
            assert "VIDEOIA_TTS_KEY" in str(e)
        os.environ["VIDEOIA_TTS_URL"] = amb.url + "/v1"
        r.tts = {}
        voz.sintetizar_cena(r, [rot.Fala("Local sem chave.")], pasta / "e", "openai")
        assert "authorization" not in amb.chamadas("/v1/audio/speech")[-1]["cab"]
        assert amb.chamadas("/v1/audio/speech")[-1]["corpo"]["voice"] == "alloy"       # padrão quando não há voz


def test_voz_elevenlabs_pedido_voice_id_chave_e_erros():
    with Ambiente() as amb:
        pasta = ARQ / "voz2"; pasta.mkdir()
        r = rot.Roteiro(pasta=pasta, velocidade=1.5, tts={"voz": "JBFqnCBsd6RMkjVDRZzb"})
        arq, _ = voz.sintetizar_cena(r, [rot.Fala("Olá.")], pasta / "a", "elevenlabs")
        assert arq.suffix == ".mp3" and util.duracao(arq) > 0.5
        c = amb.chamadas("/v1/text-to-speech/JBFqnCBsd6RMkjVDRZzb")[0]
        assert c["cab"]["xi-api-key"] == "chave-eleven" and c["corpo"]["text"] == "Olá."
        assert c["corpo"]["voice_settings"]["speed"] == 1.2 and c["q"]["output_format"] == "mp3_44100_128"   # limite do modelo
        # sem voice_id (o padrão do edge não serve): erro explicando, sem chamar o servidor
        r2 = rot.Roteiro(pasta=pasta)
        antes = len(Falso.chamadas)
        try:
            voz.sintetizar_cena(r2, [rot.Fala("Sem voz.")], pasta / "b", "elevenlabs"); assert False
        except ValueError as e:
            assert "voice_id" in str(e)
        assert len(Falso.chamadas) == antes
        os.environ["ELEVENLABS_API_KEY"] = "errada"
        try:
            voz.sintetizar_cena(r, [rot.Fala("Chave errada.")], pasta / "c", "elevenlabs"); assert False
        except RuntimeError as e:
            assert "401" in str(e) and "chave inválida" in str(e)
        del os.environ["ELEVENLABS_API_KEY"]
        try:
            voz.sintetizar_cena(r, [rot.Fala("Sem chave.")], pasta / "d", "elevenlabs"); assert False
        except ValueError as e:
            assert "ELEVENLABS_API_KEY" in str(e)
        # serviços pagos nunca entram no modo automático
        assert "openai" not in ("edge", "espeak", "silencio") and voz.SERVICOS == ("openai", "elevenlabs")
        # `tts:` é validado
        (pasta / "t.yaml").write_text(yaml.safe_dump({"tts": {"chave": "x"}, "cenas": [{"visual": "a"}]}))
        try:
            rot.carregar(pasta / "t.yaml"); assert False
        except ValueError as e:
            assert "tts" in str(e)


def test_editor_rota_tema_usa_o_modelo_valida_e_nao_le_chave_do_corpo():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_editor import Site
    with Ambiente() as amb:
        site = Site()
        try:
            st, j = site.req("/api/tema", "POST", json.dumps({"tema": "a vida no mar", "cenas": 3, "banco": "pexels",
                                                               "plataforma": "tiktok", "extra": "tom calmo",
                                                               "chave": "ROUBADA", "url": "http://evil.test"}).encode(),
                             "application/json")
            assert st == 200 and j["ok"] and j["cenas"] == 3 and j["duracao"] > 3, j
            assert j["dados"]["banco"] == {"provedor": "pexels"} and j["dados"]["cenas"][0]["busca"] == "ocean waves"
            c = amb.chamadas("/v1/chat/completions")[-1]
            assert c["cab"]["authorization"] == "Bearer chave-llm"                    # só a chave do ambiente
            assert "tom calmo" in c["corpo"]["messages"][1]["content"]
            assert not [x for x in Falso.chamadas if "ROUBADA" in json.dumps(x["cab"])]
            # entradas ruins viram erro 422 em português, sem chamar o modelo
            antes = len(amb.chamadas("/v1/chat/completions"))
            for corpo in ({"tema": ""}, {"tema": "x", "banco": "outro"}, {"tema": "x", "plataforma": "orkut"},
                          {"tema": "x", "cenas": "muitas"}, {"tema": "x", "cenas": 999}):
                st, j = site.req("/api/tema", "POST", json.dumps(corpo).encode(), "application/json")
                assert st == 422 and j["erro"], (corpo, st, j)
            assert len(amb.chamadas("/v1/chat/completions")) == antes
            # modelo fora do ar -> 502 com a mensagem do serviço
            Falso.falhar_llm = [401, 401, 401]
            st, j = site.req("/api/tema", "POST", json.dumps({"tema": "x"}).encode(), "application/json")
            assert st == 502 and j["erro"], (st, j)
            # sem chave configurada: orientação clara
            os.environ.pop("VIDEOIA_LLM_KEY")
            os.environ["VIDEOIA_LLM_URL"] = "https://api.exemplo.test/v1"
            st, j = site.req("/api/tema", "POST", json.dumps({"tema": "x"}).encode(), "application/json")
            assert st == 422 and "VIDEOIA_LLM_KEY" in j["erro"], (st, j)
        finally:
            site.fechar()


def test_editor_opcoes_do_banco_listam_miniaturas_baixam_so_a_escolhida_e_creditam():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_editor import Site
    post = lambda site, rota, corpo: site.req(rota, "POST", json.dumps(corpo).encode(), "application/json")  # noqa: E731
    with Ambiente():
        site = Site()
        try:
            dados = {"banco": {"provedor": "pexels"}, "formato": "vertical", "cenas": [{"narracao": "x"}]}
            st, j = post(site, "/api/banco-opcoes", {"dados": dados, "busca": "sea", "chave": "ROUBADA", "url": "http://evil.test"})
            assert st == 200 and [o["n"] for o in j["opcoes"]] == [0, 1] and j["provedor"] == "pexels", (st, j)
            assert j["opcoes"][0]["autor"] == "Ana" and j["opcoes"][0]["miniatura"]          # vertical vem primeiro
            assert not [x for x in Falso.chamadas if "ROUBADA" in json.dumps(x["cab"]) or "evil" in json.dumps(x["q"])]
            assert not (site.pasta / "midia").exists()                                          # só listar não baixa nada
            tk = j["token"]
            # miniatura: passa pelo servidor, só de endereços que vieram da resposta do banco
            r = urllib.request.urlopen(f"http://127.0.0.1:{site.porta}/api/banco-miniatura?t={tk}&n=0", timeout=20)
            assert r.status == 200 and r.headers["Content-Type"] == "image/jpeg" and r.read()[:2] == b"\xff\xd8"
            assert site.req(f"/api/banco-miniatura?t={tk}&n=1")[0] == 502                       # miniatura quebrada: erro, sem derrubar
            assert site.req("/api/banco-miniatura?t=outro&n=0")[0] == 404
            assert site.req(f"/api/banco-miniatura?t={tk}&n=99")[0] == 404
            # escolher: baixa só essa, grava crédito uma vez só
            st, e = post(site, "/api/banco-escolher", {"token": tk, "n": 0})
            assert st == 200 and e["arquivo"] == "midia/banco_pexels_11.mp4" and e["tipo"] == "video", (st, e)
            assert (site.pasta / e["arquivo"]).stat().st_size > 1000
            assert sorted(p.name for p in (site.pasta / "midia").iterdir()) == ["banco_creditos.txt", "banco_pexels_11.mp4"]
            chamadas = len([c for c in Falso.chamadas if c["caminho"].startswith("/files/v.mp4")])
            assert post(site, "/api/banco-escolher", {"token": tk, "n": 0})[0] == 200
            assert len([c for c in Falso.chamadas if c["caminho"].startswith("/files/v.mp4")]) == chamadas   # já existe: não baixa de novo
            cred = (site.pasta / "midia" / "banco_creditos.txt").read_text(encoding="utf-8")
            assert cred.count("banco_pexels_11.mp4: Pexels, de Ana — https://pexels.test/v/11") == 1, cred
            # entradas ruins: 422 em português, nada gravado
            for rota, corpo in (("/api/banco-opcoes", {"dados": dados, "busca": "  "}), ("/api/banco-escolher", {"token": "x", "n": 0}),
                                ("/api/banco-escolher", {"token": tk, "n": "../../x"}), ("/api/banco-escolher", {"token": tk, "n": 99}),
                                ("/api/banco-opcoes", {"dados": {"banco": {"provedor": "outro"}}, "busca": "sea"})):
                st, j = post(site, rota, corpo)
                assert st == 422 and j["erro"], (rota, corpo, st, j)
            # foto do Pixabay vira .jpg e o provedor vem do roteiro
            st, j = post(site, "/api/banco-opcoes", {"dados": {"banco": {"provedor": "pixabay", "tipo": "foto"}}, "busca": "sea"})
            st, e = post(site, "/api/banco-escolher", {"token": j["token"], "n": 0})
            assert st == 200 and e["arquivo"] == "midia/banco_pixabay_41.jpg" and e["tipo"] == "foto", (st, e)
            # chave errada ou ausente: orientação clara
            os.environ["PEXELS_API_KEY"] = "errada"
            st, j = post(site, "/api/banco-opcoes", {"dados": dados, "busca": "sea"})
            assert st == 422 and "PEXELS_API_KEY" in j["erro"], (st, j)
            os.environ.pop("PEXELS_API_KEY")
            st, j = post(site, "/api/banco-opcoes", {"dados": dados, "busca": "sea"})
            assert st == 422 and "PEXELS_API_KEY" in j["erro"], (st, j)
        finally:
            site.fechar()


def test_editor_tela_opcoes_do_banco_escolher_preenche_o_video_da_cena():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_editor import Site, _navegador_disponivel
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    from playwright.sync_api import sync_playwright
    with Ambiente():
        site = Site({"titulo": "t", "musica": "nenhum", "legendas": False, "formato": "vertical", "banco": {"provedor": "pexels"},
                     "cenas": [{"narracao": "As ondas.", "busca": "sea"}, {"narracao": "Sem busca."}]})
        erros = []
        with sync_playwright() as pw:
            b = pw.chromium.launch(); pg = b.new_page(viewport={"width": 1300, "height": 900})
            pg.on("pageerror", lambda e: erros.append(str(e)))
            try:
                pg.goto(f"http://127.0.0.1:{site.porta}/"); pg.wait_for_selector("#btnOpcoesBanco")
                pg.click("#btnOpcoesBanco")
                pg.wait_for_selector(".opcao-banco")
                assert pg.locator(".opcao-banco").count() == 2
                pg.wait_for_function("document.querySelector('.opcao-banco img').naturalWidth > 0")      # a miniatura carregou
                pg.locator(".opcao-banco button").first.click()
                pg.wait_for_function("D.cenas[0].video === 'midia/banco_pexels_11.mp4'")
                pg.wait_for_function("!document.querySelector('#dlgBanco').open")                 # fecha logo depois de preencher
                assert pg.evaluate("tipoCena(D.cenas[0])") == "vídeo"
                pg.click("#btnSalvar"); pg.wait_for_function("!SUJO")
                salvo = yaml.safe_load(site.arq.read_text(encoding="utf-8"))
                assert salvo["cenas"][0]["video"] == "midia/banco_pexels_11.mp4" and salvo["cenas"][0]["busca"] == "sea"
                assert (site.pasta / "midia" / "banco_pexels_11.mp4").is_file()
                # cena sem termo de busca: pede para escrever, sem chamar o banco
                antes = len(Falso.chamadas)
                pg.evaluate("selecionar(1)"); pg.click("#btnOpcoesBanco")
                pg.wait_for_selector("#bancoCorpo .erro-txt")
                assert "Buscar no banco" in pg.inner_text("#bancoCorpo") and len(Falso.chamadas) == antes
                # chave errada: a mensagem do servidor aparece na própria janela
                os.environ["PEXELS_API_KEY"] = "errada"
                pg.evaluate("D.cenas[1].busca = 'sea'; abrirBanco(1)"); pg.wait_for_selector("#bancoErro")
                assert "PEXELS_API_KEY" in pg.inner_text("#bancoErro")
            finally:
                b.close(); site.fechar()
        assert erros == [], erros


def test_roteiro_recusa_valores_absurdos_e_servidor_nao_cai_com_corpo_estranho():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_editor import Site
    base = {"titulo": "t", "cenas": [{"visual": "a"}]}
    ruins = [({**base, "fps": 100000}, "fps"), ({**base, "fps": 0}, "fps"), ({**base, "fps": "muito"}, "fps"),
             ({**base, "velocidade": 9}, "velocidade"), ({**base, "cenas": [{"visual": "a", "duracao": 1e9}]}, "duracao"),
             ({**base, "cenas": [{"visual": "a"}] * 501}, "500"),
             ({**base, "pausa": 1e9}, "pausa"), ({**base, "cenas": [{"visual": "a", "pausa": "x"}]}, "pausa"),
             ({**base, "cenas": [{"visual": "a", "velocidade_video": "rapido"}]}, "velocidade_video")]
    for dados, palavra in ruins:
        try:
            rot.de_dicionario(dados, ARQ, "x")
        except ValueError as e:
            assert palavra in str(e), (dados.get("fps"), str(e))
        else:
            raise AssertionError(f"aceitou {palavra} absurdo")
    ok = rot.de_dicionario({**base, "fps": 60, "velocidade": 1.3, "cenas": [{"visual": "a", "duracao": 3600}] * 500}, ARQ, "x")
    assert ok.fps == 60 and len(ok.cenas) == 500
    site = Site()
    try:
        for corpo in (b"[]", b"3", b'"x"', b"null"):
            st, j = site.req("/api/validar", "POST", corpo, "application/json")
            assert st == 400 and "objeto" in j["erro"], (corpo, st, j)
        st, j = site.req("/api/validar", "POST", json.dumps({"dados": {**base, "fps": 100000}}).encode(), "application/json")
        assert st == 200 and "fps" in j["erro"], j
    finally:
        site.fechar()


def test_diagnostico_confere_servicos_sem_vazar_chaves_e_explica_as_falhas():
    from videoia import diagnostico as dg
    with Ambiente() as amb:
        os.environ.update(VIDEOIA_COMFY_URL=amb.url, VIDEOIA_A1111_URL=amb.url)
        res = {x.nome: x for x in dg.executar()}
        for nome in ("Modelo de texto (--tema)", "Banco Pexels", "Banco Pixabay", "Voz por serviço (openai)",
                     "Voz ElevenLabs", "ComfyUI", "Stable Diffusion (a1111)", "FFmpeg"):
            assert res[nome].estado == dg.OK, (nome, res[nome])
        txt = dg.texto(list(res.values()))
        assert not any(k in txt for k in ("chave-llm", "chave-pexels", "chave-pixabay", "chave-tts", "chave-eleven"))
        # nada é gerado nem cobrado: só consultas de leitura (GET), uma busca de 1-3 resultados por banco
        assert all(c["metodo"] == "GET" for c in Falso.chamadas), [c["caminho"] for c in Falso.chamadas if c["metodo"] != "GET"]
        # chaves erradas, modelo que não existe e serviço fora do ar: cada um com a explicação certa
        os.environ.update(VIDEOIA_LLM_KEY="errada", PEXELS_API_KEY="errada", ELEVENLABS_API_KEY="errada", VIDEOIA_COMFY_URL="http://127.0.0.1:9")
        r = {x.nome: x for x in dg.executar()}
        assert r["Modelo de texto (--tema)"].estado == dg.FALHA and "VIDEOIA_LLM_KEY" in r["Modelo de texto (--tema)"].detalhe
        assert r["Banco Pexels"].estado == dg.FALHA and "PEXELS_API_KEY" in r["Banco Pexels"].detalhe
        assert r["Voz ElevenLabs"].estado == dg.FALHA and "ELEVENLABS_API_KEY" in r["Voz ElevenLabs"].detalhe
        assert r["ComfyUI"].estado == dg.FALHA and "abra o ComfyUI" in r["ComfyUI"].detalhe
        os.environ.update(VIDEOIA_LLM_KEY="chave-llm", VIDEOIA_LLM_MODELO="modelo-inexistente")
        m = {x.nome: x for x in dg.executar()}["Modelo de texto (--tema)"]
        assert m.estado == dg.AVISO and "modelo-inexistente" in m.detalhe and "VIDEOIA_LLM_MODELO" in m.detalhe, m
        # sem nada configurado, os serviços opcionais ficam como "pulado" e não derrubam o diagnóstico
        for k in Ambiente.VARS:
            os.environ.pop(k, None)
        vazio = {x.nome: x for x in dg.executar()}
        assert vazio["Modelo de texto (--tema)"].estado == dg.PULADO and vazio["Banco Pexels"].estado == dg.PULADO
        assert vazio["Voz ElevenLabs"].estado == dg.PULADO
        # FFmpeg ausente: falha com o que fazer; o código de saída do comando é 1 só quando há falha
        antigo = os.environ["PATH"]
        os.environ["PATH"] = str(ARQ)
        try:
            assert dg._ffmpeg().estado == dg.FALHA and "instale" in dg._ffmpeg().detalhe
        finally:
            os.environ["PATH"] = antigo
    # roteiro com busca: sem a chave do banco, o diagnóstico avisa antes de gastar tempo gerando
    with Ambiente():
        os.environ.pop("PEXELS_API_KEY")
        pasta = Path(tempfile.mkdtemp()); y = pasta / "r.yaml"
        y.write_text("titulo: t\nbanco: {provedor: pexels}\ncenas:\n  - {narracao: Oi, visual: a, busca: sea}\n")
        r = {x.nome: x for x in dg.executar(y)}
        assert r["Roteiro"].estado == dg.OK and r["Banco do roteiro"].estado == dg.FALHA
        assert cli.main(["--diagnostico", str(y)]) == 1


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")


def test_editor_mostra_a_mixagem_do_ultimo_video_e_marca_como_desatualizada_ao_editar():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_editor import Site, _navegador_disponivel
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    from playwright.sync_api import sync_playwright
    site = Site({"titulo": "Mix", "formato": "vertical", "fps": 12, "musica": "calmo", "legendas": False,
                 "cenas": [{"visual": "cena a", "duracao": 2}, {"visual": "cena b", "duracao": 2}]})
    erros = []
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(); pg = b.new_page(viewport={"width": 1300, "height": 900})
            pg.on("pageerror", lambda e: erros.append(str(e)))
            pg.goto(f"http://127.0.0.1:{site.porta}/"); pg.wait_for_selector("#btnPrevia")
            assert pg.evaluate("document.querySelector('#mixCard').hidden")              # antes de gerar: nada a mostrar
            pg.evaluate("GER.voz_motor = 'silencio'; GER.imagens = 'procedural'")
            pg.click("#btnPrevia")
            pg.wait_for_function("document.querySelector('#mixCard').hidden === false", timeout=120000)
            assert "Mixagem do último vídeo" in pg.inner_text("#mixCard") and "desatualizada" not in pg.inner_text("#mixCard")
            assert pg.locator("#mixCard [data-camada='musica']").count() == 1 and "LUFS" in pg.inner_text("#mixCard")
            assert pg.locator("#mixCard [data-camada='final']").count() == 1
            # os avisos do servidor aparecem como linhas próprias
            pg.evaluate("MIX = {...MIX, avisos: ['a música está alta demais']}; atualizarMixCard()")
            assert "a música está alta demais" in pg.inner_text("#mixCard .aviso-mix")
            # editar depois deixa o cartão esmaecido e com o aviso de que está velho
            pg.evaluate("D.cenas[0].duracao = 3; mudou(false)")
            assert "desatualizada" in pg.inner_text("#mixCard") and pg.evaluate("document.querySelector('#mixCard').classList.contains('velho')")
            b.close()
    finally:
        site.fechar()
    assert erros == [], erros
