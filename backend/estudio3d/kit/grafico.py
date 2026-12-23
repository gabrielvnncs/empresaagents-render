"""E7.9 — gráficos de tela no estilo da fase 1 (docs/fase1/referencia/tela.py), em Python puro.

Geometria compartilhada entre o Blender (kit_blender.Telas desenha) e o ensaio (confere se um gráfico tapa o rosto
de alguém): tamanhos, posições, a área de cada gráfico e a escolha automática do canto de onde sai a seta.

Coordenadas de TELA (as mesmas das telas no Blender): altura = 2 (y de -1 embaixo a 1 em cima), largura = 2 × 9/16
(x de -9/16 a 9/16). A referência foi desenhada em pixels de uma tela de 1080 de largura (1920 de altura): 1 px = 1/960.
Frações da tela (fx, fy) como na referência: (0, 0) no canto de cima à esquerda, (1, 1) no de baixo à direita.
"""

from __future__ import annotations

import math
from typing import Any

ASPECTO = 9 / 16
PX = 1 / 960
"""1 pixel da referência (tela de 1080 × 1920) em unidades de tela."""

CORES = {"amarelo": "#FFD61F", "vermelho": "#EB3434", "verde": "#3AC75C", "branco": "#FFFFFF", "laranja": "#FF7A2F",
         "azul": "#3FA9F5"}
PRETO = "#141414"
SOMBRA = (5 * PX, -7 * PX, 110 / 255)
"""Sombra suave do texto: deslocamento (x, y) e opacidade."""

TAM = {"titulo": 96, "titulo2": 84, "numero": 120, "caixa": 38, "legenda": 96, "hud": 38, "x": 260, "certo": 200,
       "texto_x": 84, "rotulo": 60}
"""Tamanhos da referência, em px de uma tela de 1080 de largura."""
ESP = {"titulo": 10, "numero": 10, "legenda": 9, "seta": 26, "circulo": 12, "x": 30, "certo": 30}
"""Espessuras (contorno do texto, haste da seta, anel do círculo, traço do X e do ✓), em px."""

LARGURA_LETRA = 0.66
"""Largura média de uma letra da Inter Black em maiúsculas, em fração do corpo (para estimar sem a fonte)."""


def cor(c: Any, padrao: str = "amarelo") -> str:
    """Nome da paleta dos gráficos (amarelo, vermelho, verde, branco, laranja, azul) ou #RRGGBB."""
    if c is None:
        c = padrao
    s = str(c).strip().lower()
    if s in CORES:
        return CORES[s]
    if s.startswith("#") and len(s) == 7:
        return s.upper()
    raise ValueError(f"cor '{c}': use {', '.join(CORES)} ou #RRGGBB")


def de_fracao(fx: float, fy: float) -> tuple[float, float]:
    """(fx, fy) da referência (0–1, y para baixo) → coordenadas de tela."""
    return ((fx - 0.5) * 2 * ASPECTO, 1 - 2 * fy)


def para_fracao(x: float, y: float) -> tuple[float, float]:
    return (x / (2 * ASPECTO) + 0.5, (1 - y) / 2)


def largura_texto(texto: str, tam_px: float) -> float:
    """Largura estimada (unidades de tela) da linha mais longa."""
    return max(len(lin) for lin in str(texto).split("\n")) * LARGURA_LETRA * tam_px * PX


def tamanho_titulo(texto: str) -> float:
    """Corpo do título (px): 96 numa linha, 84 em duas; encolhe para caber em 92% da largura."""
    n = len(str(texto).split("\n"))
    tam = float(TAM["titulo"] if n == 1 else TAM["titulo2"])
    maxw = 2 * ASPECTO * 0.92
    w = largura_texto(texto, tam)
    return tam * min(1.0, maxw / w) if w > 0 else tam


# ---------------------------------------------------------------------- posições dos gráficos
TITULO_FY = 0.12
CAIXA_FY = 0.075
LEGENDA_FY = 0.70
"""Centro da LEGENDA (fração da altura, de cima). É a MESMA constante do vídeo final
(o render do formato MUNDO importa daqui) e da prévia/folhas do kit: 0,70 é o das imagens aprovadas pelo CEO."""
LEGENDA_MEIA_ALTURA = (TAM["legenda"] * 0.62 + ESP["legenda"] + 16) * PX
"""Meia altura (unidades de tela) da FAIXA DA LEGENDA: nenhum gráfico de tela fica em cima dela."""
LEGENDA_MEIA_LARGURA = 0.5
"""Meia largura da faixa (os grupos de palavras chegam a ~89% da largura; quem os monta é kit/legenda.py)."""
TERMOMETRO = {"direita": (0.86, 0.42), "esquerda": (0.14, 0.42)}


