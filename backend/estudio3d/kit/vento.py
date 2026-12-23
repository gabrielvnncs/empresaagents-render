"""E7.10.5 — AR QUE SE VÊ (v.vento): de 3 a 5 faixas curvas, largas e translúcidas, com pontas de seta correndo por elas.
Aqui mora só a CONTA (Python puro): o ensaio mede (direcao.medir_vento) e o Blender desenha exatamente as mesmas faixas. A largura é em metros,
mas nunca fica abaixo de LARG_MIN_TELA da altura do quadro (celular) nem acima de LARG_MAX_TELA (não tapa o assunto).

E7.10.6 — TELA LIMPA: a ponta tem o tamanho da faixa NAQUELE ponto (com teto na tela), são poucas, a faixa não passa por cima
nem por dentro de gente, e o vento só é forte no plano cuja frase fala de ar (``nivel``).

Também: o ar que ATRAVESSA parede, janela fechada ou porta fechada (vale para v.vento e v.fluxo)."""

from __future__ import annotations

import math
import unicodedata
from typing import Any

from . import camera as C
from . import mat as M

LARG_MIN_TELA = 0.03
"""Cada faixa ocupa pelo menos isto da altura do quadro (o pedido é 2,5%; sobra folga para a ponta que afina)."""
LARG_MAX_TELA = 0.07
PASSO = 0.12
PONTA_MAX_TELA = 0.025
"""E7.10.6: a ponta de seta (largura e comprimento) não passa disto da altura do quadro, nem da largura da faixa dela."""
PONTAS_POR_FAIXA, PONTAS_POR_VENTO = 2, 5
FORTES_MAX = 2
"""Ventos fortes no mesmo quadro."""
DISCRETO = 0.35
"""Opacidade (× a normal) do vento num plano que não fala de ar: sem pontas."""
FORMA_PONTA = ((-0.45, -1.0), (-0.12, 0.0), (-0.45, 1.0), (1.0, 0.0))
"""A ponta de seta com escala 1: 1,45 de comprimento por 2 de largura."""
COLUNAS = (-1.0, -0.8, 0.0, 0.8, 1.0)
"""Em cada ponto da faixa, as colunas da malha (a borda some suave)."""
VELOCIDADE = 1.5
CORES_AR = {"quente": "laranja", "fresco": "azul", "frio": "azul", "fria": "azul", "fresca": "azul"}


def suavizar(pts: list[M.Vec], passo: float = PASSO, maximo: int = 60) -> list[M.Vec]:
    """Curva que passa por todos os pontos (Catmull-Rom), com pontos a cada ~``passo`` m."""
    q = [pts[0]]
    for p in pts[1:]:
        if M.norma(M.sub(p, q[-1])) > 1e-3:
            q.append(p)
    if len(q) < 2:
        q.append((q[0][0], q[0][1] - 0.05, q[0][2]))
    L = M.comprimento(q)
    passo = max(passo, L / maximo)
    out: list[M.Vec] = []
    for i in range(len(q) - 1):
        p1, p2 = q[i], q[i + 1]
        p0 = q[i - 1] if i > 0 else M.sub(M.esc(p1, 2.0), p2)
        p3 = q[i + 2] if i + 2 < len(q) else M.sub(M.esc(p2, 2.0), p1)
        d = M.norma(M.sub(p2, p1))
        # tangentes com o tamanho do trecho (sem laço quando os pontos têm distâncias bem diferentes)
        m1 = M.esc(M.unit(M.sub(p2, p0)), d * 0.8)
        m2 = M.esc(M.unit(M.sub(p3, p1)), d * 0.8)
        n = max(2, int(math.ceil(d / passo)))
        for k in range(n):
            u = k / n
            h1, h2 = 2 * u ** 3 - 3 * u ** 2 + 1, u ** 3 - 2 * u ** 2 + u
            h3, h4 = -2 * u ** 3 + 3 * u ** 2, u ** 3 - u ** 2
            out.append(tuple(h1 * p1[j] + h2 * m1[j] + h3 * p2[j] + h4 * m2[j] for j in range(3)))
    out.append(q[-1])
    return out


