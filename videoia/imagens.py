"""Geração das imagens de cada cena.

Provedores (`--imagens` ou `imagens: {provedor: ...}` no roteiro):
  pollinations -> IA generativa gratuita via web (sem chave de API)
  a1111        -> Stable Diffusion local (AUTOMATIC1111/Forge com a opção --api)
  openai       -> API paga "estilo OpenAI" (/images/generations e /images/edits)
  comfyui      -> ComfyUI local rodando o SEU workflow (qualquer modelo, LoRA, IP-Adapter...; veja comfy.py)
  procedural   -> arte abstrata gerada localmente (offline, serve de reserva)
  auto         -> tenta pollinations; se falhar, usa procedural

SEGURANÇA: chaves de API vêm SÓ de variáveis de ambiente (OPENAI_API_KEY ou
VIDEOIA_API_KEY) e o endereço da API paga só de VIDEOIA_IMAGENS_URL; nada disso é lido
do YAML, para que um roteiro de terceiros não consiga mandar a sua chave para outro lugar.

Personagens: a descrição de cada personagem presente na cena entra no prompt, e a
semente fixa (se houver) é reaproveitada. Imagem de referência é usada onde o
provedor suporta (openai: /images/edits; a1111: ControlNet/IP-Adapter configurado).
Isso AJUDA a manter o personagem parecido, mas não garante o mesmo rosto em toda cena.
"""
import base64
import colorsys
import io
import unicodedata
import os
import random
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlparse

from . import util

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

MOTORES = ("auto", "pollinations", "a1111", "openai", "comfyui", "procedural")
URL_OPENAI = "https://api.openai.com/v1"
URL_A1111 = "http://127.0.0.1:7860"

PALETAS = [
    (("mar", "oceano", "água", "agua", "ocean", "sea", "praia"),
     [(8, 40, 90), (20, 120, 190), (120, 210, 230)]),
    (("fogo", "sol", "deserto", "pôr", "sunset", "fire", "vulcão", "vulcao"),
     [(70, 10, 20), (230, 100, 30), (250, 200, 90)]),
    (("floresta", "natureza", "planta", "verde", "forest", "jungle", "campo", "fazenda"),
     [(10, 50, 30), (40, 140, 70), (190, 230, 120)]),
    (("noite", "espaço", "espaco", "estrela", "galáxia", "galaxia", "space", "universo", "lua"),
     [(8, 6, 30), (60, 30, 120), (180, 120, 230)]),
    (("café", "cafe", "coffee", "madeira", "outono", "chocolate"),
     [(40, 22, 12), (130, 80, 40), (230, 180, 120)]),
    (("cidade", "tecnologia", "futuro", "neon", "city", "tech", "robô", "robo"),
     [(10, 10, 35), (0, 150, 200), (240, 60, 170)]),
]


def _paleta(prompt: str, rng: random.Random):
    p = prompt.lower()
    for chaves, cores in PALETAS:
        if any(c in p for c in chaves):
            return cores
    h = rng.random()
    def hsv(h, s, v):
        return tuple(int(255 * x) for x in colorsys.hsv_to_rgb(h % 1, s, v))
    return [hsv(h, 0.8, 0.25), hsv(h + 0.08, 0.7, 0.65), hsv(h + 0.16, 0.45, 0.95)]


def _procedural(prompt, w, h, destino: Path, semente: int):
    rng = random.Random(f"{prompt}|{semente}")
    cores = np.array(_paleta(prompt, rng), dtype=np.float32)
    w2, h2 = max(64, w // 2), max(64, h // 2)

    yy = np.linspace(0, 1, h2)[:, None]
    xx = np.linspace(0, 1, w2)[None, :]
    t = np.clip(0.75 * yy + 0.25 * xx, 0, 1)
    t3 = t[..., None]
    img = np.where(
        t3 < 0.5,
        cores[0] + (cores[1] - cores[0]) * (t3 / 0.5),
        cores[1] + (cores[2] - cores[1]) * ((t3 - 0.5) / 0.5),
    )
    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")

    camada = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    for _ in range(16):
        r = rng.uniform(0.05, 0.22) * min(w2, h2)
        cx, cy = rng.uniform(0, w2), rng.uniform(0, h2)
        cor = tuple(int(c) for c in cores[rng.randrange(3)]) + (rng.randint(50, 130),)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=cor)
    camada = camada.filter(ImageFilter.GaussianBlur(min(w2, h2) * 0.02))
    base = Image.alpha_composite(base, camada)

    # vinheta suave
    vig = np.sqrt(((xx - 0.5) ** 2 + (yy - 0.5) ** 2)) * 1.25
    vig = np.clip(1 - vig ** 2 * 0.6, 0.45, 1)[..., None]
    arr = np.asarray(base.convert("RGB"), dtype=np.float32) * vig
    out = Image.fromarray(arr.astype(np.uint8)).resize((w, h), Image.LANCZOS)
    out.save(destino)