def faixa_legenda() -> tuple[float, float, float, float]:
    """(cx, cy, meia_largura, meia_altura) da faixa da legenda, em coordenadas de tela."""
    _x, cy = de_fracao(0.5, LEGENDA_FY)
    return (0.0, cy, LEGENDA_MEIA_LARGURA, LEGENDA_MEIA_ALTURA)


def ret_na_legenda(ret: tuple[float, float, float, float]) -> bool:
    """O retângulo (cx, cy, meia_l, meia_a) encosta na faixa da legenda?"""
    fx, fy, fl, fa = faixa_legenda()
    cx, cy, hl, ha = ret
    return abs(cx - fx) < hl + fl and abs(cy - fy) < ha + fa


def fora_da_legenda(ret: tuple[float, float, float, float], margem: float = 0.02) -> tuple[float, float]:
    """Centro (cx, cy) do retângulo DESVIADO da faixa da legenda: sobe (ou desce, se já estava mais embaixo e cabe)
    o mínimo para não encostar nela. Sem conflito, devolve o mesmo centro."""
    cx, cy, hl, ha = ret
    if not ret_na_legenda(ret):
        return (cx, cy)
    _fx, fy, _fl, fa = faixa_legenda()
    acima = fy + fa + ha + margem
    abaixo = fy - fa - ha - margem
    if cy < fy and abaixo - ha > -1.0:
        return (cx, abaixo)
    return (cx, min(acima, 1.0 - ha))


def segmento_na_legenda(a: tuple[float, float], b: tuple[float, float], esp: float = 0.0) -> bool:
    """A haste de a até b (espessura esp) passa pela faixa da legenda?"""
    fx, fy, fl, fa = faixa_legenda()
    for k in range(25):
        u = k / 24
        x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
        if abs(x - fx) < fl + esp / 2 and abs(y - fy) < fa + esp / 2:
            return True
    return False


def segmento_no_ret(a: tuple[float, float], b: tuple[float, float], ret: tuple[float, float, float, float],
                    esp: float = 0.0) -> bool:
    cx, cy, hl, ha = ret
    for k in range(25):
        u = k / 24
        x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
        if abs(x - cx) < hl + esp / 2 and abs(y - cy) < ha + esp / 2:
            return True
    return False


def alvo_na_legenda(p: tuple[float, float]) -> bool:
    fx, fy, fl, fa = faixa_legenda()
    return abs(p[0] - fx) < fl and abs(p[1] - fy) < fa + 0.03


def caixa_titulo(texto: str) -> tuple[float, float, float, float]:
    """(cx, cy, meia_largura, meia_altura) do título."""
    tam = tamanho_titulo(texto)
    n = len(str(texto).split("\n"))
    cx, cy = de_fracao(0.5, TITULO_FY + (0.02 if n > 1 else 0.0))
    return (cx, cy, largura_texto(texto, tam) / 2 + ESP["titulo"] * PX, n * tam * 1.12 * PX / 2 + ESP["titulo"] * PX)


def caixa_info(linhas: list[str]) -> tuple[float, float, float, float]:
    tam = TAM["caixa"]
    w = max(len(x) for x in linhas) * 0.6 * tam * PX + 50 * PX
    h = len(linhas) * tam * 1.3 * PX + 30 * PX
    cx, cy = de_fracao(0.5, CAIXA_FY + 0.012 * (len(linhas) - 2))
    return (cx, cy, w / 2, h / 2)


def caixa_termometro(onde: Any) -> tuple[float, float, float, float]:
    fx, fy = TERMOMETRO[onde] if isinstance(onde, str) else onde
    cx, cy = de_fracao(fx, fy)
    return (cx, cy - 20 * PX, 50 * PX, 170 * PX)


# ---------------------------------------------------------------------- seta
CANTOS = ((0.80, 0.30), (0.20, 0.30), (0.82, 0.62), (0.18, 0.62), (0.50, 0.30), (0.50, 0.78))
"""Pontos de onde a seta pode sair (frações), em ordem de preferência; o primeiro é o da referência."""


