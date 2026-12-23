"""E7.7a.2 — o KIT DE CENA dentro do Blender: executa o programa do Pincel (seguro, a mesma execução do ensaio) e
materializa a cena — geometria + chaves de animação quadro a quadro tiradas do MESMO avaliador do kit (kit/nucleo.py).
O que o ensaio mediu é o que sai renderizado.

Chamado pelo cena_blender.py para as cenas `tipo: "programa"`. Cada cena é um TRECHO [f0, f1] (quadros do vídeo
inteiro, base 1) do mesmo programa: o programa roda inteiro (é barato) e só os quadros do trecho são gravados e
renderizados — partes paralelas e o cache de cenas da E7.6 continuam valendo (chave = programa + trecho).

Peças reaproveitadas: mundo de dia, grama, blueprints e quadrúpede (mundo_blender), importação dos modelos do
manifesto conferidos por SHA-256, luzes, configuração do render (cena_blender). Novos: boneco animado CC0
(Quaternius UAL) com o estilo da ficha e o rosto com expressões, efeitos e telas do kit."""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

_AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(_AQUI))
sys.path.insert(0, str(_AQUI.parent))  # estudio3d/ → o pacote `kit`
import cena_blender as CB  # noqa: E402
import mundo_blender as MB  # noqa: E402

import kit  # noqa: E402
from kit import camera as KC  # noqa: E402
from kit import grafico as KG  # noqa: E402
from kit import legenda as KL  # noqa: E402
from kit import nucleo as KN  # noqa: E402
from kit import mat as KM  # noqa: E402
from kit import construtores as KK  # noqa: E402
from kit import vida as KV  # noqa: E402
from kit import vento as KW  # noqa: E402
from kit import lugar as KP  # noqa: E402
from kit.vida import giro_cabeca, livre_do_rosto, rostos_na_frente  # noqa: E402
from kit.nucleo import ANIMACOES, TELA_MAX_PARTICULA, TELA_MAX_PULSO, _pos, pontas_seta  # noqa: E402

FPS_PACOTE = 24.0
FONTE = _AQUI.parent / "kit" / "fontes" / "Inter-Black.otf"
D_TELA = 0.12
FUNDO_CAIXA = "#34383F"
"""Fundo (opaco) da caixa_info e da faixa: nenhum 3D atravessa um gráfico de tela."""
"""Distância (m) do plano das TELAS à câmera (o clip_start é 0,05)."""


# ====================================================================== utilidades
def lin(h: str) -> list[float]:
    return MB._hex(h)


def cor4(h: str, a: float = 1.0):
    c = lin(h)
    return (c[0], c[1], c[2], a)


def ligar(o):
    bpy.context.scene.collection.objects.link(o)
    return o


def vazio(nome: str):
    return ligar(bpy.data.objects.new(nome, None))


def mat_tela(nome: str, cor: str, alfa: float = 1.0):
    """Material sem luz (emissão pura): a cor sai exata na tela (view transform Standard)."""
    m = bpy.data.materials.new(nome)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = cor4(cor)
    em.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    if alfa < 1.0:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = alfa
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        try:
            m.surface_render_method = "BLENDED"
        except AttributeError:
            m.blend_method = "BLEND"
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    m["sem_sombra"] = True
    return m


def mat_vento(nome: str, cor: str, seta: bool = False):
    """E7.10.5: ar — cor pura de tela, translúcida, com listras mais claras que correm (nó 'andar', em metros) e a borda
    das faixas sumindo (atributo 'alfa'). E7.10.6: a ponta de seta é da cor da faixa, só um pouco mais escura, e tão
    translúcida quanto ela. Devolve (material, nó 'andar', nó 'opacidade')."""
    m = bpy.data.materials.new(nome)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)

    def conta(op: str, a, b):
        x = nt.nodes.new("ShaderNodeMath")
        x.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                x.inputs[i].default_value = v
            else:
                nt.links.new(v, x.inputs[i])
        return x.outputs[0]

    op = nt.nodes.new("ShaderNodeValue")
    op.name = "opacidade"
    op.outputs[0].default_value = 1.0
    andar = nt.nodes.new("ShaderNodeValue")
    andar.name = "andar"
    em = nt.nodes.new("ShaderNodeEmission")
    base = cor4(cor)
    claro = tuple(c + (1.0 - c) * 0.3 for c in base[:3]) + (1.0,)
    if seta:
        em.inputs["Color"].default_value = tuple(c * 0.62 for c in base[:3]) + (1.0,)
        alfa = conta("MULTIPLY", op.outputs[0], VENTO_ALFA)
    else:
        at_s, at_a = nt.nodes.new("ShaderNodeAttribute"), nt.nodes.new("ShaderNodeAttribute")
        at_s.attribute_name, at_a.attribute_name = "andou", "alfa"
        fase = conta("MULTIPLY", conta("SUBTRACT", at_s.outputs["Fac"], andar.outputs[0]), 2 * math.pi / 0.8)
        lista = conta("MULTIPLY", conta("ADD", conta("SINE", fase, None), 1.0), 0.5)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        nt.links.new(lista, mix.inputs["Factor"])
        cores = [i for i in mix.inputs if i.type == "RGBA"]
        cores[0].default_value, cores[1].default_value = base, claro
        nt.links.new(next(o for o in mix.outputs if o.type == "RGBA"), em.inputs["Color"])
        alfa = conta("MULTIPLY", conta("MULTIPLY", at_a.outputs["Fac"], op.outputs[0]), VENTO_ALFA)
    tr, sh = nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(alfa, sh.inputs[0])
    nt.links.new(tr.outputs[0], sh.inputs[1])
    nt.links.new(em.outputs[0], sh.inputs[2])
    nt.links.new(sh.outputs[0], out.inputs["Surface"])
    try:
        m.surface_render_method = "BLENDED"
    except AttributeError:
        m.blend_method = "BLEND"
    m.use_backface_culling = False
    return m, andar, op


VENTO_ALFA = 0.8


# ====================================================================== brilho com halo (E7.10)
HALO_MIN_EMISSIVO = 0.25
"""Material de blueprint com `emissivo` a partir disto ganha HALO (casca translúcida que brilha em volta)."""
MAX_LUZES_HALO = 6
"""Luzinhas de tingimento (ponto, sem sombra) por vídeo: só nas partes emissivas compactas (LED, lâmpada)."""


def mat_halo(nome: str, cor: str | None, forca: float = 0.6, objeto_cor: bool = False):
    """Casca do halo: emissão com transparência que cai do centro para a borda (Layer Weight 'Facing'): a borda some
    suave, o meio tinge o que está atrás. `forca` (0–1) fica num nó Value 'forca' (keyframável: halo que acende junto
    com brilho()/pulso()). EEVEE: BLENDED, sem sombra, sem raytracing — custa uma camada transparente a mais."""
    m = bpy.data.materials.new(nome)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.5
    inv = nt.nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv.inputs[1])
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 2.2
    nt.links.new(inv.outputs[0], pw.inputs[0])
    val = nt.nodes.new("ShaderNodeValue")
    val.name = "forca"
    val.outputs[0].default_value = float(forca)
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(pw.outputs[0], mul.inputs[0])
    nt.links.new(val.outputs[0], mul.inputs[1])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.6
    if objeto_cor:
        info = nt.nodes.new("ShaderNodeObjectInfo")
        nt.links.new(info.outputs["Color"], em.inputs["Color"])
    else:
        em.inputs["Color"].default_value = cor4(cor or "#FFFFFF")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mul.outputs[0], mix.inputs["Fac"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    try:
        m.surface_render_method = "BLENDED"
    except AttributeError:
        m.blend_method = "BLEND"
    m.use_backface_culling = True
    try:
        m.use_raytrace_refraction = False
    except AttributeError:
        pass
    m["sem_sombra"] = True
    return m


def mat_disco(nome: str, cor: str | None, forca: float = 0.6, objeto_cor: bool = False, centro: float = 0.0,
              largura: float = 1.0):
    """E7.10.4: brilho num DISCO voltado para a câmera: some em curva suave até ZERO antes da borda (na casca de poucos
    lados via-se o polígono). `centro`/`largura` em frações do raio: 0/1 = bola de luz; 0,7/0,3 = anel."""
    m = mat_halo(nome, cor, forca, objeto_cor)
    nt = m.node_tree
    pw = next(n for n in nt.nodes if n.type == "MATH" and n.operation == "POWER")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    comp = nt.nodes.new("ShaderNodeVectorMath")
    comp.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], comp.inputs[0])
    dist = nt.nodes.new("ShaderNodeMath")
    dist.operation = "SUBTRACT"
    nt.links.new(comp.outputs["Value"], dist.inputs[0])
    dist.inputs[1].default_value = centro
    ab = nt.nodes.new("ShaderNodeMath")
    ab.operation = "ABSOLUTE"
    nt.links.new(dist.outputs[0], ab.inputs[0])
    faixa = nt.nodes.new("ShaderNodeMapRange")
    faixa.interpolation_type = "SMOOTHSTEP"
    faixa.inputs["From Min"].default_value = 0.0
    faixa.inputs["From Max"].default_value = largura
    faixa.inputs["To Min"].default_value = 1.0
    faixa.inputs["To Max"].default_value = 0.0
    nt.links.new(ab.outputs[0], faixa.inputs["Value"])
    nt.links.new(faixa.outputs["Result"], pw.inputs[0])
    pw.inputs[1].default_value = 1.5
    m.use_backface_culling = False
    return m


def disco(nome: str, mat, z: float = 0.0):
    """Quadrado de lado 2 no plano XY (o material desenha o círculo): sem sombra."""
    me = bpy.data.meshes.new(nome)
    me.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(mat)
    o = ligar(bpy.data.objects.new(nome, me))
    o.location = (0, 0, z)
    o.visible_shadow = False
    return o


def superelipsoide(nome: str, centro, meia, n: int = 48, m: int = 24):
    """Casca LISA em volta de uma caixa: cantos redondos, sem quina (o brilho cai por igual até a borda). Peça comprida
    = cápsula de seção redonda; as outras = caixa bem arredondada."""
    eixo = max(range(3), key=lambda i: meia[i])
    a, b = [i for i in range(3) if i != eixo]
    comprida = meia[eixo] > 3 * max(meia[a], meia[b])
    e_ponta, e_lado = (8.0, 2.0) if comprida else (4.0, 3.0)

    def pot(x: float, e: float) -> float:
        return math.copysign(abs(x) ** (2.0 / e), x)

    vs, fs = [], []
    for j in range(m + 1):
        f = -math.pi / 2 + math.pi * j / m
        rr, h = pot(math.cos(f), e_ponta), pot(math.sin(f), e_ponta)
        for i in range(n):
            t = 2 * math.pi * i / n
            p = [0.0, 0.0, 0.0]
            p[eixo] = centro[eixo] + meia[eixo] * h
            p[a] = centro[a] + meia[a] * rr * pot(math.cos(t), e_lado)
            p[b] = centro[b] + meia[b] * rr * pot(math.sin(t), e_lado)
            vs.append(p)
    for j in range(m):
        for i in range(n):
            k = (i + 1) % n
            q = (j * n + i, j * n + k, (j + 1) * n + k, (j + 1) * n + i)
            fs.append(q if (eixo, a, b) in ((0, 1, 2), (2, 0, 1)) else q[::-1])
    me = bpy.data.meshes.new(nome)
    me.from_pydata(vs, [], fs)
    me.update()
    return me


def casca_halo(o, nome: str, mat, margem: float | None = None):
    """Casca LISA em volta da parte `o` (malha: superelipsoide da caixa dela; curva/tubo: bevel maior e redondo), presa
    a ela (herda posição, giro, escala e visibilidade)."""
    dims = [d for d in o.dimensions if d > 1e-6] or [0.1]
    fino = min(dims)
    m = float(margem) if margem is not None else KM.clamp(fino * 1.1, 0.018, 0.07)
    esc = max(1e-6, sum(abs(x) for x in o.scale) / 3)
    if o.type == "CURVE":
        cu = o.data.copy()
        cu.bevel_depth = float(cu.bevel_depth) + m / esc
        cu.bevel_resolution = 8  # 36 lados: sem quina
        cu.use_fill_caps = True
        dado = cu
    elif o.type == "MESH":
        cantos = [Vector(c) for c in o.bound_box]
        lo = [min(c[i] for c in cantos) for i in range(3)]
        hi = [max(c[i] for c in cantos) for i in range(3)]
        dado = superelipsoide(nome, [(x + y) / 2 for x, y in zip(lo, hi)], [(y - x) / 2 + m / esc for x, y in zip(lo, hi)])
    else:
        return None
    dado.materials.clear()
    dado.materials.append(mat)
    h = ligar(bpy.data.objects.new(nome, dado))
    h.parent = o
    h.matrix_parent_inverse.identity()
    h.visible_shadow = False
    try:
        h.visible_volume_scatter = False
    except AttributeError:
        pass
    for p in getattr(dado, "polygons", []):
        p.use_smooth = True
    return h


def mat_faisca(nome: str, cor: str):
    """Raio do choque: branco no meio, `cor` na borda (Layer Weight), sem depender da luz da cena."""
    m = mat_tela(nome, cor)
    nt = m.node_tree
    em = next(n for n in nt.nodes if n.type == "EMISSION")
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.5
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.24
    cr.color_ramp.elements[0].color = (1, 1, 1, 1)
    cr.color_ramp.elements[1].position = 0.34
    borda = [x * k for x, k in zip(lin(cor), (1.0, 0.85, 0.05))]  # mais forte que a cor pedida: lê-se no claro
    cr.color_ramp.elements[1].color = (*borda, 1.0)
    nt.links.new(lw.outputs["Facing"], cr.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], em.inputs["Color"])
    return m


def luz_halo(o, nome: str, cor: str, energia: float):
    """Luzinha de ponto (sem sombra) no centro da parte: tinge o que está perto com a cor do brilho."""
    ld = bpy.data.lights.new(nome, "POINT")
    ld.color = tuple(lin(cor)[:3])
    ld.energy = float(energia)
    ld.shadow_soft_size = 0.05
    ld.use_shadow = False
    try:
        ld.use_soft_falloff = True
    except AttributeError:
        pass
    lo = ligar(bpy.data.objects.new(nome, ld))
    lo.parent = o
    lo.matrix_parent_inverse.identity()
    return lo


def poligono(nome: str, pts, mat, z: float = 0.0):
    """Forma plana no plano XY (normal +Z)."""
    o = MB._malha(nome, [(x, y, z) for x, y in pts], [tuple(range(len(pts)))])
    if mat is not None:
        o.data.materials.append(mat)
    return o