def virar_vento(e: Any) -> None:
    """Um v.fluxo que a frase chama de AR vira v.vento no mesmo caminho e na mesma cor (plano de socorro)."""
    e.tipo = "vento"
    e.dados = {**{k: e.dados[k] for k in ("caminho", "cor")}, "largura": 0.25, "n": 3, "velocidade": VELOCIDADE}
    e.vis = [(t, m, 0.25 if m == "aparecer" else 0.2, "fade") for t, m, _d, _c in e.vis]


ID_BRISA = 9800


def brisa(v: Any, pontos_xyz: list[Any], cor: str, a: float, b: float) -> Any:
    """Plano de socorro: a frase fala de ar e o plano não tem nenhum — uma faixa de ar passa atrás do assunto dele."""
    from .nucleo import Ent

    n = sum(1 for e in v.ents if ID_BRISA <= int(e.id[1:]) < ID_BRISA + 90)
    e = Ent(v, "vento", "vento", (0, 0, 0), 0, 1.0, (0.2, 0.2, 0.2), (0, 0, 0),
            {"caminho": [tuple(float(x) for x in p) for p in pontos_xyz], "cor": cor, "largura": 0.25, "n": 3,
             "velocidade": VELOCIDADE, "auto": True})
    e.id, e.linha = f"e{ID_BRISA + n}", None
    e.vis = [(a, "aparecer", 0.25, "fade"), (b, "sumir", 0.2, "fade")]
    return e


def pontos(e: Any, t: float) -> list[M.Vec]:
    from .nucleo import _pos

    return [M.v3(_pos(p, t)) for p in e.dados["caminho"]]


def curva(e: Any, t: float) -> list[M.Vec]:
    """O meio do vento em t (as faixas ficam em volta)."""
    return suavizar(pontos(e, t))


# ====================================================================== de que a frase fala
PALAVRAS_AR = {"ar", "ares", "vento", "ventos", "ventinho", "brisa", "sopro", "sopra", "soprando", "soprar", "ventania"}
QUENTES = {"quente", "quentes", "quentinho", "calor", "forno", "abafado", "abafada"}
FRESCOS = {"fresco", "fresca", "frescos", "frescas", "fresquinho", "frio", "fria", "gelado", "gelada", "brisa"}
NA_PESSOA = {"cara", "rosto", "pele", "corpo", "testa", "cabelo", "nuca"}
ENTRA = {"entra", "entrar", "entram", "entrando", "entrou"}
SAI = {"sai", "sair", "saem", "saindo", "saiu"}


def norm(t: str) -> str:
    """Minúsculas, sem acento e sem pontuação."""
    t = unicodedata.normalize("NFD", str(t).lower())
    return "".join(c for c in t if c.isalnum())


def fala_de_ar(palavras: list[Any], k: int) -> bool:
    """A palavra k fala de ar em movimento ('ar', 'vento', 'sopra')? 'ar condicionado' e 'ar livre' não contam."""
    if norm(palavras[k].texto) not in PALAVRAS_AR:
        return False
    prox = norm(palavras[k + 1].texto) if k + 1 < len(palavras) else ""
    return not (norm(palavras[k].texto) == "ar" and prox in ("condicionado", "livre"))


def frase_do_plano(v: Any, a: float, b: float) -> list[Any]:
    """As palavras ditas durante o plano [a, b)."""
    return [pw for pw in v.narracao.palavras if a - 0.05 <= pw.ini < b]


def anuncia_o_ar(v: Any, ditas: list[Any]) -> bool:
    """O plano mostra por onde ('e pela porta ou por outra janela…') e o ar vem no resto da MESMA oração ('…entra ar mais
    fresco'), já no plano seguinte."""
    if not ditas or not {norm(x.texto) for x in ditas} & {"porta", "janela", "portas", "janelas"}:
        return False
    ps = v.narracao.palavras
    for k in range(next(i for i, x in enumerate(ps) if x is ditas[-1]), len(ps)):
        if ps[k] is not ditas[-1] and fala_de_ar(ps, k):
            return True
        if str(ps[k].texto).rstrip()[-1:] in ",.;:?!":
            break
    return False


def fala_da_troca(ditas: list[Any]) -> bool:
    """A frase fala de ar que ENTRA e que SAI ('troca de ar', 'sai o quente e entra o fresco')."""
    ps = [norm(x.texto) for x in ditas]
    ar = any(fala_de_ar(ditas, k) for k in range(len(ditas)))
    return ar and (any(p in ("troca", "trocar", "circula", "circulacao") for p in ps)
                   or bool(ENTRA & set(ps)) and bool(SAI & set(ps)))


