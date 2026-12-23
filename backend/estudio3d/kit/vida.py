"""E7.10.4 — VIDA na cena, sem o Pincel pedir: o que se mexe sozinho e o que não pode tapar um rosto. Python puro e
determinístico (o ensaio mede e o Blender grava os mesmos valores); vai ao repositório público de render."""

from __future__ import annotations

import math
import random
from typing import Any

from . import mat as M
from .nucleo import Video, _ponto_ent, rostos_na_tela, tela_xy
from .tempo import normalizar


# ====================================================================== partículas longe dos olhos
def rostos_na_frente(v: Video, t: float, cam: dict[str, Any]) -> list[tuple[float, float, float, float]]:
    """(x, y, raio, profundidade) de cada rosto na tela, para as partículas de um fluxo desviarem dele."""
    out = []
    for x, y, r, e in rostos_na_tela(v, t, cam):
        p = e.posicao(t)
        z = tela_xy(cam, (p[0], p[1], p[2] + 0.87 * float(e.dados.get("altura", 1.7))))[2]
        out.append((x, y, r, z))
    return out


def livre_do_rosto(rostos: list[tuple[float, float, float, float]], cam: dict[str, Any], p: M.Vec) -> float:
    """1 = a partícula em p não cobre rosto nenhum; 0 = ela passaria por cima dele (some); no meio, encolhe."""
    k = 1.0
    if not rostos:
        return k
    x, y, z = tela_xy(cam, p)
    for rx, ry, r, rz in rostos:
        if 0 < z < rz + 0.05:
            k = min(k, M.clamp((math.hypot(x - rx, y - ry) / max(1e-6, r) - 0.95) / 0.3, 0.0, 1.0))
    return k


# ====================================================================== para onde a cabeça aponta
GIRO_MAX = 60.0
"""A cabeça vira até isto (graus) em cima do corpo."""
SUAVIZA_S = 0.24
"""A cabeça leva isto para virar (média móvel do ângulo): nunca pula de um lado para o outro."""


def _giro_cru(v: Video, e: Any, t: float, cam: dict[str, Any] | None = None) -> float:
    from .nucleo import _pos

    ang = 0.0
    for a, b, x in e.dados.get("olhar_auto") or []:  # E7.10.4: sem olhar pedido, ele olha para o que a frase cita
        if a <= t < b:
            c = x.caixa(t)[0]
            d = (M.yaw_para(e.posicao(t), c) - e.rotacao(t)[2] + 180) % 360 - 180
            if abs(d) <= 100:  # atrás dele: não torce o pescoço
                ang = M.clamp(d, -OLHAR_AUTO_MAX, OLHAR_AUTO_MAX)
    if e.tipo == "personagem":  # no close dele o rosto procura a câmera (três quartos), em vez de ficar de perfil
        d = _para_a_camera(v, e, t, cam)
        ang = ang if d is None else M.clamp(d - math.copysign(ROSTO_FOLGA, d), -OLHAR_AUTO_MAX, OLHAR_AUTO_MAX) \
            if abs(d) > ROSTO_FOLGA else 0.0
    for a, b, alvo in e.dados.get("olhar") or []:
        if t >= a and (b is None or t < b):
            p = (cam or v.camera(t))["pos"] if alvo == "camera" else M.v3(_pos(alvo, t))
            corpo = e.rotacao(t)[2]
            ang = M.clamp((M.yaw_para(e.posicao(t), p) - corpo + 180) % 360 - 180, -GIRO_MAX, GIRO_MAX)
    return ang


ROSTO_FOLGA = 20.0
"""Até este ângulo (graus) entre o rosto e a câmera o close já está bom: a cabeça não vira."""


def _para_a_camera(v: Video, e: Any, t: float, cam: dict[str, Any] | None = None) -> float | None:
    """Close no rosto dele em t: quantos graus o rosto teria de virar até a câmera (None = não é close dele, ou a câmera
    está atrás: não torce o pescoço)."""
    for a, b, p in v.planos_resolvidos():
        if a <= t < b:
            if p.tipo != "close_rosto" or e.id not in _assunto(p):
                return None
            d = (M.yaw_para(e.posicao(t), (cam or v.camera(t))["pos"]) - e.rotacao(t)[2] + 180) % 360 - 180
            return d if abs(d) <= 100 else None
    return None


