"""E7.9 — construtores de cenário do kit (receitas de docs/fase1/referencia/cenario.py e interiores.py).

Cada função devolve um BLUEPRINT (dicionário de partes de primitivas, o mesmo formato de v.objeto): o Blender monta
com o código de blueprint que já existe e o ensaio mede a caixa como a de qualquer objeto. Python puro (sem bpy), roda
no escritório e no runner.

Coordenadas do blueprint: em metros, em relação à origem do objeto (o chão em z = 0); a frente é -Y.
"""

from __future__ import annotations

import math
import random
from typing import Any


def _brilho(rugosidade: float) -> float:
    """A referência fala em rugosidade (0 liso → 1 fosco); o blueprint, em brilho (rugosidade = 1 - 0,85·brilho)."""
    return max(0.0, min(1.0, (1.0 - rugosidade) / 0.85))


class _Bp:
    def __init__(self, bid: str) -> None:
        self.bp: dict[str, Any] = {"id": bid, "partes": [], "materiais": {}, "ancoras": {}}

    def mat(self, cor: str, rug: float = 0.6, emissivo: float = 0.0, vidro: bool = False) -> str:
        nome = f"m{cor[1:].lower()}_{int(rug * 100)}_{int(emissivo * 10)}{'v' if vidro else ''}"
        if nome not in self.bp["materiais"]:
            m: dict[str, Any] = {"cor": cor, "brilho": round(_brilho(rug), 3)}
            if emissivo:
                m["emissivo"] = float(emissivo)
            if vidro:
                m["vidro"] = True
            self.bp["materiais"][nome] = m
        return nome

    def caixa(self, pid: str, tam, pos, mat: str, r: float = 0.0, rot=None) -> None:  # noqa: ANN001
        p: dict[str, Any] = {"id": pid, "forma": "caixa", "tam": [float(x) for x in tam], "pos": [float(x) for x in pos],
                             "material": mat}
        if r > 0:
            p["arredondar"] = round(min(1.0, 2 * r / max(1e-4, min(tam))), 4)
        if rot is not None:
            p["rot"] = [float(x) for x in rot]
        self.bp["partes"].append(p)

    def cilindro(self, pid: str, raio: float, alt: float, pos, mat: str, rot=None, lados: int = 16) -> None:  # noqa: ANN001
        p: dict[str, Any] = {"id": pid, "forma": "cilindro", "tam": [2 * raio, 2 * raio, alt],
                             "pos": [float(x) for x in pos], "material": mat, "lados": lados}
        if rot is not None:
            p["rot"] = [float(x) for x in rot]
        self.bp["partes"].append(p)

    def esfera(self, pid: str, tam, pos, mat: str) -> None:  # noqa: ANN001
        self.bp["partes"].append({"id": pid, "forma": "esfera", "tam": [float(x) for x in tam],
                                  "pos": [float(x) for x in pos], "material": mat, "lados": 16})

    def tubo(self, pid: str, pontos, raio: float, mat: str) -> None:  # noqa: ANN001
        self.bp["partes"].append({"id": pid, "forma": "tubo", "pontos": [[float(c) for c in q] for q in pontos],
                                  "raio": float(raio), "material": mat})

    def perfil(self, pid: str, pontos, prof: float, pos, mat: str) -> None:  # noqa: ANN001
        self.bp["partes"].append({"id": pid, "forma": "perfil", "pontos": [[float(c) for c in q] for q in pontos],
                                  "tam": [1.0, float(prof), 1.0], "pos": [float(x) for x in pos], "material": mat})


