"""E7.10.6 — O LUGAR DE CADA GRÁFICO NA TELA, quadro a quadro, SEM PULAR. Python puro; vai ao Blender.

O defeito: o lado do "?" (e a volta em torno da faixa da legenda) era decidido de novo a cada quadro; com a cabeça perto do
meio da tela, a respiração e a câmera trocavam o sinal da conta e o gráfico saltava de um lado para o outro. Aqui toda
ESCOLHA (de que lado, acima ou abaixo da legenda, aparece ou não) é feita UMA vez por gráfico e por plano, olhando todos os
quadros da janela dele; dali em diante o gráfico só acompanha o alvo, e nunca anda mais que PASSO_MAX da largura da
tela entre dois quadros seguidos do mesmo plano.

Coordenadas de TELA: altura 2 (y de -1 a 1), largura 2 × 9/16 — as mesmas de kit/grafico.py."""

from __future__ import annotations

import math
from typing import Any, Callable

from . import grafico as G
from . import mat as M
from .nucleo import (Ancora, Coisa, _pos, _ponto_ent, circulo, circulo_ruim, origem_seta, ponta_apontar, ret_x, rostos_na_tela,
                     tela_xy)

LARGURA = 2 * G.ASPECTO
PASSO_MAX = 0.028
"""Quanto um gráfico anda, no máximo, entre dois quadros seguidos do mesmo plano (fração da largura da tela)."""
MEIO_SINAL = (0.05, 0.075)
"""Meia largura e meia altura do '?' na tela."""

Lugares = dict[int, "tuple[float, float] | None"]


def quadro(v: Any, t: float) -> int:
    return int(round(t * v.fps))


def planos_da_janela(v: Any, t0: float, t1: float) -> list[tuple[int, list[float]]]:
    """[(índice do plano, instantes dos quadros dele em que o gráfico está na tela)]."""
    out = []
    for k, (a, b, _p) in enumerate(v.planos_resolvidos()):
        i0, i1 = math.ceil(max(a, t0) * v.fps - 1e-6), math.floor(min(b - 1e-6, t1) * v.fps + 1e-6)
        if i1 >= i0:
            out.append((k, [i / v.fps for i in range(max(0, i0), i1 + 1)]))
    return out


def sem_pulo(ps: list[tuple[float, float] | None], passo: float = PASSO_MAX * LARGURA) -> list[tuple[float, float] | None]:
    """A mesma trajetória com o passo entre quadros limitado."""
    out: list[tuple[float, float] | None] = []
    ant = None
    for p in ps:
        if p is not None and ant is not None:
            dx, dy = p[0] - ant[0], p[1] - ant[1]
            d = math.hypot(dx, dy)
            if d > passo:
                p = (ant[0] + dx * passo / d, ant[1] + dy * passo / d)
        ant = p if p is not None else ant
        out.append(p)
    return out


def _trajeto(v: Any, t0: float, t1: float, do_plano: Callable[[int, list[float], list[dict]], list]) -> Lugares:
    out: Lugares = {}
    for k, ts in planos_da_janela(v, t0, t1):
        cams = [v.camera(t) for t in ts]
        for t, p in zip(ts, sem_pulo(do_plano(k, ts, cams))):
            out[quadro(v, t)] = p
    return out


