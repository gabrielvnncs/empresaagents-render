"""E7.9 — RECEITA do personagem (visual aprovado pelo CEO em docs/fase1/referencia/boneco.py), em Python puro.

Cada peça é um dado: forma (caixa arredondada, esfera, tubo, sapato, boca, faixa, anel), tamanho, posição de MUNDO na
pose de repouso do esqueleto UAL (Quaternius, CC0; altura da receita ~2,0 m com a cabeça) e o OSSO ao qual fica presa,
rígida. O Blender (blender/kit_blender.py) só materializa a lista: as 41 animações do esqueleto continuam valendo sem
mudança, porque as peças acompanham os ossos. Os testes conferem a receita sem bpy (cada cabelo/acessório gera as
peças certas; o sapato apoia no chão).

Convenções: metros, Z para cima, o boneco olha para -Y; lado 'l'/'e' = +X (esquerda do boneco)."""

from __future__ import annotations

import math
from typing import Any

ALTURA_RECEITA = 2.0
"""Altura do boneco da receita (topo da cabeça). O personagem é escalado para a `altura` da ficha."""
HZ = 1.76
"""Centro da cabeça na pose de repouso."""
CHAO_SAPATO = 0.022 - 0.025
"""Base reta do sapato (centro do sapato + plano de corte): ~0 = apoia inteiro no chão."""

CABELOS = ("curto", "longo", "rabo", "coque", "careca", "espetado")
ACESSORIOS = ("capacete", "bone", "mascara", "oculos", "cracha", "cinto", "luvas", "mochila", "avental", "chapeu",
              "lanterna")
EXPRESSOES = ("neutro", "feliz", "rindo", "surpreso", "assustado", "bravo", "confuso", "triste", "dor", "piscando",
              "desconfiado")
BOCAS = ("sorriso", "riso", "triste", "o", "grito", "neutro", "bravo", "torta", "lado", "careta")


def _r(g: float) -> float:
    return math.radians(g)


def peca(nome: str, forma: str, osso: str, pos: tuple, mat: str, rot: tuple = (0.0, 0.0, 0.0), **p: Any) -> dict:
    return {"nome": nome, "forma": forma, "osso": osso, "pos": tuple(float(x) for x in pos),
            "rot": tuple(float(x) for x in rot), "mat": mat, **p}


# ------------------------------------------------------------------------------------------------------------ mão
# E7.10.6: a mão é UMA malha só (palma, quatro dedos juntos e o polegar), com duas formas da MESMA malha: relaxada e com o
# indicador esticado e os outros dedos fechados (o gesto de apertar e o de apontar). Medidas da mão esquerda, com o braço
# em T: +X para a ponta dos dedos, -Y para a frente (o polegar), +Z o dorso.
_DEDOS = (  # (raio, caminho relaxado, caminho com o indicador esticado): base, meio e ponta
    (0.0205, ((0.028, -0.036, 0.004), (0.070, -0.038, 0.000), (0.098, -0.034, -0.016)),
     ((0.028, -0.034, 0.004), (0.085, -0.034, 0.004), (0.142, -0.033, 0.002))),
    (0.0215, ((0.032, -0.011, 0.006), (0.078, -0.011, 0.002), (0.108, -0.010, -0.017)),
     ((0.032, -0.010, 0.004), (0.072, -0.010, -0.018), (0.036, -0.010, -0.044))),
    (0.0205, ((0.030, 0.015, 0.005), (0.074, 0.016, 0.000), (0.101, 0.015, -0.018)),
     ((0.030, 0.014, 0.003), (0.068, 0.014, -0.018), (0.034, 0.013, -0.043))),
    (0.0180, ((0.024, 0.038, 0.002), (0.060, 0.041, -0.003), (0.083, 0.039, -0.018)),
     ((0.024, 0.036, 0.000), (0.057, 0.036, -0.019), (0.028, 0.034, -0.040))),
    (0.0225, ((-0.020, -0.034, 0.000), (0.012, -0.070, -0.006), (0.044, -0.084, -0.010)),
     ((-0.020, -0.034, -0.004), (0.018, -0.054, -0.026), (0.050, -0.030, -0.046))),
)
_PALMA = (0.062, 0.058, 0.040)
_VOLTA, _ANEIS = 12, 9


