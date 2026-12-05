"""Voz offline Kokoro: escolha das vozes, emoção, motor auto, instalação do modelo e diagnóstico.

O modelo REAL não entra nos testes (são ~120 MB de um site externo): um módulo `kokoro_onnx` falso, com a mesma
interface (`Kokoro(modelo, vozes).create(texto, voice=, speed=, lang=) -> (áudio, taxa)`), registra o que o videoia pediu.
A voz de verdade foi conferida à mão, uma vez, em 02/12/2026 (gera áudio; a inteligibilidade é de ouvido).
"""
import hashlib
import sys
import tempfile
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from videoia import cli, diagnostico, roteiro as rot, voz, voz_baixar  # noqa: E402

CHAMADAS: list = []


class KokoroFalso:
    def __init__(self, modelo, vozes):
        self.modelo, self.vozes = modelo, vozes

    def create(self, texto, voice, speed=1.0, lang="en-us"):
        CHAMADAS.append(dict(texto=texto, voice=voice, speed=speed, lang=lang))
        n = int(24000 * max(0.3, 0.06 * len(texto) / speed))
        return (0.4 * np.sin(2 * np.pi * 200 * np.arange(n) / 24000)).astype(np.float32), 24000


@pytest.fixture
def falso(monkeypatch):
    CHAMADAS.clear()
    voz.kokoro_liberar()
    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=KokoroFalso))
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        monkeypatch.setenv("VIDEOIA_VOZES_DIR", str(d))
        pasta = d / "kokoro"
        pasta.mkdir()
        (pasta / voz_baixar.MODELO).write_bytes(b"modelo")
        (pasta / voz_baixar.VOZES).write_bytes(b"vozes")
        yield d
    voz.kokoro_liberar()


def test_escolha_da_voz_kokoro():
    assert voz.voz_kokoro("pf_dora") == "pf_dora" and voz.voz_kokoro("pm_santa") == "pm_santa"
    assert voz.voz_kokoro("pt-BR-AntonioNeural") == "pm_alex"
    assert voz.voz_kokoro("pt-BR-FranciscaNeural") == "pf_dora"
    assert voz.voz_kokoro("pt-BR-AntonioNeural", "f") == "pf_dora"           # o personagem pediu outro gênero
    assert voz.voz_kokoro("pt-BR-FranciscaNeural", "m") == "pm_alex"
    assert voz.voz_kokoro("pt-BR-AntonioNeural", "m", tom=-20) == "pm_santa"   # masculino mais grave: a outra voz
    assert voz.voz_kokoro("qualquer", "f") == "pf_dora" and voz.voz_kokoro("qualquer") == "pm_alex"


def test_gerar_usa_pt_br_velocidade_e_emocao(falso):
    y, sr = voz.kokoro_gerar("Olá mundo", "pt-BR-FranciscaNeural", 1.0)
    assert sr == 24000 and len(y) > 1000 and y.dtype == np.float32
    assert CHAMADAS[-1] == dict(texto="Olá mundo", voice="pf_dora", speed=1.0, lang="pt-br")
    voz.kokoro_gerar("Olá mundo", "pf_dora", 1.0, "alegre")
    assert CHAMADAS[-1]["speed"] == pytest.approx(1.08)
    voz.kokoro_gerar("Olá mundo", "pf_dora", 1.0, "triste")
    assert CHAMADAS[-1]["speed"] == pytest.approx(0.84)
    voz.kokoro_gerar("Olá mundo", "pf_dora", 5.0)
    assert CHAMADAS[-1]["speed"] == 2.0                                        # dentro dos limites do modelo
    normal, _ = voz.kokoro_gerar("Olá", "pf_dora", 1.0)
    baixo, _ = voz.kokoro_gerar("Olá", "pf_dora", 1.0, "sussurro")
    assert float(np.abs(baixo).max()) < float(np.abs(normal).max()) * 0.5      # sussurro: mais baixo
    forte, _ = voz.kokoro_gerar("Olá", "pf_dora", 1.0, "raiva")
    assert float(np.abs(forte).max()) > float(np.abs(normal).max())


def test_texto_sem_nada_para_falar_vira_erro_claro_e_o_auto_segue(falso, monkeypatch):
    class SoPontuacao(KokoroFalso):
        def create(self, texto, voice, speed=1.0, lang="en-us"):
            raise ValueError(f"Nothing to synthesize, {texto!r} produced no phonemes")

    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=SoPontuacao))
    voz.kokoro_liberar()
    with pytest.raises(RuntimeError, match="não achou o que falar"):
        voz.kokoro_gerar("...", "pf_dora", 1.0)
    with tempfile.TemporaryDirectory() as t:
        _, usado = voz.sintetizar("...", Path(t) / "a", "auto", "pt-BR-AntonioNeural", 1.0)
        assert usado != "kokoro"                                                    # outro motor assumiu
        with pytest.raises(RuntimeError, match="não achou o que falar"):
            voz.sintetizar("...", Path(t) / "b", "kokoro", "pt-BR-AntonioNeural", 1.0)   # o erro aparece, não "erro de valor"