# ------------------------------------------------------------------ provedores


@dataclass
class Pedido:
    """Tudo o que um provedor precisa para gerar uma imagem."""
    prompt: str
    negativo: str
    w: int
    h: int
    semente: int
    referencias: list[Path] = field(default_factory=list)
    cfg: dict = field(default_factory=dict)       # configuração do roteiro (`imagens:`)
    pasta: Path = Path(".")                       # pasta do roteiro (para achar workflows)


def _salvar_bytes(dados: bytes, destino: Path):
    Image.open(io.BytesIO(dados)).convert("RGB").save(destino)


def _pollinations(prompt, w, h, destino: Path, semente: int):
    import requests

    escala = min(1.0, 1280 / max(w, h))
    gw, gh = int(w * escala) // 8 * 8, int(h * escala) // 8 * 8
    url = "https://image.pollinations.ai/prompt/" + quote(prompt)
    params = dict(width=gw, height=gh, seed=semente, nologo="true", model="flux")
    ultimo = None
    for tentativa in range(3):
        try:
            r = requests.get(url, params=params, timeout=120)
            r.raise_for_status()
            _salvar_bytes(r.content, destino)
            return
        except Exception as e:
            ultimo = e
            time.sleep(2 * (tentativa + 1))
    raise RuntimeError(f"pollinations falhou: {ultimo}")


def _url_a1111(cfg) -> str:
    url = str(cfg.get("url") or os.environ.get("VIDEOIA_A1111_URL") or URL_A1111).rstrip("/")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"imagens.url inválida: {url!r} (use http://endereço:porta)")
    return url


