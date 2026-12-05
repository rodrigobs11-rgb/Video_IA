"""--historia: episódio longo em atos, com um modelo de texto simulado (nenhum serviço real)."""
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from videoia import cli, historia, llm, roteiro as rot  # noqa: E402


def _ficha(n_atos, **sobre):
    d = {"titulo": "A Flor que Despertou", "gancho": "O chão tremeu quando a flor abriu.", "humor": "epico",
         "personagens": [{"nome": "Kai", "descricao": "rapaz de 17 anos, cabelo preto curto, capa verde"},
                         {"nome": "Mira", "descricao": "mulher de armadura prata e cabelo branco"}],
         "atos": [{"titulo": f"Ato {i + 1}", "resumo": f"Resumo do ato {i + 1}."} for i in range(n_atos)]}
    d.update(sobre)
    return d


class Modelo:
    """Responde à ficha e a cada ato; guarda o que recebeu."""
    def __init__(self, n_atos, por_ato=15, falhar_ato=None, repetir=False, lixo_no_ato=None):
        self.n_atos, self.por_ato, self.falhar_ato, self.repetir, self.lixo = n_atos, por_ato, falhar_ato, repetir, lixo_no_ato
        self.pedidos, self.ato = [], 0

    def __call__(self, sistema, usuario):
        self.pedidos.append((sistema, usuario))
        if sistema == historia.SISTEMA_FICHA:
            return "```json\n" + json.dumps(_ficha(self.n_atos)) + "\n```"
        self.ato += 1
        if self.lixo == self.ato:
            self.lixo = None
            return "não sei fazer isso"
        if self.falhar_ato is not None and self.ato >= self.falhar_ato:
            return "ainda não"
        base = 0 if self.repetir else (self.ato - 1) * self.por_ato
        cenas = [{"narracao": f"Narração número {base + k}. Algo acontece.", "visual": f"cena {base + k} com Kai",
                  "personagens": ["Kai", "Inexistente"] if k % 2 else [], "emocao": "medo" if k == 0 else "neutra",
                  **({"planos": ["detalhe da mão", "reação do rival", "golpe", "quarto plano", 7, ""]} if k == 2 else {})}
                 for k in range(self.por_ato)]
        return json.dumps({"cenas": cenas})


def test_planejamento_de_cenas_e_atos():
    assert historia.planejar(10) == (35, 3)
    assert historia.planejar(1)[0] == 4 and historia.planejar(60)[0] == 212
    for ruim in (0, 0.5, 61):
        with pytest.raises(ValueError):
            historia.planejar(ruim)


def test_estilos_prontos_e_livres():
    assert "anime" in historia.estilo_visual("anime") and "donghua" in historia.estilo_visual("DONGHUA")
    assert historia.estilo_visual("aquarela suave") == "aquarela suave"
    assert historia.estilo_visual(None) == historia.ESTILOS["anime"]


def test_historia_em_atos_continua_a_historia_e_vira_roteiro_valido(tmp_path):
    m = Modelo(3, por_ato=12)
    feitos = []
    d = historia.gerar_historia("um jovem herda uma flor misteriosa", 10, perguntar=m,
                                ao_ato=lambda dd, i, n: feitos.append((i, n, len(dd["cenas"]))))
    assert feitos == [(1, 3, 12), (2, 3, 24), (3, 3, 36)]               # guardou depois de cada ato
    assert len(m.pedidos) == 4                                           # ficha + um ato por chamada
    assert d["titulo"] == "A Flor que Despertou" and d["plataforma"] == "youtube" and d["musica"] == {"humor": "epico", "volume": 0.18}
    assert d["personagens"]["Kai"]["descricao"].startswith("rapaz de 17 anos")
    assert d["estilo_visual"] == historia.ESTILOS["anime"]
    p1, p2 = m.pedidos[1][1], m.pedidos[2][1]
    assert "gancho" in p1 and "O chão tremeu" in p1 and "O que já aconteceu" not in p1       # ato 1: gancho, sem passado
    assert "Resumo do ato 1" in p2 and "Narração número 10" in p2 and "O chão tremeu" not in p2   # ato 2: passado e últimas falas
    assert "último ato" in m.pedidos[3][1] and "puxe o próximo" in p1
    pers_cenas = [c.get("personagens") for c in d["cenas"]]
    assert ["Kai"] in pers_cenas and all("Inexistente" not in (x or []) for x in pers_cenas)   # nome fora da ficha sai
    assert d["cenas"][0]["emocao"] == "medo"
    assert d["cenas"][2]["planos"] == ["detalhe da mão", "reação do rival", "golpe"] and "planos" not in d["cenas"][0]   # no máx. 3, só texto
    assert "planos" in historia.SISTEMA_ATO
    arq = tmp_path / "h.yaml"
    arq.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False))
    r = rot.carregar(arq)
    assert len(r.cenas) == 36 and r.cenas[1].personagens == ["Kai"] and r.cenas[0].emocao == "medo"


def test_ato_ruim_tenta_de_novo_e_depois_diz_qual_ato():
    m = Modelo(2, por_ato=4, lixo_no_ato=1)                              # a 1ª resposta do ato 1 vem inválida
    d = historia.gerar_historia("x", 5, perguntar=m)
    assert len(d["cenas"]) == 8 and len(m.pedidos) == 4                  # ficha + ato 1 (2 vezes) + ato 2
    guardado = []
    with pytest.raises(ValueError, match="ato 2 de 2"):
        historia.gerar_historia("x", 5, perguntar=Modelo(2, por_ato=4, falhar_ato=2),     # as duas respostas do ato 2 falham
                                ao_ato=lambda dd, i, n: guardado.append(i))
    assert guardado == [1]                                               # o ato 1 já tinha sido entregue