def bate_na_pessoa(ditas: list[Any]) -> bool:
    """A frase fala do ar BATENDO em alguém ('ar quente na sua cara', 'o vento passando na pele')."""
    return any(fala_de_ar(ditas, k) for k in range(len(ditas))) and any(norm(x.texto) in NA_PESSOA for x in ditas)


def _quente(e: Any) -> bool:
    c = str(e.dados.get("cor") or "#000000")
    return int(c[1:3], 16) > int(c[5:7], 16)


def niveis(v: Any) -> list[tuple[float, float, dict[str, float], bool]]:
    """E7.10.6: por plano, (início, fim, {id do vento: força}, o ar bate em alguém?). Força 1 = o vento é o assunto da frase;
    DISCRETO = a frase não fala de ar, mas o programa ligou o vento aqui; 0 = sobra de outro plano, ou já há
    FORTES_MAX mais importantes. Não depende da câmera: o ensaio, a busca e o Blender decidem igual."""
    planos = v.planos_resolvidos()
    ventos = [e for e in v.ents if e.tipo == "vento"]
    ch = (tuple((round(a, 4), round(b, 4)) for a, b, _p in planos),
          tuple((e.id, e.dados.get("cor"), tuple((x[0], x[1]) for x in e.vis)) for e in ventos))
    velho = v.__dict__.get("_niveis_ar")
    if velho and velho[0] == ch:
        return velho[1]
    out = []
    for a, b, _p in planos:
        ditas = frase_do_plano(v, a, b)
        ps = {norm(x.texto) for x in ditas}
        de_ar = not v.narracao.palavras or any(fala_de_ar(ditas, k) for k in range(len(ditas)))
        d = b - a
        nota = []
        for e in ventos:
            if not any(e.visivel(a + d * u) for u in (0.1, 0.3, 0.5, 0.7, 0.9)):
                continue
            ini = max([x[0] for x in e.vis if x[1] == "aparecer" and x[0] < b] or [0.0])
            quente = _quente(e)
            casa = bool(ps & (QUENTES if quente else FRESCOS)) and not ps & (FRESCOS if quente else QUENTES)
            nota.append((4.0 * casa + 2.0 * (ini >= a - 0.5), ini, e.id, quente))
        nota.sort(key=lambda x: (-x[0], -x[1], x[2]))
        forca = {x[2]: 0.0 for x in nota}
        if de_ar:
            fortes = nota[:FORTES_MAX]
            if fala_da_troca(ditas):  # o que sai e o que entra: um de cada cor
                par = [next((x for x in nota if x[3] is q), None) for q in (True, False)]
                fortes = [x for x in par if x] if all(par) else fortes
            for x in fortes:
                forca[x[2]] = 1.0
        else:
            for x in nota[:FORTES_MAX]:
                if x[1] >= a - 0.1:
                    forca[x[2]] = 1.0 if anuncia_o_ar(v, ditas) else DISCRETO
        out.append((a, b, forca, bate_na_pessoa(ditas)))
    v.__dict__["_niveis_ar"] = (ch, out)
    return out


def nivel(e: Any, t: float) -> tuple[float, bool]:
    """(força do vento e em t: 1, DISCRETO ou 0; a frase fala do ar batendo em alguém?)"""
    v = getattr(e, "video", None)
    if v is None:
        return 1.0, False
    r = (1.0, False)
    for a, b, forca, bate in niveis(v):
        if a <= t or r == (1.0, False):
            r = (forca.get(e.id, 0.0), bate)
        if t < b:
            break
    return r


# ====================================================================== gente no caminho
R_DESVIO = 0.5
"""O caminho que cruza o corpo de alguém contorna por trás dele, a esta distância do eixo (m, para 1,7 m de altura)."""


def _gente(v: Any, t: float) -> list[tuple[Any, M.Vec, float]]:
    return [(e, e.posicao(t), float(e.dados.get("altura", 1.7)) * float(e.escala(t)[2]))
            for e in (v.ents if v is not None else []) if e.tipo == "personagem" and e.em_cena(t)]


