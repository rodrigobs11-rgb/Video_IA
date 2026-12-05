"""Episódio longo a partir de uma premissa (`--historia`): o modelo de texto escreve em etapas.

Um vídeo de 10 a 20 minutos não cabe numa resposta só do modelo: ele esquece os personagens, repete cenas e perde
o fio. Aqui o trabalho é dividido, e cada etapa é uma chamada separada ao modelo configurado (as mesmas variáveis
de `--tema`: VIDEOIA_LLM_URL / VIDEOIA_LLM_KEY / VIDEOIA_LLM_MODELO):

  1. FICHA: título, gancho, personagens com aparência FIXA (a mesma frase vai para toda imagem em que a pessoa
     aparece, que é o que mantém o rosto parecido), humor da trilha e a divisão da história em atos;
  2. UM ATO POR CHAMADA: as cenas daquele ato, recebendo a ficha, o resumo dos atos anteriores e as últimas
     narrações, para a história continuar em vez de recomeçar.

O resultado é o mesmo roteiro YAML do resto da ferramenta (narração, `visual`, `planos` de ação, emoção, personagens por cena),
com o estilo visual escolhido (`anime`, `donghua` ou o texto que você escrever). Câmera e movimento seguem o
padrão do programa (ciclo de zoom e deslocamento); para animar as imagens por IA use `video_ia:` no roteiro.

O modelo inventa e erra: a história é dele, os fatos do mundo não. Leia antes de gerar imagens: cada cena é uma
imagem (e, com `video_ia`, um clipe), o que custa tempo e, em serviços pagos, dinheiro (`--estimar`).
"""
import math

from . import llm

PALAVRAS_POR_CENA = 45                    # ~17 s de fala
SEGUNDOS_POR_CENA = 17
CENAS_POR_ATO = 15
MAX_CENAS_TOTAL = 500                     # o mesmo limite do roteiro
MINUTOS_MAX = 60
HUMORES = ("calmo", "inspirador", "epico", "alegre", "tenso")

ESTILOS = {
    "anime": "anime, ilustração 2D de estúdio japonês, linhas limpas, olhos expressivos, cores vibrantes, "
             "iluminação cinematográfica, fundo detalhado, sem texto na imagem",
    "donghua": "donghua, animação 3D estilizada chinesa de fantasia e cultivo, roupas tradicionais com tecidos fluidos, "
               "energia espiritual brilhante, cenários épicos de montanhas e templos, iluminação cinematográfica, "
               "sem texto na imagem",
}

SISTEMA_FICHA = """Você planeja um episódio longo de vídeo narrado, no estilo de uma história contada por um narrador.
Responda SOMENTE com um objeto JSON, sem texto fora dele:
{
  "titulo": "título curto e que dê vontade de assistir",
  "gancho": "uma frase de abertura que prende nos primeiros segundos",
  "humor": "calmo|inspirador|epico|alegre|tenso",
  "personagens": [{"nome": "Nome", "descricao": "aparência FIXA em uma frase: idade aproximada, rosto, cabelo, roupa e uma marca visual"}],
  "atos": [{"titulo": "nome do ato", "resumo": "o que acontece neste ato, em 2 a 4 frases, com a virada do final"}]
}
Regras: no máximo 6 personagens, cada um com uma aparência que dê para repetir igual em toda imagem. Os atos formam
uma história completa: apresentação, conflito crescente, virada e fim (ou um final em aberto que chame o próximo
episódio). Cada ato termina com algo que puxe o seguinte. Nada de texto copiado de obras existentes: personagens,
nomes e mundo são originais."""

SISTEMA_ATO = """Você escreve as cenas de UM ato de uma história narrada em voz alta. Responda SOMENTE com um objeto JSON:
{"cenas": [
  {"narracao": "texto falado, 2 a 3 frases curtas, cerca de 45 palavras",
   "visual": "o que aparece na imagem: concreto, com o cenário, a ação e o enquadramento, sem texto escrito na imagem",
   "personagens": ["nomes da ficha que aparecem na imagem"],
   "planos": ["imagens EXTRAS desta cena, só quando a narração cobre uma ação ou vários momentos; senão []"],
   "emocao": "neutra|alegre|triste|raiva|medo|surpresa|sussurro|calma|misterio"}
]}
Regras: narração natural para ser FALADA, em terceira pessoa e no passado ou presente, sem markdown, sem emojis, sem
indicações entre colchetes e sem repetir o que já foi dito. O "visual" é a imagem principal. Em cenas de ação, luta, perseguição ou
revelação, acrescente de 1 a 3 "planos": outras imagens que entram em cortes secos durante a mesma fala (o detalhe
da mão, a reação do rival, o golpe). Cenas calmas não precisam de planos. Varie o enquadramento (close, plano aberto,
detalhe). Use os personagens só com os nomes da ficha. Continue a história do ponto
em que parou: não recomece nem resuma o que já aconteceu."""


