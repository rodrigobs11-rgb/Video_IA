"""Linha do tempo do editor (módulo 1): teclado, zoom, copiar/colar, mudo/solo/bloqueio por trilha, seleção múltipla e reprodução.
Precisa de Playwright (e de ffmpeg para o teste de reprodução); sem eles, os testes são pulados."""
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

from test_editor import Site, _navegador_disponivel, _wav  # noqa: E402


from _pulo import pular  # noqa: E402


def _projeto(pasta: Path):
    _wav(pasta / "som.wav", 3.0)
    return {"titulo": "t", "musica": "nenhum", "legendas": False,
            "cenas": [{"visual": "a", "duracao": 6, "textos": [{"texto": "Olá", "em": 1, "duracao": 2}], "sfx": [{"nome": "ding", "em": 0.5}]},
                      {"visual": "b", "duracao": 6}, {"visual": "c", "duracao": 6}, {"visual": "d", "duracao": 6}],
            "trilhas": [{"nome": "Som", "tipo": "audio", "clipes": [{"arquivo": "som.wav", "em": 1.0, "duracao": 3.0}]}]}


class Navegador:
    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self.s = Site(); self.s.arq.write_text(yaml.safe_dump(_projeto(self.s.pasta), allow_unicode=True))
        self.erros = []
        self.pw = sync_playwright().start(); self.b = self.pw.chromium.launch()
        self.pg = self.b.new_page(viewport={"width": 1300, "height": 900})
        self.pg.on("pageerror", lambda e: self.erros.append(str(e)))
        self.pg.on("console", lambda m: m.type == "error" and self.erros.append(m.text))
        self.pg.goto(f"http://127.0.0.1:{self.s.porta}/"); self.pg.wait_for_selector(".bloco.clipe-a")
        return self

    def __exit__(self, *a):
        self.b.close(); self.pw.stop(); self.s.fechar()
        assert self.erros == [], self.erros


def test_setas_home_end_e_troca_de_cena():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg; cur = lambda: pg.evaluate("CURSOR")  # noqa: E731
        pg.keyboard.press("ArrowRight"); pg.keyboard.press("ArrowRight")
        assert abs(cur() - 0.2) < 1e-6, cur()
        pg.keyboard.press("Shift+ArrowRight"); assert abs(cur() - 1.2) < 1e-6, cur()
        pg.keyboard.press("ArrowLeft"); assert abs(cur() - 1.1) < 1e-6, cur()
        pg.keyboard.press("Home"); assert cur() == 0
        total = pg.evaluate("calcular().total")
        pg.keyboard.press("End"); assert abs(cur() - total) < 1e-6
        pg.keyboard.press("Home"); pg.keyboard.press("PageDown")
        ini1 = pg.evaluate("calcular().cenas[1].ini")
        assert abs(cur() - ini1) < 1e-6 and pg.evaluate("SEL") == 1, (cur(), pg.evaluate("SEL"))
        pg.keyboard.press("ArrowRight"); pg.keyboard.press("PageUp")             # volta ao início da cena atual
        assert abs(cur() - ini1) < 1e-6 and pg.evaluate("SEL") == 1
        pg.keyboard.press("PageUp"); assert cur() == 0 and pg.evaluate("SEL") == 0   # e depois à anterior
        # digitar num campo não mexe no cursor
        pg.click("button[data-aba=projeto]"); pg.click("#conteudoInsp input[type=text]")
        pg.keyboard.type("..  ")
        assert cur() == 0


def test_zoom_ajustar_teclas_e_ctrl_roda():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg; pps = lambda: pg.evaluate("ppsAtual()")  # noqa: E731
        pg.keyboard.press("0")
        corpo = pg.evaluate("[document.querySelector('#tlCorpo').scrollWidth, document.querySelector('#tlCorpo').clientWidth]")
        assert corpo[0] <= corpo[1] + 1, corpo                                # tudo cabe, sem rolagem horizontal
        ajustado = pps(); assert abs(ajustado - 40) > 1
        pg.keyboard.press("="); assert abs(pps() - ajustado * 1.25) < 0.01, pps()
        pg.keyboard.press("-"); assert abs(pps() - ajustado) < 0.01
        pg.click("#btnZoomMais"); pg.click("#btnZoomMais"); assert pps() > ajustado * 1.5
        pg.click("#btnAjustar"); assert abs(pps() - ajustado) < 0.01
        # a escala vai de 2 a 300 px/s e a régua ganha passos maiores/menores
        pg.fill("#zoomTl", "300"); pg.dispatch_event("#zoomTl", "input"); assert pps() == 300
        assert "0.5" in pg.inner_text(".regua") or ":00.5" in pg.inner_text(".regua")
        pg.fill("#zoomTl", "2"); pg.dispatch_event("#zoomTl", "input"); assert pps() == 2
        # Ctrl + roda: o instante sob o mouse continua sob o mouse
        pg.fill("#zoomTl", "100"); pg.dispatch_event("#zoomTl", "input")
        pg.evaluate("document.querySelector('#tlCorpo').scrollLeft = 500")
        r = pg.locator("#tlCorpo").bounding_box(); mx = r["x"] + 600; my = r["y"] + 80
        sob = lambda: pg.evaluate("(mx) => (document.querySelector('#tlCorpo').scrollLeft + mx - document.querySelector('#tlCorpo').getBoundingClientRect().left - 76) / ppsAtual()", mx)  # noqa: E731
        antes = sob()
        pg.mouse.move(mx, my); pg.keyboard.down("Control"); pg.mouse.wheel(0, -200); pg.keyboard.up("Control")
        assert abs(pps() - 115) < 0.01, pps()
        assert abs(sob() - antes) < 0.15, (antes, sob())