# ---------------------------------------------------------------------- exterior
def rua(largura: float = 6.0, comprimento: float = 80.0, cor: str = "#5B5F66", faixa: str | None = "#F4F4F4",
        calcada: str | None = "#C9C2B4") -> dict[str, Any]:
    """Rua ao longo de X centrada na origem: asfalto, faixa tracejada no meio, meio-fio e calçada dos dois lados."""
    b = _Bp("rua")
    L, W = float(comprimento), float(largura)
    b.caixa("asfalto", (L, W, 0.02), (0, 0, 0.0), b.mat(cor, 0.9))
    if calcada:
        for s, n in ((1, "tras"), (-1, "frente")):
            b.caixa(f"calcada_{n}", (L, 1.6, 0.12), (0, s * (W / 2 + 0.8), 0.06), b.mat(calcada, 0.9), r=0.02)
            b.caixa(f"meiofio_{n}", (L, 0.12, 0.16), (0, s * (W / 2 + 0.06), 0.08), b.mat("#E6E1D6", 0.8), r=0.02)
    if faixa:
        n = min(60, int(L / 3))
        for i in range(n):
            b.caixa(f"faixa{i}", (1.4, 0.14, 0.022), (-L / 2 + i * 3 + 1.5, 0, 0.012), b.mat(faixa, 0.6), r=0.005)
    b.bp["ancoras"] = {"meio": [0, 0, 0.02], "calcada_frente": [0, -(W / 2 + 0.8), 0.12],
                       "calcada_tras": [0, W / 2 + 0.8, 0.12]}
    return b.bp


def casa(largura: float = 4.0, profundidade: float = 4.0, altura: float = 3.2, andares: int = 1, cor: str = "#F2C14E",
         telhado: str = "#D9483B", janela: str = "#6FB7E8", porta: str = "#2E7D4F") -> dict[str, Any]:
    """Casa de desenho: corpo arredondado, telhado de duas águas, janelas com moldura e cruz e porta na frente (-Y)."""
    b = _Bp("casa")
    lg, pf, H = float(largura), float(profundidade), float(altura) * int(andares)
    b.caixa("corpo", (lg, pf, H), (0, 0, H / 2), b.mat(cor, 0.85), r=0.04)
    h, a, p = lg * 0.38, lg / 2 + 0.25, pf / 2 + 0.25
    b.perfil("telhado", [(-a, 0), (a, 0), (0, h)], 2 * p, (0, 0, H), b.mat(telhado, 0.7))
    vid, mold = b.mat(janela, 0.15), b.mat("#FFFFFF", 0.6)
    for k in range(int(andares)):
        zc = float(altura) * k + float(altura) * 0.58
        for i, jx in enumerate((-lg * 0.27, lg * 0.27) if k or lg < 3.5 else (-lg * 0.3,)):
            b.caixa(f"moldura{k}_{i}", (0.95, 0.08, 1.05), (jx, -pf / 2 - 0.02, zc), mold, r=0.02)
            b.caixa(f"vidro{k}_{i}", (0.75, 0.09, 0.85), (jx, -pf / 2 - 0.03, zc), vid, r=0.01)
            b.caixa(f"cruz{k}_{i}", (0.06, 0.1, 0.85), (jx, -pf / 2 - 0.04, zc), mold, r=0.005)
    if lg >= 3.5:
        b.caixa("porta", (0.95, 0.1, 2.0), (lg * 0.25, -pf / 2 - 0.02, 1.0), b.mat(porta, 0.6), r=0.03)
        b.bp["ancoras"]["porta"] = [lg * 0.25, -pf / 2 - 0.1, 1.0]
    b.bp["ancoras"]["telhado"] = [0, 0, H + h]
    return b.bp


def muro(comprimento: float, altura: float = 2.2, espessura: float = 0.22, cor: str = "#D8CBB0",
         topo: str = "#EDE6D6") -> dict[str, Any]:
    """Muro ao longo de X centrado na origem, com capa no topo e pilares a cada ~3 m. Pontos: 'topo' (meio da capa),
    'frente' (face -Y, meia altura), 'tras' (face +Y)."""
    b = _Bp("muro")
    L, A, E = float(comprimento), float(altura), float(espessura)
    b.caixa("parede", (L, E, A), (0, 0, A / 2), b.mat(cor, 0.9), r=0.02)
    b.caixa("capa", (L + 0.06, E + 0.08, 0.08), (0, 0, A + 0.04), b.mat(topo, 0.8), r=0.02)
    n = max(1, int(L / 3))
    for i in range(n + 1):
        b.caixa(f"pilar{i}", (0.32, E + 0.08, A + 0.06), (-L / 2 + i * L / n, 0, (A + 0.06) / 2), b.mat(topo, 0.85), r=0.03)
    b.bp["ancoras"] = {"topo": [0, 0, A + 0.08], "frente": [0, -E / 2 - 0.04, A / 2], "tras": [0, E / 2 + 0.04, A / 2]}
    return b.bp


