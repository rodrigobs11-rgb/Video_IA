"""Roteiro por LLM: do tema (ou ideia) ao YAML do videoia, mais metadados para publicar.

Fala com qualquer servidor "estilo OpenAI" (POST {url}/chat/completions): a API da OpenAI, o Ollama
local (http://127.0.0.1:11434/v1), OpenRouter, LiteLLM, LM Studio, vLLM... Ideia inspirada no
MoneyPrinterTurbo (MIT): o código aqui é próprio.

SEGURANÇA (a mesma regra dos provedores de imagem): a chave e o endereço vêm SÓ de variáveis de
ambiente, nunca do roteiro, para que um YAML de terceiros não mande a sua chave para outro servidor.
  VIDEOIA_LLM_URL     (padrão https://api.openai.com/v1)
  VIDEOIA_LLM_KEY     (ou OPENAI_API_KEY; dispensável em servidor local, como o Ollama)
  VIDEOIA_LLM_MODELO  (padrão gpt-4o-mini; no Ollama, o nome do modelo, ex.: llama3.1)

O texto devolvido pelo modelo é tratado como dado: passa por validação (tamanho, campos, emoções
conhecidas) antes de virar roteiro, e o resultado deve ser revisado por você no editor.
"""
import json
import os
import re
import time
from urllib.parse import urlparse

from . import util

URL_PADRAO = "https://api.openai.com/v1"
MODELO_PADRAO = "gpt-4o-mini"
MAX_CENAS = 40
MAX_PLANOS_MODELO = 3            # imagens extras por cena que o modelo pode pedir
LOCAIS = {"127.0.0.1", "localhost", "::1"}


