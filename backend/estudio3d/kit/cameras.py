"""E7.10.3 — aplica as câmeras que a busca (kit/enquadrar.py, só no escritório) achou. Este pedaço vai também ao
Blender (repositório público de render): Python puro, só com o núcleo do kit. A busca devolve uma lista de dicionários
{"plano", "alvo" (pedido|grupo|ve0|item:<id>[.<ponto>]), "azimute", "distancia", "elevacao", "lente"[, "tipo"]} que mora
na CENA ("cameras"); o ensaio, a prévia, a folha e o render aplicam a mesma lista depois de rodar o programa.

E7.10.4 — a mesma lista leva também (nada disto reescreve o programa; tudo entra no hash da cena):
- "translucida": {"ent", "partes"}: peças da frente do próprio objeto que ficam translúcidas só naquele plano;
- "corte": [ids e pontos] (E7.10.6) — o plano vira o corte do cômodo que passa pela porta (kit/corte.py);
- "divide": t (E7.10.6) — o plano comprido demais troca de câmera em t (kit/divide.py); sempre no fim da lista;
- "movimento": "fixa" — o movimento automático criava um alerta neste plano;
- "socorro": o PLANO DE SOCORRO (kit/socorro.py) — "efeito" (só sai o gráfico/efeito perdido), "a" (a câmera num
  participante só), "b" (o plano anterior continua), "c" (o plano seguinte começa mais cedo), "d" (geral do assunto).
  "ve" = quem fica no ve=; "dispensa" = quem saiu do plano; "tira" = gráficos ["tela", k] e efeitos ["ent", id] que
  perderam o alvo.
- "ajustes" (E7.10.5, sem plano): [["vento", id]] = o fluxo fino que a frase chama de ar vira v.vento; [["volta", id]] =
  a parede apagada com a câmera dentro volta a existir o vídeo todo; [["engrossa", id, fator]] = o fluxo ou o vento mais grosso;
  [["estica", id, t0, t1]] = o ar que já existe no vídeo também aparece de t0 a t1; [["abre", id, peça, t]] = a janela ou a
  porta do cômodo abre em t (o ar passava por ela fechada); [["brisa", pontos, cor, t0, t1]] = ar novo atrás do assunto de
  um plano que fala de ar e não tinha nenhum.
Os índices de plano são sempre os do PROGRAMA (antes do socorro)."""

from __future__ import annotations

from typing import Any

from .nucleo import Ancora, Coisa, Grupo, Video


def _item(video: Any, ref: str) -> Any:
    """'e012' → a coisa; 'e012.cabeca' → o ponto dela."""
    eid, _, ponto = ref.partition(".")
    h = video._handles[eid]
    return Ancora(h._e, ponto) if ponto else h


def ref_item(x: Any) -> str:
    return f"{x._e.id}.{x.nome}" if isinstance(x, Ancora) else x._e.id


def _resolver_alvo(p: Any, qual: str, video: Any = None) -> Any:
    if qual.startswith("item:") and video is not None:
        return _item(video, qual[5:])
    if qual.startswith("inteiros:"):  # E7.10.6: as coisas inteiras (a abertura com a pessoa e o objeto)
        itens = [video._handles[e] for e in qual[9:].split(",")]
        return Grupo(itens) if len(itens) > 1 else itens[0]
    base = (p.pedido or {}).get("alvo", p.alvo)
    ve = [x for x in p.ve or [] if isinstance(x, (Coisa, Ancora))]
    if qual == "grupo":
        itens = []
        for x in ([base] if isinstance(base, (Coisa, Ancora)) else list(base.itens) if isinstance(base, Grupo) else []) + ve:
            if not any(x is y for y in itens):
                itens.append(x)
        return Grupo(itens) if len(itens) > 1 else (itens[0] if itens else base)
    if qual == "ve0":
        return ve[0] if ve else base
    return base


def _snapshot(p: Any) -> dict[str, Any]:
    return {"alvo": p.alvo, "angulo": p.angulo, "distancia": p.distancia, "elevacao": p.elevacao, "lente": p.lente,
            "tipo": p.tipo, "az_abs": p.az_abs, "kit_cam": p.kit_cam}


def _restaurar(p: Any, s: dict[str, Any]) -> None:
    p.alvo, p.angulo, p.distancia, p.elevacao, p.lente = s["alvo"], s["angulo"], s["distancia"], s["elevacao"], s["lente"]
    p.tipo, p.az_abs, p.kit_cam = s["tipo"], s["az_abs"], s["kit_cam"]


