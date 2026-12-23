"""E7.7a — peças do formato MUNDO 3D (de dia) que rodam DENTRO do Blender, importadas pelo cena_blender.py.

Tudo aqui lê dados declarativos já validados em Python (estudio3d.blueprint / estudio3d.mundo): nenhum código vem do
trabalho, só números, cores e nomes.

- mundo_dia: céu azul em gradiente (horizonte claro → zênite saturado), sol forte com sombra suave, preenchimento
  quente vindo do céu; cores vivas (view transform "Standard" + leve contraste, como os desenhos de referência);
- Blueprint: objeto do assunto montado com primitivas (caixa, cilindro, esfera, cone, toro, cápsula, perfil extrudado,
  tubo ao longo de um caminho), arredondamento (bevel), material por parte (cor, brilho, emissivo, vidro, metal),
  pivôs nomeados (porta, hélice, ponteiro), ESTADOS (girar, abrir, acender) e VISTA EM CORTE (a casca some de um lado
  ou fica transparente, o interior aparece);
- Animais da história (E7.7a.1): quadrúpede montado com primitivas e animado em código (rabo, passo, pulo);
- efeitos de explicação em 3D: fluxo (partículas por um caminho com troca de cor), seta 3D crescendo, pulso/brilho,
  debaixo d'água (tom azul + bolhas); os efeitos de TELA (rótulo, número, X/✓, sinais "?" "!") são desenhados pelo
  compositor 2D nas posições que o Blender exporta (anotações), sempre legíveis;
- anotações: posição de cada âncora na tela, quadro a quadro, e a área tomada por objetos colados na câmera (a Lupa
  visual usa para reprovar quadro tapado)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import bpy
from mathutils import Euler, Vector


def _cor4(c, a: float = 1.0):
    return (float(c[0]), float(c[1]), float(c[2]), a)


def _hex(c):
    """#RRGGBB (sRGB) → linear; listas passam direto."""
    if isinstance(c, str):
        h = c.lstrip("#")
        out = []
        for i in (0, 2, 4):
            v = int(h[i:i + 2], 16) / 255
            out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        return out
    return [float(x) for x in c]


