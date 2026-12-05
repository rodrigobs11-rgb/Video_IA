"""Servidor local do editor visual (só biblioteca padrão, escuta apenas em 127.0.0.1).

API (JSON):
  GET  /api/opcoes    listas para os menus do editor
  GET  /api/roteiro   o YAML aberto, como dicionário
  POST /api/salvar    grava o YAML (faz backup do original na primeira vez)
  POST /api/validar   valida um roteiro sem gerar nada
  POST /api/importar  livro/texto -> capítulos, cenas, storyboard e prompts (offline)
  POST /api/banco-opcoes   procura no banco (Pexels/Pixabay) e lista opções; GET /api/banco-miniatura as miniaturas
  POST /api/banco-escolher baixa a opção escolhida para midia/ (com crédito)
  POST /api/tema      tema -> roteiro escrito pelo modelo de texto (chave só por variável de ambiente)
  POST /api/gerar     inicia a geração do vídeo (um trabalho por vez)
  GET  /api/job       progresso/log/resultado de um trabalho
  GET  /api/video     o MP4 gerado (com suporte a Range, para o player)
  GET  /api/arquivo   miniaturas geradas para um trabalho
  POST /api/cancelar  interrompe a geração em andamento
  GET  /api/midia     imagens/vídeos da pasta do projeto
  GET  /api/onda      picos da forma de onda de um áudio do projeto
  POST /api/enviar    envia um arquivo de mídia (corpo binário) para a pasta midia/ do projeto
  POST /api/gerar-cena, /api/referencia   prévia de uma cena / retrato de personagem (trabalhos)
"""
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

from . import animacao, audio, banco, cli, imagens, livro, roteiro as rot, transicoes, util, voz

WEB = Path(__file__).parent / "web"
EXT_IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
EXT_VID = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
EXT_AUD = {".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac", ".opus"}
_DUR_CACHE: dict = {}
LIMITE_CORPO = 5 * 1024 * 1024
LIMITE_ENVIO = 1024 * 1024 * 1024        # 1 GB por arquivo enviado pelo editor
_ONDA_CACHE: dict = {}


