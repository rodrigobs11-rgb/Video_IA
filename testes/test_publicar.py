"""Capítulos do YouTube e miniatura (`--capitulos`, `--miniatura`)."""
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _pulo import pular  # noqa: E402
from videoia import cli, publicar, roteiro as rot  # noqa: E402


class C:
    def __init__(self, capitulo=""):
        self.capitulo = capitulo


def test_capitulos_formato_regras_e_avisos():
    cenas = [C("Abertura"), C(), C("A invasão"), C("Muito perto"), C("A queda"), C("Fim curto")]
    lista, av = publicar.capitulos(cenas, [0.0, 8.0, 30.0, 34.0, 75.5, 115.0], 120.0)
    assert [n for _, n in lista] == ["Abertura", "A invasão", "A queda"]                 # 34 s (4 s depois) e o fim curto saem
    assert any("Muito perto" in a for a in av) and any("Fim curto" in a for a in av) and len(av) == 2
    assert publicar.texto_capitulos(lista, 120.0) == "0:00 Abertura\n0:30 A invasão\n1:15 A queda\n"
    # primeiro capítulo depois de 0:00: acrescenta “Início”; vídeo de mais de 1 h usa H:MM:SS
    lista, av = publicar.capitulos([C(), C("A"), C("B")], [0.0, 20.0, 50.0], 4000.0)
    assert lista[0] == (0.0, "Início") and any("0:00" in a for a in av)
    assert publicar.texto_capitulos([(0.0, "a"), (3725.0, "b")], 4000.0) == "0:00:00 a\n1:02:05 b\n"
    # poucos capítulos: avisa; nenhum: lista vazia e aviso
    assert any("3 ou mais" in a for a in publicar.capitulos([C("a"), C("b")], [0.0, 20.0], 60.0)[1])
    assert publicar.capitulos([C(), C()], [0.0, 5.0], 10.0) == ([], ["nenhuma cena tem `capitulo:`; não há o que listar"])


def test_roteiro_le_capitulo_e_miniatura_e_recusa_erros():
    base = {"titulo": "t", "cenas": [{"narracao": "a", "visual": "x", "capitulo": "  Um   capítulo "}]}
    r = rot.de_dicionario({**base, "miniatura": {"cena": 1, "titulo": " Grande  luta "}}, Path("."), "t")
    assert r.cenas[0].capitulo == "Um capítulo" and r.miniatura == {"cena": 1, "titulo": "Grande luta"}
    assert rot.de_dicionario(base, Path("."), "t").miniatura == {}
    for ruim in ({"cena": 0}, {"cena": "a"}, {"cena": True}, {"foto": "x"}, "texto"):
        with pytest.raises(ValueError, match="miniatura"):
            rot.de_dicionario({**base, "miniatura": ruim}, Path("."), "t")


def _imagem(tmp, cor=(40, 90, 160), tam=(1600, 900)):
    from PIL import Image
    f = tmp / "fundo.png"
    Image.new("RGB", tam, cor).save(f)
    return f


def test_miniatura_tamanho_limite_texto_e_recusas():
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for tam in ((1600, 900), (500, 1000), (200, 100)):                                   # panorama, retrato e pequena
            out = publicar.miniatura(_imagem(tmp, tam=tam), "A grande batalha do vale esquecido pelo tempo", tmp / "m.jpg")
            im = Image.open(out)
            assert im.size == (1280, 720) and out.stat().st_size <= 2 * 1024 * 1024
        # o texto aparece: a faixa de baixo tem pixels amarelos (cor do texto) que o fundo azul não tem
        cores = Image.open(out).convert("RGB").crop((0, 400, 1280, 720)).getcolors(maxcolors=1_000_000)
        assert any(r > 200 and g > 170 and b < 80 for _, (r, g, b) in cores)
        with pytest.raises(ValueError, match="não encontrada"):
            publicar.miniatura(tmp / "nao.png", "x", tmp / "z.jpg")
        with pytest.raises(ValueError, match="texto"):
            publicar.miniatura(_imagem(tmp), "   ", tmp / "z.jpg")
        # texto enorme não estoura o quadro: a fonte encolhe
        publicar.miniatura(_imagem(tmp), "palavra " * 40, tmp / "g.jpg")
        assert Image.open(tmp / "g.jpg").size == (1280, 720)


