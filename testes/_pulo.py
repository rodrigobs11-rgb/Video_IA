"""Pular um teste quando falta uma ferramenta opcional (Playwright, eSpeak, ffmpeg).

Sob o pytest o teste aparece como "skipped" (não como aprovado em silêncio); rodando o arquivo como script
(`python testes/<arquivo>.py`) só imprime o aviso e segue.
"""
import os


def pular(motivo: str):
    print(f"   (pulado: {motivo})")
    if "PYTEST_CURRENT_TEST" in os.environ:
        import pytest
        pytest.skip(motivo)