def _onda(caminho: Path, n: int = 800) -> dict:
    """Picos (0..1, normalizados pelo maior) de um áudio, em `n` fatias. Decodifica em mono 8 kHz."""
    import subprocess
    import numpy as np
    chave = (str(caminho), caminho.stat().st_mtime_ns, n)
    if chave in _ONDA_CACHE:
        return _ONDA_CACHE[chave]
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(caminho), "-vn", "-t", "7200", "-ac", "1", "-ar", "8000",
                        "-f", "s16le", "-"], capture_output=True, timeout=180)
    if p.returncode != 0:
        raise ValueError("não consegui ler o áudio: " + p.stderr.decode("utf-8", "replace")[-200:])
    y = np.abs(np.frombuffer(p.stdout[: len(p.stdout) // 2 * 2], dtype=np.int16).astype(np.float32))
    if y.size == 0:
        raise ValueError("áudio vazio")
    cortes = np.linspace(0, y.size, min(n, y.size) + 1).astype(int)
    picos = np.array([y[a:b].max() if b > a else 0.0 for a, b in zip(cortes[:-1], cortes[1:])])
    maior = float(picos.max()) or 1.0
    res = {"picos": [round(float(v) / maior, 3) for v in picos], "duracao": y.size / 8000.0}
    if len(_ONDA_CACHE) > 200:
        _ONDA_CACHE.clear()
    _ONDA_CACHE[chave] = res
    return res


def _nome_seguro(nome: str) -> str:
    """Só o nome do arquivo, sem pastas, com letras/números/._- (espaços viram _)."""
    base = Path(str(nome).replace("\\", "/")).name.strip().strip(".")
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^\w.\-]+", "_", stem, flags=re.UNICODE).strip("._") or "arquivo"
    return stem[:80] + ext.lower()


VOZES = ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaNeural",
         "pt-PT-DuarteNeural", "pt-PT-RaquelNeural", "pf_dora", "pm_alex", "pm_santa"]   # as três últimas: Kokoro (offline)

MODELO = {
    "titulo": "Meu primeiro vídeo",
    "plataforma": "youtube",
    "abertura": True,
    "musica": {"humor": "inspirador", "volume": 0.22},
    "cenas": [
        {"narracao": "Bem-vindo! Este é o seu primeiro vídeo feito no editor visual.",
         "visual": "paisagem de montanhas ao amanhecer, ilustração digital",
         "sfx": ["whoosh"]},
        {"narracao": "Edite o texto, troque a câmera, adicione transições e textos na tela.",
         "visual": "mesa de trabalho moderna com notebook, luz suave",
         "transicao": "deslizar_esq",
         "textos": [{"texto": "Experimente!", "animacao": "pop", "posicao": "topo"}]},
        {"narracao": "Quando estiver pronto, é só gerar o vídeo.",
         "visual": "pôr do sol sobre o mar, cores quentes",
         "sfx": ["sucesso"]},
    ],
}


class Job:
    def __init__(self):
        self.id = uuid.uuid4().hex[:10]
        self.estado = "rodando"      # rodando | ok | erro | cancelado
        self.log: list[str] = []
        self.erro: str | None = None
        self.resultado: dict | None = None
        self.saida: Path | None = None
        self.trabalho: Path | None = None
        self.criado = time.time()

    def add(self, msg):
        self.log.append(str(msg))

    def estado_json(self, desde=0):
        return {"id": self.id, "estado": self.estado, "log": self.log[desde:],
                "total_log": len(self.log), "erro": self.erro, "resultado": self.resultado}


class Estado:
    arquivo: Path = Path("projeto.yaml")
    pasta: Path = Path(".")
    porta: int = 8765
    jobs: dict[str, Job] = {}
    achados: dict = {}              # últimas buscas de banco do editor: token -> lista de Achado
    trava = threading.Lock()
    backup_feito = False


E = Estado()


# --------------------------------------------------------------------- utilidades


def _arquivos_da_pasta():
    """Imagens e vídeos da pasta do projeto (até 2 níveis), para os menus do editor."""
    achados, raiz = [], E.pasta.resolve()
    for atual, dirs, nomes in os.walk(raiz):
        prof = len(Path(atual).relative_to(raiz).parts)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("saida", "__pycache__", "node_modules")
                   and not d.endswith("_trabalho")] if prof < 2 else []
        for n in sorted(nomes):
            if Path(n).suffix.lower() in EXT_IMG | EXT_VID | EXT_AUD:
                achados.append(str((Path(atual) / n).relative_to(raiz)).replace(os.sep, "/"))
        if len(achados) > 300:
            break
    return sorted(achados)[:300]


def _textos_da_pasta():
    """Livros/textos (.txt .md .docx .epub .pdf) da pasta do projeto, para a janela de importação."""
    achados, raiz = [], E.pasta.resolve()
    for atual, dirs, nomes in os.walk(raiz):
        prof = len(Path(atual).relative_to(raiz).parts)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("saida", "__pycache__", "node_modules")
                   and not d.endswith("_trabalho")] if prof < 2 else []
        for n in sorted(nomes):
            if Path(n).suffix.lower() in livro.EXT_TEXTO and not n.endswith("_storyboard.md"):
                achados.append(str((Path(atual) / n).relative_to(raiz)).replace(os.sep, "/"))
        if len(achados) > 100:
            break
    return sorted(achados)[:100]


def _importar(c: dict) -> dict:
    """Corpo: {arquivo | texto, acao: 'capitulos' | 'roteiro', capitulo, palavras, estilo, personagens{}}."""
    hifen = False
    if c.get("arquivo"):
        raiz = E.pasta.resolve()
        alvo = (raiz / str(c["arquivo"])).resolve()
        if raiz not in alvo.parents or alvo.suffix.lower() not in livro.EXT_TEXTO or not alvo.is_file():
            raise ValueError("Arquivo não encontrado na pasta do projeto.")
        hifen = alvo.suffix.lower() == ".pdf"
        texto = livro.ler_texto(alvo)
    elif isinstance(c.get("texto"), str):
        texto = c["texto"]
    else:
        raise ValueError("Escolha um arquivo da pasta do projeto ou cole o texto.")
    caps = livro.detectar_capitulos(texto, hifen)
    lista = [{"indice": x.indice, "titulo": x.titulo, "palavras": x.palavras} for x in caps]
    if c.get("acao") == "capitulos":
        return {"ok": True, "capitulos": lista}
    try:
        palavras = max(15, min(120, int(c.get("palavras", 45))))
    except (TypeError, ValueError):
        raise ValueError("Palavras por cena deve ser um número.") from None
    pers = c.get("personagens") if isinstance(c.get("personagens"), dict) else {}
    desc = {str(k).strip()[:40]: str(v).strip()[:200] for k, v in pers.items() if str(k).strip() and str(v).strip()}
    escolha = c.get("capitulo")
    res = livro.montar_roteiro(texto, None if escolha in (None, "") else str(escolha), palavras,
                               str(c.get("estilo") or "")[:300], None, None, desc, desfazer_hifen=hifen)
    return {"ok": True, "capitulos": lista, "dados": res.dados, "storyboard": res.storyboard,
            "personagens": res.personagens, "duracao": res.duracao, "cenas": res.cenas}