# ---------------------------------------------------------------------- interior
LADOS_COMODO = ("fundo", "esquerda", "direita")


JANELA_Z = 1.55
"""Altura do meio da janela do cômodo (m)."""
ESP_PAREDE = 0.12
PORTA_LARG, PORTA_ALT = 0.9, 2.1
ABRE_FOLHA, ABRE_PORTA = 80.0, 95.0
"""Quanto (graus) as folhas da janela abrem para FORA e a porta abre para DENTRO."""


def _janela(b: _Bp, jx: float, y: float, w: float, h: float, zc: float) -> None:
    """E7.10.5: janela de verdade no vão da parede do fundo: moldura, parapeito e duas folhas (vidro transparente com
    caixilho) presas em pivôs nos lados — fechadas; quem abre é `aberturas['janela']`."""
    mb = b.mat("#FFFFFF", 0.5)
    e, prof = 0.07, ESP_PAREDE + 0.05
    ym = y + ESP_PAREDE / 2
    b.caixa("janela_moldura", (w + 2 * e, prof, e), (jx, ym, zc + h / 2 + e / 2), mb, r=0.015)
    b.caixa("janela_lado_e", (e, prof, h), (jx - w / 2 - e / 2, ym, zc), mb, r=0.015)
    b.caixa("janela_lado_d", (e, prof, h), (jx + w / 2 + e / 2, ym, zc), mb, r=0.015)
    b.caixa("janela_parapeito", (w + 0.3, ESP_PAREDE + 0.16, 0.06), (jx, ym - 0.03, zc - h / 2 - 0.03), mb, r=0.015)
    vidro = b.mat("#CFEBFA", 0.1, vidro=True)
    c, lf, yf = 0.05, w / 2, y + ESP_PAREDE * 0.75
    piv = b.bp.setdefault("pivos", {})
    for n, s in (("e", -1), ("d", 1)):
        pai = f"janela_{n}"
        piv[pai] = {"pos": [jx + s * w / 2, y + ESP_PAREDE, zc]}
        xc = jx + s * lf / 2
        pecas = [(f"folha_{n}_cima", (lf, 0.035, c), (xc, yf, zc + h / 2 - c / 2), mb),
                 (f"folha_{n}_baixo", (lf, 0.035, c), (xc, yf, zc - h / 2 + c / 2), mb),
                 (f"folha_{n}_fora", (c, 0.035, h), (jx + s * (w / 2 - c / 2), yf, zc), mb),
                 (f"folha_{n}_meio", (c, 0.035, h), (jx + s * c / 2, yf, zc), mb),
                 (f"janela_vidro_{n}", (lf - 2 * c, 0.014, h - 2 * c), (xc, yf, zc), vidro)]
        for pid, tam, pos, m in pecas:
            b.caixa(pid, tam, pos, m)
            b.bp["partes"][-1]["pai"] = pai
    b.bp.setdefault("vaos", {})["janela"] = w
    b.bp.setdefault("aberturas", {})["janela"] = [["janela_e", ABRE_FOLHA], ["janela_d", -ABRE_FOLHA]]
    b.bp["ancoras"].update({"janela": [jx, ym, zc], "janela_dentro": [jx, y - 0.6, zc], "janela_fora": [jx, y + 1.0, zc]})