def elipse(rx: float, ry: float, n: int = 20, cx: float = 0.0, cy: float = 0.0):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def retangulo(w: float, h: float, cx: float = 0.0, cy: float = 0.0):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def barra(p0, p1, grossura: float):
    """Retângulo de p0 a p1 (2D) com a grossura dada."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L * grossura / 2, dx / L * grossura / 2
    return [(p0[0] + nx, p0[1] + ny), (p1[0] + nx, p1[1] + ny), (p1[0] - nx, p1[1] - ny), (p0[0] - nx, p0[1] - ny)]


def estrela(r: float, n: int = 5):
    return [((r if i % 2 == 0 else r * 0.45) * math.sin(math.pi * i / n), (r if i % 2 == 0 else r * 0.45) * math.cos(math.pi * i / n))
            for i in range(2 * n)]


_FONTE = {}


def texto(nome: str, corpo: str, tam: float, mat, alinhar: str = "CENTER"):
    if "f" not in _FONTE:
        try:
            _FONTE["f"] = bpy.data.fonts.load(str(FONTE))
        except (RuntimeError, OSError):
            _FONTE["f"] = None
    cu = bpy.data.curves.new(nome, "FONT")
    cu.body = corpo
    if _FONTE["f"] is not None:
        cu.font = _FONTE["f"]
    cu.size = tam
    cu.align_x = alinhar
    cu.align_y = "CENTER"
    o = ligar(bpy.data.objects.new(nome, cu))
    if mat is not None:
        cu.materials.append(mat)
    return o


ROTULO_PERTO = 0.6
SINAL_PERTO = 0.5
"""Distância (m) da câmera em que o rótulo é desenhado (o tamanho na tela não muda)."""


def com_contorno(nome: str, corpo: str, tam: float, cor: str, cor_contorno: str = "#141414"):
    """Texto com contorno escuro grosso e sombra suave (estilo da fase 1), em qualquer escala (`tam` = corpo)."""
    return _texto_estilo(nome, corpo, tam, cor, cor_contorno, tam * 0.1)


def texto_g(nome: str, corpo: str, tam_px: float, cor: str, contorno: str = "#141414", esp_px: float = 10):
    """Texto de tela com as medidas da referência em px (tela de 1080 de largura; corpo da PIL)."""
    return _texto_estilo(nome, corpo, tam_px * PX * CORPO_PIL, cor, contorno, esp_px * PX)


CORPO_PIL = 1.4
"""O mesmo corpo sai ~1,4× menor no Blender do que na PIL da referência (medido: ENERGIZADOR a 96 px ocupa 65% da
largura na referência)."""


def _texto_estilo(nome: str, corpo: str, tam: float, cor: str, contorno: str, esp: float):
    """Texto com contorno redondo e sombra suave. O contorno é a UNIÃO de cópias do texto deslocadas em volta (o
    bevel/offset da curva de texto cria pontas em letras como o M), juntadas numa malha só; a sombra é essa malha
    deslocada, semitransparente sem somar transparência onde as cópias se sobrepõem."""
    raiz = vazio(nome)
    k = tam / (KG.TAM["titulo"] * PX * CORPO_PIL)
    sx, sy, alfa = KG.SOMBRA
    base = texto(nome + "_t", corpo, tam, mat_tela(nome + "_t_m", cor))
    base.parent = raiz
    if esp > 0:
        desl = [(esp * math.cos(2 * math.pi * a / 20), esp * math.sin(2 * math.pi * a / 20)) for a in range(20)]
        desl += [(esp * 0.55 * math.cos(2 * math.pi * a / 10), esp * 0.55 * math.sin(2 * math.pi * a / 10)) for a in range(10)]
        c = _malha_texto(nome + "_c", base, desl, mat_tela(nome + "_c_m", contorno))
        c.location = (0, 0, -0.0005)
        c.parent = raiz
        sm = mat_tela(nome + "_s_m", "#000000", alfa)
        try:
            sm.use_transparency_overlap = False
        except AttributeError:
            pass
        sombra = bpy.data.objects.new(nome + "_s", c.data.copy())
        ligar(sombra)
        sombra.data.materials.clear()
        sombra.data.materials.append(sm)
        sombra.location = (sx * k, sy * k, -0.0010)
        sombra.parent = raiz
    return raiz


def _malha_texto(nome: str, fonte_obj, deslocamentos, mat):
    """Uma malha com cópias do texto (objeto FONT) deslocadas."""
    import bmesh

    dg = bpy.context.evaluated_depsgraph_get()
    ev = fonte_obj.evaluated_get(dg)
    me = ev.to_mesh()
    bm = bmesh.new()
    for dx, dy in deslocamentos:
        tmp = bmesh.new()
        tmp.from_mesh(me)
        bmesh.ops.translate(tmp, vec=(dx, dy, 0.0), verts=tmp.verts[:])
        m2 = bpy.data.meshes.new("_tmp")
        tmp.to_mesh(m2)
        tmp.free()
        bm.from_mesh(m2)
        bpy.data.meshes.remove(m2)
    ev.to_mesh_clear()
    out = bpy.data.meshes.new(nome)
    bm.to_mesh(out)
    bm.free()
    out.materials.append(mat)
    return ligar(bpy.data.objects.new(nome, out))


PX = KG.PX


def ret_arred(w: float, h: float, r: float, cx: float = 0.0, cy: float = 0.0, n: int = 6):
    """Retângulo de cantos arredondados (pontos no sentido anti-horário)."""
    r = min(r, w / 2, h / 2)
    pts = []
    for (qx, qy, a0) in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180),
                         (w / 2 - r, -h / 2 + r, 270)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append((cx + qx + r * math.cos(a), cy + qy + r * math.sin(a)))
    return pts


def anel(nome: str, rx: float, ry: float, esp: float, mat, z: float = 0.0, n: int = 64):
    """Elipse vazada (contorno de largura `esp`, centrado no raio)."""
    vs, fs = [], []
    for i in range(n):
        a = 2 * math.pi * i / n
        for d in (-esp / 2, esp / 2):
            vs.append(((rx + d) * math.cos(a), (ry + d) * math.sin(a), z))
    for i in range(n):
        j = (i + 1) % n
        fs.append((2 * i, 2 * j, 2 * j + 1, 2 * i + 1))
    o = MB._malha(nome, vs, fs)
    if mat is not None:
        o.data.materials.append(mat)
    return o


def inflar(pts, d: float):
    """Polígono engordado `d` para fora a partir do centro (contorno preto de um ícone)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        L = math.hypot(x - cx, y - cy) or 1.0
        out.append((x + (x - cx) / L * d, y + (y - cy) / L * d))
    return out


RAIO_PX = [(-10, -50), (25, -50), (5, -8), (28, -8), (-18, 55), (-3, 8), (-25, 8)]
"""Raio (ícone) da referência, em px para um ícone de 100 px (y para baixo)."""


class Faixas:
    """Grava chaves em lote (fcurves + foreach_set): rápido mesmo com dezenas de objetos × centenas de quadros."""

    @staticmethod
    def gravar(alvo, caminho: str, quadros: list[int], valores: list, n: int, constante: bool = False) -> None:
        if not quadros:
            return
        v0 = valores[0]
        try:
            prop = alvo.path_resolve(caminho)
        except ValueError:
            prop = None
        if n == 1:
            setattr_path(alvo, caminho, v0)
        else:
            setattr_path(alvo, caminho, tuple(v0))
        alvo.keyframe_insert(caminho, frame=quadros[0])
        dono = alvo.id_data  # soquete de material: a animação fica na árvore de nós
        completo = caminho if dono is alvo else alvo.path_from_id(caminho)
        ad = dono.animation_data
        fcs = [fc for fc in _curvas(ad) if fc.data_path == completo]
        for fc in fcs:
            i = fc.array_index
            kp = fc.keyframe_points
            while len(kp) > 0:
                kp.remove(kp[0], fast=True)
            kp.add(len(quadros))
            co = []
            for f, v in zip(quadros, valores):
                co += [float(f), float(v if n == 1 else v[i])]
            kp.foreach_set("co", co)
            interp = [0 if constante else 1] * len(quadros)  # 0 = CONSTANT, 1 = LINEAR
            kp.foreach_set("interpolation", interp)
            fc.update()
        del prop


def _curvas(ad):
    """F-curves do slot deste dono (Blender 4.4+: uma ação pode ter vários slots — objeto e dados da câmera caem na
    mesma ação, e `action.fcurves` deixa de enxergar as curvas)."""
    try:
        from bpy_extras import anim_utils

        cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        if cb is not None:
            return cb.fcurves
    except (ImportError, AttributeError):
        pass
    return ad.action.fcurves


def setattr_path(alvo, caminho: str, valor) -> None:
    if "." in caminho or "[" in caminho:
        base, _, attr = caminho.rpartition(".")
        alvo = alvo.path_resolve(base) if base else alvo
        caminho = attr
    setattr(alvo, caminho, valor)


def degraus(quadros: list[int], valores: list) -> tuple[list[int], list]:
    """Só os quadros onde o valor muda (chaves constantes)."""
    qf, vf = [], []
    for f, v in zip(quadros, valores):
        if not vf or v != vf[-1]:
            qf.append(f)
            vf.append(v)
    return qf, vf


# ====================================================================== luz e cor (E7.9: estilo da fase 1)
CEUS = {"dia": ("#8EC9F2", 1.25, 3.4, 3.0), "tarde": ("#F4C9A2", 1.1, 2.8, 4.0), "nublado": ("#BCCAD6", 1.3, 1.2, 20.0)}
"""ceu: (cor do céu, força, energia do sol, ângulo do sol em graus — sombra nítida)."""


def luz_dia(tipo: str = "dia", rot=(40, 8, -35)) -> None:
    """Exterior de dia (docs/fase1/referencia/cenario.py: luz_dia): céu chapado azul claro, sol forte com sombra
    nítida. Sem rebatida (era ela + o look de contraste que lavavam e estouravam o branco)."""
    cor, forca, sol, ang = CEUS.get(tipo, CEUS["dia"])
    sc = bpy.context.scene
    w = bpy.data.worlds.new("ceu")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = cor4(cor)
    bg.inputs[1].default_value = forca
    d = bpy.data.lights.new("sol", "SUN")
    d.energy = sol
    d.angle = math.radians(ang)
    d.use_shadow = True
    o = ligar(bpy.data.objects.new("sol", d))
    o.rotation_euler = Euler(tuple(math.radians(a) for a in rot))


INTERIOR = {"ambiente": "#F7EEE1", "ambiente_forca": 0.5, "teto_w": 125.0, "rebatida_w": 60.0,
            "rebatida_cor": "#FFE7C4", "sol_janela": 1.8}
"""E7.10: luz de interior calibrada contra a referência (Cycles tem luz rebatida; o EEVEE do kit não): ambiente
creme mais forte, luz de teto mais fraca (o piso claro estourava no branco perto da câmera) e uma REBATIDA — luz de
área no chão virada para cima, cor creme, sem sombra — que faz o papel da luz que volta do piso para o teto e as
paredes (antes saíam cinza)."""


def ceu_na_camera(w, cor: str, forca: float) -> None:
    """E7.10.5: a luz ambiente do interior é creme, mas quem olha pela janela (ou para fora) vê o CÉU: a câmera enxerga a
    cor do céu e o resto da luz não muda."""
    nt = w.node_tree
    bg, out = nt.nodes["Background"], next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
    ceu = nt.nodes.new("ShaderNodeBackground")
    ceu.inputs[0].default_value = cor4(cor)
    ceu.inputs[1].default_value = forca
    lp, mix = nt.nodes.new("ShaderNodeLightPath"), nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(bg.outputs[0], mix.inputs[1])
    nt.links.new(ceu.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])


def luz_interior(c: dict, ceu: str = "dia") -> None:
    """Interior (docs/fase1/referencia/interiores.py: luz_interior): luz de área no teto + sol pela janela + ambiente
    creme + rebatida do chão para o teto (E7.10)."""
    sc = bpy.context.scene
    forca = float(c.get("forca", 1.0))
    w = bpy.data.worlds.new("amb")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = cor4(c.get("ambiente", INTERIOR["ambiente"]))
    bg.inputs[1].default_value = INTERIOR["ambiente_forca"] * forca
    ceu_na_camera(w, CEUS.get(ceu, CEUS["dia"])[0], 1.0)
    cx, cy = c.get("centro", (0.0, 0.0))[:2]
    larg, prof = float(c.get("larg", 5.0)), float(c.get("prof", 4.5))
    reb = bpy.data.lights.new("rebatida", "AREA")
    reb.shape = "RECTANGLE"
    reb.size, reb.size_y = larg * 0.9, prof * 0.9
    reb.energy = INTERIOR["rebatida_w"] * forca * (larg * prof) / 22.0
    reb.color = tuple(lin(INTERIOR["rebatida_cor"])[:3])
    reb.use_shadow = False
    ro = ligar(bpy.data.objects.new("rebatida", reb))
    ro.location = (cx, cy, 0.05)
    ro.rotation_euler = Euler((math.radians(180), 0, 0))  # virada para cima
    if c.get("area", True):
        a = bpy.data.lights.new("luz_teto", "AREA")
        a.energy = INTERIOR["teto_w"] * forca
        a.size = 3.5
        # a sombra suave de uma luz de área grande sai granulada no EEVEE com poucas amostras (testado: 4 e 16):
        # a luz do teto só ilumina; as sombras vêm do sol da janela
        a.use_shadow = False
        o = ligar(bpy.data.objects.new("luz_teto", a))
        cx, cy = c.get("centro", (0.0, 0.0))[:2]
        o.location = (cx, cy - 0.5, float(c.get("alt", 2.8)) - 0.05)
    s = bpy.data.lights.new("sol_janela", "SUN")
    s.energy = INTERIOR["sol_janela"] * forca
    s.angle = math.radians(3)
    o = ligar(bpy.data.objects.new("sol_janela", s))
    o.rotation_euler = Euler((math.radians(55), 0, math.radians(-60)))


def chao(c: dict):
    """Chão chapado (cor da referência; a 2ª cor só quando o programa pede xadrez/variação)."""
    tam = float(c.get("tamanho", 80))
    o = MB._caixa("chao", tam, tam, 0.02)
    o.location = (float(c.get("x", 0)), float(c.get("y", 0)), -0.01)
    m = MB.mat_simples("chao", c.get("cor", "#79C653"), brilho=0.06)
    o.data.materials.append(m)
    return o


def estilo_render(sc, cena: dict) -> None:
    """Cor e EEVEE do kit: view transform Standard SEM look e sem exposição (nada estourado no branco); sombras
    suaves do sol; AO/oclusão de contato do EEVEE Next (horizon scan) quando `ao` (padrão: ligado)."""
    vs = sc.view_settings
    vs.view_transform = "Standard"
    vs.look = "None"
    vs.exposure = 0.0
    vs.gamma = 1.0
    if sc.render.engine != "BLENDER_EEVEE_NEXT":
        return
    ee = sc.eevee
    modo = str(cena.get("ao", "horizonte"))
    try:
        ee.shadow_ray_count = int(cena.get("sombra_raios", 2))
        ee.shadow_step_count = 6
        ee.use_shadow_jitter_viewport = False
    except AttributeError:
        pass
    try:
        if modo == "nenhum":
            ee.use_raytracing = False
        else:
            ee.use_raytracing = True
            ee.ray_tracing_method = "SCREEN"
            ee.ray_tracing_options.resolution_scale = "2"
            ee.ray_tracing_options.use_denoise = True
            ee.fast_gi_method = "GLOBAL_ILLUMINATION" if modo == "gi" else "AMBIENT_OCCLUSION_ONLY"
            ee.use_fast_gi = True
            ee.fast_gi_resolution = "2"
            ee.fast_gi_step_count = 4
            ee.fast_gi_distance = 0.8
            ee.horizon_quality = 0.25
    except (AttributeError, TypeError):
        pass


# ====================================================================== montagem
ALFA_TRANSLUCIDA = 0.22


