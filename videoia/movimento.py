"""Imagem -> vídeo por IA (módulo 3), via um workflow do ComfyUI que você mesmo exporta.

O workflow recebe a imagem da cena em {{imagem}} e devolve um clipe curto (2-5 s). Esse clipe é
ajustado à duração da cena (vai-e-volta, congelar ou desacelerar) em animacao.renderizar_video.
Se a IA falhar, a cena continua com a câmera virtual: um vídeo nunca deixa de sair por isso.
"""
from pathlib import Path

from . import comfy, imagens, util


def ativo(r, cena) -> bool:
    """A cena deve ser animada por IA? (a cena manda; senão vale video_ia.todas)"""
    if cena.video or not r.video_ia:
        return False
    if cena.movimento_ia is not None:
        return cena.movimento_ia
    return bool(r.video_ia.get("todas"))


def algum_ativo(r) -> bool:
    return any(ativo(r, c) for c in r.cenas)


def velocidade_para(ajuste: str, dur_ia: float, dur_cena: float) -> float:
    """'desacelerar' estica o clipe até a cena (no máximo 2x mais lento; o resto congela)."""
    if ajuste == "desacelerar" and 0 < dur_ia < dur_cena:
        return max(0.5, dur_ia / dur_cena)
    return 1.0


class GeradorMovimento:
    def __init__(self, roteiro, gerador: "imagens.GeradorImagens"):
        self.r = roteiro
        self.cfg = dict(roteiro.video_ia)
        # sem endereço próprio, usa o do ComfyUI das imagens (o mais comum: um só servidor)
        if not self.cfg.get("url") and gerador.cfg.get("url") and gerador.motor == "comfyui":
            self.cfg["url"] = gerador.cfg["url"]
        if not self.cfg.get("intervalo") and gerador.cfg.get("intervalo"):
            self.cfg["intervalo"] = gerador.cfg["intervalo"]
        self.gerador = gerador
        self.pasta = roteiro.pasta
        self.avisos: list[str] = []

    @property
    def ajuste(self) -> str:
        return self.cfg["ajuste"]

    def _workflow(self) -> dict:
        if not self.cfg.get("workflow"):
            raise ValueError("Falta video_ia.workflow (JSON do ComfyUI exportado com “Save (API Format)”).")
        wf = comfy.carregar_workflow(self.pasta, self.cfg["workflow"])
        if "imagem" not in comfy.marcadores_de(wf):
            raise ValueError("O workflow de vídeo precisa de um campo {{imagem}} (nó LoadImage) para "
                             "receber a imagem da cena.")
        return wf

    def verificar(self):
        """Falhas de configuração aparecem antes de gastar tempo gerando imagens."""
        if any(c.movimento_ia for c in self.r.cenas) and not self.r.video_ia:
            raise ValueError("Há cena com 'movimento_ia', mas falta o bloco 'video_ia' com o workflow do "
                             "ComfyUI (veja exemplos/workflows/).")
        if not algum_ativo(self.r):
            return
        comfy.url_base(self.cfg)
        self._workflow()

    def _pedido(self, idx, cena, w, h):
        ped = self.gerador.pedido(idx, cena, self.r.estilo_visual, w, h)
        texto = cena.movimento_prompt or ped.prompt
        return ped, texto

    def chave(self, idx, cena, imagem: Path, w, h) -> str:
        ped, texto = self._pedido(idx, cena, w, h)
        f = (self.pasta / str(self.cfg.get("workflow", ""))).expanduser()
        wf = util.hash_curto(f.read_bytes()) if f.is_file() else ""
        cfg = sorted((k, v) for k, v in self.cfg.items() if k not in ("url", "ajuste", "todas", "intervalo", "tempo_limite"))
        return util.hash_curto(imagem.name, imagem.stat().st_size, texto, ped.semente, w, h, cfg, wf)

    def gerar(self, idx, cena, imagem: Path, w, h, destino: Path) -> Path | None:
        """Devolve o .mp4 da IA, ou None se falhar (aí a cena usa a câmera virtual)."""
        if destino.exists():
            return destino
        ped, texto = self._pedido(idx, cena, w, h)
        wf = self._workflow()
        escala = min(1.0, float(self.cfg.get("lado_max", 768)) / max(w, h))
        var = {"prompt": texto, "negativo": str(self.cfg.get("negativo", self.gerador.cfg.get("negativo", ""))),
               "semente": int(ped.semente), "largura": imagens._multiplo(w * escala),
               "altura": imagens._multiplo(h * escala), "quadros": int(self.cfg["quadros"]),
               "fps": self.cfg["fps"], "referencia": "", "imagem": ""}
        try:
            var["imagem"] = comfy.enviar_imagem(self.cfg, imagem)
            saidas = comfy.executar(self.cfg, comfy.preencher(wf, var),
                                    timeout=float(self.cfg.get("tempo_limite", 1800)),
                                    intervalo=self.cfg.get("intervalo"))
            item = next((s for s in saidas if str(s["filename"]).lower().endswith(comfy.EXT_VIDEO)), None)
            if item is None:
                raise RuntimeError("o workflow não devolveu vídeo (saiu: "
                                   + (", ".join(s["filename"] for s in saidas) or "nada")
                                   + "). Use um nó que salve vídeo/GIF, como o VHS_VideoCombine.")
            dados = comfy.baixar(self.cfg, item)
            bruto = destino.with_name(destino.stem + ".bruto" + Path(item["filename"]).suffix.lower())
            try:
                bruto.write_bytes(dados)
                util.escrever_atomico(destino, lambda tmp: util.rodar(
                    ["ffmpeg", "-y", "-v", "error", "-i", bruto, "-an", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                     "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", 14, tmp]))
            finally:
                bruto.unlink(missing_ok=True)
            return destino
        except (ValueError, util.Cancelado):
            raise
        except Exception as e:
            self.avisos.append(f"Cena {idx}: o movimento por IA falhou ({str(e)[:200]}); "
                               "usei a câmera virtual nesta cena.")
            return None
