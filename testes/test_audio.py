"""Testes do Módulo 5: sons ambientes, efeitos novos e mixagem (sem rede; precisa só de numpy/scipy).

Rode com:  python testes/test_audio.py   (ou: python -m pytest testes)
Os sons são sintéticos: aqui se verifica que existem, são estáveis e se misturam como esperado,
não que "soem como" chuva de verdade — isso só um ouvido humano confirma.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from videoia import audio, livro, roteiro as rot  # noqa: E402

SR = audio.SR


from _pulo import pular  # noqa: E402


def _rms(y):
    return float(np.sqrt(np.mean(np.square(y))))


def test_ambientes_basicos():
    for nome in audio.AMBIENTES:
        y = audio.gerar_ambiente(nome, 4, 5)
        assert y.shape == (4 * SR, 2) and y.dtype == np.float32 and np.isfinite(y).all(), nome
        assert abs(_rms(y) - 0.12) < 0.01, nome                       # volume padronizado
        assert not np.allclose(y[:, 0], y[:, 1]), nome                # canais independentes (estéreo)
        assert np.array_equal(y, audio.gerar_ambiente(nome, 4, 5)), nome   # mesma semente, mesmo som
        assert not np.array_equal(y, audio.gerar_ambiente(nome, 4, 6)), nome


def test_ambientes_tem_cor_diferente():
    def faixa(y, a, b):
        p = np.abs(np.fft.rfft(y[:, 0])) ** 2
        f = np.fft.rfftfreq(len(y), 1 / SR)
        return p[(f >= a) & (f < b)].sum() / p.sum()
    assert faixa(audio.gerar_ambiente("chuva", 10, 1), 2000, 30000) > 0.6    # chuva: chiado agudo
    assert faixa(audio.gerar_ambiente("mar", 10, 1), 0, 500) > 0.7           # mar: grave
    assert faixa(audio.gerar_ambiente("noite", 10, 1), 3500, 6000) > 0.7     # grilos


def test_nomes_e_apelidos():
    assert audio.nome_ambiente("Ondas") == "mar" and audio.nome_ambiente("lareira") == "fogo"
    assert audio.nome_ambiente("nenhum") == "" and audio.nome_ambiente(None) == ""
    try:
        audio.nome_ambiente("vulcao")
    except ValueError as e:
        assert "chuva" in str(e)
    else:
        raise AssertionError("deveria falhar")


def test_montagem_junta_trechos_iguais_e_respeita_o_silencio():
    seg = [(0, 5, "chuva"), (5, 10, "chuva"), (10, 14, "mar"), (14, 18, "nenhum")]
    m = audio.montar_ambiente(seg, 18, 1)
    assert m.shape == (18 * SR, 2)
    nivel = lambda a, b: _rms(m[int(a * SR):int(b * SR)])
    assert nivel(1, 9) > 0.08 and nivel(10.5, 13.5) > 0.05             # chuva contínua e depois mar
    assert nivel(15, 18) < 1e-6                                        # "nenhum" = silêncio
    so_mar = audio.montar_ambiente([(10, 14, "mar")], 18, 1)           # sozinho, para ver o fade
    assert _rms(so_mar[int(9.4 * SR):int(9.5 * SR)]) < _rms(so_mar[int(10.5 * SR):int(13.5 * SR)]) / 2
    # sem emenda na junção dos dois trechos de chuva (5 s): sem salto brusco
    j = m[int(5 * SR) - 50:int(5 * SR) + 50, 0]
    assert np.abs(np.diff(j)).max() < 0.5


def test_efeitos_novos():
    for nome in ("trovao", "passos", "porta", "sino", "explosao", "vidro"):
        y = audio.gerar_efeito(nome, 3)
        assert y.ndim == 2 and y.shape[1] == 2 and np.isfinite(y).all() and 0.3 < np.abs(y).max() <= 1.0, nome
        assert 0.5 < len(y) / SR < 4, nome


def _voz(dur):
    t = np.arange(int(dur * SR)) / SR
    y = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.stack([y, y], axis=1)


def test_mixagem_ducking_e_volumes():
    total = 12
    amb = [(0, total, "vento")]
    voz = [(6.0, _voz(5))]          # fala de 6 s a 11 s
    com = audio.mixar(total, voz, [], None, 0, 1, ambientes=amb, mix={"ducking": 0.9})
    sem_voz = audio.mixar(total, [], [], None, 0, 1, ambientes=amb)
    # antes da fala o fundo é igual; durante a fala o ambiente abaixa (medimos só ele: voz tem 220 Hz)
    assert np.allclose(com[: 3 * SR], sem_voz[: 3 * SR], atol=1e-5)
    sem_amb = audio.mixar(total, voz, [], None, 0, 1)
    resto = com - sem_amb                                              # só o ambiente, já abaixado
    assert _rms(resto[int(8 * SR):int(10 * SR)]) < 0.7 * _rms(resto[int(1 * SR):int(3 * SR)])
    # volume do ambiente zerado = mesmo som sem ambiente; voz mais baixa = menos energia
    mudo = audio.mixar(total, voz, [], None, 0, 1, ambientes=amb, mix={"ambiente": 0})
    assert np.allclose(mudo, sem_amb, atol=1e-6)
    baixa = audio.mixar(total, voz, [], None, 0, 1, mix={"voz": 0.5})
    assert abs(_rms(baixa[int(7 * SR):int(10 * SR)]) / _rms(sem_amb[int(7 * SR):int(10 * SR)]) - 0.5) < 0.02


def _grava_tom(caminho, freq, seg, amp=0.3):
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f={freq}:d={seg}",
                    "-af", f"volume={amp}", str(caminho)], check=True)


def _pico_hz(y, sr=SR):
    p = np.abs(np.fft.rfft(y[:, 0]))
    return float(np.fft.rfftfreq(len(y), 1 / sr)[int(np.argmax(p))])


def test_biblioteca_do_usuario_substitui_e_amplia():
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "sons" / "ambientes").mkdir(parents=True)
        (t / "sons" / "efeitos").mkdir()
        _grava_tom(t / "sons" / "ambientes" / "Taverna Cheia.wav", 600, 2.0)      # nome novo (com espaço e maiúscula)
        _grava_tom(t / "sons" / "ambientes" / "chuva.wav", 1000, 2.0)             # substitui a chuva sintética
        _grava_tom(t / "sons" / "efeitos" / "porta.wav", 800, 0.5, amp=0.1)       # substitui o efeito sintético
        (t / "sons" / "ambientes" / "leia-me.txt").write_text("ignorado")
        lib = audio.biblioteca_de(t)
        assert set(lib["ambientes"]) == {"taverna_cheia", "chuva"} and set(lib["efeitos"]) == {"porta"}
        assert "taverna_cheia" in audio.nomes_de_ambientes(lib) and "chuva" in audio.nomes_de_ambientes(lib)
        assert audio.nome_ambiente("Taverna cheia", lib) == "taverna_cheia"

        # roteiro aceita o nome novo; sem a pasta, o mesmo roteiro é recusado
        dados = {"cenas": [{"visual": "a", "ambiente": "taverna cheia", "sfx": ["porta"]}]}
        r = rot.de_dicionario(dados, t, "t")
        assert r.cenas[0].ambiente == "taverna_cheia"
        try:
            rot.de_dicionario(dados, t / "outra", "t")
        except ValueError as e:
            assert "Ambiente desconhecido" in str(e)
        else:
            raise AssertionError("sem a biblioteca deveria falhar")

        # ambiente curto (2 s) vira 7 s repetindo sem emenda, com o volume padronizado e o tom certo
        y = audio.gerar_ambiente("taverna_cheia", 7, 3, lib)
        # (um tom puro é totalmente correlacionado: o crossfade de potência constante dá até +3 dB nas
        #  emendas; com gravações reais, que são ruído, o nível fica constante)
        assert y.shape == (7 * SR, 2) and abs(_rms(y) - 0.12) < 0.03
        assert abs(_pico_hz(y) - 600) < 5
        assert np.abs(np.diff(y[:, 0])).max() < 0.2                  # nenhum estalo nas emendas
        assert abs(_pico_hz(audio.gerar_ambiente("chuva", 3, 1, lib)) - 1000) < 5     # a gravação vence a sintética
        assert abs(_pico_hz(audio.gerar_ambiente("chuva", 3, 1)) - 1000) > 50          # (sem a pasta: sintética)

        # efeito: a gravação (normalizada) vence a sintética
        e = audio.gerar_efeito("porta", 0, lib)
        assert abs(_pico_hz(e) - 800) < 10 and 0.85 < np.abs(e).max() <= 0.9001 and len(e) / SR < 0.6

        # na mixagem, o ambiente do usuário aparece de verdade
        m = audio.mixar(6, [], [(1.0, "porta", 1.0)], None, 0, 1, ambientes=[(0, 6, "taverna_cheia")],
                        mix={"ambiente": 1.0, "efeitos": 1.0}, sons=lib)
        assert abs(_pico_hz(m[int(3 * SR):int(5 * SR)]) - 600) < 5

        # variável de ambiente VIDEOIA_SONS amplia a lista (a pasta do roteiro tem prioridade)
        (t / "global" / "efeitos").mkdir(parents=True)
        _grava_tom(t / "global" / "efeitos" / "sino.wav", 500, 0.4)
        antigo = os.environ.get("VIDEOIA_SONS")
        os.environ["VIDEOIA_SONS"] = str(t / "global")
        try:
            assert set(audio.biblioteca_de(t)["efeitos"]) == {"porta", "sino"}
        finally:
            os.environ.pop("VIDEOIA_SONS") if antigo is None else os.environ.__setitem__("VIDEOIA_SONS", antigo)


def test_roteiro_ambiente_e_mixagem():
    base = {"cenas": [{"visual": "a", "ambiente": "Chuvoso"}, {"visual": "b", "ambiente": "nenhum"}, {"visual": "c"}],
            "ambiente": "mar", "mixagem": {"ambiente": 0.5, "ducking": 0.8}}
    r = rot.de_dicionario(base, Path("."), "t")
    assert r.ambiente == "mar" and [c.ambiente for c in r.cenas] == ["chuva", "", None]
    assert r.mixagem == {"voz": 1.0, "efeitos": 1.0, "ambiente": 0.5, "ducking": 0.8}
    for extra, trecho in (({"mixagem": {"ducking": 2}}, "ducking"), ({"mixagem": {"grave": 1}}, "grave"),
                          ({"ambiente": "vulcao"}, "vulcao"),
                          ({"cenas": [{"visual": "x", "ambiente": "vulcao"}]}, "Cena 1")):
        try:
            rot.de_dicionario({**base, **extra}, Path("."), "t")
        except ValueError as e:
            assert trecho in str(e), (extra, e)
        else:
            raise AssertionError(extra)


def test_importador_sugere_ambiente():
    texto = (Path(__file__).resolve().parent.parent / "exemplos" / "livro_exemplo.txt").read_text(encoding="utf-8")
    res = livro.montar_roteiro(texto, "todos", 40, "", None, None, None)
    amb = [c.get("ambiente") for c in res.dados["cenas"]]
    assert "mar" in amb and "chuva" in amb and "nenhum" in amb          # mar, tempestade e a sala fechada
    rot.de_dicionario(res.dados, Path("."), "livro")                    # e o YAML gerado é válido


def _seno(f, seg, amp):
    t = np.arange(int(seg * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)[:, None].repeat(2, axis=1)


def test_mixar_continua_igual_depois_de_separar_em_partes():
    vozes = [(0.5, _seno(220, 1.5, 0.2))]
    efeitos = [(1.0, "sino", 1.0)]
    args = (4, vozes, efeitos, "calmo", 0.3, 7)
    kw = dict(ambientes=[(0.0, 4.0, "chuva")], mix={"ducking": 0.6},
              extras=[(0.2, _seno(440, 1.0, 0.1), True)])
    partes = audio.mixar_partes(*args, **kw)
    assert sorted(partes) == ["ambiente", "efeitos", "musica", "trilhas", "voz"]
    assert np.array_equal(audio.somar_partes(partes), audio.mixar(*args, **kw))


def test_nivel_mede_pico_e_volume_so_do_trecho_audivel():
    y = _seno(1000, 2, 0.1)                                          # seno de 0,1: pico -20 dB, rms -23 dB
    n = audio.nivel(y)
    assert abs(n["pico"] + 20.0) < 0.1 and abs(n["rms"] + 23.0) < 0.2, n
    com_pausa = np.concatenate([y, np.zeros((6 * SR, 2), np.float32)])   # 6 s de silêncio não podem diluir a média
    assert abs(audio.nivel(com_pausa)["rms"] - n["rms"]) < 0.2
    assert audio.nivel(np.zeros((SR, 2), np.float32)) is None and audio.nivel(np.zeros((0, 2), np.float32)) is None


def test_avisos_de_mixagem_pegam_musica_alta_voz_baixa_e_limite_sem_falso_alarme():
    voz = np.concatenate([_seno(200, 1.0, 0.15), np.zeros((SR // 2, 2), np.float32)] * 4)

    def partes(vol_musica, amp_voz=1.0):
        mus = _seno(330, len(voz) / SR, vol_musica)
        z = np.zeros_like(voz)
        return {"voz": voz * amp_voz, "musica": mus, "efeitos": z, "trilhas": z, "ambiente": z}

    ok = partes(0.01)                                                    # música ~23 dB abaixo da voz
    m = audio.medir_mixagem(ok, audio.somar_partes(ok))
    assert m["musica_sob_voz"] > 15 and not m["limitada"] and audio.avisos_de_mixagem(m, -16.0) == []
    alta = partes(0.15)                                                  # música no mesmo nível da voz
    m = audio.medir_mixagem(alta, audio.somar_partes(alta))
    assert m["musica_sob_voz"] < 3 and any("música" in a for a in audio.avisos_de_mixagem(m))
    baixa = partes(0.001, amp_voz=0.02)                                 # voz a -50 dB
    m = audio.medir_mixagem(baixa, audio.somar_partes(baixa))
    assert any("voz está baixa" in a for a in audio.avisos_de_mixagem(m))
    estoura = partes(0.01, amp_voz=8.0)                                 # a soma passa de 0,95
    m = audio.medir_mixagem(estoura, audio.somar_partes(estoura))
    assert m["limitada"] and any("comprimida" in a for a in audio.avisos_de_mixagem(m))
    assert any("alto" in a for a in audio.avisos_de_mixagem(m, -6.0)) and any("baixo" in a for a in audio.avisos_de_mixagem(m, -30.0))
    assert "voz -" in audio.texto_mixagem(audio.medir_mixagem(ok, audio.somar_partes(ok)), -16.2) and "-16.2 LUFS" in audio.texto_mixagem(
        audio.medir_mixagem(ok, audio.somar_partes(ok)), -16.2)


def test_volume_integrado_em_lufs_confere_com_o_ffmpeg(tmp_path):
    import shutil
    from videoia import util
    if not shutil.which("ffmpeg"):
        pular("sem ffmpeg"); return
    arq = tmp_path / "t.wav"
    audio.salvar_wav(arq, _seno(1000, 5, 0.1))                           # estéreo igual, pico -20 dB: -20,0 LUFS (ffmpeg, filtro K)
    assert abs(util.volume_integrado(arq) + 20.0) < 0.3
    assert util.volume_integrado(tmp_path / "nao_existe.wav") is None


if __name__ == "__main__":
    n = 0
    for nome, fn in sorted(globals().items()):
        if nome.startswith("test_") and callable(fn):
            fn(); n += 1; print("ok", nome)
    print(f"{n} testes passaram")
