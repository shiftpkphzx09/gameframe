"""Imagens das cartas citadas nas matérias de card games.

Cada jogo usa uma base pública e gratuita de cartas. A carta só é aceita se o nome encontrado
for igual ao citado (ignorando acentos, maiúsculas e pontuação): melhor não mostrar nada do que
mostrar a carta errada.

- Magic: The Gathering -> Scryfall (permite exibir as imagens direto dos servidores deles)
- Pokémon TCG          -> TCGdex (tem cartas em português)
- Yu-Gi-Oh!            -> YGOPRODeck (pede que as imagens sejam baixadas e hospedadas no site,
                          sem carregar direto deles: ficam em site/img/cartas/)
- Disney Lorcana       -> Lorcast
- One Piece Card Game  -> OPTCG API
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA_YGO = RAIZ / "site" / "img" / "cartas"
UA = {"User-Agent": "GameFrameBot/1.0 (https://gameframe.com.br)", "Accept": "application/json"}
JOGOS = ["magic", "pokemon", "yugioh", "lorcana", "onepiece", "outro"]
MAX_CARTAS = 8


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _json(url: str):
    time.sleep(0.15)  # as bases pedem intervalo entre consultas
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def _magic(nome: str) -> dict | None:
    try:
        c = _json("https://api.scryfall.com/cards/named?" + urllib.parse.urlencode({"exact": nome}))
    except Exception:
        try:  # tolera pequenas diferenças de grafia, mas o nome ainda precisa bater
            c = _json("https://api.scryfall.com/cards/named?" + urllib.parse.urlencode({"fuzzy": nome}))
        except Exception:
            return None
    faces = [c.get("name", "")] + [f.get("name", "") for f in c.get("card_faces", [])]
    if _norm(nome) not in {_norm(f) for f in faces}:
        return None
    img = c.get("image_uris") or (c.get("card_faces") or [{}])[0].get("image_uris") or {}
    if not img.get("normal"):
        return None
    artista = c.get("artist", "")
    return {
        "nome": c["name"], "jogo": "magic", "imagem": img["normal"], "arte": img.get("art_crop", ""),
        "link": c.get("scryfall_uri", "").split("?")[0],
        "credito": "Scryfall" + (f" · arte de {artista}" if artista else ""),
    }


def _pokemon(nome: str) -> dict | None:
    for lang in ("pt", "en"):
        try:
            res = _json(f"https://api.tcgdex.net/v2/{lang}/cards?" + urllib.parse.urlencode(
                {"name": f"eq:{nome}", "pagination:itemsPerPage": 20}))
        except Exception:
            continue
        # ignora o Pokémon TCG Pocket (jogo de celular), salvo se for a única opção
        res = [c for c in res if c.get("image") and _norm(c.get("name", "")) == _norm(nome)]
        fisicas = [c for c in res if "/tcgp/" not in c["image"]]
        escolha = (fisicas or res or [None])[0]
        if escolha:
            return {"nome": escolha["name"], "jogo": "pokemon", "imagem": escolha["image"] + "/high.webp",
                    "link": escolha["image"] + "/high.webp", "credito": "TCGdex"}
    return None


def _yugioh(nome: str) -> dict | None:
    try:
        c = _json("https://db.ygoprodeck.com/api/v7/cardinfo.php?" + urllib.parse.urlencode({"name": nome}))["data"][0]
    except Exception:
        return None
    if _norm(c.get("name", "")) != _norm(nome):
        return None
    cid = c["id"]
    arquivo = PASTA_YGO / f"ygo-{cid}.jpg"
    if not arquivo.exists():  # YGOPRODeck pede para baixar e hospedar, sem carregar direto deles
        try:
            url = c["card_images"][0]["image_url"]
            req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
            with urllib.request.urlopen(req, timeout=30) as r:
                dados = r.read()
            if not dados.startswith(b"\xff\xd8"):
                return None
            PASTA_YGO.mkdir(parents=True, exist_ok=True)
            arquivo.write_bytes(dados)
        except Exception:
            return None
    return {"nome": c["name"], "jogo": "yugioh", "imagem": f"img/cartas/ygo-{cid}.jpg",
            "link": f"https://ygoprodeck.com/card/?search={cid}", "credito": "YGOPRODeck"}


def _lorcana(nome: str) -> dict | None:
    try:
        # a busca entende só o nome do personagem; a versão ("- Concerned Sister") é conferida abaixo
        res = _json("https://api.lorcast.com/v0/cards/search?" + urllib.parse.urlencode({"q": nome.split(" - ")[0]}))["results"]
    except Exception:
        return None
    alvo = _norm(nome)
    # "Elsa - Concerned Sister" (nome + versão) ou só "Elsa"
    c = next((c for c in res if _norm(f"{c.get('name', '')} {c.get('version') or ''}") == alvo), None) \
        or next((c for c in res if _norm(c.get("name", "")) == alvo), None)
    img = ((c or {}).get("image_uris") or {}).get("digital", {})
    if not c or not (img.get("large") or img.get("normal")):
        return None
    titulo = c["name"] + (f" - {c['version']}" if c.get("version") else "")
    return {"nome": titulo, "jogo": "lorcana", "imagem": img.get("large") or img["normal"],
            "link": "https://lorcast.com/cards/" + c.get("id", ""), "credito": "Lorcast"}


def _onepiece(nome: str) -> dict | None:
    try:
        res = _json("https://optcgapi.com/api/sets/filtered/?" + urllib.parse.urlencode({"card_name": nome}))
    except Exception:
        return None
    c = next((c for c in res if _norm(c.get("card_name", "")) == _norm(nome) and c.get("card_image")), None)
    if not c:
        return None
    return {"nome": c["card_name"], "jogo": "onepiece", "imagem": c["card_image"],
            "link": c["card_image"], "credito": "OPTCG API"}


BUSCA = {"magic": _magic, "pokemon": _pokemon, "yugioh": _yugioh, "lorcana": _lorcana, "onepiece": _onepiece}


def buscar_cartas(citadas: list[dict]) -> list[dict]:
    """Recebe [{'nome':..., 'jogo':...}] da IA e devolve só as cartas encontradas, sem repetir."""
    achadas, vistos = [], set()
    for c in citadas or []:
        nome, jogo = (c.get("nome") or "").strip(), c.get("jogo")
        if not nome or jogo not in BUSCA or (jogo, _norm(nome)) in vistos:
            continue
        vistos.add((jogo, _norm(nome)))
        try:
            carta = BUSCA[jogo](nome)
        except Exception:
            carta = None
        if carta:
            carta["citada"] = nome  # como aparece no texto da matéria, para destacar
            achadas.append(carta)
        if len(achadas) >= MAX_CARTAS:
            break
    return achadas


def capa_da_carta(cartas: list[dict]) -> dict | None:
    """Imagem de manchete a partir das cartas citadas: a ilustração recortada de Magic, se houver;
    senão a própria carta (o site mostra a carta inteira, sem cortar, sobre a capa ilustrada)."""
    c = next((c for c in cartas if c.get("arte")), None)
    if c:
        return {"url": c["arte"], "credito": c["credito"], "link": c["link"]}
    c = next((c for c in cartas if c.get("imagem")), None)
    return {"url": c["imagem"], "credito": c["credito"], "link": c["link"], "carta": True} if c else None