def _por(p: Any, c: dict[str, Any], video: Any = None) -> None:
    if p.pedido is None:
        p.pedido = _snapshot(p)
    p.alvo = _resolver_alvo(p, str(c.get("alvo") or "pedido"), video)
    p.angulo = float(c["azimute"])
    p.az_abs = True
    p.distancia = float(c["distancia"])
    p.elevacao = float(c["elevacao"])
    p.lente = float(c["lente"])
    p.tipo = str(c.get("tipo") or (p.pedido or {}).get("tipo") or p.tipo)
    p.kit_cam = dict(c)


def dividir(p: Any, t: float) -> Any:
    """A cópia do plano que começa em t (a câmera dela vem depois)."""
    import copy

    q = copy.copy(p)
    q.t0, q.kit_cam, q.auto, q.partido, q.translucida = t, None, True, True, None
    q.de = None
    return q


def _cortar(v: Video, p: Any, c: dict[str, Any]) -> None:
    """E7.10.6: o plano vira o corte do cômodo que passa pela porta, com os itens de c["corte"] no ve=."""
    if p.pedido is None:
        p.pedido = _snapshot(p)
    p.ve = [_item(v, r) for r in c["corte"]]
    p.alvo = Grupo(p.ve) if len(p.ve) > 1 else p.ve[0]
    p.dispensa = p.dispensa | frozenset(str(x) for x in c.get("dispensa") or [])
    p.tipo, p.angulo, p.az_abs = "corte_lateral", 0.0, False
    p.distancia = p.elevacao = p.lente = None
    p.translucida = None
    p.kit_cam = dict(c)


def _tirar(v: Video, tira: list[Any], a: float, b: float) -> None:
    """Gráficos e efeitos que perderam o alvo no plano [a, b): saem dele (e continuam fora dele, se passavam dele)."""
    telas0 = v._telas0
    for tipo, ref in tira:
        if tipo == "tela":
            s = telas0[int(ref)] if 0 <= int(ref) < len(telas0) else None
            if s is None or not any(s is x for x in v.telas):
                continue
            if a - s["t0"] > 0.8:
                s["t1"] = a
            elif s["t1"] - b > 0.8:
                s["t0"] = b
            else:
                v.telas = [x for x in v.telas if x is not s]
        else:
            e = next((x for x in v.ents if x.id == ref), None)
            if e is None:
                continue
            fim = max([x[0] for x in e.vis if x[1] == "sumir"] or [v.duracao])
            ini = min([x[0] for x in e.vis if x[1] == "aparecer"] or [0.0])
            if a - ini > 0.4:
                e.vis = [x for x in e.vis if x[0] < a] + [(a, "sumir", 0.0, "corte")]
            elif min(fim, v.duracao) - b > 0.8:
                e.vis = [(b, "aparecer", x[2], x[3]) if x[1] == "aparecer" and x[0] < b else x for x in e.vis]
            else:
                e.vis = [(0.0, "aparecer", 0.0, "corte"), (0.0, "sumir", 0.0, "corte")]
                e.dados["tirado"] = True


def ajustar(v: Video, ajustes: list[Any]) -> None:
    """Os consertos do socorro que valem para o vídeo todo (E7.10.5)."""
    for a in ajustes:
        if a[0] == "brisa":
            from .vento import brisa

            brisa(v, a[1], str(a[2]), float(a[3]), float(a[4]))
            continue
        if a[0] == "tira_tela":  # gráfico sem motivo / círculo que não dá para desenhar (índice nas telas do programa)
            i = int(a[1])
            if 0 <= i < len(v._telas0):
                v.telas = [x for x in v.telas if x is not v._telas0[i]]
            continue
        e = next((x for x in v.ents if x.id == str(a[1])), None)
        if e is None:
            continue
        if a[0] == "vento" and e.tipo == "fluxo":
            from .vento import virar_vento

            virar_vento(e)
        elif a[0] == "volta":
            e.vis = []
        elif a[0] == "tira":
            e.vis = [(0.0, "aparecer", 0.0, "corte"), (0.0, "sumir", 0.0, "corte")]
            e.dados = {**e.dados, "tirado": True}
        elif a[0] == "gesto" and e.tipo == "personagem":  # apertava o ar: aponta para o botão, de longe
            e.dados = {**e.dados, "anims": [(x, y, "apontar" if n == "mexer" and abs(x - float(a[2])) < 0.3 else n)
                                            for x, y, n in e.dados.get("anims", [])]}
        elif a[0] == "engrossa" and e.tipo == "fluxo":
            e.dados["tamanho"] = min(1.0, e.dados["tamanho"] * min(2.5, float(a[2])))
        elif a[0] == "engrossa" and e.tipo == "vento":
            e.dados = {**e.dados, "largura": min(1.0, e.dados["largura"] * min(2.5, float(a[2]))), "n": 5}
        elif a[0] == "estica":
            e.vis = sorted([*e.vis, (float(a[2]), "aparecer", 0.25, "fade"), (float(a[3]), "sumir", 0.2, "fade")])
        elif a[0] == "abre" and e.id in v._handles:
            v._handles[e.id].abrir(str(a[2]), em=float(a[3]), dur=0.4)
        e._cache.clear()