def mat_simples(nome: str, cor, *, brilho: float = 0.35, emissivo: float = 0.0, vidro: bool = False, metal: float = 0.0,
                cor_emissao=None, objeto_cor: bool = False):
    """Material chapado de desenho: rugosidade alta (pouco reflexo), cor saturada. `brilho` 0 (fosco) → 1 (verniz).
    `objeto_cor`: a cor vem da cor do OBJETO (keyframável: fluxo muda de amarelo para verde no caminho)."""
    m = bpy.data.materials.new(nome)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    c = _hex(cor)
    b.inputs["Base Color"].default_value = _cor4(c)
    b.inputs["Roughness"].default_value = max(0.05, 1.0 - 0.85 * float(brilho))
    b.inputs["Metallic"].default_value = float(metal)
    if emissivo > 0:
        b.inputs["Emission Color"].default_value = _cor4(_hex(cor_emissao) if cor_emissao is not None else c)
        b.inputs["Emission Strength"].default_value = float(emissivo)
    if objeto_cor:
        info = nt.nodes.new("ShaderNodeObjectInfo")
        nt.links.new(info.outputs["Color"], b.inputs["Base Color"])
        nt.links.new(info.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = max(1.5, float(emissivo))
    if vidro:
        b.inputs["Alpha"].default_value = 0.32
        b.inputs["Roughness"].default_value = 0.08
        try:
            m.surface_render_method = "BLENDED"
        except AttributeError:
            m.blend_method = "BLEND"
        m.use_backface_culling = False
    return m


# ------------------------------------------------------------------ mundo de dia
def mundo_dia(m: dict) -> None:
    """Céu em gradiente + sol. O céu é barato (sonda 128 basta: o gradiente é suave)."""
    sc = bpy.context.scene
    w = bpy.data.worlds.new("mundo_dia")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    rampa = nt.nodes.new("ShaderNodeValToRGB")
    bg = nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(coord.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], rampa.inputs["Fac"])
    nt.links.new(rampa.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    els = rampa.color_ramp.elements
    rampa.color_ramp.interpolation = "EASE"
    els[0].position = 0.5
    els[0].color = _cor4(_hex(m.get("horizonte", "#CFEFFF")))
    els[1].position = 0.95
    els[1].color = _cor4(_hex(m.get("zenite", "#2F8FEA")))
    bg.inputs["Strength"].default_value = float(m.get("forca_ceu", 1.0))
    sol = m.get("sol", {})
    d = bpy.data.lights.new("sol", "SUN")
    d.energy = float(sol.get("energia", 4.2))
    d.color = tuple(_hex(sol.get("cor", "#FFF3DC")))
    d.angle = math.radians(float(sol.get("suavidade", 6.0)))  # sombra suave (desenho, não foto)
    d.use_shadow = True
    o = bpy.data.objects.new("sol", d)
    sc.collection.objects.link(o)
    o.rotation_euler = Euler(tuple(math.radians(a) for a in sol.get("rot", (48, 8, 38))))
    # preenchimento quente vindo do lado oposto (as sombras não ficam pretas)
    f = bpy.data.lights.new("rebatida", "SUN")
    f.energy = float(m.get("rebatida", 0.9))
    f.color = tuple(_hex(m.get("cor_rebatida", "#FFE2B8")))
    f.use_shadow = False
    fo = bpy.data.objects.new("rebatida", f)
    sc.collection.objects.link(fo)
    r = sol.get("rot", (48, 8, 38))
    fo.rotation_euler = Euler((math.radians(70), 0, math.radians(float(r[2]) + 180)))


def cores_vivas(sc, exposicao: float = 0.0) -> None:
    """Desenho animado: transformação 'Standard' (o AgX lava as cores saturadas) com contraste médio."""
    vs = sc.view_settings
    vs.view_transform = "Standard"
    try:
        vs.look = "Medium Contrast"
    except TypeError:
        try:
            vs.look = "Standard - Medium Contrast"
        except TypeError:
            pass
    vs.exposure = float(exposicao)


def grama(c: dict) -> None:
    """Chão de grama viva com leve variação de tom (ruído grande: não fica chapado nem ruidoso)."""
    tam = float(c.get("tamanho", 120))
    me = bpy.data.meshes.new("grama")
    x = tam / 2
    me.from_pydata([(-x, -x, 0), (x, -x, 0), (x, x, 0), (-x, x, 0)], [], [(0, 1, 2, 3)])
    o = bpy.data.objects.new("grama", me)
    bpy.context.scene.collection.objects.link(o)
    o.location = (float(c.get("x", 0)), float(c.get("y", 0)), 0)
    m = bpy.data.materials.new("grama")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.95
    ru = nt.nodes.new("ShaderNodeTexNoise")
    ru.inputs["Scale"].default_value = 0.08
    rampa = nt.nodes.new("ShaderNodeValToRGB")
    rampa.color_ramp.elements[0].color = _cor4(_hex(c.get("cor", "#58C83C")))
    rampa.color_ramp.elements[1].color = _cor4(_hex(c.get("cor2", "#78DC4A")))
    coord = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(coord.outputs["Object"], ru.inputs["Vector"])
    nt.links.new(ru.outputs["Fac"], rampa.inputs["Fac"])
    nt.links.new(rampa.outputs["Color"], b.inputs["Base Color"])
    me.materials.append(m)


# ------------------------------------------------------------------ primitivas
def _malha(nome: str, verts, faces):
    me = bpy.data.meshes.new(nome)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    o = bpy.data.objects.new(nome, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def _caixa(nome, tx, ty, tz):
    x, y, z = tx / 2, ty / 2, tz / 2
    v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return _malha(nome, v, f)


def _cilindro(nome, rx, ry, h, lados=16, raio_topo=None):
    """Eixo Z; `raio_topo` < raio = tronco de cone (0 = cone)."""
    kt = 1.0 if raio_topo is None else float(raio_topo)
    v = []
    for z, k in ((-h / 2, 1.0), (h / 2, kt)):
        for i in range(lados):
            a = 2 * math.pi * i / lados
            v.append((rx * k * math.cos(a), ry * k * math.sin(a), z))
    f = [tuple(range(lados))[::-1], tuple(range(lados, 2 * lados))]
    f += [(i, (i + 1) % lados, lados + (i + 1) % lados, lados + i) for i in range(lados)]
    return _malha(nome, v, f)


def _esfera(nome, rx, ry, rz, seg=16, aneis=10, esticar=0.0):
    """UV-esfera low-poly; `esticar` > 0 separa as metades (cápsula)."""
    v = [(0, 0, -rz - esticar)]
    for j in range(1, aneis):
        th = math.pi * j / aneis - math.pi / 2
        z = rz * math.sin(th)
        z += esticar if z > 0 else -esticar if z < 0 else 0
        for i in range(seg):
            a = 2 * math.pi * i / seg
            v.append((rx * math.cos(th) * math.cos(a), ry * math.cos(th) * math.sin(a), z))
    v.append((0, 0, rz + esticar))
    f = []
    for i in range(seg):
        f.append((0, 1 + (i + 1) % seg, 1 + i))
    for j in range(aneis - 2):
        b0 = 1 + j * seg
        b1 = b0 + seg
        for i in range(seg):
            f.append((b0 + i, b0 + (i + 1) % seg, b1 + (i + 1) % seg, b1 + i))
    topo = len(v) - 1
    bt = 1 + (aneis - 2) * seg
    for i in range(seg):
        f.append((bt + i, bt + (i + 1) % seg, topo))
    return _malha(nome, v, f)


def _toro(nome, R, r, seg=20, lados=8):
    v, f = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        for j in range(lados):
            b = 2 * math.pi * j / lados
            v.append(((R + r * math.cos(b)) * math.cos(a), (R + r * math.cos(b)) * math.sin(a), r * math.sin(b)))
    for i in range(seg):
        for j in range(lados):
            a0 = i * lados + j
            a1 = i * lados + (j + 1) % lados
            b0 = ((i + 1) % seg) * lados + j
            b1 = ((i + 1) % seg) * lados + (j + 1) % lados
            f.append((a0, b0, b1, a1))
    return _malha(nome, v, f)


def _perfil(nome, pts, prof):
    """Polígono no plano XZ (vista lateral), extrudado em Y (profundidade)."""
    n = len(pts)
    v = [(x, -prof / 2, z) for x, z in pts] + [(x, prof / 2, z) for x, z in pts]
    f = [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    f += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    o = _malha(nome, v, f)
    return o


def _tubo(nome, pts, raio):
    cu = bpy.data.curves.new(nome, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = float(raio)
    cu.bevel_resolution = 2
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, q in zip(sp.points, pts):
        p.co = (float(q[0]), float(q[1]), float(q[2]), 1.0)
    o = bpy.data.objects.new(nome, cu)
    bpy.context.scene.collection.objects.link(o)
    return o


def _arredondar(o, quanto: float, dims) -> None:
    if quanto <= 0 or o.type != "MESH":
        return
    b = o.modifiers.new("arredondar", "BEVEL")
    b.width = float(quanto) * min(d for d in dims if d > 0) / 2
    b.segments = 3
    b.limit_method = "ANGLE"
    b.harden_normals = False
    for p in o.data.polygons:
        p.use_smooth = True
    try:
        o.data.shade_auto_smooth(angle=math.radians(40))
    except Exception:  # noqa: BLE001
        pass


def criar_parte(p: dict, mats: dict, prefixo: str):
    forma = p["forma"]
    tx, ty, tz = (float(v) for v in p.get("tam", (1, 1, 1)))
    nome = f"{prefixo}:{p['id']}"
    lados = int(p.get("lados", 16))
    if forma == "caixa":
        o = _caixa(nome, tx, ty, tz)
    elif forma == "cilindro":
        o = _cilindro(nome, tx / 2, ty / 2, tz, lados)
    elif forma == "cone":
        o = _cilindro(nome, tx / 2, ty / 2, tz, lados, raio_topo=float(p.get("raio_topo", 0.0)))
    elif forma == "esfera":
        o = _esfera(nome, tx / 2, ty / 2, tz / 2, seg=lados, aneis=max(6, lados // 2))
    elif forma == "capsula":
        r = min(tx, ty) / 2
        o = _esfera(nome, tx / 2, ty / 2, r, seg=lados, aneis=max(6, lados // 2), esticar=max(0.0, tz / 2 - r))
    elif forma == "toro":
        o = _toro(nome, tx / 2 - tz / 2, tz / 2, seg=lados + 4)
    elif forma == "perfil":
        o = _perfil(nome, p["pontos"], ty)
    elif forma == "tubo":
        o = _tubo(nome, p["pontos"], float(p.get("raio", 0.05)))
    else:
        raise ValueError(f"forma desconhecida: {forma}")
    if o.type == "MESH":
        mat = mats.get(p.get("material", ""))
        if mat is not None:
            o.data.materials.append(mat)
        _arredondar(o, float(p.get("arredondar", 0.0)), (tx, ty, tz))
    elif mats.get(p.get("material", "")) is not None:
        o.data.materials.append(mats[p["material"]])
    o.location = tuple(float(v) for v in p.get("pos", (0, 0, 0)))
    o.rotation_euler = Euler(tuple(math.radians(float(a)) for a in p.get("rot", (0, 0, 0))))
    return o


class Blueprint:
    """Objeto do assunto montado pelas partes do blueprint (validado em estudio3d.blueprint)."""

    def __init__(self, bp: dict, inst: dict, n_frames: int, fps: int) -> None:
        self.bp = bp
        self.n = n_frames
        self.fps = fps
        nome = inst.get("nome") or bp["id"]
        self.nome = nome
        self.raiz = bpy.data.objects.new(f"obj:{nome}", None)
        bpy.context.scene.collection.objects.link(self.raiz)
        self.mats = {k: mat_simples(f"{nome}:{k}", v.get("cor", "#CCCCCC"), brilho=float(v.get("brilho", 0.3)),
                                    emissivo=float(v.get("emissivo", 0.0)), vidro=bool(v.get("vidro")),
                                    metal=float(v.get("metal", 0.0)))
                     for k, v in bp.get("materiais", {}).items()}
        self.pivos = {}
        for pid, pv in bp.get("pivos", {}).items():
            e = bpy.data.objects.new(f"{nome}:pivo:{pid}", None)
            bpy.context.scene.collection.objects.link(e)
            e.location = tuple(float(v) for v in pv.get("pos", (0, 0, 0)))
            e.rotation_mode = "XYZ"
            self.pivos[pid] = e
        for pid, pv in bp.get("pivos", {}).items():
            pai = pv.get("pai")
            self.pivos[pid].parent = self.pivos.get(pai, self.raiz) if pai else self.raiz
            if pai and pai in self.pivos:  # posição do pivô é absoluta (no objeto): converte para o espaço do pai
                self.pivos[pid].location = Vector(self.pivos[pid].location) - Vector(bp["pivos"][pai]["pos"])
        self.partes = {}
        for p in bp["partes"]:
            o = criar_parte(p, self.mats, nome)
            pai = p.get("pai")
            if pai and pai in self.pivos:
                o.parent = self.pivos[pai]
                pp = _pos_abs_pivo(bp, pai)
                o.location = Vector(o.location) - Vector(pp)
            else:
                o.parent = self.raiz
            self.partes[p["id"]] = o
        self.raiz.location = tuple(float(v) for v in inst.get("pos", (0, 0, 0)))
        self.raiz.rotation_euler = Euler((0, 0, math.radians(float(inst.get("rot", 0)))))
        s = float(inst.get("escala", 1.0))
        self.raiz.scale = (s, s, s)
        # trajeto (avião decolando, tábua na mão de um personagem): [t, x, y, z, rot_z, arfagem]
        for ponto in inst.get("trajeto") or []:
            t, x, y, z, rz = (float(v) for v in ponto[:5])
            arf = float(ponto[5]) if len(ponto) > 5 else 0.0
            f = 1 + t * fps
            self.raiz.location = (x, y, z)
            self.raiz.rotation_euler = Euler((math.radians(arf), 0, math.radians(rz)))
            self.raiz.keyframe_insert("location", frame=f)
            self.raiz.rotation_euler.z = math.radians(rz)
            self.raiz.keyframe_insert("rotation_euler", frame=f)
        if inst.get("trajeto") and self.raiz.animation_data and self.raiz.animation_data.action:
            for fc in self.raiz.animation_data.action.fcurves:
                for k in fc.keyframe_points:
                    k.interpolation = "LINEAR"
        for est in inst.get("estados", []) or []:
            self.aplicar_estado(est, inst)
        if inst.get("corte"):
            self.cortar(bp.get("corte") or {"eixo": "x", "lado": 1, "modo": "remover"})
        for pulso in inst.get("pulsos", []) or []:
            self.pulsar(pulso)

    def alvo(self, nome: str):
        return self.pivos.get(nome) or self.partes.get(nome)

    def aplicar_estado(self, est: str, inst: dict) -> None:
        for acao in self.bp.get("estados", {}).get(est, []):
            o = self.alvo(acao["alvo"])
            if o is None:
                continue
            if "rot" in acao:
                alvo_rot = Euler(tuple(math.radians(float(a)) for a in acao["rot"]))
                if inst.get("animar_estados") and self.n > 2:
                    base = o.rotation_euler.copy()
                    o.keyframe_insert("rotation_euler", frame=1)
                    o.rotation_euler = Euler((base.x + alvo_rot.x, base.y + alvo_rot.y, base.z + alvo_rot.z))
                    o.keyframe_insert("rotation_euler", frame=min(self.n, 1 + int(self.fps * 0.6)))
                else:
                    o.rotation_euler = Euler((o.rotation_euler.x + alvo_rot.x, o.rotation_euler.y + alvo_rot.y,
                                              o.rotation_euler.z + alvo_rot.z))
            if "mover" in acao:
                o.location = Vector(o.location) + Vector(acao["mover"])
            if "girar" in acao:
                eixo = "xyz".index(acao["girar"])
                rps = float(acao.get("rps", 2.0))
                base = o.rotation_euler[eixo]
                o.keyframe_insert("rotation_euler", index=eixo, frame=1)
                o.rotation_euler[eixo] = base + 2 * math.pi * rps * (self.n / self.fps)
                o.keyframe_insert("rotation_euler", index=eixo, frame=self.n + 1)
                for fc in o.animation_data.action.fcurves:
                    for k in fc.keyframe_points:
                        k.interpolation = "LINEAR"
            if "emissivo" in acao:
                for slot in getattr(o, "material_slots", []):
                    if slot.material:
                        m = slot.material.copy()
                        b = m.node_tree.nodes.get("Principled BSDF")
                        b.inputs["Emission Color"].default_value = b.inputs["Base Color"].default_value
                        b.inputs["Emission Strength"].default_value = float(acao["emissivo"])
                        slot.material = m
            if "esconder" in acao:
                o.hide_render = bool(acao["esconder"])
                for f in o.children_recursive:
                    f.hide_render = bool(acao["esconder"])

    def pulsar(self, pulso: dict) -> None:
        """Parte que acende e pisca (fio energizado, resistência quente): emissão em ondas."""
        o = self.alvo(pulso["parte"])
        if o is None:
            return
        cor = _hex(pulso.get("cor", "#FFD84A"))
        m = mat_simples(f"pulso:{pulso['parte']}", cor, emissivo=0.0, cor_emissao=cor)
        alvos = [o] + [f for f in o.children_recursive if f.type in ("MESH", "CURVE")]
        for ob in alvos:
            if ob.type in ("MESH", "CURVE"):
                ob.data.materials.clear()
                ob.data.materials.append(m)
        b = m.node_tree.nodes.get("Principled BSDF")
        per = max(2, int(self.fps / max(0.2, float(pulso.get("hz", 1.5)))))
        for f in range(1, self.n + 1, max(1, per // 2)):
            b.inputs["Emission Strength"].default_value = float(pulso.get("forca", 6.0)) if (f // max(1, per // 2)) % 2 == 0 else 0.4
            b.inputs["Emission Strength"].keyframe_insert("default_value", frame=f)

    def cortar(self, corte: dict) -> None:
        """Vista em corte: a casca perde a metade (booleano com uma caixa grande) ou fica transparente."""
        eixo = "xyz".index(str(corte.get("eixo", "x")).strip().lower() or "x")
        _l = str(corte.get("lado", 1)).strip().lower()  # 05/dez: o Pincel escreveu "lado": "-" e o float() quebrava
        lado = -1 if _l.startswith("-") or _l in ("neg", "negativo", "menos") else 1
        modo = corte.get("modo", "remover")
        cascas = [p["id"] for p in self.bp["partes"] if p.get("casca")]
        if modo == "transparente":
            vidro = mat_simples(f"{self.nome}:casca_vidro", "#DDEEFF", vidro=True)
            for pid in cascas:
                o = self.partes[pid]
                o.data.materials.clear()
                o.data.materials.append(vidro)
            return
        bpy.context.view_layer.update()
        faca = _caixa(f"{self.nome}:faca", 200, 200, 200)
        loc = [0.0, 0.0, 0.0]
        loc[eixo] = lado * 100.0
        faca.parent = self.raiz
        faca.location = tuple(loc)
        faca.hide_render = True
        faca.hide_viewport = True
        for pid in cascas:
            o = self.partes[pid]
            if o.type == "CURVE":
                continue
            # E7.7a.2 (2/2): a casca vira uma PAREDE OCA antes do corte — o booleano num sólido fechado tampava o corte
            # com uma face no plano (o interior sumia atrás de uma parede branca)
            dims = sorted(o.dimensions)
            so = o.modifiers.new("parede", "SOLIDIFY")
            so.thickness = max(0.01, min(0.04, dims[0] * 0.08 if dims[0] > 0 else 0.03))
            so.offset = -1.0
            so.use_even_offset = True
            mb = o.modifiers.new("corte", "BOOLEAN")
            mb.operation = "DIFFERENCE"
            mb.object = faca
            mb.solver = "FAST"
            # o lado de dentro aparece: sem culling, e a parede cortada ganha um tom mais escuro (leitura do corte)
            for slot in o.material_slots:
                if slot.material:
                    slot.material.use_backface_culling = False


def _pos_abs_pivo(bp: dict, pid: str):
    return [float(v) for v in bp["pivos"][pid]["pos"]]


# ------------------------------------------------------------------ mascote
class Mascote:
    """Animal DA HISTÓRIA (E7.7a.1) montado com primitivas (quadrúpede: corpo, cabeça, focinho, orelhas, patas,
    rabo), com a pelagem da ficha, rosto e animação em código."""

    def __init__(self, d: dict, fps: int, n: int) -> None:
        self.d = d
        self.fps = fps
        self.n = n
        cores = d.get("cores", {})
        corpo = mat_simples("masc_corpo", cores.get("pelo", "#D9893B"), brilho=0.15)
        claro = mat_simples("masc_claro", cores.get("pelo2", "#F4D3A1"), brilho=0.15)
        escuro = mat_simples("masc_escuro", cores.get("detalhe", "#5A3418"), brilho=0.2)
        preto = mat_simples("masc_olho", "#141414", brilho=0.9)
        branco = mat_simples("masc_brilho", "#FFFFFF", emissivo=2.0)
        lingua = mat_simples("masc_lingua", "#E8606E", brilho=0.4)
        coleira = mat_simples("masc_coleira", cores.get("coleira", "#E23B3B"), brilho=0.5)
        s = float(d.get("escala", 1.0))
        self.raiz = bpy.data.objects.new(f"animal:{d.get('id', 'animal')}", None)
        bpy.context.scene.collection.objects.link(self.raiz)
        self.raiz.scale = (s, s, s)
        self.corpo = bpy.data.objects.new("masc_tronco", None)
        bpy.context.scene.collection.objects.link(self.corpo)
        self.corpo.parent = self.raiz
        self.corpo.location = (0, 0, 0.36)

        def parte(o, mat, pai, loc, rot=(0, 0, 0), suave=True):
            o.data.materials.append(mat)
            o.parent = pai
            o.location = loc
            o.rotation_euler = Euler(tuple(math.radians(a) for a in rot))
            if suave:
                for p in o.data.polygons:
                    p.use_smooth = True
            return o

        parte(_esfera("masc_barriga", 0.2, 0.32, 0.19, 14, 9), corpo, self.corpo, (0, 0.02, 0))
        parte(_esfera("masc_peito", 0.15, 0.1, 0.14, 12, 8), claro, self.corpo, (0, -0.22, -0.02))
        self.cabeca = bpy.data.objects.new("masc_cabeca", None)
        bpy.context.scene.collection.objects.link(self.cabeca)
        self.cabeca.parent = self.corpo
        self.cabeca.location = (0, -0.3, 0.2)
        self.cabeca.rotation_mode = "XYZ"
        parte(_esfera("masc_cranio", 0.2, 0.19, 0.18, 14, 9), corpo, self.cabeca, (0, 0, 0))
        parte(_esfera("masc_focinho", 0.11, 0.12, 0.085, 12, 8), claro, self.cabeca, (0, -0.16, -0.05))
        parte(_esfera("masc_nariz", 0.045, 0.035, 0.035, 10, 6), preto, self.cabeca, (0, -0.275, -0.02))
        parte(_esfera("masc_lingua", 0.035, 0.03, 0.012, 8, 5), lingua, self.cabeca, (0.02, -0.235, -0.115), (20, 0, 0))
        for lado in (-1, 1):
            parte(_esfera(f"masc_olho{lado}", 0.04, 0.025, 0.05, 10, 6), preto, self.cabeca, (lado * 0.085, -0.165, 0.05))
            parte(_esfera(f"masc_brilho{lado}", 0.013, 0.01, 0.015, 6, 4), branco, self.cabeca,
                  (lado * 0.085 + 0.012, -0.188, 0.068))
            orelha = parte(_esfera(f"masc_orelha{lado}", 0.07, 0.03, 0.13, 10, 6), escuro, self.cabeca,
                           (lado * 0.17, 0.02, 0.1), (0, lado * -25, 0))
            orelha.rotation_mode = "XYZ"
            setattr(self, f"orelha{lado}", orelha)
        if not d.get("sem_coleira"):  # E7.7a.1: animal da história sem coleira na ficha
            parte(_toro("masc_coleira", 0.12, 0.022, 16, 6), coleira, self.corpo, (0, -0.24, 0.1), (75, 0, 0))
        self.patas = []
        for i, (x, y) in enumerate(((-0.11, -0.2), (0.11, -0.2), (-0.11, 0.2), (0.11, 0.2))):
            piv = bpy.data.objects.new(f"masc_pata_piv{i}", None)
            bpy.context.scene.collection.objects.link(piv)
            piv.parent = self.corpo
            piv.location = (x, y, -0.08)
            piv.rotation_mode = "XYZ"
            parte(_cilindro(f"masc_pata{i}", 0.055, 0.055, 0.26, 10), corpo, piv, (0, 0, -0.13))
            parte(_esfera(f"masc_pe{i}", 0.065, 0.075, 0.04, 10, 6), claro, piv, (0, -0.015, -0.27))
            self.patas.append(piv)
        self.rabo = bpy.data.objects.new("masc_rabo_piv", None)
        bpy.context.scene.collection.objects.link(self.rabo)
        self.rabo.parent = self.corpo
        self.rabo.location = (0, 0.3, 0.08)
        self.rabo.rotation_mode = "XYZ"
        parte(_cilindro("masc_rabo", 0.035, 0.035, 0.24, 8, raio_topo=0.5), corpo, self.rabo, (0, 0.06, 0.1), (-35, 0, 0))
        self._animar()

    def _animar(self) -> None:
        acao = self.d.get("animacao", "parado")
        tr = self.d.get("trajeto") or [[0, 0, 0, 0]]
        for ponto in tr:
            t, x, y, rz = ponto[:4]
            z = ponto[4] if len(ponto) > 4 else 0.0
            f = 1 + float(t) * self.fps
            self.raiz.location = (x, y, z)
            self.raiz.rotation_euler = Euler((0, 0, math.radians(rz)))
            self.raiz.keyframe_insert("location", frame=f)
            self.raiz.keyframe_insert("rotation_euler", frame=f)
        andando = acao in ("andar", "correr")
        vel = 2.4 if acao == "correr" else 1.2
        for f in range(1, self.n + 2, 2):
            t = f / self.fps
            # rabo abanando sempre (mais rápido quando feliz/pulando)
            hz = 5.0 if acao in ("pular", "feliz", "correr", "roubar") else 2.5
            self.rabo.rotation_euler = Euler((0, 0, math.radians(35 * math.sin(t * 2 * math.pi * hz))))
            self.rabo.keyframe_insert("rotation_euler", frame=f)
            if andando:
                for i, p in enumerate(self.patas):
                    fase = 0 if i in (0, 3) else math.pi
                    p.rotation_euler = Euler((math.radians(30 * math.sin(t * 2 * math.pi * vel + fase)), 0, 0))
                    p.keyframe_insert("rotation_euler", frame=f)
                self.corpo.location = (0, 0, 0.36 + 0.025 * abs(math.sin(t * 2 * math.pi * vel)))
                self.corpo.keyframe_insert("location", frame=f)
            elif acao == "pular":
                k = abs(math.sin(t * math.pi * 1.6))
                self.corpo.location = (0, 0, 0.36 + 0.35 * k)
                self.corpo.keyframe_insert("location", frame=f)
            elif acao == "sentar":
                self.corpo.rotation_euler = Euler((math.radians(-28), 0, 0))
                self.corpo.keyframe_insert("rotation_euler", frame=f)
            if acao in ("olhar", "parado", "sentar", "feliz", "roubar"):
                self.cabeca.rotation_euler = Euler((math.radians(8 * math.sin(t * 1.3)), math.radians(14 * math.sin(t * 0.9)),
                                                    math.radians(20 * math.sin(t * 0.7))))
                self.cabeca.keyframe_insert("rotation_euler", frame=f)


# ------------------------------------------------------------------ efeitos de explicação (3D)
def fluxo(e: dict, n: int, fps: int) -> None:
    """Partículas andando por um caminho (elétrons no fio, ar sobre a asa, nutrientes na raiz). Cor muda no meio
    (`cor` → `cor_final` a partir de `troca`, 0–1 do caminho)."""
    pts = [Vector(p) for p in e["caminho"]]
    if len(pts) < 2:
        return
    comp = [0.0]
    for a, b in zip(pts, pts[1:]):
        comp.append(comp[-1] + (b - a).length)
    total = comp[-1] or 1.0

    def em(u: float) -> Vector:
        d = (u % 1.0) * total
        for i in range(len(pts) - 1):
            if comp[i + 1] >= d:
                k = (d - comp[i]) / max(1e-6, comp[i + 1] - comp[i])
                return pts[i].lerp(pts[i + 1], k)
        return pts[-1]

    c0 = _hex(e.get("cor", "#FFD84A"))
    c1 = _hex(e.get("cor_final", e.get("cor", "#FFD84A")))
    troca = float(e.get("troca", 2.0))
    m = mat_simples("fluxo", c0, emissivo=2.0, objeto_cor=True)
    qtd = int(e.get("densidade", 14))
    vel = float(e.get("velocidade", 0.6))  # voltas do caminho por segundo × comprimento normalizado
    r = float(e.get("raio", 0.06))
    passo = max(1, int(e.get("passo", 2)))
    for i in range(qtd):
        o = _esfera(f"fluxo{i}", r, r, r, 8, 5)
        o.data.materials.append(m)
        o.visible_shadow = False
        u0 = i / qtd
        for f in range(1, n + 2, passo):
            u = u0 + vel * (f - 1) / fps
            o.location = em(u)
            o.keyframe_insert("location", frame=f)
            frac = u % 1.0
            cor = c1 if frac >= troca else c0
            esc = 1.0 + (0.45 if frac >= troca else 0.0)
            o.color = (cor[0], cor[1], cor[2], 1.0)
            o.keyframe_insert("color", frame=f)
            o.scale = (esc, esc, esc)
            o.keyframe_insert("scale", frame=f)
        if o.animation_data and o.animation_data.action:
            for fc in o.animation_data.action.fcurves:
                for k in fc.keyframe_points:
                    k.interpolation = "LINEAR" if fc.data_path == "location" else "CONSTANT"


def seta(e: dict, n: int, fps: int, i: int) -> None:
    """Seta grossa 3D que cresce (forças: empuxo, peso, sustentação, arrasto)."""
    a, b = Vector(e["de"]), Vector(e["ate"])
    d = b - a
    L = d.length
    if L < 1e-3:
        return
    grossa = float(e.get("grossura", 0.18))
    m = mat_simples(f"seta{i}", e.get("cor", "#FFD84A"), emissivo=float(e.get("brilho", 0.6)), brilho=0.4)
    piv = bpy.data.objects.new(f"seta{i}", None)
    bpy.context.scene.collection.objects.link(piv)
    piv.location = a
    piv.rotation_mode = "QUATERNION"
    piv.rotation_quaternion = d.to_track_quat("Z", "Y")
    haste = _cilindro(f"seta{i}_haste", grossa / 2, grossa / 2, L * 0.72, 12)
    haste.data.materials.append(m)
    haste.parent = piv
    haste.location = (0, 0, L * 0.36)
    ponta = _cilindro(f"seta{i}_ponta", grossa * 1.15, grossa * 1.15, L * 0.28, 12, raio_topo=0.0)
    ponta.data.materials.append(m)
    ponta.parent = piv
    ponta.location = (0, 0, L * 0.86)
    for o in (haste, ponta):
        for p in o.data.polygons:
            p.use_smooth = True
    ini = max(1, int(float(e.get("atraso", 0.0)) * fps))
    cresce = max(2, int(float(e.get("cresce", 0.5)) * fps))
    piv.scale = (0.001, 0.001, 0.001)
    piv.keyframe_insert("scale", frame=ini)
    piv.scale = (1, 1, 1.08)
    piv.keyframe_insert("scale", frame=ini + cresce)
    piv.scale = (1, 1, 1)
    piv.keyframe_insert("scale", frame=ini + cresce + 3)
    if e.get("pulsar", True):  # depois de crescer, respira de leve (vivo, sem zoom)
        for f in range(ini + cresce + 3, n + 1, 4):
            k = 1.0 + 0.04 * math.sin(f * 0.6)
            piv.scale = (1, 1, k)
            piv.keyframe_insert("scale", frame=f)


def agua(e: dict, n: int, fps: int) -> None:
    """Debaixo d'água / dentro: bolhas subindo; o tom azul vem do compositor 2D (filtro), mais barato e estável."""
    import random

    rng = random.Random(7)
    m = mat_simples("bolha", "#E8F8FF", emissivo=0.6, vidro=True)
    centro = Vector(e.get("centro", (0, 0, 1)))
    raio = float(e.get("raio", 2.5))
    for i in range(int(e.get("bolhas", 18))):
        r = rng.uniform(0.02, 0.07)
        o = _esfera(f"bolha{i}", r, r, r, 8, 5)
        o.data.materials.append(m)
        o.visible_shadow = False
        x0 = centro.x + rng.uniform(-raio, raio)
        y0 = centro.y + rng.uniform(-raio, raio)
        z0 = centro.z + rng.uniform(-1.5, 0.5)
        vel = rng.uniform(0.3, 0.7)
        for f in (1, n + 1):
            t = (f - 1) / fps
            o.location = (x0 + 0.05 * math.sin(t * 3 + i), y0, z0 + vel * t)
            o.keyframe_insert("location", frame=f)
        for fc in o.animation_data.action.fcurves:
            for k in fc.keyframe_points:
                k.interpolation = "LINEAR"


def efeitos(lista: list, n: int, fps: int) -> None:
    for i, e in enumerate(lista or []):
        t = e.get("tipo")
        if t == "fluxo":
            fluxo(e, n, fps)
        elif t == "seta_3d":
            seta(e, n, fps, i)
        elif t == "debaixo_d_agua":
            agua(e, n, fps)


# ------------------------------------------------------------------ anotações (efeitos de tela + Lupa)
def exportar_anotacoes(cena: dict, destino: Path, personagens: list, objetos: list) -> None:
    """<cena>_anotacoes.json: por quadro (a cada 1 quadro), a posição na tela (0–1, y para baixo) de cada âncora:
    topo da cabeça de cada personagem (sinais "?" "!"), âncoras pedidas (rótulos, números), e a fração do quadro
    coberta por objetos a menos de 0,6 m da câmera (quadro tapado)."""
    from bpy_extras.object_utils import world_to_camera_view

    sc = bpy.context.scene
    cam = sc.camera
    if cam is None or cena.get("previa"):
        return
    pedidas = cena.get("anotacoes", []) or []
    alvos = []
    for p in personagens:
        alvos.append((f"cabeca:{p.d['id']}", p, None))
    for a in pedidas:
        if a.get("pos") is not None:
            alvos.append((a["id"], None, Vector(a["pos"])))
        elif a.get("objeto"):
            ob = next((o for o in objetos if o.nome == a["objeto"]), None)
            if ob is not None:
                anc = ob.bp.get("ancoras", {}).get(a.get("ancora", ""), [0, 0, 0])
                alvos.append((a["id"], ob, Vector(anc)))
    malhas = [o for o in sc.objects if o.type == "MESH" and not o.hide_render]
    quadros = []
    passo = max(1, int(cena.get("passo_anotacao", 1)))
    for f in range(sc.frame_start, sc.frame_end + 1, passo):
        sc.frame_set(f)
        linha = {}
        for nome, dono, local in alvos:
            if nome.startswith("cabeca:"):
                cab = dono.arm.pose.bones["head"]
                w = dono.arm.matrix_world @ (cab.head + Vector((0, 0, cab.length * 2.2)))
            elif dono is not None:
                w = dono.raiz.matrix_world @ local
            else:
                w = local
            v = world_to_camera_view(sc, cam, w)
            linha[nome] = [round(v.x, 4), round(1 - v.y, 4), round(v.z, 3)]
        # quadro tapado: área (na tela) da caixa de cada malha muito perto da câmera
        cob = 0.0
        cp = cam.matrix_world.translation
        for o in malhas:
            if (o.matrix_world.translation - cp).length > 6.0:
                continue
            pts = [world_to_camera_view(sc, cam, o.matrix_world @ Vector(c)) for c in o.bound_box]
            perto = [p for p in pts if 0 < p.z < 0.6]
            if not perto:
                continue
            xs = [min(1, max(0, p.x)) for p in pts if p.z > 0]
            ys = [min(1, max(0, p.y)) for p in pts if p.z > 0]
            if xs and ys:
                cob = max(cob, (max(xs) - min(xs)) * (max(ys) - min(ys)))
        linha["_tapado"] = round(cob, 3)
        quadros.append(linha)
    destino.with_name(f"{cena['id']}_anotacoes.json").write_text(
        json.dumps({"fps": sc.render.fps, "passo": passo, "quadros": quadros}), encoding="utf-8")
    sc.frame_set(sc.frame_start)
