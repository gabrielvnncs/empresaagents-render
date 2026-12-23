"""E7.10.5 — CORTE LATERAL (v.plano("corte_lateral", ve=[...])): o cômodo visto de lado como uma casa de boneca cortada. No
MESMO quadro: o que está dentro (o ventilador), a parede do fundo com o vão da janela, e o que está fora (a rua).

E7.10.6 — dois eixos: o corte de sempre passa pela JANELA (de lado, plano x = constante); com a PORTA no ve= (ou com as
duas), o corte passa pelo VÃO DA PORTA (plano y = constante, visto da frente e um pouco de cima, sem o teto): a porta
aberta de um lado, com a rua por ela, e a janela de frente na parede do fundo. Embaixo do corte há só uma faixa fina de terra;
o resto do quadro é calçada.

Python puro, vai ao Blender. A câmera sai de ``camera``; ``aplicar`` prepara a cena só nesses planos: o cômodo dá lugar a
uma cópia APARADA no plano do corte (que passa pela janela), com a espessura das paredes, do piso e do teto pintada, o
terreno também cortado, e sai o que ficaria entre a câmera e o corte. Nada muda nos outros planos nem no programa."""

from __future__ import annotations

import math
from typing import Any

from . import camera as C
from . import mat as M

ID_BASE = 9900
"""e9900, e9901…: as cópias aparadas (e a terra) dos planos de corte."""
COR_CORTE = "#C4553B"
COR_TERRA = "#7C5236"
COR_GRAMA = "#5FA544"
LENTE = 35.0
ELEVACAO = 7.0
ELEVACAO_PORTA = 20.0
"""Pela porta não há teto: de mais alto o cômodo enche o quadro."""
FORA_PORTA_M = 1.1
ESP_TERRA = 0.3
"""A faixa de terra embaixo do corte (m); dali para a frente é calçada."""
CHAO_TELA = -0.46
"""Onde a beira do piso cai na tela (y de -1 a 1): a legenda fica sobre o piso, e embaixo sobra a calçada."""
COR_CALCADA = ("#C3C8CE", "#AEB5BD")
FORA_M = 1.4
"""Quanto da rua aparece depois da parede (m)."""
DENTRO_M = 1.1
APARAVEIS = ("rua", "muro")
"""Construtores compridos ao longo de X: são cortados junto (os outros saem inteiros se estão na frente do corte)."""
ESP_PISO = 0.16


def _comodo(v: Any) -> Any:
    return next((e for e in v.ents if e.tipo == "objeto" and (e.dados.get("blueprint") or {}).get("id") == "comodo"), None)


def _sujeitos(p: Any) -> list[Any]:
    from .nucleo import Ancora, Coisa, Grupo

    base = list(p.alvo.itens) if isinstance(p.alvo, Grupo) else [p.alvo]
    out: list[Any] = []
    for x in [*base, *(p.ve or [])]:
        if isinstance(x, (Coisa, Ancora)) and not any(x is y for y in out):
            out.append(x)
    return out


def _vaos(e: Any) -> dict[str, Any]:
    return (e.dados["blueprint"].get("ancoras") or {}) if e is not None else {}


def pela_porta(v: Any, p: Any) -> bool:
    """O corte passa pelo vão da porta (ela está no alvo/ve= e existe)?"""
    return "porta" in _vaos(_comodo(v)) and any(str(getattr(x, "nome", "")).startswith("porta") and x._e.cenario
                                                 for x in _sujeitos(p))


def _altura_da_mira(lado: float, k: int, nf: float, corte: float, d: float, el: float, lente: float) -> float:
    """z da mira para a beira do piso cair em CHAO_TELA."""
    lo, hi = -2.0, 6.0
    for _n in range(24):
        z = (lo + hi) / 2
        mira = (corte, 0.0, z) if k == 0 else (0.0, corte, z)
        lat = lado * d * math.cos(el)
        pos = (corte + lat, 0.0, z + d * math.sin(el)) if k == 0 else (0.0, corte + lat, z + d * math.sin(el))
        y = C.projetar({"pos": pos, "mira": mira, "lente": lente}, (nf, 0.0, 0.0) if k == 0 else (0.0, nf, 0.0))[1]
        lo, hi = (z, hi) if y > CHAO_TELA else (lo, z)
    return (lo + hi) / 2