def _multiplo(v, m=8, minimo=256):
    return max(minimo, int(v) // m * m)


def _a1111(ped: Pedido, destino: Path):
    """Stable Diffusion local: POST /sdapi/v1/txt2img (AUTOMATIC1111 ou Forge, com --api)."""
    import requests

    cfg = ped.cfg
    escala = min(1.0, float(cfg.get("lado_max", 768)) / max(ped.w, ped.h))
    corpo = {
        "prompt": ped.prompt, "negative_prompt": ped.negativo,
        "width": _multiplo(ped.w * escala), "height": _multiplo(ped.h * escala),
        "seed": ped.semente, "steps": int(cfg.get("passos", 25)),
        "cfg_scale": float(cfg.get("cfg", 7)), "batch_size": 1, "n_iter": 1,
    }
    if cfg.get("amostrador"):
        corpo["sampler_name"] = str(cfg["amostrador"])
    if cfg.get("modelo"):
        corpo["override_settings"] = {"sd_model_checkpoint": str(cfg["modelo"])}
    cn = cfg.get("controlnet")
    if ped.referencias and isinstance(cn, dict) and cn.get("modelo"):
        # extensão sd-webui-controlnet com IP-Adapter: a referência guia o personagem
        ref = base64.b64encode(ped.referencias[0].read_bytes()).decode()
        corpo["alwayson_scripts"] = {"controlnet": {"args": [{
            "image": ref, "module": str(cn.get("modulo", "ip-adapter_clip_sd15")),
            "model": str(cn["modelo"]), "weight": float(cn.get("peso", 0.8)),
            "enabled": True}]}}
    r = requests.post(_url_a1111(cfg) + "/sdapi/v1/txt2img", json=corpo, timeout=600)
    r.raise_for_status()
    imgs = r.json().get("images") or []
    if not imgs:
        raise RuntimeError("o Stable Diffusion não devolveu imagem")
    _salvar_bytes(base64.b64decode(imgs[0].split(",", 1)[-1]), destino)


def _chave_api() -> str:
    k = os.environ.get("OPENAI_API_KEY") or os.environ.get("VIDEOIA_API_KEY")
    if not k:
        raise ValueError("Defina a chave da API na variável de ambiente OPENAI_API_KEY "
                         "(ou VIDEOIA_API_KEY). Ela nunca é lida do roteiro.")
    return k


def _tamanho_openai(modelo, w, h, cfg):
    if cfg.get("tamanho"):
        return str(cfg["tamanho"])
    paisagem, retrato = w > h * 1.1, h > w * 1.1
    if "dall-e-3" in modelo:
        return "1792x1024" if paisagem else "1024x1792" if retrato else "1024x1024"
    if "dall-e-2" in modelo:
        return "1024x1024"
    return "1536x1024" if paisagem else "1024x1536" if retrato else "1024x1024"


def _openai(ped: Pedido, destino: Path):
    """API estilo OpenAI. Sem referência: /images/generations. Com: /images/edits."""
    import requests

    cfg = ped.cfg
    modelo = str(cfg.get("modelo") or "gpt-image-1")
    base = (os.environ.get("VIDEOIA_IMAGENS_URL") or URL_OPENAI).rstrip("/")
    cab = {"Authorization": f"Bearer {_chave_api()}"}
    tam = _tamanho_openai(modelo, ped.w, ped.h, cfg)
    prompt = ped.prompt + (f". Evite: {ped.negativo}" if ped.negativo else "")
    if ped.referencias and "dall-e" not in modelo:
        arquivos = [("image[]", (p.name, p.read_bytes(), "image/png" if p.suffix.lower() == ".png" else "image/jpeg"))
                    for p in ped.referencias[:4]]
        r = requests.post(base + "/images/edits", headers=cab, timeout=600, files=arquivos,
                          data={"model": modelo, "prompt": prompt, "size": tam, "n": "1"})
    else:
        corpo = {"model": modelo, "prompt": prompt, "size": tam, "n": 1}
        if "dall-e" in modelo:
            corpo["response_format"] = "b64_json"
        r = requests.post(base + "/images/generations", headers={**cab, "Content-Type": "application/json"},
                          json=corpo, timeout=600)
    if r.status_code >= 400:
        try:
            detalhe = r.json().get("error", {}).get("message", "")
        except ValueError:
            detalhe = r.text[:200]
        raise RuntimeError(f"API de imagens respondeu {r.status_code}: {detalhe}")
    item = (r.json().get("data") or [{}])[0]
    if item.get("b64_json"):
        _salvar_bytes(base64.b64decode(item["b64_json"]), destino)
    elif item.get("url"):
        g = requests.get(item["url"], timeout=120)
        g.raise_for_status()
        _salvar_bytes(g.content, destino)
    else:
        raise RuntimeError("a API não devolveu imagem")


def _comfyui(ped: Pedido, destino: Path):
    """Roda o workflow do ComfyUI. Com referência e `workflow_referencia`, usa esse workflow."""
    from . import comfy
    cfg = ped.cfg
    caminho = (cfg.get("workflow_referencia") if ped.referencias else None) or cfg.get("workflow")
    if not caminho:
        raise ValueError("Falta imagens.workflow (JSON exportado do ComfyUI com “Save (API Format)”).")
    wf = comfy.carregar_workflow(ped.pasta, caminho)
    escala = min(1.0, float(cfg.get("lado_max", 1024)) / max(ped.w, ped.h))
    var = {"prompt": ped.prompt, "negativo": ped.negativo, "semente": int(ped.semente),
           "largura": _multiplo(ped.w * escala), "altura": _multiplo(ped.h * escala),
           "referencia": "", "imagem": ""}
    usados = comfy.marcadores_de(wf)
    if "referencia" in usados:
        if not ped.referencias:
            raise ValueError("O workflow usa {{referencia}}, mas esta cena não tem personagem com imagem de "
                             "referência. Dê uma `referencia:` ao personagem ou use `workflow_referencia` "
                             "(com referência) e `workflow` (sem).")
        var["referencia"] = comfy.enviar_imagem(cfg, ped.referencias[0])
    saidas = comfy.executar(cfg, comfy.preencher(wf, var), timeout=float(cfg.get("tempo_limite", 900)))
    item = next((i for i in saidas if str(i["filename"]).lower().endswith(comfy.EXT_IMAGEM)), None)
    if item is None:
        raise RuntimeError("o workflow não devolveu uma imagem (saiu: " + ", ".join(i["filename"] for i in saidas) + ")")
    _salvar_bytes(comfy.baixar(cfg, item), destino)


SUPORTA_REFERENCIA = {"openai": True, "a1111": "controlnet", "comfyui": "workflow",
                      "pollinations": False, "procedural": False}


# ------------------------------------------------------------------ gerador


def slug(nome: str) -> str:
    """Nome de arquivo seguro para um personagem: “José da Silva” -> jose_da_silva."""
    base = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_") or "personagem"


def _cita(texto: str, nome: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(nome) + r"(?!\w)", texto, re.IGNORECASE))


