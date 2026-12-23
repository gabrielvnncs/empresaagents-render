"""Contas de vetor e curvas de velocidade (Python puro: roda no ensaio e dentro do Blender)."""

from __future__ import annotations

import math

Vec = tuple[float, float, float]


def v3(p) -> Vec:  # noqa: ANN001
    p = list(p)
    if len(p) == 2:
        p.append(0.0)
    if len(p) != 3:
        raise ValueError("posição precisa de 2 ou 3 números (x, y[, z])")
    return (float(p[0]), float(p[1]), float(p[2]))


def soma(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def esc(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def lerp(a: Vec, b: Vec, u: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


def norma(a: Vec) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def unit(a: Vec) -> Vec:
    n = norma(a)
    return (0.0, 0.0, 1.0) if n < 1e-9 else (a[0] / n, a[1] / n, a[2] / n)


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def rot_z(p: Vec, graus: float) -> Vec:
    a = math.radians(graus)
    c, s = math.cos(a), math.sin(a)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c, p[2])


def rot_xyz(p: Vec, r: Vec) -> Vec:
    """Rotação de Euler XYZ (graus), igual ao Blender (rotation_mode 'XYZ': aplica X, depois Y, depois Z)."""
    x, y, z = p
    a, b, c = (math.radians(v) for v in r)
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    x, z = x * math.cos(b) + z * math.sin(b), -x * math.sin(b) + z * math.cos(b)
    x, y = x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)
    return (x, y, z)


def yaw_para(de: Vec, para: Vec) -> float:
    """Rotação Z (graus) para quem está em `de` olhar para `para` (convenção: rotação 0 olha para -Y)."""
    dx, dy = para[0] - de[0], para[1] - de[1]
    if abs(dx) + abs(dy) < 1e-9:
        return 0.0
    return math.degrees(math.atan2(dx, -dy))


def sinais_continuos(quats, ref=None) -> list[int]:  # noqa: ANN001
    """Sinal (+1 ou -1) para cada quatérnio (w, x, y, z) da sequência: q e -q são a MESMA rotação, mas quem mistura
    componente a componente (o NLA do Blender) passa perto do zero quando os sinais são opostos, e o osso vai para
    qualquer lado. O primeiro fica do lado de ``ref``; cada um dos outros, do lado do anterior."""
    out: list[int] = []
    ant = ref
    for q in quats:
        s = -1 if ant is not None and sum(a * b for a, b in zip(q, ant)) < 0 else 1
        out.append(s)
        ant = tuple(s * x for x in q)
    return out


def tempo_de_virar(graus: float) -> float:
    """Segundos para o personagem virar o corpo: 0,35 (quase nada) a 0,6 (meia-volta)."""
    return 0.35 + 0.25 * min(1.0, abs((graus + 180.0) % 360.0 - 180.0) / 180.0)


def clamp(x: float, a: float, b: float) -> float:
    return a if x < a else b if x > b else x


def _suave(u: float) -> float:
    return u * u * (3 - 2 * u)


def _salto(u: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (u - 1) ** 3 + c1 * (u - 1) ** 2


CURVAS = {
    "linear": lambda u: u,
    "suave": _suave,
    "acelera": lambda u: u * u,
    "freia": lambda u: 1 - (1 - u) * (1 - u),
    "salto": _salto,
}
"""Curvas de velocidade dos movimentos: linear, suave (começa e termina devagar), acelera, freia, salto (passa um
pouco e volta)."""


def curva(nome: str):  # noqa: ANN201
    if nome not in CURVAS:
        raise ValueError(f"curva '{nome}' não existe ({', '.join(CURVAS)})")
    return CURVAS[nome]


def ruido(t: float, semente: float) -> float:
    """Ruído suave e determinístico em [-1, 1] (soma de senos de frequências 'irracionais')."""
    return (math.sin(t * 37.0 + semente * 1.7) * 0.5 + math.sin(t * 23.3 + semente * 3.1) * 0.3
            + math.sin(t * 51.7 + semente * 0.7) * 0.2)


def comprimento(pts: list[Vec]) -> float:
    return sum(norma(sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1))


def ponto_no_caminho(pts: list[Vec], s: float) -> tuple[Vec, Vec]:
    """Ponto a `s` metros do início do caminho (poligonal) e a direção ali."""
    if len(pts) == 1:
        return pts[0], (0.0, 1.0, 0.0)
    resto = max(0.0, s)
    for i in range(len(pts) - 1):
        d = sub(pts[i + 1], pts[i])
        L = norma(d)
        if resto <= L or i == len(pts) - 2:
            u = 0.0 if L < 1e-9 else clamp(resto / L, 0.0, 1.0)
            return lerp(pts[i], pts[i + 1], u), unit(d)
        resto -= L
    return pts[-1], unit(sub(pts[-1], pts[-2]))
