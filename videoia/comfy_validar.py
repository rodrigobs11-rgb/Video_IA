"""`--validar-workflow arquivo.json`: confere um workflow do ComfyUI antes de gastar tempo gerando.

Confere, sem executar o workflow (nada é gerado):
  - o arquivo: JSON no formato "Save (API Format)", nós com `class_type`, ligações entre nós que existem;
  - os marcadores `{{...}}`: os que o videoia não conhece (erro) e os que costumam faltar (aviso);
  - com o ComfyUI ligado (VIDEOIA_COMFY_URL ou http://127.0.0.1:8188): se cada nó existe no SEU ComfyUI
    (custom node instalado?), se modelos, samplers e outros valores de lista existem nele (ex.: o `ckpt_name`),
    e se há um nó de saída de imagem/vídeo.
Se o ComfyUI estiver desligado, só a parte do arquivo é conferida.
"""
import os

from . import comfy
from .diagnostico import AVISO, FALHA, OK, PULADO, Resultado

CONHECIDOS = {"imagem": {"prompt", "negativo", "semente", "largura", "altura", "referencia", "imagem"},
              "video": {"prompt", "negativo", "semente", "largura", "altura", "referencia", "imagem", "quadros", "fps"}}
SAIDAS_CONHECIDAS = ("SaveImage", "PreviewImage", "SaveAnimatedWEBP", "SaveAnimatedPNG", "SaveVideo", "SaveWEBM",
                     "VHS_VideoCombine")
TEMPO = 8


def _ligacao(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], (str, int)) and isinstance(v[1], int) and not isinstance(v[1], bool)


def _opcoes(spec):
    """Lista de valores aceitos por um campo de lista (combo) do /object_info, ou None se o campo não é uma lista."""
    if not isinstance(spec, list) or not spec:
        return None
    if isinstance(spec[0], list):
        return [str(x) for x in spec[0]]
    if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict) and isinstance(spec[1].get("options"), list):
        return [str(x) for x in spec[1]["options"]]
    return None


def checar_arquivo(wf: dict, tipo: str) -> list[Resultado]:
    r = []
    ruins = [i for i, n in wf.items() if not isinstance(n, dict) or not isinstance(n.get("class_type"), str) or not isinstance(n.get("inputs"), dict)]
    if ruins:
        return [Resultado("Formato", FALHA, "nós sem class_type/inputs: " + ", ".join(map(str, ruins[:5]))
                          + " (exporte com “Save (API Format)”)")]
    r.append(Resultado("Formato", OK, f"{len(wf)} nós, formato da API"))
    soltas = []
    for i, n in wf.items():
        for campo, v in n["inputs"].items():
            if _ligacao(v) and str(v[0]) not in wf:
                soltas.append(f"nó {i}.{campo} → nó {v[0]}")
    if soltas:
        r.append(Resultado("Ligações", FALHA, "apontam para um nó que não existe: " + "; ".join(soltas[:4])))
    else:
        r.append(Resultado("Ligações", OK, "todas as ligações entre nós existem"))
    usados = comfy.marcadores_de(wf)
    desconhecidos = sorted(usados - CONHECIDOS[tipo])
    if desconhecidos:
        r.append(Resultado("Marcadores", FALHA, "o videoia não conhece " + ", ".join("{{%s}}" % m for m in desconhecidos)
                           + ". Para " + tipo + " valem: " + ", ".join("{{%s}}" % m for m in sorted(CONHECIDOS[tipo]))))
    faltam = []
    if "prompt" not in usados:
        faltam.append("{{prompt}}: todas as cenas gerariam a mesma coisa")
    if "semente" not in usados:
        faltam.append("{{semente}}: a semente da cena não vale e o ComfyUI pode repetir o resultado em cache")
    if tipo == "imagem" and not ({"largura", "altura"} <= usados):
        faltam.append("{{largura}}/{{altura}}: o tamanho do workflow fica fixo (a proporção do vídeo pode não bater)")
    if tipo == "imagem" and "imagem" in usados:
        faltam.append("{{imagem}} só faz sentido em workflow de vídeo (aqui chega vazio)")
    if tipo == "video" and "imagem" not in usados:
        r.append(Resultado("Marcadores", FALHA, "workflow de vídeo precisa de {{imagem}} (campo `image` de um nó LoadImage)"))
    if tipo == "video" and not ({"quadros", "fps"} & usados):
        faltam.append("{{quadros}}/{{fps}}: o tamanho do clipe fica fixo no workflow")
    if faltam:
        r.append(Resultado("Marcadores", AVISO, "faltam ou sobram: " + "; ".join(faltam)))
    elif not desconhecidos and not any(x.nome == "Marcadores" for x in r):
        r.append(Resultado("Marcadores", OK, "usa " + ", ".join("{{%s}}" % m for m in sorted(usados))))
    return r