class GeradorImagens:
    def __init__(self, motor="auto", semente=7, pasta_roteiro: Path = Path("."), roteiro=None):
        self.roteiro = roteiro
        cfg = dict(getattr(roteiro, "imagens", None) or {})
        # a linha de comando vale mais que o roteiro; "auto" cede ao roteiro
        if motor == "auto" and cfg.get("provedor"):
            motor = str(cfg["provedor"]).lower()
        if motor not in MOTORES:
            raise ValueError(f"imagens.provedor deve ser: {', '.join(MOTORES)}")
        self.motor = motor
        self.cfg = cfg
        self.semente = semente
        self.pasta = pasta_roteiro
        self._web_ok = True
        self.avisos: list[str] = []
        self._avisou_ref = False

    # -- validações antes de gastar tempo
    def verificar(self):
        if self.motor == "openai":
            _chave_api()
        if self.motor == "a1111":
            _url_a1111(self.cfg)
        if self.motor == "comfyui":
            from . import comfy
            comfy.url_base(self.cfg)
            for chave in ("workflow", "workflow_referencia"):
                if self.cfg.get(chave):
                    comfy.carregar_workflow(self.pasta, self.cfg[chave])
            if not self.cfg.get("workflow") and not self.cfg.get("workflow_referencia"):
                raise ValueError("Falta imagens.workflow (JSON exportado do ComfyUI com “Save (API Format)”).")
        if self.roteiro is not None:
            for p in self.roteiro.personagens.values():
                if p.referencia and not (self.pasta / p.referencia).expanduser().is_file():
                    raise ValueError(f"Personagem {p.nome}: imagem de referência não encontrada: "
                                     f"{self.pasta / p.referencia}")

    # -- personagens presentes numa cena
    def personagens_da_cena(self, cena) -> list:
        r = self.roteiro
        if r is None or not r.personagens:
            return []
        if cena.personagens is not None:
            return [r.personagem(n) for n in cena.personagens]
        texto = f"{cena.visual} {cena.narracao}"
        return [p for p in r.personagens.values() if _cita(texto, p.nome)]

    def pedido(self, idx, cena, estilo, w, h) -> Pedido:
        pers = self.personagens_da_cena(cena)
        partes = [cena.visual] + [f"{p.nome}: {p.descricao}" if p.descricao else p.nome
                                  for p in pers if p.descricao]
        partes.append(estilo)
        fixas = [p.semente for p in pers if p.semente is not None]
        if cena.semente is not None:
            semente = cena.semente
        else:
            semente = fixas[0] if len(pers) == 1 and fixas else self.semente + idx
        refs = [f for f in (self.referencia_de(p) for p in pers) if f]
        return Pedido(prompt=", ".join(x for x in partes if x),
                      negativo=str(self.cfg.get("negativo", "")), w=w, h=h, semente=semente,
                      referencias=refs, cfg=self.cfg, pasta=self.pasta)

    def chave(self, idx, cena, estilo, w, h) -> str:
        """Identifica a imagem no cache: muda quando prompt, semente, provedor ou referência mudam."""
        ped = self.pedido(idx, cena, estilo, w, h)
        refs = [(p.name, p.stat().st_size if p.exists() else 0) for p in ped.referencias]
        cfg = {k: v for k, v in self.cfg.items() if k != "provedor"}
        # editar o workflow muda a imagem: o conteúdo dele entra na chave, não só o nome do arquivo
        wfs = []
        for chave in ("workflow", "workflow_referencia"):
            if self.motor == "comfyui" and self.cfg.get(chave):
                f = (self.pasta / str(self.cfg[chave])).expanduser()
                wfs.append(util.hash_curto(f.read_bytes()) if f.is_file() else "")
        return util.hash_curto(ped.prompt, ped.negativo, ped.semente, w, h, self.motor,
                               sorted(cfg.items(), key=str), refs, wfs)

    def gerar(self, idx, cena, estilo, w, h, destino: Path) -> Path:
        # imagem própria do usuário tem prioridade
        if cena.imagem:
            origem = (self.pasta / cena.imagem).expanduser()
            if not origem.exists():
                raise FileNotFoundError(f"Cena {idx}: imagem não encontrada: {origem}")
            return origem
        if destino.exists():
            return destino

        ped = self.pedido(idx, cena, estilo, w, h)
        reserva = destino.with_name(destino.stem + "_proc.png")   # nunca se passa por IA no cache

        if ped.referencias and not SUPORTA_REFERENCIA.get(self.motor) and not self._avisou_ref:
            self._avisou_ref = True
            self.avisos.append(
                f"O provedor “{self.motor}” não usa imagem de referência; só a descrição e a "
                "semente dos personagens ajudam a mantê-los parecidos. Para usar referências, "
                "escolha o provedor openai (ou a1111 com ControlNet/IP-Adapter, ou comfyui com workflow).")

        if self._ia(ped, destino, f"Cena {idx}"):
            return destino
        if not reserva.exists():
            _procedural(ped.prompt, w, h, reserva, ped.semente)
        return reserva

    def _ia(self, ped: Pedido, destino: Path, rotulo: str) -> bool:
        """Gera por IA. False = não havia IA disponível (modo auto/procedural): quem chamou decide a reserva."""
        if self.motor in ("auto", "pollinations") and self._web_ok:
            try:
                _pollinations(ped.prompt, ped.w, ped.h, destino, ped.semente)
                return True
            except Exception as e:
                if self.motor == "pollinations":
                    raise
                self._falhou(e)
        elif self.motor in ("a1111", "openai", "comfyui"):
            try:
                {"a1111": _a1111, "openai": _openai, "comfyui": _comfyui}[self.motor](ped, destino)
                return True
            except (ValueError, util.Cancelado):
                raise
            except Exception as e:
                raise RuntimeError(f"{rotulo}: o provedor {self.motor} falhou: {e}") from None
        return False

    # -- folhas de referência dos personagens
    def pasta_referencias(self) -> Path:
        return self.pasta / "personagens"

    def referencia_de(self, p) -> Path | None:
        """Imagem de referência do personagem: a `referencia:` do roteiro ou personagens/<nome>.png."""
        if p.referencia:
            return (self.pasta / p.referencia).expanduser()
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            f = self.pasta_referencias() / (slug(p.nome) + ext)
            if f.is_file():
                return f
        return None

    def gerar_referencia(self, p, refazer=False, w=768, h=768) -> Path:
        """Retrato do personagem (rosto e figurino) para servir de referência nas cenas.

        Só vale com IA de verdade: uma imagem abstrata de reserva não serve de referência."""
        existente = self.referencia_de(p)
        if existente and not refazer:
            return existente
        if not p.descricao:
            raise ValueError(f"Personagem {p.nome}: escreva uma `descricao:` (rosto, cabelo, roupa) para gerar a referência.")
        destino = self.pasta_referencias() / (slug(p.nome) + ".png")
        estilo = self.roteiro.estilo_visual if self.roteiro else ""
        prompt = ", ".join(x for x in (
            f"retrato de corpo inteiro de {p.nome}: {p.descricao}", "fundo neutro liso",
            "luz suave de estúdio", "olhando para a câmera", estilo) if x)
        semente = p.semente if p.semente is not None else int(util.hash_curto(p.nome), 16) % 2**31
        ped = Pedido(prompt=prompt, negativo=str(self.cfg.get("negativo", "")), w=w, h=h, semente=semente,
                     referencias=[], cfg=self.cfg, pasta=self.pasta)
        destino.parent.mkdir(parents=True, exist_ok=True)

        def escrever(tmp):
            if not self._ia(ped, Path(tmp), f"Personagem {p.nome}"):
                raise RuntimeError(
                    f"Personagem {p.nome}: não há provedor de IA disponível agora"
                    + (f" ({self.avisos[-1]})" if self.avisos else "")
                    + ". Configure imagens.provedor (a1111, openai ou comfyui) ou ponha a sua imagem em "
                    + f"{self.pasta_referencias() / (slug(p.nome) + '.png')}.")
        util.escrever_atomico(destino, escrever)
        return destino

    def _falhou(self, e):
        self._web_ok = False
        motivo = type(e).__name__ if len(str(e)) > 160 else str(e)
        self.avisos.append(
            f"Geração de imagem por IA indisponível ({motivo}). "
            "Usando imagens procedurais (abstratas) como reserva.")