class Montagem:
    def __init__(self, v, assets, f0: int, f1: int) -> None:
        self.v = v
        self.assets = assets
        self.fps = v.fps
        self.f0, self.f1 = f0, f1
        self.quadros = list(range(f0, f1 + 1))
        self.tempos = [(f - 1) / self.fps for f in self.quadros]
        self.objs: dict[str, dict] = {}
        self.cam = None
        self.cams: list[dict] = []
        self.bonecos: list[Boneco] = []
        self._luzes_halo = 0

    # -------------------------------------------------- tudo
    def montar(self) -> None:
        v = self.v
        mundo = dict(v.mundo or {"dia": True})
        if mundo.get("interior"):
            luz_interior(mundo["interior"], mundo.get("ceu_tipo", "dia"))
        else:
            luz_dia(mundo.get("ceu_tipo", "dia"))
        if v.chao:
            oc = chao(v.chao)
            if mundo.get("chao_oculto"):  # corte lateral: o terreno aparado do kit entra no lugar
                q, vv = degraus(self.quadros, [any(a <= t < b for a, b in mundo["chao_oculto"]) for t in self.tempos])
                for f, h in zip(q, vv):
                    oc.hide_render = h
                    oc.keyframe_insert("hide_render", frame=f)
        n = max(1, self.f1)
        CB.luzes(v.luzes, n, self.fps)
        self.cams = [v.camera(t) for t in self.tempos]
        self.camera()
        for e in v.ents:
            criar = {"peca": self.peca, "caixa": self.caixa, "objeto": self.objeto, "personagem": self.personagem,
                     "animal": self.animal, "seta": self.seta, "fluxo": self.fluxo, "pulso": self.pulso,
                     "rotulo": self.rotulo, "sinal": self.sinal, "vento": self.vento}.get(e.tipo)
            if criar is not None:
                criar(e)
        self.segurados()
        Telas(self).montar()

    # -------------------------------------------------- transformações
    def _estatico(self, e) -> bool:
        return (not e.pos.segs and not e.pos.aditivos and not e.rot.segs and not e.rot.aditivos and not e.esc.segs
                and not e.vis and not e.segurado and not e.dados.get("oculto"))

    def transformar(self, e, raiz, *, rot_base: Euler | None = None, esc_base: Vector | None = None) -> None:
        """Grava posição/rotação/escala (e a visibilidade como escala ~0) do avaliador em cada quadro do trecho."""
        rb = rot_base or Euler((0, 0, 0))
        eb = esc_base or Vector((1, 1, 1))
        raiz.rotation_mode = "XYZ"

        def valores(t: float):
            p = e.posicao(t)
            r = e.rotacao(t)
            s = e.escala(t)
            vis = 1.0 if e.visivel(t) else 1e-4
            return (p, (rb.x + math.radians(r[0]), rb.y + math.radians(r[1]), rb.z + math.radians(r[2])),
                    (eb.x * s[0] * vis, eb.y * s[1] * vis, eb.z * s[2] * vis))

        if self._estatico(e):
            p, r, s = valores(self.tempos[0])
            raiz.location, raiz.rotation_euler, raiz.scale = p, r, s
            return
        vals = [valores(t) for t in self.tempos]
        Faixas.gravar(raiz, "location", self.quadros, [x[0] for x in vals], 3)
        Faixas.gravar(raiz, "rotation_euler", self.quadros, [x[1] for x in vals], 3)
        Faixas.gravar(raiz, "scale", self.quadros, [x[2] for x in vals], 3)

    def opacidade(self, e, mats) -> None:
        """Fade: alfa dos materiais (só quando há fade)."""
        if not any(x[3] == "fade" for x in e.vis):
            return
        ops = [round(e.opacidade(t), 3) for t in self.tempos]
        for m in mats:
            b = m.node_tree.nodes.get("Principled BSDF") if m.node_tree else None
            if b is None:
                continue
            q, vv = degraus(self.quadros, ops)
            Faixas.gravar(b.inputs["Alpha"], "default_value", q, vv, 1)

    # -------------------------------------------------- câmera
    def camera(self) -> None:
        cd = bpy.data.cameras.new("cam")
        cd.sensor_width = KC.SENSOR
        cd.sensor_fit = "AUTO"
        cd.clip_start = 0.05
        cd.clip_end = 300
        cam = ligar(bpy.data.objects.new("cam", cd))
        bpy.context.scene.camera = cam
        cam.rotation_mode = "QUATERNION"
        locs, rots, lentes = [], [], []
        for c in self.cams:
            p = Vector(c["pos"])
            d = Vector(c["mira"]) - p
            q = d.to_track_quat("-Z", "Y") if d.length > 1e-6 else Quaternion()
            locs.append(tuple(p))
            rots.append(tuple(q))
            lentes.append(float(c["lente"]))
        Faixas.gravar(cam, "location", self.quadros, locs, 3)
        Faixas.gravar(cam, "rotation_quaternion", self.quadros, rots, 4)
        q, vv = degraus(self.quadros, lentes)
        Faixas.gravar(cd, "lens", q, vv, 1, constante=True)
        self.cam = cam
        # mesma escala do quadro em todos os quadros: raiz das telas presa à câmera
        tela = vazio("telas")
        tela.parent = cam
        tela.location = (0, 0, -D_TELA)
        escs = []
        for c in self.cams:
            _h, vv2 = KC.fov(float(c["lente"]))
            s = D_TELA * math.tan(vv2)
            escs.append((s, s, s))
        Faixas.gravar(tela, "scale", self.quadros, escs, 3)
        self.tela = tela

    # -------------------------------------------------- cenário
    def peca(self, e) -> None:
        raiz, _ = self.assets.importar(e.dados["modelo"])
        rb = raiz.rotation_euler.copy()
        eb = raiz.scale.copy()
        if e.dados.get("cor"):
            CB.pecas  # (mesmo tingimento do cena_blender)
            for o in [raiz] + list(raiz.children_recursive):
                if o.type == "MESH":
                    for slot in o.material_slots:
                        if slot.material:
                            m = slot.material.copy()
                            bs = m.node_tree.nodes.get("Principled BSDF")
                            if bs:
                                bs.inputs["Base Color"].default_value = CB.cor4(e.dados["cor"])
                                for ln in list(bs.inputs["Base Color"].links):
                                    m.node_tree.links.remove(ln)
                            slot.material = m
        self.transformar(e, raiz, rot_base=rb, esc_base=eb)
        self.objs[e.id] = {"raiz": raiz}

    def caixa(self, e) -> None:
        sx, sy, sz = e.dados["tam"]
        o = MB._caixa(f"caixa_{e.id}", sx, sy, sz)
        for vtx in o.data.vertices:  # origem na base (como o kit)
            vtx.co.z += sz / 2
        m = MB.mat_simples(f"caixa_{e.id}", e.dados["cor"], brilho=0.15)
        o.data.materials.append(m)
        self.transformar(e, o)
        self.objs[e.id] = {"raiz": o, "mats": [m]}

    # -------------------------------------------------- objetos (blueprint)
    def objeto(self, e) -> None:
        bp = e.dados["blueprint"]
        b = MB.Blueprint(bp, {"nome": f"{bp['id']}_{e.id}", "pos": [0, 0, 0], "rot": 0, "escala": 1.0}, max(1, self.f1),
                         self.fps)
        raiz = b.raiz
        if e.cortes:
            b.cortar(bp.get("corte") or {"eixo": "x", "lado": 1, "modo": "remover"})
            for o in b.partes.values():
                for mo in o.modifiers:
                    if mo.type == "BOOLEAN":
                        vals = [1.0 if e.cortado(t) else 0.0 for t in self.tempos]
                        q, vv = degraus(self.quadros, vals)
                        for f, val in zip(q, vv):
                            mo.show_render = bool(val)
                            mo.keyframe_insert("show_render", frame=f)
                            mo.show_viewport = bool(val)
        self.transformar(e, raiz)
        for pid in e.dados["blueprint"].get("sem_sombra") or []:  # teto do cômodo: não tapa o sol da janela
            if pid in b.partes:
                b.partes[pid].visible_shadow = False
        mats_parte = {}
        for pid, o in b.partes.items():
            mats_parte[pid] = [s.material for s in o.material_slots if s.material]
        # materiais próprios por parte (cor/brilho por parte não vaza para as outras partes do mesmo material)
        if e.cores or e.brilhos or any(x[3] == "fade" for x in e.vis):
            for pid, o in b.partes.items():
                novos = []
                for s in o.material_slots:
                    if s.material:
                        s.material = s.material.copy()
                        novos.append(s.material)
                mats_parte[pid] = novos
        if e.dados["blueprint"].get("faiscas"):
            self.faiscas(e, b)
            self.objs[e.id] = {"raiz": raiz, "bp": b}
            return
        self.materiais_animados(e, mats_parte)
        self.halos(e, b)
        self.opacidade(e, [m for ms in mats_parte.values() for m in ms])
        self.pivos_estados(e, b)
        self.translucidas(e, b)
        self.objs[e.id] = {"raiz": raiz, "bp": b}

    def translucidas(self, e, b) -> None:
        """E7.10.4: peças da frente do próprio objeto que ficam translúcidas SÓ no plano que mostra uma peça interna
        dele: uma cópia translúcida aparece no plano e a peça de verdade some nesse intervalo."""
        for a, z, p in self.v.planos_resolvidos():
            if not p.translucida or p.translucida[0] != e.id:
                continue
            for pid in sorted(p.translucida[1]):
                o = b.partes.get(pid)
                if o is None:
                    continue
                c = ligar(o.copy())
                c.data = o.data.copy()
                c.name = f"translucida_{e.id}_{pid}_{int(a * 100)}"
                c.visible_shadow = False
                for s in c.material_slots:
                    if s.material:
                        m = s.material.copy()
                        bs = m.node_tree.nodes.get("Principled BSDF")
                        if bs is not None:
                            bs.inputs["Alpha"].default_value = ALFA_TRANSLUCIDA
                        try:
                            m.surface_render_method = "BLENDED"
                        except AttributeError:
                            m.blend_method = "BLEND"
                        s.link = "DATA"
                        s.material = m
                no_plano = [a <= t < z for t in self.tempos]
                for ob, vals in ((o, no_plano), (c, [not x for x in no_plano])):
                    q, vv = degraus(self.quadros, vals)
                    for f, h in zip(q, vv):
                        ob.hide_render = bool(h)
                        ob.keyframe_insert("hide_render", frame=f)

    def halos(self, e, b) -> None:
        """E7.10: parte emissiva (material com `emissivo` ≥ HALO_MIN_EMISSIVO) ou com brilho()/pulso() ganha HALO —
        uma casca translúcida que brilha em volta e tinge o que está atrás (o EEVEE sem bloom deixava tudo chapado).
        Com brilho()/pulso() o halo acende e apaga junto (fio fino: o pulso fica VISÍVEL). Partes compactas ganham
        também uma luzinha de ponto (sem sombra) que tinge o que está perto."""
        bp = e.dados["blueprint"]
        mats = bp.get("materiais") or {}
        partes_brilho = {x[2] for x in e.brilhos}
        for p in bp.get("partes") or []:
            pid = p["id"]
            o = b.partes.get(pid)
            if o is None:
                continue
            md = mats.get(p.get("material")) or {}
            if md.get("vidro"):
                continue
            emis = float(md.get("emissivo", 0.0) or 0.0)
            animado = None in partes_brilho or pid in partes_brilho
            if emis < HALO_MIN_EMISSIVO and not animado:
                continue
            dims = [d for d in o.dimensions if d > 1e-6] or [0.1]
            if min(dims) > 0.6:  # parte grande e grossa (parede, casco): não ganha halo
                continue
            base = min(1.0, 0.35 + emis / 4.0) if emis >= HALO_MIN_EMISSIVO else 0.0
            cor = str(md.get("cor") or "#FFFFFF")
            compacta = max(dims) < 0.6
            d3 = sorted(o.dimensions)
            if compacta and d3[2] < 2.5 * max(1e-6, d3[1]):  # LED, lâmpada: bola de luz voltada para a câmera
                mh = mat_disco(f"halo_{e.id}_{pid}", cor, base)
                self.disco_na_parte(o, b.raiz, f"halo_{e.id}_{pid}", mh, d3)
            else:
                mh = mat_halo(f"halo_{e.id}_{pid}", cor, base)
                if casca_halo(o, f"halo_{e.id}_{pid}", mh) is None:
                    continue
            luz = None
            if compacta and self._luzes_halo < MAX_LUZES_HALO:
                self._luzes_halo += 1
                luz = luz_halo(o, f"luz_halo_{e.id}_{pid}", cor, 6.0 * base)
            if animado:
                brs = [e.brilho_em(t, pid) for t in self.tempos]
                vals = [min(1.0, 0.5 + float(x) / 8.0) if x is not None else base for x in brs]
                q, vv = degraus(self.quadros, vals)
                Faixas.gravar(mh.node_tree.nodes["forca"].outputs[0], "default_value", q, vv, 1, constante=True)
                if luz is not None:
                    Faixas.gravar(luz.data, "energy", q, [6.0 * x for x in vv], 1, constante=True)

    def disco_na_parte(self, o, raiz, nome: str, mat, dims) -> None:
        """Disco de brilho no centro da parte, um pouco à frente dela (na direção da câmera); some junto com a raiz."""
        meio = vazio(f"{nome}_meio")
        meio.parent = o
        cantos = [Vector(c) for c in o.bound_box]
        meio.location = sum(cantos, Vector()) / 8
        R = dims[2] / 2 + KM.clamp(dims[2] * 1.1, 0.03, 0.16)
        h = disco(nome, mat, 0.0)
        for vtx in h.data.vertices:
            vtx.co.z = (dims[0] / 2 + 0.012) / R
        h.scale = (R, R, R)
        base = vazio(f"{nome}_base")  # acompanha a visibilidade (escala ~0) do objeto
        base.constraints.new("COPY_SCALE").target = raiz
        base.constraints.new("COPY_LOCATION").target = meio
        h.parent = base
        self._billboard(h)

    def faiscas(self, e, b) -> None:
        """E7.10.4: choque FORTE — raios de núcleo branco e borda amarela (cor exata de tela), que trocam de forma a cada
        2 quadros (3 desenhos), com um clarão amarelo atrás."""
        d = e.dados["blueprint"]["faiscas"]
        for o in b.partes.values():
            o.hide_render = True
        raio = float(d["raio"])
        cor = str(d["cor"])
        m = mat_faisca(f"faisca_{e.id}", cor)
        grossura = 0.024 * KM.clamp(raio / 0.35, 0.6, 1.5)
        frente = vazio(f"faisca_frente_{e.id}")  # o desenho fica de frente para a câmera, na FRENTE do corpo
        frente.parent = b.raiz
        self._billboard(frente)
        for k in range(3):
            bp = KK.faiscas(int(d["n"]) + k, raio * (1.0, 1.18, 0.9)[k], cor, int(d["semente"]) + 11 * k)
            cu = bpy.data.curves.new(f"faisca_{e.id}_{k}", "CURVE")
            cu.dimensions = "3D"
            cu.bevel_depth = grossura
            cu.bevel_resolution = 3
            cu.use_fill_caps = True
            for p in bp["partes"]:
                sp = cu.splines.new("POLY")
                sp.points.add(len(p["pontos"]) - 1)
                n = len(p["pontos"])
                for i, q in enumerate(p["pontos"]):
                    ab = 1.0 + 0.5 * (1 - i / (n - 1))  # começa mais longe do centro: não risca o rosto
                    sp.points[i].co = (q[0] * ab, q[2] * ab, 0.3 * q[1] + 0.45 * raio, 1.0)
                    sp.points[i].radius = 1.0 - 0.75 * i / (n - 1)  # afina na ponta
            cu.materials.append(m)
            o = ligar(bpy.data.objects.new(f"faisca_{e.id}_{k}", cu))
            o.parent = frente
            o.visible_shadow = False
            q, vv = degraus(self.quadros, [(f // 2) % 3 != k or not e.visivel(t) for f, t in zip(self.quadros, self.tempos)])
            for f, h in zip(q, vv):
                o.hide_render = h
                o.keyframe_insert("hide_render", frame=f)
        g = disco(f"faisca_luz_{e.id}", mat_disco(f"faisca_luz_{e.id}", cor, 0.45), -0.7 * raio)
        g.parent = frente  # atrás do corpo: realça o contorno sem lavar as cores dele
        g.scale = (raio * 1.9,) * 3

    def materiais_animados(self, e, mats_parte: dict) -> None:
        if not e.cores and not e.brilhos:
            return
        for pid, mats in mats_parte.items():
            cores = [e.cor_em(t, pid) for t in self.tempos]
            brilhos = [e.brilho_em(t, pid) for t in self.tempos]
            for m in mats:
                b = m.node_tree.nodes.get("Principled BSDF")
                if b is None:
                    continue
                base = tuple(b.inputs["Base Color"].default_value)
                emis0 = float(b.inputs["Emission Strength"].default_value)
                if any(c is not None for c in cores):
                    vals = [cor4(c) if c else base for c in cores]
                    q, vv = degraus(self.quadros, vals)
                    Faixas.gravar(b.inputs["Base Color"], "default_value", q, vv, 4, constante=True)
                if any(x is not None for x in brilhos):
                    cor_em = [cor4(c) if c else base for c in cores]
                    q, vv = degraus(self.quadros, cor_em)
                    Faixas.gravar(b.inputs["Emission Color"], "default_value", q, vv, 4, constante=True)
                    vals = [float(x) if x is not None else emis0 for x in brilhos]
                    q, vv = degraus(self.quadros, vals)
                    Faixas.gravar(b.inputs["Emission Strength"], "default_value", q, vv, 1, constante=True)

    def pivos_estados(self, e, b) -> None:
        """Peças articuladas (abrir/fechar/girar_peca) e ESTADOS do blueprint no tempo."""
        bp = e.dados["blueprint"]
        por_alvo: dict[str, list] = {}
        for t0, t1, peca, eixo, val, curva, continuo in e.pivos:
            por_alvo.setdefault(peca, []).append(("pivo", t0, t1, eixo, val, curva, continuo))
        for t, nome in e.estados:
            for acao in (bp.get("estados") or {}).get(nome, []):
                por_alvo.setdefault(acao["alvo"], []).append(("estado", t, acao))
        for alvo, itens in por_alvo.items():
            o = b.alvo(alvo)
            if o is None:
                continue
            o.rotation_mode = "XYZ"
            rot0 = Euler(o.rotation_euler)
            loc0 = Vector(o.location)

            def rot_em(t: float):
                r = [rot0.x, rot0.y, rot0.z]
                dl = Vector((0, 0, 0))
                for it in itens:
                    if it[0] == "pivo":
                        _k, t0, t1, eixo, val, curva, continuo = it
                        i = "xyz".index(eixo)
                        if t < t0:
                            continue
                        if continuo:
                            r[i] += 2 * math.pi * val * (min(t, t1) - t0)
                        else:
                            u = 1.0 if t >= t1 or t1 <= t0 else KM.curva(curva)((t - t0) / (t1 - t0))
                            r[i] += math.radians(val) * u
                    else:
                        _k, ts, acao = it
                        if t < ts:
                            continue
                        u = KM.CURVAS["suave"](min(1.0, (t - ts) / 0.6))
                        if "rot" in acao:
                            for i in range(3):
                                r[i] += math.radians(float(acao["rot"][i])) * u
                        if "mover" in acao:
                            dl += Vector(acao["mover"]) * u
                        if "girar" in acao:
                            r["xyz".index(acao["girar"])] += 2 * math.pi * float(acao.get("rps", 2.0)) * (t - ts)
                return tuple(r), tuple(loc0 + dl)

            vals = [rot_em(t) for t in self.tempos]
            Faixas.gravar(o, "rotation_euler", self.quadros, [x[0] for x in vals], 3)
            Faixas.gravar(o, "location", self.quadros, [x[1] for x in vals], 3)
            for it in itens:
                if it[0] == "estado":
                    acao = it[2]
                    if "esconder" in acao:
                        for ob in [o] + list(o.children_recursive):
                            vals_h = [bool(acao["esconder"]) if t >= it[1] else ob.hide_render for t in self.tempos]
                            q, vv = degraus(self.quadros, vals_h)
                            for f, h in zip(q, vv):
                                ob.hide_render = h
                                ob.keyframe_insert("hide_render", frame=f)
                    if "emissivo" in acao:
                        for slot in getattr(o, "material_slots", []):
                            if slot.material:
                                slot.material = slot.material.copy()
                                bs = slot.material.node_tree.nodes.get("Principled BSDF")
                                bs.inputs["Emission Color"].default_value = bs.inputs["Base Color"].default_value
                                vals_e = [float(acao["emissivo"]) if t >= it[1] else 0.0 for t in self.tempos]
                                q, vv = degraus(self.quadros, vals_e)
                                Faixas.gravar(bs.inputs["Emission Strength"], "default_value", q, vv, 1, constante=True)

    # -------------------------------------------------- personagens e animais
    def personagem(self, e) -> None:
        b = Boneco(self, e)
        self.bonecos.append(b)
        self.objs[e.id] = {"raiz": b.lugar, "boneco": b}

    def animal(self, e) -> None:
        d = e.dados
        if d.get("modelo") and ("animal_" + d["modelo"]) in self.assets.man["modelos"]:
            raiz, objs = self.assets.importar("animal_" + d["modelo"])
            arm = next((o for o in objs if o.type == "ARMATURE"), None)
            rb, eb = raiz.rotation_euler.copy(), raiz.scale.copy()
            # os animais do pacote olham para +Y no glTF da fazenda: gira 180° para a convenção do kit (-Y)
            rb = Euler((rb.x, rb.y, rb.z + math.pi))
            self.transformar(e, raiz, rot_base=rb, esc_base=eb)
            if arm is not None:
                mapa = {"parado": "Idle", "andar": "Walk", "correr": "Run", "pular": "Jump", "cair": "Death",
                        "comer": "Idle", "sentar": "Idle", "feliz": "Jump"}
                janelas = [(a, b, mapa.get(n, "Idle")) for a, b, n in e.dados.get("anims", [])] or [(0.0, None, "Idle")]
                normalizar_quats([a for a in bpy.data.actions if a.name.split("|")[-1] in set(mapa.values())],
                                 achar_acao("Idle", prefer=arm))
                nla(arm, janelas, self, lambda nome: achar_acao(nome, prefer=arm) or achar_acao("Idle", prefer=arm))
            self.objs[e.id] = {"raiz": raiz}
            return
        m = MB.Mascote({"id": e.id, "cores": {"pelo": "#C98A4B", "pelo2": "#F2DDBB", "detalhe": "#5A3418"},
                        "sem_coleira": True, "animacao": "parado", "escala": 1.0}, self.fps, max(1, self.f1))
        if m.raiz.animation_data:
            m.raiz.animation_data_clear()
        self.transformar(e, m.raiz)
        self.objs[e.id] = {"raiz": m.raiz}

    def segurados(self) -> None:
        """Coisas na mão de um personagem: posição da MÃO de verdade (osso), quadro a quadro."""
        alvos = [e for e in self.v.ents if e.segurado and e.id in self.objs]
        if not alvos:
            return
        sc = bpy.context.scene
        pos = {e.id: [] for e in alvos}
        for f, t in zip(self.quadros, self.tempos):
            sc.frame_set(f)
            for e in alvos:
                p = None
                for a, b, quem, mao in e.segurado:
                    if a <= t < b and quem in self.objs and "boneco" in self.objs[quem]:
                        p = self.objs[quem]["boneco"].mao(mao)
                pos[e.id].append(tuple(p) if p is not None else tuple(e.posicao(t)))
        for e in alvos:
            raiz = self.objs[e.id]["raiz"]
            Faixas.gravar(raiz, "location", self.quadros, pos[e.id], 3)

    # -------------------------------------------------- efeitos 3D
    def seta(self, e) -> None:
        d = e.dados
        r = d["espessura"] / 2
        haste = MB._cilindro(f"seta_haste_{e.id}", r, r, 0.74, 12)
        for vtx in haste.data.vertices:  # cilindro em Z (0 → 0,74), girado para Y
            vtx.co = Vector((vtx.co.x, vtx.co.z + 0.37, -vtx.co.y))
        ponta = MB._cilindro(f"seta_ponta_{e.id}", r * 2.6, r * 2.6, 0.26, 16, raio_topo=0.0)
        for vtx in ponta.data.vertices:
            vtx.co = Vector((vtx.co.x, vtx.co.z + 0.74 + 0.13, -vtx.co.y))
        m = MB.mat_simples(f"seta_{e.id}", d["cor"], brilho=0.5, emissivo=0.6)
        raiz = vazio(f"seta_{e.id}")
        for o in (haste, ponta):
            o.data.materials.append(m)
            o.parent = raiz
            for p in o.data.polygons:
                p.use_smooth = True
        raiz.rotation_mode = "QUATERNION"
        locs, rots, escs = [], [], []
        ini = min(x[0] for x in e.vis if x[1] == "aparecer")
        for t in self.tempos:
            a, b = pontas_seta(e, t)
            A, B = Vector(a), Vector(b)
            dv = B - A
            L = dv.length
            cresce = KM.CURVAS["freia"](KM.clamp((t - ini) / 0.35, 0.0, 1.0))
            vis = e.visivel(t)
            q = dv.to_track_quat("Y", "Z") if L > 1e-6 else Quaternion()
            locs.append(tuple(A))
            rots.append(tuple(q))
            k = max(1e-4, L * cresce) if vis else 1e-4
            escs.append((1.0 if vis else 1e-4, k, 1.0 if vis else 1e-4))
        Faixas.gravar(raiz, "location", self.quadros, locs, 3)
        Faixas.gravar(raiz, "rotation_quaternion", self.quadros, rots, 4)
        Faixas.gravar(raiz, "scale", self.quadros, escs, 3)
        self.objs[e.id] = {"raiz": raiz}

    def fluxo(self, e) -> None:
        d = e.dados
        n = int(d["n"])
        c0, c1 = lin(d["cor"]), lin(d["cor_final"])
        ini = min(x[0] for x in e.vis if x[1] == "aparecer")
        m = MB.mat_simples(f"fluxo_{e.id}", d["cor"], emissivo=3.0, objeto_cor=True)
        tam = d["tamanho"]
        objs = []
        mh = mat_disco(f"fluxo_halo_{e.id}", None, 0.7, objeto_cor=True)  # cada partícula com brilho em volta
        halos_f = []
        for k in range(n):
            o = MB._esfera(f"fluxo_{e.id}_{k}", tam / 2, tam / 2, tam / 2, 10, 6)
            o.data.materials.append(m)
            for p in o.data.polygons:
                p.use_smooth = True
            objs.append(o)
            h = disco(f"fluxo_halo_{e.id}_{k}", mh)
            h.parent = o
            h.scale = (tam * 1.6,) * 3
            self._billboard(o)  # a bolinha é redonda: girar para a câmera só vira o disco
            halos_f.append(h)
        locs = [[] for _ in range(n)]
        cores = [[] for _ in range(n)]
        escs = [[] for _ in range(n)]
        for c_cam, t in zip(self.cams, self.tempos):
            vis = e.visivel(t)
            pts = [KM.v3(_pos(p, t)) for p in d["caminho"]]
            tv = math.tan(KC.fov(float(c_cam["lente"]))[1])
            L = max(1e-3, KM.comprimento(pts))
            rostos = rostos_na_frente(self.v, t, c_cam) if vis else []
            for k in range(n):
                s = (k / n * L + d["velocidade"] * (t - ini)) % L
                p, _dir = KM.ponto_no_caminho(pts, s)
                u = s / L
                borda = min(1.0, s / 0.15, (L - s) / 0.15)
                locs[k].append(p)
                cores[k].append(tuple(c0[i] + (c1[i] - c0[i]) * u for i in range(3)) + (1.0,))
                kk = max(1e-4, borda) if vis else 1e-4
                dist = max(0.05, (Vector(p) - Vector(c_cam["pos"])).length)
                frac = tam / (2 * dist * tv)  # E7.7a.2 (2/2): nunca uma bola gigante na frente da câmera
                if frac > TELA_MAX_PARTICULA:
                    kk *= TELA_MAX_PARTICULA / frac
                kk = max(1e-4, kk * livre_do_rosto(rostos, c_cam, p))  # E7.10.4: nunca por cima dos olhos
                escs[k].append((kk, kk, kk))
        for k, o in enumerate(objs):
            Faixas.gravar(o, "location", self.quadros, locs[k], 3)
            Faixas.gravar(o, "color", self.quadros, cores[k], 4)
            Faixas.gravar(halos_f[k], "color", self.quadros, cores[k], 4)
            Faixas.gravar(o, "scale", self.quadros, escs[k], 3)
        self.objs[e.id] = {"raiz": objs[0] if objs else None}

    def vento(self, e) -> None:
        """E7.10.5: AR — as faixas de kit/vento.py (as mesmas que o ensaio mede), translúcidas, com listras claras que
        correm e pontas de seta andando por cima. A malha é refeita quando a câmera ou o caminho mudam."""
        d = e.dados
        ini = min(x[0] for x in e.vis if x[1] == "aparecer")
        vel = d["velocidade"]
        mf, val_f, alfa_f = mat_vento(f"vento_{e.id}", d["cor"])
        ms, _v, alfa_s = mat_vento(f"vento_seta_{e.id}", d["cor"], seta=True)
        planos = self.v.planos_resolvidos()
        chaves, atual, ant = [], None, None
        for f, t, cam in zip(self.quadros, self.tempos, self.cams):
            if not e.visivel(t):
                atual = ant = None
                continue
            k = next((i for i, (a, b, _p) in enumerate(planos) if a <= t < b), 0)
            if KW.nivel(e, t)[0] <= 0:  # E7.10.6: neste plano o vento não é o assunto
                atual = ant = None
                continue
            pts = KW.pontos(e, t) + [x.posicao(t) for x in self.v.ents if x.tipo == "personagem" and x.em_cena(t)]
            pos, mira = Vector(cam["pos"]), Vector(cam["mira"])
            if ant is not None:
                k0, pts0, pos0, mira0 = ant
                d0 = max(0.3, (pos0 - mira0).length)
                if (k != k0 or len(pts) != len(pts0) or max(KM.norma(KM.sub(x, y)) for x, y in zip(pts, pts0)) > 0.03
                        or (pos - pos0).length > 0.05 * d0 or (mira - mira0).length > 0.05 * d0):
                    ant = None
            if ant is None:
                atual = {"fx": KW.faixas(e, t, cam), "ini": f, "fim": f, "cam": cam, "gente": KW.corpos(self.v, t, cam)}
                chaves.append(atual)
                ant = (k, pts, pos, mira)
            atual["fim"] = f
        for n, c in enumerate(chaves):
            o = self._malha_vento(f"vento_{e.id}_{n}", c, mf)
            self._so_entre(o, c["ini"], c["fim"])
        # pontas de seta (KW.pontas: as mesmas que o ensaio mede): poucas, do tamanho da faixa em cada ponto
        por_quadro = {f: c for c in chaves for f in range(c["ini"], c["fim"] + 1)}
        lugar = [KW.pontas(e, c["fx"], t, c["cam"], c["gente"]) if (c := por_quadro.get(f)) else []
                 for f, t in zip(self.quadros, self.tempos)]
        for j in range(max((len(x) for x in lugar), default=0)):
            s = poligono(f"vento_ponta_{e.id}_{j}", list(KW.FORMA_PONTA), ms)
            s.visible_shadow = False
            s.rotation_mode = "QUATERNION"
            locs, rots, escs = [], [], []
            for f, t, ps in zip(self.quadros, self.tempos, lugar):
                k = ps[j]["k"] * e.opacidade(t) if j < len(ps) else 0.0
                if k <= 1e-4:
                    locs.append((0.0, 0.0, -50.0))
                    rots.append(rots[-1] if rots else (1.0, 0.0, 0.0, 0.0))
                    escs.append((1e-4,) * 3)
                    continue
                p, tg = Vector(ps[j]["p"]), Vector(ps[j]["tg"])
                z = (Vector(por_quadro[f]["cam"]["pos"]) - p).normalized()
                x = tg - z * tg.dot(z)
                x = x.normalized() if x.length > 0.1 else Vector(ps[j]["lado"]).cross(z).normalized()
                locs.append(tuple(p + z * 0.02))
                rots.append(tuple(Matrix((x, z.cross(x), z)).transposed().to_quaternion()))
                escs.append((k,) * 3)
            Faixas.gravar(s, "location", self.quadros, locs, 3)
            Faixas.gravar(s, "rotation_quaternion", self.quadros, rots, 4)
            Faixas.gravar(s, "scale", self.quadros, escs, 3)
            for fc in _curvas(s.animation_data):  # a ponta salta do fim para o começo: sem quadro no meio
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
        Faixas.gravar(val_f.outputs[0], "default_value", self.quadros, [vel * (t - ini) for t in self.tempos], 1)
        for a in (alfa_f, alfa_s):
            q, vv = degraus(self.quadros, [round(e.opacidade(t), 3) for t in self.tempos])
            Faixas.gravar(a.outputs[0], "default_value", q, vv, 1)
        self.objs[e.id] = {"raiz": None}

    def _malha_vento(self, nome: str, c: dict, mat):
        """Uma malha com todas as faixas: em cada ponto, 5 colunas (a borda some suave), com 'andou' e 'alfa'."""
        colunas = KW.COLUNAS
        verts, faces, andou, alfa = [], [], [], []
        for fx in c["fx"]:
            base = len(verts)
            for p, ld, m, s, alfas in zip(fx["meio"], fx["lado"], fx["meia"], fx["s"], fx["alfa"]):
                alfa.extend(alfas)
                for x in colunas:
                    verts.append(KM.soma(p, KM.esc(ld, x * m)))
                    andou.append(s)
            nc = len(colunas)
            for i in range(len(fx["s"]) - 1):
                for j in range(nc - 1):
                    q = base + i * nc + j
                    faces.append((q, q + 1, q + nc + 1, q + nc))
        me = bpy.data.meshes.new(nome)
        me.from_pydata(verts, [], faces)
        for n, vals in (("andou", andou), ("alfa", alfa)):
            at = me.attributes.new(n, "FLOAT", "POINT")
            at.data.foreach_set("value", vals)
        me.materials.append(mat)
        o = ligar(bpy.data.objects.new(nome, me))
        o.visible_shadow = False
        return o

    def _so_entre(self, o, f0: int, f1: int) -> None:
        """Só aparece nos quadros f0…f1."""
        for f, h in ((f0 - 1, True), (f0, False), (f1 + 1, True)):
            o.hide_render = h
            o.keyframe_insert("hide_render", frame=f)

    def _billboard(self, o) -> None:
        c = o.constraints.new("TRACK_TO")
        c.target = self.cam
        c.track_axis = "TRACK_Z"
        c.up_axis = "UP_Y"

    def _escala_tela(self, p, frac: float) -> float:
        """Escala para algo no ponto p ocupar `frac` da altura da tela neste quadro."""
        return 1.0

    def _na_tela(self, e, raiz, lugares, frac_altura: float, perto: float) -> None:
        """Gráfico 3D no ponto da TELA que kit/lugar.py deu para cada quadro, a `perto` metros da câmera."""
        locs, escs = [], []
        for f, c, t in zip(self.quadros, self.cams, self.tempos):
            xy = lugares.get(KP.quadro(self.v, t))
            if xy is None or not e.visivel(t):
                locs.append(locs[-1] if locs else (0.0, 0.0, -50.0))
                escs.append((1e-4,) * 3)
                continue
            tv = math.tan(KC.fov(float(c["lente"]))[1])
            fr, dr, cima = KC.base_camera(c)[:3]
            p = KM.soma(c["pos"], KM.esc(KM.soma(fr, KM.soma(KM.esc(dr, xy[0] * tv), KM.esc(cima, xy[1] * tv))), perto))
            locs.append(tuple(p))
            escs.append((max(1e-4, 2 * perto * tv * frac_altura * e.escala(t)[0]),) * 3)
        Faixas.gravar(raiz, "location", self.quadros, locs, 3)
        Faixas.gravar(raiz, "scale", self.quadros, escs, 3)

    def pulso(self, e) -> None:
        d = e.dados
        anel = MB._toro(f"pulso_{e.id}", 0.5, 0.05, 72, 12)
        m = mat_tela(f"pulso_{e.id}", d["cor"], alfa=0.85)
        anel.data.materials.append(m)
        anel.rotation_euler = Euler((math.radians(90), 0, 0))
        for p in anel.data.polygons:
            p.use_smooth = True
        raiz = vazio(f"pulso_raiz_{e.id}")
        anel.parent = raiz
        g = disco(f"pulso_halo_{e.id}", mat_disco(f"pulso_halo_{e.id}", d["cor"], 0.75, centro=0.66, largura=0.34))
        g.parent = raiz
        g.scale = (0.76, 0.76, 0.76)  # o anel (raio 0,5) fica em 0,66 do disco; o brilho some antes da borda
        self._billboard(raiz)
        anel.rotation_euler = Euler((0, 0, 0))
        alvo = d["alvo"]
        per = 1.0 / max(0.2, d["hz"])
        ini = min(x[0] for x in e.vis if x[1] == "aparecer")
        locs, escs = [], []
        for c, t in zip(self.cams, self.tempos):
            if hasattr(alvo, "_e"):
                p = alvo._e.caixa(t)[0]
                r = 0.55 * max(alvo._e.caixa(t)[1])
            else:
                p, r = KM.v3(_pos(alvo, t)), 0.4
            u = ((t - ini) % per) / per
            k = r * (0.8 + 1.4 * u) if e.visivel(t) else 1e-4
            dist = max(0.05, (Vector(p) - Vector(c["pos"])).length)
            k_max = TELA_MAX_PULSO * 2 * dist * math.tan(KC.fov(float(c["lente"]))[1]) / 1.12
            k = min(k, max(1e-4, k_max))
            locs.append(tuple(p))
            escs.append((k, k, k))
        Faixas.gravar(raiz, "location", self.quadros, locs, 3)
        Faixas.gravar(raiz, "scale", self.quadros, escs, 3)
        self.objs[e.id] = {"raiz": raiz}

    def rotulo(self, e) -> None:
        d = e.dados
        raiz = vazio(f"rotulo_{e.id}")
        t = com_contorno(f"rot_txt_{e.id}", d["texto"], 0.5, d["cor"])
        t.parent = raiz
        # E7.10.5: fundo opaco (como a caixa_info): um fio, uma grade ou o trilho da cortina não riscam mais o texto
        w = KL.largura(d["texto"]) * 0.5 * 0.86 + 0.34
        f = poligono(f"rot_fundo_{e.id}", ret_arred(w, 0.74, 0.16), mat_tela(f"rot_fundo_{e.id}", FUNDO_CAIXA))
        f.location = (0, 0, -0.004)
        f.visible_shadow = False
        f.parent = raiz
        self._billboard(raiz)
        # E7.10.6: o lugar na tela vem de kit/lugar.py (inteiro na tela, fora da legenda, sem pular), perto da câmera:
        # nada do cenário passa na frente dele
        self._na_tela(e, raiz, KP.rotulo(self.v, e, w * 0.075), 0.075, ROTULO_PERTO)
        self.objs[e.id] = {"raiz": raiz}

    def sinal(self, e) -> None:
        d = e.dados
        raiz = vazio(f"sinal_{e.id}")
        s = d["simbolo"]
        if s in ("?", "!"):
            t = com_contorno(f"sinal_txt_{e.id}", s, 1.0, d["cor"])
            t.parent = raiz
        elif s == "suor":
            for i, (x, y) in enumerate(((-0.25, 0.1), (0.3, -0.1))):
                g = poligono(f"suor_{e.id}_{i}", [(0, 0.25)] + elipse(0.13, 0.16, 12, 0, 0)[7:] + elipse(0.13, 0.16, 12, 0, 0)[:6],
                             mat_tela(f"suor_{e.id}", d["cor"]))
                g.location = (x, y, 0)
                g.parent = raiz
        else:
            for i in range(3):
                st = poligono(f"estrela_{e.id}_{i}", estrela(0.18), mat_tela(f"estrela_{e.id}_{i}", d["cor"]))
                a = 2 * math.pi * i / 3
                st.location = (0.45 * math.cos(a), 0.18 * math.sin(a), 0)
                st.parent = raiz
            raiz.rotation_mode = "XYZ"
        self._billboard(raiz)
        # E7.10.6: o lado é decidido uma vez por plano (kit/lugar.py) e nada passa na frente dele, nem o rótulo
        self._na_tela(e, raiz, KP.sinal(self.v, e), 0.09, SINAL_PERTO)
        self.objs[e.id] = {"raiz": raiz}


# ====================================================================== animação de esqueleto (NLA)
def achar_acao(nome: str, prefer=None):
    for a in bpy.data.actions:
        if a.name == nome or a.name.split("|")[-1] == nome:
            return a
    return None


def _slot(strip, act) -> None:
    CB._slot(strip, act)


def curvas_quat(act) -> dict[str, list]:
    """{osso: [as 4 curvas da rotação (w, x, y, z)]} da ação; só os ossos com as 4 e com as chaves nos mesmos quadros."""
    por: dict[str, dict[int, object]] = {}
    for fc in act.fcurves:
        dp = fc.data_path
        if dp.startswith('pose.bones["') and dp.endswith('"].rotation_quaternion'):
            por.setdefault(dp[12:dp.index('"]')], {})[fc.array_index] = fc
    return {o: [c[i] for i in range(4)] for o, c in por.items()
            if len(c) == 4 and len({len(f.keyframe_points) for f in c.values()}) == 1}


def quat_em(fcs, quadro: float) -> tuple:
    return tuple(fc.evaluate(quadro) for fc in fcs)


def _trocar_sinal(fcs, sinais) -> None:
    if all(x > 0 for x in sinais):
        return
    for fc in fcs:
        for kp, sg in zip(fc.keyframe_points, sinais):
            if sg < 0:
                kp.co.y, kp.handle_left.y, kp.handle_right.y = -kp.co.y, -kp.handle_left.y, -kp.handle_right.y
        fc.update()


def normalizar_quats(acoes, referencia) -> None:
    """E7.10.5 — o "coice": no pacote, o mesmo osso tem o quatérnio com o SINAL trocado de uma ação para outra (a coxa
    direita do Walk_Loop contra a do Idle_Loop). Aqui, em todas as ações, cada osso fica com o sinal contínuo e do
    mesmo lado do primeiro quadro da ``referencia``. A pose não muda (q = -q)."""
    ref = {o: quat_em(f, referencia.frame_range[0]) for o, f in curvas_quat(referencia).items()} if referencia else {}
    for act in acoes:
        for osso, fcs in curvas_quat(act).items():
            qs = [tuple(fc.keyframe_points[k].co.y for fc in fcs) for k in range(len(fcs[0].keyframe_points))]
            _trocar_sinal(fcs, KM.sinais_continuos(qs, ref.get(osso)))


class Pilha:
    """As faixas já montadas de um esqueleto: sabe a rotação de um osso (a crua, com o sinal) em qualquer quadro."""

    def __init__(self) -> None:
        self.itens: list[tuple] = []

    def por(self, act, inicio: float, esc: float, loop: bool) -> None:
        self.itens.append((curvas_quat(act), inicio, esc, *act.frame_range, loop))

    def quat(self, osso: str, quadro: float):
        for curvas, inicio, esc, a, b, loop in reversed(self.itens):
            if osso in curvas:
                x = max(0.0, (quadro - inicio) / esc)
                x = x % max(1.0, b - a) if loop else min(x, b - a)
                return quat_em(curvas[osso], a + x)
        return None


def acao_do_mesmo_lado(act, pilha: Pilha, inicio: float, mist: float, esc: float):
    """A ação que vai entrar misturada por cima da ``pilha``: se, durante a mistura, algum osso ainda estiver do lado
    oposto (o par de poses fica a mais de 180° uma da outra em quatérnio), devolve uma cópia com o sinal dele trocado."""
    meio = inicio + mist / 2
    vira = []
    for osso, fcs in curvas_quat(act).items():
        q0 = pilha.quat(osso, meio)
        if q0 is not None and sum(x * y for x, y in zip(q0, quat_em(fcs, act.frame_range[0] + mist / 2 / esc))) < 0:
            vira.append(osso)
    if not vira:
        return act
    copia = act.copy()
    copia.name = act.name + "_lado"
    curvas = curvas_quat(copia)
    for osso in vira:
        _trocar_sinal(curvas[osso], [-1] * len(curvas[osso][0].keyframe_points))
    return copia


def nla(arm, janelas, mont: Montagem, achar) -> Pilha:
    """Janelas [(t0, t1|None, nome da ação)] → faixas NLA: cada janela numa faixa acima da anterior, com mistura na
    entrada (a mais nova vence ao começar e segura a última pose até a próxima). Devolve a pilha montada."""
    arm.animation_data_create()
    arm.animation_data.action = None
    fps = mont.fps
    fim_video = mont.v.duracao
    pilha = Pilha()
    ordem = sorted(janelas, key=lambda j: j[0])
    for i, (a, b, nome) in enumerate(ordem):
        prox = ordem[i + 1][0] if i + 1 < len(ordem) else fim_video
        fim = b if b is not None else prox
        partes = nome.split(">") if ">" in nome else [nome]
        t = a
        for k, pn in enumerate(partes):
            act = achar(pn)
            if act is None:
                continue
            ultimo = k == len(partes) - 1
            ini, fimq = act.frame_range
            dur_q = max(1.0, fimq - ini)
            esc = fps / FPS_PACOTE
            q0 = int(round(1 + t * fps))
            mist = min(5.0, max(0.0, (fim - t) * fps / 3)) if i + k > 0 else 0.0
            if mist > 0:
                act = acao_do_mesmo_lado(act, pilha, q0, mist, esc)
            tr = arm.animation_data.nla_tracks.new()
            tr.name = f"{i}_{k}_{pn}"
            st = tr.strips.new(act.name, q0, act)
            st.scale = esc
            loop = ultimo and pn not in UMA_VEZ and ANIMACOES.get(_kit_nome(nome), {}).get("loop", True)
            if ultimo and loop:
                st.repeat = max(1.0, ((fim - t) * fps + 2) / (dur_q * esc))
            st.extrapolation = "HOLD_FORWARD" if i + k > 0 else "HOLD"
            if i + k > 0:
                st.blend_in = mist
            _slot(st, act)
            pilha.por(act, q0, esc, bool(loop))
            t += dur_q * esc / fps
    return pilha


_ACAO_PARA_KIT = {}
UMA_VEZ = {"Death", "Jump", "Death01", "Hit_Head", "Hit_Chest", "Hit_Knockback", "LayToIdle", "PickUp_Table", "Interact",
           "Sitting_Enter", "Sitting_Exit", "Yes", "OverhandThrow", "Farm_PlantSeed", "Farm_Harvest", "Chest_Open",
           "Consume", "Jump_Start", "Jump_Land"}
"""Ações que tocam uma vez e seguram a última pose (cair não repete)."""


def _kit_nome(acao: str) -> str:
    if not _ACAO_PARA_KIT:
        for k, v in ANIMACOES.items():
            _ACAO_PARA_KIT.setdefault(v["acao"], k)
    return _ACAO_PARA_KIT.get(acao, "parado")


# ====================================================================== boneco (E7.9: receita da fase 1)
class Materiais:
    """Materiais da receita (kit/boneco.py: materiais()), um conjunto por personagem."""

    def __init__(self, pref: str, specs: dict) -> None:
        self.pref = pref
        self.specs = specs
        self.cache: dict = {}

    def __call__(self, chave: str):
        if chave in self.cache:
            return self.cache[chave]
        sp = self.specs.get(chave) or {"cor": "#B8BEC6", "rough": 0.6}
        m = bpy.data.materials.new(f"{self.pref}{chave}")
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = cor4(sp["cor"])
        b.inputs["Roughness"].default_value = float(sp.get("rough", 0.6))
        if sp.get("emit"):
            b.inputs["Emission Color"].default_value = cor4(sp["cor"])
            b.inputs["Emission Strength"].default_value = float(sp["emit"])
        if sp.get("alfa") is not None:
            b.inputs["Alpha"].default_value = float(sp["alfa"])
            try:
                m.surface_render_method = "BLENDED"
            except AttributeError:
                m.blend_method = "BLEND"
        if sp.get("listras"):  # listras por textura (coordenada do objeto): envolvem o tronco e as mangas
            tc = nt.nodes.new("ShaderNodeTexCoord")
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            mul = nt.nodes.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            mul.inputs[1].default_value = 9.0
            fr = nt.nodes.new("ShaderNodeMath")
            fr.operation = "FRACT"
            gt = nt.nodes.new("ShaderNodeMath")
            gt.operation = "GREATER_THAN"
            gt.inputs[1].default_value = 0.5
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.inputs[6].default_value = cor4(sp["cor"])
            mix.inputs[7].default_value = cor4(sp["listras"])
            nt.links.new(tc.outputs["Object"], sep.inputs[0])
            nt.links.new(sep.outputs[2], mul.inputs[0])
            nt.links.new(mul.outputs[0], fr.inputs[0])
            nt.links.new(fr.outputs[0], gt.inputs[0])
            nt.links.new(gt.outputs[0], mix.inputs[0])
            nt.links.new(mix.outputs[2], b.inputs["Base Color"])
        self.cache[chave] = m
        return m


def _obj_bm(nome: str, bm, material, bevel: float = 0.0, smooth: bool = True, seg: int = 4):
    me = bpy.data.meshes.new(nome)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    o = ligar(bpy.data.objects.new(nome, me))
    if material is not None:
        o.data.materials.append(material)
    if bevel:
        md = o.modifiers.new("bev", "BEVEL")
        md.width = bevel
        md.segments = seg
        md.harden_normals = False
        md.limit_method = "NONE"
    return o


def forma_caixa(nome: str, tam, material, r: float = 0.03):
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(tam), verts=bm.verts)
    return _obj_bm(nome, bm, material, bevel=min(r, min(tam) * 0.49))


def forma_esfera(nome: str, raio: float, material, esc=(1, 1, 1), seg: int = 24):
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=raio)
    bmesh.ops.scale(bm, vec=Vector(esc), verts=bm.verts)
    return _obj_bm(nome, bm, material)


def forma_tubo(nome: str, r1: float, r2: float, comp: float, material, seg: int = 20, bevel: float = 0.012):
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r1, radius2=r2, depth=comp)
    return _obj_bm(nome, bm, material, bevel=bevel, seg=3)