def _capsula(raio: float, cam: tuple, lado: float) -> list[tuple[float, float, float]]:
    """Vértices de um dedo: anéis ao longo da curva que passa pelos 3 pontos, com as pontas redondas."""
    a, m, b = cam
    c = tuple(2 * m[k] - (a[k] + b[k]) / 2 for k in range(3))  # a curva passa pelo ponto do meio
    pts = []
    for i in range(_ANEIS):
        u = i / (_ANEIS - 1)
        p = [(1 - u) ** 2 * a[k] + 2 * u * (1 - u) * c[k] + u * u * b[k] for k in range(3)]
        d = [2 * (1 - u) * (c[k] - a[k]) + 2 * u * (b[k] - c[k]) for k in range(3)]
        n = math.sqrt(sum(x * x for x in d)) or 1.0
        pts.append((p, [x / n for x in d]))
    tampas = [(pts[0], -0.98, 0.2), (pts[0], -0.7, 0.71)] + [(q, 0.0, 1.0) for q in pts] + [(pts[-1], 0.5, 0.87), (pts[-1], 0.87, 0.5), (pts[-1], 0.99, 0.12)]
    out = []
    for (p, d), av, r in tampas:
        e1 = [0.0, 1.0, 0.0]  # os dedos dobram no plano XZ: o eixo Y serve de referência em qualquer ponto
        k = sum(x * y for x, y in zip(d, e1))
        e1 = [x - k * y for x, y in zip(e1, d)]
        n = math.sqrt(sum(x * x for x in e1)) or 1.0
        e1 = [x / n for x in e1]
        e2 = [d[1] * e1[2] - d[2] * e1[1], d[2] * e1[0] - d[0] * e1[2], d[0] * e1[1] - d[1] * e1[0]]
        for j in range(_VOLTA):
            g = 2 * math.pi * j / _VOLTA
            q = [p[x] + d[x] * raio * av + (e1[x] * math.cos(g) + e2[x] * math.sin(g)) * raio * r for x in range(3)]
            out.append((lado * q[0], q[1], q[2]))
    return out


def malha_mao(lado: float, dedo: bool = False) -> tuple[list[tuple[float, float, float]], list[tuple[int, ...]]]:
    """(vértices, faces) da mão; com ``dedo`` o indicador está esticado. A mesma topologia nas duas formas."""
    vs: list[tuple[float, float, float]] = []
    fs: list[tuple[int, ...]] = []

    def grade(aneis: int, i0: int) -> None:
        for i in range(aneis - 1):
            for j in range(_VOLTA):
                a, b = i0 + i * _VOLTA + j, i0 + i * _VOLTA + (j + 1) % _VOLTA
                f = (a, b, b + _VOLTA, a + _VOLTA)
                fs.append(f if lado > 0 else f[::-1])
        t0, t1 = tuple(i0 + j for j in range(_VOLTA)), tuple(i0 + (aneis - 1) * _VOLTA + j for j in range(_VOLTA))
        fs.extend((t0[::-1], t1) if lado > 0 else (t0, t1[::-1]))

    n = 11
    for i in range(n):  # palma: uma almofada (elipsoide quase quadrado)
        g = math.pi * (0.02 + 0.96 * i / (n - 1))
        x, r = -math.cos(g), math.sin(g) ** 0.6
        for j in range(_VOLTA):
            h = 2 * math.pi * j / _VOLTA
            cy, cz = math.cos(h), math.sin(h)
            vs.append((lado * x * _PALMA[0], math.copysign(abs(cy) ** 0.85, cy) * r * _PALMA[1], math.copysign(abs(cz) ** 0.85, cz) * r * _PALMA[2]))
    grade(n, 0)
    for raio, solta, aponta in _DEDOS:
        i0 = len(vs)
        vs += _capsula(raio, aponta if dedo else solta, lado)
        grade(_ANEIS + 5, i0)
    return vs, fs


def dedo_esticado(anims: list, lado: str, t: float) -> float:
    """0 = mão relaxada; 1 = indicador esticado: a esquerda no 'mexer' (é ela que aperta), a direita no 'apontar'."""
    quer, k = ("mexer" if lado == "l" else "apontar"), 0.0
    for a, b, nome in anims or []:
        if nome == quer:
            fim = b if b is not None else 1e9
            k = max(k, min(1.0, max(0.0, (t - a + 0.1) / 0.2)) * min(1.0, max(0.0, (fim - t + 0.1) / 0.2)))
    return k