def _porta(b: _Bp, x: float, s: int, yp: float) -> None:
    """Porta de madeira no vão da parede lateral, com pivô 'porta' no lado do fundo (aberta, não esconde o vão)."""
    madeira, folha, almofada = b.mat("#8A5A33", 0.6), b.mat("#C98A4B", 0.55), b.mat("#DDA466", 0.55)
    W, H, e, prof = PORTA_LARG, PORTA_ALT, 0.07, ESP_PAREDE + 0.05
    xm = x + s * ESP_PAREDE / 2
    b.caixa("porta_batente_f", (prof, e, H), (xm, yp - W / 2 - e / 2, H / 2), madeira, r=0.01)
    b.caixa("porta_batente_t", (prof, e, H), (xm, yp + W / 2 + e / 2, H / 2), madeira, r=0.01)
    b.caixa("porta_batente_c", (prof, W + 2 * e, e), (xm, yp, H + e / 2), madeira, r=0.01)
    b.bp.setdefault("pivos", {})["porta"] = {"pos": [x, yp + W / 2, 0]}
    xf = x + s * 0.025
    for pid, tam, pos, m in (("porta_folha", (0.045, W - 0.01, H - 0.01), (xf, yp, H / 2), folha),
                             ("porta_almofada1", (0.06, 0.6, 0.75), (xf, yp, 1.5), almofada),
                             ("porta_almofada2", (0.06, 0.6, 0.7), (xf, yp, 0.6), almofada)):
        b.caixa(pid, tam, pos, m, r=0.008)
        b.bp["partes"][-1]["pai"] = "porta"
    b.esfera("porta_macaneta", (0.13, 0.06, 0.06), (xf, yp - W / 2 + 0.09, 1.0), b.mat("#E8C04A", 0.2))
    b.bp["partes"][-1]["pai"] = "porta"
    b.bp.setdefault("aberturas", {})["porta"] = [["porta", -s * ABRE_PORTA]]
    b.bp["ancoras"].update({"porta": [xm, yp, 1.1], "porta_dentro": [x - s * 0.7, yp, 1.1], "porta_fora": [x + s * 0.9, yp, 1.1]})


