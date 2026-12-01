"""`--teste-real`: gera UMA cena de verdade com os serviços configurados e diz o que olhar e ouvir.

Diferente do `--diagnostico` (só consultas de leitura), aqui o videoia chama de fato o gerador de imagens, a
voz e o banco de mídia que o roteiro usa, então pode gastar créditos de um serviço pago. Por isso mostra o que
vai gerar e pede confirmação (`--sim` pula). Usa só a PRIMEIRA cena do roteiro, sem música e sem trilhas.
O resultado é uma pasta `teste_real/` com o MP4, um quadro do vídeo e o relatório: o que o programa mede
(imagem em branco? voz audível? caiu na reserva?) não substitui ver e ouvir.
"""
import copy
import subprocess
from pathlib import Path

import yaml

from . import cli, diagnostico, roteiro as rot, util
from .diagnostico import AVISO, FALHA, OK, Resultado

PADRAO = {"titulo": "Teste real", "formato": "vertical", "legendas": True,
          "cenas": [{"narracao": "Olá! Este é um teste do videoia. Se você ouve esta frase com clareza, a voz está funcionando.",
                     "visual": "um farol numa colina ao amanhecer, céu alaranjado, ilustração digital"}]}


def dados_do_teste(roteiro_caminho=None) -> tuple[dict, Path]:
    """(dados, pasta): o roteiro do usuário reduzido à 1ª cena (sem música nem trilhas), ou um roteiro-padrão."""
    if not roteiro_caminho:
        return copy.deepcopy(PADRAO), Path(".").resolve()
    caminho = Path(roteiro_caminho)
    if not caminho.exists():
        raise ValueError(f"Roteiro não encontrado: {caminho}")
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"YAML inválido em {caminho.name}: {e}") from None
    if not isinstance(dados, dict) or not isinstance(dados.get("cenas"), list) or not dados["cenas"]:
        raise ValueError(f"{caminho.name} não tem cenas para testar.")
    dados = copy.deepcopy(dados)
    dados["cenas"] = dados["cenas"][:1]
    for k in ("musica", "trilhas", "marcadores", "mixagem"):
        dados.pop(k, None)
    dados["titulo"] = "Teste real"
    return dados, caminho.resolve().parent


def _quadro(mp4: Path, destino: Path, dur: float) -> bool:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{min(1.0, dur / 2):.2f}", "-i", str(mp4),
                        "-frames:v", "1", str(destino)], capture_output=True, timeout=60)
    return r.returncode == 0 and destino.exists()


def avaliar_quadro(png: Path) -> Resultado:
    """Imagem em branco, de uma cor só ou quase sem detalhe quase sempre é erro do gerador."""
    from PIL import Image, ImageStat
    im = Image.open(png).convert("RGB")
    desvio = sum(ImageStat.Stat(im).stddev) / 3
    cores = len(im.resize((48, 48)).getcolors(maxcolors=48 * 48) or [])
    if desvio < 6 or cores < 10:
        return Resultado("Imagem", FALHA, f"quase uniforme (variação {desvio:.1f}, {cores} cores): parece em branco ou falhou")
    return Resultado("Imagem", OK, f"variação {desvio:.0f}, {cores} cores num quadro de 48×48: tem conteúdo (confira se é o que você pediu)")