def test_mudo_por_trilha_pelo_rotulo():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        assert pg.evaluate("D.trilhas[0].mudo") in (False, None, 0)
        pg.click("#tlRotulos .mudar"); pg.wait_for_selector(".bloco.clipe.mudo")
        assert pg.evaluate("D.trilhas[0].mudo") is True
        assert pg.get_attribute("#tlRotulos .mudar", "data-mudo") == "true"
        pg.keyboard.press("Control+z"); pg.wait_for_selector(".bloco.clipe:not(.mudo)")
        assert not pg.evaluate("D.trilhas[0].mudo")


def test_copiar_recortar_colar_duplicar_e_mover_com_teclado():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        # --- texto: copiar e colar na cena 3 (cursor em 13 s => 1 s depois do início dela)
        pg.click(".bloco.txt"); assert pg.evaluate("SELITEM.tipo") == "texto"
        pg.keyboard.press("Control+c")
        pg.evaluate("definirCursor(13, false)"); pg.keyboard.press("Control+v")
        c3 = pg.evaluate("D.cenas[2].textos.map(t => [t.texto, t.em])")
        assert c3 == [["Olá", 1.0]], c3
        assert len(pg.evaluate("D.cenas[0].textos")) == 1                       # o original continua
        # --- duplicar o texto colado: vai logo depois dele
        pg.keyboard.press("Control+d")
        assert len(pg.evaluate("D.cenas[2].textos")) == 2
        # --- mover com a vírgula e o ponto
        em0 = pg.evaluate("SELITEM.obj.em")
        pg.keyboard.press("."); assert abs(pg.evaluate("SELITEM.obj.em") - (em0 + 0.1)) < 1e-6
        pg.keyboard.press("Shift+."); assert abs(pg.evaluate("SELITEM.obj.em") - (em0 + 1.1)) < 1e-6
        pg.keyboard.press(","); assert abs(pg.evaluate("SELITEM.obj.em") - (em0 + 1.0)) < 1e-6
        for _ in range(80):
            pg.keyboard.press("Shift+.")                                         # nunca sai da cena
        assert pg.evaluate("SELITEM.obj.em") <= 6 - 0.3 + 1e-6
        # --- desfazer volta passo a passo
        pg.keyboard.press("Control+z"); pg.keyboard.press("Control+z")
        # --- efeito: recortar e colar em outra cena
        pg.evaluate("selecionar(0)"); pg.wait_for_selector(".bloco.efeito")
        pg.locator(".bloco.efeito").first.click(); assert pg.evaluate("SELITEM.tipo") == "sfx"
        pg.keyboard.press("Control+x"); assert pg.evaluate("D.cenas[0].sfx.length") == 0
        pg.evaluate("definirCursor(19, false)"); pg.keyboard.press("Control+v")
        assert pg.evaluate("D.cenas[3].sfx.map(e => [e.nome, e.em])") == [["ding", 1.0]]
        # --- clipe de áudio: colar no cursor, na mesma trilha
        pg.click(".bloco.clipe-a"); assert pg.evaluate("SELITEM.tipo") == "clipe"
        pg.keyboard.press("Control+c"); pg.evaluate("definirCursor(10, false)"); pg.keyboard.press("Control+v")
        ini = pg.evaluate("(() => { const tr = D.trilhas[0], k = tr.clipes[1]; return [tr.clipes.length, geomClipe(k, tr, calcular()).ini, k._id !== tr.clipes[0]._id]; })()")
        assert ini[0] == 2 and abs(ini[1] - 10) < 0.01 and ini[2], ini
        # --- sem item selecionado, Ctrl+D duplica a cena; colar sem trilha do tipo avisa
        pg.evaluate("selecionar(0)"); pg.keyboard.press("Control+d")
        assert pg.evaluate("D.cenas.length") == 5
        pg.evaluate("AREA = {itens: [{tipo: 'clipe', trilha: 'camada', ti: 0, t: 0, dados: {}}], t0: 0}"); pg.keyboard.press("Control+v")
        assert "mesmo tipo" in pg.inner_text("#status")


def test_lista_de_atalhos_e_janela_aberta_nao_mexe_na_linha_do_tempo():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        pg.keyboard.press("Shift+/") if False else pg.click("#btnAtalhos")
        pg.wait_for_selector("#dlgAtalhos[open]")
        assert "Espaço" in pg.inner_text("#atalhosCorpo") and "Ctrl+D" in pg.inner_text("#atalhosCorpo")
        pg.keyboard.press("ArrowRight")
        assert pg.evaluate("CURSOR") == 0                                        # janela aberta: o cursor fica quieto
        pg.keyboard.press("Escape"); pg.wait_for_function("!document.querySelector('#dlgAtalhos').open")
        pg.keyboard.press("?"); pg.wait_for_selector("#dlgAtalhos[open]")


