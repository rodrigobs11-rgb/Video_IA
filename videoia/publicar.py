"""Itens para publicar um vídeo longo: capítulos do YouTube e miniatura.

  --capitulos  grava <video>_capitulos.txt com os tempos REAIS do vídeo (cole na descrição do YouTube);
  --miniatura  grava <video>_miniatura.jpg (1280x720, até 2 MB) com o título sobre uma imagem do vídeo.

Capítulos: cada cena com `capitulo: "Título"` abre um capítulo. O YouTube só mostra capítulos se o primeiro começa em
0:00, se há pelo menos 3 e se cada um tem 10 s ou mais; o programa completa o primeiro ("Início"), descarta os que
ficariam curtos demais e avisa do resto.
Miniatura: `miniatura: {cena: 3, titulo: "TEXTO"}` no roteiro escolhe a imagem (padrão: cena 1) e o texto (padrão: o título do
vídeo). O texto é desenhado por cima com contorno; a fonte vem do sistema (DejaVu, Arial ou Helvetica) e, sem nenhuma, usa a
fonte embutida do Pillow, mais feia. Confira o resultado: a imagem de uma cena nem sempre é boa como capa.
"""
import subprocess
import tempfile
from pathlib import Path

MIN_CAPITULO = 10.0
MAX_BYTES = 2 * 1024 * 1024           # limite de miniatura do YouTube
TAMANHO = (1280, 720)
FONTES = ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
          "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
          "C:/Windows/Fonts/impact.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
          "/Library/Fonts/Arial Bold.ttf", "Arial Bold.ttf", "arialbd.ttf")
IMAGENS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def _tempo(s: float, longo: bool) -> str:
    s = int(s)
    h, resto = divmod(s, 3600)
    m, sec = divmod(resto, 60)
    return f"{h}:{m:02d}:{sec:02d}" if longo else f"{m}:{sec:02d}"


def capitulos(cenas, inicios, total: float) -> tuple[list[tuple[float, str]], list[str]]:
    """([(inicio, titulo)], avisos). `cenas` precisa ter o atributo `capitulo`."""
    avisos, lista = [], []
    for c, t in zip(cenas, inicios):
        if getattr(c, "capitulo", None):
            lista.append((float(t), c.capitulo))
    if not lista:
        return [], ["nenhuma cena tem `capitulo:`; não há o que listar"]
    if lista[0][0] > 0.5:
        lista.insert(0, (0.0, "Início"))
        avisos.append("o primeiro capítulo precisa começar em 0:00: acrescentei “Início”")
    else:
        lista[0] = (0.0, lista[0][1])
    final = [lista[0]]
    for t, nome in lista[1:]:
        if t - final[-1][0] < MIN_CAPITULO:
            avisos.append(f"capítulo “{nome}” a {t - final[-1][0]:.0f} s do anterior (mínimo {MIN_CAPITULO:.0f} s): descartado")
            continue
        final.append((t, nome))
    if len(final) > 1 and total - final[-1][0] < MIN_CAPITULO:
        avisos.append(f"o último capítulo (“{final[-1][1]}”) fica com menos de {MIN_CAPITULO:.0f} s: descartado")
        final.pop()
    if len(final) < 3:
        avisos.append(f"só {len(final)} capítulo(s) válido(s): o YouTube só mostra capítulos com 3 ou mais")
    return final, avisos


def texto_capitulos(lista, total: float) -> str:
    longo = total >= 3600
    return "\n".join(f"{_tempo(t, longo)} {nome}" for t, nome in lista) + "\n"


def _fonte(tam: int):
    from PIL import ImageFont
    for f in FONTES:
        try:
            return ImageFont.truetype(f, tam)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tam)
    except TypeError:                       # Pillow antigo: sem tamanho
        return ImageFont.load_default()


def _quebrar(draw, texto: str, fonte, largura: int) -> list[str]:
    linhas, atual = [], ""
    for palavra in texto.split():
        teste = (atual + " " + palavra).strip()
        if draw.textbbox((0, 0), teste, font=fonte)[2] <= largura or not atual:
            atual = teste
        else:
            linhas.append(atual)
            atual = palavra
    return linhas + ([atual] if atual else [])


def _quadro(origem: Path, destino: Path):
    """Um quadro de um vídeo, para servir de fundo."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(origem), "-frames:v", "1", str(destino)],
                   check=True, capture_output=True)


def miniatura(origem: Path, titulo: str, destino: Path, cor: str = "#FFD400") -> Path:
    """Gera a miniatura 1280x720 JPEG (≤ 2 MB) com o título sobre `origem` (imagem ou vídeo)."""
    from PIL import Image, ImageDraw
    origem = Path(origem)
    if not origem.is_file():
        raise ValueError(f"Imagem da miniatura não encontrada: {origem}")
    with tempfile.TemporaryDirectory() as tmp:
        fonte_img = origem
        if origem.suffix.lower() not in IMAGENS:
            fonte_img = Path(tmp) / "q.png"
            _quadro(origem, fonte_img)
        img = Image.open(fonte_img).convert("RGB")
    W, H = TAMANHO
    esc = max(W / img.width, H / img.height)                    # cobre o quadro, cortando o excesso
    img = img.resize((max(W, round(img.width * esc)), max(H, round(img.height * esc))), Image.LANCZOS)
    img = img.crop(((img.width - W) // 2, (img.height - H) // 2, (img.width - W) // 2 + W, (img.height - H) // 2 + H))
    sombra = Image.new("RGBA", (W, H))                          # degradê escuro embaixo, para o texto ler bem
    d = ImageDraw.Draw(sombra)
    for y in range(H // 3, H):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(190 * (y - H // 3) / (H - H // 3))))
    img = Image.alpha_composite(img.convert("RGBA"), sombra)
    draw = ImageDraw.Draw(img)
    titulo = " ".join(str(titulo).split())[:120].upper()
    if not titulo:
        raise ValueError("A miniatura precisa de um texto (título do vídeo ou `miniatura: {titulo: ...}`).")
    margem, tam = 60, 150
    while True:
        fonte = _fonte(tam)
        linhas = _quebrar(draw, titulo, fonte, W - 2 * margem)
        alto = sum(draw.textbbox((0, 0), ln, font=fonte)[3] + 12 for ln in linhas)
        largura = max(draw.textbbox((0, 0), ln, font=fonte)[2] for ln in linhas)
        if (len(linhas) <= 3 and alto <= H * 0.5 and largura <= W - 2 * margem) or tam <= 40:
            break
        tam -= 6
    y = H - margem - alto
    for ln in linhas:
        draw.text((margem, y), ln, font=fonte, fill=cor, stroke_width=max(4, tam // 14), stroke_fill="black")
        y += draw.textbbox((0, 0), ln, font=fonte)[3] + 12
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    rgb = img.convert("RGB")
    for q in (92, 85, 75, 60):
        rgb.save(destino, "JPEG", quality=q)
        if destino.stat().st_size <= MAX_BYTES:
            break
    return destino