def corpos(v: Any, t: float, cam: dict[str, Any]) -> list[dict[str, Any]]:
    """O contorno na TELA de cada personagem (cabeça, tronco com os braços, pernas): segmentos com raio, em unidades de
    tela, e a profundidade dele."""
    from .nucleo import tela_xy

    tv = math.tan(C.fov(cam["lente"])[1])
    out = []
    for _e, p, alt in _gente(v, t):
        def em(f: float, p: M.Vec = p, alt: float = alt) -> tuple[float, float, float]:
            return tela_xy(cam, (p[0], p[1], p[2] + alt * f))

        zs = [em(f)[2] for f in (0.05, 0.5, 0.88)]
        if min(zs) <= 0.15:
            continue
        segs = []
        for f0, f1, r in ((0.88, 0.88, 0.165), (0.5, 0.72, 0.205), (0.04, 0.45, 0.14)):
            (x0, y0, z0), (x1, y1, z1) = em(f0), em(f1)
            segs.append((x0, y0, x1, y1, r * alt / ((z0 + z1) / 2 * tv)))
        out.append({"segs": segs, "z": zs[1], "alt": alt, "z0": min(zs), "z1": max(zs)})
    return out


def _dist_seg(x: float, y: float, s: tuple[float, float, float, float, float]) -> float:
    x0, y0, x1, y1, _r = s
    dx, dy = x1 - x0, y1 - y0
    u = M.clamp(((x - x0) * dx + (y - y0) * dy) / max(1e-9, dx * dx + dy * dy), 0.0, 1.0)
    return math.hypot(x - x0 - u * dx, y - y0 - u * dy)


def livre_do_corpo(cs: list[dict[str, Any]], cam: dict[str, Any], p: M.Vec, bate: bool = False, folga: float = 0.0) -> float:
    """1 = o ar em p não passa na frente nem por dentro de ninguém; 0 = passaria (some antes de encostar). Atrás da
    pessoa vale 1: ela mesma o esconde. ``bate``: a frase fala do ar batendo nela — ele chega até o corpo e some
    suave na borda. ``folga`` em unidades de tela."""
    if not cs:
        return 1.0
    from .nucleo import tela_xy

    x, y, z = tela_xy(cam, p)
    if z <= 0:
        return 1.0
    tv = math.tan(C.fov(cam["lente"])[1])
    k = 1.0
    for c in cs:
        if z > c["z1"] + 0.2 * c["alt"]:
            continue
        m = 1.0 / (max(0.2, z) * tv)  # um metro ali, em unidades de tela
        d = min(_dist_seg(x, y, s) - s[4] for s in c["segs"]) - folga
        k = min(k, M.clamp(1.0 + d / (0.08 * m), 0.0, 1.0) if bate else M.clamp((d - 0.04 * m) / (0.14 * m), 0.0, 1.0))
    return k