def giro_cabeca(v: Video, e: Any, t: float, cam: dict[str, Any] | None = None) -> float:
    """Ângulo (graus, em volta de Z, em cima do corpo) da cabeça do personagem em t. ``cam``: uma câmera candidata (a
    busca experimenta); sem ela, a do vídeo."""
    if e.tipo != "personagem":
        return 0.0
    n = 6
    return sum(_giro_cru(v, e, max(0.0, t - SUAVIZA_S * k / n), cam) for k in range(n)) / n


# ====================================================================== câmera viva (movimento="auto")
ANDA_M = 0.4
"""O alvo que anda mais do que isto (m) durante o plano é SEGUIDO pela câmera."""
OPCOES = {
    "close_rosto": ("aproximar", "orbita", "afastar"),
    "medio": ("aproximar", "travelling", "orbita"),
    "geral": ("travelling", "aproximar", "orbita"),
    "detalhe": ("aproximar", "orbita", "afastar"),
    "macro": ("aproximar", "orbita", "afastar"),
    "plongee": ("aproximar", "orbita", "travelling"),
    "contra_plongee": ("aproximar", "orbita", "travelling"),
    "corte_lateral": ("aproximar", "travelling", "afastar"),
}
OPCOES_OBJETO = ("orbita", "aproximar", "travelling")
"""Médio de um objeto: gira um pouco em volta dele (o volume aparece)."""


def _anda(v: Video, p: Any, a: float, b: float) -> float:
    """Quanto (m) o alvo do plano se desloca entre a e b (posição suavizada: tremer não conta)."""
    from .camera import alvo_suave

    p0 = alvo_suave(v, p, a, a, b)
    return max(M.norma(M.sub(alvo_suave(v, p, a + (b - a) * k / 6, a, b), p0)) for k in range(1, 7))


def resolver_movimentos(v: Video) -> None:
    """Escolhe o movimento de cada plano 'auto': o mesmo programa dá sempre o mesmo resultado, e nunca dois iguais
    seguidos. Só conhece o que o PROGRAMA pediu (roda antes das câmeras da busca)."""
    from .nucleo import Ancora, Coisa

    antes, n = "", 0
    for a, b, p in v.planos_resolvidos():
        if p.movimento != "auto" or p.tipo == "pov":
            p.mov = None
            antes = p.movimento
            continue
        if p.alvo is not None and _anda(v, p, a, b) > ANDA_M:
            tipo = "seguir"
        else:
            texto = " ".join(w.texto for w in v.narracao.palavras if a - 0.05 <= w.ini < b)
            objeto = isinstance(p.alvo, Coisa | Ancora) and p.alvo._e.tipo != "personagem"
            ops = OPCOES_OBJETO if objeto and p.tipo == "medio" else OPCOES.get(p.tipo, OPCOES["medio"])
            if "?" in texto:
                ops = ("aproximar", *[x for x in ops if x != "aproximar"])
            tipo = next(x for x in ops if x != antes)
        p.mov = (tipo, 1 if n % 2 == 0 else -1)
        antes, n = tipo, n + 1


def desempatar_movimentos(v: Video) -> None:
    """O socorro (b/c) tira um plano do meio: dois vizinhos podem ficar com o mesmo movimento. O segundo passa a andar
    ao contrário (as MESMAS posições de câmera, na ordem inversa: nada muda para os alertas)."""
    inverso = {"aproximar": "afastar", "afastar": "aproximar"}
    ant = None
    for _a, _b, p in v.planos_resolvidos():
        if p.mov and ant and p.mov == ant:
            p.mov = (inverso.get(p.mov[0], p.mov[0]), -p.mov[1])
        ant = p.mov


# ====================================================================== bonecos vivos
CHOQUE_S = 1.1
CHOQUE_HZ = 11.0
"""O corpo treme 11 vezes por segundo no choque (acima de 12 Hz um vídeo de 24 quadros não mostra o tremor)."""
OLHAR_AUTO_MAX = 32.0
PARADAS = ("parado",)