def dist_ponto_segmento(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    u = 0.0 if L2 <= 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.hypot(p[0] - (ax + u * dx), p[1] - (ay + u * dy))


def ponta_seta(de: tuple[float, float], alvo: tuple[float, float], folga: float = 0.03) -> tuple[float, float]:
    """A ponta para um pouco antes do alvo (não cobre o que aponta)."""
    dx, dy = alvo[0] - de[0], alvo[1] - de[1]
    L = math.hypot(dx, dy) or 1.0
    return (alvo[0] - dx / L * folga, alvo[1] - dy / L * folga)


def escolher_canto(alvo: tuple[float, float], rostos: list[tuple[float, float, float]],
                   evitar: list[tuple[float, float, float, float]] = (),  # type: ignore[assignment]
                   corpos: list[tuple[float, float, float, float]] = ()) -> tuple[float, float]:  # type: ignore[assignment]
    """Canto (coordenadas de tela) de onde sai a seta até `alvo`, sem passar por cima de nenhum rosto
    [(x, y, raio)], sem começar dentro de outro gráfico [(cx, cy, meia_l, meia_a)], sem cruzar a FAIXA DA LEGENDA
    (só a ponta pode encostar nela, e só quando o alvo está lá) e, se houver outro canto livre, sem cruzar o CORPO de
    um personagem [(cx, cy, meia_l, meia_a)] que não é o alvo. Desempate: comprimento perto de 0,7 unidade (seta nem
    curta nem atravessando a tela)."""
    melhor, nota_m = de_fracao(*CANTOS[0]), 1e9
    esp = (ESP["seta"] + 10) * PX / 2
    alvo_leg = alvo_na_legenda(alvo)
    for k, (fx, fy) in enumerate(CANTOS):
        p = de_fracao(fx, fy)
        L = math.hypot(alvo[0] - p[0], alvo[1] - p[1])
        nota = abs(L - 0.7) + 0.02 * k
        if L < 0.25:
            nota += 5
        fim = ponta_seta(p, alvo)
        for x, y, r in rostos:
            if dist_ponto_segmento((x, y), p, fim) < r + esp:
                nota += 10
        for cx, cy, hl, ha in evitar:
            if abs(p[0] - cx) < hl + 0.04 and abs(p[1] - cy) < ha + 0.04:
                nota += 3
        # a haste (sem a ponta, que pode encostar no alvo) não cruza a legenda
        L_f = math.hypot(fim[0] - p[0], fim[1] - p[1]) or 1.0
        corte = 0.0 if not alvo_leg else min(0.9, 0.14 / L_f)
        meio = (fim[0] - (fim[0] - p[0]) * corte, fim[1] - (fim[1] - p[1]) * corte)
        if segmento_na_legenda(p, meio, 2 * esp):
            nota += 6
        for c in corpos:
            dentro = abs(alvo[0] - c[0]) < c[2] and abs(alvo[1] - c[1]) < c[3]
            if not dentro and segmento_no_ret(p, meio, c, 2 * esp):
                nota += 4
        if nota < nota_m:
            melhor, nota_m = p, nota
    return melhor


# ---------------------------------------------------------------------- área de cada gráfico (para o ensaio)
def _ret_circulo(ret: tuple[float, float, float, float], c: tuple[float, float, float]) -> bool:
    cx, cy, hl, ha = ret
    x, y, r = c
    dx = max(abs(x - cx) - hl, 0.0)
    dy = max(abs(y - cy) - ha, 0.0)
    return math.hypot(dx, dy) < r * 0.75


def tapa(forma: tuple, rosto: tuple[float, float, float]) -> bool:
    """O gráfico (forma) cobre o rosto (x, y, raio)? Formas: ('ret', cx, cy, hl, ha), ('seg', a, b, esp),
    ('anel', cx, cy, raio, esp)."""
    x, y, r = rosto
    if forma[0] == "ret":
        return _ret_circulo(forma[1:], rosto)
    if forma[0] == "seg":
        _f, a, b, esp = forma
        return dist_ponto_segmento((x, y), a, b) < r * 0.75 + esp / 2
    if forma[0] == "anel":
        _f, cx, cy, R, esp = forma
        d = math.hypot(x - cx, y - cy)
        return abs(d - R) < r * 0.75 + esp / 2 and not (R > d + r)  # o anel passa pelo rosto (não em volta dele)
    return False