def test_reproducao_com_espaco_e_cursor_que_acompanha():
    if not _navegador_disponivel() or shutil.which("ffmpeg") is None:
        pular("Playwright ou ffmpeg ausente"); return
    with Navegador() as n:
        pg = n.pg
        pg.keyboard.press("Space")                                               # sem prévia: só avisa
        assert "prévia" in pg.inner_text("#status") and pg.evaluate("$('#player').paused")
        webm = n.s.pasta / "p.webm"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=24", "-c:v", "libvpx", "-b:v", "50k", str(webm), "-y"], check=True)
        dados = webm.read_bytes()

        def servir(r):                                                           # com Range, como o servidor do editor
            rng = r.request.headers.get("range")
            if rng:
                ini, _, fim = rng.replace("bytes=", "").partition("-")
                ini = int(ini or 0); fim = int(fim) if fim else len(dados) - 1
                r.fulfill(status=206, body=dados[ini:fim + 1], headers={"Content-Type": "video/webm", "Accept-Ranges": "bytes",
                                                                       "Content-Range": f"bytes {ini}-{fim}/{len(dados)}"})
            else:
                r.fulfill(status=200, body=dados, headers={"Content-Type": "video/webm", "Accept-Ranges": "bytes"})
        pg.route("**/api/video?id=fake", servir)
        pg.evaluate("VIDEO = 'fake'; VELHO = false; MODO = 'video'; desenharPalco(); const p = $('#player'); p.src = '/api/video?id=fake'; p.load();")
        pg.wait_for_function("$('#player').readyState >= 2", timeout=15000)
        pg.evaluate("definirCursor(20, false)")
        pg.keyboard.press("Space")
        pg.wait_for_function("!$('#player').paused", timeout=5000)
        pg.wait_for_function("document.querySelector('#btnTocar').textContent === '⏸'", timeout=3000)
        time.sleep(0.6)
        assert abs(pg.evaluate("$('#player').currentTime") - 20) < 3 and pg.evaluate("CURSOR") > 20.1   # começou do cursor
        vis = pg.evaluate("(() => { const c = document.querySelector('#tlCorpo'), x = CURSOR * ppsAtual(); return x >= c.scrollLeft && x <= c.scrollLeft + c.clientWidth - 76; })()")
        assert vis                                                              # a linha do tempo rolou até o cursor
        pg.keyboard.press("Space"); pg.wait_for_function("$('#player').paused")
        pg.wait_for_function("document.querySelector('#btnTocar').textContent === '▶'", timeout=3000)
        # qualquer edição invalida a prévia e a reprodução para
        pg.evaluate("$('#player').play()"); pg.wait_for_function("!$('#player').paused")
        pg.keyboard.press("Control+d"); pg.wait_for_function("$('#player').paused")


def test_marcadores_criar_mover_nomear_navegar_apagar_e_salvar():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        pg.evaluate("definirCursor(5, false)"); pg.keyboard.press("m")
        assert pg.evaluate("D.marcadores.map(m => m.em)") == [5.0]
        pg.keyboard.press("m"); assert len(pg.evaluate("D.marcadores")) == 1                 # não duplica no mesmo ponto
        pg.evaluate("definirCursor(12, false)"); pg.keyboard.press("m")
        pg.evaluate("definirCursor(18, false)"); pg.keyboard.press("m")
        assert pg.locator(".regua .marcador").count() == 3
        # um marcador não invalida a prévia (não muda o vídeo) e entra no desfazer
        pg.evaluate("VIDEO = 'x'; VELHO = false")
        pg.evaluate("definirCursor(21, false)"); pg.keyboard.press("m")
        assert pg.evaluate("VELHO") is False
        pg.keyboard.press("Control+z"); assert len(pg.evaluate("D.marcadores")) == 3
        # navegar entre marcadores
        pg.evaluate("definirCursor(0, false)")
        pg.keyboard.press("Control+ArrowRight"); assert pg.evaluate("CURSOR") == 5
        pg.keyboard.press("Control+ArrowRight"); assert pg.evaluate("CURSOR") == 12
        pg.keyboard.press("Control+ArrowLeft"); assert pg.evaluate("CURSOR") == 5
        # nomear (duplo clique abre um prompt)
        pg.once("dialog", lambda d: d.accept("Abertura"))
        pg.locator(".regua .marcador").first.dblclick()
        assert pg.evaluate("D.marcadores[0].nome") == "Abertura"
        # arrastar para mover
        caixa = pg.locator(".regua .marcador").nth(1).bounding_box()
        pg.mouse.move(caixa["x"] + 3, caixa["y"] + 5); pg.mouse.down(); pg.mouse.move(caixa["x"] + 3 + 80, caixa["y"] + 5, steps=6); pg.mouse.up()
        movido = pg.evaluate("D.marcadores[1].em"); assert movido > 12.5, movido
        # vírgula e ponto movem o marcador selecionado
        pg.keyboard.press("."); assert abs(pg.evaluate("D.marcadores[1].em") - (movido + 0.1)) < 1e-6
        # salvar: vai para o YAML como `marcadores:` e volta ao reabrir; o validador do pipeline aceita
        pg.keyboard.press("Control+s"); pg.wait_for_function("document.querySelector('#sujo').hidden", timeout=5000)
        dados = yaml.safe_load(n.s.arq.read_text())
        assert [m["nome"] if "nome" in m else None for m in dados["marcadores"]][0] == "Abertura" and len(dados["marcadores"]) == 3, dados.get("marcadores")
        assert dados["marcadores"] == sorted(dados["marcadores"], key=lambda m: m["em"])
        from videoia.roteiro import carregar
        carregar(str(n.s.arq))
        pg.reload(); pg.wait_for_selector(".regua .marcador")
        assert pg.locator(".regua .marcador").count() == 3
        # Delete apaga o marcador selecionado; sem marcador selecionado, não mexe nas cenas
        pg.locator(".regua .marcador").first.click(); pg.keyboard.press("Delete")
        assert len(pg.evaluate("D.marcadores")) == 2 and pg.evaluate("D.cenas.length") == 4

