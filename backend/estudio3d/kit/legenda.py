"""E7.10.5 — a LEGENDA em grupos de 2 a 3 palavras: o ÚNICO lugar que decide o que aparece, quando e em que tamanho.

Usam daqui: o vídeo final (juntar_com_legenda), a prévia e as folhas (kit_blender.Telas.legenda) e
o comando de teste (scripts/teste_kit_github.py). Python puro, sem ler a fonte: a largura das letras da Inter Black
está na tabela LARGURAS.

Regras dos grupos:
- 2 a 3 palavras, até ~16 letras; a palavra falada AGORA em amarelo, as outras em branco;
- nunca atravessa ponto final, dois-pontos, "?" ou "!"; prefere quebrar na vírgula;
- palavra curta ("o", "a", "de", "pra") nunca fica sozinha (só se a frase inteira for ela);
- cada grupo fica pelo menos MIN_GRUPO_S na tela: quando a fala não dá, a troca sai um pouco antes ou depois da voz;
- 1 linha: se não couber, a letra diminui até ESCALA_MIN; só então o grupo quebra.

LEGENDA_MODO=palavra (no .env) volta à legenda de uma palavra por vez, branca."""

from __future__ import annotations

import os
import re
from typing import Any

from . import grafico as G

MODOS = ("grupo", "palavra")
COR_FALADA = G.CORES["amarelo"]
COR_NORMAL = "#FFFFFF"
MAX_PALAVRAS = 3
LETRAS_ALVO = 16
MIN_GRUPO_S = 0.7
ESCALA_MIN = 0.8
SEGURA_S = 0.6
"""Numa pausa da voz, o grupo ainda fica este tempo depois da última palavra."""
DESVIO_MAX_S = 0.45
"""Quanto a troca de grupo pode sair da voz para respeitar o tempo mínimo (fala rápida demais: vale a voz)."""
CURTAS = frozenset("""o a os as um uma uns umas de da do das dos e é em no na nos nas ao aos à às pra pro por que se já
tem eu ar ali aí só não mas com sem ou tu ele ela seu sua te me lhe foi vai são""".split())
"""Palavras que não ficam sozinhas na tela."""
LIGACOES = frozenset("""o a os as um uma uns umas de da do das dos e em no na nos nas ao aos à às pra pro por que se com sem
ou mas seu sua""".split())
"""Palavras que puxam a seguinte: o grupo evita terminar nelas."""

LARGURAS = {
    "A": 0.795, "B": 0.668, "C": 0.748, "D": 0.723, "E": 0.613, "F": 0.584, "G": 0.754, "H": 0.75, "I": 0.291,
    "J": 0.596, "K": 0.759, "L": 0.565, "M": 0.956, "N": 0.77, "O": 0.775, "P": 0.656, "Q": 0.787, "R": 0.668,
    "S": 0.666, "T": 0.687, "U": 0.722, "V": 0.795, "W": 1.082, "X": 0.786, "Y": 0.775, "Z": 0.694, "0": 0.711,
    "1": 0.452, "2": 0.646, "3": 0.669, "4": 0.702, "5": 0.666, "6": 0.675, "7": 0.595, "8": 0.679, "9": 0.675,
    " ": 0.199, "?": 0.601, "!": 0.381, "-": 0.475, "%": 1.044, "$": 0.666, "°": 0.463, ",": 0.373, ".": 0.373,
    ":": 0.373, "/": 0.412, "+": 0.693, "'": 0.372, "&": 0.695, "º": 0.509, "ª": 0.513, "²": 0.475}
"""Avanço de cada letra da Inter Black, em fração do corpo (medido na fonte do kit)."""
_ACENTOS = str.maketrans("ÁÀÂÃÄÉÊÈËÍÌÎÓÒÔÕÖÚÙÛÜÇÑ", "AAAAAEEEEIIIOOOOOUUUUCN")
ESPACO = 0.30
"""Espaço entre as palavras (fração do corpo): um pouco maior que o da fonte, porque o contorno come os dois lados."""


def modo(pedido: str | None = None) -> str:
    """O modo da legenda: o pedido, ou LEGENDA_MODO do ambiente, ou 'grupo'."""
    m = str(pedido or os.environ.get("LEGENDA_MODO") or "grupo").strip().lower()
    return m if m in MODOS else "grupo"


def mostrar(palavra: str) -> str:
    """O texto da palavra na tela: maiúsculas, com acento e com '?' e '!' (vírgula, ponto e aspas saem)."""
    s = str(palavra or "").strip().upper().replace("…", "")
    s = re.sub(r"^[^\w$%?!+\-]+", "", s)
    s = re.sub(r"[^\w%?!°ºª²$]+$", "", s) if not re.search(r"[?!]", s) else re.sub(r"[\"'”’»)\].,;:]+$", "", s)
    return s if re.search(r"[\w%$?!]", s) else ""