def _contornar(v: Any, cs: list[M.Vec], t: float, cam: dict[str, Any]) -> list[M.Vec]:
    """O caminho que ATRAVESSA alguém (entra e sai do corpo) passa por trás dele, visto da câmera. O que começa ou
    termina na pessoa fica como está (a faixa some antes de encostar)."""
    for _e, p, alt in _gente(v, t):
        R = R_DESVIO * alt / 1.7
        longe = M.unit((p[0] - cam["pos"][0], p[1] - cam["pos"][1], 0.0))
        lado = (longe[1], -longe[0], 0.0)
        dentro = [math.hypot(q[0] - p[0], q[1] - p[1]) < R and p[2] - 0.1 < q[2] < p[2] + alt * 1.1 for q in cs]
        n = len(cs)
        i = 0
        mexeu = False
        novo = list(cs)
        while i < n:
            if not dentro[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and dentro[j + 1]:
                j += 1
            if i > 0 and j < n - 1:
                mexeu = True
                for k in range(i, j + 1):
                    q = cs[k]
                    dx, dy = q[0] - p[0], q[1] - p[1]
                    s = dx * lado[0] + dy * lado[1]
                    f = max(dx * longe[0] + dy * longe[1], math.sqrt(max(0.0, R * R - s * s)))
                    novo[k] = (p[0] + lado[0] * s + longe[0] * f, p[1] + lado[1] * s + longe[1] * f, q[2])
            i = j + 1
        if mexeu:
            for _k in range(3):
                novo = [novo[0]] + [tuple((novo[i - 1][a] + 2 * novo[i][a] + novo[i + 1][a]) / 4 for a in range(3))
                                    for i in range(1, n - 1)] + [novo[-1]]
            cs = novo
    return cs


def faixas(e: Any, t: float, cam: dict[str, Any]) -> list[dict[str, Any]]:
    """As faixas de frente para a câmera: [{'meio': [...], 'lado': [...], 'meia': [...], 's': [...], 'alfa': [...]}] — em
    cada ponto, o centro, a direção da largura, a meia-largura (m), quanto já andou (m) e a opacidade em cada coluna
    da malha (COLUNAS). [] = neste plano o vento não aparece (``nivel``)."""
    v = getattr(e, "video", None)
    forca, bate = nivel(e, t)
    if forca <= 0:
        return []
    cs = _contornar(v, curva(e, t), t, cam)
    gente = corpos(v, t, cam)
    n = int(e.dados["n"])
    larg = float(e.dados["largura"])
    tv = math.tan(C.fov(cam["lente"])[1])
    f, _r, cima = C.base_camera(cam)
    lados, meias, ss, de_lado = [], [], [0.0], []
    ant = None
    for i, p in enumerate(cs):
        if i:
            ss.append(ss[-1] + M.norma(M.sub(p, cs[i - 1])))
        tg = M.unit(M.sub(cs[min(i + 1, len(cs) - 1)], cs[max(i - 1, 0)]))
        vista = M.unit(M.sub(p, cam["pos"]))
        ld = M.cross(tg, vista)
        de_lado.append(min(1.0, M.norma(ld)))
        if M.norma(ld) < 0.35:  # o ar vem quase reto para a câmera: a largura não gira de repente
            ld = ant or cima
        ld = M.unit(ld)
        if ant is not None and M.dot(ld, ant) < 0:
            ld = M.esc(ld, -1.0)
        ant = ld
        lados.append(ld)
        z = max(0.3, M.dot(M.sub(p, cam["pos"]), f))
        quadro = 2 * z * tv
        meias.append(M.clamp(larg, LARG_MIN_TELA * quadro, LARG_MAX_TELA * quadro) / 2)
    for _k in range(3):  # a faixa vira devagar (sem torcer) quando o caminho vem para a câmera
        lados = [M.unit(M.soma(M.soma(lados[max(0, i - 2)], lados[i]), lados[min(len(lados) - 1, i + 2)]))
                 for i in range(len(lados))]
    L = max(1e-6, ss[-1])
    out = []
    for k in range(n):
        meio, meia = [], []
        for i, p in enumerate(cs):
            w = meias[i] * 2
            u = ss[i] / L
            abre = min(1.0, 0.35 + 2.6 * u) * min(1.0, 0.45 + 2.2 * (1 - u))  # nasce e termina mais junto
            desl = (k - (n - 1) / 2) * w * 1.35 * abre + 0.3 * w * de_lado[i] ** 2 * math.sin(
                2 * math.pi * ss[i] / 1.3 + 2.1 * k)  # vindo para a câmera o caminho encurta: sem zigue-zague
            meio.append(M.soma(p, M.esc(lados[i], desl)))
            meia.append(meias[i] * min(1.0, 0.55 + 4.0 * u, 0.3 + 5.0 * (1 - u)))
        alfa, encostou = [], False
        for p, ld, m, s in zip(meio, lados, meia, ss):
            fim = max(0.0, min(1.0, s / 0.35 + 0.15, (L - s) / 0.35)) * forca
            if bate and gente and s > 0.3 and (encostou or livre_do_corpo(gente, cam, p, True) < 0.35):
                encostou, fim = True, 0.0  # bateu nela: acaba ali, não reaparece do outro lado do cabelo
            alfa.append(tuple(0.0 if abs(x) == 1.0 or fim <= 0 else fim * livre_do_corpo(gente, cam, M.soma(p, M.esc(ld, x * m)), bate)
                              for x in COLUNAS))
        out.append({"meio": meio, "lado": lados, "meia": meia, "s": ss, "alfa": alfa})
    return out


def pontas(e: Any, fxs: list[dict[str, Any]], t: float, cam: dict[str, Any], gente: list[dict[str, Any]] | None = None
           ) -> list[dict[str, Any]]:
    """As pontas de seta em t: só dizem o SENTIDO (quem mostra o movimento são as listras). Sempre a mesma quantidade
    para o mesmo vento: no máximo PONTAS_POR_FAIXA por faixa e PONTAS_POR_VENTO ao todo. [{'p', 'tg', 'lado', 'k'}]; k = a
    escala de FORMA_PONTA (0 = não aparece)."""
    if not fxs or nivel(e, t)[0] < 1.0:
        return []
    n = len(fxs)
    if gente is None:
        gente = corpos(getattr(e, "video", None), t, cam)
    ini = min([x[0] for x in e.vis if x[1] == "aparecer"] or [0.0])
    tv = math.tan(C.fov(cam["lente"])[1])
    f = C.base_camera(cam)[0]
    out = []
    for j, fx in enumerate(fxs):
        ss = fx["s"]
        L = ss[-1]
        quantas = PONTAS_POR_FAIXA if L >= 1.2 and j < PONTAS_POR_VENTO - n else 1
        for q in range(quantas):
            onde = (L * (q + 0.37 * j) / quantas + e.dados["velocidade"] * (t - ini)) % max(1e-6, L)
            i = max(0, min(len(ss) - 2, next((m for m, x in enumerate(ss) if x > onde), 1) - 1))
            u = (onde - ss[i]) / max(1e-6, ss[i + 1] - ss[i])
            p = M.lerp(fx["meio"][i], fx["meio"][i + 1], u)
            z = max(0.05, M.dot(M.sub(p, cam["pos"]), f))
            meia = fx["meia"][i] + (fx["meia"][i + 1] - fx["meia"][i]) * u
            k = min(0.9 * meia, PONTA_MAX_TELA * z * tv)  # largura 2k: nem mais larga que a faixa nem que o teto da tela
            borda = M.clamp(min(onde / 0.25, (L - onde) / 0.25), 0.0, 1.0)
            k *= borda * livre_do_corpo(gente, cam, p, False, 1.5 * k / (z * tv))
            out.append({"p": p, "tg": M.unit(M.sub(fx["meio"][i + 1], fx["meio"][i])), "lado": fx["lado"][i], "k": k})
    return out




# ====================================================================== o ar atravessa?
FECHAM = ("parede", "teto", "janela_vidro", "folha_", "porta_folha")
"""Partes do cômodo do kit que o ar não atravessa (a folha aberta sai do caminho sozinha: a caixa gira com o pivô)."""


def _tapam_o_ar(v: Any, t: float) -> list[tuple[str, M.Vec, M.Vec]]:
    out = []
    for e in v.ents:
        if not e.em_cena(t) or 9900 <= int(e.id[1:]) < 9990:  # no corte lateral vale o cômodo inteiro, não a cópia aparada
            continue
        bp = e.dados.get("blueprint") if e.tipo == "objeto" else None
        if bp and bp.get("id") == "comodo":
            for parte, (c, h) in zip(bp["partes"], e.caixas(t)):
                pid = str(parte.get("id"))
                if pid.startswith(FECHAM):
                    nome = "a janela FECHADA" if pid.startswith(("janela", "folha")) else \
                        "a porta FECHADA" if pid.startswith("porta") else "o teto" if pid == "teto" else "a parede"
                    out.append((nome, c, h))
        elif e.tipo == "caixa":  # placa de parede montada à mão: fina, alta e comprida
            c, h = e.caixa(t)
            a, b = sorted((h[0], h[1]))
            if a * 2 < 0.35 and b * 2 > 0.3 and h[2] * 2 > 0.4 and c[2] + h[2] > 1.0:
                out.append(("a parede", c, h))
    return out


def ar_atravessa(v: Any, e: Any, t: float) -> str | None:
    """O que o vento/fluxo ``e`` atravessa em t ('a parede', 'a janela FECHADA', 'a porta FECHADA'), ou None."""
    if e.tipo not in ("vento", "fluxo") or not e.visivel(t):
        return None
    pts = curva(e, t) if e.tipo == "vento" else pontos(e, t)
    for nome, c, h in _tapam_o_ar(v, t):
        hh = tuple(max(0.004, x - 0.01) for x in h)
        for a, b in zip(pts, pts[1:]):
            if C.segmento_corta_caixa(a, b, c, hh) is not None:
                return nome
    return None