def _tema(c: dict) -> dict:
    """Corpo: {tema, cenas, idioma, estilo, plataforma, banco, extra}. A chave e o endereço do modelo
    vêm só do ambiente do servidor; nada disso é lido do corpo nem do roteiro."""
    from . import llm
    banco = c.get("banco") or None
    if banco not in (None, "pexels", "pixabay"):
        raise ValueError("Banco de mídia inválido (use pexels ou pixabay).")
    plataforma = c.get("plataforma") or None
    if plataforma not in (None, *rot.PLATAFORMAS):
        raise ValueError("Plataforma desconhecida.")
    try:
        cenas = int(c.get("cenas", 6))
    except (TypeError, ValueError):
        raise ValueError("O número de cenas deve ser um inteiro.") from None
    dados = llm.gerar_roteiro(str(c.get("tema") or ""), cenas, str(c.get("idioma") or "português do Brasil")[:60],
                              str(c.get("estilo") or "")[:300], plataforma, banco, str(c.get("extra") or "")[:600])
    try:
        rot.de_dicionario(dados, E.pasta, E.arquivo.stem)      # só a estrutura: chaves de serviço são exigidas na hora de gerar
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise ValueError(f"O modelo escreveu um roteiro inválido: {e}") from None
    seg = sum(max(1.2, len(util.sem_pausas(str(x.get("narracao", ""))).split()) / 2.6) + 1.1 for x in dados["cenas"])
    return {"ok": True, "dados": dados, "duracao": seg, "cenas": len(dados["cenas"])}


def _banco_opcoes(c: dict) -> dict:
    """Corpo: {dados, busca}. Procura no banco (provedor/tipo do bloco `banco:` do roteiro; chave só do ambiente)
    e devolve as opções para o editor mostrar. Nada é baixado aqui."""
    dados = c.get("dados") if isinstance(c.get("dados"), dict) else {}
    cfg = banco.validar_config(dados.get("banco"))
    termos = str(c.get("busca") or "").strip()
    if not termos:
        raise ValueError("Escreva o que procurar (ex.: ocean waves).")
    w, h = rot.FORMATOS.get(str(dados.get("formato") or "horizontal"), rot.FORMATOS["horizontal"])
    achados = banco.buscar(cfg, termos, w, h, 12)[:8]
    token = uuid.uuid4().hex[:12]
    E.achados[token] = achados
    for antigo in list(E.achados)[:-5]:               # guarda só as 5 buscas mais recentes
        E.achados.pop(antigo, None)
    return {"ok": True, "token": token, "provedor": cfg["provedor"], "tipo": cfg["tipo"],
            "opcoes": [{"n": i, "tipo": a.tipo, "autor": a.autor, "pagina": a.pagina, "duracao": a.duracao,
                        "largura": a.largura, "altura": a.altura, "miniatura": bool(a.miniatura)}
                       for i, a in enumerate(achados)]}


def _achado(token, n):
    lista = E.achados.get(str(token or ""))
    try:
        return lista[int(n)]
    except (TypeError, ValueError, IndexError, KeyError):
        raise ValueError("Essa busca expirou: procure de novo.") from None