def curta(palavra: str) -> bool:
    s = re.sub(r"[^\w]", "", str(palavra or "").lower())
    return s in CURTAS or len(s) <= 1


def _fim_de_frase(palavra: str) -> bool:
    return bool(re.search(r"[.?!…:][\"'”’»)\]]*$", str(palavra or "").strip()))


def _pausa(palavra: str) -> bool:
    return bool(re.search(r"[,;:—–][\"'”’»)\]]*$", str(palavra or "").strip()))


def largura(texto: str) -> float:
    """Largura do texto em fração do corpo da letra."""
    return sum(LARGURAS.get(c, 0.72) for c in str(texto).upper().translate(_ACENTOS))


def _largura_linha(textos: list[str]) -> float:
    return sum(largura(t) for t in textos) + ESPACO * max(0, len(textos) - 1)


def _cabe() -> float:
    """Largura da faixa em corpos da letra cheia (já sem o contorno)."""
    return (2 * G.LEGENDA_MEIA_LARGURA / G.PX - 2 * G.ESP["legenda"]) / G.TAM["legenda"]


def escala(textos: list[str]) -> float:
    """1.0 ou menos: a letra encolhe para a linha caber na faixa."""
    w = _largura_linha(textos)
    return min(1.0, _cabe() / w) if w > 0 else 1.0


def _custo(itens: list[dict[str, Any]], i: int, j: int, ini_frase: int, fim_frase: int, dur: float) -> float:
    g = itens[i:j + 1]
    textos = [x["texto"] for x in g]
    n = len(g)
    c = 0.0
    if n > 1 and escala(textos) < ESCALA_MIN - 1e-9:
        return float("inf")
    letras = sum(len(t) for t in textos)
    c += 0.8 * max(0, letras - LETRAS_ALVO)
    if n == 1:
        c += 40.0 if curta(textos[0]) and not (i == ini_frase and j == fim_frase) else 3.0
    if n > MAX_PALAVRAS:
        c += 12.0
    if dur < MIN_GRUPO_S:
        c += 4.0 + 20.0 * (MIN_GRUPO_S - dur)
    if j < fim_frase:
        s = re.sub(r"[^\w]", "", textos[-1].lower())
        c += 3.0 if s in LIGACOES else 0.0
        c -= 1.5 if _pausa(g[-1]["bruto"]) else 0.0
    c += 3.0 * sum(1 for x in g[:-1] if _pausa(x["bruto"]))
    return c


def _dividir(itens: list[dict[str, Any]], duracao: float) -> list[tuple[int, int]]:
    """Melhor divisão em grupos (programação dinâmica dentro de cada frase)."""
    out: list[tuple[int, int]] = []
    a = 0
    n = len(itens)
    while a < n:
        b = a
        while b < n - 1 and not _fim_de_frase(itens[b]["bruto"]):
            b += 1
        melhor: dict[int, tuple[float, int]] = {a: (0.0, a)}
        for j in range(a, b + 1):
            for i in range(max(a, j - MAX_PALAVRAS), j + 1):  # 4 palavras só quando a fala é rápida demais
                if i not in melhor:
                    continue
                fim = itens[j + 1]["ini"] if j + 1 < n else duracao
                c = melhor[i][0] + 1.0 + _custo(itens, i, j, a, b, fim - itens[i]["ini"])
                if j + 1 not in melhor or c < melhor[j + 1][0]:
                    melhor[j + 1] = (c, i)
        corte = b + 1
        frase = []
        while corte > a:
            i = melhor[corte][1]
            frase.append((i, corte - 1))
            corte = i
        out += frase[::-1]
        a = b + 1
    return out


def _espacar(inis: list[float], fim: float) -> list[float]:
    """Começo de cada grupo com pelo menos MIN_GRUPO_S até o próximo, o mais perto possível da voz: metade do que
    falta sai antes, metade depois."""
    m = MIN_GRUPO_S
    n = len(inis)
    frente = list(inis)
    for i in range(1, n):
        frente[i] = max(frente[i], frente[i - 1] + m)
    tras = list(inis)
    if n and tras[-1] > fim - m:
        tras[-1] = fim - m
    for i in range(n - 2, -1, -1):
        tras[i] = min(tras[i], tras[i + 1] - m)
    if n and tras[0] < 0:  # não há como adiantar o primeiro: só atrasa
        piso = 0.0
        for i in range(n):
            tras[i] = max(tras[i], piso)
            piso = tras[i] + m
    if n and frente[-1] + m > fim:  # o fim do vídeo não espera
        frente = [min(f, max(t, 0.0)) if t < x else f for f, t, x in zip(frente, tras, inis)]
    out = [(a + b) / 2 for a, b in zip(frente, tras)]
    out = [min(max(s, x - DESVIO_MAX_S), x + DESVIO_MAX_S) for s, x in zip(out, inis)]
    for i in range(1, n):
        out[i] = max(out[i], out[i - 1] + 0.05)
    return out