def info(v: Any, p: Any, t0: float, t1: float) -> dict[str, float]:
    """{'eixo': 0 (corte em x) ou 1 (em y), 'xc': onde corta, 'xf': até onde vai o piso, 'lado': de que lado está a câmera
    (+1/-1), 'y': meio do quadro (no outro eixo), 'd': distância, 'z': altura da mira, 'el': elevação (graus)}."""
    from .nucleo import Coisa, _ponto_ent

    cache = v.__dict__.setdefault("_corte_cache", {}) if v._congelado else {}
    ch = (id(p), round(t0, 4), round(t1, 4))
    if ch in cache:
        return cache[ch]
    it = v.mundo.get("interior") or {}
    cx, cy = (float(x) for x in (it.get("centro") or (0.0, 0.0))[:2])
    lg, pf, alt = float(it.get("larg", 5.0)), float(it.get("prof", 4.5)), float(it.get("alt", 2.8))
    y1 = cy + pf / 2
    tm = (t0 + t1) / 2
    xs, ys = [], []
    for x in _sujeitos(p):
        if isinstance(x, Coisa):
            if x._e.cenario:
                continue
            c, h = x._e.caixa(tm)
            xs.append((c[0] - h[0], c[0] + h[0]))
            ys.append((c[1] - h[1], c[1] + h[1]))
        else:
            q = _ponto_ent(x._e, x.nome, tm)
            if not x._e.cenario:
                xs.append((q[0] - 0.1, q[0] + 0.1))
            if not x._e.cenario or not x.nome.startswith("porta"):
                ys.append((q[1] - 0.25, q[1] + 0.25))
    e = _comodo(v)
    anc = _vaos(e).get("janela")
    larg = float((e.dados["blueprint"].get("vaos") or {}).get("janela", 1.2)) if e is not None else 1.2
    lente = p.lente or LENTE
    h, vv = C.fov(lente)
    if pela_porta(v, p):
        px, py = (float(q) for q in _vaos(e)["porta"][:2])
        s = 1.0 if px > 0 else -1.0
        corte, lado, k = cy + py - 0.05, -1.0, 1
        beira = min([corte] + [max(q[0] - 0.15, cy - pf / 2) for q in ys if q[0] < corte])
        parede = cx + s * lg / 2
        pts = [parede + s * FORA_PORTA_M, parede - s * 1.0]
        if anc is not None and any(str(getattr(x, "nome", "")).startswith("janela") for x in _sujeitos(p)):
            pts += [cx + float(anc[0]) - larg / 2 - 0.15, cx + float(anc[0]) + larg / 2 + 0.15]
        dentro = [q for q in xs if abs((q[0] + q[1]) / 2 - cx) < lg / 2]
        a, b = min(pts + [q[0] - 0.1 for q in dentro]), max(pts + [q[1] + 0.1 for q in dentro])
        el = ELEVACAO_PORTA if p.elevacao is None else M.clamp(p.elevacao, 8.0, 35.0)
        d = max((b - a) / 2 / math.tan(h) / 0.98, alt / 2 / math.tan(vv) / 0.6)
    else:
        def corta(lado: int) -> tuple[float, float]:
            """(onde corta, quanto dos assuntos fica para fora do corte)"""
            ponta = max((b if lado > 0 else -a for a, b in xs), default=None)
            if anc is not None:
                j = lado * (cx + float(anc[0]))
                xc = M.clamp(j if ponta is None else ponta + 0.05, j - 0.1, j + 0.38 * larg)
            else:
                xc = (ponta if ponta is not None else 0.0) + 0.3
            xc = min(xc, lado * cx + lg / 2)
            return lado * xc, sum(max(0.0, (b if lado > 0 else -a) - xc) for a, b in xs)

        ops = {s: corta(s) for s in (1, -1)}
        ang = ((p.angulo + 180) % 360) - 180
        if abs(ang) > 45:
            lado = 1 if ang > 0 else -1
        else:
            perto = 1 if (anc is not None and float(anc[0]) >= 0) or (anc is None and xs and sum(a + b for a, b in xs) >= 0) else -1
            lado = min((perto, -perto), key=lambda s: round(ops[s][1], 1))
        corte, k = ops[lado][0], 0
        beira = corte
        a = min([y1 - DENTRO_M] + [max(q[0], cy - pf / 2) for q in ys]) - 0.1
        b = max([y1 + FORA_M] + [min(q[1], y1 + 2.6) for q in ys]) + 0.1
        el = ELEVACAO if p.elevacao is None else M.clamp(p.elevacao, 0.0, 20.0)
        d = max((b - a) / 2 / math.tan(h) / 0.96, alt / 2 / math.tan(vv) / 0.6)
    z = _altura_da_mira(float(lado), k, beira, corte, d, math.radians(el), lente)
    r = {"eixo": k, "xc": corte, "xf": beira, "lado": float(lado), "y": (a + b) / 2, "d": d, "z": z, "lente": lente, "el": el}
    if v._congelado:
        cache[ch] = r
    return r


