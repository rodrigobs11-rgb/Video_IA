"""`--diagnostico`: confere o computador e os serviços configurados, sem gastar créditos.

Cada verificação devolve um estado: ok, aviso (funciona, mas vale olhar), falha (vai quebrar) ou
pulado (opcional e não configurado). Chaves nunca são mostradas. Nada é gerado: só consultas de leitura
(lista de modelos, uma busca de 1 resultado no banco, estado do ComfyUI...).
"""
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

OK, AVISO, FALHA, PULADO = "ok", "aviso", "falha", "pulado"
MARCA = {OK: "[ OK  ]", AVISO: "[AVISO]", FALHA: "[FALHA]", PULADO: "[  -  ]"}
TEMPO = 8


@dataclass
class Resultado:
    nome: str
    estado: str
    detalhe: str = ""


def _get(url, cabecalhos=None, tempo=TEMPO, params=None):
    import requests
    return requests.get(url, headers=cabecalhos or {}, timeout=tempo, params=params)


def _rede(e) -> str:
    return type(e).__name__


# ---------------------------------------------------------------- computador
def _pacotes():
    falta, opc = [], []
    for mod, pip, obrig in (("yaml", "pyyaml", True), ("numpy", "numpy", True), ("PIL", "pillow", True),
                            ("requests", "requests", True), ("scipy", "scipy", True), ("edge_tts", "edge-tts", False)):
        try:
            importlib.import_module(mod)
        except Exception:
            (falta if obrig else opc).append(pip)
    if falta:
        return Resultado("Pacotes Python", FALHA, f"faltam: {', '.join(falta)} (pip install -r requirements.txt)")
    if opc:
        return Resultado("Pacotes Python", AVISO, f"sem {', '.join(opc)}: a voz grátis edge-tts não funciona")
    return Resultado("Pacotes Python", OK, f"Python {sys.version.split()[0]}")


def _ffmpeg():
    exe, probe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not exe or not probe:
        return Resultado("FFmpeg", FALHA, "ffmpeg/ffprobe não encontrados (rode `videoia --instalar-ffmpeg` ou instale o FFmpeg: ffmpeg.org)")
    try:
        v = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True, timeout=15).stdout.splitlines()[0]
        enc = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError, IndexError) as e:
        return Resultado("FFmpeg", FALHA, f"não consegui rodar o ffmpeg ({_rede(e)})")
    falta = [n for n in ("libx264", "aac") if n not in enc]
    if falta:
        return Resultado("FFmpeg", FALHA, f"{v.split(' Copyright')[0]}: sem o codificador {', '.join(falta)} (MP4 não sai)")
    origem = ""
    try:
        from . import ffmpeg_baixar
        if Path(exe).resolve().parent == ffmpeg_baixar.pasta_padrao().resolve():
            origem = " [baixado do FFmpeg-Builds]"
    except OSError:
        pass
    return Resultado("FFmpeg", OK, v.split(" Copyright")[0] + origem)


def _pasta():
    try:
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
            (Path(d) / "t").write_bytes(b"x")
        livre = shutil.disk_usage(Path.cwd()).free / 1e9
    except OSError as e:
        return Resultado("Pasta de trabalho", FALHA, f"não consigo escrever em {Path.cwd()} ({_rede(e)})")
    if livre < 2:
        return Resultado("Pasta de trabalho", AVISO, f"só {livre:.1f} GB livres: vídeos e cache precisam de espaço")
    return Resultado("Pasta de trabalho", OK, f"{Path.cwd()} ({livre:.0f} GB livres)")


# ---------------------------------------------------------------- vozes
def _vozes():
    r = []
    if importlib.util.find_spec("edge_tts"):
        try:
            _get("https://speech.platform.bing.com", tempo=5)
            r.append(Resultado("Voz edge-tts", OK, "internet alcança o serviço de voz (a fala real só se testa gerando)"))
        except Exception as e:
            r.append(Resultado("Voz edge-tts", AVISO, f"sem acesso ao serviço ({_rede(e)}): use piper/espeak ou --voz-motor silencio"))
    else:
        r.append(Resultado("Voz edge-tts", AVISO, "pacote edge-tts não instalado"))
    from . import voz_baixar
    if voz_baixar.instalado():
        if voz_baixar.pacote_ok():
            r.append(Resultado("Voz kokoro (offline)", OK, "modelo instalado: o modo auto usa esta voz primeiro, sem internet"))
        else:
            r.append(Resultado("Voz kokoro (offline)", AVISO, "modelo instalado, mas falta o pacote: pip install kokoro-onnx"))
    else:
        r.append(Resultado("Voz kokoro (offline)", PULADO, "não instalado (opcional: pip install kokoro-onnx e `videoia --instalar-voz`)"))
    pip = shutil.which("piper")
    r.append(Resultado("Voz piper (offline)", OK if pip else PULADO, "encontrado" if pip else "não instalado (opcional)"))
    esp = shutil.which("espeak-ng") or shutil.which("espeak")
    r.append(Resultado("Voz espeak (offline)", OK if esp else PULADO, "encontrado" if esp else "não instalado (opcional: reserva robótica)"))
    return r