def comodo(largura: float = 5.0, profundidade: float = 4.5, altura: float = 2.8, parede: str = "#F3E3C3",
           piso1: str = "#E9E4DA", piso2: str = "#C9C2B4", janela_x: float | None = None, teto: bool = True,
           paredes: tuple[str, ...] = LADOS_COMODO, janela: bool = True, janela_larg: float = 1.3,
           janela_alt: float = 1.2, porta: str | None = None, porta_y: float | None = None) -> dict[str, Any]:
    """Cômodo centrado na origem, aberto para a câmera (-Y): piso xadrez, paredes pedidas (fundo em +Y, esquerda em -X,
    direita em +X) com rodapé, janela na parede do fundo, porta numa parede lateral e teto (opcional).

    E7.10.5: a janela e a porta são VÃOS de verdade (a parede é feita em volta deles): o que está do lado de fora
    aparece. Aqui saem fechadas; `aberturas` diz que pivôs giram (e quanto) para abrir."""
    b = _Bp("comodo")
    lg, pf, A = float(largura), float(profundidade), float(altura)
    n = max(2, min(12, int(round(lg / 0.5))))
    while n > 2 and n * math.ceil(pf * n / lg) > 140:  # (o limite do blueprint é de 200 partes)
        n -= 1
    t = lg / n
    nj = max(1, int(math.ceil(pf / t - 1e-9)))
    m1, m2 = b.mat(piso1, 0.8), b.mat(piso2, 0.8)  # E7.10: piso fosco (o reflexo da luz do teto estourava no branco)
    for i in range(n):
        for j in range(nj):
            b.caixa(f"piso{i}_{j}", (t, min(t, pf - j * t), 0.02),
                    (-lg / 2 + t * (i + 0.5), -pf / 2 + j * t + min(t, pf - j * t) / 2, -0.009), m1 if (i + j) % 2 else m2)
    mp, rod = b.mat(parede, 0.9), b.mat("#FFFFFF", 0.6)
    E = ESP_PAREDE
    if "fundo" in paredes:
        y0, x0, x1 = pf / 2, -lg / 2 - E, lg / 2 + E

        def pano(pid: str, xa: float, xb: float, za: float, zb: float) -> None:
            if xb - xa > 0.005 and zb - za > 0.005:
                b.caixa(pid, (xb - xa, E, zb - za), ((xa + xb) / 2, y0 + E / 2, (za + zb) / 2), mp)

        if janela:
            w = min(float(janela_larg), lg - 0.5)
            h = min(float(janela_alt), A - 0.7)
            zc = min(max(JANELA_Z, h / 2 + 0.3), A - 0.3 - h / 2)
            jx = lg / 2 - 1.1 if janela_x is None else float(janela_x)
            jx = max(-lg / 2 + w / 2 + 0.15, min(lg / 2 - w / 2 - 0.15, jx))
            pano("parede_fundo", x0, jx - w / 2, 0, A)
            pano("parede_fundo_d", jx + w / 2, x1, 0, A)
            pano("parede_fundo_baixo", jx - w / 2, jx + w / 2, 0, zc - h / 2)
            pano("parede_fundo_cima", jx - w / 2, jx + w / 2, zc + h / 2, A)
            _janela(b, jx, y0, w, h, zc)
        else:
            pano("parede_fundo", x0, x1, 0, A)
        b.caixa("rodape_fundo", (lg, 0.03, 0.1), (0, pf / 2 - 0.015, 0.05), rod, r=0.005)
    for lado, s in (("esquerda", -1), ("direita", 1)):
        if lado not in paredes:
            continue
        x, xr = s * (lg / 2 + E / 2), s * (lg / 2 - 0.015)
        panos = [("", -pf / 2, pf / 2, 0.0, A)]
        if porta == lado:
            W = PORTA_LARG
            yp = 0.0 if porta_y is None else float(porta_y)
            yp = max(-pf / 2 + W / 2 + 0.15, min(pf / 2 - W / 2 - 0.15, yp))
            panos = [("", -pf / 2, yp - W / 2, 0.0, A), ("_tras", yp + W / 2, pf / 2, 0.0, A),
                     ("_cima", yp - W / 2, yp + W / 2, PORTA_ALT, A)]
            _porta(b, s * lg / 2, s, yp)
        for suf, ya, yb, za, zb in panos:
            b.caixa(f"parede_{lado}{suf}", (E, yb - ya, zb - za), (x, (ya + yb) / 2, (za + zb) / 2), mp)
            if za == 0.0:
                b.caixa(f"rodape_{lado}{suf}", (0.03, yb - ya, 0.1), (xr, (ya + yb) / 2, 0.05), rod, r=0.005)
    if teto:
        b.caixa("teto", (lg + 0.24, pf, 0.08), (0, 0, A + 0.04), b.mat("#FBF7EE", 0.9))
        b.bp["sem_sombra"] = ["teto"]
    b.bp["ancoras"].update({"centro": [0, 0, 0], "fundo": [0, pf / 2 - 0.6, 0], "teto": [0, 0, A]})
    return b.bp


def parede_frente(largura: float, altura: float, parede: str = "#F3E3C3") -> dict[str, Any]:
    """E7.10.4: a parede que o KIT põe no lado aberto (-Y) do cômodo quando a câmera do plano está dentro dele (senão o
    fundo do quadro é o gramado e o céu): parede da cor das outras, rodapé e dois quadros simples. A face de dentro
    é +Y; a origem é o meio da parede, no chão."""
    b = _Bp("parede_frente")
    lg, A = float(largura), float(altura)
    b.caixa("parede", (lg + 0.24, 0.12, A), (0, 0, A / 2), b.mat(parede, 0.9), r=0.01)
    b.caixa("rodape", (lg, 0.03, 0.1), (0, 0.075, 0.05), b.mat("#FFFFFF", 0.6), r=0.005)
    for k, (x, w, h, cor) in enumerate(((-lg * 0.2, 0.62, 0.8, "#6FB7E8"), (lg * 0.16, 0.8, 0.56, "#F2A65A"))):
        b.caixa(f"moldura{k}", (w, 0.04, h), (x, 0.075, A * 0.57), b.mat("#8A5A33", 0.6), r=0.01)
        b.caixa(f"quadro{k}", (w - 0.12, 0.045, h - 0.12), (x, 0.08, A * 0.57), b.mat(cor, 0.8), r=0.005)
    b.bp["sem_sombra"] = ["parede", "rodape"]
    return b.bp