def camera(v: Any, p: Any, t: float, t0: float, t1: float, u: float) -> dict[str, Any]:
    """A câmera do corte: de frente para ele, um pouco de cima; o movimento é só um leve aproximar/deslizar."""
    i = info(v, p, t0, t1)
    d = i["d"]
    y = i["y"]
    mov, sentido = p.mov if p.movimento == "auto" and p.mov else (p.movimento, 1)
    if mov == "aproximar":
        d *= 1.03 - 0.06 * u
    elif mov == "afastar":
        d *= 0.97 + 0.06 * u
    elif mov not in ("fixa", "seguir"):
        y += sentido * 0.12 * (2 * u - 1)
    el = math.radians(i["el"])
    n, z = i["xc"] + i["lado"] * d * math.cos(el), i["z"] + d * math.sin(el)
    if i["eixo"]:
        return {"pos": (y, n, z), "mira": (y, i["xc"], i["z"]), "lente": i["lente"]}
    return {"pos": (n, y, z), "mira": (i["xc"], y, i["z"]), "lente": i["lente"]}


# ====================================================================== a cena aparada
def _aparar(bp: dict[str, Any], desl: float, i: dict[str, float], tampa: bool) -> dict[str, Any] | None:
    """As partes do blueprint (posto em `desl` no eixo do corte, sem giro) do lado de lá do corte; as caixas que o corte
    atravessa são aparadas e ganham a TAMPA pintada (a espessura). O piso vai até a beira ('xf'). No corte pela porta o
    teto sai e o alto das paredes é pintado."""
    k, lado = int(i["eixo"]), i["lado"]
    sem_teto = k == 1 and bp.get("id") == "comodo"
    mats = {m: dict(x) for m, x in (bp.get("materiais") or {}).items()}
    mats["corte"] = {"cor": COR_CORTE, "brilho": 0.05}
    out: list[dict[str, Any]] = []
    alto = max((float(q["pos"][2]) + float(q["tam"][2]) / 2 for q in bp["partes"] if str(q["id"]).startswith("parede")), default=0.0)
    for q in bp["partes"]:
        pid = str(q["id"])
        if sem_teto and pid == "teto":
            continue
        lim = (i["xf"] if pid.startswith("piso") else i["xc"]) - desl
        x = float((q.get("pos") or [0, 0, 0])[k])
        if q.get("forma") != "caixa" or q.get("pai") or any(abs(r) > 1e-6 for r in q.get("rot") or []):
            if lado * (x - lim) < 0:
                out.append(dict(q))
            continue
        hx = float(q["tam"][k]) / 2
        lo, hi = x - hx, x + hx
        if lado > 0:
            hi = min(hi, lim)
        else:
            lo = max(lo, lim)
        if hi - lo < 0.004:
            continue
        cortou = hi - lo < 2 * hx - 1e-6
        nova = {**q, "tam": list(q["tam"]), "pos": list(q["pos"])}
        nova["tam"][k], nova["pos"][k] = hi - lo, (lo + hi) / 2
        if cortou:
            nova.pop("arredondar", None)
        out.append(nova)
        if tampa and pid.startswith(("parede", "teto")):
            if cortou:
                tam, pos = [0.02, 0.02, float(q["tam"][2]) + 0.004], [0.0, 0.0, float(q["pos"][2])]
                tam[1 - k], pos[1 - k], pos[k] = float(q["tam"][1 - k]) + 0.01, float(q["pos"][1 - k]), lim + lado * 0.008
                out.append({"id": f"corte_{pid}", "forma": "caixa", "tam": tam, "pos": pos, "material": "corte"})
            z1 = float(q["pos"][2]) + float(q["tam"][2]) / 2
            if sem_teto and z1 > alto - 0.01:
                out.append({"id": f"alto_{pid}", "forma": "caixa", "tam": [nova["tam"][0] + 0.01, nova["tam"][1] + 0.01, 0.03],
                            "pos": [nova["pos"][0], nova["pos"][1], z1 + 0.01], "material": "corte"})
    if not out:
        return None
    ids = {q["id"] for q in out}
    return {**bp, "partes": out, "materiais": mats, "sem_sombra": [x for x in bp.get("sem_sombra") or [] if x in ids]}