def _fora_da_legenda(rets: list[tuple[float, float, float, float]]) -> list[tuple[float, float]]:
    """Os centros desviados da faixa da legenda SEMPRE para o mesmo lado: acima, ou abaixo se é lá que ele quase sempre
    está e cabe."""
    if not any(G.ret_na_legenda(r) for r in rets):
        return [(r[0], r[1]) for r in rets]
    _fx, fy, _fl, fa = G.faixa_legenda()
    ha = max(r[3] for r in rets)
    acima, abaixo = min(fy + fa + ha + 0.02, 1.0 - ha), fy - fa - ha - 0.02
    meio = sorted(r[1] for r in rets)[len(rets) // 2]
    if meio < fy and abaixo - ha > -1.0:
        return [(r[0], min(r[1], abaixo)) for r in rets]
    return [(r[0], max(r[1], acima)) for r in rets]


# ====================================================================== "?", "!", suor, estrelas
def pergunta_repetida(v: Any, e: Any, a: float, b: float) -> bool:
    """O '?' no plano [a, b) repete o título do mesmo plano, que já termina em '?'."""
    return e.tipo == "sinal" and e.dados.get("simbolo") == "?" and any(
        s["tipo"] == "titulo" and str(s["texto"]).strip().endswith("?") and s["t0"] < b and s["t1"] > a for s in v.telas)


def perguntas_repetidas(v: Any) -> list[tuple[Any, int]]:
    """[(sinal, plano)] dos '?' que o kit não desenha."""
    out = []
    for e in v.ents:
        if e.tipo != "sinal":
            continue
        ini, fim = min(x[0] for x in e.vis), max(x[0] for x in e.vis)
        out += [(e, k) for k, (a, b, _p) in enumerate(v.planos_resolvidos())
                if ini < b - 0.05 and fim > a + 0.05 and pergunta_repetida(v, e, a, b)]
    return out


def _cabeca(e: Any, t: float, cam: dict[str, Any]) -> tuple[float, float, float] | None:
    """(x, y, raio) de onde o sinal se prende: a cabeça do personagem, ou o alto da coisa (raio 0)."""
    preso = e.dados["preso"]
    ent = preso._e if isinstance(preso, (Coisa, Ancora)) else None
    if ent is not None and ent.tipo == "personagem":
        r = rostos_na_tela(ent.video, t, cam, [ent])
        return r[0][:3] if r else None
    if isinstance(preso, Coisa):
        c, h = ent.caixa(t)
        p = (c[0], c[1], c[2] + h[2])
    else:
        p = _ponto_ent(ent, preso.nome, t) if isinstance(preso, Ancora) else M.v3(_pos(preso, t))
    x, y, z = tela_xy(cam, p)
    return (x, y, 0.0) if z > 0.05 else None


LADOS = ("cima", "direita", "esquerda", "direita_baixa", "esquerda_baixa")


def _no_lado(c: tuple[float, float, float], lado: str) -> tuple[float, float]:
    """O centro do sinal encostado na cabeça (a menos de meia cabeça dela)."""
    hl, ha = MEIO_SINAL
    x, y, r = c
    if lado == "cima":
        return (x, y + 1.25 * r + ha + 0.01)
    s = 1.0 if lado.startswith("direita") else -1.0
    return (x + s * (1.2 * r + hl + 0.01), y + (-0.35 if lado.endswith("baixa") else 0.45) * r)


def _na_borda(c: tuple[float, float, float], p: tuple[float, float]) -> tuple[float, float]:
    """A cabeça está no quadro: o sinal também fica inteiro nele."""
    hl, ha = MEIO_SINAL
    if abs(c[0]) > G.ASPECTO:
        return p
    return (M.clamp(p[0], -G.ASPECTO + hl + 0.01, G.ASPECTO - hl - 0.01), min(p[1], 1.0 - ha - 0.01))


def lado_do_sinal(v: Any, e: Any, ts: list[float], cabecas: list[tuple[float, float, float] | None]) -> str:
    """O lado do sinal no plano inteiro: o melhor no PIOR quadro (título, caixa e legenda em cima dele, borda da tela,
    outro rosto). Empate: em cima; depois o lado com mais tela."""
    hl, ha = MEIO_SINAL
    a, b = ts[0], ts[-1]
    caixas = [G.caixa_titulo(s["texto"]) if s["tipo"] == "titulo" else G.caixa_info(s["linhas"]) for s in v.telas
              if s["tipo"] in ("titulo", "caixa_info", "hud") and s["t0"] <= b and s["t1"] >= a]
    meu = getattr(e.dados["preso"], "_e", None)
    meio = ts[len(ts) // 2]
    outros = [(x, y, r) for x, y, r, q in rostos_na_tela(v, meio, v.camera(meio)) if q is not meu]
    melhor = None
    for n, lado in enumerate(LADOS):
        pior, sobra = 0.0, 9.0
        for c in cabecas:
            if c is None:
                continue
            x, y = _na_borda(c, _no_lado(c, lado))
            meu_rosto = 1.0 - math.hypot(x - c[0], y - c[1]) / (c[2] + hl) if c[2] > 0 else 0.0
            ruim = max(0.0, abs(x) + hl - G.ASPECTO) * 6 + max(0.0, meu_rosto) * 1.5
            for cx, cy, tl, ta in caixas:
                px, py = tl + hl - abs(x - cx), ta + ha - abs(y - cy)
                if px > 0 and py > 0:
                    ruim += 1.0 + min(px, py)
            if G.ret_na_legenda((x, y, hl, ha)):
                ruim += 1.0
            ruim += sum(0.6 for ox, oy, r in outros if math.hypot(x - ox, y - oy) < r + hl)
            pior = max(pior, ruim)
            sobra = min(sobra, G.ASPECTO - abs(x) - hl)
        ch = (round(pior, 2), 0 if lado == "cima" else 2 if lado.endswith("baixa") else 1, -round(sobra, 2), n)
        if melhor is None or ch < melhor[0]:
            melhor = (ch, lado)
    return melhor[1]


def sinal(v: Any, e: Any) -> Lugares:
    """Onde fica o '?', '!', suor ou estrelas em cada quadro (None = não aparece)."""
    ini, fim = min(x[0] for x in e.vis), max(x[0] for x in e.vis)
    planos = v.planos_resolvidos()

    def do_plano(k: int, ts: list[float], cams: list[dict]) -> list:
        a, b, _p = planos[k]
        if pergunta_repetida(v, e, a, b):
            return [None] * len(ts)
        cs = [_cabeca(e, t, cam) for t, cam in zip(ts, cams)]
        lado = lado_do_sinal(v, e, ts, cs)
        out = []
        for c in cs:
            if c is None:
                out.append(None)
                continue
            out.append(_na_borda(c, _no_lado(c, lado)))
        return out

    return _trajeto(v, ini, fim, do_plano)


# ====================================================================== rótulo, X/✓, círculo, ponta da seta
def rotulo(v: Any, e: Any, meia_larg: float, meia_alt: float = 0.075) -> Lugares:
    ini, fim = min(x[0] for x in e.vis), max(x[0] for x in e.vis)
    preso, acima = e.dados["preso"], e.dados["acima"]

    def do_plano(_k: int, ts: list[float], cams: list[dict]) -> list:
        ps = []
        for t, cam in zip(ts, cams):
            p = M.v3(_pos(preso, t))
            x, y, z = tela_xy(cam, (p[0], p[1], p[2] + acima))
            ps.append((x, y) if z > 0.05 else None)
        vivos = [p for p in ps if p is not None]
        if not vivos:
            return ps
        # inteiro na tela, quando o ponto dele está nela em quase todo o plano (senão, sai junto com ele)
        dentro = sum(1 for p in vivos if abs(p[0]) <= G.ASPECTO) * 2 > len(vivos)
        lim = max(0.0, G.ASPECTO - meia_larg - 0.02) if dentro else 9.0
        certos = iter(_fora_da_legenda([(M.clamp(p[0], -lim, lim), p[1], 0.15, meia_alt) for p in vivos]))
        return [None if p is None else next(certos) for p in ps]

    return _trajeto(v, ini, fim, do_plano)


def marca(v: Any, s: dict[str, Any]) -> Lugares:
    """O centro do X/✓: sobre a coisa (inteiro no quadro) ou no meio da tela, fora da legenda."""
    dx, dy, hl, ha = ret_x(s)
    mx, my = max(0.0, G.ASPECTO - hl - 0.06), max(0.0, 0.92 - ha)

    def do_plano(_k: int, ts: list[float], cams: list[dict]) -> list:
        rets = []
        for t, cam in zip(ts, cams):
            cx, cy = 0.0, 0.0
            if s.get("sobre") is not None:
                x, y, z = tela_xy(cam, M.v3(_pos(s["sobre"], t)))
                if z > 0:
                    cx, cy = M.clamp(x + dx, -mx, mx) - dx, M.clamp(y + dy, -my, my) - dy
            rets.append((cx + dx, cy + dy, hl, ha))
        return [(x - dx, y - dy) for x, y in _fora_da_legenda(rets)]

    return _trajeto(v, s["t0"], s["t1"], do_plano)


def anel(v: Any, s: dict[str, Any]) -> dict[int, tuple[float, float, float, float] | None]:
    """(cx, cy, rx, ry) do círculo em cada quadro. Se ele serve ou não é decidido uma vez por plano: não pisca."""
    tam: dict[int, tuple[float, float]] = {}

    def do_plano(_k: int, ts: list[float], cams: list[dict]) -> list:
        cs = [circulo(s, t, cam) for t, cam in zip(ts, cams)]
        bons = sum(1 for t, cam in zip(ts, cams) if circulo_ruim(s, t, cam) is None)
        if bons * 2 <= len(ts):
            return [None] * len(ts)
        for t, c in zip(ts, cs):
            if c is not None and c[2] > 0:
                tam[quadro(v, t)] = (c[2], c[3])
        return [None if c is None or c[2] <= 0 else (c[0], c[1]) for c in cs]

    return {q: None if p is None else (*p, *tam[q]) for q, p in _trajeto(v, s["t0"], s["t1"], do_plano).items()}


def seta(v: Any, s: dict[str, Any]) -> tuple[tuple[float, float], Lugares]:
    """(origem, ponta em cada quadro) da seta de tela: a origem é escolhida uma vez e não se mexe."""
    a = origem_seta(v, s, s["t0"], v.camera(s["t0"]))

    def do_plano(_k: int, ts: list[float], cams: list[dict]) -> list:
        return [ponta_apontar(s, t, cam, a) for t, cam in zip(ts, cams)]

    return a, _trajeto(v, s["t0"], s["t1"], do_plano)


def todos(v: Any) -> list[tuple[str, Any, dict[int, Any]]]:
    """[(nome, gráfico, {quadro: (x, y) ou None})] de tudo que se move na tela — para conferir que nada pula."""
    from .legenda import largura

    out: list[tuple[str, Any, dict[int, Any]]] = []
    for e in v.ents:
        if e.tipo == "sinal":
            out.append((f"sinal {e.dados['simbolo']}", e, sinal(v, e)))
        elif e.tipo == "rotulo":
            out.append(("rótulo", e, rotulo(v, e, (largura(e.dados["texto"]) * 0.43 + 0.34) * 0.075)))
    for s in v.telas:
        if s["tipo"] in ("x", "certo"):
            out.append((s["tipo"], s, marca(v, s)))
        elif s["tipo"] == "destacar":
            out.append(("círculo", s, {q: None if c is None else c[:2] for q, c in anel(v, s).items()}))
        elif s["tipo"] == "apontar":
            out.append(("seta", s, seta(v, s)[1]))
    return out


def maior_passo(v: Any, lugares: dict[int, Any]) -> float:
    """O maior salto entre dois quadros seguidos do MESMO plano (fração da largura da tela)."""
    pior = 0.0
    for _k, ts in planos_da_janela(v, 0.0, v.duracao + 1.0):
        qs = [quadro(v, t) for t in ts]
        for a, b in zip(qs, qs[1:]):
            p, q = lugares.get(a), lugares.get(b)
            if p is not None and q is not None:
                pior = max(pior, math.hypot(p[0] - q[0], p[1] - q[1]) / LARGURA)
    return pior