def prolongamento(largura: float, profundidade: float, altura: float, parede: str, piso1: str, piso2: str, fundo: float,
                  teto: bool = True) -> dict[str, Any]:
    """E7.10.4: o cômodo continua para a frente (-Y) até passar da câmera que ficou do lado de fora: piso no mesmo
    xadrez, paredes laterais com rodapé e teto. No lugar da ponta das paredes cortadas, do gramado e do céu. Origem: o
    meio do cômodo, no chão (como `comodo`); ``fundo`` = quantos metros continua."""
    b = _Bp("prolongamento")
    lg, pf, A, F = float(largura), float(profundidade), float(altura), float(fundo)
    n = max(2, min(12, int(round(lg / 0.5))))
    t = lg / n
    nj = max(1, int(math.ceil(F / t)))
    m1, m2 = b.mat(piso1, 0.8), b.mat(piso2, 0.8)
    b.caixa("piso", (lg, nj * t, 0.02), (0, -pf / 2 - nj * t / 2, -0.0095), m1)
    for i in range(n):  # uma cor inteira por baixo, só a outra em ladrilhos: metade das peças
        for j in range(nj):
            if (i + j) % 2:
                b.caixa(f"piso{i}_{j}", (t, t, 0.02), (-lg / 2 + t * (i + 0.5), -pf / 2 - (j + 0.5) * t, -0.009), m2)
    mp, rod = b.mat(parede, 0.9), b.mat("#FFFFFF", 0.6)
    for lado, s in (("esquerda", -1), ("direita", 1)):
        b.caixa(f"parede_{lado}", (0.12, F, A), (s * (lg / 2 + 0.06), -pf / 2 - F / 2, A / 2), mp)
        b.caixa(f"rodape_{lado}", (0.03, F, 0.1), (s * (lg / 2 - 0.015), -pf / 2 - F / 2, 0.05), rod)
    b.bp["sem_sombra"] = ["parede_esquerda", "parede_direita"]
    if teto:
        b.caixa("teto", (lg + 0.24, F, 0.08), (0, -pf / 2 - F / 2, A + 0.04), b.mat("#FBF7EE", 0.9))
        b.bp["sem_sombra"].append("teto")
    return b.bp


def bancada(comprimento: float, profundidade: float = 0.6, altura: float = 0.9, cor: str = "#5FA8D3",
            tampo: str = "#F2F2F2", puxador: str = "#3A3A3A", pia: bool = True, aereo: bool = True) -> dict[str, Any]:
    """Bancada de cozinha ao longo de X centrada na origem (frente -Y): armários com portas e puxadores, tampo, pia
    com torneira e armário aéreo. Pontos: 'tampo', 'pia', 'torneira'."""
    b = _Bp("bancada")
    L, P, A = float(comprimento), float(profundidade), float(altura)
    mc = b.mat(cor, 0.6)
    b.caixa("corpo", (L, P, A - 0.04), (0, 0, (A - 0.04) / 2), mc, r=0.02)
    b.caixa("tampo", (L + 0.04, P + 0.04, 0.05), (0, 0, A - 0.02), b.mat(tampo, 0.3), r=0.01)
    n = max(1, int(L / 0.6))
    mp, mx = b.mat(cor, 0.55), b.mat(puxador, 0.3)
    for i in range(n):
        x = -L / 2 + L * (i + 0.5) / n
        b.caixa(f"porta{i}", (L / n - 0.05, 0.02, A - 0.2), (x, -P / 2 - 0.01, (A - 0.04) / 2), mp, r=0.01)
        b.caixa(f"puxador{i}", (0.14, 0.03, 0.025), (x, -P / 2 - 0.035, A - 0.18), mx, r=0.008)
    b.bp["ancoras"]["tampo"] = [0, 0, A]
    if pia:
        inox = b.mat("#B9C0C7", 0.2)
        b.caixa("pia", (0.55, 0.4, 0.03), (0, 0, A + 0.005), inox, r=0.01)
        b.cilindro("torneira", 0.015, 0.3, (0, 0.22, A + 0.15), inox, lados=10)
        b.cilindro("torneira_bico", 0.014, 0.16, (0, 0.15, A + 0.3), inox, rot=(90, 0, 0), lados=10)
        b.bp["ancoras"].update({"pia": [0, 0, A + 0.02], "torneira": [0, 0.08, A + 0.28]})
    if aereo:
        b.caixa("aereo", (L, 0.35, 0.7), (0, P / 2 - 0.17, 1.9), mc, r=0.02)
        for i in range(n):
            x = -L / 2 + L * (i + 0.5) / n
            b.caixa(f"aereo_puxador{i}", (0.025, 0.03, 0.12), (x + 0.15, P / 2 - 0.36, 1.72), mx, r=0.008)
    return b.bp


