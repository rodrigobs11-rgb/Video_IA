"""`planos:` — várias imagens na mesma cena, em cortes secos durante a fala."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _pulo import pular  # noqa: E402
from videoia import animacao, cli, roteiro as rot  # noqa: E402


def _cena(**extra):
    return {"narracao": "Uma frase para falar.", "visual": "a", **extra}


def _carregar(dados):
    return rot.de_dicionario({"titulo": "t", "cenas": [dados]}, Path("."), "t")


def test_planos_lidos_limpos_e_validados():
    r = _carregar(_cena(planos=["  b   com espaço ", {"visual": "c", "em": " girou  "}, {"visual": "d"}]))
    assert r.cenas[0].planos == ["b com espaço", "c", "d"] and r.cenas[0].planos_em == ["", "girou", ""]
    assert _carregar(_cena()).cenas[0].planos == []
    for ruim, trecho in ((["a", 3], "lista de textos"), ("b", "deve ser uma lista"), ([" "], "vazio"),
                         ([{"visual": "x", "quando": 1}], "campos desconhecidos"), ([{"em": "x"}], "lista de textos"),
                         ([f"p{i}" for i in range(8)], "no máximo 7")):
        with pytest.raises(ValueError, match=trecho):
            _carregar(_cena(planos=ruim))
    for combina in ({"video": "x.mp4"}, {"busca": "mar"}, {"movimento_ia": True}):
        with pytest.raises(ValueError, match="não combina"):
            _carregar(_cena(planos=["b"], **combina))


def test_estimar_conta_as_imagens_dos_planos(tmp_path):
    r = rot.de_dicionario({"titulo": "t", "cenas": [_cena(planos=["b", "c"]), _cena()]}, tmp_path, "t")
    e = cli.estimar(r, tmp_path / "x.mp4", tmp_path / "trab", motor_img="procedural")
    assert e["imagens_novas"] == 4 and e["cenas"] == 2


def test_planos_dividem_os_quadros_e_o_clipe_tem_a_duracao_exata():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cores = [(220, 20, 20), (20, 220, 20), (20, 20, 220)]
        fontes = []
        for k, c in enumerate(cores):
            f = tmp / f"i{k}.png"
            Image.new("RGB", (160, 90), c).save(f)
            fontes.append(f)
        for dur, fps in ((2.0, 10), (1.03, 24), (0.2, 24)):
            saida = tmp / f"c_{dur}.mp4"
            animacao.gerar_clipe(dict(tipo="planos", fontes=[str(f) for f in fontes], destino=str(saida), dur=dur,
                                      fps=fps, w=160, h=90, camera="estatico", idx=1))
            n = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                                    "stream=nb_read_frames", "-of", "csv=p=0", str(saida)], capture_output=True, text=True).stdout)
            import math
            assert n == math.ceil(dur * fps), (dur, fps, n)
        # a ordem das cores: início vermelho, meio verde, fim azul
        saida = tmp / "c_2.0.mp4"
        def cor_em(t):
            png = tmp / "q.png"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(saida), "-frames:v", "1", str(png)], check=True)
            return Image.open(png).convert("RGB").getpixel((80, 45))
        v, g, b = cor_em(0.1), cor_em(1.0), cor_em(1.9)
        assert v[0] > 150 > v[1] and g[1] > 150 > g[0] and b[2] > 150 > b[0], (v, g, b)
        assert not [p for p in tmp.iterdir() if ".mp4.p" in p.name or p.suffix == ".txt"]       # nada sobra


def test_cena_com_planos_vai_para_o_video_final_com_a_duracao_da_voz():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        y = {"titulo": "planos", "formato": "horizontal", "legendas": False, "musica": {"humor": "nenhum"},
             "cenas": [{"narracao": "Primeira cena, uma imagem só.", "visual": "praia"},
                       {"narracao": "Segunda cena com várias imagens ao mesmo tempo, para cortar durante a fala.",
                        "visual": "montanha", "planos": ["floresta densa", "rio caudaloso", "céu de tempestade"]}]}
        arq = tmp / "p.yaml"
        arq.write_text(yaml.safe_dump(y, allow_unicode=True))
        out = tmp / "p.mp4"
        assert cli.main([str(arq), "--imagens", "procedural", "--voz-motor", "silencio", "--rapido", "-o", str(out),
                         "--paralelo", "1"]) == 0
        assert out.is_file() and out.stat().st_size > 0
        imgs = sorted(p.name for p in (tmp / "p_trabalho").glob("img_02_*"))
        assert len([n for n in imgs if n.startswith(("img_02_p1", "img_02_p2", "img_02_p3"))]) == 3 and len(imgs) == 4, imgs
        # repetir não regera nada (cache)
        antes = {p.name: p.stat().st_mtime_ns for p in (tmp / "p_trabalho").iterdir()}
        assert cli.main([str(arq), "--imagens", "procedural", "--voz-motor", "silencio", "--rapido", "-o", str(out),
                         "--paralelo", "1"]) == 0
        for p in (tmp / "p_trabalho").glob("clipe_02_*"):
            assert antes[p.name] == p.stat().st_mtime_ns


def test_editor_mostra_edita_e_preserva_os_planos():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return pular("Playwright não instalado")
    from test_editor import Site
    s = Site({"titulo": "t", "cenas": [{"narracao": "fala", "visual": "a", "planos": ["b", "c"]}]})
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page()
            pg.goto(f"http://127.0.0.1:{s.porta}/")
            pg.wait_for_selector(".bloco")
            assert pg.evaluate("exportar()")["cenas"][0]["planos"] == ["b", "c"]
            caixa = pg.locator("label.campo:has-text('Planos extras') textarea")
            assert caixa.input_value() == "b\nc"
            caixa.fill("x\n\n  y  @ girou \nz @")
            caixa.dispatch_event("input")
            assert pg.evaluate("exportar()")["cenas"][0]["planos"] == ["x", {"visual": "y", "em": "girou"}, "z @"]   # linhas vazias saem
            caixa.fill("")
            caixa.dispatch_event("input")
            assert "planos" not in pg.evaluate("exportar()")["cenas"][0]
            b.close()
    finally:
        s.fechar()


PALAVRAS = [(0.0, 0.4, "Kai"), (0.4, 0.9, "desviou"), (0.9, 1.4, "do"), (1.4, 2.0, "golpe,"), (2.1, 2.6, "girou"),
            (2.6, 3.0, "o"), (3.0, 3.6, "corpo."), (3.8, 4.2, "E"), (4.2, 4.8, "acertou"), (4.8, 5.4, "tudo.")]


def test_cortes_caem_nos_limites_da_fala_e_respeitam_ancoras():
    from videoia import planos
    # 1 corte: o limite mais perto do meio da fala, com preferência por fim de frase (depois de “corpo.”, 3,8 s + 0,3 de lead)
    c, av = planos.cortes(PALAVRAS, 1, 0.3, 0.0, 6.5)
    assert c == [pytest.approx(4.1)] and av == []
    # 2 cortes: um em oração (vírgula), outro em fim de frase; sempre crescentes e dentro do clipe
    c, _ = planos.cortes(PALAVRAS, 2, 0.3, 0.0, 6.5)
    assert c == [pytest.approx(2.4), pytest.approx(4.1)]
    # a margem de transição antes da cena desloca tudo
    c2, _ = planos.cortes(PALAVRAS, 2, 0.3, 0.5, 7.0)
    assert [round(b - a, 3) for a, b in zip(c, c2)] == [0.5, 0.5]
    # âncora numa palavra (sem acento nem pontuação) e palavra que não existe
    c, av = planos.cortes(PALAVRAS, 2, 0.3, 0.0, 6.5, ["GIROU", "acertou"])
    assert c == [pytest.approx(2.4), pytest.approx(4.5)] and av == []
    c, av = planos.cortes(PALAVRAS, 1, 0.3, 0.0, 6.5, ["inexistente"])
    assert c == [pytest.approx(4.1)] and "inexistente" in av[0]
    # sem fala: partes iguais; cena curta demais: partes iguais com aviso
    assert planos.cortes([], 2, 0, 0, 9)[0] == [pytest.approx(3.0), pytest.approx(6.0)]
    c, av = planos.cortes([(0.0, 0.3, "a"), (0.3, 0.6, "b.")], 3, 0.0, 0.0, 1.0)
    assert len(c) == 3 and c == sorted(c) and c[-1] < 1.0 and av


def test_quadros_dos_planos_somam_o_total_e_seguem_os_cortes():
    from videoia.animacao import quadros_dos_planos as q
    assert q(2.0, 10, 3) == [7, 7, 6] and sum(q(1.03, 24, 4)) == 25
    assert q(2.0, 10, 3, [0.5, 1.5]) == [5, 10, 5]
    assert sum(q(2.0, 10, 3, [0.0, 0.01])) == 20 and min(q(2.0, 10, 3, [0.0, 0.01])) >= 1        # nunca zero quadros
    assert q(2.0, 10, 3, [1.9, 5.0]) == [18, 1, 1]                                                # corte fora do clipe: encosta no fim
    assert q(0.1, 10, 4) == [1]                                                                    # 1 quadro: só a 1ª imagem


def test_clipe_com_cortes_marcados_troca_de_imagem_no_instante():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        fontes = []
        for k, c in enumerate([(220, 20, 20), (20, 220, 20), (20, 20, 220)]):
            f = tmp / f"i{k}.png"
            Image.new("RGB", (160, 90), c).save(f)
            fontes.append(str(f))
        saida = tmp / "c.mp4"
        animacao.gerar_clipe(dict(tipo="planos", fontes=fontes, destino=str(saida), dur=2.0, fps=10, w=160, h=90,
                                  camera="estatico", idx=1, cortes=[0.5, 1.5]))
        def cor_em(t):
            png = tmp / "q.png"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(saida), "-frames:v", "1", str(png)], check=True)
            return Image.open(png).convert("RGB").getpixel((80, 45))
        assert cor_em(0.35)[0] > 150 and cor_em(0.65)[1] > 150 and cor_em(1.35)[1] > 150 and cor_em(1.65)[2] > 150


def test_sem_pontuacao_o_corte_cai_no_comeco_de_uma_palavra_sem_separar_artigo():
    from videoia import planos
    # uma só frase, sem vírgula: o meio da fala é 1,45 s; 0,95 (depois de “o”) e 1,7 (depois de “do”) seriam cortes ruins
    pal = [(0.0, 0.3, "Kai"), (0.3, 0.8, "girou"), (0.8, 0.95, "o"), (0.95, 1.5, "corpo"), (1.5, 1.7, "do"),
           (1.7, 2.3, "rival"), (2.3, 2.9, "inteiro")]
    c, av = planos.cortes(pal, 1, 0.0, 0.0, 3.5)
    assert c == [pytest.approx(1.5)] and av == []
    # e um ponto final por perto continua ganhando de uma palavra solta
    pal[3] = (0.95, 1.5, "corpo.")
    assert planos.cortes(pal, 1, 0.0, 0.0, 3.5)[0] == [pytest.approx(1.5)]
