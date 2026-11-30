import sys

from .cli import main

# o guarda é necessário: em Windows/macOS os processos paralelos reimportam este módulo
if __name__ == "__main__":
    sys.exit(main())