def _banco_escolher(c: dict) -> dict:
    """Corpo: {token, n}. Baixa a opção escolhida para <projeto>/midia/ e anota o crédito em midia/banco_creditos.txt."""
    a = _achado(c.get("token"), c.get("n"))
    pasta = E.pasta / "midia"
    pasta.mkdir(exist_ok=True)
    nome = f"banco_{a.provedor}_{re.sub(r'[^0-9A-Za-z]+', '', a.id)[:30] or 'x'}.{'mp4' if a.tipo == 'video' else 'jpg'}"
    destino = pasta / nome
    if not destino.is_file():
        banco.baixar_achado(a, destino)
    cred = pasta / "banco_creditos.txt"
    linha = f"{nome}: {a.provedor.capitalize()}, de {a.autor or 'autor desconhecido'}" + (f" — {a.pagina}" if a.pagina else "")
    antes = cred.read_text(encoding="utf-8") if cred.is_file() else \
        "Mídia de banco escolhida no editor (confira as licenças atuais antes de publicar):\n"
    if linha not in antes.splitlines():
        cred.write_text(antes + linha + "\n", encoding="utf-8")
    return {"ok": True, "arquivo": destino.relative_to(E.pasta).as_posix(), "tipo": a.tipo, "credito": linha}


def _opcoes():
    sons = audio.biblioteca_de(E.pasta)
    return {
        "transicoes": list(transicoes.TRANSICOES),
        "cameras": list(animacao.PRESETS),
        "easings": list(animacao.EASINGS),
        "estilos_legenda": list(rot.ESTILOS_LEGENDA),
        "animacoes_texto": list(rot.ANIMACOES_TEXTO),
        "posicoes": list(rot.POSICOES_TEXTO),
        "efeitos": audio.nomes_de_efeitos(sons),
        "ambientes": audio.nomes_de_ambientes(sons),
        "sons_do_usuario": {k: sorted(v) for k, v in sons.items()},
        "humores": audio.humores_disponiveis(),
        "plataformas": rot.PLATAFORMAS,
        "formatos": {k: list(v) for k, v in rot.FORMATOS.items()},
        "vozes": VOZES,
        "motores_voz": list(voz.MOTORES),
        "emocoes": list(voz.EMOCOES),
        "motores_imagem": list(imagens.MOTORES),
        "arquivos": _arquivos_da_pasta(),
        "textos": _textos_da_pasta(),
        "posicoes_camada": list(rot.POSICOES_CAMADA),
        "ext_audio": sorted(EXT_AUD), "ext_video": sorted(EXT_VID), "ext_imagem": sorted(EXT_IMG),
        "arquivo": E.arquivo.name,
    }


def _validar(dados):
    """Devolve None se o roteiro está ok, ou a mensagem de erro."""
    try:
        r = rot.de_dicionario(dados, E.pasta, E.arquivo.stem)
        cli.validar_projeto(r)
        return None
    except (ValueError, FileNotFoundError, TypeError, KeyError, AttributeError) as e:
        return str(e) if not isinstance(e, (TypeError, KeyError, AttributeError)) \
            else "Formato inesperado no roteiro (confira se cada campo tem o tipo certo)."


def _miniatura(fonte: Path, destino: Path) -> bool:
    try:
        if fonte.suffix.lower() in EXT_IMG:
            from PIL import Image
            with Image.open(fonte) as im:
                im = im.convert("RGB")
                im.thumbnail((360, 360))
                im.save(destino, "JPEG", quality=82)
        else:
            util.rodar(["ffmpeg", "-y", "-v", "error", "-ss", "0.3", "-i", fonte, "-frames:v", "1",
                        "-vf", "scale=360:-2", destino])
        return destino.exists()
    except Exception:
        return False


def _tarefa_cena(job: Job, r, opts):
    """Prévia de UMA cena: só a imagem (e o movimento por IA, se pedido). Usa o mesmo cache do vídeo."""
    trabalho = E.pasta / ".videoia_trabalho"
    idx = int(opts["cena"])
    visual = cli.gerar_cena(r, idx, trabalho, opts.get("imagens", "auto"), opts.get("semente", 7),
                            rapido=bool(opts.get("rapido")), movimento_ia=bool(opts.get("movimento_ia")),
                            log=job.add)
    mini = f"mini_{job.id}_{idx - 1:02d}.jpg"
    job.trabalho = trabalho
    dentro = trabalho.resolve() in Path(visual).resolve().parents
    job.resultado = {"cena": idx, "miniatura": mini if _miniatura(Path(visual), trabalho / mini) else None,
                     "arquivo": Path(visual).name if dentro else None,
                     "video": Path(visual).suffix.lower() in EXT_VID}
    job.estado = "ok"


