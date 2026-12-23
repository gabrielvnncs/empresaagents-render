"""Câmera do kit: cada PLANO (tipo, alvo, ângulo, movimento) vira posição, ponto de mira e lente em qualquer instante.
Python puro — o ensaio mede e o Blender grava exatamente estes valores.

Quadro vertical 9:16; sensor de 36 mm encaixado na ALTURA (como o Blender faz com sensor_fit AUTO em retrato)."""

from __future__ import annotations

import math
from typing import Any

from . import mat as M

ASPECTO = 9 / 16
SENSOR = 36.0
CHAO_MIN = 0.25

# tipo: (distância para personagem, distância em raios do objeto, lente, elevação, altura da mira em fração da altura)
TABELA = {
    "close_rosto": (1.25, 2.2, 45.0, 4.0, 0.86),
    "medio": (2.6, 3.6, 35.0, 6.0, 0.6),
    "geral": (7.5, 6.5, 30.0, 14.0, 0.45),
    "detalhe": (1.1, 3.0, 50.0, 18.0, 0.55),
    "macro": (0.5, 1.7, 70.0, 10.0, 0.55),
    "plongee": (3.6, 4.5, 30.0, 58.0, 0.4),
    "contra_plongee": (2.4, 3.2, 28.0, -10.0, 0.75),
    "pov": (0.0, 0.0, 30.0, 0.0, 0.6),
    "corte_lateral": (8.0, 3.0, 35.0, 7.0, 0.55),
}


def fov(lente: float) -> tuple[float, float]:
    """(meio-ângulo horizontal, meio-ângulo vertical) em radianos."""
    v = math.atan(SENSOR / 2 / lente)
    h = math.atan(math.tan(v) * ASPECTO)
    return h, v


def _alvo(video: Any, plano: Any, t: float, t0: float, movimento: str) -> tuple[M.Vec, float, float, float, Any]:
    """(ponto, raio, direção para onde o alvo olha NO COMEÇO do plano, altura de personagem ou 0, entidade). A direção
    fica a do começo: a câmera que segue não gira junto quando o alvo se vira."""
    from .nucleo import Ancora, Coisa, Grupo, _pos, _ponto_ent

    tt = t if movimento in ("seguir", "aproximar", "afastar", "orbita", "travelling") else t0
    a = plano.alvo
    if isinstance(a, Grupo):  # E7.10.3: a câmera mira no meio do grupo
        return a.centro(tt), a.raio(tt), 0.0, 0.0, None
    if isinstance(a, Coisa):
        e = a._e
        if e.tipo == "personagem":
            alt = float(e.dados.get("altura", 1.7))
            frac = TABELA[plano.tipo][4]
            p = e.posicao(tt)
            p = (p[0], p[1], p[2] + alt * frac)
            return p, alt / 2, e.rotacao(t0)[2], alt, e
        c, h = e.caixa(tt)
        return c, max(0.08, max(h)), e.rotacao(t0)[2], 0.0, e
    if isinstance(a, Ancora):
        p = _ponto_ent(a._e, a.nome, tt)
        return p, max(0.1, a._e.raio() * 0.4), a._e.rotacao(t0)[2], 0.0, a._e
    if a is not None:
        return M.v3(_pos(a, tt)), 0.6, 0.0, 0.0, None
    # sem alvo: o grupo de coisas visíveis (sem o cenário) no começo do plano
    ents = [e for e in video.ents if not e.cenario and e.tipo in ("objeto", "personagem", "animal") and e.visivel(t0)]
    if not ents:
        anc = video.ancoras.get("palco") or {"pos": [0, 0]}
        p = list(anc["pos"]) + [0.0]
        return (float(p[0]), float(p[1]), 1.0), 2.5, float(anc.get("rot", 0.0)), 0.0, None
    cs = [e.caixa(t0) for e in ents]
    xs = [c[0][0] for c in cs]
    ys = [c[0][1] for c in cs]
    zs = [c[0][2] for c in cs]
    centro = (sum(xs) / len(xs), sum(ys) / len(ys), sum(zs) / len(zs))
    raio = max(1.5, max(M.norma(M.sub(c[0], centro)) + max(c[1]) for c in cs))
    return centro, raio, 0.0, 0.0, None


def camera_em(video: Any, t: float) -> dict[str, Any]:
    """{'pos', 'mira', 'lente', 'plano' (índice), 'tipo', 't0', 't1'} da câmera no instante t."""
    planos = video.planos_resolvidos()
    idx = 0
    for i, (a, b, _p) in enumerate(planos):
        if a <= t:
            idx = i
    t0, t1, p = planos[idx]
    return {**camera_do_plano(video, p, t, t0, t1), "plano": idx, "tipo": p.tipo, "t0": t0, "t1": t1}


