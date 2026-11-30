"""Banco de imagens e vídeos (Pexels e Pixabay) como fonte visual de uma cena.

No roteiro:
    banco:                       # opcional; sem ele valem os padrões
      provedor: pexels           # pexels | pixabay
      tipo: video                # video | foto
    cenas:
      - narracao: "As ondas chegam à praia."
        busca: ocean waves       # termos de busca (em inglês dão mais resultados)

Cena com `busca` usa mídia do banco no lugar da imagem gerada por IA; `imagem:` e `video:` seus
continuam valendo mais. Se a busca não achar nada (ou a rede falhar), a cena volta para a geração
de imagem e o programa avisa. Ideia inspirada no MoneyPrinterTurbo (MIT); o código é próprio.

SEGURANÇA: as chaves e os endereços vêm SÓ de variáveis de ambiente (PEXELS_API_KEY, PIXABAY_API_KEY;
VIDEOIA_PEXELS_URL e VIDEOIA_PIXABAY_URL só servem para testes/proxy), nunca do roteiro.

DIREITOS: as licenças do Pexels e do Pixabay permitem uso comercial, mas têm condições (não revender a
mídia pura, não sugerir endosso de pessoas retratadas...). O programa grava os créditos (autor e página)
em banco_creditos.txt na pasta de trabalho: confira as licenças atuais antes de publicar.
"""
import json
import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from urllib.parse import urlparse

from . import util

PROVEDORES = ("pexels", "pixabay")
TIPOS = ("video", "foto")
URLS = {"pexels": "https://api.pexels.com", "pixabay": "https://pixabay.com"}
CHAVES = {"pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY"}
LIMITE_VIDEO = 400 * 1024 * 1024
LIMITE_FOTO = 40 * 1024 * 1024


@dataclass
class Achado:
    provedor: str
    tipo: str
    id: str
    url: str               # arquivo para baixar
    autor: str = ""
    pagina: str = ""
    duracao: float = 0.0
    largura: int = 0
    altura: int = 0
    miniatura: str = ""       # imagem pequena para o editor mostrar as opções


def validar_config(cfg) -> dict:
    """Confere o bloco `banco:` do roteiro; devolve com os padrões preenchidos."""
    if cfg is None:
        cfg = {}
    if not isinstance(cfg, dict):
        raise ValueError("'banco' deve ser um bloco (provedor, tipo).")
    desconhecidos = set(cfg) - {"provedor", "tipo"}
    if desconhecidos:
        raise ValueError(f"banco: campo desconhecido “{sorted(desconhecidos)[0]}”. Use: provedor, tipo.")
    prov = str(cfg.get("provedor", "pexels")).lower()
    tipo = str(cfg.get("tipo", "video")).lower()
    if prov not in PROVEDORES:
        raise ValueError(f"banco.provedor deve ser: {', '.join(PROVEDORES)}")
    if tipo not in TIPOS:
        raise ValueError(f"banco.tipo deve ser: {', '.join(TIPOS)}")
    return {"provedor": prov, "tipo": tipo}


def _base(prov: str) -> str:
    url = (os.environ.get(f"VIDEOIA_{prov.upper()}_URL") or URLS[prov]).rstrip("/")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"VIDEOIA_{prov.upper()}_URL inválida: {url!r}")
    return url


def _chave(prov: str) -> str:
    k = os.environ.get(CHAVES[prov], "")
    if not k:
        raise ValueError(f"Defina a chave do {prov.capitalize()} na variável de ambiente {CHAVES[prov]} "
                         f"(cadastro gratuito no site do {prov.capitalize()}). Ela nunca é lida do roteiro.")
    return k


def _orientacao(w: int, h: int) -> str:
    return "landscape" if w > h * 1.1 else "portrait" if h > w * 1.1 else "square"


