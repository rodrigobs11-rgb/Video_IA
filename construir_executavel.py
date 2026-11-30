"""Gera o executável do videoia com PyInstaller (pasta `dist/videoia/`).

Uso:   python construir_executavel.py
Faz:   instala o PyInstaller se faltar, empacota o programa e o editor, e põe FFmpeg/FFprobe em
       dist/videoia/ffmpeg/: copia os do PATH ou, se não houver, baixa do FFmpeg-Builds (Windows/Linux).
O executável só roda no sistema em que foi gerado: .exe só se gera no Windows (ou pelo GitHub Actions).
"""
import platform
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
EXE = ".exe" if platform.system() == "Windows" else ""


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(RAIZ / "requirements.txt")])
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "videoia",
           "--console", "--paths", str(RAIZ),
           "--add-data", f"{RAIZ / 'videoia' / 'web'}{';' if EXE else ':'}videoia/web",
           "--add-data", f"{RAIZ / 'exemplos'}{';' if EXE else ':'}exemplos",
           "--collect-submodules", "videoia", "--collect-all", "edge_tts",
           "--hidden-import", "scipy.signal", "--hidden-import", "scipy.ndimage",
           "--exclude-module", "pkg_resources", "--exclude-module", "setuptools",
           str(RAIZ / "videoia_app.py")]
    subprocess.check_call(cmd, cwd=RAIZ)
    destino = RAIZ / "dist" / "videoia" / "ffmpeg"
    destino.mkdir(parents=True, exist_ok=True)
    faltam = []
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        for nome in ("ffmpeg", "ffprobe"):
            shutil.copy2(shutil.which(nome), destino / (nome + EXE))
    else:
        sys.path.insert(0, str(RAIZ))
        from videoia import ffmpeg_baixar
        try:
            ffmpeg_baixar.instalar(destino=destino)
        except (RuntimeError, ValueError, OSError) as e:
            print(f"Não consegui baixar o FFmpeg: {e}")
            faltam = ["ffmpeg", "ffprobe"]
    shutil.copy2(RAIZ / "README.md", RAIZ / "dist" / "videoia" / "LEIA-ME.md")
    print("\nPronto: dist/videoia/videoia" + EXE)
    if faltam:
        print(f"ATENÇÃO: {', '.join(faltam)} não achado(s) no PATH. Coloque ffmpeg e ffprobe em dist/videoia/ffmpeg/ "
              "(ou rode `python -m videoia --instalar-ffmpeg` e gere de novo).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