APROXIMA = 0.10
"""Câmera viva: quanto a distância muda do começo ao fim do plano (10%)."""
ORBITA = 5.0
"""Graus para cada lado."""
TRAVELLING = 0.05
"""Deslocamento de lado, em frações da distância, para cada lado."""
PUNCH, PUNCH_S = 0.035, 0.25
"""Entrada forte: a câmera começa 3,5% mais longe e assenta em 0,25 s."""


def alvo_suave(video: Any, p: Any, t: float, t0: float, t1: float) -> M.Vec:
    """Ponto de mira da câmera que SEGUE: média de ±0,2 s (o alvo que treme não treme a câmera)."""
    ps = [_alvo(video, p, M.clamp(t + k * 0.1, t0, t1), t0, "seguir")[0] for k in (-2, -1, 0, 1, 2)]
    return (sum(q[0] for q in ps) / 5, sum(q[1] for q in ps) / 5, sum(q[2] for q in ps) / 5)


def camera_do_plano(video: Any, p: Any, t: float, t0: float, t1: float) -> dict[str, Any]:
    from .nucleo import _ponto_ent

    u = M.CURVAS["suave"](M.clamp((t - t0) / max(1e-6, t1 - t0), 0.0, 1.0))
    dist_p, dist_r, lente, elev, _frac = TABELA[p.tipo]
    lente = p.lente or lente
    mov, sentido = p.mov if p.movimento == "auto" and p.mov else (p.movimento, 1)
    vivo = p.movimento == "auto"
    if p.tipo == "corte_lateral":  # E7.10.5: a câmera é toda do kit (de lado, no corte que passa pela janela)
        from .corte import camera as camera_do_corte

        return camera_do_corte(video, p, t, t0, t1, u)
    if p.tipo == "pov":
        olho = _ponto_ent(p.de._e, "cabeca", t)
        mira, _r, _yaw, _alt, _e = _alvo(video, p, t, t0, "seguir")
        frente = M.unit(M.sub(mira, olho))
        return {"pos": M.soma(olho, M.esc(frente, 0.12)), "mira": mira, "lente": lente}
    from .nucleo import Grupo

    mira, raio, yaw, alt, _e = _alvo(video, p, t, t0, "fixa" if vivo else mov)
    if vivo and mov == "seguir":
        mira = alvo_suave(video, p, t, t0, t1)
    if p.az_abs:
        yaw = 0.0
    if p.distancia:
        d = p.distancia
    elif isinstance(p.alvo, Grupo):  # cabe todo mundo do grupo (e não menos que o tipo pede)
        d = max(raio / math.tan(fov(lente)[0]) * 1.15, dist_p if any(e.tipo == "personagem" for e in p.alvo.ents())
                else raio * dist_r)
    elif alt > 0:
        d = dist_p * (alt / 1.7)
    else:
        d = max(0.3, raio * dist_r) + (0.6 if p.tipo == "geral" else 0.0)
    if p.elevacao is not None:
        elev = p.elevacao
    az = yaw + p.angulo
    desl = 0.0
    if vivo:  # E7.10.4: movimento leve em volta do enquadramento escolhido (o meio do plano é ele)
        if t1 >= video.duracao - 1e-6:  # último plano: não freia (a imagem não congela no fim)
            u = 0.5 * u + 0.5 * M.clamp((t - t0) / max(1e-6, t1 - t0), 0.0, 1.0)
        if mov == "aproximar":
            d *= 1.0 + APROXIMA / 2 - APROXIMA * u
        elif mov == "afastar":
            d *= 1.0 - APROXIMA / 2 + APROXIMA * u
        elif mov == "seguir":
            d *= 1.0 + sentido * 0.03 * (1 - 2 * u)
        elif mov == "orbita":
            az += sentido * ORBITA * (2 * u - 1)
        elif mov == "travelling":
            desl = sentido * TRAVELLING * (2 * u - 1) * d
    elif mov == "aproximar":
        d *= 1.0 - 0.3 * u
    elif mov == "afastar":
        d *= 0.75 + 0.35 * u
    elif mov == "orbita":
        az += -14.0 + 28.0 * u
    if p.punch and t - t0 < PUNCH_S:
        d *= 1.0 + PUNCH * (1.0 - M.CURVAS["freia"](M.clamp((t - t0) / PUNCH_S, 0.0, 1.0)))
    e = math.radians(elev)
    off = M.rot_z((0.0, -d * math.cos(e), 0.0), az)
    pos = (mira[0] + off[0], mira[1] + off[1], mira[2] + d * math.sin(e))
    if mov == "travelling" and not vivo:
        desl = (-0.22 + 0.44 * u) * d
    if desl:
        direita = M.rot_z((1.0, 0.0, 0.0), az)
        pos = M.soma(pos, M.esc(direita, desl))
        mira = M.soma(mira, M.esc(direita, desl * 0.5))
    if pos[2] < CHAO_MIN:
        pos = (pos[0], pos[1], CHAO_MIN)
    return {"pos": pos, "mira": mira, "lente": lente}