def forma_anel(nome: str, R: float, r: float, material, n: int = 28, m: int = 8):
    """Toro (aro dos óculos) no plano XY."""
    import bmesh

    bm = bmesh.new()
    vs = []
    for i in range(n):
        a = 2 * math.pi * i / n
        for j in range(m):
            b = 2 * math.pi * j / m
            rr = R + r * math.cos(b)
            vs.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), r * math.sin(b))))
    for i in range(n):
        for j in range(m):
            a_, b_ = i * m + j, i * m + (j + 1) % m
            c_, d_ = ((i + 1) % n) * m + (j + 1) % m, ((i + 1) % n) * m + j
            bm.faces.new((vs[a_], vs[b_], vs[c_], vs[d_]))
    return _obj_bm(nome, bm, material)


def forma_sapato(nome: str, material):
    """Sapato de desenho numa peça só: arredondado em cima e na ponta, base reta (apoia inteiro no chão)."""
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(0.15, 0.28, 0.17), verts=bm.verts)
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=0.065, segments=6, affect="EDGES", profile=0.5)
    for v in bm.verts:  # bico um pouco mais largo e baixo que o calcanhar
        if v.co.y < 0:
            k = -v.co.y / 0.14
            v.co.x *= 1.0 + 0.25 * k
            v.co.z = v.co.z * (1.0 - 0.25 * k) - 0.01 * k
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, -0.025),
                           plane_no=(0, 0, 1), clear_inner=True)
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary])
    for v in bm.verts:  # sola em "cadeira de balanço": o meio reto apoia no chão, bico e calcanhar sobem até 2,5 cm
        d = max(0.0, abs(v.co.y) - 0.06) / 0.08  # (o andar do pacote gira o pé e as quinas cavavam o chão)
        w = min(1.0, max(0.0, -v.co.z / 0.025))
        v.co.z += 0.025 * d * d * w
    return _obj_bm(nome, bm, material)