# ---------------------------------------------------------------------------------------------------------- bocas
def _arco(cx: float, cz: float, rx: float, rz: float, a0: float, a1: float, n: int = 16) -> list[tuple[float, float]]:
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cz + rz * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def formas_boca() -> dict[str, list[tuple[float, float]]]:
    """Bocas 2D (plano XZ, centro da boca na origem), extrudadas para dentro da cabeça; a expressão mostra uma só."""
    sorriso = _arco(0, 0.0, 0.065, 0.06, 180, 360)                        # D: reta em cima, curva embaixo
    riso = _arco(0, 0.012, 0.08, 0.085, 180, 360)                         # D maior (rindo)
    triste = [(x, -z - 0.03) for x, z in _arco(0, 0.0, 0.045, 0.03, 180, 360)][::-1]
    o = _arco(0, -0.02, 0.035, 0.05, 0, 360, 24)[:-1]
    grito = _arco(0, -0.025, 0.05, 0.065, 0, 360, 24)[:-1]               # assustado: 'O' grande
    neutro = _arco(-0.035, 0, 0.012, 0.012, 90, 270, 6) + _arco(0.035, 0, 0.012, 0.012, 270, 450, 6)
    sup = _arco(0, -0.05, 0.055, 0.05, 30, 150, 10)
    inf = _arco(0, -0.05, 0.045, 0.032, 150, 30, 10)
    bravo = [(x, z + 0.02) for x, z in sup + inf]
    # confuso: linha ondulada torta
    torta = [(-0.05 + 0.1 * i / 12, 0.012 * math.sin(i / 12 * 2 * math.pi) + 0.02 * (i / 12 - 0.5) + 0.009)
             for i in range(13)]
    torta += [(x, z - 0.02) for x, z in reversed(torta)]
    # desconfiado: traço curto puxado para um lado
    lado = _arco(0.0, -0.005, 0.01, 0.01, 90, 270, 5) + _arco(0.055, 0.012, 0.01, 0.01, 270, 450, 5)
    # dor: careta larga (retângulo arredondado achatado)
    careta = _arco(-0.05, 0, 0.022, 0.022, 90, 270, 6) + _arco(0.05, 0, 0.022, 0.022, 270, 450, 6)
    return {"sorriso": sorriso, "riso": riso, "triste": triste, "o": o, "grito": grito, "neutro": neutro,
            "bravo": bravo, "torta": torta, "lado": lado, "careta": careta}


CILIO = _arco(0, 0.0, 0.05, 0.022, 195, 345, 10) + _arco(0, 0.007, 0.045, 0.015, 345, 195, 10)
"""O arco escuro do olho fechado (meia-lua fina, côncava para cima — como um 'u' achatado)."""
OLHO_FECHADO = 0.2
"""Escala vertical do olho abaixo disto = olho fechado (mostra a pálpebra)."""

# ------------------------------------------------------------------------------------------------------ expressões
# olho (sx, sz) por lado; pupila (escala, dx, dz) por lado; sobrancelha (graus em Y por lado — + = ponta de dentro
# sobe —, dz); boca; língua; dentes
def _e(olho=(1.0, 1.0), olho_d=None, pup=(1.0, 0.0, 0.0), pup_d=None, sob=(0.0, 0.0), sob_d=None, boca="neutro",
       lingua=False, dentes=False) -> dict:
    return {"olho": {"e": olho, "d": olho_d or olho}, "pupila": {"e": pup, "d": pup_d or pup},
            "sob": {"e": sob, "d": sob_d or sob}, "boca": boca, "lingua": lingua, "dentes": dentes}