def test_solo_e_bloqueio_de_trilha_no_editor_e_no_yaml():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        pg.evaluate("D.trilhas.push(normTrilha({tipo: 'audio', nome: 'B', clipes: [{arquivo: 'som.wav', em: 8, duracao: 2}]}, D.cenas)); mudou(true, true)")
        pg.wait_for_function("document.querySelectorAll('.bloco.clipe-a').length === 2")
        # solo na primeira: a segunda fica "apagada" (como se fosse muda), sem alterar o campo `mudo` dela
        pg.locator("#tlRotulos .mudar.solo").first.click()
        pg.wait_for_function("document.querySelectorAll('.bloco.clipe-a.mudo').length === 1")
        assert pg.evaluate("[D.trilhas[0].solo, D.trilhas[1].solo, !!D.trilhas[1].mudo]") == [True, False, False]
        assert pg.evaluate("document.querySelector('.bloco.clipe-a.mudo').closest('.faixa').dataset.ti") == "1"
        # bloqueio da segunda: sem alças, sem arrasto, sem apagar nem mover pelo teclado
        pg.locator("#tlRotulos .mudar.trava").nth(1).click()
        pg.wait_for_selector(".bloco.clipe.travado")
        assert pg.locator(".bloco.clipe.travado .alca").count() == 0
        em0 = pg.evaluate("D.trilhas[1].clipes[0].em")
        b = pg.locator(".bloco.clipe.travado").bounding_box()
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + 8); pg.mouse.down(); pg.mouse.move(b["x"] + 120, b["y"] + 8, steps=5); pg.mouse.up()
        assert pg.evaluate("D.trilhas[1].clipes[0].em") == em0 and pg.evaluate("SELITEM.obj") is not None
        pg.keyboard.press("."); pg.keyboard.press("Delete"); pg.keyboard.press("s")
        assert pg.evaluate("D.trilhas[1].clipes.length") == 1 and pg.evaluate("D.trilhas[1].clipes[0].em") == em0
        assert "bloqueada" in pg.inner_text("#status").lower()
        pg.keyboard.press("Control+d"); assert pg.evaluate("D.trilhas[1].clipes.length") == 1
        # o inspetor mostra o clipe só para leitura
        assert pg.evaluate("document.querySelector('#conteudoInsp fieldset')?.disabled") is True
        # solo, bloqueio e desfazer
        pg.keyboard.press("Control+z"); pg.keyboard.press("Control+z")
        assert pg.evaluate("[!!D.trilhas[0].solo, !!D.trilhas[1].bloqueada]") == [False, False]
        pg.keyboard.press("Control+y"); pg.keyboard.press("Control+y")
        # salvar: vai para o YAML e o parser do pipeline lê de volta
        pg.keyboard.press("Control+s"); pg.wait_for_function("document.querySelector('#sujo').hidden", timeout=5000)
        dados = yaml.safe_load(n.s.arq.read_text())
        assert dados["trilhas"][0].get("solo") is True and dados["trilhas"][1].get("bloqueada") is True, dados["trilhas"]
        assert "solo" not in dados["trilhas"][1] and "mudo" not in dados["trilhas"][1]
        from videoia.roteiro import carregar
        r = carregar(str(n.s.arq))
        assert [t.solo for t in r.trilhas] == [True, False] and [t.bloqueada for t in r.trilhas] == [False, True]
        pg.reload(); pg.wait_for_selector(".bloco.clipe.travado")
        assert pg.evaluate("[D.trilhas[0].solo, D.trilhas[1].bloqueada]") == [True, True]