def forma_mao(nome: str, lado: float, material):
    """E7.10.6: a mão de desenho (kit/boneco.py: malha_mao), com a forma 'dedo' (indicador esticado) por cima da relaxada."""
    from kit import boneco as RB

    vs, fs = RB.malha_mao(lado)
    me = bpy.data.meshes.new(nome)
    me.from_pydata(vs, [], fs)
    me.materials.append(material)
    me.shade_smooth()
    o = ligar(bpy.data.objects.new(nome, me))
    o.shape_key_add(name="Basis")
    k = o.shape_key_add(name="dedo")
    for i, v in enumerate(RB.malha_mao(lado, True)[0]):
        k.data[i].co = v
    k.value = 0.0
    return o


def forma_boca(nome: str, pts, material):
    """Forma 2D (plano XZ) extrudada para dentro da cabeça."""
    import bmesh

    bm = bmesh.new()
    vs = [bm.verts.new((x, 0, z)) for x, z in pts]
    f = bm.faces.new(vs)
    ret = bmesh.ops.extrude_face_region(bm, geom=[f])
    bmesh.ops.translate(bm, vec=(0, 0.04, 0), verts=[e for e in ret["geom"] if isinstance(e, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _obj_bm(nome, bm, material, smooth=False)


def forma_faixa(nome: str, tam, r: float, material):
    """Máscara de ladrão: faixa que dá a volta na cabeça (quinas verticais no raio da cabeça)."""
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(tam), verts=bm.verts)
    verticais = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.05]
    bmesh.ops.bevel(bm, geom=verticais, offset=r, segments=8, affect="EDGES", profile=0.5)
    return _obj_bm(nome, bm, material, bevel=0.012, seg=2)


def materializar(p: dict, mat_fn, nome: str):
    f = p["forma"]
    m = mat_fn(p["mat"])
    if f == "caixa":
        return forma_caixa(nome, p["tam"], m, p.get("r", 0.03))
    if f == "esfera":
        return forma_esfera(nome, p["raio"], m, p.get("esc", (1, 1, 1)))
    if f == "tubo":
        return forma_tubo(nome, p["r1"], p["r2"], p["comp"], m, p.get("seg", 20), p.get("bevel", 0.012))
    if f == "sapato":
        return forma_sapato(nome, m)
    if f == "mao":
        return forma_mao(nome, p["lado"], m)
    if f == "boca":
        return forma_boca(nome, p["pontos"], m)
    if f == "faixa":
        return forma_faixa(nome, p["tam"], p["r"], m)
    if f == "anel":
        return forma_anel(nome, p["R"], p["rr"], m)
    raise ValueError(f"forma de peça desconhecida: {f}")


class Boneco:
    """Personagem da receita da fase 1 (kit/boneco.py): peças arredondadas presas RÍGIDAS aos ossos do esqueleto UAL
    (Quaternius, CC0), malha original do manequim removida — as animações do pacote valem sem mudança. O esqueleto
    fica dentro de um Empty ('lugar'): a posição, a rotação e a escala do kit vão no Empty (a ação do esqueleto não
    sobrescreve o lugar do personagem)."""

    _molde: dict = {}

    def __init__(self, mont: Montagem, e) -> None:
        from kit import boneco as RB

        self.RB = RB
        self.m = mont
        self.e = e
        self.d = e.dados
        self.fps = mont.fps
        self.pref = f"{e.id}_"
        self._importar()
        self.lugar = vazio(f"{self.pref}lugar")
        self.rig.parent = self.lugar
        self._montar_pecas()
        self.rig.data.pose_position = "POSE"
        self._animar()
        self._rosto_no_tempo()
        self._maos()
        self._vida()
        s = float(self.d.get("altura", 1.72)) / RB.ALTURA_RECEITA
        mont.transformar(e, self.lugar, rot_base=Euler((0, 0, 0)), esc_base=Vector((s, s, s)))

    # ---------------------------------------------------------------- esqueleto
    def _importar(self) -> None:
        if "boneco_ual" not in Boneco._molde:  # as animações vêm do boneco.glb
            antes = set(bpy.data.actions)
            raiz, objs = self.m.assets.importar("boneco_ual")
            Boneco._molde["boneco_ual"] = self._limpar(raiz, objs, [a for a in bpy.data.actions if a not in antes])
        rig0 = Boneco._molde["boneco_ual"]
        self.rig = rig0.copy()
        self.rig.data = rig0.data.copy()
        self.rig.animation_data_clear()
        self.rig.name = f"{self.pref}rig"
        ligar(self.rig)
        self.rig.hide_render = False
        self.rig.rotation_mode = "XYZ"
        self.rig.location = (0, 0, 0)
        self.rig.rotation_euler = Euler((0, 0, 0))
        self.rig.scale = (1, 1, 1)
        self.rig.data.pose_position = "REST"
        bpy.context.view_layer.update()

    @staticmethod
    def _limpar(raiz, objs, acoes):
        rig = next(o for o in objs if o.type == "ARMATURE")
        for act in acoes:  # só os ossos: canais do OBJETO (o glTF anima o nó do rig) brigariam com o kit
            for fc in list(act.fcurves):
                if not fc.data_path.startswith("pose.bones"):
                    act.fcurves.remove(fc)
        normalizar_quats(acoes, achar_acao(ANIMACOES["parado"]["acao"]))
        if raiz is not rig and raiz.type == "EMPTY":
            mw = rig.matrix_world.copy()
            rig.parent = None
            rig.matrix_world = mw
        for o in list(objs):  # a malha do manequim sai: o corpo é feito das peças da receita
            if o is not rig:
                bpy.data.objects.remove(o, do_unlink=True)
        rig.rotation_mode = "XYZ"
        rig.hide_render = True
        rig.location = (1000, 1000, -1000)  # molde escondido longe
        return rig

    # ---------------------------------------------------------------- peças
    def _osso(self, osso: str):
        """Empty na cabeça do osso (orientação de MUNDO na pose de repouso) preso ao osso: as peças ficam nele com
        posição/rotação/escala em eixos do mundo (as expressões mexem nelas assim)."""
        if osso in self._ossos:
            return self._ossos[osso]
        b = self.rig.data.bones[osso]
        o = vazio(f"{self.pref}osso_{osso}")
        o.matrix_world = Matrix.Translation(b.head_local)
        mw = o.matrix_world.copy()
        o.parent = self.rig
        o.parent_type = "BONE"
        o.parent_bone = osso
        bpy.context.view_layer.update()
        o.matrix_world = mw
        o.hide_render = True
        self._ossos[osso] = o
        return o

    def _montar_pecas(self) -> None:
        RB = self.RB
        mat = Materiais(self.pref, RB.materiais(self.d))
        self._ossos: dict = {}
        self.pecas: dict = {}
        self.rosto: list = []
        for p in RB.receita(self.d):
            o = materializar(p, mat, self.pref + p["nome"])
            pai = self._osso(p["osso"])
            o.parent = pai
            o.rotation_mode = "XYZ"
            o.location = Vector(p["pos"]) - self.rig.data.bones[p["osso"]].head_local
            o.rotation_euler = Euler(p["rot"])
            if p["forma"] == "sapato":
                self._sapato_flexivel(o, p)
            self.pecas[p["nome"]] = o
            if p.get("rosto"):
                self.rosto.append((p, o))
        bpy.context.view_layer.update()

    def _sapato_flexivel(self, o, p: dict) -> None:
        """O sapato dobra na ponta como o pé do manequim: a frente segue o osso dos dedos (ball_*), o calcanhar o do
        pé (foot_*). Rígido no foot_*, o bico afundava até 3 cm no chão quando o andar dobra os dedos."""
        bpy.context.view_layer.update()
        mw = o.matrix_world.copy()  # pose de repouso: mundo = espaço do esqueleto (o rig ainda está na origem)
        o.parent = None
        o.data.transform(mw)
        o.matrix_world = Matrix.Identity(4)
        o.parent = self.rig
        lado = p["osso"].rsplit("_", 1)[1]
        pe, dedo = f"foot_{lado}", f"ball_{lado}"
        yb = self.rig.data.bones[dedo].head_local.y
        g_pe, g_dedo = o.vertex_groups.new(name=pe), o.vertex_groups.new(name=dedo)
        for vt in o.data.vertices:  # o bico é -Y; transição de 4 cm em volta da articulação dos dedos
            k = min(1.0, max(0.0, (yb + 0.02 - vt.co.y) / 0.04))
            if k < 1.0:
                g_pe.add([vt.index], 1.0 - k, "REPLACE")
            if k > 0.0:
                g_dedo.add([vt.index], k, "REPLACE")
        mod = o.modifiers.new("esqueleto", "ARMATURE")
        mod.object = self.rig

    # ---------------------------------------------------------------- rosto no tempo
    def _rosto_no_tempo(self) -> None:
        """Expressão + piscada automática + fala, quadro a quadro (chaves constantes)."""
        RB = self.RB
        exprs = sorted(self.d.get("expr", []), key=lambda x: x[0])
        falas = self.d.get("fala", [])
        piscadas = KV.piscadas(self.e, self.m.v.duracao)
        estados = []
        for tq in self.m.tempos:
            nome = "neutro"
            for t0, n in exprs:
                if tq >= t0:
                    nome = n
            pisca = any(p <= tq < p + max(0.13, 2 / self.fps) for p in piscadas) and nome not in ("rindo", "dor")
            fala = None
            for a, b in falas:
                if a <= tq < b:
                    fala = RB.FALA[int((tq - a) * 7.0) % 2]
            estados.append(RB.rosto(nome, pisca, fala))
        q = self.m.quadros
        for p, o in self.rosto:
            tipo, lado = p["rosto"], p.get("lado")
            if tipo == "olho":
                vals = [(r["olho"][lado][0], 1.0, r["olho"][lado][1]) for r in estados]
                qq, vv = degraus(q, vals)
                Faixas.gravar(o, "scale", qq, vv, 3, constante=True)
            elif tipo == "pupila":
                vals = [(r["pupila"][lado][0],) * 3 for r in estados]
                qq, vv = degraus(q, vals)
                Faixas.gravar(o, "scale", qq, vv, 3, constante=True)
                desl = [(r["pupila"][lado][1], 0.0, r["pupila"][lado][2]) for r in estados]
                qq, vv = degraus(q, desl)
                Faixas.gravar(o, "delta_location", qq, vv, 3, constante=True)
            elif tipo == "sob":
                s = 1 if lado == "e" else -1
                rot = [(p["rot"][0], s * math.radians(r["sob"][lado][0]), p["rot"][2]) for r in estados]
                qq, vv = degraus(q, rot)
                Faixas.gravar(o, "rotation_euler", qq, vv, 3, constante=True)
                dz = [(0.0, 0.0, r["sob"][lado][1]) for r in estados]
                qq, vv = degraus(q, dz)
                Faixas.gravar(o, "delta_location", qq, vv, 3, constante=True)
            else:
                if tipo == "boca":
                    vis = [r["boca"] == p["boca"] for r in estados]
                elif tipo == "palpebra":  # E7.10.3: pálpebra + arco só com o olho fechado
                    vis = [bool(r.get("fechado", {}).get(lado)) for r in estados]
                else:  # lingua, dentes
                    vis = [bool(r[tipo]) for r in estados]
                qq, vv = degraus(q, [not x for x in vis])
                for f, h in zip(qq, vv):
                    o.hide_render = h
                    o.keyframe_insert("hide_render", frame=f)

    # ---------------------------------------------------------------- animação
    def _acao(self, nome: str):
        act = achar_acao(nome)
        if act is not None and nome.endswith("_RM"):  # root motion: o kit move o boneco; tira o deslocamento da raiz
            copia = bpy.data.actions.get(nome + "_sem_raiz")
            if copia is None:
                copia = act.copy()
                copia.name = nome + "_sem_raiz"
                for fc in list(copia.fcurves):
                    if fc.data_path == 'pose.bones["root"].location':
                        copia.fcurves.remove(fc)
            return copia
        return act

    def _animar(self) -> None:
        janelas = []
        gestos = []
        for a, b, nome in KV.janelas_anim(self.e):  # as do programa + gesticular quando é o assunto e está parado
            info = ANIMACOES[nome]
            janelas.append((a, b, info["acao"]))
            if info.get("gesto"):
                gestos.append((a, b, info["gesto"]))
        if not janelas or min(j[0] for j in janelas) > 0:
            janelas.insert(0, (0.0, None, ANIMACOES["parado"]["acao"]))
        pilha = nla(self.rig, janelas, self.m, self._acao)
        if gestos:
            self._gestos(gestos, sorted(janelas), pilha)

    def _gestos(self, gestos, janelas, pilha: Pilha) -> None:
        """Gestos que o pacote não tem (apontar, acenar, comemorar, pendurado, rir): chaves nos braços por cima."""
        pb = self.rig.pose.bones
        fps = self.fps
        for gi, (a, b, g) in enumerate(gestos):
            if b is None:
                prox = [j[0] for j in janelas if j[0] > a + 1e-6]
                b = prox[0] if prox else self.m.v.duracao
            passo = 2
            if g == "choque":  # treme mais rápido que os outros gestos, e só enquanto dura o choque
                b, passo = min(b, a + KV.CHOQUE_S), 1
            act = bpy.data.actions.new(f"{self.e.id}_gesto_{gi}_{g}")
            self.rig.animation_data.action = act
            n = max(2, int((b - a) * fps) + 1)
            ant: dict[str, tuple] = {}  # o sinal de cada osso segue o da animação que está por baixo
            for k in range(0, n, passo):
                tt = k / fps
                rot = _pose_gesto(g, tt)
                for osso, (rx, ry, rz) in rot.items():
                    p = pb[osso]
                    p.rotation_mode = "QUATERNION"
                    q = tuple(Euler((math.radians(rx), math.radians(ry), math.radians(rz))).to_quaternion())
                    sg = KM.sinais_continuos([q], ant.get(osso) or pilha.quat(osso, 1 + a * fps + 2))[0]
                    p.rotation_quaternion = ant[osso] = tuple(sg * x for x in q)
                    p.keyframe_insert("rotation_quaternion", frame=1 + k, group=osso)
            self.rig.animation_data.action = None
            tr = self.rig.animation_data.nla_tracks.new()
            tr.name = f"gesto_{gi}"
            st = tr.strips.new(act.name, int(round(1 + a * fps)), act)
            st.blend_type = "REPLACE"
            st.extrapolation = "NOTHING"
            st.blend_in = min(4.0, n / 3)
            st.blend_out = min(4.0, n / 3)
            _slot(st, act)
            for p in pb:
                p.rotation_quaternion = Quaternion()

    def _maos(self) -> None:
        """O indicador estica no gesto de apertar (mão esquerda) e no de apontar (direita); fora deles, mão relaxada."""
        for lado in ("l", "r"):
            vals = [self.RB.dedo_esticado(self.d.get("anims", []), lado, t) for t in self.m.tempos]
            if max(vals, default=0.0) > 0:
                bloco = self.pecas[f"mao_{lado}"].data.shape_keys.key_blocks["dedo"]
                Faixas.gravar(bloco, "value", self.m.quadros, vals, 1)

    def _vida(self) -> None:
        """Por cima de qualquer animação: a cabeça vira para o alvo do olhar, o corpo balança de leve (nunca congela),
        o peito respira; no choque, tudo treme e um clarão acende."""
        ossos = {n: self.rig.pose.bones[n] for n in ("spine_02", "Head")}
        act = bpy.data.actions.new(f"{self.e.id}_vida")
        self.rig.animation_data.action = act
        for f, t in zip(self.m.quadros, self.m.tempos):
            giros = KV.corpo_vivo(self.e, t)
            for n, pb in ossos.items():
                pb.rotation_mode = "QUATERNION"
                q = Euler([math.radians(x) for x in giros[n]]).to_quaternion()
                if n == "Head":  # a mesma conta do ensaio
                    q = Quaternion((0, 1, 0), math.radians(giro_cabeca(self.m.v, self.e, t))) @ q
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=f, group=n)
        self.rig.animation_data.action = None
        tr = self.rig.animation_data.nla_tracks.new()
        tr.name = "vida"
        st = tr.strips.new(act.name, self.m.quadros[0], act)
        st.blend_type = "COMBINE"
        st.extrapolation = "NOTHING"
        _slot(st, act)
        for pb in ossos.values():
            pb.rotation_quaternion = Quaternion()
        ar = [KV.respiracao(self.e, t) for t in self.m.tempos]
        Faixas.gravar(self.pecas["tronco"], "scale", self.m.quadros,
                      [(1 + 0.02 * x, 1 + 0.04 * x, 1 + 0.012 * x) for x in ar], 3)
        self._clarao()

    def _clarao(self) -> None:
        forca = [KV.clarao(self.e, t) for t in self.m.tempos]
        if not any(forca):
            return
        ld = bpy.data.lights.new(f"{self.pref}clarao", "POINT")
        ld.color = (1.0, 0.93, 0.6)
        ld.shadow_soft_size = 0.2
        ld.use_shadow = False
        lo = ligar(bpy.data.objects.new(f"{self.pref}clarao", ld))
        alt = float(self.d.get("altura", 1.72))
        locs = []
        for c, t in zip(self.m.cams, self.m.tempos):  # entre ele e a câmera: ilumina o rosto
            p = Vector(self.e.posicao(t)) + Vector((0, 0, 0.75 * alt))
            locs.append(tuple(p + (Vector(c["pos"]) - p).normalized() * 0.75))
        Faixas.gravar(lo, "location", self.m.quadros, locs, 3)
        q, vv = degraus(self.m.quadros, [round(70.0 * x, 2) for x in forca])
        Faixas.gravar(ld, "energy", q, vv, 1, constante=True)

    def mao(self, lado: str):
        osso = self.rig.pose.bones["hand_r" if lado == "direita" else "hand_l"]
        return self.rig.matrix_world @ osso.tail