def _semente(e: Any) -> int:
    return int("".join(c for c in str(e.id) if c.isdigit()) or 0)


def anim_em(e: Any, t: float) -> str:
    """Nome da animação PEDIDA pelo programa em t ('parado' quando não há nenhuma)."""
    nome = "parado"
    for a, b, n in sorted(e.dados.get("anims") or [], key=lambda x: x[0]):
        if t >= a and (b is None or t < b or n in ("cair", "levar_choque")):
            nome = n
    return nome


def choques(e: Any) -> list[tuple[float, float]]:
    """Janelas em que o personagem está levando choque."""
    ans = sorted(e.dados.get("anims") or [], key=lambda x: x[0])
    out = []
    for i, (a, b, n) in enumerate(ans):
        if n == "levar_choque":
            prox = ans[i + 1][0] if i + 1 < len(ans) else 1e9
            out.append((a, min(b if b is not None else a + CHOQUE_S, prox)))
    return out


def _segurando(v: Video, e: Any, t: float) -> bool:
    return any(s[2] == e.id and s[0] <= t < s[1] for x in v.ents for s in x.segurado)


def _assunto(p: Any) -> set[str]:
    from .nucleo import Ancora, Coisa, Grupo

    alvo = p.alvo.itens if isinstance(p.alvo, Grupo) else [p.alvo]
    return {x._e.id for x in [*alvo, *(p.ve or [])] if isinstance(x, Coisa | Ancora)}


def _citado(v: Video, e: Any, p: Any, a: float, b: float) -> Any:
    """A coisa que a frase do plano cita (menos ele mesmo); sem citação, a outra coisa que o plano mostra."""
    ditas = {normalizar(w.texto).rstrip("s") for w in v.narracao.palavras if a - 0.05 <= w.ini < b}
    ids = _assunto(p)
    cands = [x for x in v.ents if x is not e and not x.cenario and x.tipo in ("objeto", "personagem", "animal")
             and x.nome != "faíscas" and x.visivel((a + b) / 2)]
    for x in cands:
        if any(len(n) >= 4 and normalizar(n).rstrip("s") in ditas for n in str(x.nome).split()):
            return x
    return next((x for x in cands if x.id in ids), None)


def resolver_vida(v: Video) -> None:
    """Marca em cada personagem o que ele faz SOZINHO: gesticular quando está parado e é o assunto do plano (ou fala),
    e olhar para o que a frase cita. Nunca passa por cima do que o programa pediu."""
    planos = v.planos_resolvidos()
    for e in v.ents:
        if e.tipo != "personagem":
            continue
        gestos: list[tuple[float, float]] = []
        olhar: list[tuple[float, float, Any]] = []
        for a, b, p in planos:
            meu = e.id in _assunto(p)
            fala = any(x < b and y > a for x, y in e.dados.get("fala") or [])
            if not (meu or fala):
                continue
            tm = (a + b) / 2
            cortes = sorted({a, b, *[x for j in e.dados.get("anims") or [] for x in j[:2]
                                     if x is not None and a < x < b]})
            for x, y in zip(cortes, cortes[1:]):
                m = (x + y) / 2
                if y - x >= 0.6 and anim_em(e, m) in PARADAS and not _segurando(v, e, m):
                    gestos.append((x, y))
            alvo = _citado(v, e, p, a, b)
            if meu and alvo is not None and e.visivel(tm):
                olhar.append((a, b, alvo))
        e.dados["gestos_auto"] = gestos
        e.dados["olhar_auto"] = olhar


def janelas_anim(e: Any) -> list[tuple[float, float | None, str]]:
    """As animações do programa + 'falar' (gesticulando) nos trechos em que ele estaria parado sendo o assunto."""
    ans = sorted(e.dados.get("anims") or [], key=lambda x: x[0])
    if not ans or ans[0][0] > 0:
        ans.insert(0, (0.0, None, "parado"))
    out = list(ans)
    juntos: list[list[float]] = []
    for x, y in e.dados.get("gestos_auto") or []:
        if juntos and x - juntos[-1][1] < 0.05:
            juntos[-1][1] = y
        else:
            juntos.append([x, y])
    for x, y in juntos:
        out.append((x, None, "falar"))
        if not any(abs(j[0] - y) < 0.05 for j in ans):
            out.append((y, None, "parado"))
    return sorted(out, key=lambda x: x[0])


