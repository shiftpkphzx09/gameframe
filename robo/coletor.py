"""
Robô de pauta do GameFrame.

Fluxo diário:
  1. COLETA      – lê os feeds RSS de cada editoria (Brasil, Mundo, Card Games, Commander Duel 500)
                   e a lista de artigos do MTGDC500 (site sem RSS).
  2. AGRUPAMENTO – junta matérias de fontes diferentes que falam do mesmo assunto.
  3. CONFERÊNCIA – só segue adiante o assunto confirmado por 2+ fontes
                   ou publicado por uma fonte marcada como confiável.
  4. REDAÇÃO     – o Gemini escreve uma matéria NOVA, em PT-BR, na voz do portal,
                   usando as fontes apenas como base factual (sem copiar texto).
  5. ORIGINALIDADE – checagem automática de trechos copiados (n-gramas); se o
                   texto se parecer demais com a fonte, é reescrito ou descartado.
  6. PUBLICAÇÃO  – grava em site/data/noticias.json (o site lê esse arquivo).

Uso:
  python robo/coletor.py             # roda tudo (precisa da chave grátis do Gemini: GEMINI_API_KEY)
  python robo/coletor.py --simular   # só coleta/agrupa/confere e mostra a pauta, sem IA e sem gravar
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import math
import re
import os
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

import feedparser

from cartas import JOGOS, buscar_cartas, capa_da_carta

RAIZ = Path(__file__).resolve().parent.parent
ARQ_FONTES = RAIZ / "robo" / "fontes.json"
ARQ_NOTICIAS = RAIZ / "site" / "data" / "noticias.json"

MODELOS = ["gemini-3.8-flash", "gemini-3.6-flash"]  # grátis no plano Free; o 2º é reserva
INICIO_MODELO = 0  # sobe para 1 quando o principal falha, e o resto da rodada usa o reserva
PAUSA_ENTRE_CHAMADAS = 6     # segundos entre pedidos à IA
MAX_NOTICIAS_GUARDADAS = 400
JANELA_HORAS = 48
LIMITE_COPIA = 0.06  # fração máxima de sequências de 6 palavras iguais às da fonte

EDITORIAS = {
    "brasil": "Brasil – cenário brasileiro de games (lançamentos no BR, estúdios nacionais, preços, eSports BR, eventos como BGS)",
    "mundo": "Mundo – notícias internacionais da indústria de games",
    "cards": "Card Games – TCGs e card games digitais (Pokémon TCG, Magic, Yu-Gi-Oh!, One Piece, Lorcana, Hearthstone, Marvel Snap...)",
    "dc500": "Commander Duel 500 – formato brasileiro de Magic: Duel Commander (1x1) com teto de R$500 nas cartas do deck, "
             "sem contar o comandante. Notícias, torneios, metagame, comandantes, decks e guias do formato",
}
# Commander Duel 500: o formato tem vários nomes; serve para filtrar o que é do formato nas buscas
DC500 = re.compile(r"\b(duel commander 500|commander duel 500|cmd duel 500|dc ?500|mtgdc500|duelcommander500)\b", re.I)

STOPWORDS = set(
    "a o os as de da do das dos e em no na nos nas um uma para por com que se ao à é "
    "the of and to in on for with is at by from an its it this that new".split()
)
# palavras comuns em manchetes de games: não servem para dizer que duas notícias são o mesmo assunto
GENERICAS = set(
    "lancado lancada lancamento lanca chega chegam sera serao recebe ganha novo nova novos novas trailer video data "
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro "
    "2025 2026 2027 2028 switch nintendo playstation ps4 ps5 xbox series one steam game games jogo jogos "
    "anuncia anunciado revela revelado confirma confirmado edition edicao versao atualizacao "
    "release released launch launches coming comes gets announced reveals trailer update date".split()
)


# ----------------------------------------------------------------- utilidades
def limpar_html(texto: str) -> str:
    texto = re.sub(r"<[^>]+>", " ", texto or "")
    return re.sub(r"\s+", " ", html.unescape(texto)).strip()


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", texto)


def tokens(titulo: str) -> set[str]:
    return {t for t in normalizar(titulo).split() if t not in STOPWORDS and t not in GENERICAS and len(t) > 2}


def similaridade(a: set[str], b: set[str]) -> float:
    comuns = len(a & b)
    if comuns < 3:  # títulos curtos com 1-2 palavras iguais não são o mesmo assunto
        return 0.0
    return comuns / len(a | b)


# Mesmo assunto com outras palavras ("Ridge Racer 2 chega ao Arcade Archives" x "Ridge Racer 2 chega
# aos consoles pela primeira vez"): cada palavra pesa pelo quanto é rara nas notícias coletadas no dia,
# então nomes próprios ("Kohli", "Doomsdrop") contam muito e palavras comuns quase nada.
RARIDADE: dict[str, float] = {}
LIMITE_MESMO_ASSUNTO = 0.15  # calibrado em 2026-12-16 (851 itens coletados, 39 matérias): pegou 21 de 25
                             # repetidas reais e barrou 1 de 11 notícias diferentes do mesmo jogo


def calibrar_raridade(textos: list[str]) -> None:
    contagem: dict[str, int] = {}
    for t in textos:
        for tok in tokens(t):
            contagem[tok] = contagem.get(tok, 0) + 1
    n = len(textos)
    RARIDADE.clear()
    RARIDADE.update({tok: math.log((n + 1) / (c + 1)) for tok, c in contagem.items()})
    RARIDADE["_padrao"] = math.log(n + 1)  # palavra nunca vista: tão rara quanto possível


def peso_assunto(a: set[str], b: set[str]) -> float:
    if not RARIDADE or len(a & b) < 2:
        return 0.0
    w = lambda s: sum(RARIDADE.get(t, RARIDADE["_padrao"]) for t in s)
    return w(a & b) / max(w(a | b), 1e-9)  # Jaccard com peso pela raridade


def assunto_da_materia(m: dict) -> set[str]:
    return tokens(" ".join([m.get("titulo", ""), m.get("linha_fina", ""), m.get("titulo_fonte", "")]))


def assunto_repetido(novo: set[str], ja_temos: list[dict]) -> str | None:
    for p in ja_temos:
        if peso_assunto(novo, assunto_da_materia(p)) >= LIMITE_MESMO_ASSUNTO:
            return p["titulo"]
    return None


def slugify(texto: str) -> str:
    s = normalizar(texto).strip().replace(" ", "-")
    s = re.sub(r"-+", "-", s)[:70].strip("-")
    return s or "noticia"


def baixar(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; GameFrameBot/1.0)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def meta_tag(bruto: str, *nomes: str) -> str:
    """Valor de uma <meta property|name=...> em qualquer ordem de atributos."""
    for tag in re.findall(r"(?is)<meta\b[^>]*>", bruto):
        attrs = {k.lower(): v for k, _, v in re.findall(r'(?is)([\w:-]+)\s*=\s*(["\'])(.*?)\2', tag)}
        if (attrs.get("property") or attrs.get("name") or "").lower() in nomes and attrs.get("content"):
            return html.unescape(attrs["content"]).strip()
    return ""


IMAGEM_RUIM = re.compile(r"(logo|favicon|avatar|sprite|placeholder|default|blank|1x1|pixel|\.svg|\.gif)", re.I)


def imagem_valida(url: str) -> str:
    url = html.unescape(url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    if not url.startswith("https://") or IMAGEM_RUIM.search(url):
        return ""
    return versao_grande(url)


def versao_grande(url: str) -> str:
    """Feeds costumam mandar miniaturas; troca pelo endereço da imagem grande do mesmo arquivo."""
    # ?w=300 / ?width=300
    url = re.sub(r"([?&](?:w|width)=)([1-5]\d{2})\b", r"\g<1>1200", url)
    # Blogger/Google (GameBlast, Nintendo Blast): .../s72-w640-h366-c/arquivo.jpg ou ...=s72-c
    if re.search(r"(blogger\.googleusercontent|bp\.blogspot|googleusercontent)\.com", url):
        url = re.sub(r"/(?:[swh]\d+[\w-]*)/(?=[^/]+$)", "/s1600/", url)
        url = re.sub(r"=[swh]\d+[\w-]*$", "=s1600", url)
    # WordPress: arquivo-100x56.jpg -> arquivo.jpg (o original)
    url = re.sub(r"-\d{2,3}x\d{2,3}(\.(?:jpe?g|png|webp))(\?.*)?$", r"\1", url, flags=re.I)
    return url


LARGURA_MINIMA = 640
_medidas: dict[str, tuple[int, int]] = {}


def medir_imagem(url: str) -> tuple[int, int]:
    """Largura e altura reais, lendo só o começo do arquivo. (0, 0) se não abrir sem login/referência,
    como o leitor vai abrir (sites que bloqueiam imagem usada fora deles aparecem quebrados)."""
    if url in _medidas:
        return _medidas[url]
    medida = (0, 0)
    try:
        from PIL import ImageFile
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; GameFrameBot/1.0)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            if r.headers.get_content_type().startswith("image/"):
                p = ImageFile.Parser()
                for _ in range(64):  # até 1 MB
                    bloco = r.read(16384)
                    if not bloco:
                        break
                    p.feed(bloco)
                    if p.image:
                        medida = p.image.size
                        break
    except Exception:
        pass
    _medidas[url] = medida
    return medida


def imagem_boa(url: str) -> bool:
    w, h = medir_imagem(url)
    return w >= LARGURA_MINIMA and h >= 300


def ler_pagina(url: str) -> tuple[str, str]:
    """Texto da matéria original (só contexto para a IA) e a imagem de compartilhamento (og:image)."""
    if not url or "news.google.com" in url:  # links do Google Notícias são redirecionamentos por JavaScript
        return "", ""
    try:
        bruto = baixar(url)[:1_500_000].decode("utf-8", errors="replace")
    except Exception:
        return "", ""
    imagem = imagem_valida(meta_tag(bruto, "og:image", "og:image:secure_url", "twitter:image"))
    bruto = re.sub(r"(?is)<(script|style|nav|footer|aside|header|form)[^>]*>.*?</\1>", " ", bruto)
    m = re.search(r"(?is)<article[^>]*>(.*?)</article>", bruto)
    paragrafos = lambda h: " ".join(x for x in (limpar_html(y) for y in re.findall(r"(?is)<p[^>]*>(.*?)</p>", h)) if len(x) > 60)
    texto = paragrafos(m.group(1) if m else bruto)
    if m and len(texto) < 400:  # o <article> era só o cabeçalho (ex.: MTGDC500): usa a página toda
        texto = paragrafos(bruto)
    if len(texto) < 200:
        d = meta_tag(bruto, "og:description", "description")
        texto = (texto + " " + d).strip()
    # artigos do Commander Duel 500 são longos (análises de deck e de torneio): a IA recebe um trecho maior
    return texto[:6000 if "mtgdc500" in url else 3500], imagem


def enriquecer(grupo: list[dict]) -> None:
    """Completa as fontes que só têm manchete com o texto da matéria original e busca uma imagem."""
    tem_imagem = any(i.get("imagem") for i in grupo)
    for i in grupo[:4]:
        if "texto" in i:
            continue
        precisa_texto = len(i["resumo"]) < 600
        if precisa_texto or not tem_imagem:
            texto, img = ler_pagina(i["link"])
            i["texto"] = texto if precisa_texto else ""
            if img and not i.get("imagem"):
                i["imagem"] = img
                tem_imagem = True
        else:
            i["texto"] = ""


def escolher_imagem(grupo: list[dict]) -> dict | None:
    """Imagem da manchete: de uma fonte confiável, se houver; sempre com crédito e link."""
    ordem = sorted(grupo, key=lambda x: not x["confiavel"])
    for i in ordem:
        if i.get("imagem") and imagem_boa(i["imagem"]):
            return {"url": i["imagem"], "credito": i["fonte"], "link": i["link"]}
    # a imagem do feed era miniatura ou bloqueada: tenta a de compartilhamento da página da matéria
    for i in ordem[:4]:
        _, img = ler_pagina(i["link"])
        if img and img != i.get("imagem") and imagem_boa(img):
            return {"url": img, "credito": i["fonte"], "link": i["link"]}
    return None


def imagem_parecida(materia: dict, grupo: list[dict], pool: list[dict]) -> dict | None:
    """A mesma notícia publicada por outro veículo (de qualquer editoria) que tenha imagem."""
    alvos = [tokens(materia["titulo"])] + [i["tokens"] for i in grupo[:3]]
    notas = sorted(((max(similaridade(i["tokens"], a) for a in alvos), k) for k, i in enumerate(pool)), reverse=True)
    for nota, k in notas[:5]:
        i = pool[k]
        if nota >= 0.3 and imagem_boa(i["imagem"]):
            return {"url": i["imagem"], "credito": i["fonte"], "link": i["link"]}
    return None


def imagem_steam(jogo: str) -> dict | None:
    """Arte oficial de divulgação do jogo na Steam, só se o nome bater com o jogo citado na notícia."""
    jogo = (jogo or "").strip()
    if len(jogo) < 3:
        return None
    url = "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode({"term": jogo, "l": "english", "cc": "BR"})
    try:
        itens = json.loads(baixar(url)).get("items", [])
    except Exception:
        return None
    alvo = normalizar(jogo).split()
    nomes = [(it, normalizar(it.get("name", "")).split()) for it in itens[:5]]
    exatos = [it for it, nome in nomes if nome == alvo]
    # sem nome idêntico, aceita só variação pequena (ex.: "STAR WARS: ..." ou "... Remastered")
    edicao = {"remastered", "remake", "definitive", "edition", "complete", "goty", "enhanced", "deluxe", "classic", "hd", "tm"}
    parecidos = [it for it, nome in nomes if nome and set(alvo) <= set(nome) and set(nome) - set(alvo) <= edicao]
    for it in (exatos or parecidos)[:1]:
        # captura oficial em Full HD; o header.jpg tem só 460x215 e fica borrado na manchete
        imagem = ""
        try:
            info = json.loads(baixar(f"https://store.steampowered.com/api/appdetails?appids={it['id']}&l=english"))
            fotos = info.get(str(it["id"]), {}).get("data", {}).get("screenshots", [])
            imagem = next((f["path_full"].split("?")[0] for f in fotos if f.get("path_full")), "")
        except Exception:
            pass
        imagem = imagem or f"https://shared.cloudflare.steamstatic.com/store_item_assets/steam/apps/{it['id']}/library_hero.jpg"
        if not imagem_boa(imagem):
            return None
        return {
            "url": imagem,
            "credito": "Divulgação via Steam",
            "link": f"https://store.steampowered.com/app/{it['id']}/",
            "jogo": it.get("name", ""),
        }
    return None


def api_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GameFrameBot/1.0 (https://gameframe.com.br)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def imagem_wikipedia(termos: list[str]) -> dict | None:
    """Imagem de licença livre (Wikimedia Commons) da página da Wikipédia em português sobre o tema.
    A pt.wikipedia só aceita imagens livres; o crédito traz autor e licença, como a licença exige."""
    for termo in [t for t in termos if t and len(t) >= 3][:5]:
        alvo = normalizar(termo).split()
        try:
            hits = api_json("https://pt.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "query", "list": "search", "srsearch": termo, "srlimit": 3, "format": "json"}))["query"]["search"]
        except Exception:
            continue
        # só a página certa: título igual ao tema (ignorando acentos e pontuação) ou com uma palavra a mais
        titulo = next((h["title"] for h in hits if set(alvo) <= set(normalizar(h["title"]).split())
                       and len(normalizar(h["title"]).split()) - len(alvo) <= 1), None)
        if not titulo:
            continue
        try:
            resumo = api_json("https://pt.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(titulo.replace(" ", "_")))
            original = (resumo.get("originalimage") or {}).get("source", "")
            if not original:
                continue
            arquivo = urllib.parse.unquote(original.split("?")[0].rsplit("/", 1)[-1])
            paginas = api_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "query", "titles": f"File:{arquivo}", "prop": "imageinfo",
                 "iiprop": "url|extmetadata", "iiurlwidth": 1200, "format": "json"}))["query"]["pages"]
        except Exception:
            continue
        info = next(iter(paginas.values())).get("imageinfo", [{}])[0]
        meta = info.get("extmetadata", {})
        licenca = meta.get("LicenseShortName", {}).get("value", "")
        if not licenca or not info.get("thumburl") or not imagem_boa(info["thumburl"]):
            continue  # sem licença clara (ou não está no Commons) ou pequena demais: não usa
        autor = limpar_html(meta.get("Artist", {}).get("value", "")) or "autor desconhecido"
        return {
            "url": info["thumburl"],
            "credito": f"{autor[:40]} / {licenca}, via Wikimedia Commons",
            "link": info.get("descriptionurl", ""),
            "tema": titulo,
        }
    return None


def imagem_do_rss(e) -> str:
    for m in list(e.get("media_content", [])) + list(e.get("media_thumbnail", [])):
        if imagem_valida(m.get("url", "")):
            return imagem_valida(m["url"])
    for l in e.get("links", []):
        if l.get("rel") == "enclosure" and str(l.get("type", "")).startswith("image") and imagem_valida(l.get("href", "")):
            return imagem_valida(l["href"])
    html_bruto = " ".join([e.get("summary", "")] + [c.get("value", "") for c in e.get("content", [])])
    for src in re.findall(r'(?is)<img[^>]+src=["\']([^"\']+)', html_bruto):
        if imagem_valida(src):
            return imagem_valida(src)
    return ""


def data_item(entry) -> dt.datetime:
    for campo in ("published", "updated"):
        if entry.get(campo):
            try:
                d = parsedate_to_datetime(entry[campo])
                return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
            except (TypeError, ValueError):
                pass
    return dt.datetime.now(dt.timezone.utc)


# ------------------------------------------------------------------- 1. coleta
def coletar(fontes: list[dict]) -> list[dict]:
    agora = dt.datetime.now(dt.timezone.utc)
    itens = []
    for f in fontes:
        if f.get("ativa") is False:  # desligada no painel do admin
            continue
        if f.get("tipo") == "mtgdc500":
            itens += coletar_mtgdc500(f, agora)
            continue
        if f.get("tipo") == "mtgdc500_meta":
            itens += coletar_metagame(f, agora)
            continue
        try:
            feed = feedparser.parse(baixar(f["url"]))
        except Exception as e:  # feed fora do ar não derruba o robô
            print(f"   ! falhou {f['nome']}: {e}")
            continue
        n = 0
        for e in feed.entries[:40]:
            quando = data_item(e)
            if agora - quando > dt.timedelta(hours=f.get("janela_horas", JANELA_HORAS)):
                continue
            titulo = limpar_html(e.get("title", ""))
            fonte_real = f["nome"]
            # Google Notícias põe o veículo no fim do título: "Título - Veículo"
            if "news.google.com" in f["url"] and " - " in titulo:
                titulo, fonte_real = titulo.rsplit(" - ", 1)
            if not titulo:
                continue
            itens.append({
                "titulo": titulo,
                "resumo": limpar_html(max([e.get("summary", "")] + [c.get("value", "") for c in e.get("content", [])], key=len))[:4000],
                "link": e.get("link", ""),
                "imagem": imagem_do_rss(e),
                "fonte": fonte_real,
                "confiavel": bool(f.get("confiavel")),
                "br": bool(f.get("br")),
                "data": quando.isoformat(),
                "tokens": tokens(titulo),
            })
            n += 1
        print(f"   - {f['nome']}: {n} itens")
    return itens


def coletar_mtgdc500(f: dict, agora: dt.datetime) -> list[dict]:
    """O MTGDC500 não tem RSS: lê a lista de artigos (/artigos), que traz título, resumo, autor, data e capa.
    Uma página por rodada, e o robots.txt do site permite /artigos."""
    try:
        bruto = baixar(f["url"]).decode("utf-8", errors="replace")
    except Exception as e:
        print(f"   ! falhou {f['nome']}: {e}")
        return []
    base = urllib.parse.urljoin(f["url"], "/")
    itens = []
    for bloco in re.findall(r'(?is)<article class="[^"]*card[^"]*">(.*?)</article>', bruto):
        link = re.search(r'(?is)class="artigo-title"[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', bloco)
        data = re.search(r"(\d{2})/(\d{2})/(\d{4})", bloco)
        if not link or not data:
            continue
        quando = dt.datetime(int(data[3]), int(data[2]), int(data[1]), 12, tzinfo=dt.timezone.utc)
        if agora - quando > dt.timedelta(hours=f.get("janela_horas", JANELA_HORAS)):
            continue
        titulo = limpar_html(link[2])
        resumo = re.search(r'(?is)class="artigo-resumo"[^>]*>(.*?)</p>', bloco)
        autor = re.search(r'(?is)class="artigo-author"[^>]*>\s*(?:Por\s+)?(.*?)</div>', bloco)
        capa = re.search(r'(?is)<img[^>]+src="([^"]+)"', bloco)
        itens.append({
            "titulo": titulo,
            "resumo": limpar_html(resumo[1]) if resumo else "",
            "autor": limpar_html(autor[1]) if autor else "",
            "link": urllib.parse.urljoin(base, html.unescape(link[1])),
            "imagem": imagem_valida(urllib.parse.urljoin(base, html.unescape(capa[1]))) if capa else "",
            "fonte": f["nome"],
            "confiavel": bool(f.get("confiavel")),
            "br": bool(f.get("br")),
            "data": quando.isoformat(),
            "tokens": tokens(titulo),
        })
    print(f"   - {f['nome']}: {len(itens)} itens")
    return itens


def coletar_metagame(f: dict, agora: dt.datetime) -> list[dict]:
    """Página de metagame do MTGDC500 (números de verdade: presença, TOP 4, tendência). Vira no máximo uma
    matéria por semana: o link leva a semana no fim, e só o link conta para saber se já foi publicada."""
    try:
        bruto = baixar(f["url"]).decode("utf-8", errors="replace")
    except Exception as e:
        print(f"   ! falhou {f['nome']}: {e}")
        return []
    texto = re.sub(r"(?is)<(script|style|nav|header|footer|form|select)[^>]*>.*?</\1>", " ", bruto)
    texto = html.unescape(re.sub(r"<[^>]+>", "\n", texto))
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    texto = " ".join(linhas)
    ini = texto.find("Leitura rápida")
    texto = texto[ini if ini >= 0 else 0:][:6000]
    if len(texto) < 300:
        print(f"   - {f['nome']}: página sem dados")
        return []
    ano, semana, _ = agora.isocalendar()
    # sem "semana" no título: a IA tratava o rótulo como se o MTGDC500 publicasse um levantamento semanal
    titulo = "Metagame do Duel Commander 500: números da página de metagame do MTGDC500"
    print(f"   - {f['nome']}: 1 item (semana {semana})")
    return [{
        "titulo": titulo,
        "resumo": "Dados da página de metagame do MTGDC500 (um painel atualizado continuamente, não um relatório semanal), "
                  f"consultada pelo GameFrame em {agora.day} de {MESES[agora.month - 1]} de {agora.year}. Os números valem para o "
                  "período indicado na própria página: " + texto,
        "texto": "",
        "link": f"{f['url']}#semana-{ano}-{semana}",
        "imagem": "",
        "fonte": f["nome"],
        "confiavel": True,
        "br": True,
        "data": agora.isoformat(),
        "tokens": tokens(titulo),
        "so_link": True,
    }]


# ------------------------------------------- 2. agrupamento + 3. conferência
def agrupar(itens: list[dict]) -> list[list[dict]]:
    grupos: list[list[dict]] = []
    for it in sorted(itens, key=lambda x: x["data"], reverse=True):
        for g in grupos:
            if max(similaridade(it["tokens"], o["tokens"]) for o in g) >= 0.35:
                g.append(it)
                break
        else:
            grupos.append([it])
    return grupos


def conferido(grupo: list[dict]) -> bool:
    fontes_distintas = {normalizar(i["fonte"]) for i in grupo}
    # matéria publicada pela própria Liga (LigaMagic etc.) vale como fonte consolidada, venha de onde vier
    return len(fontes_distintas) >= 2 or any(i["confiavel"] or e_liga(i) for i in grupo)


EVENTOS = re.compile(
    r"\b(evento|torneio|campeonato|campe[aã]o|campe[oõ]es|regional|regionais|nacional|mundial|circuito|etapa|final|"
    r"ligafest|pr[eé]-?lan[cç]amento|pr[eé]-?release|lan[cç]amento oficial|festival|convention|"
    r"tournament|championship|champion|worlds|world championship|regionals?|nationals?|pro tour|grand prix|"
    r"spotlight|open|invitational|qualifier|top 8|prerelease|ycs|wcs|rcq|store championship)\b", re.I)


def pontuar(grupo: list[dict], editoria: str = "") -> float:
    fontes_distintas = len({normalizar(i["fonte"]) for i in grupo})
    # Card Games: eventos e torneios na frente (LigaFest, regionais, Worlds, pré-lançamentos...);
    # a Liga conta como mais uma fonte brasileira, com um pequeno empurrão
    texto = " ".join(i["titulo"] + " " + i["resumo"][:300] for i in grupo)
    evento = editoria in ("cards", "dc500") and bool(EVENTOS.search(texto))
    # Commander Duel 500: metagame (o que está ganhando, comandantes em alta, resultados) vem primeiro
    meta = editoria == "dc500" and bool(METAGAME.search(texto))
    liga = editoria == "cards" and any(e_liga(i) for i in grupo)
    direta = any("news.google.com" not in i["link"] for i in grupo)  # fonte direta = texto completo e imagem
    brasil = any(i.get("br") for i in grupo)  # foco do portal: cena brasileira na frente
    return (fontes_distintas * 4 + any(i["confiavel"] for i in grupo) + 1.5 * direta
            + 0.5 * any(i.get("imagem") for i in grupo) + 3 * brasil + 5 * evento + 1 * liga + 6 * meta)


METAGAME = re.compile(r"\b(metagame|meta|top ?[48]|tier|comandantes? (mais|em alta)|win ?rate|taxa de vit[oó]ria|"
                      r"resultados?|campe[aã]o|clm ?\d*|circuito|matchups?|staples?|banlist|banid[ao]s?)\b", re.I)


NAO_NOTICIA = re.compile(
    r"\b(podcast|poll|enquete|replay|review|an[aá]lise|unboxing|quiz|hor[oó]scopo|free to watch|watch on|cupom|cupons|sitewide|how to|ranked|tier list|guide|guia|"
    r"como (fazer|conseguir|obter|desbloquear|encontrar)|the \d+ best|os \d+ melhores|walkthrough|detonado|decks de|artigos e not[ií]cias de|faqs?|value report|episode|epis[oó]dio|s\d+ ?e\d+|deck (magic|pok[eé]mon|yu-gi-oh|one piece|lorcana)|explained|explicad[oa]s?)\b|\d+% off\b|\bvs\.? [^|]+\||^(what|which|where|when) (are|is|was|to)\b|^o que (é|são)\b|\|\s*(brewer'?s kitchen|instant deck tech|budget magic|against the odds|much abrew|goldfish gladiators|single scoop|stream highlights|deck tech)\b", re.I)  # guias e séries de vídeo


GAMES = re.compile(
    r"\b(jogos?|games?|gamers?|gaming|videogames?|video games?|consoles?|playstation|ps[45]|xbox|nintendo|switch ?2?|steam|"
    r"e-?sports?|cblol|valorant|cs ?2|counter-strike|league of legends|lol|free fire|minecraft|fortnite|roblox|gta|"
    r"rpg|mmo|dlc|gameplay|trailer|remake|remaster|tcg|card games?|cartas?|decks?|magic|mtg|pok[eé]mon|yu-gi-oh|lorcana|"
    r"hearthstone|marvel snap|one piece card|riot|ubisoft|capcom|sega|bandai|rockstar|blizzard|activision|bethesda|"
    r"epic games|square enix|konami|nexon|krafton|pubg|halo|zelda|mario|metroid|bungie|kotor|indie|est[uú]dio)\b", re.I)


CARDS = re.compile(
    r"\b(tcg|ccg|card games?|jogo de cartas|cartas?|magic|mtg|pok[eé]mon (tcg|estampas)|yu-gi-oh|lorcana|one piece card|"
    r"hearthstone|marvel snap|flesh and blood|digimon card|star wars unlimited|secret lair|commander|booster|decks?|"
    r"banlist|banned|unbanned|pioneer|modern|standard|pauper|draft|pr[eé]-?release|expans[aã]o|set|"
    r"liga ?(magic|pokemon|pok[eé]mon|yugioh|onepiece|lorcana)|ligafest|circuito|torneio|campeonato|campe[aãoõ]e?s?|regional|nacional)\b", re.I)


PALAVRAS_PT = {"o", "os", "as", "do", "da", "dos", "das", "de", "para", "com", "no", "na", "nos", "nas",
               "um", "uma", "pelo", "pela", "sobre", "e", "em", "que", "seu", "sua"}


def liga_e_artigo(titulo: str) -> bool:
    """Os sites da Liga são também lojas: o Google indexa sobretudo páginas de carta, deck e produto.
    Matéria de verdade tem título em frase, em português, sem código de carta, colchetes ou estado (NM)."""
    if re.search(r"[\[\]|]|\(.*\)|\b(NM|SP|ENG|PT)\b|busca:|tuck box|\bdeck\b|\bcards?\b de", titulo, re.I):
        return False
    palavras = re.findall(r"\w+", titulo.lower())
    return len(palavras) >= 5 and not titulo.isupper() and len(PALAVRAS_PT & set(palavras) - {"e"}) >= 2


def e_liga(item: dict) -> bool:
    return normalizar(item["fonte"]).replace(" ", "").startswith("liga")


REDES_SOCIAIS = {"facebook", "instagram", "youtube", "tiktok", "x", "twitter", "reddit", "threads", "kwai", "linkedin", "twitch"}


def e_noticia(grupo: list[dict], editoria: str = "") -> bool:
    grupo = [i for i in grupo if normalizar(i["fonte"]).strip() not in REDES_SOCIAIS]  # post não é matéria
    if not grupo:
        return False
    if editoria == "dc500":
        # editoria também informativa: guias, análises de deck e de metagame valem; só precisa ser do formato
        return any(DC500.search(i["titulo"] + " " + i["resumo"][:400]) or "mtgdc500" in i["link"] for i in grupo)
    if all(e_liga(i) for i in grupo):
        # da Liga só passam matérias (não páginas de loja); o filtro de guias/listas não vale para elas
        return any(liga_e_artigo(i["titulo"]) for i in grupo)
    """Filtros baratos antes da IA (economizam a cota grátis): precisa ser sobre o tema e não ser podcast/review."""
    if any(NAO_NOTICIA.search(i["titulo"]) for i in grupo):
        return False
    if all(len(i["titulo"].split()) < 4 for i in grupo):  # nome de carta ou de deck solto não é manchete
        return False
    tema = CARDS if editoria == "cards" else GAMES
    return any(tema.search(i["titulo"] + " " + i["resumo"][:400]) for i in grupo)


def ja_publicado(grupo: list[dict], publicadas: list[dict]) -> bool:
    links = {i["link"] for i in grupo}
    for p in publicadas:
        if links & {f["link"] for f in p.get("fontes", [])}:
            return True
        alvo = tokens(p.get("titulo_fonte", ""))
        if any(similaridade(i["tokens"], alvo) >= 0.5 for i in grupo if not i.get("so_link")):
            return True
    return False


def fontes_unicas(grupo: list[dict]) -> list[dict]:
    """Um link por veículo, preferindo o link direto ao redirecionamento do Google Notícias."""
    por_nome: dict[str, dict] = {}
    for i in grupo:
        k = normalizar(i["fonte"]).strip()
        atual = por_nome.get(k)
        if not atual or ("news.google.com" in atual["link"] and "news.google.com" not in i["link"]):
            por_nome[k] = {"nome": i["fonte"], "link": i["link"]}
    return list(por_nome.values())[:6]


# --------------------------------------------------------- 5. originalidade
def ngramas(texto: str, n: int = 6) -> set[tuple]:
    p = normalizar(texto).split()
    return {tuple(p[i:i + n]) for i in range(len(p) - n + 1)}


def taxa_copia(gerado: str, fonte: str) -> float:
    g = ngramas(gerado)
    return len(g & ngramas(fonte)) / len(g) if g else 0.0


MESES = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
MESES_EN = "january february march april may june july august september october november december".split()


def fatos_sem_fonte(materia: dict, texto_fonte: str) -> list[str]:
    """Números (datas, anos, preços, porcentagens) e meses do texto gerado que não aparecem nas fontes.
    É o principal sinal de que a IA inventou um fato."""
    bruto = " ".join([materia.get("titulo", ""), materia.get("linha_fina", "")] + materia.get("corpo", []))
    # "14/01/2027" vira "14 janeiro 2027", para comparar com fontes que escrevem a data por extenso
    bruto = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b",
                   lambda m: f"{m.group(1)} {MESES[int(m.group(2)) - 1]} {m.group(3) or ''}" if 1 <= int(m.group(2)) <= 12 else m.group(0), bruto)
    gerado = normalizar(bruto)
    fonte = normalizar(texto_fonte)
    numeros_fonte = set(re.findall(r"\d+", fonte.replace(".", "").replace(",", " ")))
    # datas numéricas da fonte (14/01) também valem por extenso, e vice-versa
    meses_fonte = {MESES[i] for i in range(12) if MESES[i] in fonte or MESES_EN[i] in fonte}
    meses_fonte |= {MESES[int(m) - 1] for m in re.findall(r"\b\d{1,2}/(\d{1,2})\b", fonte) if 1 <= int(m) <= 12}
    faltando = []
    for n in set(re.findall(r"\d+", gerado.replace(".", "").replace(",", " "))):
        if len(n) >= 2 and n not in numeros_fonte and n.lstrip("0") not in numeros_fonte:
            faltando.append(n)
    for m in MESES:
        if re.search(rf"\b{m}\b", gerado) and m not in meses_fonte:
            faltando.append(m)
    return sorted(faltando)


# ---------------------------------------------------------------- 4. redação
SISTEMA = """Você é redator do GameFrame, portal brasileiro de notícias de games.
Voz do portal: português do Brasil, direto, bem-humorado na medida, sem clickbait e sem exagero.
Contextualize para o leitor brasileiro quando fizer sentido (preço em reais, lançamento no Brasil, horário de Brasília, cena nacional).