ROSTO = {
    # as 5 da referência (fase 1)
    "neutro": _e(),
    "feliz": _e(olho=(1.0, 0.85), sob=(0.0, 0.012), boca="sorriso", lingua=True),
    "surpreso": _e(olho=(1.2, 1.25), pup=(0.8, 0.0, 0.0), sob=(0.0, 0.03), boca="o"),
    "bravo": _e(olho=(1.0, 0.75), sob=(-22.0, -0.02), boca="bravo"),
    "triste": _e(sob=(20.0, 0.0), boca="triste"),
    # as 6 novas, no mesmo sistema
    "rindo": _e(olho=(1.05, 0.32), pup=(0.0, 0.0, 0.0), sob=(0.0, 0.02), boca="riso", lingua=True),
    "assustado": _e(olho=(1.25, 1.3), pup=(0.55, 0.0, 0.0), sob=(24.0, 0.035), boca="grito"),
    "confuso": _e(pup=(0.9, 0.012, 0.012), sob=(0.0, 0.035), sob_d=(-12.0, -0.01), boca="torta"),
    "dor": _e(olho=(1.05, 0.12), pup=(0.0, 0.0, 0.0), sob=(-24.0, -0.015), boca="careta", dentes=True),
    "piscando": _e(olho=(1.0, 0.85), olho_d=(1.05, 0.1), pup_d=(0.0, 0.0, 0.0), sob=(0.0, 0.015),
                   sob_d=(-8.0, -0.01), boca="sorriso", lingua=True),
    "desconfiado": _e(olho=(1.0, 0.5), pup=(0.9, -0.012, -0.006), sob=(-10.0, -0.012), boca="lado"),
}
FALA = ("o", "neutro")
"""`falar`: alterna a boca aberta e a neutra no ritmo da janela (a boca da expressão volta depois)."""


def rosto(expr: str, piscar: bool = False, fala: str | None = None) -> dict:
    """Estado do rosto num instante: expressão + piscada automática + boca da fala."""
    r = ROSTO.get(expr) or ROSTO["neutro"]
    olho = dict(r["olho"])
    pup = dict(r["pupila"])
    if piscar:
        for k in ("e", "d"):
            olho[k] = (olho[k][0], min(olho[k][1], 0.1))
            pup[k] = (0.0, 0.0, 0.0)
    boca = fala if fala is not None and r["boca"] not in ("riso", "grito", "careta") else r["boca"]
    return {"olho": olho, "pupila": pup, "sob": dict(r["sob"]), "boca": boca,
            # fechado = olho espremido OU sem pupila (o 'rindo' e o 'dor' sem pupila viravam ovais brancos vazios)
            "fechado": {k: olho[k][1] < OLHO_FECHADO or pup[k][0] <= 0 for k in ("e", "d")},
            "lingua": r["lingua"] and boca in ("sorriso", "riso"), "dentes": r["dentes"] and boca == "careta"}


# ---------------------------------------------------------------------------------------------------------- receita
def _claro(h: str) -> bool:
    c = [int(h[i:i + 2], 16) for i in (1, 3, 5)]
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 140


def materiais(vis: dict) -> dict[str, dict]:
    """Materiais do personagem: {chave: {cor, rough, emit, listras?}}."""
    acess = {a["tipo"]: a["cor"] for a in vis.get("acessorios") or []}
    camisa = vis["camisa"]
    m = {
        "pele": {"cor": vis["pele"], "rough": 0.6},
        "camisa": {"cor": camisa, "rough": 0.7},
        "calca": {"cor": vis["calca"], "rough": 0.75},
        "sapato": {"cor": vis["sapato"], "rough": 0.5},
        "cabelo": {"cor": vis["cabelo"], "rough": 0.8},
        "olho": {"cor": "#FFFFFF", "rough": 0.3, "emit": 0.35},
        "pupila": {"cor": "#2A1A10", "rough": 0.2},
        "brilho": {"cor": "#FFFFFF", "rough": 0.1, "emit": 1.0},
        "boca": {"cor": "#5E1B1E", "rough": 0.4},
        "lingua": {"cor": "#E0707A", "rough": 0.5},
        "dente": {"cor": "#F7F4EC", "rough": 0.3},
        "cinto": {"cor": acess.get("cinto", "#3B2A1E"), "rough": 0.5},
        "metal": {"cor": "#E3B341", "rough": 0.3},
    }
    if vis.get("listras"):
        m["camisa"] = {"cor": camisa, "rough": 0.7,
                       "listras": vis.get("cor_listras") or ("#222222" if _claro(camisa) else "#EDEDE6")}
    if vis.get("saia"):
        m["saia"] = {"cor": vis["saia"], "rough": 0.7}
    for t, cor in acess.items():
        m[t] = {"cor": cor, "rough": 0.35 if t in ("capacete", "oculos", "lanterna") else 0.6}
    if "lanterna" in acess:
        m["luz"] = {"cor": "#FFF3B0", "rough": 0.2, "emit": 4.0}
    if "oculos" in acess:
        # E7.10.3: a lente quase some (o olho aparece atrás dela); o vidro se lê pelo BRILHO no canto da lente
        m["lente"] = {"cor": "#E6F4FF", "rough": 0.05, "alfa": 0.07}
    if "cracha" in acess:
        m["cartao"] = {"cor": "#FFFFFF", "rough": 0.5}
    return m