def piscadas(e: Any, fim: float) -> list[float]:
    """Instantes das piscadas: a cada 2 a 4 s, diferentes por personagem e iguais em qualquer máquina."""
    rng = random.Random(1009 + 7919 * _semente(e))
    t, out = rng.uniform(0.6, 2.0), []
    while t < fim + 1:
        out.append(t)
        t += rng.uniform(2.0, 4.0)
    return out


def _forca_vida(e: Any, t: float) -> float:
    n = anim_em(e, t)
    if n == "cair":
        ini = max((a for a, _b, k in e.dados.get("anims") or [] if k == "cair" and a <= t), default=t)
        return M.clamp(1.0 - (t - ini) / 0.8, 0.0, 1.0)
    return 0.45 if n in ("andar", "correr", "trotar", "andar_formal", "pular", "comemorar", "subir_escada") else 1.0


def respiracao(e: Any, t: float) -> float:
    """-1 (vazio) a 1 (cheio): o peito enche e esvazia a cada 2,8 s."""
    return math.sin(2 * math.pi * t / 2.8 + _semente(e) * 1.3) * _forca_vida(e, t)


def corpo_vivo(e: Any, t: float) -> dict[str, tuple[float, float, float]]:
    """Giros pequenos (graus, eixos do osso) somados por cima de QUALQUER animação: balanço do tronco e da cabeça;
    no choque, o tremor."""
    f, k, s = _semente(e) * 1.7, _forca_vida(e, t), math.sin
    w = 2 * math.pi
    tronco = [1.1 * k * s(w * t / 2.8 + f), 0.8 * k * s(w * t / 4.3 + f), 1.5 * k * s(w * t / 3.6 + f)]
    cabeca = [2.6 * k * s(w * t / 1.9 + f), 3.2 * k * s(w * t / 3.1 + f + 1.0), 2.4 * k * s(w * t / 2.6 + f + 2.0)]
    for a, b in choques(e):
        if a <= t < b:
            env = min(1.0, (t - a) / 0.05 + 0.3, (b - t) / 0.2)
            z = s(w * CHOQUE_HZ * (t - a) + 0.9) * env
            tronco = [tronco[0] + 4.0 * z, tronco[1], tronco[2] + 3.0 * z]
            cabeca = [cabeca[0] - 6.0 * z, cabeca[1], cabeca[2] - 7.0 * z]
    return {"spine_02": tuple(tronco), "Head": tuple(cabeca)}  # type: ignore[dict-item]


def clarao(e: Any, t: float) -> float:
    """0–1: força do clarão do choque (um estouro curto e depois piscadas fracas)."""
    for a, b in choques(e):
        if a <= t < b:
            u = t - a
            if u < 0.14:
                return 1.0
            return 0.35 * (b - t) / (b - a) * (1.0 if int(u * 15) % 3 == 0 else 0.25)
    return 0.0


# ====================================================================== plano parado (métrica do ensaio)
JANELA_PARADO_S = 1.2
MOVE_MIN = 0.02
"""1% da altura do quadro (a tela tem altura 2): menos do que isto em 1,2 s ninguém vê no celular."""
GESTO_M = {"falar": 0.12, "parado": 0.02, "bravo": 0.02, "agachar": 0.02, "cair": 0.0, "pendurado": 0.06}
"""Quanto (m) mãos ou cabeça andam dentro de 1,2 s em cada animação (as outras: 0,1 — medido no esqueleto)."""