def test_selecao_multipla_apagar_copiar_colar_duplicar_e_mover():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        pg.click(".bloco.txt"); pg.locator(".bloco.efeito").first.click(modifiers=["Shift"])
        assert pg.evaluate("grupo().length") == 2 and pg.locator(".bloco.sel").count() == 2
        # Ctrl+clique tira um do grupo e Shift+clique põe de volta; clique simples volta a um só
        pg.locator(".bloco.efeito").first.click(modifiers=["Control"]); assert pg.evaluate("grupo().length") == 1
        pg.locator(".bloco.efeito").first.click(modifiers=["Shift"]); assert pg.evaluate("grupo().length") == 2
        # mover o grupo todo com a vírgula e o ponto
        antes = pg.evaluate("[D.cenas[0].textos[0].em, D.cenas[0].sfx[0].em]")
        pg.keyboard.press("."); depois = pg.evaluate("[D.cenas[0].textos[0].em, D.cenas[0].sfx[0].em]")
        assert abs(depois[0] - antes[0] - 0.1) < 1e-6 and abs(depois[1] - antes[1] - 0.1) < 1e-6, (antes, depois)
        pg.keyboard.press(",")
        # copiar e colar na cena 3, mantendo a distância entre eles (texto em 1,0 s; efeito em 0,5 s)
        pg.keyboard.press("Control+c"); pg.evaluate("definirCursor(13, false)"); pg.keyboard.press("Control+v")
        c3 = pg.evaluate("[D.cenas[2].textos.map(t => t.em), D.cenas[2].sfx.map(e => e.em)]")
        assert len(c3[0]) == 1 and len(c3[1]) == 1 and abs((c3[0][0] - c3[1][0]) - 0.5) < 1e-6, c3
        assert pg.evaluate("grupo().length") == 2 and len(pg.evaluate("D.cenas[0].textos")) == 1     # original intacto
        # duplicar o grupo colado
        pg.keyboard.press("Control+d")
        assert pg.evaluate("[D.cenas[2].textos.length, D.cenas[2].sfx.length]") == [2, 2]
        # apagar o grupo (os dois novos) e desfazer
        pg.keyboard.press("Delete")
        assert pg.evaluate("[D.cenas[2].textos.length, D.cenas[2].sfx.length]") == [1, 1] and pg.evaluate("grupo().length") == 0
        pg.keyboard.press("Control+z"); assert pg.evaluate("D.cenas[2].textos.length") == 2
        # grupo misto: texto da cena 1 + clipe de áudio; recortar e ver que os dois saem
        pg.evaluate("selecionar(0)"); pg.click(".bloco.txt")
        pg.locator(".bloco.clipe-a").click(modifiers=["Shift"])
        assert pg.evaluate("grupo().map(x => x.tipo).sort()") == ["clipe", "texto"]
        pg.keyboard.press("Control+x")
        assert pg.evaluate("[D.cenas[0].textos.length, D.trilhas[0].clipes.length]") == [0, 0]
        pg.evaluate("definirCursor(7, false)"); pg.keyboard.press("Control+v")
        assert pg.evaluate("[D.cenas[1].textos.length, D.trilhas[0].clipes.length]") == [1, 1]
        # clique simples sem Shift volta a um item só
        pg.locator(".bloco.clipe-a").click(); assert pg.evaluate("grupo().length") == 1
        # grupo com clipes de trilha bloqueada: só os livres são apagados
        pg.evaluate("D.trilhas[0].bloqueada = true; mudou(true, true)")
        pg.click(".bloco.txt >> nth=0"); pg.locator(".bloco.clipe-a").click(modifiers=["Shift"])
        pg.keyboard.press("Delete")
        assert pg.evaluate("[D.cenas[1].textos.length, D.trilhas[0].clipes.length]") == [0, 1], pg.inner_text("#status")


def test_solo_no_render_so_as_trilhas_em_solo_entram_no_video():
    from videoia import cli, roteiro as rot
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        pasta = Path(d); _wav(pasta / "a.wav", 2.0)
        cl = lambda: [{"arquivo": "a.wav", "em": 0.5, "duracao": 1.0}]  # noqa: E731
        base = {"titulo": "t", "musica": "nenhum", "cenas": [{"visual": "x", "duracao": 4}]}
        def clipes(trilhas):
            (pasta / "p.yaml").write_text(yaml.safe_dump({**base, "trilhas": trilhas}, allow_unicode=True))
            r = rot.carregar(str(pasta / "p.yaml"))
            return cli.resolver_trilhas(r, [0.0], 4.0, 320, 180, 12)[0]
        A = {"nome": "A", "tipo": "audio", "clipes": cl()}; B = {"nome": "B", "tipo": "audio", "clipes": cl()}
        assert len(clipes([A, B])) == 2
        assert len(clipes([{**A, "solo": True}, B])) == 1                     # só a A
        assert len(clipes([{**A, "solo": True}, {**B, "solo": True}])) == 2   # duas em solo
        assert len(clipes([{**A, "solo": True, "mudo": True}, B])) == 0       # mudo vence o solo; B fica de fora
        assert len(clipes([{**A, "bloqueada": True}, B])) == 2                # bloqueio é só do editor


