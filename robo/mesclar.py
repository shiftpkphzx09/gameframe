"""Junta o noticias.json do robô com a versão atual do repositório.

Uso: python robo/mesclar.py robo.json remoto.json saida.json

O robô carrega as matérias no começo da rodada, que pode levar quase uma hora.
Se nesse meio-tempo o admin editou, ocultou ou criou matérias pelo painel, a
versão do repositório (remoto) é a que vale; do robô entram só as matérias que
o repositório ainda não tem.
"""
import json
import sys

MAX_NOTICIAS_GUARDADAS = 400  # o mesmo limite de coletor.py


def mesclar(robo: list[dict], remoto: list[dict]) -> list[dict]:
    ids = {m["id"] for m in remoto}
    novas = [m for m in robo if m["id"] not in ids]
    return (novas + remoto)[:MAX_NOTICIAS_GUARDADAS]


if __name__ == "__main__":
    ler = lambda c: json.load(open(c, encoding="utf-8"))
    final = mesclar(ler(sys.argv[1]), ler(sys.argv[2]))
    with open(sys.argv[3], "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=1)
    print(f"mesclado: {len(final)} matérias")