def base_camera(cam: dict[str, Any]) -> tuple[M.Vec, M.Vec, M.Vec]:
    """(frente, direita, cima) da câmera."""
    f = M.unit(M.sub(cam["mira"], cam["pos"]))
    r = M.cross(f, (0.0, 0.0, 1.0))
    if M.norma(r) < 1e-6:
        r = (1.0, 0.0, 0.0)
    r = M.unit(r)
    u = M.cross(r, f)
    return f, r, u


def projetar(cam: dict[str, Any], p: M.Vec) -> tuple[float, float, float]:
    """Ponto do mundo → (x, y) na tela em [-1, 1] (fora disso = fora do quadro) e a profundidade (m; ≤ 0 = atrás)."""
    f, r, u = base_camera(cam)
    d = M.sub(p, cam["pos"])
    z = M.dot(d, f)
    if z <= 1e-6:
        return 9.0, 9.0, z
    h, v = fov(cam["lente"])
    return M.dot(d, r) / z / math.tan(h), M.dot(d, u) / z / math.tan(v), z


def no_quadro(cam: dict[str, Any], p: M.Vec, margem: float = 0.0) -> bool:
    x, y, z = projetar(cam, p)
    return z > 0 and abs(x) <= 1 - margem and abs(y) <= 1 - margem


PERTO = 0.02


def area_na_tela(cam: dict[str, Any], centro: M.Vec, meia: M.Vec) -> float:
    """Fração da tela coberta pela caixa: as 12 arestas são cortadas no plano perto da câmera (o pedaço de trás sai),
    os pontos que sobram são projetados e o retângulo envolvente é cortado no quadro. Uma caixa longa e fina que
    atravessa o plano da câmera (um fio) vira uma faixa fina, não a tela inteira."""
    f, _r, _u = base_camera(cam)
    cantos = [(centro[0] + sx * meia[0], centro[1] + sy * meia[1], centro[2] + sz * meia[2])
              for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    prof = [M.dot(M.sub(c, cam["pos"]), f) for c in cantos]
    pontos = [c for c, d in zip(cantos, prof) if d > PERTO]
    for i in range(8):
        for j in range(i + 1, 8):
            if bin(i ^ j).count("1") != 1:  # só as arestas (cantos que diferem em um eixo)
                continue
            di, dj = prof[i], prof[j]
            if (di - PERTO) * (dj - PERTO) < 0:
                u = (PERTO * 1.5 - di) / (dj - di)
                pontos.append(M.lerp(cantos[i], cantos[j], M.clamp(u, 0.0, 1.0)))
    if not pontos:
        return 0.0
    xs, ys = [], []
    for p in pontos:
        x, y, z = projetar(cam, p)
        if z > 0:
            xs.append(max(-50.0, min(50.0, x)))
            ys.append(max(-50.0, min(50.0, y)))
    if not xs:
        return 0.0
    x0, x1 = max(-1.0, min(xs)), min(1.0, max(xs))
    y0, y1 = max(-1.0, min(ys)), min(1.0, max(ys))
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0) / 4.0


def _dentro(p: M.Vec, c: M.Vec, h: M.Vec) -> bool:
    return all(abs(p[i] - c[i]) <= h[i] for i in range(3))


def segmento_corta_caixa(a: M.Vec, b: M.Vec, c: M.Vec, h: M.Vec) -> float | None:
    """Fração (0–1) do segmento a→b onde ele entra na caixa (centro c, meia-extensão h); None se não cruza."""
    t0, t1 = 0.0, 1.0
    d = M.sub(b, a)
    for i in range(3):
        lo, hi = c[i] - h[i], c[i] + h[i]
        if abs(d[i]) < 1e-9:
            if a[i] < lo or a[i] > hi:
                return None
            continue
        u0, u1 = (lo - a[i]) / d[i], (hi - a[i]) / d[i]
        if u0 > u1:
            u0, u1 = u1, u0
        t0, t1 = max(t0, u0), min(t1, u1)
        if t0 > t1:
            return None
    return t0