def test_editor_mantem_banco_busca_tts_e_conta_pausas_na_duracao():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        dados = {"titulo": "t", "musica": "nenhum", "legendas": False, "banco": {"provedor": "pixabay", "tipo": "foto"},
                 "tts": {"voz": "nova"},
                 "cenas": [{"narracao": "Um dois três quatro cinco seis.", "visual": "a", "busca": "ocean waves"},
                           {"narracao": "Um dois três quatro cinco seis. [pausa: 2s]", "visual": "b"},
                           {"narracao": "Um dois três quatro cinco seis.", "visual": "c"}]}
        n.s.arq.write_text(yaml.safe_dump(dados, allow_unicode=True))
        pg.reload(); pg.wait_for_selector(".bloco.cena, .cena-item, #tlCorpo")
        pg.wait_for_function("D.cenas.length === 3")
        # a pausa marcada entra na estimativa de duração (2 s a mais) e não aparece como palavra falada
        d = pg.evaluate("calcular().cenas.map(c => c.dur)")
        assert 1.9 < d[1] - d[0] < 2.1, d
        assert pg.evaluate("falado(D.cenas[1])") == "Um dois três quatro cinco seis."
        assert pg.evaluate("[tipoCena(D.cenas[0]), tipoCena(D.cenas[1])]") == ["banco", "IA"]
        # o campo de busca aparece na cena e salva; banco e tts voltam no YAML como estavam
        pg.evaluate("selecionar(0)")
        pg.wait_for_selector("input[placeholder^='ex.: ocean waves']")
        pg.fill("input[placeholder^='ex.: ocean waves']", "sunset beach")
        pg.keyboard.press("Tab")
        pg.keyboard.press("Control+s"); pg.wait_for_function("document.querySelector('#sujo').hidden", timeout=5000)
        salvo = yaml.safe_load(n.s.arq.read_text())
        assert salvo["cenas"][0]["busca"] == "sunset beach" and "busca" not in salvo["cenas"][1]
        assert salvo["banco"] == {"provedor": "pixabay", "tipo": "foto"} and salvo["tts"] == {"voz": "nova"}
        assert "[pausa: 2s]" in salvo["cenas"][1]["narracao"]
        from videoia.roteiro import carregar
        assert carregar(str(n.s.arq)).cenas[0].busca == "sunset beach"


def test_editor_roteiro_por_tema_mostra_erro_e_aplica_o_resultado():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    import json as _json
    with Navegador() as n:
        pg = n.pg
        corpos = []
        resp = {"ok": True, "cenas": 2, "duracao": 9.5, "dados": {
            "titulo": "Vida no mar", "banco": {"provedor": "pexels"}, "estilo_visual": "aquarela",
            "personagens": {"Lia": {"descricao": "menina de capa amarela"}},
            "cenas": [{"narracao": "O mar é grande. [pausa: 1s] Muito grande.", "visual": "mar", "busca": "ocean waves"},
                      {"narracao": "Lia olha as ondas.", "visual": "Lia na praia", "personagens": ["Lia"]}]}}
        estado = {"falha": True}

        def rota(route):
            corpos.append(_json.loads(route.request.post_data or "{}"))
            if estado["falha"]:
                route.fulfill(status=422, content_type="application/json",
                              body=_json.dumps({"erro": "Defina a chave do modelo de texto na variável de ambiente VIDEOIA_LLM_KEY"}))
            else:
                route.fulfill(status=200, content_type="application/json", body=_json.dumps(resp))
        pg.route("**/api/tema", rota)
        pg.click("#btnTema")
        pg.click("#temaGerar")                                   # sem tema: erro local, sem chamar o servidor
        assert "tema" in pg.inner_text("#livroRes").lower() and not corpos
        pg.fill("#temaTxt", "a vida no mar")
        pg.fill("#temaCenas", "2"); pg.select_option("#temaBanco", "pexels"); pg.fill("#temaExtra", "tom calmo")
        pg.click("#temaGerar")
        pg.wait_for_function("document.querySelector('#livroRes').innerText.includes('VIDEOIA_LLM_KEY')")
        assert corpos[0]["tema"] == "a vida no mar" and corpos[0]["cenas"] == 2 and corpos[0]["banco"] == "pexels" \
            and corpos[0]["extra"] == "tom calmo", corpos
        n.erros[:] = [e for e in n.erros if "422" not in e]       # o 422 acima foi provocado de propósito
        estado["falha"] = False
        pg.click("#temaGerar")
        pg.wait_for_selector("#livroSubst")
        assert "Vida no mar" in pg.inner_text("#livroRes") and "[busca: ocean waves]" in pg.inner_text("#livroSb")
        pg.once("dialog", lambda d: d.accept())                  # confirmar a substituição das cenas atuais
        pg.click("#livroSubst")
        pg.wait_for_function("D.cenas.length === 2")
        assert pg.evaluate("[D.titulo, D.cenas[0].busca, tipoCena(D.cenas[0]), tipoCena(D.cenas[1])]") == ["Vida no mar", "ocean waves", "banco", "IA"]
        pg.keyboard.press("Control+s"); pg.wait_for_function("document.querySelector('#sujo').hidden", timeout=5000)
        salvo = yaml.safe_load(n.s.arq.read_text())
        assert salvo["banco"] == {"provedor": "pexels"} and salvo["cenas"][0]["busca"] == "ocean waves" \
            and "[pausa: 1s]" in salvo["cenas"][0]["narracao"] and "Lia" in salvo["personagens"], salvo