def _pose_gesto(g: str, t: float) -> dict:
    """Rotações (graus, eixos locais do osso) dos braços para cada gesto. Braço em T no repouso (osso ao longo de ±X)."""
    s = math.sin
    if g == "choque":  # braços ABERTOS e rígidos, tremendo
        z = s(2 * math.pi * KV.CHOQUE_HZ * t + 0.9)
        return {"upperarm_r": (0, 0, 14 + 9 * z), "upperarm_l": (0, 0, -14 + 9 * z),
                "lowerarm_r": (0, 0, 28 - 12 * z), "lowerarm_l": (0, 0, -28 - 12 * z)}
    if g == "apontar":
        return {"upperarm_r": (0, 0, -80 + 2 * s(t * 2)), "lowerarm_r": (0, 0, 0)}
    if g == "acenar":
        return {"upperarm_r": (0, 0, 60), "lowerarm_r": (0, 0, 35 + 25 * s(t * 10))}
    if g == "comemorar":
        return {"upperarm_r": (0, 0, 70 + 8 * s(t * 9)), "upperarm_l": (0, 0, -70 - 8 * s(t * 9)),
                "lowerarm_r": (0, 0, 20), "lowerarm_l": (0, 0, -20)}
    if g == "pendurado":
        return {"upperarm_r": (0, 0, 78), "upperarm_l": (0, 0, -78), "lowerarm_r": (0, 0, 8),
                "lowerarm_l": (0, 0, -8), "thigh_l": (12 * s(t * 3.3), 0, 0), "thigh_r": (-12 * s(t * 3.3), 0, 0)}
    if g == "rir":
        return {"spine_02": (6 + 5 * s(t * 14), 0, 0), "Head": (-8 + 4 * s(t * 14), 0, 0)}
    return {}