def _inteiro(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _pexels_video(j, w, h) -> list[Achado]:
    out = []
    for v in j.get("videos") or []:
        arqs = [f for f in v.get("video_files") or []
                if str(f.get("file_type", "")).endswith("mp4") and f.get("link") and _inteiro(f.get("width"))]
        if not arqs:
            continue
        # o menor arquivo que ainda cobre a tela (até 1920 px); senão, o maior que houver
        ok = sorted((f for f in arqs if min(w, 1920) <= max(_inteiro(f["width"]), _inteiro(f.get("height")))
                     <= 2600), key=lambda f: _inteiro(f["width"]))
        f = ok[0] if ok else max(arqs, key=lambda f: _inteiro(f["width"]))
        out.append(Achado("pexels", "video", str(v.get("id")), f["link"],
                          str((v.get("user") or {}).get("name", "")), str(v.get("url", "")),
                          float(v.get("duration") or 0), _inteiro(f["width"]), _inteiro(f.get("height")),
                          str(v.get("image") or "")))
    return out


def _pexels_foto(j, w, h) -> list[Achado]:
    out = []
    for p in j.get("photos") or []:
        src = p.get("src") or {}
        url = src.get("large2x") or src.get("large") or src.get("original")
        if url:
            out.append(Achado("pexels", "foto", str(p.get("id")), url, str(p.get("photographer", "")),
                              str(p.get("url", "")), 0, _inteiro(p.get("width")), _inteiro(p.get("height")),
                              str(src.get("medium") or src.get("small") or "")))
    return out


def _pixabay_video(j, w, h) -> list[Achado]:
    out = []
    for v in j.get("hits") or []:
        tams = [t for t in (v.get("videos") or {}).values() if isinstance(t, dict) and t.get("url")]
        if not tams:
            continue
        ok = sorted((t for t in tams if _inteiro(t.get("width")) >= min(w, 1280)), key=lambda t: _inteiro(t["width"]))
        t = ok[0] if ok else max(tams, key=lambda t: _inteiro(t.get("width")))
        out.append(Achado("pixabay", "video", str(v.get("id")), t["url"], str(v.get("user", "")),
                          str(v.get("pageURL", "")), float(v.get("duration") or 0),
                          _inteiro(t.get("width")), _inteiro(t.get("height")),
                          str(next((x.get("thumbnail") for x in (v.get("videos") or {}).values()
                                    if isinstance(x, dict) and x.get("thumbnail")), ""))))
    return out


def _pixabay_foto(j, w, h) -> list[Achado]:
    out = []
    for p in j.get("hits") or []:
        url = p.get("largeImageURL") or p.get("webformatURL")
        if url:
            out.append(Achado("pixabay", "foto", str(p.get("id")), url, str(p.get("user", "")),
                              str(p.get("pageURL", "")), 0, _inteiro(p.get("imageWidth")),
                              _inteiro(p.get("imageHeight")),
                              str(p.get("webformatURL") or p.get("previewURL") or "")))
    return out


def buscar(cfg: dict, termos: str, w: int, h: int, quantos: int = 15) -> list[Achado]:
    """Procura no banco. Levanta ValueError (chave/endereço) ou RuntimeError (rede/serviço)."""
    import requests

    prov, tipo = cfg["provedor"], cfg["tipo"]
    termos = re.sub(r"\s+", " ", termos or "").strip()[:100]
    if not termos:
        return []
    base, ori = _base(prov), _orientacao(w, h)
    chave = _chave(prov)
    if prov == "pexels":
        rota = "/videos/search" if tipo == "video" else "/v1/search"
        params, cab = {"query": termos, "per_page": quantos, "orientation": ori}, {"Authorization": chave}
        conv = _pexels_video if tipo == "video" else _pexels_foto
    else:
        rota = "/api/videos/" if tipo == "video" else "/api/"
        params = {"key": chave, "q": termos, "per_page": max(3, quantos), "safesearch": "true"}
        if tipo == "foto":
            params.update(image_type="photo", orientation={"landscape": "horizontal", "portrait": "vertical"}.get(ori, "all"))
        cab = {}
        conv = _pixabay_video if tipo == "video" else _pixabay_foto
    try:
        r = requests.get(base + rota, params=params, headers=cab, timeout=30)
    except requests.RequestException as e:
        raise RuntimeError(f"sem conexão com o {prov} ({type(e).__name__})") from None
    if r.status_code in (401, 403):
        raise ValueError(f"o {prov.capitalize()} recusou a chave ({r.status_code}); confira {CHAVES[prov]}.")
    if r.status_code >= 400:
        raise RuntimeError(f"o {prov.capitalize()} respondeu {r.status_code}")
    try:
        achados = conv(r.json(), w, h)
    except (ValueError, AttributeError):
        raise RuntimeError(f"resposta inesperada do {prov.capitalize()}") from None
    # orientação errada (um vídeo vertical numa cena horizontal) vira corte feio: fica por último
    def casa(a):
        return a.largura <= 0 or a.altura <= 0 or _orientacao(a.largura, a.altura) == ori
    return [a for a in achados if casa(a)] + [a for a in achados if not casa(a)]


def _baixar(url: str, destino: Path, limite: int):
    import requests

    if urlparse(url).scheme not in ("http", "https"):
        raise RuntimeError("endereço de arquivo inválido na resposta do banco")

    def escrever(tmp):
        total = 0
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for pedaco in r.iter_content(256 * 1024):
                    util.verificar()
                    total += len(pedaco)
                    if total > limite:
                        raise RuntimeError("arquivo do banco grande demais")
                    f.write(pedaco)
        if total == 0:
            raise RuntimeError("o banco devolveu um arquivo vazio")

    util.escrever_atomico(destino, escrever)


class Banco:
    """Busca e guarda no cache a mídia das cenas com `busca:`."""

    def __init__(self, cfg, pasta_trabalho: Path):
        self.cfg = validar_config(cfg)
        self.pasta = pasta_trabalho
        self.usados: set = set()           # (provedor, id): cenas parecidas não repetem o mesmo clipe
        self.avisos: list[str] = []

    def verificar(self):
        _chave(self.cfg["provedor"])
        _base(self.cfg["provedor"])

    def chave(self, idx: int, termos: str, w: int, h: int) -> str:
        return util.hash_curto(self.cfg["provedor"], self.cfg["tipo"], termos.strip().lower(), w, h)

    def _caminho(self, idx, termos, w, h, tipo):
        return self.pasta / f"banco_{idx:02d}_{self.chave(idx, termos, w, h)}.{'mp4' if tipo == 'video' else 'jpg'}"

    def pronto(self, idx, termos, w, h) -> Path | None:
        p = self._caminho(idx, termos, w, h, self.cfg["tipo"])
        return p if p.is_file() else None

    def obter(self, idx: int, termos: str, w: int, h: int) -> Path | None:
        """Caminho da mídia (do cache ou recém-baixada); None se nada serviu (já avisou)."""
        ja = self.pronto(idx, termos, w, h)
        if ja:
            self._lembrar(ja)
            return ja
        try:
            achados = buscar(self.cfg, termos, w, h)
        except ValueError:
            raise                                   # chave/endereço errados: o usuário precisa corrigir
        except RuntimeError as e:
            self.avisos.append(f"Cena {idx}: banco de mídia indisponível ({e}); usei a imagem gerada.")
            return None
        novos = [a for a in achados if (a.provedor, a.id) not in self.usados]
        for a in (novos or achados):
            destino = self._caminho(idx, termos, w, h, a.tipo)
            try:
                _baixar(a.url, destino, LIMITE_VIDEO if a.tipo == "video" else LIMITE_FOTO)
                if a.tipo == "foto":
                    from PIL import Image
                    Image.open(destino).verify()
                else:
                    util.duracao(destino)           # ffprobe confirma que é um vídeo de verdade
            except util.Cancelado:
                raise
            except Exception:
                destino.unlink(missing_ok=True)
                continue
            destino.with_suffix(".json").write_text(json.dumps(asdict(a), ensure_ascii=False), encoding="utf-8")
            self.usados.add((a.provedor, a.id))
            return destino
        self.avisos.append(f"Cena {idx}: nada encontrado no banco para “{termos}”; usei a imagem gerada.")
        return None

    def _lembrar(self, arquivo: Path):
        try:
            a = json.loads(arquivo.with_suffix(".json").read_text(encoding="utf-8"))
            self.usados.add((a["provedor"], str(a["id"])))
        except (OSError, ValueError, KeyError):
            pass

    def escrever_creditos(self, usados: list[Path]) -> Path | None:
        linhas = []
        for arq in usados:
            try:
                a = json.loads(arq.with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            linhas.append(f"{arq.name}: {a['provedor'].capitalize()}, de {a.get('autor') or 'autor desconhecido'}"
                          f" — {a.get('pagina') or ''}".rstrip(" —"))
        if not linhas:
            return None
        destino = self.pasta / "banco_creditos.txt"
        destino.write_text("Mídia de banco usada neste vídeo (confira as licenças antes de publicar):\n"
                           + "\n".join(linhas) + "\n", encoding="utf-8")
        return destino


def baixar_achado(a: Achado, destino: Path):
    """Baixa e confere UM achado escolhido a dedo (foto: Pillow abre; vídeo: ffprobe lê). Apaga o que não servir."""
    try:
        _baixar(a.url, destino, LIMITE_VIDEO if a.tipo == "video" else LIMITE_FOTO)
        if a.tipo == "foto":
            from PIL import Image
            Image.open(destino).verify()
        else:
            util.duracao(destino)
    except util.Cancelado:
        destino.unlink(missing_ok=True)
        raise
    except Exception as e:
        destino.unlink(missing_ok=True)
        raise RuntimeError(f"não consegui baixar essa opção do banco ({type(e).__name__})") from None


def miniatura(url: str, limite: int = 2 * 1024 * 1024) -> tuple[bytes, str]:
    """(bytes, tipo) da miniatura de um achado. Só serve endereços que vieram da resposta do próprio banco."""
    import requests
    if urlparse(url).scheme not in ("http", "https"):
        raise RuntimeError("miniatura inválida")
    try:
        with requests.get(url, stream=True, timeout=20) as r:
            r.raise_for_status()
            tipo = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if tipo not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
                raise RuntimeError("a miniatura não é uma imagem")
            dados = b""
            for pedaco in r.iter_content(64 * 1024):
                dados += pedaco
                if len(dados) > limite:
                    raise RuntimeError("miniatura grande demais")
    except requests.RequestException as e:
        raise RuntimeError(f"miniatura indisponível ({type(e).__name__})") from None
    return dados, tipo