def _terreno(v: Any, it: dict[str, Any], i: dict[str, float]) -> dict[str, Any]:
    """O chão de fora aparado no corte, a faixa fina de terra embaixo dele, a laje do piso do cômodo (com a espessura
    pintada) e a calçada que vem do corte até a câmera."""
    from .nucleo import cor_hex

    k, lado, xf, xc = int(i["eixo"]), i["lado"], i["xf"], i["xc"]
    centro = [float(x) for x in (it.get("centro") or (0.0, 0.0))[:2]]
    dims = [float(it["larg"]), float(it["prof"])]
    alt = float(it.get("alt", 2.8))
    grama = str((v.chao or {}).get("cor") or COR_GRAMA)
    E = 0.12
    cn, cs, ln, ls = centro[k], centro[1 - k], dims[k], dims[1 - k]  # n = o eixo do corte; s = ao longo dele
    s0, s1 = cs - ls / 2 - E, cs + ls / 2 + E

    def caixa(pid: str, n: float, s: float, z: float, tn: float, ts: float, tz: float, mat: str) -> dict[str, Any]:
        return {"id": pid, "forma": "caixa", "tam": [ts, tn, tz] if k else [tn, ts, tz], "pos": [s, n, z] if k else [n, s, z],
                "material": mat}

    partes = [
        caixa("chao", xf - lado * 22.5, cs, -0.03, 45.0, 90.0, 0.02, "grama"),
        caixa("terra", xf - lado * 0.05, cs, -0.04 - ESP_TERRA / 2, 0.1, 90.0, ESP_TERRA, "terra"),
        caixa("grama_corte", xf + lado * 0.002, cs, -0.05, 0.02, 90.0, 0.07, "grama"),
        caixa("laje_corte", xf + lado * 0.012, (s0 + s1) / 2, -ESP_PISO / 2, 0.02, s1 - s0, ESP_PISO, "corte"),
        caixa("calcada", xf + lado * 10.0, cs, -0.05 - ESP_TERRA, 20.0, 90.0, 0.02, "calcada0")]
    L = 0.8
    meio = round(i["y"] / L)
    for a in range(8):  # ladrilhos alternados: a calçada não é um bloco liso
        for b in range(-6, 7):
            if (a + b) % 2 == 0:
                partes.append(caixa(f"calcada{a}_{b + 6}", xf + lado * L * (a + 0.5), (meio + b) * L, -0.045 - ESP_TERRA, L - 0.03, L - 0.03,
                                    0.02, "calcada1"))
    sem = ["frente"]
    if k == 0:
        fundo = cn - lado * (ln / 2 + E)
        lar, mei = abs(xc - fundo), (xc + fundo) / 2
        partes += [caixa("frente", mei, s0 + E / 2, alt / 2, lar, E, alt, "parede"),
                   caixa("frente_corte", xc + lado * 0.008, s0 + E / 2, alt / 2, 0.02, E + 0.01, alt, "corte")]
        if it.get("teto", True):  # o teto do kit vai só até o começo das paredes: cobre também as pontas
            for nome, y in (("a", s0 + E / 2), ("b", s1 - E / 2)):
                partes.append(caixa(f"teto_ponta_{nome}", xc + lado * 0.008, y, alt + 0.04, 0.02, E + 0.01, 0.084, "corte"))
    return {"id": "terreno_corte", "partes": partes, "sem_sombra": [x for x in sem if k == 0],
            "materiais": {"grama": {"cor": cor_hex(grama), "brilho": 0.06}, "terra": {"cor": COR_TERRA, "brilho": 0.05},
                          "corte": {"cor": COR_CORTE, "brilho": 0.05},
                          "calcada0": {"cor": COR_CALCADA[1], "brilho": 0.05}, "calcada1": {"cor": COR_CALCADA[0], "brilho": 0.05},
                          "parede": {"cor": str(it.get("cor") or "#F3E3C3"), "brilho": 0.1}}}