def _cheque_http(nome, url, cab=None, ok=(200,), recusa=(401, 403), dica_chave="", params=None):
    """GET simples: ok / chave recusada / serviço fora do ar. Devolve (resposta|None, Resultado|None)."""
    try:
        r = _get(url, cab, params=params)
    except Exception as e:
        return None, Resultado(nome, FALHA, f"sem conexão com {url} ({_rede(e)})")
    if r.status_code in recusa:
        return r, Resultado(nome, FALHA, f"chave recusada ({r.status_code}){'; confira ' + dica_chave if dica_chave else ''}")
    if r.status_code not in ok:
        return r, Resultado(nome, FALHA, f"{url} respondeu {r.status_code}")
    return r, None


def _llm():
    from . import llm
    if not any(os.environ.get(v) for v in ("VIDEOIA_LLM_URL", "VIDEOIA_LLM_KEY", "OPENAI_API_KEY")):
        return Resultado("Modelo de texto (--tema)", PULADO, "não configurado (VIDEOIA_LLM_URL / VIDEOIA_LLM_KEY; opcional)")
    try:
        url, chave, modelo = llm.configuracao()
    except ValueError as e:
        return Resultado("Modelo de texto (--tema)", FALHA, str(e))
    r, erro = _cheque_http("Modelo de texto (--tema)", url + "/models", {"Authorization": f"Bearer {chave}"} if chave else {},
                           dica_chave="VIDEOIA_LLM_KEY")
    if erro:
        return erro
    try:
        ids = [m.get("id") for m in r.json().get("data", [])]
    except (ValueError, AttributeError):
        ids = []
    if ids and modelo not in ids:
        return Resultado("Modelo de texto (--tema)", AVISO, f"serviço responde, mas o modelo “{modelo}” não está na lista "
                         f"(ajuste VIDEOIA_LLM_MODELO; há {len(ids)} modelos, ex.: {ids[0]})")
    return Resultado("Modelo de texto (--tema)", OK, f"{url} responde; modelo {modelo}")


def _banco():
    from . import banco
    r = []
    for prov in banco.PROVEDORES:
        nome = f"Banco {prov.capitalize()}"
        if not os.environ.get(banco.CHAVES[prov]):
            r.append(Resultado(nome, PULADO, f"sem {banco.CHAVES[prov]} (opcional)")); continue
        try:
            ach = banco.buscar({"provedor": prov, "tipo": "foto"}, "ocean", 1080, 1920, quantos=3)
            r.append(Resultado(nome, OK if ach else AVISO, f"busca de teste devolveu {len(ach)} resultado(s)" if ach
                               else "a chave funciona, mas a busca de teste veio vazia"))
        except (ValueError, RuntimeError) as e:
            r.append(Resultado(nome, FALHA, str(e)))
    return r