def avaliar(res: dict | None, linhas: list[str], quadro: Path | None, ffprobe_ok: bool) -> list[Resultado]:
    """Transforma o retorno do `construir` e as mensagens do log em veredictos."""
    if res is None:
        erro = next((x.strip() for x in reversed(linhas) if x.strip().startswith("ERRO:")), "")
        return [Resultado("Vídeo", FALHA, "não foi gerado" + (f". {erro[:300]}" if erro else " (veja o erro acima)"))]
    out = [Resultado("Vídeo", OK, f"{res['duracao']:.1f}s, {res['largura']}×{res['altura']}")]
    avisos = [x.strip() for x in linhas if "AVISO" in x and "mixagem" not in x]
    reserva = [a for a in avisos if "procedura" in a]
    if reserva:
        out.append(Resultado("Imagem", FALHA, "o gerador de imagens falhou e entrou a reserva procedural (arte abstrata): " + reserva[0]))
    elif quadro and quadro.exists():
        out.append(avaliar_quadro(quadro))
    else:
        out.append(Resultado("Imagem", AVISO, "não consegui extrair um quadro do vídeo para conferir"))
    mix = (res.get("mixagem") or {})
    voz = mix.get("voz")
    sem_voz = [a for a in avisos if "SEM fala" in a or "nenhum motor de voz" in a]
    if sem_voz:
        out.append(Resultado("Voz", FALHA, "nenhum motor de voz funcionou; o vídeo saiu mudo"))
    elif not voz or voz.get("rms") is None:
        out.append(Resultado("Voz", AVISO, "não há fala medida no áudio (a cena tem narração?)"))
    elif voz["rms"] < -45:
        out.append(Resultado("Voz", AVISO, f"muito baixa ({voz['rms']:.0f} dBFS): confira se é fala de verdade"))
    else:
        extra = " (eSpeak: voz robótica de reserva)" if any("eSpeak" in a for a in avisos) else ""
        out.append(Resultado("Voz", AVISO if extra else OK, f"{voz['rms']:.0f} dBFS no trecho falado{extra}; ouça para julgar a qualidade"))
    outros = [a for a in avisos if a not in reserva and a not in sem_voz and "eSpeak" not in a]
    for a in outros[:4]:
        out.append(Resultado("Aviso do programa", AVISO, a))
    if res.get("mixagem", {}).get("lufs") is not None:
        out.append(Resultado("Volume", OK, f"{res['mixagem']['lufs']:.1f} LUFS"))
    return out


def texto(veredictos: list[Resultado], pasta: Path) -> str:
    linhas = [f"{diagnostico.MARCA[v.estado]} {v.nome}: {v.detalhe}" for v in veredictos]
    quer = [("teste_real.mp4", "ASSISTA e OUÇA (o programa só mede, não julga a qualidade)"), ("quadro.png", "um quadro do vídeo"),
            ("relatorio.txt", "este relatório")]
    achados = [f"  {n:<15} -> {d}" for n, d in quer if n == "relatorio.txt" or (pasta / n).exists()]
    return "\n".join(linhas + ["", f"Arquivos em {pasta}:"] + achados)


def executar(roteiro_caminho=None, saida: Path | None = None, motor_voz="auto", motor_img="auto", semente=7,
             rapido=False, movimento_ia=True, sim=False, entrada=input, log=print) -> tuple[list[Resultado], Path]:
    dados, pasta_roteiro = dados_do_teste(roteiro_caminho)
    r = rot.de_dicionario(dados, pasta_roteiro, "teste_real")
    pasta = Path(saida) if saida else Path("teste_real")
    pasta.mkdir(parents=True, exist_ok=True)
    mp4, trabalho = pasta / "teste_real.mp4", pasta / "trabalho"
    est = cli.estimar(r, mp4, trabalho, motor_img, semente, rapido, movimento_ia)
    log("O teste vai usar os serviços de verdade (pode gastar créditos de um serviço pago):")
    log(cli.texto_estimativa(est).replace("Nada foi gerado. ", ""))
    log(f"  voz: motor {motor_voz}, voz {r.voz}")
    if not sim:
        try:
            resp = entrada("Continuar? [s/N] ").strip().lower()
        except EOFError:
            resp = ""
        if resp not in ("s", "sim", "y", "yes"):
            raise util.Cancelado("teste cancelado (use --sim para não perguntar)")
    linhas: list[str] = []

    def registrar(m):
        linhas.append(str(m)); log(m)
    try:
        res = cli.construir(r, mp4, motor_voz, motor_img, rapido, semente, trabalho, log=registrar,
                            movimento_ia=movimento_ia)
    except (RuntimeError, ValueError) as e:
        registrar(f"ERRO: {e}")
        res = None
    quadro = pasta / "quadro.png"
    ok_q = bool(res) and _quadro(mp4, quadro, res["duracao"])
    veredictos = avaliar(res, linhas, quadro if ok_q else None, ok_q)
    rel = texto(veredictos, pasta.resolve())
    (pasta / "relatorio.txt").write_text(rel + "\n", encoding="utf-8")
    return veredictos, pasta