def _aplicar_item(v: Video, objs: list[Any], c: dict[str, Any]) -> None:
    """Um item da lista ``cameras`` no vídeo. ``objs`` = os planos do programa (índice → Plano)."""
    if c.get("ajustes"):
        ajustar(v, c["ajustes"])
        return
    try:
        i = int(c.get("plano", -1))
    except (TypeError, ValueError):
        return
    if not 0 <= i < len(objs):
        return
    p = objs[i]
    modo = str(c.get("socorro") or "")
    agora = v.planos_resolvidos()
    k = next((n for n, x in enumerate(agora) if x[2] is p), None)
    if modo and k is None:
        return
    if modo in ("b", "c"):
        a, b, _p = agora[k]
        if modo == "b" and k > 0 and p in v.planos:
            v.planos.remove(p)
        elif modo == "c" and k + 1 < len(agora):
            agora[k + 1][2].t0 = p.t0
            if p in v.planos:
                v.planos.remove(p)
        else:
            return
        agora[k - 1 if modo == "b" else k + 1][2].socorro = modo
        _tirar(v, c.get("tira") or [], a, b)
        return
    if modo:
        p.socorro = modo
        if c.get("ve"):
            p.ve = [_item(v, r) for r in c["ve"]]
        p.dispensa = frozenset(str(x) for x in c.get("dispensa") or [])
        _tirar(v, c.get("tira") or [], agora[k][0], agora[k][1])
    if c.get("divide") is not None:  # E7.10.6: plano comprido: a partir deste instante, outra câmera do mesmo assunto
        q = dividir(p, float(c["divide"]))
        v.planos.insert(1 + max((n for n, x in enumerate(v.planos) if x.t0 <= q.t0), default=-1), q)
        _por(q, c, v)
        if c.get("movimento"):
            q.movimento = str(c["movimento"])
        return
    if c.get("corte"):
        _cortar(v, p, c)
    elif "azimute" in c:
        _por(p, c, v)
    if c.get("translucida"):
        p.translucida = (str(c["translucida"]["ent"]), frozenset(str(x) for x in c["translucida"]["partes"]))
    elif modo in ("a", "d"):
        p.translucida = None
    if c.get("movimento"):
        p.movimento = str(c["movimento"])


def aplicar(v: Video, cameras: list[dict[str, Any]]) -> None:
    """Aplica as câmeras da busca e os planos de socorro (índices de v.planos_resolvidos() do programa)."""
    objs = [p for _a, _b, p in v.planos_resolvidos()]
    v._telas0 = list(v.telas)
    for c in cameras:
        if isinstance(c, dict):
            _aplicar_item(v, objs, c)
    from .vida import desempatar_movimentos

    desempatar_movimentos(v)
    v.cameras = [dict(c) for c in cameras]


# ====================================================================== a parede que fecha o lado aberto (E7.10.4)
def camera_no_volume(it: dict[str, Any], pos: Any, folga: float = 0.0) -> bool:
    """A câmera está dentro do volume do cômodo (largura, profundidade E altura)?"""
    cx, cy = (float(x) for x in (it.get("centro") or (0.0, 0.0))[:2])
    lg, pf = float(it["larg"]) / 2 - folga, float(it["prof"]) / 2 - folga
    return abs(pos[0] - cx) <= lg and abs(pos[1] - cy) <= pf and pos[2] <= float(it.get("alt", 2.8)) - folga


ALONGA_MAX = 7.0
"""Até quantos metros na frente do cômodo o kit continua piso, paredes e teto (a câmera que não coube dentro)."""