def estilo_visual(estilo: str | None) -> str:
    """`anime`/`donghua` viram a descrição completa; qualquer outro texto é usado como veio."""
    e = (estilo or "anime").strip()
    return ESTILOS.get(e.lower(), e)


def planejar(minutos: float) -> tuple[int, int]:
    """(cenas no total, atos) para a duração pedida."""
    if not 1 <= float(minutos) <= MINUTOS_MAX:
        raise ValueError(f"--minutos deve ficar entre 1 e {MINUTOS_MAX}.")
    cenas = min(MAX_CENAS_TOTAL, max(3, round(float(minutos) * 60 / SEGUNDOS_POR_CENA)))
    return cenas, max(1, math.ceil(cenas / CENAS_POR_ATO))


def _ficha(bruto, atos_max: int) -> dict:
    if not isinstance(bruto, dict):
        raise ValueError("a ficha do modelo não é um objeto JSON")
    pers = {}
    for p in bruto.get("personagens") or []:
        if isinstance(p, dict) and llm._curto(p.get("nome"), 40):
            pers[llm._curto(p["nome"], 40)] = llm._curto(p.get("descricao"), 300)
    atos = []
    for a in bruto.get("atos") or []:
        if isinstance(a, dict) and llm._curto(a.get("resumo"), 800):
            atos.append({"titulo": llm._curto(a.get("titulo"), 80), "resumo": llm._curto(a["resumo"], 800)})
    if not atos:
        raise ValueError("o modelo não planejou nenhum ato")
    humor = llm._curto(bruto.get("humor"), 20).lower()
    return {"titulo": llm._curto(bruto.get("titulo"), 80) or "episodio", "gancho": llm._curto(bruto.get("gancho"), 300),
            "humor": humor if humor in HUMORES else "", "personagens": dict(list(pers.items())[:8]),
            "atos": atos[:atos_max]}


def _pedido_ficha(premissa: str, minutos: float, n_atos: int, idioma: str, extra: str, passado=None) -> str:
    p = (f"Premissa: {premissa}\nIdioma: {idioma}\nDuração do episódio: cerca de {minutos:g} minutos de narração\n"
         f"Número de atos: {n_atos}\n")
    if passado:
        p += ("Este é um episódio de CONTINUAÇÃO de uma série. Não repita o que já aconteceu; a premissa acima é o que "
              "acontece agora.\nO que aconteceu nos episódios anteriores: " + " ".join(passado["resumos"]) + "\n")
        if passado["personagens"]:
            p += ("Personagens que já existem (mantenha nomes e aparência; pode acrescentar novos): "
                  + "; ".join(f"{n} = {d}" for n, d in passado["personagens"].items()) + "\n")
    return p + (f"Pedidos adicionais do autor: {llm._curto(extra, 600)}\n" if extra else "")


def ler_anterior(dados) -> dict:
    """O que um roteiro já gerado por `--historia` guarda para o próximo episódio: resumos, personagens, estilo."""
    if not isinstance(dados, dict) or not isinstance(dados.get("cenas"), list):
        raise ValueError("--serie precisa de um roteiro (.yaml) com cenas, de preferência gerado por --historia.")
    resumos = [llm._curto(x, 900) for x in (dados.get("resumo_da_historia") or []) if isinstance(x, str)][-12:]
    if not resumos:             # roteiro que não veio do --historia: usa o começo e o fim das narrações como resumo
        falas = [c.get("narracao", "") for c in dados["cenas"] if isinstance(c, dict) and c.get("narracao")]
        if not falas:
            raise ValueError("O roteiro anterior não tem narração para continuar a história.")
        resumos = [llm._curto(" ".join(falas[:3] + ["..."] + falas[-3:]), 900)]
    pers = {}
    for n, v in (dados.get("personagens") or {}).items():
        d = v.get("descricao", "") if isinstance(v, dict) else str(v or "")
        if llm._curto(n, 40):
            pers[llm._curto(n, 40)] = llm._curto(d, 300)
    ep = dados.get("episodio")
    return {"resumos": resumos, "personagens": dict(list(pers.items())[:8]), "estilo": str(dados.get("estilo_visual") or ""),
            "episodio": ep if isinstance(ep, int) and ep >= 1 else 1}


def _pedido_ato(ficha: dict, i: int, n_cenas: int, anteriores: list[str], ultimas: list[str], idioma: str) -> str:
    ato = ficha["atos"][i]
    linhas = [f"Título: {ficha['titulo']}", f"Idioma da narração: {idioma}"]
    if ficha["personagens"]:
        linhas.append("Personagens (use só estes nomes): " + "; ".join(f"{n} = {d}" for n, d in ficha["personagens"].items()))
    if anteriores:
        linhas.append("O que já aconteceu: " + " ".join(anteriores))
    if ultimas:
        linhas.append("Últimas frases narradas (continue daqui): " + " ".join(ultimas))
    linhas.append(f"Ato {i + 1} de {len(ficha['atos'])}: {ato['titulo']}. O que acontece: {ato['resumo']}")
    linhas.append(f"Número de cenas deste ato: {n_cenas}")
    if i == 0 and ficha["gancho"]:
        linhas.append(f"A primeira cena abre com este gancho, já em ação: {ficha['gancho']}")
    if i == len(ficha["atos"]) - 1:
        linhas.append("Este é o último ato: feche a história, ou deixe um final em aberto que chame o próximo episódio.")
    else:
        linhas.append("Termine o ato com algo que puxe o próximo.")
    return "\n".join(linhas)