def _tarefa_referencia(job: Job, r, opts):
    """Retrato de referência de um personagem -> personagens/<nome>.png (no projeto)."""
    p = r.personagem(str(opts.get("personagem", "")))
    if not p:
        raise ValueError(f"Personagem “{opts.get('personagem')}” não está em 'personagens'.")
    ger = imagens.GeradorImagens(opts.get("imagens", "auto"), opts.get("semente", 7), r.pasta, r)
    ger.verificar()
    job.add(f"Gerando o retrato de {p.nome}...")
    arq = ger.gerar_referencia(p, refazer=bool(opts.get("refazer")))
    for a in ger.avisos:
        job.add("AVISO: " + a)
    job.resultado = {"referencia": arq.resolve().relative_to(E.pasta.resolve()).as_posix(), "personagem": p.nome}
    job.estado = "ok"


def _rodar_job(job: Job, dados, opts):
    try:
        r = rot.de_dicionario(dados, E.pasta, E.arquivo.stem)
        if opts.get("tarefa") == "cena":
            return _tarefa_cena(job, r, opts)
        if opts.get("tarefa") == "referencia":
            return _tarefa_referencia(job, r, opts)
        rapido = bool(opts.get("rapido"))
        sufixo = "_previa" if rapido else ""
        saida = E.pasta / "saida" / f"{cli._slug(r.titulo)}{sufixo}.mp4"
        trabalho = E.pasta / ".videoia_trabalho"
        res = cli.construir(
            r, saida, opts.get("voz_motor", "auto"), opts.get("imagens", "auto"),
            rapido, opts.get("semente", 7), trabalho, log=job.add,
        )
        minis = []
        for i, fonte in enumerate(res["imagens"]):
            nome = f"mini_{job.id}_{i:02d}.jpg"
            minis.append(nome if _miniatura(Path(fonte), trabalho / nome) else None)
        job.saida, job.trabalho = saida, trabalho
        job.resultado = {
            "duracao": res["duracao"], "largura": res["largura"], "altura": res["altura"],
            "fps": res["fps"], "inicios": res["inicios"], "duracoes": res["duracoes"],
            "arquivo": str(saida), "miniaturas": minis, "rapido": rapido,
            "mixagem": res.get("mixagem"),
        }
        job.estado = "ok"
    except util.Cancelado:
        job.erro, job.estado = "Geração cancelada.", "cancelado"
    except SystemExit as e:                      # util.exigir_ffmpeg usa sys.exit
        job.erro, job.estado = str(e.code), "erro"
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        job.erro, job.estado = str(e), "erro"
    except Exception as e:                       # bug inesperado: mostra e guarda o rastro
        job.add(traceback.format_exc())
        job.erro, job.estado = f"Erro inesperado: {type(e).__name__}: {e}", "erro"