# ====================================================================== telas (HUD, número, X/✓, passagem de tempo)
ICONES = {
    "raio": [(0.12, 0.5), (-0.2, 0.0), (0.02, 0.0), (-0.12, -0.5), (0.22, 0.06), (0.0, 0.06)],
}


class Telas:
    """Gráficos de TELA presos à câmera, no estilo da fase 1 (docs/fase1/referencia/tela.py; geometria em kit/grafico.py).
    Coordenadas: altura da tela = 2 (y de -1 a 1), largura = 2 × 9/16; 1 px da referência (1080 de largura) = 1/960."""

    def __init__(self, mont: Montagem) -> None:
        self.m = mont

    def montar(self) -> None:
        for i, s in enumerate(self.m.v.telas):
            getattr(self, s["tipo"])(i, s)
        if getattr(self.m, "legenda", False):
            self.legenda()

    # ---------------------------------------------- base
    def _vis(self, raiz, s, pop: bool = True, x_y=None, sair: bool = True, esc_xy=None) -> None:
        escs, locs = [], []
        for c, t in zip(self.m.cams, self.m.tempos):
            if s["t0"] <= t <= s["t1"]:
                u = (t - s["t0"]) / 0.3
                k = KM.CURVAS["salto"](min(1.0, u)) if pop else 1.0
                fim = (s["t1"] - t) / 0.15
                if fim < 1 and sair:
                    k *= max(0.0, fim)
                k = max(1e-4, k)
            else:
                k = 1e-4
            sx, sy = esc_xy(t) if esc_xy is not None else (1.0, 1.0)
            escs.append((k * sx, k * sy, k))
            if x_y is not None:
                locs.append(x_y(c, t))
        Faixas.gravar(raiz, "scale", self.m.quadros, escs, 3)
        if locs:
            Faixas.gravar(raiz, "location", self.m.quadros, locs, 3)

    def _raiz(self, nome: str, x: float = 0.0, y: float = 0.0):
        r = vazio(nome)
        r.parent = self.m.tela
        r.location = (x, y, 0)
        return r

    def _sobre(self, s):
        """Centro do X/✓ por quadro: sobre a coisa (ou no meio), fora da faixa da legenda, sem pular (kit/lugar.py)."""
        lugares = KP.marca(self.m.v, s)

        def xy(_c, t):
            p = lugares.get(KP.quadro(self.m.v, t))
            return (0.0, 5.0, 0.0) if p is None else (p[0], p[1], 0.0)
        return xy

    def _caixa_texto(self, nome: str, linhas: list[str], cores: list[str], cy: float):
        """Caixa escura arredondada (como caixa_info da referência) com linhas de texto."""
        r = self._raiz(nome, 0.0, cy)
        tam = KG.TAM["caixa"] * PX * CORPO_PIL
        lh = KG.TAM["caixa"] * PX * 1.3
        objs = []
        for k, (lin, c) in enumerate(zip(linhas, cores)):
            t = texto(f"{nome}_t{k}", lin, tam, mat_tela(f"{nome}_m{k}", c))
            t.location = (0, (len(linhas) - 1) * lh / 2 - k * lh, 0.0005)
            t.parent = r
            objs.append(t)
        bpy.context.view_layer.update()
        w = max(max(c[0] for c in o.bound_box) - min(c[0] for c in o.bound_box) for o in objs) + 50 * PX
        h = lh * len(linhas) + 30 * PX
        # E7.10.2: fundo OPACO. Translúcido (75%), um 3D muito claro atrás dele (faísca com emissão 8) atravessava
        # o fundo e estourava por cima do texto: o gráfico de tela tem de ficar SEMPRE por cima do 3D. A cor é a
        # que o fundo antigo dava sobre o céu claro da referência.
        f = poligono(f"{nome}_fundo", ret_arred(w, h, 18 * PX), mat_tela(f"{nome}_fundo", FUNDO_CAIXA))
        f.parent = r
        return r

    # ---------------------------------------------- tipos
    def titulo(self, i: int, s) -> None:
        cx, cy, _hl, _ha = KG.caixa_titulo(s["texto"])
        r = self._raiz(f"titulo_{i}", cx, cy)
        t = texto_g(f"titulo_t_{i}", s["texto"], KG.tamanho_titulo(s["texto"]), s["cor"], s.get("contorno", KG.PRETO),
                    KG.ESP["titulo"])
        t.parent = r
        self._vis(r, s)

    def caixa_info(self, i: int, s) -> None:
        _cx, cy, _hl, _ha = KG.caixa_info(s["linhas"])
        r = self._caixa_texto(f"caixa_{i}", s["linhas"], [KG.CORES["amarelo"]] + [KG.CORES["branco"]] * 3, cy)
        self._vis(r, s, pop=False)

    def hud(self, i: int, s) -> None:
        _cx, cy, _hl, _ha = KG.caixa_info(s["linhas"])
        r = self._caixa_texto(f"hud_{i}", s["linhas"], [s["cor"]] * len(s["linhas"]), cy)
        self._vis(r, s, pop=False)

    def destacar(self, i: int, s) -> None:
        """E7.10.5: a elipse de KN.circulo (por kit/lugar.py: não pisca nem pula) em cada quadro (o centro e o tamanho são os do ALVO na tela, com folga). O que
        não pode ser um bom círculo (alvo grande, minúsculo ou um ponto sem peça) não é desenhado."""
        v = self.m.v
        ref = None
        por_t = {}
        aneis = KP.anel(v, s)
        for t in self.m.tempos:
            if s["t0"] <= t <= s["t1"]:
                por_t[t] = aneis.get(KP.quadro(v, t))
                ref = ref or por_t[t]
        if ref is None:
            return
        _x, _y, rx, ry = ref
        r = self._raiz(f"destacar_{i}")
        esp = KG.ESP["circulo"] * PX
        anel(f"destacar_p_{i}", rx, ry, esp + 8 * PX, mat_tela(f"destacar_p_{i}", KG.PRETO), -0.0005).parent = r
        anel(f"destacar_c_{i}", rx, ry, esp, mat_tela(f"destacar_c_{i}", s["cor"])).parent = r

        def xy(_c, t):
            e = por_t.get(t)
            return (0.0, 5.0, 0.0) if e is None else (e[0], e[1], 0.0)

        def esc(t):
            e = por_t.get(t)
            return (1.0, 1.0) if e is None else (e[2] / rx, e[3] / ry)
        self._vis(r, s, x_y=xy, esc_xy=esc)

    def apontar(self, i: int, s) -> None:
        v = self.m.v
        r = self._raiz(f"apontar_{i}")
        a, lugares = KP.seta(v, s)
        esp, cab = KG.ESP["seta"] * PX, 60 * PX
        partes = []
        for nome, cor, extra in (("p", KG.PRETO, 10 * PX), ("c", s["cor"], 0.0)):
            z = -0.0005 if extra else 0.0
            haste = poligono(f"seta_h{nome}_{i}", retangulo(1.0, esp + extra, 0.5, 0.0), mat_tela(f"seta_h{nome}_{i}", cor), z)
            k = 1.0 + (extra / cab) * 1.6
            ponta = poligono(f"seta_p{nome}_{i}", [(0.0, 0.0), (-cab * 0.8 * k, cab * 0.65 * k), (-cab * 0.8 * k, -cab * 0.65 * k)],
                             mat_tela(f"seta_p{nome}_{i}", cor), z)
            if extra:
                ponta.location = (extra * 0.9, 0, 0)
            for o in (haste, ponta):
                o.parent = r
                o.rotation_mode = "XYZ"
            partes.append((haste, ponta))
        locs_h, rots, escs_h, locs_p = [], [], [], []
        for t in self.m.tempos:
            b = lugares.get(KP.quadro(v, t)) or (a[0] + 0.01, a[1])  # E7.10.3: na borda do alvo, sem cobri-lo
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            L = max(0.01, math.hypot(b[0] - a[0], b[1] - a[1]) - cab * 0.75)
            locs_h.append((a[0], a[1], 0.0))
            rots.append((0.0, 0.0, ang))
            escs_h.append((L, 1.0, 1.0))
            locs_p.append((b[0], b[1], 0.0))
        for haste, ponta in partes:
            Faixas.gravar(haste, "location", self.m.quadros, locs_h, 3)
            Faixas.gravar(haste, "rotation_euler", self.m.quadros, rots, 3)
            Faixas.gravar(haste, "scale", self.m.quadros, escs_h, 3)
            Faixas.gravar(ponta, "rotation_euler", self.m.quadros, rots, 3)
        # a ponta preta é um pouco maior e fica um pouco à frente: a posição vai num pai (a rotação no filho)
        for k, (_haste, ponta) in enumerate(partes):
            pai = vazio(f"seta_pp{k}_{i}")
            pai.parent = r
            ponta.parent = pai
            Faixas.gravar(pai, "location", self.m.quadros, locs_p, 3)
        self._vis(r, s, pop=False)

    def numero(self, i: int, s) -> None:
        r = self._raiz(f"num_{i}", 0.0, KN.y_numero(s))
        valores = [s["valor"]]
        if s.get("de") is not None:
            passos = 18
            valores = [s["de"] + (s["valor"] - s["de"]) * k / passos for k in range(passos + 1)]
        # casas decimais pelos números PEDIDOS (27→31 conta 27, 28, 29…; 0,01 mostra 0,01) — não pelos intermediários
        pedidos = [s["valor"]] + ([s["de"]] if s.get("de") is not None else [])
        casas = 2 if any(abs(v - round(v)) > 1e-6 for v in pedidos) else 0
        if casas == 0 and s.get("de") is not None:
            valores = sorted({round(v) for v in valores}, key=lambda x: valores.index(min(valores, key=lambda y: abs(y - x))))
        objs = []
        dx = 0.12 if s.get("icone") else 0.0
        for k, val in enumerate(valores):
            txt = (f"{val:.{casas}f}".replace(".", ",") + (f" {s['unidade']}" if s["unidade"] else ""))
            o = texto_g(f"num_txt_{i}_{k}", txt, KG.TAM["numero"], s["cor"], KG.PRETO, KG.ESP["numero"])
            o.location = (dx, 0, 0)
            o.parent = r
            objs.append(o)
        if s.get("icone"):
            esc = 150 * PX / 100
            if s["icone"] == "raio":
                pts = [(x * esc, -y * esc) for x, y in RAIO_PX]
            else:
                pts = [(x * 0.5, yy * 0.5) for x, yy in (ICONES.get(s["icone"]) or estrela(0.4))]
            cx = -0.34
            fundo = poligono(f"num_icp_{i}", inflar(pts, 6 * PX), mat_tela(f"num_icp_{i}", KG.PRETO), -0.0005)
            ic = poligono(f"num_ic_{i}", pts, mat_tela(f"num_ic_{i}", s["cor"]))
            for o in (fundo, ic):
                o.location = (cx, 0, o.location.z)
                o.parent = r
        if len(objs) > 1:  # contagem: um texto por valor, cada um no seu pedaço da janela
            dur = max(0.2, (s["t1"] - s["t0"]) * 0.7)
            for k, o in enumerate(objs):
                vals = []
                for t in self.m.tempos:
                    kk = min(len(objs) - 1, int(max(0.0, t - s["t0"]) / dur * (len(objs) - 1)))
                    vals.append((1.0,) * 3 if kk == k else (1e-4,) * 3)
                Faixas.gravar(o, "scale", self.m.quadros, vals, 3, constante=True)
        self._vis(r, s)

    def x(self, i: int, s) -> None:
        r = self._raiz(f"x_{i}")
        verm = mat_tela(f"x_m_{i}", KG.CORES["vermelho"])
        branco = mat_tela(f"x_b_{i}", "#FFFFFF")
        h = KG.TAM["x"] * PX / 2
        for k, (p0, p1) in enumerate((((-h, -h), (h, h)), ((-h, h), (h, -h)))):
            poligono(f"x_f_{i}_{k}", barra(p0, p1, (KG.ESP["x"] + 16) * PX), branco, -0.001).parent = r
            poligono(f"x_{i}_{k}", barra(p0, p1, KG.ESP["x"] * PX), verm).parent = r
        if s.get("texto"):
            t = texto_g(f"x_txt_{i}", s["texto"], KG.TAM["texto_x"], KG.CORES["vermelho"], "#FFFFFF", 9)
            t.location = (0, -h - 0.11, 0)
            t.parent = r
        self._vis(r, s, x_y=self._sobre(s))

    def certo(self, i: int, s) -> None:
        r = self._raiz(f"certo_{i}")
        verde = mat_tela(f"certo_m_{i}", KG.CORES["verde"])
        branco = mat_tela(f"certo_b_{i}", "#FFFFFF")
        h = KG.TAM["certo"] * PX / 2
        pts = [(-h, 0.0), (-h * 0.25, -h * 0.7), (h, h * 0.8)]
        for k, (p0, p1) in enumerate(zip(pts[:-1], pts[1:])):
            poligono(f"certo_f_{i}_{k}", barra(p0, p1, (KG.ESP["certo"] + 16) * PX), branco, -0.001).parent = r
            poligono(f"certo_{i}_{k}", barra(p0, p1, KG.ESP["certo"] * PX), verde).parent = r
        for nome, cor, rr, z in (("jf", branco, (KG.ESP["certo"] + 16) * PX / 2, -0.001), ("j", verde, KG.ESP["certo"] * PX / 2, 0.0)):
            poligono(f"certo_{nome}_{i}", elipse(rr, rr, 16, *pts[1]), cor, z).parent = r
        self._vis(r, s, x_y=self._sobre(s))

    def termometro(self, i: int, s) -> None:
        cx, cy, _hl, _ha = KN.ret_termometro(s)
        r = self._raiz(f"termo_{i}", cx, cy + 20 * PX)
        preto, branco = mat_tela(f"termo_p_{i}", KG.PRETO), mat_tela(f"termo_b_{i}", "#FFFFFF")
        verm = mat_tela(f"termo_v_{i}", KG.CORES["vermelho"])
        w, h = 46 * PX, 260 * PX
        poligono(f"termo_cp_{i}", ret_arred(w + 12 * PX, h + 12 * PX, 30 * PX), preto, -0.001).parent = r
        poligono(f"termo_cb_{i}", ret_arred(w, h, 22 * PX), branco, -0.0005).parent = r
        by = -h / 2 - 8 * PX
        poligono(f"termo_bp_{i}", elipse(48 * PX, 48 * PX, 28, 0, by), preto, -0.0004).parent = r
        poligono(f"termo_bv_{i}", elipse(42 * PX, 42 * PX, 28, 0, by), verm, 0.0002).parent = r
        col = poligono(f"termo_col_{i}", retangulo(24 * PX, 1.0, 0.0, 0.5), verm, 0.0001)
        col.parent = r
        col.location = (0, -h / 2, 0.0001)
        escs = []
        for t in self.m.tempos:
            u = KM.clamp((t - s["t0"]) / max(0.2, (s["t1"] - s["t0"]) * 0.7), 0.0, 1.0)
            nv = s["de"] + (s["ate"] - s["de"]) * KM.CURVAS["suave"](u)
            escs.append((1.0, max(1e-4, (h - 30 * PX) * nv + 15 * PX), 1.0))
        Faixas.gravar(col, "scale", self.m.quadros, escs, 3)
        self._vis(r, s)

    def tempo(self, i: int, s) -> None:
        r = self._raiz(f"tempo_{i}")
        poligono(f"tempo_fundo_{i}", retangulo(2.2, 2.2), mat_tela(f"tempo_fundo_{i}", "#101014", 0.65), -0.002).parent = r
        poligono(f"tempo_rel_{i}", elipse(0.22, 0.22, 32), mat_tela(f"tempo_rel_{i}", "#FFFFFF"), -0.001).parent = r
        pont = poligono(f"tempo_pont_{i}", barra((0, 0), (0, 0.17), 0.03), mat_tela(f"tempo_pont_{i}", "#101014"))
        pont.parent = r
        t = texto_g(f"tempo_txt_{i}", s["texto"], KG.TAM["titulo"], "#FFFFFF", KG.PRETO, KG.ESP["titulo"])
        t.location = (0, -0.38, 0)
        t.parent = r
        rots = [(0, 0, -2 * math.pi * 2 * (t_ - s["t0"])) for t_ in self.m.tempos]
        pont.rotation_mode = "XYZ"
        Faixas.gravar(pont, "rotation_euler", self.m.quadros, rots, 3)
        self._vis(r, s, pop=False)

    def legenda(self) -> None:
        """A legenda do vídeo final (mesmos grupos, tempos, tamanho e lugar: kit/legenda.py), desenhada em 3D. Só para a
        prévia e as folhas de comparação (cena 'legenda': 'kit'): no vídeo quem a desenha é o motor 2D."""
        t0, t1 = self.m.tempos[0], self.m.tempos[-1]
        _x, y = KG.de_fracao(0.5, KG.LEGENDA_FY)
        nar = self.m.v.narracao
        gs = KL.grupos(nar.palavras, self.m.v.duracao, getattr(self.m, "legenda_modo", None))
        for k, g in enumerate(gs):
            if g["fim"] < t0 or g["ini"] > t1:
                continue
            r = self._raiz(f"leg_{k}", 0.0, y)
            tam, xs = KL.linha(g)
            for i, (x, p) in enumerate(zip(xs, g["palavras"])):
                for nome, cor, falada in (("n", KL.COR_NORMAL, False), ("f", p["cor"], True)):
                    o = texto_g(f"leg_{nome}_{k}_{i}", p["texto"], tam, cor, KG.PRETO, KG.ESP["legenda"])
                    meio_x = (x + KL.largura(p["texto"]) * tam / 2) * PX
                    o.location = (meio_x, 0.0, 0.0)
                    o.parent = r
                    vis = [(1.0,) * 3 if ((KL.em(gs, t)[0] is g and KL.em(gs, t)[1] == i) == falada) else (1e-4,) * 3
                           for t in self.m.tempos]
                    q, vv = degraus(self.m.quadros, vis)
                    Faixas.gravar(o, "scale", q, vv, 3, constante=True)
            self._vis(r, {"t0": g["ini"], "t1": g["fim"] - 1e-3}, pop=False, sair=False)