def test_carregamento_em_paralelo_cria_um_so_modelo(falso, monkeypatch):
    import time
    n = []

    def lento(m, v):
        n.append(1)
        time.sleep(0.2)
        return KokoroFalso(m, v)

    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=lento))
    voz.kokoro_liberar()
    ts = [threading.Thread(target=voz.kokoro_gerar, args=("oi", "pf_dora", 1.0)) for _ in range(4)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert len(n) == 1


def test_o_modelo_carrega_uma_vez(falso, monkeypatch):
    n = []
    monkeypatch.setitem(sys.modules, "kokoro_onnx",
                        types.SimpleNamespace(Kokoro=lambda m, v: (n.append(1), KokoroFalso(m, v))[1]))
    voz.kokoro_liberar()
    voz.kokoro_gerar("a", "pf_dora", 1.0)
    voz.kokoro_gerar("b", "pf_dora", 1.0)
    assert len(n) == 1


def test_erros_claros_sem_pacote_e_sem_modelo(falso, monkeypatch):
    (falso / "kokoro" / voz_baixar.MODELO).unlink()
    with pytest.raises(RuntimeError, match="instalar-voz"):
        voz.kokoro_gerar("a", "pf_dora", 1.0)
    assert not voz.kokoro_disponivel()
    monkeypatch.setitem(sys.modules, "kokoro_onnx", None)
    with pytest.raises(RuntimeError, match="pip install kokoro-onnx"):
        voz.kokoro_gerar("a", "pf_dora", 1.0)


def test_sintetizar_com_motor_kokoro_grava_wav(falso):
    with tempfile.TemporaryDirectory() as t:
        arq, usado = voz.sintetizar("Olá, tudo bem?", Path(t) / "fala", "kokoro", "pt-BR-AntonioNeural", 1.0)
        assert usado == "kokoro" and arq.suffix == ".wav"
        sr, y = wavfile.read(str(arq))
        assert sr == 24000 and len(y) > 1000
        n = len(CHAMADAS)
        arq2, _ = voz.sintetizar("Olá, tudo bem?", Path(t) / "fala", "kokoro", "pt-BR-AntonioNeural", 1.0)
        assert arq2 == arq and len(CHAMADAS) == n                                   # cache


def test_auto_prefere_o_kokoro_quando_instalado_e_cai_para_o_resto_quando_nao(falso, monkeypatch):
    def edge_fora(*a, **k):
        raise RuntimeError("sem internet")

    monkeypatch.setattr(voz, "_edge", edge_fora)
    with tempfile.TemporaryDirectory() as t:
        _, usado = voz.sintetizar("Teste.", Path(t) / "a", "auto", "pt-BR-AntonioNeural", 1.0)
        assert usado == "kokoro"
        (falso / "kokoro" / voz_baixar.VOZES).unlink()                              # modelo incompleto: auto ignora
        _, usado = voz.sintetizar("Teste.", Path(t) / "b", "auto", "pt-BR-AntonioNeural", 1.0)
        assert usado in ("espeak", "silencio")


def test_cena_com_personagens_usa_vozes_diferentes_por_genero(falso):
    d = {"titulo": "g", "personagens": {"Marta": {"descricao": "x", "genero": "f"}, "Pedro": {"descricao": "y", "genero": "m"}},
         "cenas": [{"visual": "v", "falas": [{"texto": "Oi, eu sou o narrador."}, {"personagem": "Marta", "texto": "Oi, sou a Marta."},
                                             {"personagem": "Pedro", "texto": "E eu sou o Pedro."}]}]}
    r = rot.de_dicionario(d, Path("."), "g")
    with tempfile.TemporaryDirectory() as t:
        arq, usados = voz.sintetizar_cena(r, r.cenas[0].falas_efetivas(), Path(t) / "voz_01", "kokoro")
        assert usados == {"kokoro"} and arq.exists()
    vozes = [c["voice"] for c in CHAMADAS]
    assert vozes == ["pm_alex", "pf_dora", "pm_alex"], vozes                       # narrador e Pedro: masculina; Marta: feminina


# ---------------------------------------------------------------- instalação do modelo


class Servidor:
    def __init__(self, arquivos: dict, status=200):
        class H(BaseHTTPRequestHandler):
            def do_GET(s):
                nome = s.path.strip("/").split("/")[-1]
                if status != 200 or nome not in arquivos:
                    s.send_response(status if status != 200 else 404)
                    s.end_headers()
                    return
                s.send_response(200)
                s.send_header("Content-Length", str(len(arquivos[nome])))
                s.end_headers()
                s.wfile.write(arquivos[nome])

            def log_message(s, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/baixar"

    def fechar(self):
        self.srv.shutdown()


def _sha(b):
    return hashlib.sha256(b).hexdigest()


ARQS = {voz_baixar.MODELO: b"modelo-falso" * 100, voz_baixar.VOZES: b"vozes-falsas" * 50}
ESPERADO = {k: _sha(v) for k, v in ARQS.items()}


def test_instalar_baixa_confere_testa_e_grava_a_origem(falso, monkeypatch):
    s = Servidor(ARQS)
    try:
        destino = falso / "novo"
        logs = []
        voz_baixar.instalar(destino, url=s.url, esperado=ESPERADO, progresso=logs.append)
        assert voz_baixar.instalado(destino) and (destino / "ORIGEM.txt").read_text(encoding="utf-8").count("Apache 2.0") == 1
        assert any("SHA-256 confere" in l for l in logs) and any("Pronto" in l for l in logs)
        assert (destino / voz_baixar.MODELO).read_bytes() == ARQS[voz_baixar.MODELO]
        assert [p.name for p in destino.iterdir() if p.is_dir()] == []                   # sem pasta temporária sobrando
        logs.clear()
        voz_baixar.instalar(destino, url="http://127.0.0.1:9", esperado=ESPERADO, progresso=logs.append)   # já instalado: não baixa
        assert "já instalada" in logs[0]
    finally:
        s.fechar()


def test_instalar_recusa_arquivo_que_nao_confere_e_nao_deixa_nada(falso):
    s = Servidor(ARQS)
    try:
        destino = falso / "novo"
        ruim = dict(ESPERADO, **{voz_baixar.VOZES: "0" * 64})
        with pytest.raises(RuntimeError, match="não confere"):
            voz_baixar.instalar(destino, url=s.url, esperado=ruim, progresso=lambda *_: None)
        assert not voz_baixar.instalado(destino) and list(destino.iterdir()) == []
    finally:
        s.fechar()


def test_instalar_trata_servidor_com_erro_tamanho_url_e_pacote(falso, monkeypatch):
    s = Servidor({}, status=404)
    try:
        with pytest.raises(RuntimeError, match="404"):
            voz_baixar.instalar(falso / "a", url=s.url, esperado=ESPERADO, progresso=lambda *_: None)
    finally:
        s.fechar()
    s = Servidor(ARQS)
    try:
        monkeypatch.setitem(voz_baixar.TAMANHO_MAX, voz_baixar.MODELO, 100)
        with pytest.raises(RuntimeError, match="maior do que o esperado"):
            voz_baixar.instalar(falso / "b", url=s.url, esperado=ESPERADO, progresso=lambda *_: None)
    finally:
        s.fechar()
    with pytest.raises(ValueError, match="inválida"):
        voz_baixar.instalar(falso / "c", url="http://exemplo.com/x", esperado=ESPERADO, progresso=lambda *_: None)
    monkeypatch.setitem(sys.modules, "kokoro_onnx", None)
    with pytest.raises(RuntimeError, match="pip install kokoro-onnx"):
        voz_baixar.instalar(falso / "d", url="http://127.0.0.1:9", esperado=ESPERADO, progresso=lambda *_: None)


def test_modelo_que_nao_roda_nao_e_instalado(falso, monkeypatch):
    class Quebrado:
        def __init__(self, *a):
            raise OSError("arquivo de modelo inválido")

    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=Quebrado))
    voz.kokoro_liberar()
    s = Servidor(ARQS)
    try:
        with pytest.raises(RuntimeError, match="não roda"):
            voz_baixar.instalar(falso / "q", url=s.url, esperado=ESPERADO, progresso=lambda *_: None)
        assert not voz_baixar.instalado(falso / "q")
    finally:
        s.fechar()


def test_comando_instalar_voz_devolve_erro_quando_o_arquivo_nao_confere(falso, monkeypatch, capsys):
    s = Servidor(ARQS)                                            # o SHA-256 gravado no código não bate com o arquivo falso
    try:
        monkeypatch.setenv("VIDEOIA_KOKORO_URL", s.url)
        monkeypatch.setenv("VIDEOIA_VOZES_DIR", str(falso / "outra"))
        assert cli.main(["--instalar-voz"]) == 1
    finally:
        s.fechar()
    assert "não confere" in capsys.readouterr().err


def test_diagnostico_informa_o_estado_da_voz_kokoro(falso, monkeypatch):
    def linha():
        return next(r for r in diagnostico._vozes() if r.nome == "Voz kokoro (offline)")

    assert linha().estado == diagnostico.OK
    (falso / "kokoro" / voz_baixar.MODELO).unlink()
    assert linha().estado == diagnostico.PULADO
    (falso / "kokoro" / voz_baixar.MODELO).write_bytes(b"m")
    monkeypatch.setitem(sys.modules, "kokoro_onnx", None)
    assert linha().estado == diagnostico.AVISO


if __name__ == "__main__":
    print("rode com: python -m pytest testes/test_voz_kokoro.py")
