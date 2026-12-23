"""Roda DENTRO do Blender (headless): `blender -b --factory-startup -P cena_blender.py -- job.json saida/`.

Lê um trabalho declarativo (JSON gerado por estudio3d.cena, validado em Python) com uma lista de CENAS — uma por plano
do vídeo — e renderiza cada uma num MP4 (ou num PNG, para prévias). Nenhum código vem do trabalho: só números, cores
e ids de modelos do manifesto (assets/3d/manifesto.json, conferidos por SHA-256 antes de importar).

Personagem = modelo base do pacote (Kenney Mini Characters, CC0) + parâmetros:
- cores por papel (pele, cabelo, camisa, calça, sapato): cada polígono é classificado pela cor original do atlas
  e pelo osso dominante (cabeça, tronco, braço, perna) e recebe o material do papel;
- rosto próprio (olhos, sobrancelhas, boca, lágrimas) no lugar do rosto pintado do pacote: as expressões trocam a
  forma das peças; piscar e boca animada por keyframes;
- acessórios (óculos do pacote, crachá com cordão, boné, lanterna com luz spot);
- animações prontas do pacote (idle, walk, sprint, sit, interact, holding…) em faixas NLA, com ajustes procedurais
  por cima (olhar em volta, mão na boca, recuar, digitar).

Imprime o progresso em linhas `@@ {json}` (o lado Python lê)."""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mundo_blender as MB  # noqa: E402  (E7.7a: mundo 3D de dia, blueprints, mascote, efeitos)

FPS_PACOTE = 24.0
"""As animações do pacote foram feitas a 24 fps (o glTF importa nesse ritmo)."""