# ------------------------------------------------------------------------ HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "videoia"

    def log_message(self, fmt, *args):   # silencioso
        pass

    # -- respostas
    def _json(self, obj, status=200):
        corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        try:
            self.end_headers()
            self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionResetError):
            pass          # o navegador desistiu (ex.: envio cancelado): não há a quem responder

    def _erro(self, msg, status=400):
        self._json({"erro": msg}, status)

    def _arquivo(self, caminho: Path, tipo=None, baixar=False):
        tam = caminho.stat().st_size
        ini, fim, status = 0, tam - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m and (m.group(1) or m.group(2)):
                a, b = m.groups()
                if a == "":
                    ini = max(0, tam - int(b))
                else:
                    ini = int(a)
                    fim = min(int(b), tam - 1) if b else tam - 1
                if ini > fim or ini >= tam:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{tam}")
                    self.end_headers()
                    return
                status = 206
        self.send_response(status)
        self.send_header("Content-Type", tipo or mimetypes.guess_type(caminho.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fim - ini + 1))
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {ini}-{fim}/{tam}")
        if baixar:
            self.send_header("Content-Disposition", f'attachment; filename="{caminho.name}"')
        self.end_headers()
        try:
            with open(caminho, "rb") as f:
                f.seek(ini)
                resta = fim - ini + 1
                while resta > 0:
                    bloco = f.read(min(256 * 1024, resta))
                    if not bloco:
                        break
                    self.wfile.write(bloco)
                    resta -= len(bloco)
        except (BrokenPipeError, ConnectionResetError):
            pass   # o player cancelou a leitura (normal ao pular no vídeo)

    # -- segurança: só o próprio navegador local fala com o servidor
    def _origem_ok(self, post=False):
        permitidos = {f"127.0.0.1:{E.porta}", f"localhost:{E.porta}"}
        if self.headers.get("Host", "") not in permitidos:
            return False
        if post:
            origem = self.headers.get("Origin")
            if origem and origem.split("://", 1)[-1] not in permitidos:
                return False
        return True

    # -- rotas
    def do_GET(self):
        if not self._origem_ok():
            return self._erro("Acesso negado.", 403)
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path in ("/", "/index.html"):
                return self._arquivo(WEB / "index.html", "text/html; charset=utf-8")
            m = re.fullmatch(r"/web/([A-Za-z0-9][A-Za-z0-9._-]*\.(js|css))", url.path)       # só os .js/.css do editor, nome simples
            if m:
                arq = WEB / m.group(1)
                if not arq.is_file():
                    return self._erro("Arquivo não encontrado.", 404)
                return self._arquivo(arq, "text/javascript; charset=utf-8" if m.group(2) == "js" else "text/css; charset=utf-8")
            if url.path == "/api/opcoes":
                return self._json(_opcoes())
            if url.path == "/api/roteiro":
                try:
                    dados = yaml.safe_load(E.arquivo.read_text(encoding="utf-8")) or {}
                except yaml.YAMLError as e:
                    return self._erro(f"YAML inválido em {E.arquivo.name}: {e}", 422)
                return self._json({"dados": dados, "arquivo": E.arquivo.name})
            if url.path == "/api/job":
                job = E.jobs.get(q.get("id", ""))
                if not job:
                    return self._erro("Trabalho não encontrado.", 404)
                return self._json(job.estado_json(int(q.get("desde", 0) or 0)))
            if url.path == "/api/video":
                job = E.jobs.get(q.get("id", ""))
                if not job or job.estado != "ok" or not job.saida or not job.saida.exists():
                    return self._erro("Vídeo não disponível.", 404)
                return self._arquivo(job.saida, "video/mp4", baixar=bool(q.get("baixar")))
            if url.path == "/api/arquivo":
                job = E.jobs.get(q.get("id", ""))
                nome = Path(q.get("n", "")).name
                if not job or not job.trabalho or not nome:
                    return self._erro("Arquivo não encontrado.", 404)
                alvo = job.trabalho / nome
                if not alvo.is_file():
                    return self._erro("Arquivo não encontrado.", 404)
                return self._arquivo(alvo)
            if url.path == "/api/onda":
                raiz = E.pasta.resolve()
                alvo = (raiz / q.get("p", "")).resolve()
                if raiz not in alvo.parents or alvo.suffix.lower() not in EXT_AUD | EXT_VID or not alvo.is_file():
                    return self._erro("Arquivo não encontrado.", 404)
                try:
                    return self._json(_onda(alvo, max(50, min(int(q.get("n", 800) or 800), 4000))))
                except (ValueError, OSError, subprocess.SubprocessError) as e:
                    return self._erro(str(e), 422)
            if url.path == "/api/banco-miniatura":
                try:
                    a = _achado(q.get("t"), q.get("n"))
                    if not a.miniatura:
                        return self._erro("Sem miniatura.", 404)
                    dados_m, tipo_m = banco.miniatura(a.miniatura)
                except ValueError as e:
                    return self._erro(str(e), 404)
                except RuntimeError as e:
                    return self._erro(str(e), 502)
                self.send_response(200)
                self.send_header("Content-Type", tipo_m)
                self.send_header("Content-Length", str(len(dados_m)))
                self.send_header("Cache-Control", "private, max-age=600")
                self.end_headers()
                self.wfile.write(dados_m)
                return
            if url.path in ("/api/midia", "/api/duracao"):
                raiz = E.pasta.resolve()
                alvo = (raiz / q.get("p", "")).resolve()   # parse_qs já decodificou o caminho
                if raiz not in alvo.parents or alvo.suffix.lower() not in EXT_IMG | EXT_VID | EXT_AUD \
                        or not alvo.is_file():
                    return self._erro("Arquivo não encontrado.", 404)
                if url.path == "/api/midia":
                    return self._arquivo(alvo)
                if alvo.suffix.lower() in EXT_IMG:
                    return self._json({"duracao": None})
                chave = (str(alvo), alvo.stat().st_mtime_ns)
                if chave not in _DUR_CACHE:
                    try:
                        _DUR_CACHE[chave] = util.duracao(alvo)
                    except Exception:
                        _DUR_CACHE[chave] = None
                return self._json({"duracao": _DUR_CACHE[chave]})
            return self._erro("Rota inexistente.", 404)
        except Exception as e:
            return self._erro(f"Erro interno: {type(e).__name__}: {e}", 500)

    def _enviar(self):
        """Recebe UM arquivo (corpo binário) e o guarda em <projeto>/midia/. Só extensões de mídia conhecidas."""
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/octet-stream":
            return self._erro("Envie o arquivo como application/octet-stream.", 415)
        nome = _nome_seguro(parse_qs(urlparse(self.path).query).get("nome", [""])[0])
        if os.path.splitext(nome)[1] not in EXT_IMG | EXT_VID | EXT_AUD:
            return self._erro("Tipo de arquivo não aceito. Use imagem, vídeo ou áudio "
                              "(" + " ".join(sorted(EXT_IMG | EXT_VID | EXT_AUD)) + ").", 415)
        try:
            tam = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._erro("Content-Length obrigatório.", 411)
        if tam <= 0 or tam > LIMITE_ENVIO:
            return self._erro(f"Arquivo vazio ou maior que {LIMITE_ENVIO // 2**20} MB.", 413)
        pasta = E.pasta / "midia"
        pasta.mkdir(exist_ok=True)
        stem, ext = os.path.splitext(nome)
        destino, k = pasta / nome, 1
        while destino.exists():                       # nunca sobrescreve um arquivo seu
            k += 1
            destino = pasta / f"{stem}-{k}{ext}"
        tmp = destino.with_name(destino.name + ".parte")
        try:
            resta = tam
            with open(tmp, "wb") as f:
                while resta > 0:
                    bloco = self.rfile.read(min(1024 * 1024, resta))
                    if not bloco:
                        raise ConnectionError("envio interrompido")
                    f.write(bloco)
                    resta -= len(bloco)
            tmp.replace(destino)
        except (ConnectionError, OSError) as e:
            tmp.unlink(missing_ok=True)
            return self._erro(f"Falha ao receber o arquivo: {e}", 400)
        return self._json({"ok": True, "arquivo": destino.relative_to(E.pasta).as_posix(), "bytes": tam})

    def do_POST(self):
        if not self._origem_ok(post=True):
            return self._erro("Acesso negado.", 403)
        if urlparse(self.path).path == "/api/enviar":
            return self._enviar()
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._erro("Envie JSON.", 415)
        try:
            tam = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._erro("Content-Length inválido.", 400)
        if tam > LIMITE_CORPO:
            return self._erro("Roteiro grande demais.", 413)
        try:
            corpo = json.loads(self.rfile.read(tam) or b"{}")
        except ValueError:
            return self._erro("JSON inválido.", 400)
        if not isinstance(corpo, dict):
            return self._erro("O corpo deve ser um objeto JSON.", 400)
        dados = corpo.get("dados")
        rota = urlparse(self.path).path
        try:
            if rota == "/api/validar":
                if not isinstance(dados, dict):
                    return self._erro("Roteiro ausente.")
                erro = _validar(dados)
                return self._json({"ok": erro is None, "erro": erro})

            if rota == "/api/salvar":
                if not isinstance(dados, dict):
                    return self._erro("Roteiro ausente.")
                aviso = None
                if E.arquivo.exists() and not E.backup_feito:
                    bak = E.arquivo.with_name(E.arquivo.name + ".bak")
                    shutil.copy2(E.arquivo, bak)
                    E.backup_feito = True
                    aviso = f"Cópia do original guardada em {bak.name} (comentários do YAML não são preservados)."
                texto = yaml.safe_dump(dados, allow_unicode=True, sort_keys=False, width=100)
                tmp = E.arquivo.with_name(E.arquivo.name + ".tmp")
                tmp.write_text(texto, encoding="utf-8")
                tmp.replace(E.arquivo)
                return self._json({"ok": True, "aviso": aviso, "erro": _validar(dados)})

            if rota == "/api/importar":
                try:
                    return self._json(_importar(corpo))
                except (ValueError, OSError) as e:
                    return self._erro(str(e), 422)

            if rota == "/api/tema":
                try:
                    return self._json(_tema(corpo))
                except ValueError as e:
                    return self._erro(str(e), 422)
                except RuntimeError as e:                 # modelo fora do ar, chave recusada, resposta ruim
                    return self._erro(str(e), 502)

            if rota in ("/api/banco-opcoes", "/api/banco-escolher"):
                try:
                    return self._json(_banco_opcoes(corpo) if rota == "/api/banco-opcoes" else _banco_escolher(corpo))
                except ValueError as e:
                    return self._erro(str(e), 422)
                except util.Cancelado:
                    return self._erro("Cancelado.", 409)
                except (RuntimeError, OSError) as e:
                    return self._erro(str(e), 502)

            if rota == "/api/cancelar":
                with E.trava:
                    job = E.jobs.get(str(corpo.get("id", "")))
                    if job is None:
                        return self._erro("Trabalho inexistente.", 404)
                    if job.estado != "rodando":
                        return self._json({"ok": True, "estado": job.estado})
                    job.add("Cancelando...")
                util.cancelar()
                return self._json({"ok": True, "estado": "cancelando"})

            if rota in ("/api/gerar", "/api/gerar-cena", "/api/referencia"):
                if not isinstance(dados, dict):
                    return self._erro("Roteiro ausente.")
                erro = _validar(dados)
                if erro:
                    return self._erro(erro, 422)
                # valida TUDO antes de registrar o trabalho (um trabalho "rodando" que
                # nunca começa bloquearia as gerações seguintes)
                opts = {k: corpo.get(k) for k in ("rapido", "voz_motor", "imagens", "semente", "movimento_ia")
                        if corpo.get(k) is not None}
                if rota == "/api/gerar-cena":
                    opts["tarefa"] = "cena"
                    try:
                        opts["cena"] = int(corpo.get("cena"))
                    except (TypeError, ValueError):
                        return self._erro("Informe o número da cena.", 422)
                    if not 1 <= opts["cena"] <= len(dados.get("cenas") or []):
                        return self._erro(f"A cena {opts['cena']} não existe.", 422)
                elif rota == "/api/referencia":
                    opts["tarefa"] = "referencia"
                    opts["personagem"] = str(corpo.get("personagem") or "")
                    opts["refazer"] = bool(corpo.get("refazer"))
                    if not opts["personagem"]:
                        return self._erro("Informe o personagem.", 422)
                if opts.get("voz_motor") not in (None, *voz.MOTORES) or opts.get("imagens") not in (None, *imagens.MOTORES):
                    return self._erro("Motor inválido.", 422)
                try:
                    opts["semente"] = int(opts.get("semente", 7))
                except (TypeError, ValueError):
                    return self._erro("A semente deve ser um número inteiro.", 422)
                with E.trava:
                    if any(j.estado == "rodando" for j in E.jobs.values()):
                        return self._erro("Já existe um vídeo sendo gerado. Aguarde terminar.", 409)
                    job = Job()
                    util.reiniciar()
                    E.jobs[job.id] = job
                    # mantém só os 10 trabalhos mais recentes
                    for antigo in sorted(E.jobs.values(), key=lambda j: j.criado)[:-10]:
                        E.jobs.pop(antigo.id, None)
                threading.Thread(target=_rodar_job, args=(job, dados, opts), daemon=True).start()
                return self._json({"id": job.id})

            return self._erro("Rota inexistente.", 404)
        except Exception as e:
            return self._erro(f"Erro interno: {type(e).__name__}: {e}", 500)


def iniciar(arquivo: Path | None, porta: int = 8765, abrir=True) -> int:
    if arquivo is None:
        arquivo = Path("projeto.yaml")
    if not arquivo.exists():
        arquivo.write_text(yaml.safe_dump(MODELO, allow_unicode=True, sort_keys=False, width=100),
                           encoding="utf-8")
        print(f"Criei um projeto de exemplo em {arquivo}")
    E.arquivo = arquivo.resolve()
    E.pasta = E.arquivo.parent
    if shutil.which("ffmpeg") is None:
        print("AVISO: FFmpeg não encontrado no PATH — você poderá editar, mas não gerar vídeos.")

    servidor, ultima = None, None
    for p in range(porta, porta + 10):
        try:
            servidor = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            E.porta = p
            break
        except OSError as e:
            ultima = e
    if servidor is None:
        print(f"ERRO: não consegui abrir uma porta entre {porta} e {porta + 9}: {ultima}")
        return 1

    url = f"http://127.0.0.1:{E.porta}/"
    print(f"Editor aberto em {url}  (Ctrl+C para encerrar)\nProjeto: {E.arquivo}")
    if abrir:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")
    finally:
        servidor.server_close()
    return 0