# ---------------------------------------------------------------------- cabos e efeitos
def cabo(pontos: list[tuple[float, float, float]], cor: str = "#1F1F1F", raio: float = 0.014,
         brilho: float = 0.0) -> dict[str, Any]:
    """Cabo por pontos (coordenadas do mundo; o objeto fica na origem). `brilho` 0–1 → emissivo (com halo)."""
    b = _Bp("cabo")
    b.tubo("cabo", _suavizar(pontos), raio, b.mat(cor, 0.5, emissivo=round(2.5 * float(brilho), 2)))
    b.bp["ancoras"] = {"inicio": list(pontos[0]), "fim": list(pontos[-1])}
    return b.bp


def _suavizar(pts: list[tuple[float, float, float]], passos: int = 6) -> list[tuple[float, float, float]]:
    """Catmull-Rom pelos pontos (o cabo faz curva, como a Bézier automática da referência)."""
    if len(pts) < 3:
        return [tuple(map(float, p)) for p in pts]  # type: ignore[misc]
    P = [tuple(map(float, p)) for p in pts]
    P = [P[0]] + P + [P[-1]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(passos):
            u = k / passos
            out.append(tuple(0.5 * (2 * p1[c] + (-p0[c] + p2[c]) * u + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * u * u
                                    + (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * u ** 3) for c in range(3)))
    out.append(P[-2])
    return out  # type: ignore[return-value]


def ondas_calor(n: int = 3, altura: float = 0.5, cor: str = "#FF7A2F") -> dict[str, Any]:
    """Linhas onduladas subindo (calor saindo), a partir da origem."""
    b = _Bp("ondas_calor")
    m = b.mat(cor, 0.3, 2.5)
    for i in range(int(n)):
        x0 = (i - (n - 1) / 2) * 0.16
        b.tubo(f"onda{i}", [(x0 + 0.04 * math.sin(k * 1.3), 0, k * altura / 8) for k in range(9)], 0.012, m)
    return b.bp


def faiscas(n: int = 7, raio: float = 0.35, cor: str = "#FFE14D", semente: int = 3) -> dict[str, Any]:
    """Raios em zigue-zague saindo da origem (efeito de choque)."""
    b = _Bp("faiscas")
    rnd = random.Random(semente)
    m = b.mat(cor, 0.2, 8.0)
    for i in range(int(n)):
        a = 2 * math.pi * i / n + rnd.uniform(-0.3, 0.3)
        el = rnd.uniform(-0.6, 0.6)
        d = (math.cos(a) * math.cos(el), rnd.uniform(-0.3, 0.3), math.sin(el) + math.sin(a) * 0.6)
        nd = math.sqrt(sum(c * c for c in d)) or 1.0
        d = (d[0] / nd, d[1] / nd, d[2] / nd)
        pts = []
        r0 = raio * 0.35
        for k in range(5):
            r = r0 + (raio - r0) * k / 4
            s = 0.04 if k % 2 else -0.04
            pts.append((d[0] * r - d[2] * s, d[1] * r, d[2] * r + d[0] * s))
        b.tubo(f"raio{i}", pts, 0.012, m)
    # E7.10.4: o Blender troca de forma (3 sementes) a cada 2 quadros e pinta núcleo branco + borda da cor
    b.bp["faiscas"] = {"n": int(n), "raio": float(raio), "cor": cor, "semente": int(semente)}
    return b.bp
