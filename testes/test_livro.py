"""Testes do roteiro inteligente. Rode com:  python -m pytest testes   (ou: python testes/test_livro.py)"""
import sys
import zipfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from videoia import livro  # noqa: E402

EXEMPLO = Path(__file__).resolve().parent.parent / "exemplos" / "livro_exemplo.txt"


def _texto():
    return EXEMPLO.read_text(encoding="utf-8")


def test_capitulos_com_subtitulo():
    caps = livro.detectar_capitulos(_texto())
    assert [c.titulo for c in caps] == ["Capítulo 1 — A chegada", "Capítulo 2 — A escada", "Capítulo 3 — A tempestade"]


def test_cenas_nao_repetem_nem_perdem_texto():
    cap = livro.detectar_capitulos(_texto())[1]
    cenas = livro.separar_cenas(cap.texto, 30)
    junto = " ".join(cenas)
    assert len(cenas) >= 3
    assert len(set(cenas)) == len(cenas)                       # nenhuma cena repetida
    for palavra in ("trezentos", "lente", "avô"):
        assert junto.count(palavra) == cap.texto.count(palavra)  # nada duplicado nem perdido


def test_escolha_de_capitulo_obrigatoria_e_validada():
    for ruim in (None, "9", "abc"):
        try:
            livro.montar_roteiro(_texto(), ruim)
        except ValueError:
            continue
        raise AssertionError(f"deveria recusar {ruim!r}")
    assert livro.montar_roteiro(_texto(), "2-3").cenas > 3
    assert livro.montar_roteiro(_texto(), "todos").cenas > livro.montar_roteiro(_texto(), "1").cenas


def test_roteiro_tem_personagens_humor_e_descricao():
    r = livro.montar_roteiro(_texto(), "2", 30, descricoes={"Marta": "mulher jovem, cabelo ruivo"})
    assert "Marta" in r.personagens
    assert r.dados["personagens"]["Marta"] == "mulher jovem, cabelo ruivo"
    assert r.dados["musica"]["humor"] == "tenso"               # escuro, silêncio, medo
    assert "cabelo ruivo" in r.storyboard                      # o storyboard mostra o prompt completo
    from videoia import imagens, roteiro as rot                # o YAML guarda a descrição só em `personagens:`
    rt = rot.de_dicionario(r.dados)
    g = imagens.GeradorImagens("procedural", 7, roteiro=rt)
    assert any("cabelo ruivo" in g.pedido(i, c, "", 640, 360).prompt for i, c in enumerate(rt.cenas, 1))
    assert "### Cena 1" in r.storyboard and "Prompt da imagem" in r.storyboard


def test_titulo_do_livro_e_titulos_em_sequencia():
    r = livro.montar_roteiro(_texto(), "2-3")
    assert r.dados["titulo"] == "O Farol de Marta"
    assert r.dados["cenas"][0]["textos"][0]["em"] >= 3.0       # depois do título de abertura