def camera_no_prolongamento(it: dict[str, Any], pos: Any, folga: float = 0.05) -> bool:
    """A câmera está do lado de FORA, na frente do lado aberto, mas entre as linhas das paredes e abaixo do teto: dá
    para continuar o cômodo até ela (ver parede_da_frente)."""
    if "larg" not in it or not {"esquerda", "direita"} <= set(it.get("paredes") or ()):
        return False
    cx, cy = (float(x) for x in (it.get("centro") or (0.0, 0.0))[:2])
    y0 = cy - float(it["prof"]) / 2
    return (abs(pos[0] - cx) <= float(it["larg"]) / 2 - folga and y0 - ALONGA_MAX + 0.5 <= pos[1] < y0 + 0.05
            and pos[2] <= float(it.get("alt", 2.8)) - folga)


ID_PAREDE = "e9999"
ID_ALONGA = "e9998"


def parede_da_frente(v: Video) -> None:
    """O cômodo do kit é aberto em -Y (a câmera entra por ali). O kit fecha esse lado, só nos planos que precisam:
    - câmera DENTRO do cômodo: uma parede no lado aberto (senão o fundo do quadro era o gramado e o céu); nos outros
      planos — a câmera atrás dela — a parede some;
    - câmera FORA, na frente do lado aberto (não coube dentro): piso, paredes laterais e teto continuam até passar da
      câmera (senão se via a ponta das paredes, o gramado e o cinza de fora).
    Chamada depois de aplicar as câmeras."""
    from . import corte
    from .construtores import parede_frente, prolongamento
    from .nucleo import Ent, extensao_blueprint, normalizar_blueprint

    corte.aplicar(v)  # E7.10.5: os planos de corte lateral
    v.ents = [e for e in v.ents if e.id not in (ID_PAREDE, ID_ALONGA)]
    it = v.mundo.get("interior") or {}
    if "larg" not in it:
        return
    cx, cy = (float(x) for x in (it.get("centro") or (0.0, 0.0))[:2])
    y0 = cy - float(it["prof"]) / 2
    alt, cor = float(it.get("alt", 2.8)), str(it.get("cor") or "#F3E3C3")
    vis: dict[str, list[tuple[float, str, float, str]]] = {k: [(-1.0, "aparecer", 0.0, "corte"), (0.0, "sumir", 0.0, "corte")]
                                                           for k in (ID_PAREDE, ID_ALONGA)}
    ligada = {ID_PAREDE: False, ID_ALONGA: False}
    fundo = 0.0
    for a, b, p in v.planos_resolvidos():
        d = b - a
        cams = [v.camera(t) for t in (a, a + d / 4, a + d / 2, a + 3 * d / 4, b - min(0.04, d / 4))]
        quer = {ID_PAREDE: False, ID_ALONGA: False}
        if p.tipo not in ("pov", "corte_lateral") and all(c["mira"][1] > y0 for c in cams):
            # dentro no meio do plano e sempre do lado de cá da parede (o movimento pode encostar a câmera noutro lado)
            quer[ID_PAREDE] = camera_no_volume(it, cams[2]["pos"], 0.03) and all(c["pos"][1] > y0 + 0.03 for c in cams)
            quer[ID_ALONGA] = not quer[ID_PAREDE] and all(
                camera_no_volume(it, c["pos"], 0.03) or camera_no_prolongamento(it, c["pos"], 0.03) for c in cams)
            if quer[ID_ALONGA]:
                fundo = max(fundo, y0 - min(c["pos"][1] for c in cams) + 0.5)
        for k, q in quer.items():
            if q != ligada[k]:
                vis[k].append((a, "aparecer" if q else "sumir", 0.0, "corte"))
                ligada[k] = q
    for k, nome in ((ID_PAREDE, "parede da frente"), (ID_ALONGA, "cômodo (continuação)")):
        if len(vis[k]) == 2:
            continue
        if k == ID_PAREDE:
            bruto, pos = parede_frente(float(it["larg"]), alt, cor), (cx, y0 - 0.06, 0.0)
        else:
            bruto = prolongamento(float(it["larg"]), float(it["prof"]), alt, cor, str(it.get("piso1") or "#E9E4DA"),
                                  str(it.get("piso2") or "#C9C2B4"), fundo, bool(it.get("teto", True)))
            pos = (cx, cy, 0.0)
        bp = normalizar_blueprint(bruto, [])
        tam, centro = extensao_blueprint(bp)
        e = Ent(v, "objeto", nome, pos, 0.0, 1.0, tam, centro, {"blueprint": bp, "auto": True}, cenario=True)
        e.id = k
        e.linha = None
        e.vis = vis[k]
        e.dados["sem_evento"] = True