# ====================================================================== o que ninguém vê não é processado
ESCALA_SUMIDO = 1.5e-4
"""O kit some com as coisas encolhendo-as a 1e-4 (sem furo na animação). Até esta escala, a coisa não existe no quadro."""


def _curvas_de(o, campo: str) -> list:
    ad = o.animation_data
    if ad is None or ad.action is None:
        return []
    return sorted((c for c in ad.action.fcurves if c.data_path == campo), key=lambda c: c.array_index)


def esconder_sumidos(quadros) -> int:
    """E7.10.6 (render mais leve): título, rótulo, "?" ou cômodo cortado que não aparece naquele quadro estava só
    ENCOLHIDO: o Blender continuava processando tudo (num quadro do ventilador, 1.215 dos 1.506 objetos e 93% dos
    polígonos). Aqui eles saem do render nos quadros em que estão sumidos; a imagem é a mesma. Luzes não entram: a escala
    não apaga uma luz. Devolve quantas malhas ficam de fora em pelo menos um quadro."""
    quadros = list(quadros)
    proprio: dict[str, list[bool]] = {}

    def sumido(o) -> list[bool]:
        if o.name in proprio:
            return proprio[o.name]
        cs = _curvas_de(o, "scale")
        if cs:
            tem = {c.array_index: c for c in cs}
            meu = [max(abs(tem[k].evaluate(f)) if k in tem else abs(o.scale[k]) for k in range(3)) <= ESCALA_SUMIDO
                   for f in quadros]
        else:
            meu = [max(abs(x) for x in o.scale) <= ESCALA_SUMIDO] * len(quadros)
        if o.parent is not None:
            meu = [a or b for a, b in zip(meu, sumido(o.parent))]
        proprio[o.name] = meu
        return meu

    n = 0
    for o in list(bpy.context.scene.objects):
        if o.type not in ("MESH", "FONT", "CURVE"):
            continue
        some = sumido(o)
        if not any(some):
            continue
        ch = _curvas_de(o, "hide_render")
        antes = [bool(ch[0].evaluate(f)) for f in quadros] if ch else [bool(o.hide_render)] * len(quadros)
        fim = [a or b for a, b in zip(antes, some)]
        if fim == antes:
            continue
        n += 1
        ultimo = None
        for f, h in zip(quadros, fim):
            if ch or h != ultimo:  # com chaves antigas no trecho, grava todos os quadros por cima delas
                o.hide_render = h
                o.keyframe_insert("hide_render", frame=f)
                ultimo = h
        for c in _curvas_de(o, "hide_render"):
            for k in c.keyframe_points:
                k.interpolation = "CONSTANT"
    return n


# ====================================================================== render de um trecho
def renderizar_programa(assets, cena: dict, saida: Path) -> dict:
    """Uma cena 'programa' (trecho [f0, f1] ou o quadro da prévia) → MP4 (ou PNG)."""
    import shutil

    t0 = time.time()
    CB.limpar()
    Boneco._molde.clear()
    _FONTE.clear()
    v, r = kit.rodar(cena["programa"], cena)
    if not r["ok"]:
        raise RuntimeError("programa: " + str(r.get("erro") or "; ".join(r.get("problemas") or []))[:300])
    previa = bool(cena.get("previa"))
    if previa:
        f0 = f1 = int(cena.get("quadro", 1))
    else:
        f0, f1 = (int(x) for x in cena["trecho"])
    sc = bpy.context.scene
    sc.render.fps = v.fps
    mont = Montagem(v, assets, f0, f1)
    mont.legenda = cena.get("legenda") == "kit"  # prévia/folhas: a legenda do kit (o vídeo usa a do motor 2D)
    mont.legenda_modo = cena.get("legenda_modo")
    mont.montar()
    esconder_sumidos(range(f0, f1 + 1))
    t1 = time.time()
    destino = saida / (f"{cena['id']}.png" if previa else f"{cena['id']}.mp4")
    cena_r = {**cena, "frames": f1, "fps": v.fps, "mundo": {"dia": True}}
    pasta_q = saida / f".q_{cena['id']}"
    if previa:
        tmp = saida / f".tmp_{cena['id']}.png"
        CB.configurar_render(cena_r, tmp, True)
        estilo_render(sc, cena)
        sc.frame_set(f0)
        bpy.ops.render.render(write_still=True)
    else:
        shutil.rmtree(pasta_q, ignore_errors=True)
        pasta_q.mkdir(parents=True)
        CB.configurar_render(cena_r, pasta_q / "q_", False, quadros_png=True)
        estilo_render(sc, cena)
        sc.frame_start, sc.frame_end = f0, f1
        bpy.ops.render.render(animation=True)
    t2 = time.time()
    if not previa:
        tmp = saida / f".tmp_{cena['id']}.mp4"
        codificar(pasta_q, cena_r, tmp, f0, str(cena.get("preset", "veryfast")))
        shutil.rmtree(pasta_q, ignore_errors=True)
    t3 = time.time()
    if not tmp.is_file() or tmp.stat().st_size < 200:
        raise RuntimeError(f"a cena {cena['id']} não gerou arquivo")
    tmp.replace(destino)
    q = f1 - f0 + 1
    return {"arquivo": destino.name, "montar_s": round(t1 - t0, 2), "render_s": round(t2 - t1, 2),
            "codificar_s": round(t3 - t2, 2), "quadros": q, "s_por_quadro": round((t2 - t1) / q, 3)}


def codificar(pasta_q: Path, cena: dict, destino: Path, f0: int, preset: str = "veryfast") -> None:
    import subprocess

    w, h = (int(x) for x in cena["res"])
    cmd = [CB.ffmpeg_bin() or "ffmpeg", "-y", "-v", "error", "-framerate", str(int(cena["fps"])), "-start_number",
           str(f0), "-i", str(pasta_q / "q_%04d.png")]
    if CB.res_render(cena) != (w, h):
        cmd += ["-vf", f"scale={w}:{h}:flags=lanczos,unsharp=5:5:0.35:5:5:0.0"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-f", "mp4", str(destino)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)
