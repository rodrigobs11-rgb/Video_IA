"""Ponto de entrada do executável do videoia.

- Dois cliques (sem argumentos): abre o editor visual no navegador, numa pasta de projetos
  (~/videoia), criando um projeto de exemplo se ela estiver vazia.
- Com argumentos: funciona como `python -m videoia ...` (ex.: videoia roteiro.yaml --rapido).
- Procura o FFmpeg/FFprobe ao lado do executável (pasta `ffmpeg/` ou `bin/`) antes do PATH do sistema.
"""
import multiprocessing
import os
import sys
from pathlib import Path


def _pasta_do_app() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _preparar_path() -> None:
    base = _pasta_do_app()
    extras = [str(p) for p in (base / "ffmpeg", base / "bin", base) if p.is_dir()]
    if extras:
        os.environ["PATH"] = os.pathsep.join(extras + [os.environ.get("PATH", "")])


def _console_utf8() -> None:
    for fluxo in (sys.stdout, sys.stderr):      # console do Windows (cp1252) quebraria nos acentos e emojis
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _principal() -> int:
    from videoia.cli import main
    if len(sys.argv) == 1:                      # dois cliques: abre o editor
        pasta = Path.home() / "videoia"
        pasta.mkdir(parents=True, exist_ok=True)
        os.chdir(pasta)
        sys.argv += ["--interface", str(pasta / "projeto.yaml")]
        print(f"Pasta de projetos: {pasta}\n(Para gerar por linha de comando, rode este programa com --help.)\n")
    return main() or 0


if __name__ == "__main__":
    multiprocessing.freeze_support()            # obrigatório: o render paralelo usa processos "spawn"
    _preparar_path()
    _console_utf8()
    try:
        codigo = _principal()
    except KeyboardInterrupt:
        codigo = 130
    except SystemExit as e:
        codigo = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except Exception as e:                       # janela de dois cliques não pode fechar sem mostrar o erro
        print(f"\nERRO: {type(e).__name__}: {e}")
        codigo = 1
    if codigo and getattr(sys, "frozen", False) and len(sys.argv) > 1 and sys.argv[1] == "--interface":
        input("\nPressione Enter para fechar...")
    sys.exit(codigo)