def test_cli_gera_video_capitulos_e_miniatura_ao_lado():
    if not shutil.which("ffmpeg"):
        return pular("ffmpeg não instalado")
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        longa = "Esta é uma narração mais longa para a cena durar bastante tempo, com várias palavras seguidas e sem pressa nenhuma."
        cenas = [{"narracao": longa, "visual": f"cena {k}", **({"capitulo": "Abertura" if k == 1 else f"Parte {k}"} if k in (1, 3, 5, 6) else {})}
                 for k in range(1, 8)]
        arq = tmp / "e.yaml"
        arq.write_text(yaml.safe_dump({"titulo": "Episódio Teste", "legendas": False, "musica": {"humor": "nenhum"},
                                       "miniatura": {"cena": 2, "titulo": "Capa do teste"}, "cenas": cenas}, allow_unicode=True))
        out = tmp / "e.mp4"
        assert cli.main([str(arq), "--imagens", "procedural", "--voz-motor", "silencio", "--rapido", "-o", str(out),
                         "--paralelo", "1", "--capitulos", "--miniatura"]) == 0
        linhas = (tmp / "e_capitulos.txt").read_text().splitlines()
        # cada cena dura ~9 s: “Parte 6” fica a ~9 s da “Parte 5” e sai (mínimo de 10 s por capítulo)
        assert [ln.split(" ", 1)[1] for ln in linhas] == ["Abertura", "Parte 3", "Parte 5"] and linhas[0].startswith("0:00 ")
        tempos = [int(ln.split(":")[0]) * 60 + int(ln.split(" ")[0].split(":")[1]) for ln in linhas]
        assert tempos == sorted(tempos) and tempos[-1] < 120
        assert Image.open(tmp / "e_miniatura.jpg").size == (1280, 720)
        # sem os flags, nada é escrito
        (tmp / "e_capitulos.txt").unlink()
        assert cli.main([str(arq), "--imagens", "procedural", "--voz-motor", "silencio", "--rapido", "-o", str(out),
                         "--paralelo", "1"]) == 0
        assert not (tmp / "e_capitulos.txt").exists()


def test_historia_marca_um_capitulo_por_ato_e_define_a_miniatura():
    from test_historia import Modelo
    from videoia import historia
    d = historia.gerar_historia("x", 10, perguntar=Modelo(3, por_ato=12))
    marcadas = [(i, c["capitulo"]) for i, c in enumerate(d["cenas"]) if "capitulo" in c]
    assert marcadas == [(0, "Ato 1"), (12, "Ato 2"), (24, "Ato 3")]
    assert d["miniatura"] == {"cena": 1, "titulo": "A Flor que Despertou"}


def test_editor_mostra_e_salva_o_capitulo():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return pular("Playwright não instalado")
    from test_editor import Site
    s = Site({"titulo": "t", "miniatura": {"cena": 1}, "cenas": [{"narracao": "fala", "visual": "a", "capitulo": "Abertura"}]})
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page()
            pg.goto(f"http://127.0.0.1:{s.porta}/")
            pg.wait_for_selector(".bloco")
            campo = pg.locator("label.campo:has-text('Abre um capítulo') input")
            assert campo.input_value() == "Abertura"
            campo.fill("  Nova  ")
            campo.dispatch_event("input")
            out = pg.evaluate("exportar()")
            assert out["cenas"][0]["capitulo"] == "Nova" and out["miniatura"] == {"cena": 1}      # miniatura preservada
            campo.fill("")
            campo.dispatch_event("input")
            assert "capitulo" not in pg.evaluate("exportar()")["cenas"][0]
            b.close()
    finally:
        s.fechar()