def emitir(**d) -> None:
    sys.stdout.write("@@ " + json.dumps(d, ensure_ascii=False) + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------ utilidades
def limpar() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def cor4(c, a: float = 1.0):
    return (float(c[0]), float(c[1]), float(c[2]), a)


def material(nome: str, cor, *, rugosidade: float = 0.75, emissao=None, forca: float = 0.0, metal: float = 0.0):
    m = bpy.data.materials.new(nome)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = cor4(cor)
    bsdf.inputs["Roughness"].default_value = rugosidade
    bsdf.inputs["Metallic"].default_value = metal
    if emissao is not None:
        bsdf.inputs["Emission Color"].default_value = cor4(emissao)
        bsdf.inputs["Emission Strength"].default_value = forca
    return m


def _objeto_malha(nome: str, verts, faces, mat):
    """Malha criada direto dos dados (sem bpy.ops: operadores mexem na seleção e aplicavam escala no personagem)."""
    me = bpy.data.meshes.new(nome)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    o = bpy.data.objects.new(nome, me)
    bpy.context.scene.collection.objects.link(o)
    if mat is not None:
        me.materials.append(mat)
    return o


def cubo(nome: str, tam, pos, mat, pai=None):
    x, y, z = (float(t) / 2 for t in tam)
    verts = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    o = _objeto_malha(nome, verts, faces, mat)
    o.location = pos
    if pai is not None:
        o.parent = pai
    return o


def plano(nome: str, tam_x: float, tam_y: float, pos, mat):
    x, y = tam_x / 2, tam_y / 2
    o = _objeto_malha(nome, [(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [(0, 1, 2, 3)], mat)
    o.location = pos
    return o


def cilindro(nome: str, raio: float, comp: float, pos, mat, lados: int = 10):
    """Cilindro ao longo do eixo Y (a lanterna aponta para -Y)."""
    verts = []
    for yy in (-comp / 2, comp / 2):
        for i in range(lados):
            a = 2 * math.pi * i / lados
            verts.append((raio * math.cos(a), yy, raio * math.sin(a)))
    faces = [tuple(range(lados))[::-1], tuple(range(lados, 2 * lados))]
    faces += [(i, (i + 1) % lados, lados + (i + 1) % lados, lados + i) for i in range(lados)]
    o = _objeto_malha(nome, verts, faces, mat)
    o.location = pos
    return o


def placa(nome: str, pts, mat, pos=(0.0, 0.0, 0.0), espessura: float = 0.0):
    """Forma plana (polígono no plano XZ, virada para -Y = para a câmera do rosto); com espessura vira um prisma."""
    n = len(pts)
    if espessura <= 0:
        verts = [(x, 0.0, z) for x, z in pts]
        o = _objeto_malha(nome, verts, [tuple(range(n))[::-1]], mat)
    else:
        verts = [(x, -espessura / 2, z) for x, z in pts] + [(x, espessura / 2, z) for x, z in pts]
        faces = [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
        faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        o = _objeto_malha(nome, verts, faces, mat)
    o.location = pos
    return o


def elipse_pts(rx: float, rz: float, n: int = 16, cx: float = 0.0, cz: float = 0.0):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cz + rz * math.sin(2 * math.pi * i / n)) for i in range(n)]


def arco_pts(rx: float, curva: float, grossura: float, n: int = 10):
    """Faixa em arco (sorriso: curva > 0; tristeza: curva < 0). Pontos de -rx a rx."""
    cima, baixo = [], []
    for i in range(n + 1):
        u = -1 + 2 * i / n
        z = -curva * (1 - u * u)
        cima.append((u * rx, z + grossura / 2))
        baixo.append((u * rx, z - grossura / 2))
    return cima + baixo[::-1]


# Bocas (E7.2): forma por expressão, em unidades da altura da cabeça. Cada forma = [(pontos, material)].
def formas_boca() -> dict:
    lin = [(-0.08, -0.012), (0.08, -0.012), (0.08, 0.012), (-0.08, 0.012)]
    return {
        "neutro": [(lin, "boca")],
        "fechada": [([(-0.06, -0.011), (0.06, -0.011), (0.06, 0.011), (-0.06, 0.011)], "boca")],
        "fala_a": [(elipse_pts(0.065, 0.045), "boca_dentro"), (elipse_pts(0.05, 0.012, 10, 0, 0.028), "dente")],
        "fala_o": [(elipse_pts(0.04, 0.055), "boca_dentro")],
        "desconfiado": [([(-0.08, -0.02), (0.07, 0.012), (0.07, 0.034), (-0.08, 0.002)], "boca")],
        "assustado": [(elipse_pts(0.038, 0.05), "boca_dentro")],
        "aterrorizado": [(elipse_pts(0.06, 0.11), "boca_dentro"), (elipse_pts(0.05, 0.014, 10, 0, 0.088), "dente"),
                         (elipse_pts(0.035, 0.02, 10, 0, -0.08), "lingua")],
        "chorando": [(arco_pts(0.075, -0.035, 0.024), "boca")],
        "aliviado": [(arco_pts(0.08, 0.035, 0.024), "boca")],
        "gritando": [(elipse_pts(0.085, 0.12), "boca_dentro"), (elipse_pts(0.07, 0.016, 12, 0, 0.098), "dente"),
                     (elipse_pts(0.05, 0.026, 10, 0, -0.085), "lingua")],
        "falando": [(elipse_pts(0.065, 0.045), "boca_dentro")],
        # E7.7a: expressões do elenco do mundo 3D (de dia, comédia)
        "feliz": [(arco_pts(0.1, 0.05, 0.03), "boca")],
        "rindo": [([(-0.1, 0.02)] + [(0.1 * math.cos(math.pi + math.pi * k / 10), 0.02 + 0.1 * math.sin(math.pi + math.pi * k / 10))
                                     for k in range(1, 10)] + [(0.1, 0.02)], "boca_dentro"),
                  (elipse_pts(0.075, 0.014, 10, 0, 0.008), "dente"), (elipse_pts(0.04, 0.02, 10, 0, -0.05), "lingua")],
        "surpreso": [(elipse_pts(0.045, 0.06), "boca_dentro")],
        "bravo": [(arco_pts(0.075, -0.025, 0.026), "boca")],
        "confuso": [([(-0.07, -0.025), (0.07, 0.008), (0.07, 0.032), (-0.07, -0.001)], "boca")],
    }


def cone_visivel(luz_obj, comprimento: float, angulo_graus: float, cor, forca: float = 1.6, lados: int = 18):
    """Cone (aberto) preso à luz spot, só como geometria de referência: ápice no 0, base em z=-1 (escala = alcance)."""
    r = math.tan(math.radians(angulo_graus) / 2) * 0.92
    verts = [(0.0, 0.0, 0.0)] + [(r * math.cos(2 * math.pi * i / lados), r * math.sin(2 * math.pi * i / lados), -1.0)
                                  for i in range(lados)]
    faces = [(0, 1 + (i + 1) % lados, 1 + i) for i in range(lados)]
    o = _objeto_malha(f"facho_{luz_obj.name}", verts, faces, None)
    o.parent = luz_obj
    o.scale = (comprimento, comprimento, comprimento)
    o.visible_shadow = False
    # E7.2: transparência no EEVEE por CPU custava ~0,7 s POR QUADRO (medido). O facho não é renderizado aqui: o
    # Blender só exporta onde ele está na tela (ápice, base, raio) e o motor 2D o desenha por cima do quadro 3D.
    o.hide_render = True
    o["facho"] = {"cor": [float(c) for c in cor][:3], "forca": float(forca), "raio": r}
    return o


def exportar_fachos(cena: dict, destino: Path) -> int:
    """Posição de cada facho na tela, quadro a quadro → <cena>_fachos.json (lido pelo motor 2D)."""
    from bpy_extras.object_utils import world_to_camera_view

    sc = bpy.context.scene
    cam = sc.camera
    fachos = [o for o in sc.objects if o.name.startswith("facho_") and "facho" in o]
    if not fachos or cam is None or cena.get("previa"):
        return 0
    quadros = []
    for f in range(sc.frame_start, sc.frame_end + 1):
        sc.frame_set(f)
        linha = []
        for o in fachos:
            mw = o.matrix_world
            r = float(o["facho"]["raio"])
            pts = [world_to_camera_view(sc, cam, mw @ Vector(v)) for v in ((0, 0, 0), (0, 0, -1), (r, 0, -1), (0, r, -1))]
            (ax, ay, az), (bx, by, bz), (rx, ry, _), (sx, sy, _) = pts
            raio = max(math.hypot(rx - bx, (ry - by) * 16 / 9), math.hypot(sx - bx, (sy - by) * 16 / 9))
            linha.append([round(ax, 4), round(1 - ay, 4), round(az, 3), round(bx, 4), round(1 - by, 4), round(bz, 3),
                          round(raio, 4)])
        quadros.append(linha)
    dados = {"fps": sc.render.fps, "fachos": [o["facho"].to_dict() for o in fachos], "quadros": quadros}
    destino.with_name(f"{cena['id']}_fachos.json").write_text(json.dumps(dados), encoding="utf-8")
    sc.frame_set(sc.frame_start)
    return len(fachos)


def _slot(strip, act) -> None:
    """Blender 4.4+: a faixa NLA só anima com o slot da ação definido."""
    slots = getattr(act, "slots", None)
    if slots and hasattr(strip, "action_slot") and strip.action_slot is None:
        strip.action_slot = slots[0]


class Assets:
    """Modelos do manifesto, conferidos por SHA-256 uma vez por execução."""

    def __init__(self, raiz: Path) -> None:
        self.raiz = raiz
        self.man = json.loads((raiz / "manifesto.json").read_text(encoding="utf-8"))
        self.ok: set[str] = set()

    def caminho(self, mid: str) -> tuple[Path, float]:
        m = self.man["modelos"].get(mid)
        if m is None:
            raise KeyError(f"modelo desconhecido: {mid}")
        p = self.raiz / m["arquivo"]
        if mid not in self.ok:
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h != m["sha256"]:
                raise ValueError(f"checksum diferente para {mid}")
            self.ok.add(mid)
        return p, float(self.man["pacotes"][m["pacote"]]["escala"])

    def importar(self, mid: str):
        """Importa o glTF; devolve (objeto raiz, objetos importados)."""
        p, escala = self.caminho(mid)
        antes = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(p), merge_vertices=False)
        novos = [o for o in bpy.data.objects if o not in antes]
        for o in list(novos):
            if o.name.startswith("Icosphere"):  # sobra de modelagem em alguns arquivos
                novos.remove(o)
                bpy.data.objects.remove(o, do_unlink=True)
        raizes = [o for o in novos if o.parent is None or o.parent not in novos]
        if len(raizes) == 1:
            raiz = raizes[0]
        else:
            raiz = bpy.data.objects.new(f"{mid}_raiz", None)
            bpy.context.scene.collection.objects.link(raiz)
            for o in raizes:
                o.parent = raiz
        raiz.scale = tuple(v * escala for v in raiz.scale)
        if raiz.rotation_mode != "XYZ":  # o glTF importa em quatérnio: as rotações em Euler seriam ignoradas
            e = raiz.matrix_basis.to_euler("XYZ")
            raiz.rotation_mode = "XYZ"
            raiz.rotation_euler = e
        for o in novos:
            o.select_set(False)
        return raiz, novos


# ------------------------------------------------------------------ personagem
PAPEIS = ("pele", "cabelo", "camisa", "camisa2", "calca", "calca2", "sapato")


def _componentes(me, polys: list[int]) -> list[list[int]]:
    """Componentes conexas (por vértice compartilhado) de um conjunto de polígonos."""
    por_vert: dict[int, list[int]] = {}
    for pi in polys:
        for v in me.polygons[pi].vertices:
            por_vert.setdefault(v, []).append(pi)
    vistos: set[int] = set()
    comps = []
    for pi in polys:
        if pi in vistos:
            continue
        pilha, comp = [pi], []
        vistos.add(pi)
        while pilha:
            q = pilha.pop()
            comp.append(q)
            for v in me.polygons[q].vertices:
                for r in por_vert[v]:
                    if r not in vistos:
                        vistos.add(r)
                        pilha.append(r)
        comps.append(comp)
    return comps


def _swatch(img_px, w, h, u, v) -> tuple[int, int, tuple[float, float, float]]:
    col = min(15, max(0, int(u * 16)))
    lin = min(3, max(0, int((1 - v) * 4)))
    x = int((col + 0.5) / 16 * w)
    y = int(v * h)
    i = (min(h - 1, max(0, y)) * w + x) * 4
    return lin, col, (img_px[i], img_px[i + 1], img_px[i + 2])


def _escuro(c) -> bool:
    return sum(c) / 3 < 0.33


class Personagem:
    def __init__(self, assets: Assets, d: dict, fps: int, n_frames: int) -> None:
        self.d = d
        self.fps = fps
        self.n = n_frames
        self.raiz, objs = assets.importar(d["base"])
        self.arm = next(o for o in objs if o.type == "ARMATURE")
        self.malhas = [o for o in objs if o.type == "MESH"]
        esc = float(d.get("escala", 1.0))
        larg = float(d.get("largura", 1.0))
        s = self.raiz.scale[0]
        self.raiz.scale = (s * esc * larg, s * esc * larg, s * esc)
        self.altura = float(d.get("altura", 1.675)) * esc
        self.rosto_info: dict = {}
        if self.arm.animation_data:
            self.arm.animation_data.action = None  # pose de descanso enquanto monta rosto e acessórios
        self.arm.data.pose_position = "REST"
        self._recolorir()
        self._rosto()
        self._acessorios()
        self.arm.data.pose_position = "POSE"
        self._animar()
        self._trajeto()

    # ---------------------------------------------------------------- cores
    def _recolorir(self) -> None:
        """Classifica cada polígono por papel (pele, cabelo, camisa, calça, sapato) e troca o material.

        Pele = cor das MÃOS (pontas dos braços na pose T); cabeça: o que não é pele é cabelo, e as peças escuras
        pequenas da frente (olhos e boca pintados do pacote) saem — o rosto é nosso (expressões)."""
        bpy.context.view_layer.update()  # matrix_world com a escala nova (limiares em metros)
        cores = self.d.get("cores", {})
        mats = {p: material(f"{self.d['id']}_{p}", cores.get(p, (0.5, 0.5, 0.5)),
                            rugosidade=0.55 if p == "cabelo" else 0.8) for p in PAPEIS}
        img = bpy.data.images.get("colormap") or (bpy.data.images[0] if bpy.data.images else None)
        px = img.pixels[:] if img else None
        w, h = (img.size[0], img.size[1]) if img else (1, 1)
        dados = {}
        for o in self.malhas:
            me = o.data
            uv = me.uv_layers.active.data if me.uv_layers.active else None
            grupos = {g.index: g.name for g in o.vertex_groups}
            info = []
            for poly in me.polygons:
                u = sum(uv[li].uv[0] for li in poly.loop_indices) / poly.loop_total if uv else 0.5
                v = sum(uv[li].uv[1] for li in poly.loop_indices) / poly.loop_total if uv else 0.5
                lin, col, c = _swatch(px, w, h, u, v) if px else (0, 0, (0.5, 0.5, 0.5))
                pesos: dict[str, float] = {}
                for vi in poly.vertices:
                    for g in me.vertices[vi].groups:
                        n = grupos.get(g.group, "-")
                        pesos[n] = pesos.get(n, 0) + g.weight
                grupo = max(pesos, key=pesos.get) if pesos else "torso"
                cen = sum((o.matrix_world @ me.vertices[vi].co for vi in poly.vertices), Vector()) / len(poly.vertices)
                info.append((poly.index, (lin, col), c, grupo, cen))
            dados[o.name] = info
        todos = [x for info in dados.values() for x in info]
        braco = [x for x in todos if x[3].startswith("arm")]
        sw_pele = None
        if braco:
            xmax = max(abs(x[4].x) for x in braco)
            maos: dict = {}
            for x in braco:
                if abs(x[4].x) > 0.82 * xmax:
                    maos[x[1]] = maos.get(x[1], 0) + 1
            sw_pele = max(maos, key=maos.get) if maos else None
        zmin = min((x[4].z for x in todos), default=0.0)
        por: dict = {}
        for _pi, sw, _c, g, _z in todos:
            if sw != sw_pele and g != "head":
                k = ("perna" if g.startswith("leg") else "tronco", sw)
                por[k] = por.get(k, 0) + 1
        principal = {}
        for parte in ("tronco", "perna"):
            cands = {sw: n for (pp, sw), n in por.items() if pp == parte}
            principal[parte] = max(cands, key=cands.get) if cands else None
        for o in self.malhas:
            me = o.data
            info = dados[o.name]
            me.materials.clear()
            for p in PAPEIS:
                me.materials.append(mats[p])
            idx = {p: i for i, p in enumerate(PAPEIS)}
            remover: list[int] = []
            cab_nao_pele = [x[0] for x in info if x[3] == "head" and x[1] != sw_pele]
            cab_vs = [o.matrix_world @ me.vertices[vi].co for x in info if x[3] == "head"
                      for vi in me.polygons[x[0]].vertices]
            pele_vs = [o.matrix_world @ me.vertices[vi].co for x in info if x[3] == "head" and x[1] == sw_pele
                       for vi in me.polygons[x[0]].vertices]
            if cab_nao_pele and cab_vs and pele_vs:
                frente = min(q.y for q in pele_vs)  # plano do rosto (franja/coque podem ficar mais à frente)
                prof = max(q.y for q in cab_vs) - frente
                larg = max(q.x for q in cab_vs) - min(q.x for q in cab_vs)
                comps = _componentes(me, cab_nao_pele)
                for comp in comps:
                    vs = [o.matrix_world @ me.vertices[vi].co for pi in comp for vi in me.polygons[pi].vertices]
                    dx = max(q.x for q in vs) - min(q.x for q in vs)
                    dz = max(q.z for q in vs) - min(q.z for q in vs)
                    na_frente = max(q.y for q in vs) < frente + 0.05 * prof and min(q.y for q in vs) > frente - 0.05 * prof
                    if na_frente and max(dx, dz) < 0.42 * larg:
                        remover += comp  # olho/boca/bochecha pintados do pacote
                        lum = sum(sum(x[2]) / 3 for x in info if x[0] in set(comp)) / len(comp)
                        self.rosto_info.setdefault("pecas", []).append(
                            (sum(q.x for q in vs) / len(vs), min(q.y for q in vs), sum(q.z for q in vs) / len(vs), dx, dz,
                             lum))
            for pi, sw, _c, g, cen in info:
                if g == "head":
                    papel = "pele" if sw == sw_pele else "cabelo"
                elif sw == sw_pele:
                    papel = "pele"
                elif g.startswith("leg"):
                    if cen.z - zmin < 0.06 * self.altura:
                        papel = "sapato"
                    else:
                        papel = "calca" if sw == principal["perna"] else "calca2"
                else:
                    papel = "camisa" if sw == principal["tronco"] else "camisa2"
                me.polygons[pi].material_index = idx[papel]
            if remover:
                import bmesh

                bm = bmesh.new()
                bm.from_mesh(me)
                bm.faces.ensure_lookup_table()
                bmesh.ops.delete(bm, geom=[bm.faces[i] for i in sorted(set(remover))], context="FACES")
                bm.to_mesh(me)
                bm.free()
            for poly in me.polygons:
                poly.use_smooth = False

    # ---------------------------------------------------------------- rosto
    def _rosto(self) -> None:
        pecas = sorted(self.rosto_info.get("pecas", []), key=lambda p: -p[2])
        cabeca = next((o for o in self.malhas if o.name.startswith("head")), self.malhas[0])
        vs = [cabeca.matrix_world @ v.co for v in cabeca.data.vertices]
        frente = min(p[1] for p in pecas) if pecas else min(v.y for v in vs)  # plano do rosto pintado
        zc = (max(v.z for v in vs) + min(v.z for v in vs)) / 2
        hh = max(v.z for v in vs) - min(v.z for v in vs)
        wx = max(v.x for v in vs) - min(v.x for v in vs)
        escuras = sorted([p for p in pecas if abs(p[0]) > 0.02 * wx], key=lambda p: p[5] if len(p) > 5 else 0)
        olhos = sorted(escuras[:2], key=lambda p: p[0])
        z_olho = sum(p[2] for p in olhos) / len(olhos) if len(olhos) == 2 else zc - 0.02 * hh
        dx_olho = (abs(olhos[0][0]) + abs(olhos[1][0])) / 2 if len(olhos) == 2 else 0.17 * wx
        boca = sorted([p for p in pecas if abs(p[0]) <= 0.06 * wx and p[2] < z_olho], key=lambda p: -p[3])
        z_boca = boca[0][2] if boca else z_olho - 0.2 * hh
        self.rosto_info.update(z_olho=z_olho, z_boca=z_boca, frente=frente, hh=hh, wx=wx)
        u = hh  # unidade = altura da cabeça
        y = frente - 0.006 * u
        preto = material("olho", (0.02, 0.02, 0.025), rugosidade=0.3)
        branco = material("esclera", (0.95, 0.95, 0.92), rugosidade=0.4)
        boca_m = material("boca", (0.18, 0.05, 0.05), rugosidade=0.6)
        sob = material("sobrancelha", [c * 0.45 for c in self.d.get("cores", {}).get("cabelo", (0.1, 0.1, 0.1))], rugosidade=0.9)
        lag = material("lagrima", (0.45, 0.7, 1.0), rugosidade=0.1, emissao=(0.4, 0.7, 1.0), forca=0.6)
        pele = material("palpebra", self.d.get("cores", {}).get("pele", (0.8, 0.6, 0.45)), rugosidade=0.7)
        mats = {"boca": boca_m, "boca_dentro": material("boca_dentro", (0.09, 0.015, 0.02), rugosidade=0.8),
                "dente": material("dente", (0.95, 0.94, 0.9), rugosidade=0.4),
                "lingua": material("lingua", (0.75, 0.25, 0.3), rugosidade=0.6)}
        self.face = {}
        for lado, sx in (("e", -1), ("d", 1)):
            x = sx * dx_olho
            self.face[f"esclera_{lado}"] = cubo(f"esclera_{lado}", (0.13 * u, 0.01 * u, 0.15 * u), (x, y, z_olho), branco)
            self.face[f"olho_{lado}"] = cubo(f"olho_{lado}", (0.085 * u, 0.012 * u, 0.12 * u), (x, y - 0.006 * u, z_olho), preto)
            # E7.2: brilho no olho (vida) e pálpebra de pele que desce no piscar e na expressão
            self.face[f"brilho_{lado}"] = cubo(f"brilho_{lado}", (0.025 * u, 0.006 * u, 0.03 * u),
                                               (x + 0.02 * u, y - 0.013 * u, z_olho + 0.03 * u),
                                               material("brilho_olho", (1, 1, 1), emissao=(1, 1, 1), forca=2.0))
            self.face[f"palp_{lado}"] = cubo(f"palp_{lado}", (0.15 * u, 0.008 * u, 0.17 * u),
                                             (x, y - 0.016 * u, z_olho + 0.085 * u), pele)
            # sobrancelha em 2 segmentos (interno e externo): o ângulo de cada um muda por expressão
            # (à frente da franja do cabelo e um pouco mais baixa: na E3.3 ficava escondida atrás do cabelo)
            for parte, off in (("int", -0.042), ("ext", 0.042)):
                self.face[f"sob_{parte}_{lado}"] = cubo(f"sob_{parte}_{lado}", (0.09 * u, 0.02 * u, 0.04 * u),
                                                        (x + sx * off * u, y - 0.03 * u, z_olho + 0.112 * u), sob)
            self.face[f"lag_{lado}"] = cubo(f"lag_{lado}", (0.035 * u, 0.008 * u, 0.16 * u),
                                            (x + sx * 0.02 * u, y - 0.004 * u, z_olho - 0.13 * u), lag)
        # bocas por expressão: cada forma é um conjunto de placas (lábio, interior, dentes, língua)
        self.bocas = {}
        for nome_b, partes in formas_boca().items():
            objs = []
            for k, (pts, mnome) in enumerate(partes):
                o = placa(f"boca_{nome_b}_{k}", [(px * u, pz * u) for px, pz in pts], mats[mnome],
                          (0, y - (0.004 + 0.002 * k) * u, z_boca))
                objs.append(o)
            self.bocas[nome_b] = objs
        self.face["boca"] = self.bocas["neutro"][0]
        for nome, o in list(self.face.items()) + [(f"b{i}", o) for objs in self.bocas.values() for i, o in enumerate(objs)]:
            if o.parent is None:
                self._no_osso(o, "head")
            o["base_loc"] = list(o.location)
            o["base_esc"] = list(o.scale)
        self._expressao(self.d.get("expressao", "neutro"))

    EXPR = {
        # olho (esc x, esc z), esclera visível, sobrancelha interna (dz, graus) e externa (dz, graus), pálpebra (0 aberta
        # → 1 fechada), boca (forma), lágrimas. Graus > 0 = ponta interna para BAIXO (bravo/desconfiado).
        "neutro": ((1, 1), False, (0, 0), (0, 0), 0.0, "neutro", False),
        "desconfiado": ((1.05, 0.9), False, (-0.03, 18), (0.01, 4), 0.45, "desconfiado", False),
        "assustado": ((0.8, 0.95), True, (0.06, -16), (0.04, -4), 0.0, "assustado", False),
        "aterrorizado": ((0.6, 0.8), True, (0.09, -24), (0.06, -10), 0.0, "aterrorizado", False),
        "chorando": ((1.05, 0.9), False, (0.05, -26), (-0.01, 8), 0.55, "chorando", True),
        "aliviado": ((1.05, 0.9), False, (0.03, -4), (0.02, -4), 0.5, "aliviado", False),
        "falando": ((1, 1), False, (0.01, 0), (0.01, 0), 0.0, "fala_a", False),
        "gritando": ((0.7, 0.85), True, (0.08, -18), (0.06, -8), 0.0, "gritando", False),
        "feliz": ((1.05, 1.0), False, (0.03, -6), (0.03, -2), 0.15, "feliz", False),
        "rindo": ((1.1, 0.55), False, (0.04, -10), (0.03, -4), 0.45, "rindo", False),
        "surpreso": ((0.85, 1.15), True, (0.09, -12), (0.08, -6), 0.0, "surpreso", False),
        "bravo": ((1.0, 0.85), False, (-0.04, 26), (0.0, 8), 0.3, "bravo", False),
        "confuso": ((1.0, 1.0), False, (0.07, -14), (-0.02, 6), 0.1, "confuso", False),
        "piscando": ((1.0, 1.0), False, (0.03, -6), (0.03, -2), 0.1, "feliz", False),
    }
    FALA = ("fechada", "fala_a", "fala_o")
    """'falando': 3 formas de boca alternando (pela energia da voz quando há envelope)."""

    def _palpebra(self, lado: str, k: float):
        """Pálpebra: k=0 aberta (encolhida no alto do olho) → 1 fechada (cobre o olho)."""
        o = self.face[f"palp_{lado}"]
        u = self.rosto_info["hh"]
        k = max(0.02, min(1.0, k))
        o.scale = (o["base_esc"][0], o["base_esc"][1], o["base_esc"][2] * k)
        o.location = Vector(o["base_loc"]) + Vector((0, 0, 0.085 * u * (1 - k)))
        return o

    def _mostrar_boca(self, nome: str) -> None:
        for n, objs in self.bocas.items():
            for o in objs:
                o.hide_render = n != nome
                o.hide_viewport = n != nome

    def _expressao(self, nome: str) -> None:
        olho, esclera, s_int, s_ext, palp, boca, lagrima = self.EXPR.get(nome, self.EXPR["neutro"])
        u = self.rosto_info["hh"]
        for lado, sx in (("e", -1), ("d", 1)):
            o = self.face[f"olho_{lado}"]
            o.scale = (o["base_esc"][0] * olho[0], o["base_esc"][1], o["base_esc"][2] * olho[1])
            self.face[f"esclera_{lado}"].hide_render = not esclera
            for parte, (dz, graus) in (("int", s_int), ("ext", s_ext)):
                sb = self.face[f"sob_{parte}_{lado}"]
                assim = 1.0 if (nome not in ("desconfiado", "confuso") or lado == "e") else -0.6  # uma sobe, outra desce
                sb.location = Vector(sb["base_loc"]) + Vector((0, 0, dz * u * assim))
                sb.rotation_euler = Euler((0, -sx * math.radians(graus * assim), 0))
            self.face[f"lag_{lado}"].hide_render = not lagrima
            self._palpebra(lado, 1.0 if (nome == "piscando" and lado == "e") else palp)
        self._palp_base = palp
        self._piscando = nome == "piscando"
        self._boca_forma = boca
        self._mostrar_boca(boca)
        self._olho_base = {lado: self.face[f"olho_{lado}"].scale[2] for lado in ("e", "d")}

    def animar_rosto(self) -> None:
        rng = random.Random(int(self.d.get("semente", 1)))
        # piscar (E7.2): a pálpebra desce a cada 3–5 s (3 quadros: fecha, fechada, abre)
        f = rng.randint(4, int(self.fps * 2))
        base = getattr(self, "_palp_base", 0.0)
        while f < self.n and not getattr(self, "_piscando", False):
            for lado in ("e", "d"):
                for df, k in ((0, base), (1, 0.7), (2, 1.0), (3, 0.7), (4, base)):
                    o = self._palpebra(lado, k)
                    o.keyframe_insert("scale", index=2, frame=f + df)
                    o.keyframe_insert("location", index=2, frame=f + df)
            f += rng.randint(int(self.fps * 3), int(self.fps * 5))
        for lado in ("e", "d"):
            self._palpebra(lado, 1.0 if (getattr(self, "_piscando", False) and lado == "e") else base)
        env = self.d.get("boca_env")
        if self.d.get("expressao") == "falando" or (env and self.d.get("expressao") in (None, "neutro", "falando")):
            # 3 formas de boca alternando: fechada / A / O (pela energia da voz, ou um ciclo natural)
            ultima = None
            for fr in range(1, self.n + 1, 2):
                if env:
                    a = float(env[min(len(env) - 1, fr - 1)])
                    forma = "fechada" if a < 0.2 else "fala_a" if a < 0.6 else "fala_o"
                else:
                    forma = self.FALA[(fr // 2 + rng.randint(0, 1)) % 3]
                if forma == ultima:
                    continue
                ultima = forma
                for n, objs in self.bocas.items():
                    for o in objs:
                        o.hide_render = n != forma
                        o.keyframe_insert("hide_render", frame=fr)
        elif env and self.d.get("expressao") == "gritando":
            for fr in range(1, self.n + 1, 2):  # grito: a boca aberta pulsa com a voz
                a = float(env[min(len(env) - 1, fr - 1)])
                for o in self.bocas["gritando"]:
                    o.scale[2] = o["base_esc"][2] * (0.75 + 0.4 * max(0.0, min(1.0, a)))
                    o.keyframe_insert("scale", index=2, frame=fr)

    # ---------------------------------------------------------------- acessórios
    def _no_osso(self, o, osso: str) -> None:
        """Prende o objeto ao osso mantendo a posição atual no mundo (na pose de descanso)."""
        bpy.context.view_layer.update()
        mw = o.matrix_world.copy()
        o.parent = self.arm
        o.parent_type = "BONE"
        o.parent_bone = osso
        o.matrix_parent_inverse = Matrix.Identity(4)
        bpy.context.view_layer.update()
        o.matrix_world = mw

    def _acessorios(self) -> None:
        info = self.rosto_info
        u = info["hh"]
        for a in self.d.get("acessorios", []):
            t = a.get("tipo")
            if t == "oculos":  # aro: 4 barras finas em volta de cada olho + ponte
                aro = material("aro", a.get("cor", (0.08, 0.08, 0.1)), rugosidade=0.3, metal=0.5)
                bpy.context.view_layer.update()
                for lado in ("e", "d"):
                    p = self.face[f"olho_{lado}"].matrix_world.translation
                    y = p.y - 0.02 * u
                    for nome_b, tam, off in (("cima", (0.24 * u, 0.01 * u, 0.025 * u), (0, 0, 0.1 * u)),
                                             ("baixo", (0.24 * u, 0.01 * u, 0.025 * u), (0, 0, -0.1 * u)),
                                             ("esq", (0.025 * u, 0.01 * u, 0.2 * u), (-0.12 * u, 0, 0)),
                                             ("dir", (0.025 * u, 0.01 * u, 0.2 * u), (0.12 * u, 0, 0))):
                        o = cubo(f"aro_{lado}_{nome_b}", tam, (p.x + off[0], y, p.z + off[2]), aro)
                        self._no_osso(o, "head")
                ponte = cubo("ponte", (0.12 * u, 0.01 * u, 0.02 * u),
                             (0, info["frente"] - 0.018 * u, info["z_olho"] + 0.03 * u), aro)
                self._no_osso(ponte, "head")
            elif t == "cracha":
                cord = material("cordao", a.get("cor", (0.75, 0.05, 0.05)))
                card = material("cartao", (0.92, 0.92, 0.9), rugosidade=0.4)
                tronco = [v for o in self.malhas if o.name.startswith("body") for v in
                          (o.matrix_world @ vv.co for vv in o.data.vertices)]
                frente = min(v.y for v in tronco) if tronco else -0.2
                zt = info["z_olho"] - 0.95 * u
                c = cubo("cracha", (0.16 * u, 0.012 * u, 0.22 * u), (0.0, frente - 0.01, zt), card)
                faixa = cubo("cracha_faixa", (0.16 * u, 0.014 * u, 0.05 * u), (0.0, frente - 0.012, zt + 0.08 * u), cord)
                for lado in (-1, 1):
                    fio = cubo(f"cordao_{lado}", (0.025 * u, 0.012 * u, 0.42 * u),
                               (lado * 0.09 * u, frente - 0.008, zt + 0.28 * u), cord)
                    fio.rotation_euler = Euler((0, lado * math.radians(18), 0))
                    self._no_osso(fio, "torso")
                self._no_osso(c, "torso")
                self._no_osso(faixa, "torso")
            elif t == "bone":
                cab = next((o for o in self.malhas if o.name.startswith("head")), None)
                vs = [cab.matrix_world @ v.co for v in cab.data.vertices] if cab else []
                topo = max(v.z for v in vs) if vs else info["z_olho"] + 0.5 * u
                m = material("bone", a.get("cor", (0.1, 0.2, 0.6)))
                copa = cubo("bone_copa", (info["wx"] * 1.04, info["wx"] * 1.04, 0.18 * u), (0, 0, topo - 0.02 * u), m)
                aba = cubo("bone_aba", (info["wx"] * 0.8, 0.35 * u, 0.04 * u),
                           (0, info["frente"] - 0.12 * u, topo - 0.1 * u), m)
                self._no_osso(copa, "head")
                self._no_osso(aba, "head")
            elif t == "lanterna":
                self._lanterna(a)

    def _lanterna(self, a: dict) -> None:
        osso = "arm-right"
        b = self.arm.data.bones[osso]
        mao = self.arm.matrix_world @ (b.matrix_local @ Vector((0, b.length * 1.0, 0)))
        corpo = material("lanterna", (0.1, 0.1, 0.12), rugosidade=0.3, metal=0.6)
        lan = cilindro("lanterna", 0.035, 0.22, mao, corpo)
        lente = material("lente_lanterna", (1, 0.95, 0.8), emissao=(1, 0.9, 0.7), forca=30)
        tampa = cubo("lanterna_lente", (0.07, 0.01, 0.07), mao + Vector((0, -0.115, 0)), lente)
        luz = bpy.data.lights.new("lanterna_luz", "SPOT")
        luz.energy = float(a.get("energia", 950))  # E7.2: mais forte (era 350) e borda mais marcada no chão
        luz.color = tuple(a.get("cor", (1.0, 0.92, 0.78)))
        luz.spot_size = math.radians(float(a.get("angulo", 32)))
        luz.spot_blend = 0.18
        luz.shadow_soft_size = 0.02
        lo = bpy.data.objects.new("lanterna_luz", luz)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = mao + Vector((0, -0.13, 0))
        lo.rotation_euler = Euler((math.radians(90 + float(a.get("inclinacao", 8))), 0, 0))
        facho = cone_visivel(lo, float(a.get("alcance", 4.5)), float(a.get("angulo", 32)), luz.color, 1.4)
        for o in (lan, tampa, lo):
            self._no_osso(o, osso)
        facho.parent = lo

    # ---------------------------------------------------------------- animação
    def _acao(self, nome: str):
        for act in bpy.data.actions:
            if act.name == nome or act.name.endswith("|" + nome) or act.name.split("|")[-1] == nome:
                return act
        return None

    def _animar(self) -> None:
        arm = self.arm
        arm.animation_data_create()
        nome = self.d.get("animacao", "idle")
        reverso = nome.startswith("-")
        act = self._acao(nome.lstrip("-")) or self._acao("idle")
        arm.animation_data.action = None
        trilha = arm.animation_data.nla_tracks.new()
        trilha.name = "base"
        if act is not None:
            ini, fim = act.frame_range
            dur = max(1.0, fim - ini)
            esc = self.fps / FPS_PACOTE / float(self.d.get("vel_anim", 1.0))
            st = trilha.strips.new(act.name, 1, act)
            st.scale = esc
            # E7.7a: ações de uma vez só (cair, pular, pegar) não repetem: tocam uma vez e ficam na última pose
            uma_vez = nome.lstrip("-") in ("die", "fall", "jump", "pick-up", "emote-no", "emote-yes")
            st.repeat = 1.0 if uma_vez else max(1.0, (self.n + 2) / (dur * esc))
            st.use_reverse = reverso
            st.extrapolation = "HOLD"
            _slot(st, act)
        extra = bpy.data.actions.new(f"{self.d['id']}_extra")
        pb = arm.pose.bones
        sem = random.Random(int(self.d.get("semente", 1)))
        gestos = set(self.d.get("gestos", []))
        quadros = list(range(1, self.n + 1, 6)) + [self.n]

        def chave(osso: str, f: int, rx=0.0, ry=0.0, rz=0.0) -> None:
            b = pb[osso]  # quatérnio (o mesmo modo das animações do pacote)
            b.rotation_quaternion = Euler((math.radians(rx), math.radians(ry), math.radians(rz))).to_quaternion()
            b.keyframe_insert("rotation_quaternion", frame=f, group=osso)

        arm.animation_data.action = extra
        usou = False
        if "olhar_em_volta" in gestos:
            for f in quadros:
                t = f / self.fps
                chave("head", f, rz=35 * math.sin(t * 1.3 + sem.random()), rx=-6 * math.sin(t * 0.7))
            usou = True
        if "mao_na_boca" in gestos:
            for f in (1, self.n):
                chave("arm-right", f, rx=-150, rz=25)
                chave("arm-left", f, rx=-140, rz=-30)
            usou = True
        if "digitar" in gestos:
            for f in range(1, self.n + 1, 3):
                k = 1 if (f // 3) % 2 else -1
                chave("arm-right", f, rx=-75 + 6 * k)
                chave("arm-left", f, rx=-75 - 6 * k)
            usou = True
        if "lanterna" in gestos or any(a.get("tipo") == "lanterna" for a in self.d.get("acessorios", [])):
            for f in quadros:
                t = f / self.fps
                chave("arm-right", f, rx=-62 + 4 * math.sin(t * 2.1), rz=-28 + 6 * math.sin(t * 1.1))
            usou = True
        # E7.7a: poses/gestos do elenco (keyframes em código, por cima das ações do pacote)
        if "apontar" in gestos:
            for f in quadros:
                chave("arm-right", f, rx=-88 + 3 * math.sin(f * 0.3), rz=-8)
            usou = True
        if "explicar" in gestos:
            for f in range(1, self.n + 1, 4):
                t = f / self.fps
                chave("arm-right", f, rx=-55 + 22 * math.sin(t * 3.1), rz=-20 + 10 * math.sin(t * 2.3))
                chave("arm-left", f, rx=-45 + 18 * math.sin(t * 2.6 + 1), rz=20 - 8 * math.sin(t * 1.9))
            usou = True
        if "acenar" in gestos:
            for f in range(1, self.n + 1, 2):
                t = f / self.fps
                chave("arm-right", f, rx=-170, ry=0, rz=-25 + 25 * math.sin(t * 9))
            usou = True
        if "comemorar" in gestos:
            for f in range(1, self.n + 1, 3):
                t = f / self.fps
                chave("arm-right", f, rx=-170, rz=-30 + 10 * math.sin(t * 8))
                chave("arm-left", f, rx=-170, rz=30 - 10 * math.sin(t * 8))
            usou = True
        if "cocar_cabeca" in gestos:
            for f in range(1, self.n + 1, 2):
                t = f / self.fps
                chave("arm-right", f, rx=-150, rz=-55 + 8 * math.sin(t * 14))
                chave("head", f, rz=-8, ry=6)
            usou = True
        if "pendurado" in gestos:
            for f in quadros:
                t = f / self.fps
                chave("arm-right", f, rx=-178, rz=-8)
                chave("arm-left", f, rx=-178, rz=8)
                chave("leg-left", f, rx=12 * math.sin(t * 3.3))
                chave("leg-right", f, rx=-12 * math.sin(t * 3.3))
            usou = True
        if "segurar_tabua" in gestos:
            for f in quadros:
                t = f / self.fps
                chave("arm-right", f, rx=-95 + 25 * math.sin(t * 6), rz=-70)
                chave("arm-left", f, rx=-95 + 25 * math.sin(t * 6), rz=70)
            usou = True
        if "encolhido" in gestos or "recuar" in gestos:
            for f in quadros:
                chave("torso", f, rx=10 + 2 * math.sin(f * 0.4))
            usou = True
        arm.animation_data.action = None
        if usou:
            t2 = arm.animation_data.nla_tracks.new()
            t2.name = "gestos"
            st2 = t2.strips.new(extra.name, 1, extra)
            st2.blend_type = "REPLACE"
            st2.extrapolation = "HOLD"
            _slot(st2, extra)

    def _trajeto(self) -> None:
        tr = self.d.get("trajeto") or [[0, 0, 0, 0]]
        base = self.raiz.rotation_euler.copy()
        for ponto in tr:
            t, x, y, rz = ponto[:4]
            z = ponto[4] if len(ponto) > 4 else 0.0
            f = 1 + float(t) * self.fps
            self.raiz.location = (x, y, z)
            self.raiz.rotation_euler = Euler((base.x, base.y, base.z + math.radians(rz)))
            self.raiz.keyframe_insert("location", frame=f)
            self.raiz.keyframe_insert("rotation_euler", frame=f)
        if self.raiz.animation_data and self.raiz.animation_data.action:
            for fc in self.raiz.animation_data.action.fcurves:
                for k in fc.keyframe_points:
                    k.interpolation = "LINEAR"


# ------------------------------------------------------------------ cenário
def mundo(m: dict, volume: bool = True) -> None:
    sc = bpy.context.scene
    w = bpy.data.worlds.new("mundo")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    bg.inputs[0].default_value = cor4(m.get("ceu", (0.01, 0.015, 0.03)))
    bg.inputs[1].default_value = float(m.get("forca_ceu", 1.0))
    dens = float(m.get("nevoa", 0.0))
    if dens > 0 and not (volume and m.get("volume", True)):
        nevoa_por_profundidade(dens, m.get("cor_nevoa", (0.5, 0.55, 0.7)), m.get("ceu", (0.01, 0.015, 0.03)))
    elif dens > 0:
        # névoa LOCAL (caixa baixa sobre a cena): um volume no mundo absorveria o luar por inteiro no EEVEE
        mv = bpy.data.materials.new("nevoa")
        mv.use_nodes = True
        mt = mv.node_tree
        mt.nodes.remove(mt.nodes["Principled BSDF"])
        vol = mt.nodes.new("ShaderNodeVolumePrincipled")
        vol.inputs["Density"].default_value = dens * 0.3  # caixa local espalha o luar: bem mais rala que o "mundo"
        vol.inputs["Color"].default_value = cor4(m.get("cor_nevoa", (0.55, 0.6, 0.7)))
        vol.inputs["Anisotropy"].default_value = 0.5
        mt.links.new(vol.outputs[0], mt.nodes["Material Output"].inputs["Volume"])
        caixa = cubo("nevoa", (float(m.get("nevoa_tam", 70)), float(m.get("nevoa_tam", 70)), float(m.get("nevoa_alt", 5.0))),
                     (0, 10, float(m.get("nevoa_alt", 5.0)) / 2), mv)
        caixa.visible_shadow = False
    lua = m.get("luar")
    if lua:
        l = bpy.data.lights.new("luar", "SUN")
        l.energy = float(lua.get("energia", 0.3))
        l.color = tuple(lua.get("cor", (0.55, 0.65, 1.0)))
        l.angle = math.radians(2)
        l.use_shadow = True
        o = bpy.data.objects.new("luar", l)
        sc.collection.objects.link(o)
        o.rotation_euler = Euler(tuple(math.radians(a) for a in lua.get("rot", (55, 0, 35))))


def nevoa_por_profundidade(dens: float, cor, ceu) -> None:
    """Névoa barata e SEM ruído: passe de "mist" + compositor (mistura com a cor da noite pela distância).

    Com poucas amostras o volume do EEVEE vira um xadrez de pontos quando a câmera entra nele (visto na amostra); a
    névoa por profundidade não tem esse ruído e não custa quase nada (perde só os fachos de luz visíveis)."""
    sc = bpy.context.scene
    sc.view_layers[0].use_pass_mist = True
    sc.world.mist_settings.start = 2.0
    sc.world.mist_settings.depth = max(6.0, 0.9 / max(dens, 1e-3))
    sc.world.mist_settings.falloff = "QUADRATIC"
    sc.use_nodes = True
    nt = sc.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    rl = nt.nodes.new("CompositorNodeRLayers")
    mix = nt.nodes.new("CompositorNodeMixRGB")
    mix.blend_type = "MIX"
    tom = [0.35 * c + 2.0 * k for c, k in zip(cor, ceu)]
    mix.inputs[2].default_value = (min(1, tom[0] * 0.25), min(1, tom[1] * 0.25), min(1, tom[2] * 0.25), 1.0)
    forca = nt.nodes.new("CompositorNodeMath")
    forca.operation = "MULTIPLY"
    forca.inputs[1].default_value = min(0.85, 0.35 + dens * 6)
    saida = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Mist"], forca.inputs[0])
    nt.links.new(forca.outputs[0], mix.inputs[0])
    nt.links.new(rl.outputs["Image"], mix.inputs[1])
    nt.links.new(mix.outputs[0], saida.inputs["Image"])


def chao(c: dict) -> None:
    if not c:
        return
    tam = float(c.get("tamanho", 60))
    plano("chao", tam, tam, (c.get("x", 0), c.get("y", 0), 0),
          material("chao", c.get("cor", (0.05, 0.05, 0.06)), rugosidade=float(c.get("rugosidade", 0.9))))


def paredes(lista: list) -> None:
    for i, p in enumerate(lista or []):
        m = material(f"parede{i}", p.get("cor", (0.2, 0.22, 0.25)))
        cubo(f"parede{i}", p["tam"], p["pos"], m)


def pecas(assets: Assets, lista: list) -> list:
    out = []
    for p in lista or []:
        raiz, _ = assets.importar(p["modelo"])
        e = float(p.get("escala", 1.0))
        raiz.scale = tuple(s * e for s in raiz.scale)
        raiz.location = tuple(p.get("pos", (0, 0, 0)))
        e = raiz.rotation_euler.copy()
        raiz.rotation_euler = Euler((e.x, e.y, e.z + math.radians(float(p.get("rot", 0)))))
        out.append(raiz)
        if p.get("cor"):  # tingir (ex.: carro escuro)
            for o in [raiz] + list(raiz.children_recursive):
                if o.type == "MESH":
                    for slot in o.material_slots:
                        if slot.material:
                            m = slot.material.copy()
                            bs = m.node_tree.nodes.get("Principled BSDF")
                            if bs:
                                bs.inputs["Base Color"].default_value = cor4(p["cor"])
                                for ln in list(bs.inputs["Base Color"].links):
                                    m.node_tree.links.remove(ln)
                            slot.material = m
    return out


def telas(lista: list) -> None:
    for i, t in enumerate(lista or []):
        m = material(f"tela{i}", (0.0, 0.0, 0.0), emissao=t.get("cor", (0.55, 0.8, 1.0)), forca=float(t.get("forca", 6)))
        o = plano(f"tela{i}", float(t["tam"][0]), float(t["tam"][1]), tuple(t["pos"]), None)
        o.rotation_euler = Euler((math.radians(90), 0, math.radians(float(t.get("rot", 0)))))
        o.data.materials.append(m)


def luzes(lista: list, n_frames: int, fps: int) -> None:
    sc = bpy.context.scene
    for i, l in enumerate(lista or []):
        tipo = {"spot": "SPOT", "ponto": "POINT", "area": "AREA", "sol": "SUN"}[l.get("tipo", "ponto")]
        d = bpy.data.lights.new(f"luz{i}", tipo)
        d.energy = float(l.get("energia", 100))
        d.color = tuple(l.get("cor", (1, 1, 1)))
        d.shadow_soft_size = float(l.get("raio", 0.1))
        if tipo == "SPOT":
            d.spot_size = math.radians(float(l.get("angulo", 45)))
            d.spot_blend = float(l.get("suave", 0.18 if l.get("cone") else 0.3))
        if tipo == "AREA":
            d.size = float(l.get("tam", 1.0))
        # desempenho (EEVEE por software): só as luzes principais projetam sombra
        d.use_shadow = bool(l.get("sombra", tipo in ("SPOT", "SUN") and l.get("papel") not in ("monitor", "janela acesa")))
        o = bpy.data.objects.new(f"luz{i}", d)
        sc.collection.objects.link(o)
        o.location = tuple(l.get("pos", (0, 0, 3)))
        if l.get("alvo") is not None:
            dirv = Vector(l["alvo"]) - Vector(o.location)
            o.rotation_euler = dirv.to_track_quat("-Z", "Y").to_euler()
            if tipo == "SPOT" and l.get("cone"):  # E7.2: facho visível (faróis)
                cone_visivel(o, min(14.0, dirv.length * 1.1), float(l.get("angulo", 45)), d.color,
                             float(l.get("forca_cone", 1.2)))
        if l.get("piscar"):
            rng = random.Random(i * 31 + 7)
            f = 1
            while f <= n_frames:
                ligada = rng.random() > 0.35
                d.energy = float(l.get("energia", 100)) * (1.0 if ligada else 0.05)
                d.keyframe_insert("energy", frame=f)
                f += rng.randint(2, int(fps * 0.6))


# ------------------------------------------------------------------ câmera
def camera(c: dict, n_frames: int, fps: int):
    sc = bpy.context.scene
    cd = bpy.data.cameras.new("cam")
    cd.lens = float(c.get("lente", 35))
    cd.sensor_width = 36
    cd.sensor_fit = "AUTO"
    cd.clip_start = 0.05
    cd.clip_end = 200
    if c.get("dof"):
        cd.dof.use_dof = True
        cd.dof.aperture_fstop = float(c["dof"].get("f", 2.8))
        cd.dof.focus_distance = float(c["dof"].get("dist", 2.0))
    cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    alvo = bpy.data.objects.new("cam_alvo", None)
    sc.collection.objects.link(alvo)
    tr = cam.constraints.new("TRACK_TO")
    tr.target = alvo
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"
    for f, pos, olhar in c.get("chaves", []):
        cam.location = tuple(pos)
        cam.keyframe_insert("location", frame=f)
        alvo.location = tuple(olhar)
        alvo.keyframe_insert("location", frame=f)
    tremor = float(c.get("tremor", 0.0))
    if tremor > 0:  # câmera na mão / POV: ruído suave por cima
        for alvo_obj, k in ((cam, 1.0), (alvo, 0.6)):
            ad = alvo_obj.animation_data
            if not ad or not ad.action:
                continue
            for fc in ad.action.fcurves:
                mod = fc.modifiers.new("NOISE")
                mod.scale = 18 + 6 * fc.array_index
                mod.strength = tremor * k
                mod.phase = 3.0 * fc.array_index
    for o in (cam, alvo):
        if o.animation_data and o.animation_data.action:
            for fc in o.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"
                    kp.easing = "EASE_IN_OUT"
    if c.get("luz_pov"):  # lanterna na mão de quem filma (POV)
        l = c["luz_pov"]
        d = bpy.data.lights.new("lanterna_pov", "SPOT")
        d.energy = float(l.get("energia", 1200))
        d.color = tuple(l.get("cor", (1.0, 0.93, 0.8)))
        d.spot_size = math.radians(float(l.get("angulo", 34)))
        d.spot_blend = 0.2
        o = bpy.data.objects.new("lanterna_pov", d)
        sc.collection.objects.link(o)
        o.parent = cam
        o.location = (0.12, -0.18, 0)
        o.rotation_euler = Euler((math.radians(-3), math.radians(3), 0))
        if l.get("cone"):  # visto de dentro o facho da câmera vira uma cunha chapada: só a pedido (a luz no chão já marca)
            cone_visivel(o, 6.0, float(l.get("angulo", 34)) * 0.9, d.color, 0.3)
    return cam


# ------------------------------------------------------------------ render
def res_render(cena: dict) -> tuple[int, int]:
    """E7.6: resolução em que o Blender renderiza (540x960); o FFmpeg aumenta para cena["res"] (720x1280)."""
    w, h = cena.get("res_render") or cena["res"]
    return int(w), int(h)


def configurar_render(cena: dict, saida: Path, previa: bool, quadros_png: bool = False) -> None:
    """`quadros_png`: E7.6 — quadros em PNG numa pasta temporária (o FFmpeg codifica e aumenta depois)."""
    sc = bpy.context.scene
    w, h = res_render(cena) if (quadros_png or previa) else cena["res"]
    sc.render.resolution_x, sc.render.resolution_y = int(w), int(h)
    sc.render.resolution_percentage = 100
    sc.render.fps = int(cena["fps"])
    sc.frame_start = 1
    sc.frame_end = int(cena["frames"])
    motor = cena.get("motor", "eevee")
    if motor == "cycles":
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = int(cena.get("amostras", 16))
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        sc.cycles.max_bounces = 3
        sc.cycles.volume_bounces = 0
        sc.cycles.volume_step_rate = 4.0
        sc.render.use_persistent_data = True
    elif motor == "workbench":
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.light = "STUDIO"
        sc.display.shading.color_type = "MATERIAL"
        sc.display.shading.show_shadows = True
        sc.display.shading.show_cavity = True
    else:
        sc.render.engine = "BLENDER_EEVEE_NEXT"
        ee = sc.eevee
        ee.taa_render_samples = int(cena.get("amostras", 16))
        ee.use_shadows = True
        ee.shadow_ray_count = 1
        ee.shadow_step_count = 4
        ee.volumetric_tile_size = str(cena.get("vol_tile", "16"))
        ee.volumetric_samples = int(cena.get("vol_amostras", 16))
        ee.volumetric_end = 40
        ee.use_volumetric_shadows = False
        try:
            ee.shadow_resolution_scale = float(cena.get("sombra_escala", 0.5))
        except AttributeError:
            pass
        if cena.get("sem_sombras"):
            ee.use_shadows = False
        try:
            ee.use_raytracing = False
        except AttributeError:
            pass
    if sc.world is not None and hasattr(sc.world, "probe_resolution"):
        # E7.6 (medido): a sonda do mundo é refeita a cada quadro; com 1024 custava ~0,3–0,5 s por quadro no EEVEE por
        # CPU. O céu é uma cor chapada: 128 fica igual na tela.
        sc.world.probe_resolution = str(cena.get("sonda", "128"))
    vs = sc.view_settings
    vs.view_transform = "AgX"
    try:
        vs.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    vs.exposure = float(cena.get("exposicao", 0.0))
    if cena.get("mundo", {}).get("dia"):
        MB.cores_vivas(sc, float(cena.get("exposicao", 0.0)))
    sc.render.film_transparent = False
    if previa or quadros_png:
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGB"
        if quadros_png:
            sc.render.image_settings.compression = 0  # quadros temporários: sem gastar CPU comprimindo
        sc.render.filepath = str(saida)
    else:
        sc.render.image_settings.file_format = "FFMPEG"
        sc.render.ffmpeg.format = "MPEG4"
        sc.render.ffmpeg.codec = "H264"
        sc.render.ffmpeg.constant_rate_factor = "HIGH"
        sc.render.ffmpeg.ffmpeg_preset = "GOOD"
        sc.render.ffmpeg.audio_codec = "NONE"
        sc.render.filepath = str(saida)


def montar(assets: Assets, cena: dict) -> list:
    limpar()
    sc = bpy.context.scene
    sc.render.fps = int(cena["fps"])
    n = int(cena["frames"])
    if cena.get("mundo", {}).get("dia"):
        return montar_dia(assets, cena)
    # volume (fachos de luz) só com amostras suficientes ou no Cycles; senão névoa por profundidade (sem ruído)
    mundo(cena.get("mundo", {}), volume=int(cena.get("amostras", 2)) >= 8 or cena.get("motor") == "cycles")
    chao(cena.get("chao", {}))
    paredes(cena.get("paredes", []))
    pecas(assets, cena.get("pecas", []))
    telas(cena.get("telas", []))
    luzes(cena.get("luzes", []), n, int(cena["fps"]))
    pers = [Personagem(assets, p, int(cena["fps"]), n) for p in cena.get("personagens", [])]
    for p in pers:
        p.animar_rosto()
    camera(cena.get("camera", {}), n, int(cena["fps"]))
    return pers


def montar_dia(assets: Assets, cena: dict) -> list:
    """E7.7a — formato mundo 3D (de dia): céu, sol, grama, peças dos kits, objetos por blueprint, elenco, mascote e
    efeitos de explicação."""
    n = int(cena["frames"])
    fps = int(cena["fps"])
    MB.mundo_dia(cena.get("mundo", {}))
    if cena.get("chao"):
        MB.grama(cena["chao"])
    paredes(cena.get("paredes", []))
    pecas(assets, cena.get("pecas", []))
    luzes(cena.get("luzes", []), n, fps)
    objetos = [MB.Blueprint(o["blueprint"], o, n, fps) for o in cena.get("objetos", [])]
    pers = [Personagem(assets, p, fps, n) for p in cena.get("personagens", [])]
    for p in pers:
        p.animar_rosto()
    for m in cena.get("mascotes", []):
        MB.Mascote(m, fps, n)
    MB.efeitos(cena.get("efeitos", []), n, fps)
    camera(cena.get("camera", {}), n, fps)
    _MONTADO["objetos"] = objetos
    return pers


_MONTADO: dict = {}


def ffmpeg_bin() -> str | None:
    import shutil

    return shutil.which("ffmpeg")


def codificar(pasta_q: Path, cena: dict, destino: Path, preset: str = "veryfast") -> None:
    """Quadros PNG → MP4 H.264 (E7.6: -preset veryfast; aumento lanczos + leve nitidez quando renderizou menor)."""
    import subprocess

    w, h = (int(v) for v in cena["res"])
    cmd = [ffmpeg_bin() or "ffmpeg", "-y", "-v", "error", "-framerate", str(int(cena["fps"])), "-start_number", "1",
           "-i", str(pasta_q / "q_%04d.png")]
    if res_render(cena) != (w, h):
        cmd += ["-vf", f"scale={w}:{h}:flags=lanczos,unsharp=5:5:0.35:5:5:0.0"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-f", "mp4", str(destino)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)


def renderizar_cena(assets: Assets, cena: dict, saida: Path) -> dict:
    """Uma cena → MP4 (ou PNG, na prévia). O arquivo final só aparece COMPLETO: o render vai para um temporário que é
    renomeado no fim (no run 46102728769 o Blender morto no meio deixou um p030.mp4 de 48 bytes no artifact)."""
    import shutil

    if cena.get("tipo") == "programa":  # E7.7a.2: programa do Pincel com o kit de cena
        import kit_blender as KB

        return KB.renderizar_programa(assets, cena, saida)
    previa = bool(cena.get("previa"))
    destino = saida / (f"{cena['id']}.png" if previa else f"{cena['id']}.mp4")
    t0 = time.time()
    _MONTADO.clear()
    pers = montar(assets, cena)
    t1 = time.time()
    usar_png = not previa and ffmpeg_bin() is not None
    pasta_q = saida / f".q_{cena['id']}"
    if previa:
        configurar_render(cena, saida / f".tmp_{cena['id']}.png", True)
    elif usar_png:
        shutil.rmtree(pasta_q, ignore_errors=True)
        pasta_q.mkdir(parents=True)
        configurar_render(cena, pasta_q / "q_", False, quadros_png=True)
    else:  # sem FFmpeg (não deveria acontecer): o Blender codifica, na resolução final
        configurar_render(cena, saida / f".tmp_{cena['id']}.mp4", False)
    exportar_fachos(cena, destino)
    if cena.get("mundo", {}).get("dia"):
        MB.exportar_anotacoes(cena, destino, pers, _MONTADO.get("objetos", []))
    sc = bpy.context.scene
    if previa:
        sc.frame_set(int(cena.get("quadro", 1)))
        bpy.ops.render.render(write_still=True)
        tmp = saida / f".tmp_{cena['id']}.png"
    else:
        bpy.ops.render.render(animation=True)
        tmp = saida / f".tmp_{cena['id']}.mp4"
    t2 = time.time()
    if usar_png:
        codificar(pasta_q, cena, tmp, str(cena.get("preset", "veryfast")))
        shutil.rmtree(pasta_q, ignore_errors=True)
    t3 = time.time()
    if not tmp.is_file() or tmp.stat().st_size < 200:
        raise RuntimeError(f"a cena {cena['id']} não gerou arquivo")
    tmp.replace(destino)
    q = 1 if previa else int(cena["frames"])
    return {"arquivo": destino.name, "montar_s": round(t1 - t0, 2), "render_s": round(t2 - t1, 2),
            "codificar_s": round(t3 - t2, 2), "quadros": q, "s_por_quadro": round((t2 - t1) / q, 3)}


def renderizar(job: dict, saida: Path) -> int:
    """Todas as cenas do trabalho. Falha numa cena NÃO derruba as outras (E7.6): a cena vira `cena_erro` com o motivo
    e o lado Python decide (o backend tenta só ela de novo)."""
    assets = Assets(Path(job["assets_dir"]))
    saida.mkdir(parents=True, exist_ok=True)
    cenas = job["cenas"]
    total = sum(int(c["frames"]) if not c.get("previa") else 1 for c in cenas)
    feitos = 0
    erros = 0
    for i, cena in enumerate(cenas):
        emitir(fase="cena", cena=cena["id"], indice=i, total_cenas=len(cenas), quadros=cena["frames"])
        try:
            info = renderizar_cena(assets, cena, saida)
        except Exception as e:  # noqa: BLE001
            import traceback

            erros += 1
            emitir(fase="cena_erro", cena=cena["id"], erro=f"{type(e).__name__}: {e}"[:300],
                   trace=traceback.format_exc()[-800:])
            continue
        feitos += 1 if cena.get("previa") else int(cena["frames"])
        emitir(fase="cena_pronta", cena=cena["id"], segundos=round(info["montar_s"] + info["render_s"] + info["codificar_s"], 2),
               progresso=round(feitos / max(1, total), 4), **info)
    return 1 if erros else 0


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(argv) < 2:
        print("uso: blender -b --factory-startup -P cena_blender.py -- job.json saida/", file=sys.stderr)
        return 2
    job = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    try:
        return renderizar(job, Path(argv[1]))
    except Exception as e:  # noqa: BLE001 - o lado Python lê a última linha
        import traceback

        emitir(fase="erro", erro=f"{type(e).__name__}: {e}"[:400], trace=traceback.format_exc()[-1500:])
        return 1


if __name__ == "__main__":
    codigo = main()
    sys.stdout.flush()
    import os

    os._exit(codigo)