def _info(base: str, classe: str):
    """O /object_info/<classe> do ComfyUI: dict da classe, {} se ela não existe, e levanta se o servidor não responde."""
    import requests
    resp = requests.get(f"{base}/object_info/{classe}", timeout=TEMPO)
    if resp.status_code == 404:
        return {}
    resp.raise_for_status()
    j = resp.json()
    return j.get(classe) if isinstance(j, dict) else {}


def checar_no_comfyui(wf: dict, tipo: str, base: str) -> list[Resultado]:
    import requests
    try:
        requests.get(base + "/system_stats", timeout=3).raise_for_status()
    except requests.RequestException as e:
        return [Resultado("ComfyUI", PULADO, f"não responde em {base} ({type(e).__name__}): só conferi o arquivo; "
                                              "ligue o ComfyUI para conferir nós e modelos")]
    classes = sorted({n["class_type"] for n in wf.values()})[:80]
    infos, faltando = {}, []
    try:
        for c in classes:
            info = _info(base, c)
            if info:
                infos[c] = info
            else:
                faltando.append(c)
    except requests.RequestException as e:
        return [Resultado("ComfyUI", FALHA, f"{base} parou de responder durante a conferência ({type(e).__name__})")]
    r = [Resultado("ComfyUI", OK, f"{base} responde")]
    if faltando:
        r.append(Resultado("Nós", FALHA, "não existem no seu ComfyUI (custom node não instalado?): " + ", ".join(faltando)))
    else:
        r.append(Resultado("Nós", OK, f"os {len(classes)} tipos de nó existem no seu ComfyUI"))
    erros = []
    for i, n in sorted(wf.items(), key=lambda kv: str(kv[0])):
        info = infos.get(n["class_type"])
        if not info:
            continue
        specs = {**(info.get("input") or {}).get("optional", {}), **(info.get("input") or {}).get("required", {})}
        for campo, v in n["inputs"].items():
            if not isinstance(v, str) or "{{" in v:
                continue
            ops = _opcoes(specs.get(campo))
            if ops is None or v in ops:
                continue
            dica = "TROQUE o nome de exemplo pelo do seu arquivo. " if v.upper().startswith("TROQUE") else ""
            amostra = ", ".join(ops[:5]) + (f" (+{len(ops) - 5})" if len(ops) > 5 else "") if ops else "nenhum instalado"
            erros.append(f"nó {i} ({n['class_type']}): {campo} = “{v}” não existe. {dica}Disponíveis: {amostra}")
    if erros:
        r.append(Resultado("Valores", FALHA, " | ".join(erros[:5])))
    elif not faltando:
        r.append(Resultado("Valores", OK, "modelos, samplers e outros valores de lista existem no seu ComfyUI"))
    saidas = [c for c in classes if c in infos and infos[c].get("output_node")]
    if faltando and not saidas:
        pass
    elif not saidas and not any(c in SAIDAS_CONHECIDAS for c in classes):
        r.append(Resultado("Saída", FALHA, "nenhum nó de saída (SaveImage" + (", VHS_VideoCombine" if tipo == "video" else "")
                           + "...): o ComfyUI não executaria o workflow"))
    else:
        r.append(Resultado("Saída", OK, "nó de saída: " + ", ".join(saidas or [c for c in classes if c in SAIDAS_CONHECIDAS])))
    return r


def validar(wf: dict, tipo: str = "imagem", url: str | None = None, ao_vivo: bool = True) -> list[Resultado]:
    if tipo not in CONHECIDOS:
        raise ValueError("o tipo do workflow é 'imagem' ou 'video'")
    r = checar_arquivo(wf, tipo)
    if any(x.nome == "Formato" and x.estado == FALHA for x in r) or not ao_vivo:
        return r
    base = comfy.url_base({"url": url} if url else {})
    return r + checar_no_comfyui(wf, tipo, base)


def executar(caminho, tipo: str = "imagem") -> list[Resultado]:
    from pathlib import Path
    arq = Path(caminho)
    wf = comfy.carregar_workflow(arq.resolve().parent, arq.name)
    return validar(wf, tipo, os.environ.get("VIDEOIA_COMFY_URL"))
