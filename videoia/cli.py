"""Linha de comando e orquestração do pipeline."""
import argparse
import dataclasses
import importlib.util
import re
import sys
import unicodedata
from pathlib import Path

from . import (animacao, audio, imagens, legendas, movimento, planos as planos_mod, roteiro as rot, transicoes,
               util, video, voz)

CODIFICACAO = {"rapida": "veryfast", "equilibrada": "medium", "melhor": "slow"}   # preset do x264
LEAD = 0.4  # silêncio mínimo antes da fala em cada cena (segundos)


def _slug(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower() or "video"


def validar_projeto(r: rot.Roteiro):
    """Verifica tudo o que dá para verificar ANTES de gastar tempo gerando mídia."""
    def humor_ok(h, onde):
        if audio._sem_musica(h):
            return
        if audio.ALIASES.get(str(h).lower(), str(h).lower()) not in audio.HUMORES:
            raise ValueError(f"{onde}humor de música '{h}' não existe. "
                             f"Use: {', '.join(audio.humores_disponiveis())} ou nenhum")

    humor_ok(r.musica_humor, "")
    if r.sfx_transicao and r.sfx_transicao.lower().replace(" ", "_") not in audio.nomes_de_efeitos(r.sons):
        raise ValueError(f"sfx_transicao '{r.sfx_transicao}' não existe. "
                         f"Disponíveis: {', '.join(audio.nomes_de_efeitos(r.sons))}")
    for i, c in enumerate(r.cenas, 1):
        for e in c.efeitos:
            if e.nome.lower().replace(" ", "_") not in audio.nomes_de_efeitos(r.sons):
                raise ValueError(f"Cena {i}: efeito '{e.nome}' não existe. "
                                 f"Disponíveis: {', '.join(audio.nomes_de_efeitos(r.sons))}")
        if c.musica:
            humor_ok(c.musica, f"Cena {i}: ")
        if c.video and not (r.pasta / c.video).expanduser().exists():
            raise ValueError(f"Cena {i}: vídeo não encontrado: {r.pasta / c.video}")
        if c.imagem and not (r.pasta / c.imagem).expanduser().exists():
            raise ValueError(f"Cena {i}: imagem não encontrada: {r.pasta / c.imagem}")
        if c.narracao_audio:
            if not (r.pasta / c.narracao_audio).expanduser().is_file():
                raise ValueError(f"Cena {i}: gravação não encontrada: {r.pasta / c.narracao_audio}")
            if Path(c.narracao_audio).suffix.lower() not in rot.EXT_AUDIO:
                raise ValueError(f"Cena {i}: 'narracao_audio' deve ser um arquivo de áudio ({', '.join(rot.EXT_AUDIO)}).")
            if r.gravacao.get("whisper") and importlib.util.find_spec("faster_whisper") is None:
                raise ValueError("gravacao.whisper está ligado, mas o pacote faster-whisper não está instalado "
                                 "(pip install faster-whisper). Desligue-o para usar só o texto da 'narracao'.")
        for t in c.textos:
            if t.cor:
                legendas._cor(t.cor)   # levanta ValueError se inválida
    legendas._cor(r.legenda_cor)
    for p in r.personagens.values():
        if p.referencia and not (r.pasta / p.referencia).expanduser().is_file():
            raise ValueError(f"Personagem {p.nome}: imagem de referência não encontrada: "
                             f"{r.pasta / p.referencia}")
    for k, tr in enumerate(r.trilhas, 1):
        for j, cl in enumerate(tr.clipes, 1):
            if not (r.pasta / cl.arquivo).expanduser().is_file():
                raise ValueError(f"Trilha {k} ({tr.nome}), clipe {j}: arquivo não encontrado: "
                                 f"{r.pasta / cl.arquivo}")


def resolver_trilhas(r: rot.Roteiro, inicios, total, w, h, fps):
    """Converte os clipes das trilhas extras em tempo absoluto.

    Devolve (clipes_de_audio, camadas): o primeiro vai para a mixagem, o segundo
    para a composição do vídeo. Clipes que começam depois do fim são ignorados e os
    que passam do fim são cortados."""
    audios, camadas = [], []
    ha_solo = any(t.solo for t in r.trilhas)
    for tr in r.trilhas:
        if tr.mudo or (ha_solo and not tr.solo):      # solo vence: o resto fica de fora
            continue
        for cl in tr.clipes:
            base = inicios[cl.cena - 1] if cl.cena else 0.0
            ini = base + cl.em
            if ini >= total - 0.05:
                continue
            dur_max = total - ini
            dur = min(cl.duracao, dur_max) if cl.duracao is not None else dur_max
            fonte = (r.pasta / cl.arquivo).expanduser()
            if tr.tipo == "audio":
                arr = audio.clipe_de_audio(fonte, cl.corte, dur, cl.volume * tr.volume,
                                           cl.fade_in, cl.fade_out, cl.repetir)
                audios.append((ini, arr, cl.duck))
            else:
                imagem = fonte.suffix.lower() in rot.EXT_IMAGEM
                if not imagem and cl.corte and cl.corte[1] is not None:
                    dur = min(dur, cl.corte[1] - cl.corte[0])
                camadas.append(dict(
                    fonte=fonte.resolve(), imagem=imagem, ini=ini, dur=dur, corte=cl.corte,
                    posicao=cl.posicao, x=cl.x, y=cl.y, tamanho=cl.tamanho, opacidade=cl.opacidade,
                    fade_in=cl.fade_in, fade_out=cl.fade_out))
    return audios, camadas


def _tamanho(r, rapido):
    w, h = rot.FORMATOS[r.formato]
    if rapido:
        w, h = (w // 3) // 2 * 2, (h // 3) // 2 * 2
    return w, h


def preparar_visuais(r, trabalho: Path, w, h, motor_img="auto", semente=7, rapido=False,
                     movimento_ia=True, log=print, so: set | None = None):
    """Imagem (e, se pedido, movimento por IA) de cada cena. `so` = números de cena (1..n) a fazer:
    as outras ficam None. Devolve (visuais, ia_ajuste, extras): ia_ajuste[i] = duração do clipe de IA e
    extras[i] = imagens dos `planos:` da cena i (além da principal)."""
    gerador = imagens.GeradorImagens(motor_img, semente, r.pasta, r)
    gerador.verificar()
    from . import banco as banco_mod
    com_busca = [i for i, c in enumerate(r.cenas, 1) if c.busca and not c.imagem and not c.video
                 and (so is None or i in so)]
    bm = banco_mod.Banco(r.banco, trabalho) if com_busca else None
    if bm:
        bm.verificar()
    do_banco = []
    mov = movimento.GeradorMovimento(r, gerador)
    if movimento.algum_ativo(r) and rapido:
        log("   (prévia rápida: o movimento por IA fica de fora; a câmera virtual faz o movimento)")
        movimento_ia = False
    if movimento_ia:
        mov.verificar()
    n = len(r.cenas)
    visuais, ia_ajuste, extras = [], {}, {}
    for i, c in enumerate(r.cenas, 1):
        if so is not None and i not in so:
            visuais.append(None)
            continue
        achado = bm.obter(i, c.busca, w, h) if bm and i in com_busca else None
        if c.video:
            visuais.append((r.pasta / c.video).expanduser())
        elif achado is not None:
            visuais.append(achado)
            do_banco.append(achado)
        else:
            destino = trabalho / f"img_{i:02d}_{gerador.chave(i, c, r.estilo_visual, w, h)}.png"
            imagem = gerador.gerar(i, c, r.estilo_visual, w, h, destino)
            visuais.append(imagem)
            for k, texto in enumerate(c.planos, 1):
                ck = dataclasses.replace(c, visual=texto, imagem=None, planos=[])
                dest_k = trabalho / f"img_{i:02d}_p{k}_{gerador.chave(i + 1000 * k, ck, r.estilo_visual, w, h)}.png"
                extras.setdefault(i, []).append(gerador.gerar(i + 1000 * k, ck, r.estilo_visual, w, h, dest_k))
            if movimento_ia and movimento.ativo(r, c):
                log(f"   cena {i}/{n}: animando a imagem por IA (pode demorar)...")
                clipe_ia = mov.gerar(i, c, imagem, w, h,
                                     trabalho / f"ia_{i:02d}_{mov.chave(i, c, imagem, w, h)}.mp4")
                if clipe_ia is not None:
                    visuais[-1] = clipe_ia
                    ia_ajuste[i] = util.duracao(clipe_ia)
        log(f"   cena {i}/{n}")
        util.verificar()
    if bm and do_banco:
        cred = bm.escrever_creditos(do_banco)
        if cred:
            log(f"   mídia de banco em {len(do_banco)} cena(s); créditos e licença: {cred}")
    for a in gerador.avisos + mov.avisos + (bm.avisos if bm else []):
        log("   AVISO: " + a)
    return visuais, ia_ajuste, extras


def estimar(r, saida: Path, trabalho: Path | None = None, motor_img="auto", semente=7,
            rapido=False, movimento_ia=True) -> dict:
    """Conta o que seria gerado por IA (e o que já está no cache), sem gerar nada.
    Não estima dinheiro nem tempo: isso depende do seu provedor e da sua placa de vídeo."""
    trabalho = trabalho or saida.with_name(saida.stem + "_trabalho")
    w, h = _tamanho(r, rapido)
    ger = imagens.GeradorImagens(motor_img, semente, r.pasta, r)
    mov = movimento.GeradorMovimento(r, ger)
    com_mov = movimento_ia and not rapido
    out = dict(cenas=len(r.cenas), proprias=0, imagens_novas=0, imagens_prontas=0,
               videos_ia_novos=0, videos_ia_prontos=0, referencias_faltando=[], motor=ger.motor,
               banco_novos=0, banco_prontos=0)
    from . import banco as banco_mod
    bm = banco_mod.Banco(r.banco, trabalho)
    for i, c in enumerate(r.cenas, 1):
        if c.busca and not (c.video or c.imagem):
            out["banco_prontos" if bm.pronto(i, c.busca, w, h) else "banco_novos"] += 1
            continue
        if c.video or c.imagem:
            out["proprias"] += 1
            imagem = (r.pasta / c.imagem).expanduser() if c.imagem else None
        else:
            imagem = trabalho / f"img_{i:02d}_{ger.chave(i, c, r.estilo_visual, w, h)}.png"
            if imagem.exists():
                out["imagens_prontas"] += 1
            else:
                out["imagens_novas"] += 1
            for k, texto in enumerate(c.planos, 1):
                ck = dataclasses.replace(c, visual=texto, imagem=None, planos=[])
                dest_k = trabalho / f"img_{i:02d}_p{k}_{ger.chave(i + 1000 * k, ck, r.estilo_visual, w, h)}.png"
                out["imagens_prontas" if dest_k.exists() else "imagens_novas"] += 1
        if com_mov and movimento.ativo(r, c):
            pronto = (imagem is not None and imagem.is_file() and
                      (trabalho / f"ia_{i:02d}_{mov.chave(i, c, imagem, w, h)}.mp4").exists())
            out["videos_ia_prontos" if pronto else "videos_ia_novos"] += 1
    out["referencias_faltando"] = [p.nome for p in r.personagens.values()
                                   if p.descricao and ger.referencia_de(p) is None]
    return out


def texto_estimativa(e: dict) -> str:
    linhas = [f"Cenas: {e['cenas']}  (provedor de imagens: {e['motor']})",
              f"  imagens por IA a gerar: {e['imagens_novas']}   já prontas no cache: {e['imagens_prontas']}   "
              f"suas (imagem/vídeo): {e['proprias']}",
              f"  vídeos por IA a gerar: {e['videos_ia_novos']}   já prontos: {e['videos_ia_prontos']}"]
    if e.get("banco_novos") or e.get("banco_prontos"):
        linhas.append(f"  mídia de banco (Pexels/Pixabay) a baixar: {e['banco_novos']}   já no cache: {e['banco_prontos']}")
    if e["referencias_faltando"]:
        linhas.append("  personagens sem imagem de referência: " + ", ".join(e["referencias_faltando"])
                      + "  (rode com --referencias para gerar os retratos)")
    linhas.append("Nada foi gerado. Tempo e custo dependem do seu provedor/placa; para medir, "
                  "gere a prévia de uma cena no editor.")
    return "\n".join(linhas)


def gerar_referencias(r, motor_img="auto", semente=7, refazer=False, log=print) -> list[Path]:
    """Gera personagens/<nome>.png para cada personagem com descrição (os que já têm, ficam)."""
    ger = imagens.GeradorImagens(motor_img, semente, r.pasta, r)
    ger.verificar()
    feitos = []
    for p in r.personagens.values():
        if not p.descricao:
            log(f"   {p.nome}: sem descrição, pulei")
            continue
        antes = ger.referencia_de(p)
        if antes and not refazer:
            log(f"   {p.nome}: já tem referência ({antes.name})")
            continue
        log(f"   {p.nome}: gerando retrato de referência...")
        feitos.append(ger.gerar_referencia(p, refazer=True))
        util.verificar()
    for a in ger.avisos:
        log("   AVISO: " + a)
    return feitos


def gerar_cena(r, idx: int, trabalho: Path, motor_img="auto", semente=7, rapido=True,
               movimento_ia=False, log=print) -> Path:
    """Prévia de UMA cena (1..n): só a imagem — e o movimento por IA, se pedido. Usa e alimenta o mesmo cache."""
    if not 1 <= idx <= len(r.cenas):
        raise ValueError(f"Cena {idx} não existe (o roteiro tem {len(r.cenas)}).")
    trabalho.mkdir(parents=True, exist_ok=True)
    w, h = _tamanho(r, rapido)
    visuais, _, _ = preparar_visuais(r, trabalho, w, h, motor_img, semente, rapido, movimento_ia, log, so={idx})
    return visuais[idx - 1]


def construir(r: rot.Roteiro, saida: Path, motor_voz="auto", motor_img="auto",
              rapido=False, semente=7, trabalho: Path | None = None, log=print,
              trabalhadores: int | None = None, codificacao="rapida", movimento_ia=True):
    """Executa o pipeline completo. `log` recebe as mensagens de progresso."""
    util.exigir_ffmpeg()
    validar_projeto(r)

    w, h = rot.FORMATOS[r.formato]
    fps = r.fps
    if rapido:  # prévia: 1/3 da resolução e menos quadros
        w, h, fps = (w // 3) // 2 * 2, (h // 3) // 2 * 2, min(fps, 15)

    trabalho = trabalho or saida.with_name(saida.stem + "_trabalho")
    trabalho.mkdir(parents=True, exist_ok=True)
    n = len(r.cenas)

    # 1. vozes ---------------------------------------------------------------
    log("[1/5] Gerando as vozes (dublagem)...")
    narracoes, usados = [], set()
    for i, c in enumerate(r.cenas, 1):
        if c.narracao_audio:                               # gravação do usuário: sem voz sintética nesta cena
            from . import transcricao
            arq, texto = transcricao.preparar_gravacao(r, i, c, trabalho, log)
            if texto and not c.narracao:
                r.cenas[i - 1] = dataclasses.replace(c, narracao=texto)
            elif not texto and r.legendas:
                log(f"   AVISO: cena {i}: gravação sem texto, então sem legenda (escreva a 'narracao' ou ligue gravacao: {{whisper: true}}).")
            narracoes.append(arq)
            log(f"   cena {i}: gravação própria ({c.narracao_audio}); voz, emoção e velocidade do roteiro não se aplicam")
            continue
        falas = c.falas_efetivas()
        if not falas:
            narracoes.append(None)
            continue
        base = trabalho / f"voz_{i:02d}_{voz.chave_cena(r, falas, motor_voz)}"
        arq, motores = voz.sintetizar_cena(r, falas, base, motor_voz)
        usados |= motores
        narracoes.append(arq)
        if len(falas) > 1:
            log(f"   cena {i}: {len(falas)} falas")
    if "silencio" in usados:
        log("   AVISO: nenhum motor de voz disponível; o vídeo saiu SEM fala. "
            "Instale o edge-tts (pip install edge-tts) e rode com internet.")
    elif "espeak" in usados and motor_voz == "auto":
        log("   AVISO: edge-tts indisponível; usei o eSpeak (voz robótica).")

    # 2. linha do tempo --------------------------------------------------------
    def nominal(i):  # transição que ENTRA na cena i (antes de limitar pela duração)
        nome = r.cenas[i].transicao or r.transicao
        return transicoes.DURACAO_CORTE if nome == "corte" else r.transicao_duracao

    inicios, duracoes, leads, dfalas = [], [], [], []
    t = 0.0
    for i, (c, arq) in enumerate(zip(r.cenas, narracoes)):
        d_in = nominal(i) if i > 0 else 0.0
        d_out = nominal(i + 1) if i + 1 < n else 0.0
        if arq is not None:
            dfala = util.duracao(arq)
            lead = max(LEAD, d_in / 2 + 0.1)
            pausa = c.pausa if c.pausa is not None else r.pausa
            pausa = max(pausa, d_out / 2 + 0.1)
            if i == n - 1:
                pausa += 1.2   # sobra para a música "respirar" no final
            dur = lead + dfala + pausa
        else:
            dfala, lead = 0.0, 0.0
            if c.duracao:
                dur = c.duracao
            elif c.video:
                dur = animacao.trecho_video(r.pasta / c.video, c.corte, c.velocidade_video)
            else:
                dur = 3.0
        inicios.append(t)
        duracoes.append(dur)
        leads.append(lead)
        dfalas.append(dfala)
        t += dur
    total = t
    plano = video.planejar_transicoes(r, duracoes)
    margens = video.margens_dos_clipes(plano)

    # 3. mídia visual -------------------------------------------------------------
    util.verificar()
    log("[2/5] Criando as imagens das cenas...")
    visuais, ia_ajuste, extras = preparar_visuais(r, trabalho, w, h, motor_img, semente, rapido, movimento_ia, log)

    # 4. clipes + trilha ---------------------------------------------------------
    util.verificar()
    log("[3/5] Animando as cenas...")
    clipes, tarefas = [], []
    for i, (c, fonte) in enumerate(zip(r.cenas, visuais), 1):
        antes, depois = margens[i - 1]
        dur_clipe = duracoes[i - 1] + antes + depois
        por_ia = i in ia_ajuste
        por_banco = bool(c.busca) and not c.video and not c.imagem and fonte.suffix.lower() in rot.EXT_VIDEO
        ajuste = r.video_ia.get("ajuste", "congelar") if por_ia else "vai_e_volta" if por_banco else "congelar"
        veloc = movimento.velocidade_para(ajuste, ia_ajuste[i], dur_clipe) if por_ia else c.velocidade_video
        fontes = [fonte] + extras.get(i, [])
        cortes, avisos_c = None, []
        if len(fontes) > 1:             # onde trocar de imagem: nos limites da fala (veja planos.py)
            pal = (voz.palavras_da_fala(narracoes[i - 1], c.texto_falado, dfalas[i - 1])
                   if narracoes[i - 1] is not None else [])
            cortes, avisos_c = planos_mod.cortes(pal, len(fontes) - 1, leads[i - 1], antes, dur_clipe, c.planos_em)
        chave = util.hash_curto(fonte.name, fonte.stat().st_size, f"{dur_clipe:.3f}", fps, w, h,
                                repr(c.camera), c.corte, veloc, ajuste, i if c.camera is None else 0,
                                [(f.name, f.stat().st_size) for f in fontes[1:]], [round(x, 2) for x in cortes or []])
        destino = trabalho / f"clipe_{i:02d}_{chave}.mp4"
        if not destino.exists() and len(fontes) > 1:
            for a in avisos_c:
                log(f"   AVISO: cena {i}: {a}")
            tarefas.append(dict(tipo="planos", fontes=[str(f) for f in fontes], destino=str(destino), dur=dur_clipe,
                                fps=fps, w=w, h=h, camera=c.camera, idx=i, cortes=cortes))
        elif not destino.exists():
            tarefas.append(dict(tipo="video" if (c.video or por_ia or por_banco) else "imagem", fonte=str(fonte),
                                destino=str(destino), corte=None if por_ia else c.corte, velocidade=veloc,
                                dur=dur_clipe, fps=fps, w=w, h=h, camera=c.camera, idx=i, ajuste=ajuste))
        clipes.append(destino)
    if len(tarefas) < n:
        log(f"   {n - len(tarefas)} cena(s) já estavam prontas (cache)")
    animacao.renderizar_todos(
        tarefas, lambda t, k, tot: log(f"   clipe {k}/{tot} pronto (cena {t['idx']})"),
        trabalhadores)

    util.verificar()
    log("[4/5] Compondo trilha: voz + efeitos + música + legendas...")
    vozes_arr = [(inicios[i] + leads[i], audio.carregar(arq))
                 for i, arq in enumerate(narracoes) if arq is not None]
    efeitos = []
    for i, c in enumerate(r.cenas):
        for e in c.efeitos:
            efeitos.append((inicios[i] + e.em, e.nome, e.volume))
        if r.sfx_transicao and plano[i] and plano[i][2] != "corte":
            efeitos.append((max(0.0, inicios[i] - 0.5), r.sfx_transicao, 0.8))

    segmentos, humor = [], r.musica_humor
    for i, c in enumerate(r.cenas):
        if c.musica is not None:
            humor = c.musica
        segmentos.append((inicios[i], inicios[i] + duracoes[i], humor))
    audios_extra, camadas = resolver_trilhas(r, inicios, total, w, h, fps)
    ambientes, amb = [], r.ambiente
    for i, c in enumerate(r.cenas):
        if c.ambiente is not None:
            amb = c.ambiente
        ambientes.append((inicios[i], inicios[i] + duracoes[i], amb))
    if any(a[2] for a in ambientes):
        log("   sons ambientes: " + ", ".join(sorted({a[2] for a in ambientes if a[2]})))
    partes = audio.mixar_partes(total, vozes_arr, efeitos, segmentos, r.musica_volume, semente,
                                extras=audios_extra, ambientes=ambientes, mix=r.mixagem, sons=r.sons)
    trilha = audio.somar_partes(partes)
    trilha_wav = trabalho / "trilha.wav"
    audio.salvar_wav(trilha_wav, trilha)
    medida = audio.medir_mixagem(partes, trilha)
    lufs = util.volume_integrado(trilha_wav)
    avisos_mix = []
    if r.loudness is not None and lufs is not None:
        trilha, ganho, pelo_pico = audio.ajustar_volume(trilha, lufs, r.loudness)
        if ganho:
            audio.salvar_wav(trilha_wav, trilha)
            novo = util.volume_integrado(trilha_wav)
            log(f"   Volume geral ajustado em {ganho:+.1f} dB: {lufs:.1f} -> "
                f"{novo if novo is not None else lufs + ganho:.1f} LUFS (alvo {r.loudness:g})")
            lufs, medida["final"] = novo if novo is not None else lufs + ganho, audio.nivel(trilha)
        if pelo_pico:
            avisos_mix.append(f"o alvo de {r.loudness:g} LUFS não foi alcançado: o pico chegou a -1 dBFS "
                              "(sem compressor, subir mais estouraria). Baixe a música/efeitos de pico ou aceite um volume menor.")
    log("   " + audio.texto_mixagem(medida, lufs))
    avisos_mix += audio.avisos_de_mixagem(medida, lufs)
    for aviso in avisos_mix:
        log("   AVISO de mixagem: " + aviso)

    falas, textos = [], []
    for i, c in enumerate(r.cenas):
        fim_cena = inicios[i] + duracoes[i]
        if narracoes[i] is not None:
            rel = voz.palavras_da_fala(narracoes[i], c.texto_falado, dfalas[i])
            ini = inicios[i] + leads[i]
            falas.append(([(ini + a, ini + b, p) for a, b, p in rel], fim_cena))
        for tx in c.textos:
            t0 = inicios[i] + tx.em
            t1 = t0 + tx.duracao if tx.duracao else fim_cena - 0.15
            textos.append((t0, min(t1, fim_cena), tx))

    arq_leg = None
    if (r.legendas and falas) or textos:
        arq_leg = trabalho / "legendas.ass"
        cfg = legendas.CfgLegenda(r.legenda_estilo, r.legenda_cor, r.legenda_posicao, r.legenda_margem)
        legendas.escrever(arq_leg, w, h, cfg, falas, textos, legendas_ativas=r.legendas)

    # 5. render final --------------------------------------------------------------
    util.verificar()
    log("[5/5] Renderizando o MP4 final...")
    saida.parent.mkdir(parents=True, exist_ok=True)
    video.montar(clipes, plano, inicios, trilha_wav, arq_leg, saida, total, trabalho,
                 crf=26 if rapido else 20, camadas=camadas, largura=w, fps=fps,
                 preset=CODIFICACAO["rapida" if rapido else codificacao])
    log(f"\nPronto! {saida}  ({total:.1f}s, {w}x{h}, {fps}fps)")
    return dict(saida=saida, duracao=total, largura=w, altura=h, fps=fps,
                inicios=inicios, duracoes=duracoes, trabalho=trabalho, imagens=visuais,
                mixagem=dict(medida, lufs=lufs, avisos=avisos_mix))


def _publicacao(r, res, capitulos: bool, miniatura: bool, log=print):
    """Itens de publicação ao lado do vídeo: capítulos (com os tempos reais) e miniatura."""
    from . import publicar
    saida = Path(res["saida"])
    if capitulos:
        lista, avisos = publicar.capitulos(r.cenas, res["inicios"], res["duracao"])
        for av in avisos:
            log(f"AVISO (capítulos): {av}")
        if lista:
            arq = saida.with_name(saida.stem + "_capitulos.txt")
            arq.write_text(publicar.texto_capitulos(lista, res["duracao"]), encoding="utf-8")
            log(f"Capítulos: {arq} ({len(lista)})")
    if miniatura:
        cfg = r.miniatura or {}
        n = cfg.get("cena", 1)
        if n > len(r.cenas):
            raise ValueError(f"miniatura.cena = {n}, mas o roteiro só tem {len(r.cenas)} cenas.")
        origem = res["imagens"][n - 1]
        if origem is None:
            raise ValueError(f"A cena {n} não tem imagem para a miniatura; escolha outra em `miniatura: {{cena: N}}`.")
        arq = publicar.miniatura(Path(origem), cfg.get("titulo") or r.titulo, saida.with_name(saida.stem + "_miniatura.jpg"))
        log(f"Miniatura: {arq} ({arq.stat().st_size // 1024} KB). Confira: a imagem de uma cena nem sempre serve de capa.")


def _listas():
    print("Plataformas (preset):", ", ".join(rot.PLATAFORMAS))
    print("Transições:", ", ".join(transicoes.TRANSICOES))
    print("Câmera (preset):", ", ".join(animacao.PRESETS), "| easing:", ", ".join(animacao.EASINGS))
    print("Estilos de legenda:", ", ".join(rot.ESTILOS_LEGENDA))
    print("Animações de texto:", ", ".join(rot.ANIMACOES_TEXTO))
    print("Efeitos (sfx):", ", ".join(sorted(audio.EFEITOS)))
    print("Ambientes:", ", ".join(sorted(audio.AMBIENTES)))
    print("Músicas (humor):", ", ".join(audio.humores_disponiveis()))


def _transcricao(a) -> int:
    """--transcrever e --legendar: Whisper local sobre a fala de um arquivo."""
    from . import transcricao
    try:
        cfg = legendas.CfgLegenda(a.estilo_legenda, a.cor_legenda, a.posicao_legenda)
        legendas._cor(cfg.cor)                                # valida #RRGGBB antes de gastar tempo no Whisper
        if a.legendar:
            saida = transcricao.legendar_video(a.legendar, a.saida, a.idioma_audio, a.modelo_whisper, cfg)
            print(f"Vídeo legendado: {saida}\nConfira a legenda: o reconhecimento erra nomes próprios e trechos com ruído.")
            return 0
        arq = Path(a.transcrever)
        destino = Path(a.saida) if a.saida else arq.with_suffix(".srt")
        if destino.suffix.lower() not in transcricao.SAIDAS:
            raise ValueError(f"Formato de saída não suportado: '{destino.suffix}'. Use {', '.join(transcricao.SAIDAS)}.")
        palavras = transcricao.transcrever(arq, a.idioma_audio, a.modelo_whisper)
        transcricao.escrever(palavras, destino, cfg=cfg)
        print(f"{len(palavras)} palavras reconhecidas -> {destino}\nConfira o texto: o reconhecimento erra nomes próprios e trechos com ruído.")
        return 0
    except util.Cancelado as e:
        print(f"{e}", file=sys.stderr)
        return 130
    except ValueError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1


def _tratar_audio(a) -> int:
    """--tratar-audio: limpeza de voz embutida; mede antes e depois."""
    from . import tratamento
    origem = Path(a.tratar_audio)
    destino = Path(a.saida) if a.saida else origem.with_name(origem.stem + "_tratado.wav")
    try:
        if destino.suffix.lower() != ".wav":
            raise ValueError(f"A saída do tratamento é um .wav (recebi '{destino.suffix}').")
        if destino.resolve() == origem.resolve():
            raise ValueError("A saída não pode ser o próprio arquivo de entrada.")
        rel = tratamento.tratar_arquivo(origem, destino, a.nivel_tratamento)
    except util.Cancelado as e:
        print(f"{e}", file=sys.stderr)
        return 130
    except (ValueError, RuntimeError) as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    print(tratamento.texto(rel) + f"\nGravado em {destino}\nOuça antes de usar: o programa mede, mas não ouve.")
    return 0


def _importar(a) -> int:
    from . import livro
    try:
        texto = livro.ler_texto(a.importar)
        caps = livro.detectar_capitulos(texto, desfazer_hifen=Path(a.importar).suffix.lower() == ".pdf")
        if a.listar_capitulos:
            for c in caps:
                print(f"{c.indice:>3}  {c.palavras:>6} palavras  {c.titulo}")
            return 0
        desc = {}
        for item in a.personagem or []:
            nome, _, d = item.partition("=")
            if not nome.strip() or not d.strip():
                raise ValueError(f"Use --personagem NOME=DESCRIÇÃO (recebi “{item}”).")
            desc[nome.strip()] = d.strip()
        res = livro.montar_roteiro(texto, a.capitulo, a.palavras, a.estilo or "", None, a.plataforma, desc,
                                   desfazer_hifen=Path(a.importar).suffix.lower() == ".pdf")
    except ValueError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    import yaml
    src = Path(a.importar)
    saida = Path(a.saida) if a.saida else src.with_name(f"{src.stem}_{_slug(res.dados['titulo'])}.yaml")
    if saida.suffix.lower() not in (".yaml", ".yml"):
        saida = saida.with_suffix(".yaml")
    saida.write_text(yaml.safe_dump(res.dados, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8")
    sb = saida.with_name(saida.stem + "_storyboard.md")
    sb.write_text(res.storyboard, encoding="utf-8")
    m, s = divmod(int(res.duracao), 60)
    print(f"{res.cenas} cenas, ~{m}:{s:02d} de vídeo")
    if res.personagens:
        print("personagens detectados:", ", ".join(res.personagens),
              "(descreva a aparência com --personagem ou em `personagens:` do YAML)")
    print(f"roteiro:    {saida}\nstoryboard: {sb}\nRevise no editor: python -m videoia --interface {saida}")
    return 0


def _gravar_yaml(dados: dict, saida: Path):
    import yaml
    if saida.suffix.lower() not in (".yaml", ".yml"):
        saida = saida.with_suffix(".yaml")
    saida.write_text(yaml.safe_dump(dados, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8")
    return saida


def _tema(a) -> int:
    """--tema: o modelo de texto escreve o roteiro; você revisa no editor e gera o vídeo."""
    from . import llm
    try:
        dados = llm.gerar_roteiro(a.tema, a.cenas, a.idioma, a.estilo or "", a.plataforma, a.banco)
        for item in a.personagem or []:
            nome, _, d = item.partition("=")
            if not nome.strip() or not d.strip():
                raise ValueError(f"Use --personagem NOME=DESCRIÇÃO (recebi “{item}”).")
            dados.setdefault("personagens", {})[nome.strip()] = {"descricao": d.strip()}
        saida = _gravar_yaml(dados, Path(a.saida) if a.saida else Path(_slug(dados["titulo"]) + ".yaml"))
        rot.carregar(saida)                      # o que o modelo escreveu precisa ser um roteiro válido
        extra = ""
        if a.metadados:
            m = llm.metadados(dados, a.idioma, a.plataforma)
            pub = saida.with_name(saida.stem + "_publicar.txt")
            pub.write_text(llm.texto_metadados(m), encoding="utf-8")
            extra = f"\ntexto de publicação: {pub}"
    except ValueError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    print(f"{len(dados['cenas'])} cenas escritas pelo modelo de texto: {saida}{extra}\n"
          f"Revise (o modelo pode errar fatos) no editor: python -m videoia --interface {saida}\n"
          f"Depois gere o vídeo: python -m videoia {saida}")
    return 0


def _historia(a) -> int:
    """--historia: o modelo escreve um episódio longo em atos (ficha dos personagens + um ato por chamada)."""
    from . import historia, llm
    try:
        total, atos = historia.planejar(a.minutos)
        print(f"Planejando ~{total} cenas em até {atos} atos (1 chamada para a ficha + 1 por ato; cada cena vira uma imagem).")
        saida = Path(a.saida) if a.saida else None

        def guardar(dados, feitos, n):
            nonlocal saida
            saida = _gravar_yaml(dados, saida or Path(_slug(dados["titulo"]) + ".yaml"))
            print(f"  ato {feitos}/{n} escrito ({len(dados['cenas'])} cenas até aqui)")

        import yaml
        anterior = None
        if a.serie:
            arq_ant = Path(a.serie)
            if not arq_ant.is_file():
                raise ValueError(f"Roteiro anterior não encontrado: {arq_ant}")
            anterior = yaml.safe_load(arq_ant.read_text(encoding="utf-8"))
        dados = historia.gerar_historia(a.historia, a.minutos, a.estilo or ("" if anterior else "anime"), a.idioma,
                                        a.plataforma or "youtube", ao_ato=guardar, anterior=anterior)
        for item in a.personagem or []:
            nome, _, d = item.partition("=")
            if not nome.strip() or not d.strip():
                raise ValueError(f"Use --personagem NOME=DESCRIÇÃO (recebi “{item}”).")
            dados.setdefault("personagens", {})[nome.strip()] = {"descricao": d.strip()}
        saida = _gravar_yaml(dados, saida)
        rot.carregar(saida)
        extra = ""
        if a.metadados:
            m = llm.metadados(dados, a.idioma, a.plataforma or "youtube")
            pub = saida.with_name(saida.stem + "_publicar.txt")
            pub.write_text(llm.texto_metadados(m), encoding="utf-8")
            extra = f"\ntexto de publicação: {pub}"
    except ValueError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    except RuntimeError as e:
        print(f"ERRO: {e}" + ("\nO que já foi escrito ficou em " + str(saida) if saida and saida.exists() else ""), file=sys.stderr)
        return 1
    print(f"{len(dados['cenas'])} cenas em {saida}{extra}\n"
          f"Leia a história (o modelo inventa e repete): python -m videoia --interface {saida}\n"
          f"Conte o que vai gerar: python -m videoia {saida} --estimar\n"
          f"Retratos fixos dos personagens: python -m videoia {saida} --referencias")
    return 0


def _so_metadados(a) -> int:
    """roteiro.yaml --metadados: título, descrição e hashtags para publicar."""
    import yaml
    from . import llm
    try:
        dados = yaml.safe_load(Path(a.roteiro).read_text(encoding="utf-8")) or {}
        m = llm.metadados(dados, a.idioma, a.plataforma)
        pub = Path(a.roteiro).with_name(Path(a.roteiro).stem + "_publicar.txt")
        pub.write_text(llm.texto_metadados(m), encoding="utf-8")
    except (ValueError, OSError, yaml.YAMLError) as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    print(llm.texto_metadados(m) + f"(gravado em {pub})")
    return 0


LOTE_CAMPOS = {"roteiro", "saida", "plataforma", "rapido", "imagens", "voz_motor", "semente",
               "sem_legendas", "sem_movimento_ia"}
LOTE_MAX = 100


def ler_lote(caminho) -> list[dict]:
    """Lista de tarefas de um .json, .yaml ou .jsonl (uma tarefa por linha). Texto = caminho do roteiro."""
    import json
    import yaml
    arq = Path(caminho)
    if not arq.is_file():
        raise FileNotFoundError(f"Lote não encontrado: {arq}")
    if arq.stat().st_size > 1024 * 1024:
        raise ValueError("O arquivo de lote passa de 1 MiB.")
    txt = arq.read_text(encoding="utf-8")
    try:
        bruto = ([json.loads(l) for l in txt.splitlines() if l.strip()] if arq.suffix.lower() == ".jsonl"
                 else yaml.safe_load(txt))
    except (ValueError, yaml.YAMLError) as e:
        raise ValueError(f"Lote ilegível ({arq.name}): {e}") from None
    if isinstance(bruto, dict):
        bruto = bruto.get("tarefas")
    if not isinstance(bruto, list) or not bruto:
        raise ValueError("O lote deve ser uma lista de tarefas (ou {tarefas: [...]}) com pelo menos uma.")
    if len(bruto) > LOTE_MAX:
        raise ValueError(f"O lote tem {len(bruto)} tarefas; o máximo é {LOTE_MAX}.")
    tarefas = []
    for i, t in enumerate(bruto, 1):
        if isinstance(t, str):
            t = {"roteiro": t}
        if not isinstance(t, dict) or not t.get("roteiro"):
            raise ValueError(f"Tarefa {i}: informe o `roteiro` (arquivo .yaml).")
        extra = set(t) - LOTE_CAMPOS
        if extra:
            raise ValueError(f"Tarefa {i}: campo desconhecido “{sorted(extra)[0]}”. Use: {', '.join(sorted(LOTE_CAMPOS))}.")
        t = dict(t)
        t["roteiro"] = str((arq.parent / str(t["roteiro"])).expanduser())
        if t.get("saida"):
            t["saida"] = str((arq.parent / str(t["saida"])).expanduser())
        tarefas.append(t)
    return tarefas


def rodar_lote(caminho, padroes: dict | None = None, log=print) -> dict:
    """Gera vários vídeos em sequência. `padroes` = opções da linha de comando; cada tarefa as sobrepõe.

    Tudo é validado ANTES da primeira geração (um erro de digitação na tarefa 9 não custa 8 vídeos).
    Uma falha de execução não interrompe as outras; o resumo diz o que deu certo."""
    padroes = dict(padroes or {})
    tarefas = ler_lote(caminho)
    roteiros = []
    for i, t in enumerate(tarefas, 1):
        try:
            r = rot.carregar(t["roteiro"], {"plataforma": t.get("plataforma", padroes.get("plataforma"))})
            validar_projeto(r)
        except (ValueError, FileNotFoundError) as e:
            raise ValueError(f"Tarefa {i} ({Path(t['roteiro']).name}): {e}") from None
        roteiros.append(r)
    resumo = dict(total=len(tarefas), ok=0, falhas=0, tarefas=[])
    usados: set = set()
    for i, (t, r) in enumerate(zip(tarefas, roteiros), 1):
        op = {**padroes, **{k: v for k, v in t.items() if k not in ("roteiro", "saida")}}
        saida = Path(t["saida"]) if t.get("saida") else Path(_slug(r.titulo) + ".mp4")
        base, n = saida, 2
        while str(saida.resolve()) in usados:             # dois roteiros com o mesmo título não se sobrescrevem
            saida, n = base.with_name(f"{base.stem}_{n}{base.suffix}"), n + 1
        usados.add(str(saida.resolve()))
        item = dict(indice=i, roteiro=t["roteiro"], saida=str(saida), status="ok", erro=None)
        log(f"\n=== Lote {i}/{len(tarefas)}: {Path(t['roteiro']).name} ===")
        try:
            if op.get("sem_legendas"):
                r.legendas = False
            construir(r, saida, op.get("voz_motor", "auto"), op.get("imagens", "auto"), bool(op.get("rapido")),
                      int(op.get("semente", 7)), None, log=log, codificacao=op.get("codificacao", "rapida"),
                      movimento_ia=not op.get("sem_movimento_ia"))
            resumo["ok"] += 1
        except util.Cancelado:
            item.update(status="cancelado", erro="cancelado")
            resumo["tarefas"].append(item)
            resumo["falhas"] += 1
            break
        except (ValueError, FileNotFoundError, RuntimeError) as e:
            item.update(status="falhou", erro=str(e)[:500])
            resumo["falhas"] += 1
            log(f"   FALHOU: {e}")
        resumo["tarefas"].append(item)
    return resumo


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="videoia",
        description="Cria vídeos completos (imagens por IA, dublagem, música e efeitos) a partir de um roteiro YAML.",
    )
    p.add_argument("roteiro", nargs="?", help="arquivo .yaml com o roteiro")
    p.add_argument("-o", "--saida", help="arquivo MP4 de saída (padrão: <titulo>.mp4)")
    p.add_argument("--plataforma", choices=list(rot.PLATAFORMAS),
                   help="preset de plataforma (formato, fps, legendas, transição)")
    p.add_argument("--voz-motor", default="auto", choices=voz.MOTORES, help="motor de dublagem")
    p.add_argument("--imagens", default="auto", choices=imagens.MOTORES, help="motor de imagens")
    p.add_argument("--rapido", action="store_true", help="prévia em baixa resolução")
    p.add_argument("--sem-legendas", action="store_true")
    p.add_argument("--estimar", action="store_true",
                   help="só conta quantas imagens/vídeos por IA seriam gerados (e quantos já estão prontos)")
    p.add_argument("--referencias", action="store_true",
                   help="gera o retrato de referência de cada personagem em personagens/<nome>.png e sai")
    p.add_argument("--refazer", action="store_true", help="com --referencias: refaz também os que já existem")
    p.add_argument("--sem-movimento-ia", action="store_true",
                   help="não anima as imagens por IA (usa a câmera virtual): rápido e sem custo")
    p.add_argument("--semente", type=int, default=7, help="muda o resultado das imagens/música")
    p.add_argument("--codificacao", choices=list(CODIFICACAO), default="rapida",
                   help="rapida (padrão), equilibrada ou melhor: mais lenta = arquivo menor com a mesma qualidade")
    p.add_argument("--paralelo", type=int, metavar="N", help="cenas animadas ao mesmo tempo (padrão: núcleos do PC, até 4; 1 = uma por vez)")
    p.add_argument("--trabalho", help="pasta de arquivos intermediários (cache)")
    p.add_argument("--interface", action="store_true", help="abre o editor visual no navegador")
    p.add_argument("--porta", type=int, default=8765, help="porta da interface (padrão 8765)")
    p.add_argument("--listar-vozes", action="store_true", help="lista vozes pt do edge-tts")
    p.add_argument("--instalar-voz", action="store_true",
                   help="baixa uma vez o modelo de voz offline Kokoro (~120 MB, pt-BR); precisa de: pip install kokoro-onnx")
    p.add_argument("--instalar-ffmpeg", action="store_true",
                   help="baixa um FFmpeg estático (FFmpeg-Builds, com libx264/AAC) para ~/.videoia/ffmpeg, confere o SHA-256 e testa; "
                        "use --refazer para baixar de novo")
    p.add_argument("--diagnostico", action="store_true",
                   help="confere FFmpeg, pacotes, vozes e os serviços configurados (chaves, ComfyUI, banco, modelo de texto) "
                        "sem gerar nada; com um roteiro, confere também o que ele usa")
    p.add_argument("--teste-real", action="store_true",
                   help="gera UMA cena de verdade (a 1ª do roteiro, ou uma de exemplo) com os seus serviços de imagem, voz e banco "
                        "e entrega o MP4, um quadro e um relatório em teste_real/; pode gastar créditos (pergunta antes)")
    p.add_argument("--validar-workflow", metavar="ARQUIVO.json",
                   help="confere um workflow do ComfyUI (formato da API, marcadores {{...}} e, com o ComfyUI ligado, nós, modelos e "
                        "saída) sem gerar nada")
    p.add_argument("--tipo-workflow", choices=["imagem", "video"], default="imagem",
                   help="com --validar-workflow: workflow de imagem (padrão) ou de vídeo (imagem→vídeo)")
    p.add_argument("--sim", action="store_true", help="com --teste-real: não pergunta antes de gerar")
    p.add_argument("--listar-efeitos", "--listar", action="store_true",
                   help="lista efeitos, músicas, transições, câmeras e presets")
    gw = p.add_argument_group("transcrição local com Whisper (opcional: pip install faster-whisper)")
    gw.add_argument("--transcrever", metavar="ARQUIVO",
                    help="transcreve a fala de um áudio ou vídeo e grava a legenda: .srt (padrão), .ass, .json (palavra a palavra) "
                         "ou .txt, conforme a extensão de -o")
    gw.add_argument("--legendar", metavar="VIDEO",
                    help="transcreve a fala do vídeo e grava a legenda animada nele (padrão: <video>_legendado.mp4)")
    gw.add_argument("--idioma-audio", default="pt", metavar="COD",
                    help="idioma falado, em código curto: pt, en, es… ou auto para detectar (padrão pt)")
    gw.add_argument("--modelo-whisper", default="small", metavar="NOME",
                    help="tiny, base, small (padrão), medium ou large-v3: maior acerta mais e é mais lento; baixado na 1ª vez")
    gw.add_argument("--estilo-legenda", choices=list(rot.ESTILOS_LEGENDA), default="destaque",
                    help="com --legendar (e .ass): classico, destaque (padrão) ou pop")
    gw.add_argument("--cor-legenda", default="#FFD400", metavar="#RRGGBB", help="cor do destaque da legenda")
    gw.add_argument("--posicao-legenda", choices=["baixo", "centro", "topo"], default="baixo")
    gt = p.add_argument_group("tratamento de voz embutido (sem programa externo)")
    gt.add_argument("--tratar-audio", metavar="ARQUIVO",
                    help="limpa uma gravação de voz (tira graves e zumbido, reduz o ruído constante, nivela o volume) e grava um .wav "
                         "(padrão: <arquivo>_tratado.wav; -o escolhe o destino); mostra as medidas de antes e depois")
    gt.add_argument("--nivel-tratamento", choices=["suave", "medio", "forte"], default="suave",
                    help="força do tratamento (padrão suave); forte limpa mais e arrisca deixar a voz artificial")
    g2 = p.add_argument_group("roteiro por modelo de texto, banco de mídia e lote")
    g2.add_argument("--tema", metavar="TEXTO", help="o modelo de texto escreve o roteiro YAML a partir do tema "
                    "(VIDEOIA_LLM_URL / VIDEOIA_LLM_KEY / VIDEOIA_LLM_MODELO; serve o Ollama local)")
    g2.add_argument("--cenas", type=int, default=6, help="com --tema: número de cenas (padrão 6)")
    g2.add_argument("--historia", metavar="PREMISSA", help="o modelo escreve um EPISÓDIO LONGO (vários atos, ficha fixa de personagens) "
                    "a partir da premissa; estilo visual em --estilo (anime, donghua ou um texto seu)")
    g2.add_argument("--serie", metavar="ANTERIOR.yaml", help="com --historia: continua um episódio já gerado (mantém os "
                    "personagens, o estilo e o resumo do que aconteceu; a premissa passa a ser o que acontece agora)")
    g2.add_argument("--minutos", type=float, default=10, help="com --historia: duração aproximada da narração (1 a 60; padrão 10)")
    g2.add_argument("--idioma", default="português do Brasil", help="idioma da narração e dos textos de publicação")
    g2.add_argument("--banco", choices=["pexels", "pixabay"],
                    help="com --tema: cada cena ganha `busca:` e o roteiro usa vídeos desse banco (chave em PEXELS_API_KEY / PIXABAY_API_KEY)")
    g2.add_argument("--capitulos", action="store_true",
                    help="depois de gerar o vídeo, grava <video>_capitulos.txt (cenas com `capitulo:`, tempos reais)")
    g2.add_argument("--miniatura", action="store_true",
                    help="depois de gerar o vídeo, grava <video>_miniatura.jpg (1280x720) com o título sobre uma imagem")
    g2.add_argument("--metadados", action="store_true",
                    help="escreve <roteiro>_publicar.txt (título, descrição e hashtags) com o modelo de texto")
    g2.add_argument("--lote", metavar="ARQUIVO", help="gera vários vídeos: .json/.yaml/.jsonl com a lista de roteiros "
                    "(as opções da linha de comando valem como padrão de cada tarefa)")
    g2.add_argument("--resumo", metavar="ARQUIVO", help="com --lote: grava o resumo em JSON")
    g = p.add_argument_group("importar livro (roteiro inteligente)")
    g.add_argument("--importar", metavar="ARQUIVO", help="livro/capítulo (.txt .md .docx .epub .pdf) -> roteiro YAML + storyboard")
    g.add_argument("--listar-capitulos", action="store_true", help="mostra os capítulos encontrados em --importar")
    g.add_argument("--capitulo", help="qual capítulo: 2, 2-4, 1,3 ou todos")
    g.add_argument("--palavras", type=int, default=45, help="palavras por cena (padrão 45, ~17 s de fala)")
    g.add_argument("--estilo", help="estilo visual acrescentado a todos os prompts")
    g.add_argument("--personagem", action="append", metavar="NOME=DESCRIÇÃO",
                   help="aparência fixa de um personagem, repetível (ex.: --personagem 'Marta=mulher jovem, casaco azul')")
    a = p.parse_args(argv)

    if a.instalar_ffmpeg:
        from . import ffmpeg_baixar
        try:
            ffmpeg_baixar.instalar(forcar=a.refazer)
            return 0
        except (RuntimeError, ValueError, OSError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            return 1
    if a.instalar_voz:
        from . import voz_baixar
        try:
            voz_baixar.instalar(forcar=a.refazer)
            return 0
        except (RuntimeError, ValueError, OSError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            return 1
    from . import ffmpeg_baixar
    ffmpeg_baixar.garantir_no_path()                 # usa o FFmpeg de ~/.videoia/ffmpeg se o sistema não tiver um
    if a.diagnostico:
        from . import diagnostico
        res = diagnostico.executar(a.roteiro)
        print(diagnostico.texto(res))
        return 1 if any(x.estado == diagnostico.FALHA for x in res) else 0
    if a.validar_workflow:
        from . import comfy_validar, diagnostico
        try:
            res = comfy_validar.executar(a.validar_workflow, a.tipo_workflow)
        except (ValueError, FileNotFoundError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            return 2
        print(diagnostico.texto(res, "Conferência do workflow do ComfyUI (nada foi executado nem gerado)"))
        return 1 if any(x.estado == diagnostico.FALHA for x in res) else 0
    if a.transcrever or a.legendar:
        return _transcricao(a)
    if a.tratar_audio:
        return _tratar_audio(a)
    if a.teste_real:
        from . import teste_real
        try:
            ver, pasta = teste_real.executar(a.roteiro, Path(a.saida) if a.saida else None, a.voz_motor, a.imagens, a.semente,
                                             a.rapido, not a.sem_movimento_ia, a.sim)
        except util.Cancelado as e:
            print(f"{e}", file=sys.stderr)
            return 130
        except (ValueError, FileNotFoundError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            return 2
        print("\n" + teste_real.texto(ver, pasta.resolve()))
        return 1 if any(v.estado == "falha" for v in ver) else 0
    if a.importar:
        return _importar(a)
    if a.historia:
        return _historia(a)
    if a.tema:
        return _tema(a)
    if a.lote:
        import json
        try:
            res = rodar_lote(a.lote, dict(plataforma=a.plataforma, voz_motor=a.voz_motor, imagens=a.imagens,
                                          rapido=a.rapido, semente=a.semente, sem_legendas=a.sem_legendas,
                                          sem_movimento_ia=a.sem_movimento_ia, codificacao=a.codificacao))
        except (ValueError, FileNotFoundError) as e:
            print(f"ERRO: {e}", file=sys.stderr)
            return 2
        texto = json.dumps(res, ensure_ascii=False, indent=2)
        if a.resumo:
            Path(a.resumo).write_text(texto, encoding="utf-8")
        print("\n" + texto)
        return 0 if res["falhas"] == 0 else 1
    if a.metadados and a.roteiro:
        return _so_metadados(a)
    if a.listar_vozes:
        vozes, online = voz.listar_vozes_pt()
        if not online:
            print("Sem internet: mostrando as vozes pt conhecidas (a lista completa "
                  "aparece quando houver conexão).", file=sys.stderr)
        for nome, genero in vozes:
            print(f"{nome}\t{genero}")
        return 0
    if a.listar_efeitos:
        _listas()
        return 0
    if a.interface:
        from . import servidor
        return servidor.iniciar(Path(a.roteiro) if a.roteiro else None, a.porta)
    if not a.roteiro:
        p.error("informe o arquivo de roteiro (ex.: python -m videoia exemplos/cafe.yaml)")

    try:
        r = rot.carregar(a.roteiro, {"plataforma": a.plataforma})
        if a.sem_legendas:
            r.legendas = False
        saida = Path(a.saida) if a.saida else Path(_slug(r.titulo) + ".mp4")
        if a.estimar:
            print(texto_estimativa(estimar(r, saida, Path(a.trabalho) if a.trabalho else None, a.imagens,
                                           a.semente, a.rapido, not a.sem_movimento_ia)))
            return 0
        if a.referencias:
            print("Gerando os retratos de referência...")
            feitos = gerar_referencias(r, a.imagens, a.semente, a.refazer, print)
            print(f"{len(feitos)} retrato(s) gerado(s) em {r.pasta / 'personagens'}. "
                  "Confira as imagens; apague e rode de novo as que não ficaram boas.")
            return 0
        res = construir(r, saida, a.voz_motor, a.imagens, a.rapido, a.semente,
                        Path(a.trabalho) if a.trabalho else None, trabalhadores=a.paralelo, codificacao=a.codificacao,
                        movimento_ia=not a.sem_movimento_ia)
        if a.capitulos or a.miniatura:
            _publicacao(r, res, a.capitulos, a.miniatura)
    except (ValueError, FileNotFoundError) as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    except util.Cancelado:
        print("Cancelado.", file=sys.stderr)
        return 130
    except RuntimeError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    return 0