def _voz_servico():
    r = []
    if os.environ.get("VIDEOIA_TTS_URL") or os.environ.get("VIDEOIA_TTS_KEY"):
        from . import voz
        try:
            base = voz._url_servico("VIDEOIA_TTS_URL", voz.URL_TTS)
        except ValueError as e:
            r.append(Resultado("Voz por serviço (openai)", FALHA, str(e)))
        else:
            chave = os.environ.get("VIDEOIA_TTS_KEY") or os.environ.get("OPENAI_API_KEY") or ""
            try:
                resp = _get(base + "/models", {"Authorization": f"Bearer {chave}"} if chave else {})
                if resp.status_code in (401, 403):
                    r.append(Resultado("Voz por serviço (openai)", FALHA, f"chave recusada ({resp.status_code}); confira VIDEOIA_TTS_KEY"))
                else:    # alguns servidores (Kokoro) não têm /models: qualquer resposta HTTP prova que está no ar
                    r.append(Resultado("Voz por serviço (openai)", OK, f"{base} responde ({resp.status_code}); a fala só se testa gerando"))
            except Exception as e:
                r.append(Resultado("Voz por serviço (openai)", FALHA, f"sem conexão com {base} ({_rede(e)})"))
    else:
        r.append(Resultado("Voz por serviço (openai)", PULADO, "não configurado (VIDEOIA_TTS_URL; opcional)"))
    if os.environ.get("ELEVENLABS_API_KEY"):
        from . import voz
        try:
            base = voz._url_servico("VIDEOIA_ELEVENLABS_URL", voz.URL_ELEVEN)
        except ValueError as e:
            r.append(Resultado("Voz ElevenLabs", FALHA, str(e)))
        else:
            try:
                resp = _get(base + "/v1/voices", {"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, params={"page_size": 1})
                if resp.status_code in (401, 403):     # chave restrita pode falhar aqui e ainda gerar voz
                    r.append(Resultado("Voz ElevenLabs", AVISO if resp.status_code == 403 else FALHA,
                                       f"recusou a consulta de vozes ({resp.status_code}); confira ELEVENLABS_API_KEY e as permissões da chave"))
                elif resp.status_code >= 400:
                    r.append(Resultado("Voz ElevenLabs", FALHA, f"{base} respondeu {resp.status_code}"))
                else:
                    r.append(Resultado("Voz ElevenLabs", OK, "chave aceita (lembre do voice_id em `tts:`/`voz:`)"))
            except Exception as e:
                r.append(Resultado("Voz ElevenLabs", FALHA, f"sem conexão com {base} ({_rede(e)})"))
    else:
        r.append(Resultado("Voz ElevenLabs", PULADO, "sem ELEVENLABS_API_KEY (opcional)"))
    return r


# ---------------------------------------------------------------- imagens
def _imagens(roteiro):
    from . import comfy, imagens
    cfg = dict(getattr(roteiro, "imagens", {}) or {}) if roteiro else {}
    prov = str(cfg.get("provedor") or "").lower()
    r = []
    # ComfyUI e Stable Diffusion local: só testa se o roteiro os usa, se há variável de ambiente, ou se estão no endereço padrão
    quer_comfy = prov == "comfyui" or bool(os.environ.get("VIDEOIA_COMFY_URL")) or bool(getattr(roteiro, "video_ia", None))
    try:
        url = comfy.url_base(cfg if prov == "comfyui" else {})
    except ValueError as e:
        r.append(Resultado("ComfyUI", FALHA, str(e))); url = None
    if url:
        try:
            resp = _get(url + "/system_stats", tempo=2 if not quer_comfy else TEMPO)
            r.append(Resultado("ComfyUI", OK if resp.status_code == 200 else FALHA, f"{url} responde" if resp.status_code == 200
                               else f"{url} respondeu {resp.status_code}"))
        except Exception as e:
            r.append(Resultado("ComfyUI", FALHA if quer_comfy else PULADO,
                               f"{url} não responde ({_rede(e)}): abra o ComfyUI" if quer_comfy else f"não encontrado em {url} (só precisa se usar imagens: comfyui)"))
    r += _workflows_comfy(roteiro, cfg, prov, url)
    quer_a1111 = prov == "a1111" or bool(os.environ.get("VIDEOIA_A1111_URL"))
    try:
        ua = imagens._url_a1111(cfg if prov == "a1111" else {})
    except ValueError as e:
        r.append(Resultado("Stable Diffusion (a1111)", FALHA, str(e))); ua = None
    if ua:
        try:
            resp = _get(ua + "/sdapi/v1/options", tempo=2 if not quer_a1111 else TEMPO)
            r.append(Resultado("Stable Diffusion (a1111)", OK if resp.status_code == 200 else FALHA,
                               f"{ua} responde" if resp.status_code == 200 else f"{ua} respondeu {resp.status_code} (inicie com --api)"))
        except Exception as e:
            r.append(Resultado("Stable Diffusion (a1111)", FALHA if quer_a1111 else PULADO,
                               f"{ua} não responde ({_rede(e)}): inicie o webui com --api" if quer_a1111 else f"não encontrado em {ua} (só precisa se usar imagens: a1111)"))
    if prov == "openai" or os.environ.get("VIDEOIA_IMAGENS_URL"):
        chave = os.environ.get("OPENAI_API_KEY") or os.environ.get("VIDEOIA_API_KEY")
        if not chave:
            r.append(Resultado("Imagens por API (openai)", FALHA, "sem OPENAI_API_KEY (ou VIDEOIA_API_KEY)"))
        else:
            base = (os.environ.get("VIDEOIA_IMAGENS_URL") or imagens.URL_OPENAI).rstrip("/")
            _, erro = _cheque_http("Imagens por API (openai)", base + "/models", {"Authorization": f"Bearer {chave}"}, dica_chave="OPENAI_API_KEY")
            r.append(erro or Resultado("Imagens por API (openai)", OK, f"{base} aceita a chave (o custo é por imagem)"))
    try:
        _get("https://image.pollinations.ai", tempo=5)
        r.append(Resultado("Imagens Pollinations (grátis)", OK, "internet alcança o serviço"))
    except Exception as e:
        r.append(Resultado("Imagens Pollinations (grátis)", AVISO, f"sem acesso ({_rede(e)}): use --imagens procedural ou um gerador local"))
    return r


def _workflows_comfy(roteiro, cfg, prov, url):
    """Com um roteiro que usa ComfyUI, confere os workflows dele (arquivo, nós, modelos), uma linha por workflow."""
    from . import comfy, comfy_validar
    if roteiro is None or not url:
        return []
    alvos = []
    if prov == "comfyui" and cfg.get("workflow"):
        alvos.append(("Workflow de imagem", cfg["workflow"], "imagem"))
    vi = getattr(roteiro, "video_ia", None) or {}
    if vi.get("workflow"):
        alvos.append(("Workflow de vídeo", vi["workflow"], "video"))
    saida = []
    for nome, caminho, tipo in alvos:
        try:
            wf = comfy.carregar_workflow(roteiro.pasta, caminho)
            res = comfy_validar.validar(wf, tipo, url)
        except (ValueError, OSError) as e:
            saida.append(Resultado(nome, FALHA, str(e)))
            continue
        ruins = [x for x in res if x.estado == FALHA]
        avisos = [x for x in res if x.estado == AVISO]
        if ruins:
            saida.append(Resultado(nome, FALHA, " | ".join(f"{x.nome}: {x.detalhe}" for x in ruins)[:600]))
        elif avisos:
            saida.append(Resultado(nome, AVISO, " | ".join(f"{x.nome}: {x.detalhe}" for x in avisos)[:400]))
        elif any(x.nome == "ComfyUI" and x.estado == PULADO for x in res):
            saida.append(Resultado(nome, AVISO, "arquivo ok, mas o ComfyUI não respondeu: nós e modelos não conferidos"))
        else:
            saida.append(Resultado(nome, OK, f"{Path(str(caminho)).name}: arquivo, nós, modelos e saída conferidos (veja --validar-workflow)"))
    return saida


def _roteiro(caminho):
    from . import roteiro as rot
    try:
        ro = rot.carregar(str(caminho))
    except (ValueError, OSError) as e:
        return None, Resultado("Roteiro", FALHA, str(e))
    nb = sum(1 for c in ro.cenas if getattr(c, "busca", None))
    return ro, Resultado("Roteiro", OK, f"{Path(caminho).name}: {len(ro.cenas)} cenas" + (f", {nb} com busca de banco" if nb else ""))


def executar(roteiro_caminho=None) -> list[Resultado]:
    res = [_pacotes(), _ffmpeg(), _pasta(), *_vozes()]
    ro = None
    if roteiro_caminho:
        ro, rr = _roteiro(roteiro_caminho); res.append(rr)
        if ro and any(getattr(c, "busca", None) for c in ro.cenas) and not os.environ.get(
                "PEXELS_API_KEY" if (ro.banco or {}).get("provedor", "pexels") == "pexels" else "PIXABAY_API_KEY"):
            res.append(Resultado("Banco do roteiro", FALHA, "o roteiro usa busca: mas falta a chave do banco escolhido"))
    res += [_llm(), *_banco(), *_voz_servico(), *_imagens(ro)]
    return res


def texto(res: list[Resultado], titulo: str = "Diagnóstico do videoia (só consultas de leitura; nada foi gerado nem cobrado)") -> str:
    linhas = [titulo, ""]
    for x in res:
        linhas.append(f"{MARCA[x.estado]} {x.nome}: {x.detalhe}")
    n = {e: sum(1 for x in res if x.estado == e) for e in (OK, AVISO, FALHA, PULADO)}
    linhas += ["", f"{n[OK]} ok, {n[AVISO]} aviso(s), {n[FALHA]} falha(s), {n[PULADO]} opcional(is) não configurado(s)."]
    if n[FALHA]:
        linhas.append("Corrija as falhas acima antes de gerar. As marcadas [  -  ] só importam se você usar aquele recurso.")
    elif n[AVISO]:
        linhas.append("Tudo o que é necessário funciona; leia os avisos.")
    else:
        linhas.append("Tudo pronto. Teste a fala e as imagens gerando um vídeo curto (--rapido): este diagnóstico não ouve nem vê o resultado.")
    return "\n".join(linhas)