def test_formatos_docx_epub_e_quebra_de_linha_rigida():
    base = _texto()
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;")
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        corpo = "".join(f'<w:p><w:r><w:t>{esc(l)}</w:t></w:r></w:p>' for b in base.split("\n\n") for l in b.split("\n"))
        with zipfile.ZipFile(d / "l.docx", "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body>{corpo}</w:body></w:document>')
        assert len(livro.detectar_capitulos(livro.ler_texto(d / "l.docx"))) == 3
        (d / "r.txt").write_text("\n".join(l if len(l) < 60 else l[:60] + "\n" + l[60:] for l in base.split("\n")), encoding="utf-8")
        assert len(livro.detectar_capitulos(livro.ler_texto(d / "r.txt"))) == 3


def _pagina(linhas, cab, rodape=None, por_pagina=12):
    """Simula a extração de um PDF: cabeçalho e número de página repetidos a cada `por_pagina` linhas."""
    out, pg = [], 0
    for i, l in enumerate(linhas):
        out.append(l)
        if (i + 1) % por_pagina == 0:
            pg += 1
            out += ["", cab.format(pg), ""] if rodape is None else ["", rodape.format(pg), ""]
    return out


def test_pdf_cabecalhos_e_numeros_de_pagina_nao_viram_narracao_nem_capitulos():
    import textwrap
    frase = "Marta andou até o farol e olhou o mar durante muito tempo, sem dizer nada a ninguém. "
    corpo = textwrap.fill(frase * 40, 70).split("\n")
    for cab in ("Dom Casmurro — {}", "Página {}", "- {} -", "DOM CASMURRO"):
        r = livro.montar_roteiro("\n".join(_pagina(corpo, cab)), capitulo="todos")
        tudo = " ".join(str(c.get("narracao", "")) for c in r.dados["cenas"])
        assert "Casmurro" not in tudo and "Página" not in tudo and "- 1 -" not in tudo and "CASMURRO" not in tudo, (cab, tudo[:200])
        assert r.cenas > 3 and not any(ch in tudo for ch in ("\x00",)), cab
    # a frase que cruza a página volta a ser uma só (nenhum parágrafo termina no meio da frase)
    txt = "\n".join(_pagina(corpo, "Dom Casmurro — {}", por_pagina=5))
    itens = livro.normalizar(txt)
    assert len(itens) <= 2, [x[1][-30:] for x in itens]
    # só o número de página, sozinho na linha: não cria capítulos
    txt = "\n".join(_pagina(textwrap.fill(frase * 80, 70).split("\n"), "{}", por_pagina=6))
    assert len(livro.detectar_capitulos(txt)) == 1
    # capítulos numerados de verdade (longe uns dos outros) continuam sendo capítulos
    cap = "\n\n".join(frase * 6 for _ in range(30))
    assert len(livro.detectar_capitulos(f"1\n\n{cap}\n\n2\n\n{cap}\n\n3\n\n{cap}")) == 3


def test_frase_de_efeito_repetida_nao_e_apagada():
    txt = "\n\n".join(["A casa estava vazia e ninguém voltou para buscar nada naquela tarde.", "Silêncio"] * 6)
    assert sum("Silêncio" in x for _, x in livro.normalizar(txt)) == 6


def test_dialogo_entre_aspas_atribui_personagem_e_emocao():
    nomes = ["Marta", "Tomás"]
    def falas(txt):
        return livro.atribuir_falas(txt, list(nomes), livro.Interlocutores())
    f = falas('Marta olhou Tomás. "Você viu o farol? Eu vi ontem.", perguntou Marta. “Vi sim”, respondeu Tomás, “e tive medo.” Ela saiu.')
    assert f == [{"texto": "Marta olhou Tomás."},
                 {"texto": "Você viu o farol? Eu vi ontem.", "personagem": "Marta"},
                 {"texto": "Vi sim, e tive medo.", "personagem": "Tomás"},      # fala partida pelo "respondeu Tomás" volta inteira
                 {"texto": "Ela saiu."}], f
    f = falas('Tomás gritou: "Saia daqui!" Marta correu.')                       # atribuição ANTES da fala
    assert f[0] == {"texto": "Saia daqui!", "personagem": "Tomás", "emocao": "raiva"} and f[1] == {"texto": "Marta correu."}
    f = falas("«Venha logo», sussurrou Marta. Tomás riu.")                       # aspas francesas
    assert f[0] == {"texto": "Venha logo", "personagem": "Marta", "emocao": "sussurro"}
    # aspas em palavra solta no meio da frase NÃO é fala
    assert falas('Ela disse que a palavra "saudade" não existe em inglês e ficou calada.') is None
    # aspas desbalanceadas (cena cortada no meio): fica como narração, sem inventar fala
    assert falas('Marta disse: "Venha logo e traga a lanterna.') is None
    # sem travessão nem aspas, nada muda
    assert falas("Marta caminhou até o farol.") is None


def test_quem_nao_tem_indicacao_alterna_entre_os_dois_ultimos():
    inter = livro.Interlocutores()
    nomes = ["Marta", "Tomás"]
    a = livro.atribuir_falas('"Você viu?", perguntou Marta. "Vi."', nomes, inter)
    assert [x.get("personagem") for x in a] == ["Marta", None]                # só um interlocutor conhecido: sem palpite
    b = livro.atribuir_falas('"Tive medo", disse Tomás. "Eu também."', nomes, inter)
    assert [x.get("personagem") for x in b] == ["Tomás", "Marta"]             # agora há dois: alterna


def test_fala_entre_aspas_nao_e_cortada_ao_separar_cenas():
    fala = "Eu sei que você tem medo. Todos nós temos. Mas o farol precisa ser aceso hoje, ou ninguém volta para casa."
    texto = ("Marta chegou à porta do farol e ficou parada por um tempo. " * 3) + f'"{fala}", disse Tomás. ' + "A noite caiu. " * 4
    for cena in livro.separar_cenas(texto, palavras=20, limpar=False):
        assert cena.count('"') % 2 == 0, cena                                 # nenhuma cena termina com aspas abertas
    r = livro.montar_roteiro("Capítulo 1\n\n" + texto, capitulo="todos", palavras=20)
    ditas = [f for c in r.dados["cenas"] for f in c.get("falas", [])]
    assert any(f.get("personagem") == "Tomás" and f["texto"].startswith("Eu sei que você tem medo") for f in ditas), ditas


def test_disse_ele_ou_ela_usa_o_genero_do_personagem():
    assert livro.genero_do_personagem("Marta") == "f" and livro.genero_do_personagem("Tomás") is None
    assert livro.genero_do_personagem("Beto", "homem idoso") == "m"
    assert livro.genero_do_personagem("Alex", "mulher jovem, casaco azul") == "f"     # a descrição vale mais que o nome
    assert livro.genero_do_personagem("Alex") is None
    nomes = ["Marta", "Tomás"]
    desc = {"Marta": "mulher jovem", "Tomás": "homem idoso"}
    texto = "— Você viu? — perguntou Marta.\n\n— Vi sim — disse ele.\n\n— Então vamos — respondeu ela."
    a = livro.atribuir_falas(texto, list(nomes), livro.Interlocutores(desc))
    assert [x.get("personagem") for x in a] == ["Marta", "Tomás", "Marta"], a
    assert all("disse" not in x["texto"] and "respondeu" not in x["texto"] for x in a)   # a indicação não é lida
    # entre aspas, com o pronome antes do verbo
    inter = livro.Interlocutores(desc)
    b = livro.atribuir_falas('"Tive medo", disse Tomás. "Eu também", ela respondeu.', list(nomes), inter)
    assert [x.get("personagem") for x in b] == ["Tomás", "Marta"], b
    # "disse a ela": ela é quem ouve, não quem fala
    c = livro.atribuir_falas("— Venha — disse Tomás a ela.", list(nomes), livro.Interlocutores(desc))
    assert c[0]["personagem"] == "Tomás", c
    # dois do mesmo gênero: não chuta, cai na alternância de sempre
    inter2 = livro.Interlocutores({"Beto": "homem", "Tomás": "homem"})
    d = livro.atribuir_falas("— Oi — disse ele.", ["Beto", "Tomás"], inter2)
    assert d is None, d


def test_formato_invalido_e_arquivo_inexistente():
    for caminho in ("nao_existe.txt", __file__):
        try:
            livro.ler_texto(caminho)
        except ValueError:
            continue
        raise AssertionError(caminho)


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