def test_retangulo_seleciona_e_arrastar_um_do_grupo_move_todos():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        pg.wait_for_selector(".bloco.txt", state="visible"); pg.wait_for_selector(".bloco.efeito", state="visible")
        def box(sel):                       # a linha do tempo pode se redesenhar entre a espera e a medida: tenta de novo
            for _ in range(30):
                b = pg.locator(sel).first.bounding_box()
                if b:
                    return b
                time.sleep(0.1)
            raise AssertionError(f"{sel} não ficou visível")
        pps = pg.evaluate("ppsAtual()")
        t, e = box(".bloco.txt"), box(".bloco.efeito")
        ty, ey = t["y"] + t["height"] / 2, e["y"] + e["height"] / 2
        esq = min(t["x"], e["x"]) + 3
        # retângulo a partir de um ponto vazio da faixa de textos até o efeito: pega os dois itens
        pg.mouse.move(t["x"] + t["width"] + 40, ty); pg.mouse.down(); pg.mouse.move((esq + t["x"] + t["width"]) / 2, (ty + ey) / 2, steps=5)
        pg.mouse.move(esq, ey, steps=5)
        pg.wait_for_function("document.querySelectorAll('.bloco.previa-sel').length === 2", timeout=3000)   # prévia enquanto arrasta
        assert pg.locator(".retangulo").count() == 1
        pg.mouse.up()
        assert pg.locator(".retangulo").count() == 0
        assert sorted(pg.evaluate("grupo().map(x => x.tipo)")) == ["sfx", "texto"] and pg.locator(".bloco.sel").count() == 2
        # arrastar um deles move o grupo todo, mantendo a distância (Alt desliga o ímã)
        antes = pg.evaluate("[D.cenas[0].textos[0].em, D.cenas[0].sfx[0].em]")
        e = box(".bloco.efeito"); ex, ey = e["x"] + 6, e["y"] + e["height"] / 2
        pg.keyboard.down("Alt"); pg.mouse.move(ex, ey); pg.mouse.down(); pg.mouse.move(ex + 30, ey, steps=4); pg.mouse.move(ex + 0.5 * pps, ey, steps=4)
        assert pg.evaluate("document.querySelector('.bloco.txt').style.transform").startswith("translateX")   # o grupo todo acompanha
        pg.mouse.up(); pg.keyboard.up("Alt")
        depois = pg.evaluate("[D.cenas[0].textos[0].em, D.cenas[0].sfx[0].em]")
        d0, d1 = depois[0] - antes[0], depois[1] - antes[1]
        assert abs(d0 - d1) < 1e-6 and abs(d0 - 0.5) < 0.06, (antes, depois)
        assert pg.evaluate("grupo().length") == 2                                  # continua selecionado
        # puxar muito para a esquerda: ninguém passa do início da cena e a distância entre eles se mantém
        e = box(".bloco.efeito"); ex, ey = e["x"] + 6, e["y"] + e["height"] / 2
        pg.keyboard.down("Alt"); pg.mouse.move(ex, ey); pg.mouse.down(); pg.mouse.move(ex - 400, ey, steps=6); pg.mouse.up(); pg.keyboard.up("Alt")
        fim = pg.evaluate("[D.cenas[0].textos[0].em, D.cenas[0].sfx[0].em]")
        assert min(fim) == 0 and abs((fim[0] - fim[1]) - (antes[0] - antes[1])) < 1e-6, fim
        pg.keyboard.press("Control+z")                                              # desfazer volta o arraste (arrastos seguidos podem valer um passo só)
        assert pg.evaluate("[D.cenas[0].textos[0].em, D.cenas[0].sfx[0].em]") in (depois, antes)
        # clique simples num item do grupo (sem arrastar) volta a um só
        e = box(".bloco.efeito"); pg.mouse.click(e["x"] + 6, e["y"] + e["height"] / 2)
        assert pg.evaluate("grupo().length") == 1
        # Shift + retângulo soma ao que já está selecionado; clique no vazio limpa tudo
        pg.click(".bloco.txt")
        e = box(".bloco.efeito"); ex, ey = e["x"] + e["width"] + 30, e["y"] + e["height"] / 2
        pg.keyboard.down("Shift"); pg.mouse.move(ex, ey); pg.mouse.down(); pg.mouse.move(e["x"] + 2, ey, steps=5); pg.mouse.up(); pg.keyboard.up("Shift")
        assert sorted(pg.evaluate("grupo().map(x => x.tipo)")) == ["sfx", "texto"]
        pg.mouse.click(ex, ey)
        assert pg.evaluate("grupo().length") == 0 and pg.locator(".bloco.txt.sel, .bloco.efeito.sel").count() == 0


