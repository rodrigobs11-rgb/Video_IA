"""Instalação do FFmpeg a partir do FFmpeg-Builds: lista de arquivos, SHA-256, extração segura, PATH e CLI.

Usa um servidor local que imita as releases (checksums.sha256 + pacotes com `ffmpeg`/`ffprobe` de mentira),
então nada é baixado da internet. Os "FFmpeg" de mentira são scripts de shell: testes de extração/execução rodam em Linux/macOS.
"""
import hashlib
import io
import os
import sys
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from videoia import cli, ffmpeg_baixar as fb  # noqa: E402

FALSO_FFMPEG = """#!/bin/sh
case "$*" in
  *-encoders*) echo " V....D libx264  libx264 H.264"; echo " A....D aac  AAC" ;;
  *) echo "ffmpeg version n9.9-teste Copyright (c) 2000-2026 os desenvolvedores" ;;
esac
"""
SEM_X264 = FALSO_FFMPEG.replace("libx264", "libxxxx")


def _tar(arquivos: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as t:
        for nome, dados in arquivos.items():
            i = tarfile.TarInfo(nome); i.size = len(dados); i.mode = 0o644
            t.addfile(i, io.BytesIO(dados))
    return buf.getvalue()


def _zip(arquivos: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)
    return buf.getvalue()


def _pacote_linux(script=FALSO_FFMPEG, raiz="ffmpeg-n9.9-latest-linux64-gpl-9.9"):
    return _tar({f"{raiz}/bin/ffmpeg": script.encode(), f"{raiz}/bin/ffprobe": script.encode(),
                 f"{raiz}/bin/ffplay": b"nao deve ser extraido", f"{raiz}/LICENSE.txt": b"gpl"})


class Releases:
    """Servidor local no lugar de github.com/.../releases/download/latest."""

    def __init__(self, arquivos: dict, checksums: str = None):
        self.arq = dict(arquivos)
        self.checksums = checksums
        self.pedidos = []
        dono = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                dono.pedidos.append(self.path)
                nome = self.path.lstrip("/")
                if nome == "checksums.sha256":
                    corpo = (dono.checksums if dono.checksums is not None else
                             "".join(f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k, v in dono.arq.items())).encode()
                elif nome in dono.arq:
                    corpo = dono.arq[nome]
                else:
                    self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Length", str(len(corpo))); self.end_headers()
                self.wfile.write(corpo)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.srv.shutdown()


def _silencioso(_msg):
    pass


# ------------------------------------------------------------------ escolha do arquivo

def test_alvo_por_sistema_e_macos_sem_build():
    assert fb.alvo("Linux", "x86_64") == "linux64"
    assert fb.alvo("Linux", "aarch64") == "linuxarm64"
    assert fb.alvo("Windows", "AMD64") == "win64"
    assert fb.alvo("Windows", "ARM64") == "winarm64"
    assert fb.alvo("Darwin", "arm64") is None and fb.alvo("Linux", "i686") is None


def test_escolher_pega_a_versao_estavel_mais_nova_gpl_sem_shared_e_cai_na_master():
    h = lambda n: hashlib.sha256(n.encode()).hexdigest()  # noqa: E731
    nomes = ["ffmpeg-master-latest-linux64-gpl.tar.xz", "ffmpeg-master-latest-linux64-gpl-shared.tar.xz",
             "ffmpeg-n8.1-latest-linux64-gpl-8.1.tar.xz", "ffmpeg-n9.0-latest-linux64-gpl-9.0.tar.xz",
             "ffmpeg-n9.0-latest-linux64-gpl-shared-9.0.tar.xz", "ffmpeg-n10.2-latest-linux64-lgpl-10.2.tar.xz",
             "ffmpeg-n9.0-latest-linuxarm64-gpl-9.0.tar.xz", "ffmpeg-master-latest-win64-gpl.zip",
             "ffmpeg-n8.1-latest-win64-gpl-8.1.zip", "ffmpeg-n8.1-latest-winarm64-gpl-8.1.zip"]
    lista = "".join(f"{h(n)}  {n}\n" for n in nomes)
    assert fb.escolher(lista, "linux64") == ("ffmpeg-n9.0-latest-linux64-gpl-9.0.tar.xz", h("ffmpeg-n9.0-latest-linux64-gpl-9.0.tar.xz"))
    assert fb.escolher(lista, "linuxarm64")[0] == "ffmpeg-n9.0-latest-linuxarm64-gpl-9.0.tar.xz"
    assert fb.escolher(lista, "win64")[0] == "ffmpeg-n8.1-latest-win64-gpl-8.1.zip"
    assert fb.escolher(lista, "winarm64")[0] == "ffmpeg-n8.1-latest-winarm64-gpl-8.1.zip"
    # 10.x vence 9.x (comparação numérica, não de texto) e a master só entra quando não há versão estável
    so_master = f"{h('m')}  ffmpeg-master-latest-win64-gpl.zip\n"
    assert fb.escolher(so_master, "win64")[0] == "ffmpeg-master-latest-win64-gpl.zip"
    dez = f"{h('a')}  ffmpeg-n9.0-latest-win64-gpl-9.0.zip\n{h('b')}  ffmpeg-n10.1-latest-win64-gpl-10.1.zip\n"
    assert fb.escolher(dez, "win64")[0] == "ffmpeg-n10.1-latest-win64-gpl-10.1.zip"
    with pytest.raises(RuntimeError, match="win64"):
        fb.escolher("nada\n", "win64")


def test_endereco_de_download_so_https_ou_localhost(monkeypatch):
    assert fb._base("https://exemplo.com/x/") == "https://exemplo.com/x"
    assert fb._base("http://127.0.0.1:8000") == "http://127.0.0.1:8000"
    for ruim in ("http://exemplo.com", "ftp://exemplo.com", "file:///etc/passwd", "exemplo.com", "https://"):
        with pytest.raises(ValueError):
            fb._base(ruim)
    monkeypatch.setenv("VIDEOIA_FFMPEG_BUILDS_URL", "http://evil.example")
    with pytest.raises(ValueError):
        fb._base()
    monkeypatch.delenv("VIDEOIA_FFMPEG_BUILDS_URL")
    assert fb._base() == fb.URL_PADRAO


# ------------------------------------------------------------------ instalação

@pytest.mark.skipif(os.name == "nt", reason="os FFmpeg de mentira são scripts de shell")
def test_instalar_baixa_confere_extrai_so_o_necessario_e_testa(tmp_path):
    nome = "ffmpeg-n9.9-latest-linux64-gpl-9.9.tar.xz"
    with Releases({nome: _pacote_linux()}) as rel:
        dest = tmp_path / "ff"
        msgs = []
        r = fb.instalar(dest, url=rel.url, progresso=msgs.append, sistema="Linux", maquina="x86_64")
        assert r == dest
        assert sorted(p.name for p in dest.iterdir()) == ["ORIGEM.txt", "ffmpeg", "ffprobe"]      # ffplay e LICENSE ficaram fora
        assert os.access(dest / "ffmpeg", os.X_OK) and os.access(dest / "ffprobe", os.X_OK)
        origem = (dest / "ORIGEM.txt").read_text(encoding="utf-8")
        assert nome in origem and "GPL" in origem and "jurídico" in origem
        assert any("SHA-256 confere" in m for m in msgs) and "n9.9-teste" in msgs[-1]
        # já instalado: não baixa de novo
        antes = len([p for p in rel.pedidos if p.endswith(".tar.xz")])
        msgs.clear()
        fb.instalar(dest, url=rel.url, progresso=msgs.append, sistema="Linux", maquina="x86_64")
        assert "já instalado" in msgs[0] and len([p for p in rel.pedidos if p.endswith(".tar.xz")]) == antes
        # --refazer baixa de novo
        fb.instalar(dest, forcar=True, url=rel.url, progresso=_silencioso, sistema="Linux", maquina="x86_64")
        assert len([p for p in rel.pedidos if p.endswith(".tar.xz")]) == antes + 1
        assert not [p for p in dest.iterdir() if p.is_dir()]                                       # sem pasta temporária sobrando


@pytest.mark.skipif(os.name == "nt", reason="os FFmpeg de mentira são scripts de shell")
def test_sha_errado_pacote_sem_x264_e_pacote_incompleto_nao_trocam_o_que_ja_funciona(tmp_path):
    nome = "ffmpeg-n9.9-latest-linux64-gpl-9.9.tar.xz"
    dest = tmp_path / "ff"
    with Releases({nome: _pacote_linux()}) as ok:
        fb.instalar(dest, url=ok.url, progresso=_silencioso, sistema="Linux", maquina="x86_64")
    bom = (dest / "ffmpeg").read_bytes()
    alvo = dict(sistema="Linux", maquina="x86_64", progresso=_silencioso)
    # 1) SHA-256 da lista não bate com o arquivo
    novo = _pacote_linux(FALSO_FFMPEG + "# versao nova\n")
    sha_errado = f"{'0' * 64}  {nome}\n"
    with Releases({nome: novo}, checksums=sha_errado) as rel:
        with pytest.raises(RuntimeError, match="SHA-256"):
            fb.instalar(dest, forcar=True, url=rel.url, **alvo)
    # 2) pacote sem libx264: o MP4 não sairia, então não instala
    with Releases({nome: _pacote_linux(SEM_X264)}) as rel:
        with pytest.raises(RuntimeError, match="libx264"):
            fb.instalar(dest, forcar=True, url=rel.url, **alvo)
    # 3) pacote sem ffprobe
    sem_probe = _tar({"x/bin/ffmpeg": FALSO_FFMPEG.encode()})
    with Releases({nome: sem_probe}) as rel:
        with pytest.raises(RuntimeError, match="ffprobe"):
            fb.instalar(dest, forcar=True, url=rel.url, **alvo)
    # 4) servidor sem o arquivo (404) e lista sem o nosso sistema
    with Releases({nome: novo}, checksums=f"{hashlib.sha256(novo).hexdigest()}  ffmpeg-n9.9-latest-linux64-gpl-9.9.tar.xz\n") as rel:
        rel.arq.clear()
        with pytest.raises(RuntimeError, match="404"):
            fb.instalar(dest, forcar=True, url=rel.url, **alvo)
    with Releases({"ffmpeg-n9.9-latest-win64-gpl-9.9.zip": b"x"}) as rel:
        with pytest.raises(RuntimeError, match="linux64"):
            fb.instalar(dest, forcar=True, url=rel.url, **alvo)
    assert (dest / "ffmpeg").read_bytes() == bom                                                    # o instalado continua intacto
    assert sorted(p.name for p in dest.iterdir()) == ["ORIGEM.txt", "ffmpeg", "ffprobe"]


@pytest.mark.skipif(os.name == "nt", reason="os FFmpeg de mentira são scripts de shell")
def test_nomes_perigosos_no_pacote_nao_escrevem_fora_da_pasta(tmp_path):
    nome = "ffmpeg-n9.9-latest-linux64-gpl-9.9.tar.xz"
    mau = _tar({"../../fora.txt": b"x", "/tmp/absoluto.txt": b"x", "a/bin/../../fora2": b"x",
                "r/bin/ffmpeg": FALSO_FFMPEG.encode(), "r/bin/ffprobe": FALSO_FFMPEG.encode()})
    dest = tmp_path / "um" / "ff"
    with Releases({nome: mau}) as rel:
        fb.instalar(dest, url=rel.url, progresso=_silencioso, sistema="Linux", maquina="x86_64")
    assert sorted(p.name for p in dest.iterdir()) == ["ORIGEM.txt", "ffmpeg", "ffprobe"]
    assert not (tmp_path / "fora.txt").exists() and not (tmp_path / "um" / "fora.txt").exists() and not (dest / "fora2").exists()
    assert not Path("/tmp/absoluto.txt").exists()


def test_pacote_windows_zip_extrai_exe_e_so_dos_dois(tmp_path):
    nome = "ffmpeg-n9.9-latest-win64-gpl-9.9.zip"
    zipado = _zip({"ffmpeg-n9.9-latest-win64-gpl-9.9/bin/ffmpeg.exe": b"MZ-ffmpeg",
                   "ffmpeg-n9.9-latest-win64-gpl-9.9/bin/ffprobe.exe": b"MZ-ffprobe",
                   "ffmpeg-n9.9-latest-win64-gpl-9.9/bin/ffplay.exe": b"MZ-ffplay",
                   "ffmpeg-n9.9-latest-win64-gpl-9.9/bin/ffmpeg": b"nao",
                   "../fora.exe": b"x"})
    with Releases({nome: zipado}) as rel:
        dest = tmp_path / "w"
        fb.instalar(dest, url=rel.url, progresso=_silencioso, validar=False, sistema="Windows", maquina="AMD64")
    assert sorted(p.name for p in dest.iterdir()) == ["ORIGEM.txt", "ffmpeg.exe", "ffprobe.exe"]
    assert (dest / "ffmpeg.exe").read_bytes() == b"MZ-ffmpeg" and not (tmp_path / "fora.exe").exists()
    assert nome in (dest / "ORIGEM.txt").read_text(encoding="utf-8")


def test_limite_de_tamanho_e_macos_e_sem_internet(tmp_path, monkeypatch):
    nome = "ffmpeg-n9.9-latest-linux64-gpl-9.9.tar.xz"
    with Releases({nome: b"x" * 5000}) as rel:
        monkeypatch.setattr(fb, "LIMITE", 1000)
        with pytest.raises(RuntimeError, match="grande demais"):
            fb.instalar(tmp_path / "a", url=rel.url, progresso=_silencioso, sistema="Linux", maquina="x86_64")
    assert not (tmp_path / "a" / "ffmpeg").exists()
    with pytest.raises(RuntimeError, match="brew install ffmpeg"):
        fb.instalar(tmp_path / "b", progresso=_silencioso, sistema="Darwin", maquina="arm64")
    with pytest.raises(RuntimeError, match="internet"):
        fb.instalar(tmp_path / "c", url="http://127.0.0.1:9", progresso=_silencioso, sistema="Linux", maquina="x86_64")


# ------------------------------------------------------------------ uso depois de instalado

def test_garantir_no_path_so_quando_o_sistema_nao_tem_ffmpeg(tmp_path, monkeypatch):
    pasta = tmp_path / "ff"; pasta.mkdir()
    nome = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    (pasta / nome).write_text("x")
    vazio = tmp_path / "vazio"; vazio.mkdir()
    monkeypatch.setenv("VIDEOIA_FFMPEG_DIR", str(pasta))
    monkeypatch.setenv("PATH", str(vazio))
    assert fb.garantir_no_path() == str(pasta)
    assert os.environ["PATH"].split(os.pathsep) == [str(vazio), str(pasta)]            # vai para o FIM do PATH
    # o do sistema tem prioridade: com ffmpeg e ffprobe no PATH, nada muda
    sis = tmp_path / "sis"; sis.mkdir()
    for n in ("ffmpeg", "ffprobe"):
        (sis / n).write_text("#!/bin/sh\n"); (sis / n).chmod(0o755)
    monkeypatch.setenv("PATH", str(sis))
    assert fb.garantir_no_path() is None and os.environ["PATH"] == str(sis)
    # nada instalado e nada no sistema: não inventa pasta
    monkeypatch.setenv("PATH", str(vazio)); monkeypatch.setenv("VIDEOIA_FFMPEG_DIR", str(tmp_path / "nao-existe"))
    assert fb.garantir_no_path() is None


@pytest.mark.skipif(os.name == "nt", reason="os FFmpeg de mentira são scripts de shell")
def test_cli_instalar_ffmpeg_usa_so_variaveis_de_ambiente_e_mensagem_sem_ffmpeg(tmp_path, monkeypatch, capsys):
    nome = f"ffmpeg-n9.9-latest-{fb.alvo() or 'linux64'}-gpl-9.9.tar.xz"
    with Releases({nome: _pacote_linux()}) as rel:
        dest = tmp_path / "pronto"
        monkeypatch.setenv("VIDEOIA_FFMPEG_BUILDS_URL", rel.url)
        monkeypatch.setenv("VIDEOIA_FFMPEG_DIR", str(dest))
        assert cli.main(["--instalar-ffmpeg"]) == 0
        assert (dest / "ffmpeg").exists() and "Pronto" in capsys.readouterr().out
        # endereço http fora do localhost é recusado com código 1 e sem tocar na rede
        monkeypatch.setenv("VIDEOIA_FFMPEG_BUILDS_URL", "http://evil.example")
        assert cli.main(["--instalar-ffmpeg", "--refazer"]) == 1
        assert "inválida" in capsys.readouterr().err
    # sem FFmpeg em lugar nenhum, a mensagem de erro aponta o comando que resolve
    from videoia import util
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SystemExit) as e:
        util.exigir_ffmpeg()
    assert "--instalar-ffmpeg" in str(e.value)


@pytest.mark.skipif(os.name == "nt", reason="usa shell")
def test_diagnostico_aponta_o_comando_e_mostra_origem_do_ffmpeg(tmp_path, monkeypatch):
    from videoia import diagnostico as dg
    vazio = tmp_path / "v"; vazio.mkdir()
    monkeypatch.setenv("PATH", str(vazio))
    r = dg._ffmpeg()
    assert r.estado == dg.FALHA and "instale" in r.detalhe and "--instalar-ffmpeg" in r.detalhe
    pasta = tmp_path / "ff"; pasta.mkdir()
    for n in ("ffmpeg", "ffprobe"):
        (pasta / n).write_text(FALSO_FFMPEG); (pasta / n).chmod(0o755)
    monkeypatch.setenv("VIDEOIA_FFMPEG_DIR", str(pasta))
    fb.garantir_no_path()
    r = dg._ffmpeg()
    assert r.estado == dg.OK and "FFmpeg-Builds" in r.detalhe


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