def receita(vis: dict) -> list[dict]:
    """Ficha (já em visual: kit.nucleo.visual_boneco) → lista de peças."""
    acess = {a["tipo"] for a in vis.get("acessorios") or []}
    est = vis.get("estilo_cabelo") or "curto"
    if est not in CABELOS:
        est = "curto"
    W = float(vis.get("largura") or 1.0)
    if vis.get("corpo") == "boneca" and not vis.get("largura_ficha"):
        W *= 0.9
    barriga = float(vis.get("barriga") or 0.0)
    curta = vis.get("manga") == "curta"
    saia = bool(vis.get("saia"))
    L: list[dict] = []
    P = L.append
    hz = HZ
    # ---- cabeça (grande, arredondada) e rosto
    P(peca("cabeca", "caixa", "Head", (0, 0, hz), "pele", tam=(0.46, 0.40, 0.46), r=0.12))
    P(peca("nariz", "esfera", "Head", (0, -0.205, hz - 0.02), "pele", raio=0.034, esc=(1, 0.9, 0.9)))
    for s in (1, -1):
        P(peca(f"orelha{s:+d}", "esfera", "Head", (s * 0.235, 0.01, hz - 0.01), "pele", raio=0.045, esc=(0.6, 1, 1.1)))
    # E7.10.4: os olhos ASSENTAM na superfície (do rosto ou da máscara): de lado eles saltavam para fora da máscara
    y = -0.208 if "mascara" in acess else -0.20
    for s, lado in ((1, "e"), (-1, "d")):
        P(peca(f"olho_{lado}", "esfera", "Head", (s * 0.088, y, hz + 0.045), "olho", raio=0.058,
               esc=(1, 0.17, 1.15), rosto="olho", lado=lado))
        P(peca(f"pupila_{lado}", "esfera", "Head", (s * 0.085, y - 0.0085, hz + 0.04), "pupila", raio=0.03,
               esc=(1, 0.16, 1.15), rosto="pupila", lado=lado))
        P(peca(f"brilho_{lado}", "esfera", "Head", (s * 0.075, y - 0.0125, hz + 0.055), "brilho", raio=0.009,
               esc=(1, 0.3, 1), rosto="pupila", lado=lado))
        # E7.10.3: olho FECHADO (piscada, dor, piscando) = pálpebra cor de pele com um arco escuro (não um risco branco)
        P(peca(f"palpebra_{lado}", "esfera", "Head", (s * 0.088, y, hz + 0.045), "pele", raio=0.061,
               esc=(1, 0.19, 1.15), rosto="palpebra", lado=lado))
        P(peca(f"cilio_{lado}", "boca", "Head", (s * 0.088, y - 0.0125, hz + 0.038), "pupila", pontos=CILIO,
               rosto="palpebra", lado=lado))
        P(peca(f"sobrancelha_{lado}", "caixa", "Head", (s * 0.088, -0.205, hz + 0.115), "cabelo",
               tam=(0.09, 0.04, 0.024), r=0.01, rosto="sob", lado=lado))
    for nome, pts in formas_boca().items():
        P(peca(f"boca_{nome}", "boca", "Head", (0, -0.207, hz - 0.085), "boca", pontos=pts, rosto="boca", boca=nome))
    P(peca("lingua", "esfera", "Head", (0, -0.2085, hz - 0.125), "lingua", raio=0.03, esc=(1.3, 0.3, 0.55),
           rosto="lingua"))
    P(peca("dentes", "caixa", "Head", (0, -0.212, hz - 0.085), "dente", tam=(0.1, 0.01, 0.022), r=0.004,
           rosto="dentes"))
    # ---- cabelo / cobertura
    cobertura = next((a for a in ("capacete", "bone", "chapeu") if a in acess), None)
    sem_chapeu = cobertura is None
    mascara = "mascara" in acess
    if est != "careca" and sem_chapeu:
        P(peca("cabelo", "esfera", "Head", (0, 0.015, hz + 0.17), "cabelo", raio=0.26, esc=(1.0, 0.92, 0.55)))
    lados = 0.20 if est == "careca" else 0.28
    P(peca("cabelo_tras", "caixa", "Head", (0, 0.155, hz + 0.07 - (0.04 if est == "careca" else 0)), "cabelo",
           tam=(0.47, 0.12, lados), r=0.05))
    if not mascara:
        for s in (1, -1):
            P(peca(f"costeleta{s:+d}", "caixa", "Head", (s * 0.228, 0.07, hz + 0.06), "cabelo", tam=(0.035, 0.12, 0.14),
                   r=0.015))
    if est == "longo":
        P(peca("cabelo_longo", "caixa", "Head", (0, 0.14, hz - 0.06), "cabelo", tam=(0.50, 0.17, 0.52), r=0.08))
        for s in (1, -1):
            P(peca(f"mecha{s:+d}", "caixa", "Head", (s * 0.235, 0.02, hz - 0.02), "cabelo", tam=(0.06, 0.16, 0.40),
                   r=0.03))
        if sem_chapeu:
            P(peca("franja", "esfera", "Head", (0.03, -0.17, hz + 0.18), "cabelo", raio=0.2, esc=(1.05, 0.35, 0.35),
                   rot=(0, _r(-12), 0)))
    elif est == "rabo":
        P(peca("rabo_elastico", "esfera", "Head", (0, 0.235, hz + 0.08), "cabelo", raio=0.05, esc=(1, 0.8, 1)))
        P(peca("rabo", "esfera", "Head", (0, 0.28, hz - 0.08), "cabelo", raio=0.1, esc=(0.75, 0.7, 1.7),
               rot=(_r(-14), 0, 0)))
        if sem_chapeu:
            P(peca("franja", "esfera", "Head", (-0.03, -0.17, hz + 0.18), "cabelo", raio=0.2,
                   esc=(1.05, 0.35, 0.33), rot=(0, _r(10), 0)))
    elif est == "coque":
        P(peca("coque", "esfera", "Head", (0, 0.13, hz + 0.3), "cabelo", raio=0.11, esc=(1, 1, 0.85)))
        P(peca("coque_base", "tubo", "Head", (0, 0.11, hz + 0.235), "cabelo", r1=0.07, r2=0.07, comp=0.05))
    elif est == "espetado" and sem_chapeu:
        for i, (x, y, inc) in enumerate(((-0.14, 0.02, -24), (-0.07, -0.06, -10), (0.0, 0.03, 0), (0.07, -0.06, 10),
                                         (0.14, 0.02, 24), (-0.06, 0.12, -12), (0.06, 0.12, 12))):
            P(peca(f"espeto{i}", "tubo", "Head", (x, y, hz + 0.29), "cabelo", r1=0.07, r2=0.0, comp=0.17,
                   rot=(_r(-12 if y < 0 else 12), _r(inc), 0), bevel=0.006))
    if vis.get("bigode"):
        P(peca("bigode", "esfera", "Head", (0, -0.215, hz - 0.055), "cabelo", raio=0.05, esc=(1.6, 0.5, 0.45)))
    if cobertura == "capacete":
        P(peca("capacete", "esfera", "Head", (0, 0.005, hz + 0.205), "capacete", raio=0.255, esc=(1, 0.97, 0.72)))
        P(peca("capacete_aba", "tubo", "Head", (0, -0.025, hz + 0.19), "capacete", r1=0.29, r2=0.29, comp=0.028,
               seg=32, bevel=0.01))
    elif cobertura == "bone":
        P(peca("bone", "esfera", "Head", (0, 0.01, hz + 0.20), "bone", raio=0.26, esc=(1, 1, 0.55)))
        P(peca("bone_aba", "caixa", "Head", (0, -0.27, hz + 0.18), "bone", tam=(0.30, 0.18, 0.025), r=0.01,
               rot=(_r(-8), 0, 0)))
    elif cobertura == "chapeu":
        P(peca("chapeu_aba", "tubo", "Head", (0, 0.0, hz + 0.19), "chapeu", r1=0.36, r2=0.36, comp=0.03, seg=32,
               bevel=0.012))
        P(peca("chapeu_copa", "tubo", "Head", (0, 0.01, hz + 0.3), "chapeu", r1=0.22, r2=0.19, comp=0.2, seg=28))
        P(peca("chapeu_fita", "tubo", "Head", (0, 0.01, hz + 0.225), "cinto", r1=0.222, r2=0.218, comp=0.05, seg=28,
               bevel=0.005))
    if mascara:
        P(peca("mascara", "faixa", "Head", (0, 0.014, hz + 0.045), "mascara", tam=(0.50, 0.444, 0.10), r=0.125))
        P(peca("mascara_no", "esfera", "Head", (0, 0.245, hz + 0.045), "mascara", raio=0.04, esc=(1.2, 0.8, 1)))
        P(peca("mascara_ponta1", "caixa", "Head", (0.035, 0.255, hz - 0.03), "mascara", tam=(0.05, 0.025, 0.16),
               r=0.01, rot=(0, _r(-18), 0)))
        P(peca("mascara_ponta2", "caixa", "Head", (-0.03, 0.26, hz - 0.025), "mascara", tam=(0.05, 0.025, 0.14),
               r=0.01, rot=(0, _r(22), 0)))
    if "oculos" in acess:
        for s, lado in ((1, "e"), (-1, "d")):
            P(peca(f"oculos_aro_{lado}", "anel", "Head", (s * 0.088, -0.232, hz + 0.045), "oculos", R=0.072,
                   rr=0.011, rot=(_r(90), 0, 0)))
            P(peca(f"oculos_lente_{lado}", "tubo", "Head", (s * 0.088, -0.23, hz + 0.045), "lente", r1=0.066,
                   r2=0.066, comp=0.006, rot=(_r(90), 0, 0), bevel=0))
            P(peca(f"oculos_reflexo_{lado}", "esfera", "Head", (s * 0.088 - 0.032, -0.236, hz + 0.078), "brilho",
                   raio=0.012, esc=(1.3, 0.3, 0.6), rot=(0, _r(-35), 0)))
            P(peca(f"oculos_haste_{lado}", "caixa", "Head", (s * 0.2, -0.11, hz + 0.06), "oculos",
                   tam=(0.016, 0.24, 0.016), r=0.006))
        P(peca("oculos_ponte", "caixa", "Head", (0, -0.235, hz + 0.06), "oculos", tam=(0.04, 0.016, 0.016), r=0.006))
    # ---- pescoço + tronco + quadril
    P(peca("pescoco", "tubo", "neck_01", (0, 0.005, 1.52), "pele", r1=0.075, r2=0.075, comp=0.08))
    P(peca("tronco", "caixa", "spine_02", (0, 0.0 - barriga / 2, 1.27), "camisa", tam=(0.44 * W, 0.27 + barriga, 0.48),
           r=0.08))
    P(peca("quadril", "caixa", "pelvis", (0, 0.0, 0.98), "calca", tam=(0.42 * W, 0.25, 0.18), r=0.06))
    if saia:
        P(peca("saia", "tubo", "pelvis", (0, 0.0, 0.86), "saia", r1=0.29 * W, r2=0.215 * W, comp=0.30, seg=24))
    P(peca("cinto", "caixa", "pelvis", (0, 0.0, 1.05), "cinto", tam=(0.425 * W, 0.255 + barriga * 0.3, 0.035), r=0.012))
    if "cinto" in acess:
        P(peca("fivela", "caixa", "pelvis", (0, -0.13 - barriga * 0.15, 1.05), "metal", tam=(0.07, 0.02, 0.05),
               r=0.008))
    if "cracha" in acess:
        P(peca("cracha", "caixa", "spine_02", (0.1 * W, -0.145 - barriga, 1.3), "cartao", tam=(0.08, 0.012, 0.11),
               r=0.008))
        P(peca("cracha_faixa", "caixa", "spine_02", (0.1 * W, -0.15 - barriga, 1.335), "cracha",
               tam=(0.08, 0.014, 0.03), r=0.004))
        P(peca("cracha_presilha", "caixa", "spine_02", (0.1 * W, -0.142 - barriga, 1.375), "metal",
               tam=(0.02, 0.012, 0.03), r=0.004))
    if "avental" in acess:
        P(peca("avental", "caixa", "spine_02", (0, -0.145 - barriga, 1.2), "avental",
               tam=(0.36 * W, 0.025, 0.34), r=0.02))
        P(peca("avental_saia", "caixa", "pelvis", (0, -0.14, 0.86), "avental", tam=(0.4 * W, 0.025, 0.36), r=0.02))
        P(peca("avental_bolso", "caixa", "pelvis", (0, -0.157, 0.9), "avental", tam=(0.18, 0.012, 0.1), r=0.012))
        P(peca("avental_alca", "caixa", "spine_02", (0, -0.12 - barriga, 1.43), "avental",
               tam=(0.24 * W, 0.02, 0.03), r=0.008))
    if "mochila" in acess:
        P(peca("mochila", "caixa", "spine_02", (0, 0.24 + barriga / 2, 1.25), "mochila", tam=(0.36 * W, 0.18, 0.42),
               r=0.06))
        P(peca("mochila_bolso", "caixa", "spine_02", (0, 0.335 + barriga / 2, 1.18), "mochila",
               tam=(0.24 * W, 0.05, 0.16), r=0.03))
        for s in (1, -1):
            P(peca(f"mochila_alca{s:+d}", "caixa", "spine_02", (s * 0.12 * W, -0.01, 1.47), "mochila",
                   tam=(0.05, 0.3 + barriga, 0.035), r=0.01))
    # ---- braços (repouso em T, ao longo de X)
    roupa_braco = "pele" if curta else "camisa"
    for s, lado in ((1, "l"), (-1, "r")):
        rx = (0, _r(90), 0)
        P(peca(f"ombro_{lado}", "esfera", f"upperarm_{lado}", (s * 0.215 * W, 0.04, 1.43), "camisa", raio=0.088))
        P(peca(f"manga_{lado}", "tubo", f"upperarm_{lado}", (s * (0.20 * W + 0.08), 0.06, 1.44), "camisa", r1=0.085,
               r2=0.078, comp=0.17, rot=rx))
        P(peca(f"braco_{lado}", "tubo", f"upperarm_{lado}", (s * 0.40, 0.065, 1.44), roupa_braco,
               r1=0.062 if curta else 0.07, r2=0.06 if curta else 0.067, comp=0.22, rot=rx))
        P(peca(f"antebraco_{lado}", "tubo", f"lowerarm_{lado}", (s * 0.60, 0.067, 1.44), roupa_braco,
               r1=0.06 if curta else 0.067, r2=0.056 if curta else 0.064, comp=0.27, rot=rx))
        P(peca(f"cotovelo_{lado}", "esfera", f"lowerarm_{lado}", (s * 0.466, 0.067, 1.44), roupa_braco,
               raio=0.061 if curta else 0.068))
        mao = "luvas" if "luvas" in acess else "pele"
        P(peca(f"mao_{lado}", "mao", f"hand_{lado}", (s * 0.775, 0.065, 1.44), mao, lado=s))
        if "luvas" in acess:
            P(peca(f"luva_punho_{lado}", "tubo", f"hand_{lado}", (s * 0.715, 0.066, 1.44), "luvas", r1=0.072,
                   r2=0.068, comp=0.06, rot=rx))
        # pernas (ao longo de -Z)
        x = s * 0.095 * W
        perna = "pele" if saia else "calca"
        grossa = perna == "calca"
        P(peca(f"coxa_{lado}", "tubo", f"thigh_{lado}", (x, 0, 0.73), perna, r1=0.105 if grossa else 0.08,
               r2=0.095 if grossa else 0.07, comp=0.42))
        P(peca(f"joelho_{lado}", "esfera", f"calf_{lado}", (x, 0.001, 0.532), perna, raio=0.094 if grossa else 0.07))
        P(peca(f"canela_{lado}", "tubo", f"calf_{lado}", (x, 0.02, 0.31), perna, r1=0.094 if grossa else 0.07,
               r2=0.088 if grossa else 0.06, comp=0.44))
        P(peca(f"sapato_{lado}", "sapato", f"foot_{lado}", (x, -0.05, 0.022), "sapato"))
    if "lanterna" in acess:
        P(peca("lanterna", "tubo", "hand_r", (-0.80, -0.06, 1.44), "lanterna", r1=0.032, r2=0.04, comp=0.2,
               rot=(_r(90), 0, 0)))
        P(peca("lanterna_luz", "tubo", "hand_r", (-0.80, -0.162, 1.44), "luz", r1=0.034, r2=0.034, comp=0.008,
               rot=(_r(90), 0, 0), bevel=0))
    return L


def base_sapato(p: dict) -> float:
    """Menor z do sapato (base reta) na pose de repouso."""
    return p["pos"][2] + (CHAO_SAPATO - 0.022)


def resumo(vis: dict) -> dict[str, int]:
    """Quantas peças por grupo (para testes e diagnóstico)."""
    out: dict[str, int] = {}
    for p in receita(vis):
        k = p["nome"].split("_")[0].rstrip("+-0123456789")
        out[k] = out.get(k, 0) + 1
    return out