def test_ato_que_so_repete_cenas_falha_e_o_anterior_fica():
    feitos = []
    with pytest.raises(ValueError, match="ato 2 de 2.*repetiu"):
        historia.gerar_historia("x", 5, perguntar=Modelo(2, por_ato=4, repetir=True), ao_ato=lambda d, i, n: feitos.append(i))
    assert feitos == [1]


def test_cli_historia_grava_a_cada_ato_e_o_resultado_carrega(tmp_path, capsys):
    modelo = Modelo(2, por_ato=6)
    original = llm.conversar
    llm.conversar = modelo
    try:
        saida = tmp_path / "ep.yaml"
        assert cli.main(["--historia", "um jovem herda uma flor", "--minutos", "5", "--estilo", "donghua",
                         "-o", str(saida), "--personagem", "Kai=rapaz de capa azul"]) == 0
        d = yaml.safe_load(saida.read_text())
        assert len(d["cenas"]) == 12 and d["estilo_visual"] == historia.ESTILOS["donghua"]
        assert d["personagens"]["Kai"] == {"descricao": "rapaz de capa azul"} and rot.carregar(saida).titulo == "A Flor que Despertou"
        assert "ato 2/2 escrito" in capsys.readouterr().out
        # falha no ato 2: o ato 1 fica no arquivo e a mensagem diz onde
        modelo2 = Modelo(2, por_ato=6, falhar_ato=2)
        llm.conversar = modelo2
        parcial = tmp_path / "parcial.yaml"
        assert cli.main(["--historia", "x", "--minutos", "5", "-o", str(parcial)]) == 2     # ato sem JSON válido: erro de conteúdo
        assert len(yaml.safe_load(parcial.read_text())["cenas"]) == 6
        assert cli.main(["--historia", "x", "--minutos", "99", "-o", str(tmp_path / "z.yaml")]) == 2
    finally:
        llm.conversar = original


def test_premissa_vazia_e_ficha_sem_atos():
    with pytest.raises(ValueError, match="premissa"):
        historia.gerar_historia("   ", 5, perguntar=Modelo(1))
    with pytest.raises(ValueError, match="nenhum ato"):
        historia.gerar_historia("x", 5, perguntar=lambda s, u: json.dumps({"titulo": "a", "atos": []}))


def test_serie_continua_com_personagens_estilo_e_resumo_do_episodio_anterior(tmp_path):
    ep1 = historia.gerar_historia("a flor desperta", 5, estilo="donghua", perguntar=Modelo(2, por_ato=4))
    assert ep1["resumo_da_historia"] == ["Episódio 1: Resumo do ato 1. Resumo do ato 2."] and "episodio" not in ep1
    ep1["personagens"]["Kai"] = {"descricao": "rapaz de capa AZUL (ajustada à mão)"}
    m2 = Modelo(2, por_ato=4)
    ep2 = historia.gerar_historia("Kai viaja ao norte", 5, estilo="", perguntar=m2, anterior=ep1)
    pedido_ficha = m2.pedidos[0][1]
    assert "CONTINUAÇÃO" in pedido_ficha and "Episódio 1: Resumo do ato 1" in pedido_ficha and "capa AZUL" in pedido_ficha
    assert "Episódio 1" in m2.pedidos[1][1] and "O que já aconteceu" in m2.pedidos[1][1]       # o ato 1 já sabe do passado
    assert ep2["personagens"]["Kai"]["descricao"] == "rapaz de capa AZUL (ajustada à mão)"      # o que existe manda sobre a ficha nova
    assert "Mira" in ep2["personagens"] and ep2["estilo_visual"] == historia.ESTILOS["donghua"]  # herdou o estilo
    assert ep2["episodio"] == 2 and len(ep2["resumo_da_historia"]) == 2 and ep2["resumo_da_historia"][1].startswith("Episódio 2:")
    ep3 = historia.gerar_historia("x", 5, estilo="aquarela", perguntar=Modelo(2, por_ato=4), anterior=ep2)
    assert ep3["estilo_visual"] == "aquarela" and ep3["episodio"] == 3 and len(ep3["resumo_da_historia"]) == 3


def test_serie_com_roteiro_que_nao_veio_do_historia_e_erros():
    solto = {"cenas": [{"narracao": f"Fala {k}."} for k in range(8)], "personagens": {"Ana": "mulher alta"}}
    a = historia.ler_anterior(solto)
    assert "Fala 0." in a["resumos"][0] and "Fala 7." in a["resumos"][0] and a["personagens"] == {"Ana": "mulher alta"}
    for ruim in (None, [], {"cenas": "x"}, {"cenas": [{"visual": "só imagem"}]}):
        with pytest.raises(ValueError):
            historia.ler_anterior(ruim)


def test_cli_serie(tmp_path):
    modelo, original = Modelo(2, por_ato=6), llm.conversar
    llm.conversar = modelo
    try:
        ep1, ep2 = tmp_path / "ep1.yaml", tmp_path / "ep2.yaml"
        assert cli.main(["--historia", "primeiro", "--minutos", "5", "--estilo", "donghua", "-o", str(ep1)]) == 0
        assert cli.main(["--historia", "e depois", "--minutos", "5", "--serie", str(ep1), "-o", str(ep2)]) == 0
        d = yaml.safe_load(ep2.read_text())
        assert d["episodio"] == 2 and d["estilo_visual"] == historia.ESTILOS["donghua"] and rot.carregar(ep2).cenas
        assert cli.main(["--historia", "x", "--serie", str(tmp_path / "nao.yaml"), "-o", str(tmp_path / "z.yaml")]) == 2
    finally:
        llm.conversar = original