def grupos(palavras: list[Any], duracao: float | None = None, modo_: str | None = None) -> list[dict[str, Any]]:
    """Os grupos da legenda: [{ini, fim, escala, palavras: [{texto, ini, fim, cor}]}].

    ``palavras``: [{texto, ini, fim}] (ou objetos com esses atributos). Os tempos da palavra dentro do grupo dizem
    quando ELA é a falada (sem buraco: vai até a próxima começar)."""
    itens = []
    for p in palavras or []:
        bruto, ini, fim = ((p.get("texto"), p.get("ini"), p.get("fim")) if isinstance(p, dict) else
                           (p.texto, p.ini, p.fim))
        txt = mostrar(bruto)
        if not txt:
            if itens and _fim_de_frase(str(bruto or "")):  # um "." solto ainda fecha a frase
                itens[-1]["bruto"] += "."
            continue
        itens.append({"bruto": str(bruto).strip(), "texto": txt, "ini": float(ini), "fim": float(fim)})
    if not itens:
        return []
    total = max(float(duracao or 0.0), itens[-1]["fim"])
    if modo(modo_) == "palavra":
        return [{"ini": x["ini"], "fim": x["fim"], "escala": escala([x["texto"]]),
                 "palavras": [{"texto": x["texto"], "ini": x["ini"], "fim": x["fim"], "cor": COR_NORMAL}]} for x in itens]
    if duracao is None:
        total = max(total, itens[-1]["ini"] + MIN_GRUPO_S, itens[-1]["fim"] + 0.3)
    cortes = _dividir(itens, total)
    inis = _espacar([itens[i]["ini"] for i, _j in cortes], total)
    out = []
    for k, (i, j) in enumerate(cortes):
        ini = inis[k]
        prox = inis[k + 1] if k + 1 < len(inis) else total
        fim = min(prox, max(itens[j]["fim"] + SEGURA_S, ini + MIN_GRUPO_S))
        if prox - fim < 0.25:  # não pisca entre dois grupos quase colados
            fim = prox
        ps = []
        for n in range(i, j + 1):
            a = ini if n == i else min(max(itens[n]["ini"], ini), fim)
            b = fim if n == j else min(max(itens[n + 1]["ini"], ini), fim)
            ps.append({"texto": itens[n]["texto"], "ini": round(a, 3), "fim": round(b, 3), "cor": COR_FALADA})
        out.append({"ini": round(ini, 3), "fim": round(fim, 3), "escala": round(escala([p["texto"] for p in ps]), 4),
                    "palavras": ps})
    return out


def linha(g: dict[str, Any]) -> tuple[float, list[float]]:
    """(corpo da letra em px da tela de 1080, [x da borda esquerda de cada palavra, em px, 0 = meio da tela])."""
    tam = G.TAM["legenda"] * float(g["escala"])
    textos = [p["texto"] for p in g["palavras"]]
    x = -_largura_linha(textos) * tam / 2
    xs = []
    for t in textos:
        xs.append(x)
        x += (largura(t) + ESPACO) * tam
    return tam, xs


def em(gs: list[dict[str, Any]], t: float) -> tuple[dict[str, Any] | None, int]:
    """(grupo na tela no instante t, índice da palavra falada) — (None, -1) sem legenda."""
    for g in gs:
        if g["ini"] - 1e-6 <= t < g["fim"] - 1e-6:
            k = next((i for i, p in enumerate(g["palavras"]) if p["ini"] - 1e-6 <= t < p["fim"] - 1e-6), len(g["palavras"]) - 1)
            return g, k
    return None, -1


def cor(g: dict[str, Any], i: int, falada: int) -> str:
    """A cor da palavra i do grupo quando a falada é ``falada``."""
    return g["palavras"][i]["cor"] if i == falada else COR_NORMAL


def medidas(palavras: list[Any], duracao: float | None = None, modo_: str | None = None) -> dict[str, Any]:
    """Números da legenda para o comando de teste e o PR: grupos, tempo mínimo e mediano de cada um, menos de 0,7 s."""
    gs = grupos(palavras, duracao, modo_)
    ds = sorted(g["fim"] - g["ini"] for g in gs)
    if not ds:
        return {"grupos": 0, "min_s": 0.0, "mediana_s": 0.0, "abaixo_do_minimo": 0}
    return {"grupos": len(ds), "min_s": round(ds[0], 2), "mediana_s": round(ds[len(ds) // 2], 2),
            "abaixo_do_minimo": sum(1 for d in ds if d < MIN_GRUPO_S - 0.005)}
