"""Editor: forma de onda, envio de mídia (servidor por HTTP) e, se houver Playwright, o comportamento no navegador
(onda desenhada, rolagem automática ao arrastar, envio pelo botão)."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from videoia import servidor  # noqa: E402


from _pulo import pular  # noqa: E402


def _wav(destino: Path, segundos=4.0, sr=8000):
    """Primeira metade em silêncio, segunda metade um tom forte."""
    n = int(segundos * sr)
    y = np.zeros(n)
    y[n // 2:] = 0.8 * np.sin(2 * np.pi * 440 * np.arange(n - n // 2) / sr)
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((y * 32767).astype(np.int16).tobytes())


class Site:
    """Servidor do editor numa porta livre, com um projeto temporário."""
    def __init__(self, dados=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.arq = self.pasta / "p.yaml"
        self.arq.write_text(yaml.safe_dump(dados or {"titulo": "t", "cenas": [{"visual": "x", "duracao": 3}]}, allow_unicode=True))
        servidor.E.arquivo, servidor.E.pasta, servidor.E.jobs = self.arq, self.pasta, {}
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), servidor.Handler)
        self.porta = servidor.E.porta = self.web.server_address[1]
        threading.Thread(target=self.web.serve_forever, daemon=True).start()

    def req(self, rota, metodo="GET", corpo=None, tipo=None, cab=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.porta}{rota}", method=metodo, data=corpo,
                                   headers={**({"Content-Type": tipo} if tipo else {}), **(cab or {})})
        try:
            with urllib.request.urlopen(r, timeout=20) as f:
                return f.status, json.loads(f.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def fechar(self):
        self.web.shutdown()
        self.tmp.cleanup()


def test_onda_mostra_silencio_e_som_e_protege_o_caminho():
    s = Site()
    try:
        _wav(s.pasta / "a.wav")
        st, j = s.req("/api/onda?p=a.wav&n=100")
        assert st == 200 and abs(j["duracao"] - 4.0) < 0.05 and len(j["picos"]) == 100
        p = j["picos"]
        assert max(p[:45]) < 0.05 and min(p[55:95]) > 0.5 and max(p) == 1.0, p
        assert s.req("/api/onda?p=a.wav&n=100")[1] == j                      # cache
        assert s.req("/api/onda?p=../fora.wav")[0] == 404
        (s.pasta / "t.txt").write_text("oi")
        assert s.req("/api/onda?p=t.txt")[0] == 404
        (s.pasta / "ruim.mp3").write_bytes(b"isto nao e audio")
        st, j = s.req("/api/onda?p=ruim.mp3")
        assert st == 422 and j["erro"]
    finally:
        s.fechar()


def test_envio_de_midia_nome_seguro_tipos_limite_e_origem():
    s = Site()
    try:
        octet = "application/octet-stream"
        st, j = s.req("/api/enviar?nome=" + urllib.parse.quote("../../meu som (1).MP3"), "POST", b"ID3dados", octet)
        assert st == 200 and j["arquivo"] == "midia/meu_som_1.mp3", j
        assert (s.pasta / "midia" / "meu_som_1.mp3").read_bytes() == b"ID3dados"
        st, j = s.req("/api/enviar?nome=meu_som_1.mp3", "POST", b"outro", octet)          # não sobrescreve
        assert st == 200 and j["arquivo"] == "midia/meu_som_1-2.mp3"
        assert (s.pasta / "midia" / "meu_som_1.mp3").read_bytes() == b"ID3dados"
        assert not (s.pasta.parent / "meu_som.mp3").exists()
        for nome in ("virus.exe", "script.py", "semextensao"):
            assert s.req("/api/enviar?nome=" + nome, "POST", b"x", octet)[0] == 415, nome
        assert s.req("/api/enviar?nome=a.mp3", "POST", b"x", "application/json")[0] == 415
        assert s.req("/api/enviar?nome=a.mp3", "POST", b"", octet)[0] == 413            # vazio
        assert s.req("/api/enviar?nome=a.mp3", "POST", b"x", octet, {"Origin": "http://evil.example"})[0] == 403
        servidor.LIMITE_ENVIO, antigo = 10, servidor.LIMITE_ENVIO
        try:
            assert s.req("/api/enviar?nome=grande.mp3", "POST", b"x" * 11, octet)[0] == 413
        finally:
            servidor.LIMITE_ENVIO = antigo
        # conexão que cai no meio do envio não deixa arquivo pela metade
        c = http.client.HTTPConnection("127.0.0.1", s.porta, timeout=5)
        c.putrequest("POST", "/api/enviar?nome=cortado.mp3"); c.putheader("Content-Type", octet)
        c.putheader("Content-Length", "1000"); c.endheaders(); c.send(b"x" * 10); c.close()
        time.sleep(0.5)
        assert not list((s.pasta / "midia").glob("cortado*")), list((s.pasta / "midia").iterdir())
        # o arquivo enviado aparece na lista do editor
        assert "midia/meu_som_1.mp3" in s.req("/api/opcoes")[1]["arquivos"]
    finally:
        s.fechar()


def _navegador_disponivel():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def _projeto_longo(pasta: Path):
    _wav(pasta / "som.wav", 3.0)
    return {"titulo": "t", "musica": "nenhum", "legendas": False,
            "cenas": [{"visual": f"c{i}", "duracao": 6} for i in range(8)],
            "trilhas": [{"nome": "Som", "tipo": "audio", "clipes": [{"arquivo": "som.wav", "em": 1.0, "duracao": 3.0}]}]}


def test_navegador_onda_rolagem_automatica_e_envio_pelo_botao():
    if not _navegador_disponivel():
        pular("Playwright não instalado")
        return
    from playwright.sync_api import sync_playwright
    s = Site()
    try:
        s.arq.write_text(yaml.safe_dump(_projeto_longo(s.pasta), allow_unicode=True))
        erros = []
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1300, "height": 900})
            pg.on("pageerror", lambda e: erros.append(str(e))); pg.on("console", lambda m: m.type == "error" and erros.append(m.text))
            pg.goto(f"http://127.0.0.1:{s.porta}/"); pg.wait_for_selector(".bloco.clipe-a")
            # 1) onda: o canvas foi pintado, e a metade em silêncio fica sem pixels
            pg.wait_for_function("(() => { const c = document.querySelector('canvas.onda'); return c && c.width > 10 && c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i) => i%4===3 && v>0); })()", timeout=10000)
            col = pg.evaluate("""(() => { const c = document.querySelector('canvas.onda'), d = c.getContext('2d').getImageData(0,0,c.width,c.height).data, w = c.width;
              const preenchido = (a, z) => { let n = 0; for (let x = a; x < z; x++) for (let y = 0; y < c.height; y++) if (d[(y*w+x)*4+3] > 0) n++; return n; };
              const a = Math.floor(w*0.4), z = Math.floor(w*0.6);
              return [preenchido(0, a) / a, preenchido(z, w) / (w - z)]; })()""")
            # silêncio = só a linha-base (1-2 px por coluna, com suavização); trecho com som = barras bem mais altas
            assert col[0] <= 2.1 and col[1] > 3 * col[0], col
            # 2) rolagem automática: arrastar o clipe para a borda direita rola a linha do tempo e move o clipe junto
            pg.fill("#zoomTl", "100"); pg.dispatch_event("#zoomTl", "input")
            pg.wait_for_selector(".bloco.clipe-a")
            antes = pg.evaluate("[document.querySelector('#tlCorpo').scrollLeft, D.trilhas[0].clipes[0].em]")
            box = pg.locator(".bloco.clipe-a").bounding_box(); corpo = pg.locator("#tlCorpo").bounding_box()
            pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + 10); pg.mouse.down()
            pg.mouse.move(box["x"] + box["width"] / 2 + 30, box["y"] + 10, steps=3)
            pg.mouse.move(corpo["x"] + corpo["width"] - 10, box["y"] + 10, steps=6)
            time.sleep(1.2)                                           # mouse parado na borda: a rolagem continua
            pg.mouse.up()
            depois = pg.evaluate("[document.querySelector('#tlCorpo').scrollLeft, D.trilhas[0].clipes[0].em]")
            assert depois[0] > antes[0] + 100 and depois[1] > antes[1] + 3, (antes, depois)
            # 3) envio pelo botão
            pg.click("button[data-aba=trilhas]")
            novo = s.pasta / "novo clip.wav"; _wav(novo, 1.0)
            pg.set_input_files("#entArq", str(novo))
            pg.wait_for_selector(".midia-item:has-text('midia/novo_clip.wav')", timeout=10000)
            assert (s.pasta / "midia" / "novo_clip.wav").exists()
            b.close()
        assert erros == [], erros
    finally:
        s.fechar()


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")


def test_servidor_entrega_os_arquivos_do_editor_e_recusa_o_resto():
    site = Site()
    try:
        web = Path(servidor.__file__).parent / "web"
        for nome in sorted(p.name for p in web.iterdir() if p.suffix in (".js", ".css")):
            c = http.client.HTTPConnection("127.0.0.1", site.porta, timeout=10)
            c.request("GET", f"/web/{nome}"); r = c.getresponse(); corpo = r.read()
            assert r.status == 200 and corpo == (web / nome).read_bytes(), nome
            assert ("javascript" if nome.endswith(".js") else "css") in r.getheader("Content-Type"), nome
        html = (web / "index.html").read_text(encoding="utf-8")
        assert html.count('<script src="/web/') >= 5 and 'href="/web/editor.css"' in html     # o HTML só aponta para eles
        for ruim in ("/web/index.html", "/web/../servidor.py", "/web/%2e%2e/servidor.py", "/web/nao_existe.js", "/web/.js",
                     "/web/a/b.js", "/web/..%2fservidor.py.js", "/web/servidor.py"):
            c = http.client.HTTPConnection("127.0.0.1", site.porta, timeout=10)
            c.request("GET", ruim); r = c.getresponse(); r.read()
            assert r.status in (400, 403, 404), (ruim, r.status)
    finally:
        site.fechar()