def _pontos_vivos(v: Video, t: float, cam: dict[str, Any]) -> tuple[dict[str, tuple[float, float]], float]:
    """Pontos na tela (coisas em cena e pontos fixos do mundo em volta da mira) e o maior gesto visível agora."""
    from .camera import fov

    out: dict[str, tuple[float, float]] = {}
    gesto = 0.0
    tv = math.tan(fov(cam["lente"])[1])
    for e in v.ents:
        if e.cenario or not e.visivel(t) or e.dados.get("sem_evento"):
            continue
        if e.tipo in ("objeto", "personagem", "animal"):
            c, h = e.caixa(t)
            x, y, z = tela_xy(cam, c)
            if z <= 0 or abs(x) > 0.5625 or abs(y) > 1:
                if e.tipo == "personagem":  # close: só a cabeça no quadro (balança uns 2 cm)
                    x, y, z = tela_xy(cam, _ponto_ent(e, "cabeca", t))
                    if z > 0 and abs(x) <= 0.5625 and abs(y) <= 1 and anim_em(e, t) != "cair":
                        gesto = max(gesto, 0.02 / (z * tv))
                continue
            out[e.id] = (x, y)
            if max(h) / (z * tv) > 0.03:
                r = e.rotacao(t)
                q = M.soma(c, M.rot_z((max(h), 0.0, 0.0), r[2] + r[0] + r[1]))
                xq, yq, zq = tela_xy(cam, q)
                if zq > 0:
                    out[e.id + "g"] = (xq, yq)
            if e.tipo == "personagem":
                nome = next((n for a, b, n in reversed(janelas_anim(e)) if a <= t and (b is None or t < b)), "parado")
                gesto = max(gesto, GESTO_M.get(nome, 0.1) / (z * tv))
        elif e.tipo in ("fluxo", "pulso", "vento"):
            gesto = max(gesto, 0.1)
    return out, gesto


def plano_parado(v: Video) -> list[dict[str, Any]]:
    """Planos com mais de JANELA_PARADO_S sem NADA se mover no quadro de forma visível (câmera, coisas, gestos,
    efeitos entrando ou acendendo)."""
    from .camera import camera_do_plano

    marcos = sorted([x[0] for e in v.ents for x in e.vis if not e.cenario] + [s["t0"] for s in v.telas]
                    + [s["t1"] for s in v.telas] + [x[0] for e in v.ents for x in e.brilhos]
                    + [x[0] for e in v.ents for x in e.cores] + [x[0] for e in v.ents for x in e.dados.get("expr") or []])
    out = []
    for i, (a, b, p) in enumerate(v.planos_resolvidos()):
        n = int((b - a - JANELA_PARADO_S) / 0.3)
        for k in range(n + 1 if b - a > JANELA_PARADO_S else 0):
            t = a + 0.3 * k
            f = min(b - 1e-3, t + JANELA_PARADO_S)
            if any(t < m <= f for m in marcos):
                continue
            c0, c1 = camera_do_plano(v, p, t, a, b), camera_do_plano(v, p, f, a, b)
            p0, gesto = _pontos_vivos(v, t, c0)
            if gesto >= MOVE_MIN:
                continue
            p1, _g = _pontos_vivos(v, f, c1)
            anda = max([math.hypot(p1[q][0] - x, p1[q][1] - y) for q, (x, y) in p0.items() if q in p1] or [0.0])
            # a câmera: pontos fixos do mundo num plano na distância da mira, nas bordas do quadro
            anda = max(anda, _fundo_anda(c0, c1))
            if anda < MOVE_MIN:
                out.append({"plano": i, "t": round(t, 2), "anda": round(anda / 2, 4)})
                break
    return out


def _fundo_anda(c0: dict[str, Any], c1: dict[str, Any]) -> float:
    from .camera import base_camera, fov

    _f, r, u = base_camera(c0)
    d = M.norma(M.sub(c0["mira"], c0["pos"]))
    tv = math.tan(fov(c0["lente"])[1]) * d
    maior = 0.0
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        q = M.soma(c0["mira"], M.soma(M.esc(r, sx * 0.4 * tv), M.esc(u, sy * 0.7 * tv)))
        x0, y0, _z = tela_xy(c0, q)
        x1, y1, z1 = tela_xy(c1, q)
        if z1 > 0:
            maior = max(maior, math.hypot(x1 - x0, y1 - y0))
    return maior