def configuracao() -> tuple[str, str, str]:
    """(url_base, chave, modelo) das variáveis de ambiente; valida endereço e chave."""
    url = (os.environ.get("VIDEOIA_LLM_URL") or URL_PADRAO).rstrip("/")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"VIDEOIA_LLM_URL inválida: {url!r} (use http://endereço:porta/v1)")
    chave = os.environ.get("VIDEOIA_LLM_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    if not chave and p.hostname not in LOCAIS:
        raise ValueError("Defina a chave do modelo de texto na variável de ambiente VIDEOIA_LLM_KEY "
                         "(ou OPENAI_API_KEY). Ela nunca é lida do roteiro. Com o Ollama local, aponte "
                         "VIDEOIA_LLM_URL para http://127.0.0.1:11434/v1 e dispense a chave.")
    return url, chave, os.environ.get("VIDEOIA_LLM_MODELO") or MODELO_PADRAO


def _texto_da_resposta(j: dict) -> str:
    try:
        c = j["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("o modelo devolveu uma resposta sem texto") from None
    if isinstance(c, list):                      # alguns servidores devolvem partes
        c = "".join(p.get("text", "") for p in c if isinstance(p, dict))
    return str(c or "").strip()


def conversar(sistema: str, usuario: str, temperatura: float = 0.7, max_tokens: int = 4000,
              tentativas: int = 3) -> str:
    """Uma pergunta ao modelo; repete em erro de rede, 429 e 5xx."""
    import requests

    url, chave, modelo = configuracao()
    cab = {"Content-Type": "application/json", **({"Authorization": f"Bearer {chave}"} if chave else {})}
    corpo = {"model": modelo, "temperature": temperatura, "max_tokens": max_tokens,
             "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]}
    ultimo = "sem resposta"
    for t in range(max(1, tentativas)):
        util.verificar()
        try:
            r = requests.post(url + "/chat/completions", headers=cab, json=corpo, timeout=180)
        except requests.RequestException as e:
            ultimo = f"sem conexão com {url} ({type(e).__name__})"
        else:
            if r.status_code < 400:
                texto = _texto_da_resposta(r.json())
                if texto:
                    return texto
                ultimo = "resposta vazia"
            else:
                try:
                    detalhe = r.json().get("error", {}).get("message", "")
                except ValueError:
                    detalhe = r.text[:200]
                ultimo = f"o servidor respondeu {r.status_code}: {detalhe}"
                if r.status_code not in (429, 500, 502, 503, 504):
                    break                         # erro de chave/modelo/pedido: repetir não adianta
        if t < tentativas - 1:
            time.sleep(min(2.0 * (t + 1), 8.0))
    raise RuntimeError(f"o modelo de texto falhou: {ultimo}")


def extrair_json(texto: str):
    """Primeiro objeto/lista JSON completo do texto (tolera cerca ```json e conversa em volta)."""
    t = (texto or "").strip()
    t = re.sub(r"^```[a-zA-Z0-9]*\s*", "", t)
    t = re.sub(r"\s*```\s*$", "", t)
    dec = json.JSONDecoder()
    for i, ch in enumerate(t):
        if ch in "{[":
            try:
                return dec.raw_decode(t[i:])[0]
            except json.JSONDecodeError:
                continue
    raise ValueError("a resposta do modelo não trouxe JSON")


# ----------------------------------------------------------------- roteiro

SISTEMA_ROTEIRO = """Você escreve roteiros curtos de vídeo narrado. Responda SOMENTE com um objeto JSON, sem texto fora dele:
{
  "titulo": "título curto",
  "estilo_visual": "um estilo visual único para todas as imagens (ex.: ilustração digital, cores quentes)",
  "personagens": [{"nome": "Nome", "descricao": "aparência fixa: rosto, cabelo, roupa"}],
  "cenas": [
    {"narracao": "texto lido em voz alta, sem marcações",
     "visual": "o que aparece na imagem: concreto, sem texto escrito na imagem",
     "busca": "1 a 3 palavras em INGLÊS para procurar um vídeo de banco de imagens",
     "emocao": "neutra|alegre|triste|raiva|medo|surpresa|sussurro|calma|misterio"}
  ]
}
Regras: narração natural para ser FALADA (frases curtas, sem listas, sem markdown, sem emojis, sem
indicações de cena entre colchetes). "personagens" só quando houver pessoas recorrentes; senão use [].
Cada cena = uma ideia e uma imagem. Não invente fatos: se não tiver certeza de um dado, fale em termos gerais."""


def _limpar_fala(txt: str) -> str:
    """Tira markdown e indicações [entre colchetes], mas mantém as marcas [pausa: 1s]."""
    guardadas = []

    def guarda(m):
        guardadas.append(m.group(0))
        return f"\x00{len(guardadas) - 1}\x00"

    t = util._PAUSA.sub(guarda, str(txt or ""))
    t = re.sub(r"\[[^\]\n]*\]", " ", t)
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", t)
    t = re.sub(r"[*_`]{1,3}", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"\x00(\d+)\x00", lambda m: guardadas[int(m.group(1))], t)


def _curto(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def validar_roteiro(bruto, cenas_max=MAX_CENAS, banco: str | None = None, estilo: str = "",
                    plataforma: str | None = None) -> dict:
    """Transforma a resposta do modelo no dicionário do roteiro YAML. Levanta ValueError se não servir."""
    from . import voz

    if isinstance(bruto, list):
        bruto = {"cenas": bruto}
    if not isinstance(bruto, dict) or not isinstance(bruto.get("cenas"), list):
        raise ValueError("a resposta do modelo não tem a lista 'cenas'")
    pers = {}
    for p in bruto.get("personagens") or []:
        if isinstance(p, dict) and _curto(p.get("nome"), 40):
            pers[_curto(p["nome"], 40)] = _curto(p.get("descricao"), 300)
    cenas = []
    for c in bruto["cenas"][:cenas_max]:
        if isinstance(c, str):
            c = {"narracao": c}
        if not isinstance(c, dict):
            continue
        fala = _limpar_fala(c.get("narracao") or c.get("texto") or "")[:1200]
        visual = _curto(c.get("visual"), 300)
        if not fala and not visual:
            continue
        cena = {"narracao": fala, "visual": visual or util.sem_pausas(fala)[:200]}
        busca = re.sub(r"[^A-Za-z0-9 \-]", " ", _curto(c.get("busca"), 60)).strip()
        if busca and banco:
            cena["busca"] = " ".join(busca.split()[:4])
        emo = _curto(c.get("emocao"), 20).lower()
        if emo and emo != "neutra" and emo in voz.EMOCOES:
            cena["emocao"] = emo
        planos = [_curto(x, 300) for x in (c.get("planos") or []) if isinstance(x, str) and _curto(x, 300)] \
            if isinstance(c.get("planos"), list) else []
        if planos and not (banco and cena.get("busca")):
            cena["planos"] = planos[:MAX_PLANOS_MODELO]
        quem = [n for n in (c.get("personagens") or []) if isinstance(n, str) and n in pers]
        if quem:
            cena["personagens"] = quem
        cenas.append(cena)
    if not cenas:
        raise ValueError("o modelo não devolveu nenhuma cena com texto")
    dados = {"titulo": _curto(bruto.get("titulo"), 80) or "video"}
    if plataforma:
        dados["plataforma"] = plataforma
    est = estilo or _curto(bruto.get("estilo_visual"), 200)
    if est:
        dados["estilo_visual"] = est
    if pers:
        dados["personagens"] = {n: {"descricao": d} if d else {} for n, d in list(pers.items())[:8]}
    if banco:
        dados["banco"] = {"provedor": banco}
    dados["cenas"] = cenas
    return dados


def gerar_roteiro(tema: str, cenas: int = 6, idioma: str = "português do Brasil", estilo: str = "",
                  plataforma: str | None = None, banco: str | None = None, extra: str = "",
                  perguntar=None) -> dict:
    """Tema -> dicionário do roteiro. `perguntar(sistema, usuario)` é trocável (testes)."""
    tema = _curto(tema, 600)
    if not tema:
        raise ValueError("Escreva o tema do vídeo (--tema \"...\").")
    if not 1 <= int(cenas) <= MAX_CENAS:
        raise ValueError(f"--cenas deve ficar entre 1 e {MAX_CENAS}.")
    pedido = (f"Tema: {tema}\nIdioma da narração: {idioma}\nNúmero de cenas: {int(cenas)}\n"
              "Cada narração: 1 a 3 frases curtas.\n")
    if plataforma:
        pedido += f"Plataforma de destino: {plataforma}\n"
    if estilo:
        pedido += f"Estilo visual obrigatório: {estilo}\n"
    if extra:
        pedido += f"Pedidos adicionais do autor: {_curto(extra, 600)}\n"
    resposta = (perguntar or conversar)(SISTEMA_ROTEIRO, pedido)
    return validar_roteiro(extrair_json(resposta), int(cenas), banco, estilo, plataforma)


# ----------------------------------------------------------------- metadados para publicar

SISTEMA_META = """Você escreve o texto de publicação de um vídeo curto. Responda SOMENTE com JSON:
{"titulo": "até 80 caracteres", "descricao": "2 a 3 frases", "hashtags": ["sem o símbolo #", "..."]}
Fale do que o vídeo realmente contém; não prometa nada que o roteiro não diga."""

LIMITES_TITULO = {"youtube": 100, "tiktok": 90, "reels": 125, "instagram_feed": 125}


def metadados(dados: dict, idioma: str = "português do Brasil", plataforma: str | None = None,
              hashtags: int = 5, perguntar=None) -> dict:
    """Título, descrição e hashtags para publicar o vídeo, a partir das narrações do roteiro."""
    falas = " ".join(util.sem_pausas(str(c.get("narracao", ""))) for c in dados.get("cenas", []))[:6000]
    if not falas.strip():
        raise ValueError("O roteiro não tem narração para resumir.")
    plataforma = plataforma or dados.get("plataforma") or "youtube"
    pedido = (f"Título do vídeo: {dados.get('titulo', '')}\nPlataforma: {plataforma}\nIdioma: {idioma}\n"
              f"Quantidade de hashtags: {int(hashtags)}\nRoteiro:\n{falas}")
    j = extrair_json((perguntar or conversar)(SISTEMA_META, pedido))
    if not isinstance(j, dict):
        raise ValueError("a resposta do modelo não trouxe os metadados")
    limite = LIMITES_TITULO.get(plataforma, 100)
    tags, vistos = [], set()
    for h in j.get("hashtags") or []:
        h = re.sub(r"[^\w]", "", str(h), flags=re.UNICODE)
        if h and h.casefold() not in vistos:
            vistos.add(h.casefold())
            tags.append(h)
    return {"titulo": _curto(j.get("titulo"), limite) or _curto(dados.get("titulo"), limite),
            "descricao": _curto(j.get("descricao"), 2000), "hashtags": tags[:max(0, int(hashtags))]}


def texto_metadados(m: dict) -> str:
    return (f"{m['titulo']}\n\n{m['descricao']}\n\n"
            + " ".join("#" + h for h in m["hashtags"]) + "\n")