def fracao_terra(v: Any, t: float) -> float:
    """Quanto do quadro é terra em t (altura da faixa, no meio do quadro)."""
    a, b, p = next(x for x in reversed(v.planos_resolvidos()) if x[0] <= t + 1e-9)
    if p.tipo != "corte_lateral":
        return 0.0
    i, cam = info(v, p, a, b), v.camera(t)
    ys = []
    for z in (-0.04, -0.04 - ESP_TERRA):
        q = (i["y"], i["xf"], z) if i["eixo"] else (i["xf"], i["y"], z)
        ys.append(M.clamp(C.projetar(cam, q)[1], -1.0, 1.0))
    return (ys[0] - ys[1]) / 2


def _kit(e: Any) -> bool:
    return ID_BASE <= int(e.id[1:]) < ID_BASE + 90


def aplicar(v: Any) -> None:
    """Prepara os planos "corte_lateral" (chamada sempre que os planos ou as câmeras mudam)."""
    from .nucleo import Ent, extensao_blueprint, normalizar_blueprint

    v.ents = [e for e in v.ents if not _kit(e)]
    v.mundo.pop("chao_oculto", None)
    for e in v.ents:
        if e.dados.pop("oculto", None):
            e._cache.clear()
    v.__dict__.pop("_corte_cache", None)
    planos = [(a, b, p) for a, b, p in v.planos_resolvidos() if p.tipo == "corte_lateral"]
    it = v.mundo.get("interior") or {}
    if not planos or "larg" not in it:
        return
    n = ID_BASE
    novos: list[Any] = []

    def por(nome: str, bp: dict[str, Any], pos: Any, a: float, b: float, modelo: Any = None) -> None:
        nonlocal n
        bp = normalizar_blueprint(bp, [])
        tam, centro = extensao_blueprint(bp)
        e = Ent(v, "objeto", nome, pos, 0.0, 1.0, tam, centro, {"blueprint": bp, "auto": True, "sem_evento": True}, cenario=True)
        v.ents.remove(e)
        e.id = f"e{n}"
        n += 1
        e.linha = None
        e.vis = [(-1.0, "aparecer", 0.0, "corte"), (0.0, "sumir", 0.0, "corte")] if a > 0 else []
        e.vis += [(a, "aparecer", 0.0, "corte"), (b, "sumir", 0.0, "corte")]
        if modelo is not None:  # a janela aberta, a cor e o brilho são os mesmos
            e.pivos, e.cores, e.brilhos = modelo.pivos, modelo.cores, modelo.brilhos
        novos.append(e)

    ocultos: dict[str, list[tuple[float, float]]] = {}
    for a, b, p in planos:
        i = info(v, p, a, b)
        k, xc, lado = int(i["eixo"]), i["xc"], i["lado"]
        tm = (a + b) / 2
        meus = {x._e.id for x in _sujeitos(p) if not x._e.cenario}
        por("terreno (corte)", _terreno(v, it, i), (0, 0, 0), a, b)
        for e in v.ents:
            if e.id in meus or e.destaque or int(e.id[1:]) > 9000 or not e.visivel(tm):
                continue
            bid = str((e.dados.get("blueprint") or {}).get("id") or "")
            if e.tipo == "objeto" and bid in ("comodo", *APARAVEIS) and abs(e.rotacao(tm)[2]) < 0.01:
                q = e.posicao(tm)
                bp = _aparar(e.dados["blueprint"], q[k], i, bid != "rua")
                ocultos.setdefault(e.id, []).append((a, b))
                if bp is not None:
                    por(f"{e.nome} (corte)", {**bp, "id": bid + "_corte"}, q, a, b, e)
                continue
            c, _h = e.caixa(tm)
            if lado * (c[k] - xc) > 0:
                ocultos.setdefault(e.id, []).append((a, b))
        v.mundo.setdefault("chao_oculto", []).append((a, b))
    for e in v.ents:
        if e.id in ocultos:
            e.dados["oculto"] = ocultos[e.id]
            e._cache.clear()
    v.ents += novos