Regras inegociáveis:
- Escreva uma matéria ORIGINAL. As fontes são só base factual: nunca copie frases ou parágrafos, nem traduza literalmente. Reestruture, resuma e explique com suas palavras.
- Use SOMENTE fatos presentes nas fontes. Não invente números, datas, preços, plataformas, falas ou detalhes, nem complete com o que você sabe de memória. Se algo não estiver claro, não afirme.
- Cada matéria trata de UM assunto. Se as fontes falarem de assuntos diferentes, escreva só sobre o da Fonte 1.
- Não escreva parágrafos genéricos sobre o Brasil. Só cite Brasil (lançamento, preço em reais, horário, versão em português) quando as fontes disserem; nunca deduza que algo "chega no Brasil na mesma data".
- Se o assunto ainda não foi confirmado oficialmente (vazamento, rumor, "segundo insiders"), deixe isso explícito no texto e marque tipo "rumor".
- Citações diretas só se estiverem nas fontes, curtas e atribuídas.
- Se o material for curto, escreva uma NOTA CURTA (2 parágrafos) só com o que está confirmado, sem encher linguiça. Material curto não é motivo para recusar.
- Cartas: se as fontes citarem cartas específicas de um card game pelo nome, liste-as em "cartas" com o nome oficial em inglês, exatamente como impresso na carta (Lorcana: "Personagem - Versão"), e escreva esse mesmo nome no texto ao citá-las. Só cartas que aparecem nas fontes; nunca invente. Lista vazia se nenhuma carta específica for citada.
- Marque publicar=false só se o material não for sobre games/card games, for propaganda/oferta patrocinada, não tiver nenhum fato noticioso claro (ex.: podcast, review, guia, lista de ofertas) ou for sobre filme/série sem ligação com games. Exceção: na editoria Commander Duel 500, guias e análises do formato são publicáveis."""

ESQUEMA = {
    "type": "object",
    "properties": {
        "publicar": {"type": "boolean"},
        "motivo": {"type": "string", "description": "Por que publicar ou não, em uma frase."},
        "titulo": {"type": "string", "description": "Título próprio, até 90 caracteres."},
        "linha_fina": {"type": "string", "description": "Subtítulo de uma frase."},
        "corpo": {"type": "array", "items": {"type": "string"}, "description": "2 a 6 parágrafos."},
        "tipo": {"type": "string", "enum": ["noticia", "lancamento", "anuncio", "rumor", "esports", "atualizacao", "promocao", "evento", "guia", "analise"]},
        "tags": {"type": "array", "items": {"type": "string"}, "description": "Até 5 tags curtas (jogos, plataformas, empresas)."},
        "jogo": {"type": "string", "description": "Nome oficial, em inglês, do único jogo central da notícia (ex.: 'Grand Theft Auto VI'). Vazio se a notícia não for sobre um jogo específico."},
        "cartas": {
            "type": "array",
            "description": "Cartas específicas citadas pelo nome nas fontes (até 8). Vazia se nenhuma.",
            "items": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string", "description": "Nome oficial em inglês, exatamente como impresso."},
                    "jogo": {"type": "string", "enum": JOGOS},
                },
                "required": ["nome", "jogo"],
            },
        },
    },
    "required": ["publicar", "motivo", "titulo", "linha_fina", "corpo", "tipo", "tags", "jogo", "cartas"],
}


class CotaEsgotada(Exception):
    """A cota grátis do dia acabou: para a rodada sem quebrar nada."""


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


ESGOTADOS: set[str] = set()   # modelos que bateram o limite diário nesta rodada
ESQUEMA_ATIVO = ESQUEMA       # troca para a versão sem "cartas" se a API recusar o esquema


def _sem_cartas(esq: dict) -> dict:
    return {**esq, "properties": {k: v for k, v in esq["properties"].items() if k != "cartas"},
            "required": [k for k in esq["required"] if k != "cartas"]}


def chamar_gemini(chave: str, pedido: str) -> dict:
    """Tenta cada modelo grátis em ordem; pula os que estão sem cota do dia e espera um pouco pelos ocupados."""
    global INICIO_MODELO, ESQUEMA_ATIVO
    for n, modelo in enumerate(MODELOS[INICIO_MODELO:], start=INICIO_MODELO):
        if modelo in ESGOTADOS:
            continue
        tentativa = 0
        while tentativa < 2:
            corpo = {
                "model": modelo,
                "system_instruction": SISTEMA,
                "input": pedido,
                "response_format": {"type": "text", "mime_type": "application/json", "schema": ESQUEMA_ATIVO},
                "generation_config": {"thinking_level": "low", "max_output_tokens": 8192},
            }
            req = urllib.request.Request(
                GEMINI_URL,
                data=json.dumps(corpo).encode(),
                method="POST",
                headers={"x-goog-api-key": chave, "Content-Type": "application/json", "Api-Revision": "2026-05-20"},
            )
            try:
                with urllib.request.urlopen(req, timeout=240) as r:  # o plano grátis pode demorar
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                try:
                    erro = json.loads(e.read()).get("error", {})
                except (ValueError, AttributeError):
                    erro = {}
                codigo = str(erro.get("code") or erro.get("status") or "")
                mensagem = str(erro.get("message", ""))
                # limite diário (plano grátis: cerca de 20 pedidos por dia por modelo): não adianta esperar
                if e.code == 429 and (codigo in ("quota_exceeded", "RESOURCE_EXHAUSTED") or re.search(r"(?i)per day|daily", mensagem)):
                    ESGOTADOS.add(modelo)
                    print(f"     ~ cota do dia esgotada no {modelo}")
                    break
                # rede de segurança: se a API recusar o esquema com "cartas", segue no formato antigo
                if e.code == 400 and ESQUEMA_ATIVO is ESQUEMA and re.search(r"(?i)schema|response_format", mensagem):
                    print(f"     ~ API recusou o esquema com cartas ({mensagem[:120]}); seguindo sem cartas")
                    ESQUEMA_ATIVO = _sem_cartas(ESQUEMA)
                    continue
                if e.code in (429, 500, 503):
                    tentativa += 1
                    if tentativa == 1:
                        print(f"     ~ {modelo} ocupado ({e.code} {codigo}), tentando de novo em 30s")
                        time.sleep(30)
                        continue
                    print(f"     ~ {modelo} segue ocupado, passando para o modelo reserva")
                    INICIO_MODELO = max(INICIO_MODELO, min(n + 1, len(MODELOS) - 1))  # resto da rodada vai direto ao reserva
                    break
                raise RuntimeError(f"erro da API ({e.code} {codigo}): {mensagem[:200]}")
            except (TimeoutError, urllib.error.URLError) as e:
                print(f"     ~ {modelo} não respondeu ({e}), passando para o modelo reserva")
                break
    if all(m in ESGOTADOS for m in MODELOS):
        raise CotaEsgotada("todos os modelos grátis atingiram a cota do dia")
    INICIO_MODELO = 0  # todos ocupados: no próximo pedido volta a tentar o principal, que pode ter se recuperado
    raise RuntimeError("todos os modelos grátis estão indisponíveis agora")


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELOS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]  # plano grátis da Groq: cerca de 1.000 pedidos/dia
GROQ_ESGOTADOS: set[str] = set()


def chamar_groq(chave: str, pedido: str) -> str:
    """Segunda IA grátis (Groq), usada quando o Gemini fica sem cota. Devolve o texto JSON da resposta."""
    instrucao = (SISTEMA + "\n\nResponda SOMENTE com um objeto JSON válido, sem texto antes ou depois, com estes campos:\n"
                 + json.dumps(ESQUEMA_ATIVO, ensure_ascii=False))
    for modelo in GROQ_MODELOS:
        if modelo in GROQ_ESGOTADOS:
            continue
        # tenta o formato garantido pelo esquema; se a Groq recusar, cai para "só JSON" (o robô valida os campos)
        formatos = [{"type": "json_schema", "json_schema": {"name": "materia", "schema": ESQUEMA_ATIVO, "strict": False}},
                    {"type": "json_object"}]
        espera = 0
        while formatos:
            corpo = {"model": modelo, "max_tokens": 8192, "response_format": formatos[0],
                     "messages": [{"role": "system", "content": instrucao}, {"role": "user", "content": pedido}]}
            req = urllib.request.Request(GROQ_URL, data=json.dumps(corpo).encode(), method="POST",
                                         headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json",
                                                  "User-Agent": "GameFrameBot/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    resp = json.loads(r.read())
                return resp["choices"][0]["message"]["content"] or ""
            except urllib.error.HTTPError as e:
                try:
                    erro = json.loads(e.read()).get("error", {})
                except (ValueError, AttributeError):
                    erro = {}
                mensagem = str(erro.get("message", ""))
                if e.code == 429 and re.search(r"(?i)per day|\bTPD\b|\bRPD\b|daily", mensagem):
                    GROQ_ESGOTADOS.add(modelo)
                    print(f"     ~ cota do dia esgotada na Groq ({modelo})")
                    break
                if e.code == 429 and espera < 2:  # limite por minuto: espera e tenta de novo
                    espera += 1
                    pausa = min(int(float(e.headers.get("retry-after", "20") or 20)) + 1, 60)
                    print(f"     ~ Groq pediu uma pausa de {pausa}s")
                    time.sleep(pausa)
                    continue
                if e.code == 400 and len(formatos) > 1:
                    print(f"     ~ Groq recusou o formato com esquema ({mensagem[:100]}); tentando só JSON")
                    formatos.pop(0)
                    continue
                if e.code in (404, 400) and re.search(r"(?i)model", mensagem):
                    print(f"     ~ modelo {modelo} indisponível na Groq, tentando o próximo")
                    break
                if e.code in (500, 502, 503):
                    print(f"     ~ Groq instável ({e.code}), tentando o próximo modelo")
                    break
                raise RuntimeError(f"erro da Groq ({e.code}): {mensagem[:200]}")
            except (TimeoutError, urllib.error.URLError, KeyError, IndexError) as e:
                print(f"     ~ Groq não respondeu direito ({e}), tentando o próximo modelo")
                break
    if all(m in GROQ_ESGOTADOS for m in GROQ_MODELOS):
        raise CotaEsgotada("a Groq também atingiu a cota do dia")
    raise RuntimeError("Groq indisponível agora")


def texto_do_gemini(resp: dict) -> str:
    if resp.get("status") != "completed":
        raise RuntimeError(f"resposta do Gemini descartada (status {resp.get('status')})")
    saidas = [s for s in resp.get("steps", []) if s.get("type") == "model_output"]
    return "".join(c.get("text", "") for c in (saidas[-1].get("content", []) if saidas else []) if c.get("type") == "text")


def chamar_ia(chaves: dict, pedido: str) -> tuple[str, str]:
    """Gemini primeiro; quando os modelos dele ficam sem cota (ou fora do ar), a Groq, se houver chave.
    Devolve (texto JSON, nome da IA que escreveu)."""
    falha_gemini = None
    if chaves.get("gemini") and not all(m in ESGOTADOS for m in MODELOS):
        try:
            return texto_do_gemini(chamar_gemini(chaves["gemini"], pedido)), "gemini"
        except (CotaEsgotada, RuntimeError, urllib.error.URLError, TimeoutError) as e:
            falha_gemini = e
    if chaves.get("groq"):
        if falha_gemini:
            print("     ~ passando para a Groq")
        try:
            return chamar_groq(chaves["groq"], pedido), "groq"
        except CotaEsgotada:
            if all(m in ESGOTADOS for m in MODELOS) or not chaves.get("gemini"):
                raise CotaEsgotada("Gemini e Groq atingiram a cota do dia")
            raise RuntimeError("Groq sem cota e Gemini indisponível agora")
    if isinstance(falha_gemini, CotaEsgotada) or (chaves.get("gemini") and all(m in ESGOTADOS for m in MODELOS)):
        raise CotaEsgotada("todos os modelos grátis atingiram a cota do dia")
    raise falha_gemini or RuntimeError("nenhuma IA configurada")


def redigir(chave: dict, editoria: str, grupo: list[dict], aviso_extra: str = "", pedido: str = "") -> dict | None:
    material = "\n\n".join(
        f"[Fonte {k + 1}] {i['fonte']} ({i['data'][:10]})" + (f", artigo de {i['autor']}" if i.get("autor") else "") + f"\nTítulo: {i['titulo']}\nResumo: {i['resumo'] or '(sem resumo)'}"
        + (f"\nTrecho da matéria original: {i['texto']}" if i.get("texto") else "")
        for k, i in enumerate(grupo[:6])
    )
    regional = ""
    if editoria == "cards":
        regional = (
            "\n\nCOMO ESCREVER PARA O LEITOR BRASILEIRO DE CARD GAMES:\n"
            "- Se as fontes estiverem em inglês, escreva tudo em português claro, sem tradução literal nem frases truncadas.\n"
            "- Nomes de cartas, coleções e mecânicas: mantenha o nome oficial em inglês, como os jogadores brasileiros falam; "
            "se a coleção tiver nome oficial em português citado nas fontes, mencione os dois na primeira vez.\n"
            "- Explique em poucas palavras termos que o leitor casual pode não conhecer (ex.: banimento, Commander, meta, booster).\n"
            "- Diga o que muda para quem joga no Brasil quando as fontes permitirem (lançamento ou evento no Brasil, versão em português). "
            "Se as fontes não disserem nada sobre o Brasil, não invente: não cite datas, preços ou disponibilidade brasileiros.\n"
            "- Eventos e torneios: destaque quando, onde, formato, premiação e resultados, se estiverem nas fontes."
        )
    if editoria == "dc500":
        regional = (
            "\n\nCOMO ESCREVER NA EDITORIA COMMANDER DUEL 500 (editoria de notícias E informativa):\n"
            "- Aqui guias, análises de deck, de comandante e de metagame, relatos de torneio e textos de opinião da comunidade "
            "SÃO publicáveis: escreva uma matéria que explique ao leitor o que o artigo original traz de útil. "
            "Recuse só propaganda pura ou texto sem conteúdo sobre o formato.\n"
            "- Quando a fonte for um artigo assinado, diga no texto quem escreveu e onde (ex.: 'em artigo no MTGDC500, Fulano analisa...'). "
            "Opiniões do autor são dele: atribua, não apresente como fato.\n"
            "- Na primeira menção, explique em uma frase que o Commander Duel 500 (ou Duel Commander 500, DC500) é o Duel Commander 1x1 "
            "com teto de R$500 nas cartas do deck, sem contar o comandante.\n"
            "- Nomes de cartas e comandantes: nome oficial em inglês, como os jogadores falam, e liste-os em 'cartas' (jogo 'magic').\n"
            "- Foco da editoria: METAGAME. Sempre que as fontes trouxerem, destaque quais comandantes e estratégias estão mais presentes, "
            "quem tem melhor desempenho (TOP 4, títulos, taxa de vitória), quem está crescendo ou caindo e o que isso muda para quem vai jogar "
            "o próximo torneio. Números só exatamente como estão nas fontes; diga a fonte (ex.: 'segundo os dados do MTGDC500') e não invente período.\n"
            "- Torneios: quando, onde (loja, cidade), número de jogadores, comandantes no topo e campeão, se estiverem nas fontes.\n"
            "- Use tipo 'guia' para guias e explicações, 'analise' para análises de deck ou metagame, 'evento' para torneios."
        )
    pedido = (
        f"Editoria: {EDITORIAS[editoria]}{regional}\n\nMaterial apurado de {len(grupo)} fonte(s):\n\n{material}\n\n"
        "Escreva a matéria do GameFrame sobre esse assunto."
        + (f"\n\nPAUTA PEDIDA PELO EDITOR: {pedido}\nEscreva sobre esse tema, usando só o que as fontes dizem sobre ele; ignore as fontes "
           "que não tratem do tema. Publique, a não ser que nenhuma fonte traga algo sobre o tema (aí publicar=false e explique em 'motivo')."
           if pedido else "")
        + (f"\n\nATENÇÃO: {aviso_extra}" if aviso_extra else "")
    )
    try:
        texto, ia = chamar_ia(chave, pedido)
    except (RuntimeError, urllib.error.URLError, TimeoutError) as e:
        print(f"     ! {e}")
        return None
    finally:
        time.sleep(PAUSA_ENTRE_CHAMADAS)  # respeita o limite por minuto dos planos grátis

    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())  # alguns modelos embrulham o JSON em ```
    try:
        materia = json.loads(texto)
    except json.JSONDecodeError:
        print("     ! JSON inválido na resposta")
        return None
    if isinstance(materia, dict):
        materia.setdefault("jogo", "")
        materia.setdefault("cartas", [])
        materia["_ia"] = ia
    if not isinstance(materia, dict) or any(k not in materia for k in ESQUEMA_ATIVO["required"]):
        print("     ! resposta sem todos os campos")
        return None
    # a Groq segue o esquema com menos rigor: corrige os desvios óbvios e confere os tipos antes de usar
    if isinstance(materia.get("corpo"), str):
        materia["corpo"] = [p.strip() for p in re.split(r"\n\s*\n|\n", materia["corpo"]) if p.strip()]
    if isinstance(materia.get("tags"), str):
        materia["tags"] = [t.strip() for t in materia["tags"].split(",") if t.strip()]
    if isinstance(materia.get("publicar"), str):
        materia["publicar"] = materia["publicar"].strip().lower() in ("true", "sim", "yes")
    for campo in ("titulo", "linha_fina", "motivo", "jogo", "tipo"):
        if materia.get(campo) is None:
            materia[campo] = ""
    textos = lambda v: isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)
    if not (isinstance(materia["publicar"], bool) and isinstance(materia["titulo"], str) and isinstance(materia["linha_fina"], str)
            and textos(materia["tags"]) and (textos(materia["corpo"]) or not materia["publicar"])):
        print("     ! resposta com campos em formato errado")
        return None
    if materia["publicar"] and not (materia["titulo"].strip() and 1 <= len(materia["corpo"]) <= 8):
        print("     ! resposta sem título ou com corpo fora do tamanho")
        return None
    if not isinstance(materia.get("cartas"), list):
        materia["cartas"] = []
    # tira marcações de Markdown (*itálico*, **negrito**, `código`) que algumas IAs usam: o site mostraria os símbolos
    md = lambda t: re.sub(r"(\*\*|\*)(?=\S)(.+?)(?<=\S)\1", r"\2", t).replace("`", "")
    materia["titulo"], materia["linha_fina"] = md(materia["titulo"]), md(materia["linha_fina"])
    materia["corpo"] = [md(p) for p in materia["corpo"]]
    if materia["tipo"] not in ESQUEMA["properties"]["tipo"]["enum"]:
        materia["tipo"] = "noticia"
    return materia


def escrever(chave: dict, editoria: str, g: list[dict], ja_temos: list[dict], pool: list[dict], pedido: str = "") -> dict | None:
    """Redige a matéria de um assunto e monta o item do site. Devolve None se não for publicada."""
    enriquecer(g)
    # a data de publicação de cada fonte também vai para a IA, então conta como fato com fonte
    datas = " ".join(f"{int(i['data'][8:10])} de {MESES[int(i['data'][5:7]) - 1]} de {i['data'][:4]}" for i in g if len(i.get("data", "")) >= 10)
    texto_fonte = " ".join(i["titulo"] + " " + i["resumo"] + " " + i.get("texto", "") for i in g) + " " + datas
    materia = redigir(chave, editoria, g, pedido=pedido)
    if materia and materia["publicar"]:
        taxa = taxa_copia(" ".join(materia["corpo"]), texto_fonte)
        if taxa > LIMITE_COPIA:
            print(f"     ~ parecido demais com a fonte ({taxa:.0%}), reescrevendo")
            materia = redigir(chave, editoria, g, pedido=pedido, aviso_extra="a versão anterior ficou parecida demais com a fonte; reescreva com estrutura e frases totalmente suas.")
            if materia and taxa_copia(" ".join(materia["corpo"]), texto_fonte) > LIMITE_COPIA:
                print("     x descartada por originalidade insuficiente")
                return None
    if materia and materia["publicar"]:
        inventados = fatos_sem_fonte(materia, texto_fonte)
        if inventados:
            print(f"     ~ dados que não estão nas fontes ({', '.join(inventados)}), reescrevendo")
            materia = redigir(chave, editoria, g, pedido=pedido, aviso_extra="a versão anterior trouxe dados que NÃO estão nas fontes ("
                              + ", ".join(inventados) + "). Reescreva usando só o que as fontes dizem.")
            if materia and materia["publicar"] and fatos_sem_fonte(materia, texto_fonte):
                print(f"     x descartada: insiste em dados sem fonte ({', '.join(fatos_sem_fonte(materia, texto_fonte))})")
                return None
    if not materia or not materia["publicar"]:
        if materia:
            print(f"     - não publicada: {materia['motivo']}")
        return None

    # mesma notícia já publicada (ex.: veio em inglês no Mundo e em português no Brasil)?
    novo = tokens(materia["titulo"])
    repetida = next((p["titulo"] for p in ja_temos if similaridade(novo, tokens(p["titulo"])) >= 0.4), None)
    repetida = repetida or assunto_repetido(assunto_da_materia(materia) | {t for i in g for t in i["tokens"]}, ja_temos)
    # pauta pedida pelo editor e metagame da semana podem voltar a um assunto já coberto
    if repetida and not (pedido or any(i.get("so_link") for i in g)):
        print(f"     - repetida, já temos: {repetida[:70]}")
        return None

    cartas = buscar_cartas(materia.get("cartas") if isinstance(materia.get("cartas"), list) else [])
    if cartas:
        print(f"     ¤ cartas: {', '.join(c['nome'] for c in cartas)}")
    agora = dt.datetime.now(dt.timezone.utc)
    uid = hashlib.sha1(g[0]["link"].encode()).hexdigest()[:8]
    return {
        "id": f"{slugify(materia['titulo'])}-{uid}",
        "editoria": editoria,
        "titulo": materia["titulo"],
        "linha_fina": materia["linha_fina"],
        "corpo": materia["corpo"],
        "tipo": materia["tipo"],
        "tags": materia["tags"][:5],
        "publicado_em": agora.isoformat(timespec="seconds"),
        "fontes": fontes_unicas(g),
        "cartas": cartas,
        "imagem": (escolher_imagem(g) or capa_da_carta(cartas) or imagem_parecida(materia, g, pool)
                   or imagem_steam(materia.get("jogo", "")) or imagem_wikipedia([materia.get("jogo", "")])),
        # wikipedia só pelo nome do jogo: pelas tags já veio foto sem relação (tag "Holiday" -> um político)
        "titulo_fonte": g[0]["titulo"],
        "conferida_por": len({normalizar(i["fonte"]).strip() for i in g}),
        "ia": materia.get("_ia", ""),
    }


# ------------------------------------------------------- pauta pedida no painel
def fontes_do_pedido(tema: str, editoria: str, links: list[str], fontes: dict) -> list[dict]:
    """Material para uma matéria pedida pelo editor: links que ele mandou, busca do tema no Google Notícias
    (30 dias, em português e em inglês) e, no Commander Duel 500, os artigos e o metagame do MTGDC500."""
    agora = dt.datetime.now(dt.timezone.utc)
    itens = []
    for link in links:  # o editor escolheu: contam como fonte confiável
        texto, img = ler_pagina(link)
        if not texto:
            print(f"   ! não consegui ler {link}")
            continue
        try:
            bruto = baixar(link)[:400_000].decode("utf-8", errors="replace")
            titulo = meta_tag(bruto, "og:title", "twitter:title") or limpar_html((re.search(r"(?is)<title>(.*?)</title>", bruto) or [""," "])[1])
        except Exception:
            titulo = ""
        itens.append({"titulo": titulo or tema, "resumo": texto, "texto": "", "link": link, "imagem": img,
                      "fonte": urllib.parse.urlparse(link).netloc.removeprefix("www."), "confiavel": True, "br": True,
                      "data": agora.isoformat(), "tokens": tokens(titulo or tema)})
    q = urllib.parse.quote_plus(f"{tema} when:30d")
    busca = [
        {"nome": "Google Notícias", "url": f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419", "janela_horas": 720, "br": True},
        {"nome": "Google News", "url": f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en", "janela_horas": 720},
    ]
    if editoria == "dc500":
        for f in fontes.get("dc500", []):
            if f.get("tipo") == "mtgdc500":
                busca.append({**f, "janela_horas": 24 * 365})
            elif f.get("tipo") == "mtgdc500_meta":
                busca.append(f)
    achados = coletar(busca)
    alvo = {t for t in tokens(tema) if t not in GENERICAS}
    relevancia = lambda i: len(alvo & tokens(i["titulo"] + " " + i["resumo"][:600]))
    meta_pedido = editoria == "dc500" and METAGAME.search(tema)
    bons = [i for i in achados if relevancia(i) or (meta_pedido and i.get("so_link"))]
    # notícia antes de guia/lista (fora do DC500, onde guia também vale), depois a mais ligada ao tema
    guia = lambda i: editoria != "dc500" and bool(NAO_NOTICIA.search(i["titulo"]))
    bons.sort(key=lambda i: (not guia(i), relevancia(i), "news.google.com" not in i["link"], i["data"]), reverse=True)
    vistos, grupo = set(), list(itens)
    for i in bons:
        k = normalizar(i["fonte"]) + "|" + normalizar(i["titulo"])[:60]
        if k not in vistos and len(grupo) < 6:
            vistos.add(k)
            grupo.append(i)
    return grupo


def rodar_pedido(args, chave: dict, publicadas: list[dict], fontes: dict) -> None:
    tema = args.tema.strip()[:200]
    links = [l for l in re.split(r"[\s,]+", args.links or "") if l.startswith(("http://", "https://"))][:3]
    print(f"\n== PAUTA PEDIDA: {tema} ({args.editoria_pedido}) ==")
    grupo = fontes_do_pedido(tema, args.editoria_pedido, links, fontes)
    for i in grupo:
        print(f"   · {i['fonte']}: {i['titulo'][:90]}")
    if not grupo or not conferido(grupo):
        print("\nNão achei fontes suficientes sobre esse tema (precisa de 2 veículos diferentes, ou um link seu, "
              "ou uma fonte confiável). Tente um tema mais específico ou mande um link de referência.")
        sys.exit(1)
    if args.simular:
        print("\n(simulação: nada foi gravado)")
        return
    item = escrever(chave, args.editoria_pedido, grupo, publicadas, [i for i in grupo if i.get("imagem")], pedido=tema)
    if not item:
        print("\nA IA não publicou a matéria pedida (veja o motivo acima).")
        sys.exit(1)
    item["pedida"] = tema
    todas = ([item] + publicadas)[:MAX_NOTICIAS_GUARDADAS]
    ARQ_NOTICIAS.write_text(json.dumps(todas, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n+ matéria pedida publicada: {item['titulo']}")


# ---------------------------------------------------------------- principal
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--simular", action="store_true", help="não chama a IA nem grava nada")
    ap.add_argument("--por-editoria", type=int, default=5, help="máximo de matérias novas por editoria")
    ap.add_argument("--so", choices=list(EDITORIAS), nargs="+", help="rodar só estas editorias (ex.: --so cards)")
    ap.add_argument("--tema", default="", help="pauta pedida no painel: escreve só uma matéria sobre este tema")
    ap.add_argument("--editoria-pedido", choices=list(EDITORIAS), default="dc500")
    ap.add_argument("--links", default="", help="links de referência para a pauta pedida (até 3)")
    args = ap.parse_args()

    fontes = json.loads(ARQ_FONTES.read_text(encoding="utf-8"))
    publicadas = json.loads(ARQ_NOTICIAS.read_text(encoding="utf-8")) if ARQ_NOTICIAS.exists() else []
    publicadas = [p for p in publicadas if not p.get("exemplo")]  # conteúdo de demonstração sai na 1ª rodada

    chave = ""
    if not args.simular:
        # chave local opcional: arquivo .env na raiz do projeto com GEMINI_API_KEY=... (fica fora do git)
        env = RAIZ / ".env"
        if env.exists():
            for linha in env.read_text(encoding="utf-8-sig").splitlines():
                if "=" in linha and not linha.lstrip().startswith("#"):
                    k, v = linha.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        chave = {"gemini": os.environ.get("GEMINI_API_KEY", ""), "groq": os.environ.get("GROQ_API_KEY", "")}
        if not any(chave.values()):
            sys.exit("Falta a chave GEMINI_API_KEY e/ou GROQ_API_KEY (no arquivo .env ou nos secrets do GitHub).")
        print("IAs configuradas: " + ", ".join(k for k, v in chave.items() if v))

    if args.tema.strip():
        rodar_pedido(args, chave, publicadas, fontes)
        return

    cota_acabou = False
    novas = []
    # coleta tudo antes: assim uma notícia sem foto pode usar a de outro veículo, mesmo de outra editoria
    coletados = {}
    for editoria in args.so or EDITORIAS:
        print(f"\n== coletando {editoria.upper()} ==")
        coletados[editoria] = coletar(fontes.get(editoria, []))
    pool = [i for itens in coletados.values() for i in itens if i.get("imagem")]
    calibrar_raridade([i["titulo"] + " " + i["resumo"][:300] for itens in coletados.values() for i in itens]
                      + [p["titulo"] + " " + p.get("linha_fina", "") for p in publicadas])

    # rodízio entre as editorias (Brasil, Mundo, Card Games, Brasil...): se a cota das IAs acabar
    # no meio da rodada, todas as editorias já receberam matérias
    filas = {}
    for editoria in args.so or EDITORIAS:
        itens = coletados[editoria]
        grupos = agrupar(itens)
        aprovados = [g for g in grupos if conferido(g) and e_noticia(g, editoria) and not ja_publicado(g, publicadas)]
        aprovados.sort(key=lambda g: pontuar(g, editoria), reverse=True)
        print(f"   {editoria}: {len(itens)} itens -> {len(grupos)} assuntos -> {len(aprovados)} conferidos e inéditos")
        filas[editoria] = {"pautas": aprovados, "feitas": 0, "tentativas": 0}

    while not cota_acabou:
        andou = False
        for editoria, f in filas.items():
            # pautas recusadas também gastam cota: no máximo 3 tentativas por vaga
            if cota_acabou or not f["pautas"] or f["feitas"] >= args.por_editoria or f["tentativas"] >= args.por_editoria * 3:
                continue
            g = f["pautas"].pop(0)
            if ja_publicado(g, novas):
                continue
            # mesmo assunto já publicado com outras palavras? descarta antes de gastar cota de IA
            repetida = assunto_repetido({t for i in g for t in i["tokens"]}, publicadas + novas)
            if repetida and not any(i.get("so_link") for i in g):
                print(f"\n   [{editoria}] {g[0]['titulo'][:80]}\n     - mesmo assunto de: {repetida[:70]}")
                continue
            f["tentativas"] += 1
            andou = True
            print(f"\n   [{editoria}] {g[0]['titulo'][:80]}  [{', '.join(sorted({i['fonte'] for i in g}))}]")
            if args.simular:
                f["feitas"] += 1
                continue
            try:
                item = escrever(chave, editoria, g, publicadas + novas, pool)
            except CotaEsgotada as e:
                print(f"\n   ! cota grátis do dia esgotada ({e}). Salvando o que já foi escrito.")
                cota_acabou = True
                break
            if item:
                novas.append(item)
                f["feitas"] += 1
                print(f"     + publicada: {item['titulo']}")
        if not andou:
            break
    print("\n   resumo: " + ", ".join(f"{e} {f['feitas']}" for e, f in filas.items()))

    if args.simular:
        print("\n(simulação: nada foi gravado)")
        return
    if not novas:
        print("\nNenhuma matéria nova hoje.")
        return
    todas = (novas + publicadas)[:MAX_NOTICIAS_GUARDADAS]
    ARQ_NOTICIAS.parent.mkdir(parents=True, exist_ok=True)
    ARQ_NOTICIAS.write_text(json.dumps(todas, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(novas)} matérias novas publicadas. Total no ar: {len(todas)}.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