def test_arrastar_o_grupo_leva_textos_e_efeitos_para_outra_cena():
    if not _navegador_disponivel():
        pular("Playwright não instalado"); return
    with Navegador() as n:
        pg = n.pg
        pg.wait_for_selector(".bloco.txt", state="visible"); pg.wait_for_selector(".bloco.efeito", state="visible")
        pps = pg.evaluate("ppsAtual()")
        # grupo: o texto (cena 1, em 1 s) e o efeito (cena 1, em 0,5 s)
        pg.click(".bloco.txt"); pg.locator(".bloco.efeito").first.click(modifiers=["Shift"])
        assert pg.evaluate("grupo().length") == 2
        e = pg.locator(".bloco.efeito").first.bounding_box(); ex, ey = e["x"] + 6, e["y"] + e["height"] / 2
        # +8 s: a cena 1 tem 6 s, então os dois caem na cena 2 (6 s a 12 s), com a distância de 0,5 s entre eles
        pg.keyboard.down("Alt"); pg.mouse.move(ex, ey); pg.mouse.down(); pg.mouse.move(ex + 40, ey, steps=4)
        pg.mouse.move(ex + 8 * pps, ey, steps=8); pg.mouse.up(); pg.keyboard.up("Alt")
        r = pg.evaluate("[D.cenas.map(c => [c.textos.length, c.sfx.length]), D.cenas[1].textos[0]?.em, D.cenas[1].sfx[0]?.em]")
        assert r[0] == [[0, 0], [1, 1], [0, 0], [0, 0]], r
        assert abs(r[1] - 3.0) < 0.06 and abs(r[2] - 2.5) < 0.06, r                       # 1+8-6 e 0,5+8-6
        assert pg.evaluate("grupo().length") == 2 and pg.locator(".bloco.sel").count() == 2   # continua selecionado
        # empurrar muito para a direita: nenhum passa do fim do vídeo (24 s), e a distância se mantém
        e = pg.locator(".bloco.efeito").first.bounding_box(); ex, ey = e["x"] + 6, e["y"] + e["height"] / 2
        pg.keyboard.down("Alt"); pg.mouse.move(ex, ey); pg.mouse.down(); pg.mouse.move(ex + 60, ey, steps=4)
        pg.mouse.move(ex + 40 * pps, ey, steps=10); pg.mouse.up(); pg.keyboard.up("Alt")
        r = pg.evaluate("""(() => { const T = calcular(), out = [];
            D.cenas.forEach((c, i) => { c.textos.forEach(t => out.push(['t', i, T.cenas[i].ini + t.em])); c.sfx.forEach(s => out.push(['s', i, T.cenas[i].ini + s.em])); });
            return [out, T.total]; })()""")
        tt = [x for x in r[0] if x[0] == "t"][0][2]; ss = [x for x in r[0] if x[0] == "s"][0][2]
        assert tt <= r[1] - 0.3 + 1e-6 and ss <= r[1] - 0.1 + 1e-6 and abs((tt - ss) - 0.5) < 0.02, r
        # o teclado (, e .) continua dentro da cena de cada item
        pg.keyboard.press("Control+z")
        cena_texto = pg.evaluate("D.cenas.findIndex(c => c.textos.length)")
        pg.keyboard.press("Shift+,"); pg.keyboard.press("Shift+,"); pg.keyboard.press("Shift+,")
        assert pg.evaluate("D.cenas.findIndex(c => c.textos.length)") == cena_texto


def test_medidor_ao_vivo_mostra_o_volume_enquanto_toca_e_zera_ao_pausar():
    if not _navegador_disponivel() or shutil.which("ffmpeg") is None:
        pular("Playwright ou ffmpeg ausente"); return
    with Navegador() as n:
        pg = n.pg
        webm = n.s.pasta / "som.webm"
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=12", "-f", "lavfi", "-i", "sine=f=440:d=12",
                            "-filter:a", "volume=0.3", "-c:v", "libvpx", "-b:v", "50k", "-c:a", "libvorbis", "-shortest", str(webm), "-y"], capture_output=True)
        if r.returncode:
            pular("ffmpeg sem libvorbis"); return
        dados = webm.read_bytes()

        def servir(r):
            rng = r.request.headers.get("range")
            if rng:
                ini, _, fim = rng.replace("bytes=", "").partition("-")
                ini = int(ini or 0); fim = int(fim) if fim else len(dados) - 1
                r.fulfill(status=206, body=dados[ini:fim + 1], headers={"Content-Type": "video/webm", "Accept-Ranges": "bytes",
                                                                       "Content-Range": f"bytes {ini}-{fim}/{len(dados)}"})
            else:
                r.fulfill(status=200, body=dados, headers={"Content-Type": "video/webm", "Accept-Ranges": "bytes"})
        pg.route("**/api/video?id=fake", servir)
        pg.evaluate("VIDEO = 'fake'; VELHO = false; MODO = 'video'; MIX = {lufs: -20, avisos: []}; atualizarMixCard(); desenharPalco(); const p = $('#player'); p.src = '/api/video?id=fake'; p.load();")
        pg.wait_for_function("$('#player').readyState >= 2", timeout=15000)
        assert not pg.evaluate("document.querySelector('#mixCard').hidden") and pg.inner_text("#vuTxt") == "—"
        pg.evaluate("$('#player').play()")
        pg.wait_for_function("!$('#player').paused", timeout=5000)
        # o seno do ffmpeg tem amplitude 0,125; com volume 0,3 fica 0,0375 = -31,5 dBFS RMS
        medidas = []
        for _ in range(15):                                                          # o início da reprodução pode vir mais baixo: vale o maior valor
            time.sleep(0.2)
            txt = pg.inner_text("#vuTxt")
            if txt.endswith(" dB") and not txt.startswith("<"):
                medidas.append(int(txt.split()[0]))
        assert medidas, "o medidor nunca mostrou um nível"
        assert -34 <= max(medidas) <= -29, medidas
        assert float(pg.evaluate("$('#vuBarra').style.width.replace('%', '')")) > 40
        pg.evaluate("$('#player').pause()")
        pg.wait_for_function("$('#vuTxt').textContent === '—'", timeout=3000)
        assert pg.evaluate("$('#vuBarra').style.width") == "0%"


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
