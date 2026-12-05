"""Voz neural offline em português do Brasil: instala o modelo Kokoro (Apache 2.0) uma única vez.

    pip install kokoro-onnx            (pacote Python: onnxruntime e o fonemizador vão junto, sem espeak no sistema)
    python -m videoia --instalar-voz   (baixa o modelo, uns 120 MB, confere o SHA-256 e testa)

Depois disso o motor `kokoro` roda sem internet. Vozes em português do Brasil: pf_dora (feminina), pm_alex e pm_santa
(masculinas). O modelo é o `kokoro-v1.0.int8` do projeto kokoro-onnx (licença Apache 2.0), baixado do GitHub para
~/.videoia/vozes/kokoro (ou VIDEOIA_VOZES_DIR). Outros idiomas do modelo existem, mas o videoia usa só as vozes em pt-BR.

Segurança: o endereço vem só da variável de ambiente VIDEOIA_KOKORO_URL (nunca de um roteiro) e precisa ser https (http
só para localhost, nos testes). Os dois arquivos são conferidos contra o SHA-256 gravado aqui, medido em 02/12/2026 nos
arquivos da release `model-files-v1.0`: protege de download corrompido ou trocado, mas quem confirma que são os arquivos
oficiais do projeto é a própria página da release (https://github.com/thewh1teagle/kokoro-onnx/releases).
"""
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

URL_PADRAO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
MODELO = "kokoro-v1.0.int8.onnx"
VOZES = "voices-v1.0.bin"
SHA256 = {
    MODELO: "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    VOZES: "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
TAMANHO_MAX = {MODELO: 150 * 1024 * 1024, VOZES: 60 * 1024 * 1024}
LOCAIS = ("127.0.0.1", "localhost", "::1")
VOZES_PT = {"pf_dora": "f", "pm_alex": "m", "pm_santa": "m"}
NOTA = """Modelo Kokoro (kokoro-v1.0.int8.onnx e voices-v1.0.bin) do projeto kokoro-onnx, baixado de
https://github.com/thewh1teagle/kokoro-onnx/releases (model-files-v1.0). Licença Apache 2.0: uso livre, inclusive
comercial, mantendo os avisos de licença. Isto não é aconselhamento jurídico.
"""


def pasta_padrao() -> Path:
    env = os.environ.get("VIDEOIA_VOZES_DIR")
    return (Path(env).expanduser() if env else Path.home() / ".videoia" / "vozes") / "kokoro"


def arquivos(pasta=None) -> tuple[Path, Path]:
    p = Path(pasta) if pasta else pasta_padrao()
    return p / MODELO, p / VOZES


def instalado(pasta=None) -> bool:
    return all(a.is_file() and a.stat().st_size > 0 for a in arquivos(pasta))


def pacote_ok() -> bool:
    try:
        import kokoro_onnx  # noqa: F401
        return True
    except ImportError:
        return False


def _base(url=None) -> str:
    base = (url or os.environ.get("VIDEOIA_KOKORO_URL") or URL_PADRAO).rstrip("/")
    p = urlparse(base)
    if p.scheme == "https" and p.hostname or (p.scheme == "http" and p.hostname in LOCAIS):
        return base
    raise ValueError(f"VIDEOIA_KOKORO_URL inválida: {base!r} (use https://…)")


def _baixar(url: str, destino: Path, limite: int, progresso) -> str:
    import requests
    h, total = hashlib.sha256(), 0
    try:
        with requests.get(url, stream=True, timeout=60) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"o servidor respondeu {r.status_code} para {url}")
            tam = int(r.headers.get("Content-Length") or 0)
            if tam > limite:
                raise RuntimeError("arquivo maior do que o esperado para este modelo; abortei")
            marca = 0
            with open(destino, "wb") as f:
                for pedaco in r.iter_content(1 << 20):
                    total += len(pedaco)
                    if total > limite:
                        raise RuntimeError("arquivo maior do que o esperado para este modelo; abortei")
                    h.update(pedaco)
                    f.write(pedaco)
                    if total - marca >= 25 * (1 << 20):
                        marca = total
                        progresso(f"  {total / 1e6:.0f} MB" + (f" de {tam / 1e6:.0f} MB" if tam else ""))
    except requests.RequestException as e:
        raise RuntimeError(f"sem conexão para baixar o modelo ({type(e).__name__}); confira a internet") from None
    return h.hexdigest()


def testar(pasta=None) -> tuple[bool, str]:
    """(ok, mensagem): carrega o modelo e fala uma frase curta em pt-BR."""
    from . import voz
    try:
        y, sr = voz.kokoro_gerar("Olá, tudo bem?", "pf_dora", 1.0, pasta=pasta)
    except Exception as e:                                   # modelo corrompido, pacote quebrado, memória…
        return False, f"o modelo não roda neste computador ({type(e).__name__}: {str(e)[:200]})"
    if len(y) < sr // 4 or float(abs(y).max()) < 1e-3:
        return False, "o modelo rodou, mas devolveu áudio vazio"
    return True, f"fala de {len(y) / sr:.1f} s gerada ({sr} Hz)"


def instalar(pasta=None, forcar=False, progresso=print, url=None, esperado=None, validar=True) -> Path:
    """Baixa o modelo e as vozes para `pasta`. `esperado` troca os SHA-256 (só para testes)."""
    pasta = Path(pasta) if pasta else pasta_padrao()
    esperado = esperado or SHA256
    if not pacote_ok():
        raise RuntimeError("falta o pacote Python do Kokoro. Instale com: pip install kokoro-onnx (e rode de novo).")
    if instalado(pasta) and not forcar:
        ok, msg = testar(pasta) if validar else (True, "instalado")
        if ok:
            progresso(f"Voz Kokoro já instalada em {pasta} ({msg}). Use --refazer para baixar de novo.")
            return pasta
    base = _base(url)
    pasta.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pasta) as tmp:
        tmp = Path(tmp)
        for nome in (MODELO, VOZES):
            progresso(f"Baixando {nome} ...")
            real = _baixar(f"{base}/{nome}", tmp / nome, TAMANHO_MAX[nome], progresso)
            if real != esperado[nome]:
                raise RuntimeError(f"{nome} não confere com o SHA-256 esperado (download corrompido ou arquivo trocado); "
                                   "nada foi instalado, tente de novo")
        progresso("SHA-256 confere. Testando o modelo ...")
        (tmp / "ORIGEM.txt").write_text(NOTA, encoding="utf-8")
        if validar:
            ok, msg = testar(tmp)
            if not ok:
                raise RuntimeError(msg)
        else:
            msg = "não testado"
        for f in tmp.iterdir():                                # só troca depois de tudo certo
            alvo = pasta / f.name
            if alvo.exists():
                alvo.unlink()
            f.replace(alvo)
    progresso(f"Pronto: {pasta}  ({msg}). Use --voz-motor kokoro, ou deixe em auto: com o modelo instalado, ele vai primeiro.")
    return pasta