def _sem_repeticao(cenas: list[dict], vistas: set[str]) -> list[dict]:
    """O modelo às vezes repete a mesma cena entre atos: tira narração idêntica a uma já escrita."""
    saida = []
    for c in cenas:
        chave = " ".join(c.get("narracao", "").lower().split())
        if chave and chave in vistas:
            continue
        vistas.add(chave)
        saida.append(c)
    return saida


def gerar_historia(premissa: str, minutos: float = 10, estilo: str = "anime", idioma: str = "português do Brasil",
                   plataforma: str | None = "youtube", extra: str = "", perguntar=None, ao_ato=None, anterior=None) -> dict:
    """Premissa -> dicionário do roteiro (vários atos). `perguntar(sistema, usuario)` é trocável (testes).

    `anterior` = o dicionário do episódio anterior (série): continua a história, mantém os personagens e o estilo.
    `ao_ato(dados_parciais, n_feitos, n_atos)` é chamado depois de cada ato, para o chamador guardar o que já saiu
    (uma falha no ato 7 não joga fora os seis primeiros)."""
    premissa = llm._curto(premissa, 800)
    if not premissa:
        raise ValueError("Escreva a premissa da história (--historia \"...\").")
    total, n_atos = planejar(minutos)
    ask = perguntar or llm.conversar
    passado = ler_anterior(anterior) if anterior is not None else None
    ficha = _ficha(llm.extrair_json(ask(SISTEMA_FICHA, _pedido_ficha(premissa, minutos, n_atos, idioma, extra, passado))), n_atos)
    if passado:             # os personagens que já existem mandam; o modelo só acrescenta os novos
        ficha["personagens"] = dict(list({**ficha["personagens"], **passado["personagens"]}.items())[:8])
    n_atos = len(ficha["atos"])
    por_ato = min(llm.MAX_CENAS, math.ceil(total / n_atos))
    pers_bruto = [{"nome": n, "descricao": d} for n, d in ficha["personagens"].items()]
    dados = {"titulo": ficha["titulo"]}
    if plataforma:
        dados["plataforma"] = plataforma
    dados["estilo_visual"] = estilo_visual(estilo) if (estilo or not passado or not passado["estilo"]) else passado["estilo"]
    if passado:
        dados["episodio"] = passado["episodio"] + 1
    if ficha["personagens"]:
        dados["personagens"] = {n: {"descricao": d} if d else {} for n, d in ficha["personagens"].items()}
    if ficha["humor"]:
        dados["musica"] = {"humor": ficha["humor"], "volume": 0.18}
    dados["miniatura"] = {"cena": 1, "titulo": ficha["titulo"]}
    dados["legendas"] = True
    dados["cenas"] = []
    resumos, vistas = list(passado["resumos"]) if passado else [], set()
    resumos_novos = []
    for i in range(n_atos):
        ultimas = [c["narracao"] for c in dados["cenas"][-3:] if c.get("narracao")]
        pedido = _pedido_ato(ficha, i, por_ato, resumos, ultimas, idioma)
        for tentativa in (1, 2):
            try:
                bruto = llm.extrair_json(ask(SISTEMA_ATO, pedido))
                if isinstance(bruto, list):
                    bruto = {"cenas": bruto}
                if not isinstance(bruto, dict):
                    raise ValueError("a resposta do modelo não é um objeto JSON")
                bruto["personagens"] = pers_bruto
                cenas = llm.validar_roteiro(bruto, por_ato, None, "", None)["cenas"]
                break
            except ValueError as e:
                if tentativa == 2:
                    raise ValueError(f"ato {i + 1} de {n_atos}: {e}") from None
        novas = _sem_repeticao(cenas, vistas)
        if not novas:
            raise ValueError(f"ato {i + 1} de {n_atos}: o modelo só repetiu cenas que já existiam")
        if ficha["atos"][i]["titulo"]:
            novas[0]["capitulo"] = ficha["atos"][i]["titulo"]           # cada ato abre um capítulo do YouTube
        dados["cenas"].extend(novas)
        resumos.append(f"Ato {i + 1}: {ficha['atos'][i]['resumo']}")
        resumos_novos.append(ficha["atos"][i]["resumo"])
        dados["resumo_da_historia"] = (passado["resumos"] if passado else []) + [
            f"Episódio {dados.get('episodio', 1)}: " + " ".join(resumos_novos)]            # guardado para o próximo episódio
        if ao_ato:
            ao_ato(dados, i + 1, n_atos)
    return dados
