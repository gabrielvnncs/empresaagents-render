"""Núcleo do KIT DE CENA: grafo de cena + linha do tempo + avaliador (Python puro, sem bpy).

O programa do Pincel chama a API (`Video`, `Coisa`, `Personagem`, efeitos, câmera). Cada chamada só REGISTRA algo na
linha do tempo; nada é desenhado aqui. Depois, quem consome a cena pergunta "onde está isto no instante t?":
- o ENSAIO (kit/ensaio.py) mede a cena em segundos, no contêiner;
- o BLENDER (blender/kit_blender.py) monta a geometria e grava as chaves de animação quadro a quadro com ESTE mesmo
  avaliador — o que o ensaio mede é exatamente o que vai ser renderizado.

Convenções: metros, Z para cima, graus; rotação 0 olha para -Y (para a câmera padrão). Tempo em segundos desde o
início do vídeo (use na_palavra/entre_palavras para prender à narração)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from . import boneco as _B
from . import construtores as _K
from . import grafico as _G
from . import mat as M
from .tempo import ErroKit, Narracao

VERSAO_KIT = 1
PASTA = Path(__file__).resolve().parent
LIMITE_AVISO_DESTAQUES = 4
"""Mais que isto de efeitos/rótulos ao mesmo tempo no mesmo plano vira AVISO de legibilidade (nunca erro)."""
LIMITE_AVISO_OBJETOS = 10
TELA_MAX_PARTICULA = 0.045
"""E7.7a.2 (2/2): uma partícula do fluxo nunca passa desta fração da ALTURA da tela (perto da câmera ela encolhe: o
pulso amarelo do plano 'CURTINHO' da Sessão 1 virou uma bola gigante na frente da câmera)."""
TELA_MAX_PULSO = 0.32
"""O anel do pulso nunca passa desta fração da altura da tela."""


def linha_do_programa() -> int | None:
    """Linha do programa do Pincel que está chamando o kit agora (para o ensaio dizer ONDE está o problema)."""
    import sys

    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_filename == "<programa>":
            return f.f_lineno
        f = f.f_back
    return None

PALETA = {"amarelo": "#FFD23F", "laranja": "#FF8A1F", "vermelho": "#FF4D5E", "verde": "#3FD46B", "azul": "#3FA7FF",
          "roxo": "#B06BFF", "branco": "#FFFFFF", "preto": "#1A1A1A", "cinza": "#8A8F98", "ciano": "#3FE0E0",
          "rosa": "#FF7EB6", "marrom": "#8B5A2B"}


def cor_hex(c: Any, padrao: str = "#FFD23F") -> str:
    """'#RRGGBB', nome da paleta (amarelo, vermelho…) ou [r, g, b] 0–1 → '#RRGGBB'."""
    if c is None:
        return padrao
    if isinstance(c, (list, tuple)) and len(c) == 3:
        return "#" + "".join(f"{int(M.clamp(float(v), 0, 1) * 255 + 0.5):02X}" for v in c)
    s = str(c).strip()
    if s.lower() in PALETA:
        return PALETA[s.lower()]
    if len(s) == 7 and s.startswith("#"):
        try:
            int(s[1:], 16)
            return s.upper()
        except ValueError:
            pass
    raise ErroKit(f"cor '{c}' inválida (use #RRGGBB ou {', '.join(PALETA)})")


def _ler_json(nome: str) -> dict[str, Any]:
    try:
        return json.loads((PASTA / nome).read_text(encoding="utf-8"))
    except OSError:
        return {}


_CACHE: dict[str, Any] = {}


GRAMA = "#79C653"
"""Verde do chão de grama (referência da fase 1)."""


def cenarios_base() -> dict[str, Any]:
    if "cen" not in _CACHE:
        _CACHE["cen"] = _ler_json("cenarios.json")
    return _CACHE["cen"]


def dimensoes() -> dict[str, Any]:
    if "dim" not in _CACHE:
        _CACHE["dim"] = _ler_json("dimensoes.json")
    return _CACHE["dim"]


# ====================================================================== tempo
class Tempo(float):
    """Um instante (s) — float com a origem anotada (ex.: a palavra da narração)."""

    origem = ""


def _t(x: Any, nome: str = "em") -> float:
    if isinstance(x, (tuple, list)) and len(x) == 2:
        x = x[0]
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise ErroKit(f"'{nome}' precisa ser um tempo em segundos (ou kit.na_palavra(...)), não {x!r}") from None
    if v < 0 or v > 3600:
        raise ErroKit(f"'{nome}' = {v} fora do vídeo")
    return v


def _janela(em: Any, dur: Any, durante: Any, padrao: float) -> tuple[float, float]:
    if durante is not None:
        if not (isinstance(durante, (tuple, list)) and len(durante) == 2):
            raise ErroKit("'durante' precisa ser (inicio, fim) — ex.: kit.entre_palavras(3, 8)")
        a, b = _t(durante[0], "durante"), _t(durante[1], "durante")
        return a, max(a + 0.04, b)
    a = _t(em if em is not None else 0.0)
    d = padrao if dur is None else float(dur)
    if d < 0:
        raise ErroKit("'dur' não pode ser negativa")
    return a, a + max(0.0, d)


def _num(v: Any, nome: str, mini: float, maxi: float) -> float:
    """Número de um parâmetro de construtor, com erro claro (volta ao Pincel) fora da faixa."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ErroKit(f"{nome} precisa ser um número, veio {v!r}") from None
    if not (mini <= x <= maxi):
        raise ErroKit(f"{nome} = {x:g} fora da faixa ({mini:g} a {maxi:g})")
    return x


# ====================================================================== segmentos
class Seg:
    """Trecho de movimento de um canal (pos, rot, esc). tipo: para | delta | caminho | solto."""

    __slots__ = ("t0", "t1", "tipo", "dado", "curva", "A", "B", "ordem")

    def __init__(self, t0: float, t1: float, tipo: str, dado: Any, curva: str, ordem: int) -> None:
        self.t0, self.t1, self.tipo, self.dado, self.curva, self.ordem = t0, t1, tipo, dado, curva, ordem
        self.A: Any = None
        self.B: Any = None


class Canal:
    """Valor (vetor de 3) que muda por segmentos; os aditivos (oscilar, tremer) somam por cima."""

    def __init__(self, base: M.Vec) -> None:
        self.base = base
        self.segs: list[Seg] = []
        self.aditivos: list[tuple[float, float, Any]] = []
        self._pronto = False

    def add(self, seg: Seg) -> None:
        self.segs.append(seg)
        self._pronto = False

    def preparar(self, ent: Ent) -> None:
        if self._pronto:
            return
        self.segs.sort(key=lambda s: (s.t0, s.ordem))
        atual = self.base
        for s in self.segs:
            s.A = self._valor_sem(s.t0, s, ent) if s.tipo != "solto" else None
            if s.tipo == "para":
                s.B = s.dado
            elif s.tipo == "delta":
                s.B = M.soma(s.A, s.dado)
            elif s.tipo == "caminho":
                s.B = s.dado[-1]
            elif s.tipo == "solto":  # largou o que segurava: fica onde a mão estava
                s.A = s.B = ent.video._mao(s.dado, s.t0)
            atual = s.B
        del atual
        self._pronto = True

    def _valor_sem(self, t: float, ate: Seg, ent: Ent) -> M.Vec:
        v = self.base
        for s in self.segs:
            if s is ate:
                break
            v = self._aplicar(s, t, v)
        return v

    @staticmethod
    def _aplicar(s: Seg, t: float, v: M.Vec) -> M.Vec:
        if t < s.t0:
            return v
        if t >= s.t1 or s.t1 <= s.t0:
            return s.B
        u = M.curva(s.curva)((t - s.t0) / (s.t1 - s.t0))
        if s.tipo == "caminho":
            pts = [s.A] + list(s.dado)
            p, _ = M.ponto_no_caminho(pts, u * M.comprimento(pts))
            return p
        return M.lerp(s.A, s.B, u)

    def valor(self, t: float, ent: Ent) -> M.Vec:
        self.preparar(ent)
        v = self.base
        for s in self.segs:
            if t < s.t0:
                break
            v = self._aplicar(s, t, v)
        for a, b, f in self.aditivos:
            if a <= t <= b:
                v = M.soma(v, f(t))
        return v


def _envelope(t: float, a: float, b: float, rampa: float = 0.15) -> float:
    if t < a or t > b:
        return 0.0
    r = min(rampa, (b - a) / 2) or 1e-6
    return M.clamp(min((t - a) / r, (b - t) / r), 0.0, 1.0)


CLARO_MAX = 0.85
"""E7.10.5: valor máximo (0–1) da cor de piso e parede de um cômodo ANTES da luz: mais claro que isto estoura."""


def cor_interior(cor: str) -> str:
    """A cor de piso/parede com o valor (o canal mais alto) em no máximo CLARO_MAX: mesmo tom e saturação."""
    r, g, b = (int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5))
    k = min(1.0, CLARO_MAX / max(r, g, b, 1e-6))
    return "#%02X%02X%02X" % tuple(int(round(x * k * 255)) for x in (r, g, b))


# ====================================================================== entidades
ANTES = -1.0
"""Instante de quem já começa aberto (janela='aberta'): antes do vídeo, não conta como imagem nova."""


class Ent:
    """Qualquer coisa da cena: peça do cenário, objeto (blueprint), personagem, animal, partícula, efeito, texto."""

    def __init__(self, video: Video, tipo: str, nome: str, pos: M.Vec, rot: float | M.Vec = 0.0, escala: float = 1.0,
                 tam: M.Vec = (0.5, 0.5, 0.5), centro: M.Vec = (0.0, 0.0, 0.5), dados: dict[str, Any] | None = None,
                 cenario: bool = False) -> None:
        self.video = video
        self.id = f"e{len(video.ents):03d}"
        self.tipo = tipo
        self.nome = nome
        r = (0.0, 0.0, float(rot)) if isinstance(rot, (int, float)) else M.v3(rot)
        self.pos = Canal(M.v3(pos))
        self.rot = CanalRot(r)
        self.esc = Canal((float(escala),) * 3)
        self.tam = tam
        """Meia-extensão (x, y, z) da caixa da coisa, em metros, sem escala."""
        self.centro = centro
        """Centro da caixa em relação à origem (sem escala)."""
        self.dados = dados or {}
        self.cenario = cenario
        self.vis: list[tuple[float, str, float, str]] = []
        """(t, 'aparecer'|'sumir', dur, modo 'pop'|'fade'|'corte')."""
        self.cores: list[tuple[float, float, str | None, str]] = []
        self.brilhos: list[tuple[float, float, str | None, float]] = []
        self.estados: list[tuple[float, str]] = []
        self.pivos: list[tuple[float, float, str, str, float, str, bool]] = []
        """(t0, t1, pivô, eixo, graus | rps, curva, continuo)."""
        self.cortes: list[tuple[float, float]] = []
        self.segurado: list[tuple[float, float, str, str]] = []
        """(t0, t1, id de quem segura, mão)."""
        self.destaque = tipo in ("seta", "fluxo", "rotulo", "pulso", "tela", "sinal", "vento")
        self.linha = linha_do_programa()
        self._cache: dict[tuple, Any] = {}
        """E7.10.3: caixas já calculadas por instante — só depois que o programa terminou (vídeo congelado)."""
        video.ents.append(self)

    # -------------------------------------------------- avaliação
    def posicao(self, t: float) -> M.Vec:
        for a, b, quem, mao in self.segurado:
            if a <= t < b:
                return self.video._mao((quem, mao), t)
        return self.pos.valor(t, self)

    def rotacao(self, t: float) -> M.Vec:
        return self.rot.valor(t, self)

    def escala(self, t: float) -> M.Vec:
        e = self.esc.valor(t, self)
        k = self._pop(t)
        return (e[0] * k, e[1] * k, e[2] * k)

    def _eventos_vis(self) -> list[tuple[float, str, float, str]]:
        return sorted(self.vis, key=lambda v: v[0])

    def visivel_inicio(self) -> bool:
        ev = self._eventos_vis()
        return not (ev and ev[0][1] == "aparecer")

    def opacidade(self, t: float) -> float:
        op = 1.0 if self.visivel_inicio() else 0.0
        for t0, tipo, dur, modo in self._eventos_vis():
            if t < t0:
                break
            alvo = 1.0 if tipo == "aparecer" else 0.0
            if modo == "fade" and dur > 0 and t < t0 + dur:
                u = (t - t0) / dur
                op = op + (alvo - op) * u
            else:
                op = alvo
        return op

    def _pop(self, t: float) -> float:
        k = 1.0
        for t0, tipo, dur, modo in self._eventos_vis():
            if modo != "pop" or t < t0 or t > t0 + dur:
                continue
            u = (t - t0) / max(dur, 1e-3)
            k = M.CURVAS["salto"](u) if tipo == "aparecer" else 1.0 - M.CURVAS["acelera"](u)
            k = max(0.001, k)
        return k

    def visivel(self, t: float) -> bool:
        if any(a <= t < b for a, b in self.dados.get("oculto") or ()):  # tirado de um plano de corte (kit/corte.py)
            return False
        if self.dados.get("olhos") and self._e_a_camera(t):
            return False
        return self.opacidade(t) > 0.02 and self._pop(t) > 0.02

    def _e_a_camera(self, t: float) -> bool:
        """E7.10.6: num plano pov deste personagem a câmera está nos olhos dele: ele não aparece nem tapa nada (antes a
        própria cabeça contava como obstáculo e o plano era sempre trocado por outro)."""
        ps = [p for p in self.video.planos if p.t0 <= t]
        return bool(ps) and ps[-1].tipo == "pov" and any(ps[-1] is p for p in self.dados["olhos"])

    def em_cena(self, t: float) -> bool:
        """Visível, ou o cômodo trocado pela cópia aparada num plano de corte lateral (os pontos dele continuam valendo)."""
        return self.visivel(t) or (self.cenario and any(a <= t < b for a, b in self.dados.get("oculto") or ()))

    def caixa(self, t: float) -> tuple[M.Vec, M.Vec]:
        """(centro no mundo, meia-extensão no mundo) da caixa alinhada aos eixos (aproximada). Considera a rotação
        inteira (uma escada que tomba em X deita de verdade na medição)."""
        ch = ("c", t) if self.video._congelado else None
        if ch is not None and ch in self._cache:
            return self._cache[ch]
        p = self.posicao(t)
        r = self.rotacao(t)
        e = self.escala(t)
        out = _caixa_girada(p, r, (self.centro[0] * e[0], self.centro[1] * e[1], self.centro[2] * e[2]),
                            (self.tam[0] * e[0], self.tam[1] * e[1], self.tam[2] * e[2]))
        return self._guardar(ch, out)

    def _guardar(self, ch: tuple | None, valor: Any) -> Any:
        if ch is not None:
            if len(self._cache) > 3000:
                self._cache.clear()
            self._cache[ch] = valor
        return valor

    def caixas(self, t: float, sem_vidro: bool = False, minimo: float = 0.05) -> list[tuple[M.Vec, M.Vec]]:
        """Caixas no mundo para oclusão: uma por PARTE nos objetos de blueprint (uma cerca de fios finos não vira um
        bloco sólido), a caixa inteira nas outras coisas. `minimo`: menor meia-medida (0 = a peça como ela é)."""
        bp = self.dados.get("blueprint") if self.tipo == "objeto" else None
        if not bp:
            return [self.caixa(t)]
        ch = ("cs", t, sem_vidro, minimo) if self.video._congelado else None
        if ch is not None and ch in self._cache:
            return self._cache[ch]
        p = self.posicao(t)
        giro = self.rotacao(t)
        e = self.escala(t)
        out = []
        mats = bp.get("materiais") or {}
        pivos = bp.get("pivos") or {}
        for parte in bp["partes"]:
            if sem_vidro and (mats.get(parte.get("material")) or {}).get("vidro"):
                continue  # vidro não tapa nada (a janela, a vitrine)
            parte = self._parte_no_pivo(parte, pivos, t)
            if parte.get("forma") == "tubo" and parte.get("pontos"):  # tubo: a caixa justa (raio de verdade)
                rr = float(parte.get("raio") or 0.02)
                q = [M.v3(x) for x in parte["pontos"]]
                lo = [min(x[i] for x in q) - rr for i in range(3)]
                hi = [max(x[i] for x in q) + rr for i in range(3)]
                tam = tuple((hi[i] - lo[i]) / 2 for i in range(3))
                centro = tuple((hi[i] + lo[i]) / 2 for i in range(3))
            else:
                tam, centro = extensao_blueprint({"partes": [parte]}, minimo)
            out.append(_caixa_girada(p, giro, (centro[0] * e[0], centro[1] * e[1], centro[2] * e[2]),
                                     (tam[0] * e[0], tam[1] * e[1], tam[2] * e[2])))
        return self._guardar(ch, out)

    def finas(self, sem_vidro: bool = False) -> list[bool | None]:
        """E7.10.2: para cada caixa de caixas(), se a PARTE é fina e comprida (arame, degrau, trilho, cano) pelo
        tamanho PRÓPRIO dela. A caixa já girada de um trilho inclinado (a escada encostada no muro) deixa de parecer
        fina e tapava o ladrão no ensaio. None = sem blueprint (vale a caixa)."""
        bp = self.dados.get("blueprint") if self.tipo == "objeto" else None
        if not bp:
            return [None]
        mats = bp.get("materiais") or {}
        e = self.escala(0.0)
        out: list[bool | None] = []
        for parte in bp["partes"]:
            if sem_vidro and (mats.get(parte.get("material")) or {}).get("vidro"):
                continue
            if parte.get("forma") == "tubo" and parte.get("pontos"):
                out.append(None)  # tubo dobrado: vale a caixa justa
                continue
            tam, _c = extensao_blueprint({"partes": [{**parte, "rot": [0, 0, 0]}]})
            a, b, c = sorted((tam[0] * e[0], tam[1] * e[1], tam[2] * e[2]))
            out.append(b * 2 < 0.12 and c > 4 * b)
        return out

    def giro_pivo(self, t: float, peca: str) -> M.Vec:
        """Giro (graus x, y, z) da peça articulada no instante t: soma das aberturas/fechamentos até ali (o giro sem
        parar de hélice não conta: a caixa de uma hélice girando é a mesma)."""
        g = [0.0, 0.0, 0.0]
        for a, b, nome, eixo, graus, _curva, continuo in self.pivos:
            if nome != peca or continuo or t <= a:
                continue
            f = 1.0 if b <= a else M.clamp((t - a) / (b - a), 0.0, 1.0)
            g["xyz".index(eixo)] += graus * f
        return (g[0], g[1], g[2])

    def _parte_no_pivo(self, parte: dict[str, Any], pivos: dict[str, Any], t: float) -> dict[str, Any]:
        """E7.10: a parte presa a um pivô (porta aberta) no lugar onde o render a põe — senão o ensaio acha que a porta
        aberta continua tapando o interior."""
        pai = parte.get("pai")
        if not pai or pai not in pivos or not self.pivos or parte.get("forma") in ("tubo", "perfil"):
            return parte
        g = self.giro_pivo(t, pai)
        if not any(abs(x) > 1e-6 for x in g):
            return parte
        piv = M.v3((pivos[pai] or {}).get("pos") or (0, 0, 0))
        pos = M.v3(parte.get("pos") or (0, 0, 0))
        q = M.rot_xyz(M.sub(pos, piv), g)
        rot = parte.get("rot") or (0, 0, 0)
        return {**parte, "pos": list(M.soma(piv, q)), "rot": [float(rot[i]) + g[i] for i in range(3)]}

    def raio(self) -> float:
        e = self.esc.base
        return max(0.05, max(self.tam[0] * e[0], self.tam[1] * e[1], self.tam[2] * e[2]))

    def cor_em(self, t: float, parte: str | None = None) -> str | None:
        c = None
        for t0, t1, p, cor in sorted(self.cores, key=lambda x: x[0]):
            if t >= t0 and (p is None or p == parte):
                c = cor
        return c

    def brilho_em(self, t: float, parte: str | None = None) -> float | None:
        v = None
        for t0, t1, p, b in sorted(self.brilhos, key=lambda x: x[0]):
            if t0 <= t <= t1 and (p is None or p == parte):
                v = b
        return v

    def cortado(self, t: float) -> bool:
        return any(a <= t < b for a, b in self.cortes)

    def eventos(self) -> list[tuple[float, str]]:
        """Instantes em que algo NOVO começa nesta coisa (para a métrica de imagem nova)."""
        if self.dados.get("auto"):  # posto pelo kit (a parede que fecha o cômodo): não é imagem nova
            return []
        ev = [(v[0], f"{self.nome}: {v[1]}") for v in self.vis]
        for canal, rot in ((self.pos, "move"), (self.rot, "gira"), (self.esc, "escala")):
            ev += [(s.t0, f"{self.nome}: {rot}") for s in canal.segs if s.t1 > s.t0]
            ev += [(a, f"{self.nome}: {rot}") for a, _b, _f in canal.aditivos]
        ev += [(c[0], f"{self.nome}: cor") for c in self.cores] + [(b[0], f"{self.nome}: brilho") for b in self.brilhos]
        ev += [(e[0], f"{self.nome}: estado") for e in self.estados] + [(p[0], f"{self.nome}: peça") for p in self.pivos if p[0] >= 0]
        ev += [(c[0], f"{self.nome}: corte") for c in self.cortes]
        if not self.vis and self.tipo not in ("peca", "caixa") and not self.cenario:
            ev.append((0.0, f"{self.nome}: em cena"))
        return ev


def _caixa_girada(p: M.Vec, r: M.Vec, centro: M.Vec, meia: M.Vec) -> tuple[M.Vec, M.Vec]:
    """Caixa local (centro, meia-extensão) girada por r (Euler XYZ) e posta em p → caixa alinhada aos eixos."""
    if abs(r[0]) < 1e-6 and abs(r[1]) < 1e-6:
        a = math.radians(r[2])
        ca, sa = abs(math.cos(a)), abs(math.sin(a))
        c = M.soma(p, M.rot_z(centro, r[2]))
        return c, (meia[0] * ca + meia[1] * sa, meia[0] * sa + meia[1] * ca, meia[2])
    cantos = [M.rot_xyz((centro[0] + sx * meia[0], centro[1] + sy * meia[1], centro[2] + sz * meia[2]), r)
              for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    lo = [min(q[i] for q in cantos) for i in range(3)]
    hi = [max(q[i] for q in cantos) for i in range(3)]
    return (p[0] + (lo[0] + hi[0]) / 2, p[1] + (lo[1] + hi[1]) / 2, p[2] + (lo[2] + hi[2]) / 2), \
        tuple((hi[i] - lo[i]) / 2 for i in range(3))


# ====================================================================== handles (o que o programa recebe)
class Coisa:
    """Algo na cena que se move: objeto (blueprint), peça do cenário, personagem, animal. Todos os movimentos aceitam
    `em` (início, s), `dur` (duração, s) ou `durante=(inicio, fim)`, e `curva` (linear, suave, acelera, freia,
    salto). Devolvem a própria coisa (dá para encadear)."""

    def __init__(self, ent: Ent) -> None:
        self._e = ent

    @property
    def nome(self) -> str:
        """Nome da coisa na cena."""
        return self._e.nome

    def onde(self, t: float = 0.0) -> tuple[float, float, float]:
        """Posição (x, y, z) da coisa no instante t."""
        return self._e.posicao(_t(t, "t"))

    def ponto(self, nome: str = "centro") -> Ancora:
        """Ponto preso à coisa (acompanha o movimento): 'centro', 'topo', 'base', 'frente', 'tras', 'esquerda',
        'direita', 'cabeca', 'mao' ou uma âncora do blueprint (ex.: 'motor', 'porta')."""
        return Ancora(self._e, nome)

    # ---- posição
    def posicionar(self, pos, em=0.0) -> Coisa:  # noqa: ANN001
        """Coloca a coisa em `pos` (x, y[, z]) no instante `em`, sem animação (corte seco)."""
        t = _t(em)
        self._e.pos.add(Seg(t, t, "para", M.v3(_pos(pos, t)), "linear", _ordem(self)))
        return self

    def mover(self, para, em=0.0, dur=1.0, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Vai até `para` (posição, outra coisa ou ponto) de `em` até `em+dur`."""
        a, b = _janela(em, dur, durante, 1.0)
        M.curva(curva)
        self._e.pos.add(Seg(a, b, "para", M.v3(_pos(para, b)), curva, _ordem(self)))
        return self

    def deslocar(self, dx=0.0, dy=0.0, dz=0.0, em=0.0, dur=1.0, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Anda (dx, dy, dz) metros a partir de onde estiver."""
        a, b = _janela(em, dur, durante, 1.0)
        self._e.pos.add(Seg(a, b, "delta", (float(dx), float(dy), float(dz)), curva, _ordem(self)))
        return self

    def subir(self, metros=1.0, em=0.0, dur=1.0, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Sobe `metros` (Z)."""
        return self.deslocar(0, 0, metros, em, dur, durante, curva)

    def descer(self, metros=1.0, em=0.0, dur=1.0, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Desce `metros` (Z)."""
        return self.deslocar(0, 0, -float(metros), em, dur, durante, curva)

    def seguir_caminho(self, pontos, em=0.0, dur=2.0, durante=None, curva="linear", virar=True) -> Coisa:  # noqa: ANN001
        """Percorre os `pontos` (lista de posições/coisas/pontos) em ordem. `virar`: vai olhando para onde anda."""
        a, b = _janela(em, dur, durante, 2.0)
        pts = [M.v3(_pos(p, a)) for p in pontos]
        if not pts:
            raise ErroKit("seguir_caminho precisa de pelo menos 1 ponto")
        self._e.pos.add(Seg(a, b, "caminho", pts, curva, _ordem(self)))
        if virar:
            ini = self._e.pos.valor(a - 1e-4, self._e) if a > 0 else self._e.pos.base
            todos = [ini] + pts
            L = M.comprimento(todos) or 1.0
            acum = 0.0
            for i in range(len(todos) - 1):
                seg = M.norma(M.sub(todos[i + 1], todos[i]))
                if seg < 1e-6:
                    continue
                ti = a + (b - a) * (acum / L)
                self._virar_para_yaw(M.yaw_para(todos[i], todos[i + 1]), ti, min(0.25, (b - a) * seg / L))
                acum += seg
        return self

    # ---- rotação
    def girar(self, graus=None, eixo="z", em=0.0, dur=1.0, durante=None, curva="suave", rps=None) -> Coisa:  # noqa: ANN001
        """Gira `graus` no `eixo` ('x', 'y', 'z') — ou gira sem parar a `rps` voltas por segundo durante a janela."""
        a, b = _janela(em, dur, durante, 1.0)
        i = _eixo(eixo)
        if rps is not None:
            g = float(rps) * 360.0 * (b - a)
            curva = "linear"
        elif graus is None:
            raise ErroKit("girar precisa de 'graus' ou de 'rps'")
        else:
            g = float(graus)
        d = [0.0, 0.0, 0.0]
        d[i] = g
        self._e.rot.add(Seg(a, b, "delta", tuple(d), curva, _ordem(self)))
        return self

    def virar(self, para=None, graus=None, em=0.0, dur=0.4, curva="suave") -> Coisa:  # noqa: ANN001
        """Vira (no chão) para olhar para `para` (posição/coisa) ou para a direção absoluta `graus` (0 = -Y)."""
        a = _t(em)
        if para is not None:
            alvo = M.v3(_pos(para, a))
            yaw = M.yaw_para(self._e.pos.valor(a, self._e), alvo)
        elif graus is not None:
            yaw = float(graus)
        else:
            raise ErroKit("virar precisa de 'para' ou de 'graus'")
        self._virar_para_yaw(yaw, a, float(dur))
        return self

    def _virar_para_yaw(self, yaw: float, a: float, dur: float) -> None:
        self._e.rot.add(Seg(a, a + max(0.0, dur), "yaw", float(yaw), "suave", _ordem(self)))

    def _virar_andando(self, yaw: float, a: float, dur: float) -> None:
        """Vira para onde vai andar em 0,35 a 0,6 s, conforme o ângulo (nunca mais que o tempo do trajeto)."""
        self._virar_para_yaw(yaw, a, min(M.tempo_de_virar(yaw - self._e.rotacao(a)[2]), max(0.25, dur)))

    def oscilar(self, graus=20.0, eixo="z", hz=1.0, em=0.0, dur=2.0, durante=None) -> Coisa:  # noqa: ANN001
        """Vai e volta em torno do eixo (ventilador, pêndulo, sinal de 'não')."""
        a, b = _janela(em, dur, durante, 2.0)
        i = _eixo(eixo)
        g, f = float(graus), float(hz)

        def fn(t: float, a=a, b=b) -> M.Vec:
            v = [0.0, 0.0, 0.0]
            v[i] = g * math.sin(2 * math.pi * f * (t - a)) * _envelope(t, a, b)
            return tuple(v)  # type: ignore[return-value]

        self._e.rot.aditivos.append((a, b, fn))
        return self

    def balancar(self, metros=0.1, eixo="z", hz=1.0, em=0.0, dur=2.0, durante=None) -> Coisa:  # noqa: ANN001
        """Vai e volta em linha (sobe e desce, flutua)."""
        a, b = _janela(em, dur, durante, 2.0)
        i = _eixo(eixo)
        m, f = float(metros), float(hz)

        def fn(t: float, a=a, b=b) -> M.Vec:
            v = [0.0, 0.0, 0.0]
            v[i] = m * math.sin(2 * math.pi * f * (t - a)) * _envelope(t, a, b)
            return tuple(v)  # type: ignore[return-value]

        self._e.pos.aditivos.append((a, b, fn))
        return self

    def tremer(self, forca=0.04, em=0.0, dur=0.8, durante=None) -> Coisa:  # noqa: ANN001
        """Treme (choque, máquina ligada, susto). `forca` em metros."""
        a, b = _janela(em, dur, durante, 0.8)
        k = float(forca)
        sem = float(len(self._e.pos.aditivos) + 1)

        def fn(t: float, a=a, b=b) -> M.Vec:
            env = _envelope(t, a, b, 0.05)
            return (k * M.ruido(t, sem) * env, k * M.ruido(t, sem + 5) * env * 0.6, k * M.ruido(t, sem + 9) * env * 0.5)

        self._e.pos.aditivos.append((a, b, fn))
        return self

    # ---- escala, visibilidade
    def escalar(self, fator=1.0, em=0.0, dur=0.6, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Muda o tamanho para `fator` × o tamanho original."""
        a, b = _janela(em, dur, durante, 0.6)
        f = float(fator)
        if f <= 0:
            raise ErroKit("escalar: fator precisa ser > 0")
        self._e.esc.add(Seg(a, b, "para", (f * self._e.esc.base[0],) * 3, curva, _ordem(self)))
        return self

    def aparecer(self, em=0.0, modo="pop", dur=0.35) -> Coisa:  # noqa: ANN001
        """Aparece em `em` ('pop' cresce com um pulinho, 'fade' vai surgindo, 'corte' de uma vez). Antes disso a coisa
        fica escondida."""
        _modo(modo)
        self._e.vis.append((_t(em), "aparecer", float(dur), modo))
        return self

    def sumir(self, em=0.0, modo="pop", dur=0.3) -> Coisa:  # noqa: ANN001
        """Some em `em` ('pop', 'fade' ou 'corte')."""
        _modo(modo)
        self._e.vis.append((_t(em), "sumir", float(dur), modo))
        return self

    def cor(self, cor, em=0.0, parte=None) -> Coisa:  # noqa: ANN001
        """Troca a cor (da coisa inteira ou de uma `parte` do blueprint) a partir de `em`."""
        self._e.cores.append((_t(em), 1e9, parte, cor_hex(cor)))
        return self

    def brilho(self, forca=4.0, em=0.0, dur=1.0, durante=None, parte=None) -> Coisa:  # noqa: ANN001
        """Faz brilhar (emissão) durante a janela; `parte` limita a uma parte do blueprint."""
        a, b = _janela(em, dur, durante, 1.0)
        self._e.brilhos.append((a, b, parte, float(forca)))
        return self

    def estado(self, nome, em=0.0) -> Coisa:  # noqa: ANN001
        """Liga um ESTADO declarado no blueprint (ex.: 'porta_aberta', 'motor_ligado') a partir de `em`."""
        est = (self._e.dados.get("blueprint") or {}).get("estados") or {}
        if nome not in est:
            raise ErroKit(f"'{self.nome}' não tem o estado '{nome}' (tem: {', '.join(est) or 'nenhum'})")
        self._e.estados.append((_t(em), str(nome)))
        return self

    # ---- peças articuladas (pivôs do blueprint)
    def abrir(self, peca, graus=90.0, eixo="z", em=0.0, dur=0.6, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Abre uma peça articulada (pivô do blueprint: porta, tampa, janela) girando `graus` no `eixo`. No cômodo do
        kit: quarto.abrir('janela') e quarto.abrir('porta') já sabem para que lado e quanto."""
        a, b = (ANTES, ANTES) if em == ANTES else _janela(em, dur, durante, 0.6)
        folhas = self._aberturas(peca)
        if folhas:
            for piv, g in folhas:
                ja = sum(p[4] for p in self._e.pivos if p[2] == piv and not p[6] and p[0] <= a)
                if abs(g - ja) > 0.5:  # (já aberta: nada a fazer)
                    self._e.pivos.append((a, b, piv, "z", float(g) - ja, curva, False))
            return self
        self._pivo(peca)
        self._e.pivos.append((a, b, str(peca), _eixo_txt(eixo), float(graus), curva, False))
        return self

    def fechar(self, peca, eixo="z", em=0.0, dur=0.6, durante=None, curva="suave") -> Coisa:  # noqa: ANN001
        """Fecha a peça (volta ao ângulo original)."""
        a, b = _janela(em, dur, durante, 0.6)
        folhas = self._aberturas(peca)
        if folhas:
            for piv, _g in folhas:
                ja = sum(p[4] for p in self._e.pivos if p[2] == piv and not p[6] and p[0] < a)
                self._e.pivos.append((a, b, piv, "z", -ja, curva, False))
            return self
        self._pivo(peca)
        aberto = sum(p[4] for p in self._e.pivos if p[2] == peca and not p[6] and p[0] < a)
        self._e.pivos.append((a, b, str(peca), _eixo_txt(eixo), -aberto, curva, False))
        return self

    def girar_peca(self, peca, rps=2.0, eixo="z", em=0.0, dur=2.0, durante=None) -> Coisa:  # noqa: ANN001
        """Gira uma peça sem parar (hélice, ventoinha, roda) a `rps` voltas por segundo."""
        a, b = _janela(em, dur, durante, 2.0)
        self._pivo(peca)
        self._e.pivos.append((a, b, str(peca), _eixo_txt(eixo), float(rps), "linear", True))
        return self

    def _aberturas(self, peca: Any) -> list[Any]:
        """E7.10.5: os pivôs (e o giro de cada um) que abrem a janela/porta do cômodo do kit."""
        return list(((self._e.dados.get("blueprint") or {}).get("aberturas") or {}).get(str(peca)) or [])

    def _pivo(self, peca: str) -> None:
        bp = self._e.dados.get("blueprint") or {}
        nomes = set((bp.get("pivos") or {})) | {p.get("id") for p in bp.get("partes") or []}
        if peca not in nomes:
            raise ErroKit(f"'{self.nome}' não tem a peça/pivô '{peca}' (tem: {', '.join(sorted(n for n in nomes if n)) or 'nenhum'})")

    def cortar(self, em=0.0, dur=None, durante=None) -> Coisa:  # noqa: ANN001
        """Vista em corte: a casca abre e o interior aparece (precisa de 'corte' e partes 'casca' no blueprint)."""
        bp = self._e.dados.get("blueprint") or {}
        if not any(p.get("casca") for p in bp.get("partes") or []):
            raise ErroKit(f"'{self.nome}' não tem partes 'casca' para a vista em corte")
        a, b = _janela(em, 3600.0 if dur is None and durante is None else dur, durante, 3600.0)
        self._e.cortes.append((a, b))
        return self


def _ordem(c: Coisa) -> int:
    v = c._e.video
    v._ordem += 1
    return v._ordem


def _eixo(e: str) -> int:
    if e not in ("x", "y", "z"):
        raise ErroKit(f"eixo '{e}' inválido (x, y ou z)")
    return "xyz".index(e)


def _eixo_txt(e: str) -> str:
    _eixo(e)
    return e


def _modo(m: str) -> None:
    if m not in ("pop", "fade", "corte"):
        raise ErroKit(f"modo '{m}' inválido (pop, fade ou corte)")


class CanalRot(Canal):
    """Rotação: além de 'para' e 'delta', aceita 'yaw' (virar para uma direção absoluta pelo menor caminho)."""

    def preparar(self, ent: Ent) -> None:
        if self._pronto:
            return
        self.segs.sort(key=lambda s: (s.t0, s.ordem))
        v = self.base
        for s in self.segs:
            s.A = v
            if s.tipo == "yaw":
                d = (float(s.dado) - v[2] + 180.0) % 360.0 - 180.0
                s.B = (v[0], v[1], v[2] + d)
            elif s.tipo == "delta":
                s.B = M.soma(v, s.dado)
            else:
                s.B = s.dado
            v = s.B
        self._pronto = True


class Ancora:
    """Ponto preso a uma coisa (acompanha o movimento dela)."""

    def __init__(self, ent: Ent, nome: str) -> None:
        self._e = ent
        self.nome = nome

    def onde(self, t: float = 0.0) -> tuple[float, float, float]:
        """Posição do ponto no instante t."""
        return _ponto_ent(self._e, self.nome, _t(t, "t"))


def _ponto_ent(e: Ent, nome: str, t: float) -> M.Vec:
    if e.tipo == "seta" and nome == "meio":
        a, b = pontas_seta(e, t)
        return M.lerp(a, b, 0.5)
    p = e.posicao(t)
    r = e.rotacao(t)[2]
    s = e.escala(t)
    if e.tipo in ("personagem",):
        alt = float(e.dados.get("altura", 1.7)) * s[2]
        loc = {"centro": (0, 0, alt * 0.55), "topo": (0, 0, alt + 0.15), "base": (0, 0, 0), "cabeca": (0, 0, alt * 0.9),
               "frente": (0, -0.4, alt * 0.55), "tras": (0, 0.4, alt * 0.55), "mao": (-0.3, -0.25, alt * 0.55),
               "esquerda": (0.4, 0, alt * 0.55), "direita": (-0.4, 0, alt * 0.55)}.get(nome)
        if loc is None:
            raise ErroKit(f"ponto '{nome}' não existe em personagem (centro, topo, base, cabeca, frente, tras, mao, "
                          "esquerda, direita)")
        return M.soma(p, M.rot_z(loc, r))
    anc = ((e.dados.get("blueprint") or {}).get("ancoras") or {})
    if nome in anc:
        a = M.v3(anc[nome])
        return M.soma(p, M.rot_z((a[0] * s[0], a[1] * s[1], a[2] * s[2]), r))
    c, h = e.caixa(t)
    loc = {"centro": c, "topo": (c[0], c[1], c[2] + h[2]), "base": (c[0], c[1], c[2] - h[2]),
           "frente": M.soma(c, M.rot_z((0, -h[1], 0), r)), "tras": M.soma(c, M.rot_z((0, h[1], 0), r)),
           "esquerda": M.soma(c, M.rot_z((h[0], 0, 0), r)), "direita": M.soma(c, M.rot_z((-h[0], 0, 0), r))}.get(nome)
    if loc is None:
        raise ErroKit(f"ponto '{nome}' não existe em '{e.nome}' (centro, topo, base, frente, tras, esquerda, direita"
                      + (", " + ", ".join(anc) if anc else "") + ")")
    return loc


class Grupo:
    """E7.10.3: alvo de câmera que é uma LISTA de coisas/pontos (v.plano(alvo=[lia, ventilador])): a câmera mira no
    centro do grupo e se afasta até caber todo mundo."""

    def __init__(self, itens: list[Any]) -> None:
        self.itens = list(itens)

    def pontos(self, t: float) -> list[tuple[M.Vec, float]]:
        """(ponto, raio) de cada item: personagem pelo meio do corpo, objeto pelo centro da caixa, ponto pelo ponto."""
        out = []
        for x in self.itens:
            if isinstance(x, Ancora):
                out.append((_ponto_ent(x._e, x.nome, t), max(0.1, x._e.raio() * 0.3)))
            elif x._e.tipo == "personagem":
                alt = float(x._e.dados.get("altura", 1.7))
                p = x._e.posicao(t)
                out.append(((p[0], p[1], p[2] + alt * 0.55), alt * 0.5))
            else:
                c, h = x._e.caixa(t)
                out.append((c, max(0.08, max(h))))
        return out

    def centro(self, t: float) -> M.Vec:
        ps = [p for p, _r in self.pontos(t)]
        return (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps), sum(p[2] for p in ps) / len(ps))

    def raio(self, t: float) -> float:
        c = self.centro(t)
        return max(0.3, max(M.norma(M.sub(p, c)) + r for p, r in self.pontos(t)))

    def ents(self) -> list[Ent]:
        return [x._e for x in self.itens]


def _pos(x: Any, t: float) -> M.Vec:
    """Posição de algo no instante t: (x, y[, z]), Coisa, Ancora ou nome de âncora do cenário."""
    if isinstance(x, Grupo):
        return x.centro(t)
    if isinstance(x, Coisa):
        return x._e.posicao(t)
    if isinstance(x, Ancora):
        return _ponto_ent(x._e, x.nome, t)
    if isinstance(x, str):
        raise ErroKit(f"'{x}': para usar uma âncora do cenário escreva v.ancora('{x}')")
    try:
        return M.v3(x)
    except (TypeError, ValueError):
        raise ErroKit(f"posição inválida: {x!r} (use (x, y) ou (x, y, z), uma coisa ou um ponto)") from None


# ====================================================================== personagens
ANIMACOES: dict[str, dict[str, Any]] = {
    # nome do kit: ação do pacote (Quaternius UAL, CC0), se repete, velocidade de deslocamento típica (m/s), descrição
    "parado": {"acao": "Idle_Loop", "loop": True, "descricao": "parado, respirando"},
    "andar": {"acao": "Walk_Loop", "loop": True, "vel": 1.25, "descricao": "andando"},
    "andar_formal": {"acao": "Walk_Formal_Loop", "loop": True, "vel": 1.2, "descricao": "andando com postura"},
    "correr": {"acao": "Sprint_Loop", "loop": True, "vel": 4.2, "descricao": "correndo rápido"},
    "trotar": {"acao": "Jog_Fwd_Loop", "loop": True, "vel": 2.6, "descricao": "corrida leve"},
    "pular": {"acao": "Jump_Start>Jump_Land", "loop": False, "descricao": "pula e cai em pé"},
    "cair": {"acao": "Death01", "loop": False, "descricao": "cai no chão (desmaia) e fica deitado"},
    "levantar": {"acao": "LayToIdle", "loop": False, "descricao": "levanta do chão"},
    "susto": {"acao": "Hit_Head", "loop": False, "descricao": "leva um susto (recua a cabeça)"},
    "levar_choque": {"acao": "Hit_Chest", "loop": False, "tremor": 0.035, "gesto": "choque", "descricao": "leva choque: tranco + tremedeira"},
    "empurrao": {"acao": "Hit_Knockback", "loop": False, "descricao": "é jogado para trás"},
    "sentar": {"acao": "Sitting_Enter>Sitting_Idle_Loop", "loop": True, "descricao": "senta e fica sentado"},
    "sentado_falando": {"acao": "Sitting_Talking_Loop", "loop": True, "descricao": "sentado, falando"},
    "levantar_da_cadeira": {"acao": "Sitting_Exit", "loop": False, "descricao": "levanta da cadeira"},
    "pegar": {"acao": "PickUp_Table", "loop": False, "descricao": "pega algo da mesa/bancada"},
    "empurrar": {"acao": "Push_Loop", "loop": True, "vel": 0.6, "descricao": "empurra algo pesado"},
    "agachar": {"acao": "Crouch_Idle_Loop", "loop": True, "descricao": "agachado"},
    "andar_agachado": {"acao": "Crouch_Fwd_Loop", "loop": True, "vel": 0.7, "descricao": "anda agachado (escondido)"},
    "consertar": {"acao": "Fixing_Kneeling", "loop": True, "descricao": "ajoelhado consertando/instalando algo"},
    "mexer": {"acao": "Interact", "loop": False, "descricao": "mexe em algo à frente (botão, maçaneta)"},
    "falar": {"acao": "Idle_Talking_Loop", "loop": True, "descricao": "em pé falando, gesticulando"},
    "telefone": {"acao": "Idle_TalkingPhone_Loop", "loop": True, "descricao": "falando ao telefone"},
    "sim": {"acao": "Yes", "loop": False, "descricao": "balança a cabeça: sim"},
    "nao": {"acao": "Idle_No_Loop", "loop": True, "descricao": "balança a cabeça e a mão: não"},
    "bravo": {"acao": "Idle_FoldArms_Loop", "loop": True, "descricao": "braços cruzados, bravo/impaciente"},
    "chamar": {"acao": "Idle_Rail_Call", "loop": True, "descricao": "chama alguém com a mão na boca"},
    "apoiar_grade": {"acao": "Idle_Rail_Loop", "loop": True,
                     "descricao": "mãos apoiadas numa grade/cerca/balcão à frente, rosto erguido olhando"},
    "lanterna": {"acao": "Idle_Lantern_Loop", "loop": True, "descricao": "segura uma lanterna/lampião erguido"},
    "carregar": {"acao": "Walk_Carry_Loop", "loop": True, "vel": 1.0, "descricao": "anda carregando uma caixa"},
    "arremessar": {"acao": "OverhandThrow", "loop": False, "descricao": "arremessa algo"},
    "regar": {"acao": "Farm_Watering", "loop": True, "descricao": "rega plantas"},
    "plantar": {"acao": "Farm_PlantSeed", "loop": False, "descricao": "planta uma semente"},
    "colher": {"acao": "Farm_Harvest", "loop": False, "descricao": "colhe algo do chão"},
    "abrir_bau": {"acao": "Chest_Open", "loop": False, "descricao": "abre uma tampa/baú à frente"},
    "comer": {"acao": "Consume", "loop": False, "descricao": "come/bebe algo"},
    "subir_escada": {"acao": "ClimbUp_1m_RM", "loop": True, "vel_z": 1.0, "descricao": "sobe (escada, muro) 1 m por ciclo"},
    # gestos em código por cima de 'parado' (o pacote não tem estes)
    "apontar": {"acao": "Idle_Loop", "loop": True, "gesto": "apontar", "descricao": "aponta com o braço direito"},
    "acenar": {"acao": "Idle_Loop", "loop": True, "gesto": "acenar", "descricao": "acena com a mão"},
    "comemorar": {"acao": "Jump_Start>Jump_Land", "loop": False, "gesto": "comemorar", "descricao": "pula com os braços para cima"},
    "pendurado": {"acao": "Idle_Loop", "loop": True, "gesto": "pendurado", "descricao": "pendurado pelos braços, pernas balançando"},
    "rir": {"acao": "Idle_Talking_Loop", "loop": True, "gesto": "rir", "descricao": "ri com a barriga balançando"},
    "explicar": {"acao": "Idle_Talking_Loop", "loop": True, "descricao": "explica gesticulando"},
}
EXPRESSOES = _B.EXPRESSOES


class Personagem(Coisa):
    """Personagem da história (ficha: roupa, pele, cabelo, acessórios). Boneco animado CC0 com rosto e expressões."""

    def animar(self, nome, em=0.0, dur=None, durante=None) -> Personagem:  # noqa: ANN001
        """Toca a animação `nome` a partir de `em` (até a próxima, ou por `dur`). As trocas se misturam suavemente.
        Veja kit.animacoes() para a lista."""
        if nome not in ANIMACOES:
            raise ErroKit(f"animação '{nome}' não existe (veja kit.animacoes())")
        if durante is not None or dur is not None:
            a, b = _janela(em, dur, durante, 1.0)
        else:
            a, b = _t(em), None
        self._e.dados.setdefault("anims", []).append((a, b, nome))
        if ANIMACOES[nome].get("tremor"):
            self._tremer_choque(ANIMACOES[nome]["tremor"], a, b)
        return self

    def _tremer_choque(self, forca: float, a: float, b: float | None) -> None:
        """E7.10.4: o corpo treme de verdade (11 vezes por segundo), não o balanço macio do tremer()."""
        from .vida import CHOQUE_HZ, CHOQUE_S

        b = b if b is not None else a + CHOQUE_S
        w = 2 * math.pi * CHOQUE_HZ

        def fn(t: float, a=a, b=b) -> M.Vec:
            env = _envelope(t, a, b, 0.05)
            return (forca * math.sin(w * (t - a) + 0.6) * env, 0.5 * forca * math.sin(w * (t - a) + 2.0) * env, 0.0)

        self._e.pos.aditivos.append((a, b, fn))

    def andar_ate(self, para, em=0.0, dur=None, correndo=False, curva="linear") -> Personagem:  # noqa: ANN001
        """Vira e anda (ou corre) até `para`; sem `dur`, calcula pela distância. Depois fica parado."""
        a = _t(em)
        ini = self._e.posicao(a)
        alvo = M.v3(_pos(para, a))
        if not (isinstance(para, (list, tuple)) and len(para) == 3):
            alvo = (alvo[0], alvo[1], ini[2])  # no chão, na altura em que já está
        dist = M.norma(M.sub(alvo, ini))
        nome = "correr" if correndo else "andar"
        d = float(dur) if dur is not None else max(0.4, dist / ANIMACOES[nome]["vel"])
        self._virar_andando(M.yaw_para(ini, alvo), a, d)
        self._e.pos.add(Seg(a, a + d, "para", alvo, curva, _ordem(self)))
        self.animar(nome, em=a)
        self.animar("parado", em=a + d)
        return self

    def correr_ate(self, para, em=0.0, dur=None) -> Personagem:  # noqa: ANN001
        """Como andar_ate, correndo."""
        return self.andar_ate(para, em=em, dur=dur, correndo=True)

    def expressao(self, nome, em=0.0) -> Personagem:  # noqa: ANN001
        """Muda a expressão do rosto a partir de `em` (veja kit.expressoes())."""
        if nome not in EXPRESSOES:
            raise ErroKit(f"expressão '{nome}' não existe ({', '.join(EXPRESSOES)})")
        self._e.dados.setdefault("expr", []).append((_t(em), nome))
        return self

    def olhar(self, alvo, em=0.0, dur=None) -> Personagem:  # noqa: ANN001
        """Vira a cabeça para `alvo` (posição, coisa, ponto ou 'camera'). Se o alvo estiver muito de lado, vira o corpo."""
        a = _t(em)
        b = a + float(dur) if dur is not None else None
        if alvo == "camera":
            self._e.dados.setdefault("olhar", []).append((a, b, "camera"))
            return self
        p = M.v3(_pos(alvo, a))
        yaw = M.yaw_para(self._e.posicao(a), p)
        atual = self._e.rotacao(a)[2]
        d = (yaw - atual + 180) % 360 - 180
        if abs(d) > 60:
            self._virar_para_yaw(yaw, a, 0.35)
        self._e.dados.setdefault("olhar", []).append((a, b, alvo if isinstance(alvo, (Coisa, Ancora)) else p))
        return self

    def falar(self, em=0.0, dur=1.5, durante=None) -> Personagem:  # noqa: ANN001
        """Mexe a boca durante a janela (use durante=kit.entre_palavras(i, j) para casar com a narração)."""
        a, b = _janela(em, dur, durante, 1.5)
        self._e.dados.setdefault("fala", []).append((a, b))
        return self

    def segurar(self, coisa, em=0.0, mao="direita") -> Personagem:  # noqa: ANN001
        """A `coisa` vai para a mão e acompanha o personagem até soltar()."""
        if not isinstance(coisa, Coisa) or coisa is self:
            raise ErroKit("segurar precisa de um objeto da cena")
        if mao not in ("direita", "esquerda"):
            raise ErroKit("mao: 'direita' ou 'esquerda'")
        a = _t(em)
        coisa._e.segurado.append((a, 1e9, self._e.id, mao))
        self._e.dados.setdefault("segura", []).append((a, coisa._e.id, mao))
        return self

    def soltar(self, em=0.0) -> Personagem:  # noqa: ANN001
        """Larga o que estiver segurando (fica onde a mão estava)."""
        a = _t(em)
        for e in self._e.video.ents:
            novos = []
            for s in e.segurado:
                if s[2] == self._e.id and s[0] <= a < s[1]:
                    novos.append((s[0], a, s[2], s[3]))
                    e.pos.add(Seg(a, a, "solto", (s[2], s[3]), "linear", _ordem(self)))
                else:
                    novos.append(s)
            e.segurado = novos
        return self


class Animal(Coisa):
    """Animal da história (pacote CC0 animado quando existe a espécie; senão o quadrúpede de primitivas)."""

    def animar(self, nome, em=0.0, dur=None, durante=None) -> Animal:  # noqa: ANN001
        """parado, andar, correr, pular, cair, comer, sentar, feliz."""
        if nome not in ANIMACOES_ANIMAL:
            raise ErroKit(f"animação de animal '{nome}' não existe ({', '.join(ANIMACOES_ANIMAL)})")
        a, b = (_janela(em, dur, durante, 1.0) if (dur is not None or durante is not None) else (_t(em), None))
        self._e.dados.setdefault("anims", []).append((a, b, nome))
        return self

    def andar_ate(self, para, em=0.0, dur=None, correndo=False) -> Animal:  # noqa: ANN001
        """Vira e anda (ou corre) até `para`."""
        a = _t(em)
        ini = self._e.posicao(a)
        alvo = M.v3(_pos(para, a))
        d = float(dur) if dur is not None else max(0.4, M.norma(M.sub(alvo, ini)) / (3.5 if correndo else 1.1))
        self._virar_andando(M.yaw_para(ini, alvo), a, d)
        self._e.pos.add(Seg(a, a + d, "para", (alvo[0], alvo[1], ini[2]), "linear", _ordem(self)))
        self.animar("correr" if correndo else "andar", em=a)
        self.animar("parado", em=a + d)
        return self


ANIMACOES_ANIMAL = ("parado", "andar", "correr", "pular", "cair", "comer", "sentar", "feliz")
ESPECIES_PACOTE = {"vaca": "cow", "boi": "cow", "cavalo": "horse", "egua": "horse", "lhama": "llama", "porco": "pig",
                   "cachorro": "pug", "pug": "pug", "cao": "pug", "ovelha": "sheep", "carneiro": "sheep",
                   "zebra": "zebra"}
"""Espécies com modelo animado CC0 (Quaternius Farm Animals); as outras usam o quadrúpede de primitivas (E7.7a.1)."""


# ====================================================================== câmera
PLANOS = ("close_rosto", "medio", "geral", "detalhe", "macro", "plongee", "contra_plongee", "pov", "corte_lateral")
MOVIMENTOS = ("auto", "fixa", "seguir", "aproximar", "afastar", "orbita", "travelling")
ANGULOS = {"frente": 0.0, "tres_quartos": 35.0, "tres_quartos_esq": -35.0, "lado": 80.0, "lado_esq": -80.0,
           "costas": 180.0}


class Plano:
    __slots__ = ("t0", "tipo", "alvo", "angulo", "movimento", "lente", "distancia", "elevacao", "de", "nome", "mostra",
                 "ve", "linha", "auto", "az_abs", "pedido", "kit_cam", "socorro", "dispensa", "translucida", "mov", "punch",
                 "partido")

    def __init__(self, t0: float, tipo: str, alvo: Any, angulo: float, movimento: str, lente: float | None,
                 distancia: float | None, elevacao: float | None, de: Any, mostra: str = "",
                 ve: list[Any] | None = None) -> None:
        self.t0, self.tipo, self.alvo, self.angulo, self.movimento = t0, tipo, alvo, angulo, movimento
        self.lente, self.distancia, self.elevacao, self.de = lente, distancia, elevacao, de
        self.nome = ""
        self.mostra = mostra
        """O que a imagem mostra (frase curta do Pincel: vai para a Lupa e para a Mesa do CEO)."""
        self.ve = list(ve or [])
        """Participantes que TÊM de estar no quadro e sem nada na frente (o ensaio confere)."""
        self.linha = linha_do_programa()
        self.auto = False
        """E7.10.3: câmera AUTOMÁTICA (o Pincel deu o ve= e não deu ângulo nem distância): a busca do kit escolhe."""
        self.az_abs = False
        """O ângulo é um azimute absoluto (câmera escolhida pela busca), não em volta da frente do alvo."""
        self.pedido: dict[str, Any] | None = None
        """O que o Pincel pediu, antes da câmera da busca (para ficar o mais perto possível disso)."""
        self.kit_cam: dict[str, Any] | None = None
        """A câmera que a busca escolheu para este plano (o dado que vai na cena), ou None."""
        self.socorro = ""
        """E7.10.4: '' ou o modo do plano de socorro aplicado (efeito, a, b, c, d — kit/cameras.py)."""
        self.dispensa: frozenset[str] = frozenset()
        """Ids de quem SAIU deste plano no socorro (a frase cita, mas o plano agora é de um participante só)."""
        self.translucida: tuple[str, frozenset[str]] | None = None
        """(id do objeto, peças) translúcidas só neste plano: a peça de dentro aparece através delas."""
        self.mov: tuple[str, int] | None = None
        """movimento='auto': (movimento, sentido) que o kit escolheu (kit/vida.py)."""
        self.partido = False
        """E7.10.6: a segunda metade de um plano comprido, que o kit pôs (kit/divide.py): não conta como plano do Pincel."""
        self.punch = True
        """Entrada forte: nos primeiros 0,25 s a câmera chega um pouquinho mais perto e assenta."""


# ====================================================================== o vídeo
class Video:
    """O vídeo inteiro: cenário, coisas, personagens, efeitos e câmera numa linha do tempo."""

    def __init__(self, narracao: Any = None, *, fps: int = 15, duracao: float | None = None,
                 fichas: dict[str, Any] | None = None, blueprints: dict[str, Any] | None = None) -> None:
        self.narracao = Narracao.de(narracao)
        self.fps = int(fps)
        self._duracao = float(duracao) if duracao else None
        self.fichas = dict(fichas or {})
        self.blueprints = dict(blueprints or {})
        self.ents: list[Ent] = []
        self.planos: list[Plano] = []
        self.telas: list[dict[str, Any]] = []
        """Efeitos de TELA (HUD, número, X/✓, passagem de tempo): coordenadas de tela, sempre legíveis."""
        self.mundo: dict[str, Any] = {}
        self.chao: dict[str, Any] = {}
        self.luzes: list[dict[str, Any]] = []
        self.ancoras: dict[str, dict[str, Any]] = {}
        self.cameras: list[dict[str, Any]] = []
        """E7.10.3: câmeras da BUSCA do kit (estudio3d/kit/enquadrar.py), por plano — vêm da cena ("cameras"), não do
        programa. O render, a prévia e a folha aplicam exatamente as mesmas (aplicar_cameras)."""
        self._telas0: list[dict[str, Any]] = self.telas
        self.cenario_id: str | None = None
        self.avisos: list[str] = []
        self._ordem = 0
        self._handles: dict[str, Coisa] = {}
        self._congelado = False
        """E7.10.3: o programa terminou (kit.rodar): nada mais muda nas coisas e as caixas podem ficar em cache."""

    # -------------------------------------------------- tempo
    @property
    def duracao(self) -> float:
        """Duração do vídeo (s): a da narração, ou a pedida."""
        return self._duracao or self.narracao.duracao or 10.0

    def na_palavra(self, palavra, n=1, fim=False) -> Tempo:  # noqa: ANN001
        """Instante em que a palavra (texto ou índice) é dita na narração (a n-ésima ocorrência); fim=True: quando ela
        termina."""
        p = self.narracao.achar(palavra, int(n))
        t = Tempo(p.fim if fim else p.ini)
        t.origem = f"palavra '{p.texto}' ({p.indice})"
        return t

    def entre_palavras(self, i, j) -> tuple[Tempo, Tempo]:  # noqa: ANN001
        """(início, fim) do trecho da narração da palavra i até a palavra j (índices ou textos)."""
        a = self.narracao.achar(i)
        b = self.narracao.achar(j)
        if b.indice < a.indice:
            a, b = b, a
        return Tempo(a.ini), Tempo(b.fim)

    def palavras(self) -> list[tuple[int, str, float, float]]:
        """[(índice, texto, início, fim)] de toda a narração."""
        return [(p.indice, p.texto, p.ini, p.fim) for p in self.narracao.palavras]

    # -------------------------------------------------- cenário
    def cenario(self, base) -> Video:  # noqa: ANN001
        """Começa de um cenário-base de dia (veja kit.cenarios()): chão, céu, luz, peças e âncoras prontas. Depois dá
        para acrescentar, mover e remover peças."""
        cens = cenarios_base()
        if base not in cens:
            raise ErroKit(f"cenário-base '{base}' não existe ({', '.join(cens)})")
        c = cens[base]
        self.cenario_id = base
        self.mundo = dict(c.get("mundo") or {})
        self.chao = dict(c.get("chao") or {})
        if str(self.chao.get("cor", "")).upper() == "#4DBE3A":  # grama da fase 1 (docs/fase1/referencia/cenario.py)
            self.chao = {**self.chao, "cor": GRAMA, "cor2": GRAMA}
        if c.get("ambiente") == "interior":  # luz de interior; a lâmpada do cenário-base continua
            self.mundo["interior"] = {"area": False}
        self.luzes = list(c.get("luzes") or [])
        self.ancoras = {k: dict(v) for k, v in (c.get("ancoras") or {}).items()}
        for p in c.get("paredes") or []:
            self._caixa(p["pos"], p["tam"], p["cor"], cenario=True)
        for p in c.get("pecas") or []:
            self.peca(p["modelo"], p["pos"], p.get("rot", 0.0), p.get("escala", 1.0), cor=p.get("cor"), _cenario=True)
        return self

    def cenario_novo(self, chao="grama", cor_chao=None, tamanho=60.0, comodo=None, cor_parede="#F2E6C9",  # noqa: ANN001
                     ceu="dia") -> Video:
        """Monta um cenário do zero: chão ('grama', 'terra', 'asfalto', 'piso', 'madeira' ou #cor), céu de dia e,
        se `comodo=(largura, profundidade, altura)`, um cômodo aberto para a câmera (o mesmo de v.comodo, de y = 0 até
        y = profundidade). Use v.peca(...) para móveis (Kenney), v.janela(...), v.porta(...)."""
        cores = {"grama": (GRAMA, GRAMA), "terra": ("#B9874F", "#C99A62"), "asfalto": ("#2A2C30", "#33363B"),
                 "piso": ("#D9C7A7", "#D9C7A7"), "madeira": ("#C98C5A", "#C98C5A"), "areia": ("#E8D39A", "#F0DCA8")}
        if cor_chao is not None:
            c1 = c2 = cor_hex(cor_chao)
        elif chao in cores:
            c1, c2 = cores[chao]
        else:
            c1 = c2 = cor_hex(chao)
        base = cenarios_base().get("sitio") or {}
        self.mundo = dict(base.get("mundo") or {"dia": True})
        if ceu not in ("dia", "tarde", "nublado"):
            raise ErroKit("ceu: 'dia', 'tarde' ou 'nublado'")
        self.mundo["ceu_tipo"] = ceu
        self.chao = {"cor": c1, "cor2": c2, "tamanho": float(tamanho)}
        self.cenario_id = "novo"
        self.ancoras = {"centro": {"pos": [0, 0], "rot": 0}, "palco": {"pos": [0, 0], "rot": 0}}
        if comodo is not None:
            larg, prof, alt = (float(x) for x in comodo)
            # E7.9: o cômodo é o construtor v.comodo (piso xadrez, rodapé, janela, luz de interior). Como antes, o
            # cômodo começa em y = 0 e vai até y = prof (fundo); a câmera fica do lado -Y.
            self.comodo(larg, prof, alt, parede=cor_parede, centro=(0, prof / 2))
            self.ancoras["fundo"] = {"pos": [0, prof - 0.6], "rot": 180}
        return self

    def ancora(self, nome) -> tuple[float, float, float]:  # noqa: ANN001
        """Posição (x, y, z) de uma âncora do cenário (centro, palco, fundo)."""
        if nome not in self.ancoras:
            raise ErroKit(f"âncora '{nome}' não existe neste cenário ({', '.join(self.ancoras) or 'nenhuma'})")
        p = list(self.ancoras[nome]["pos"]) + [0.0]
        return (float(p[0]), float(p[1]), float(p[2]))

    def direcao_ancora(self, nome) -> float:  # noqa: ANN001
        """Para onde a âncora olha (graus; 0 = -Y)."""
        self.ancora(nome)
        return float(self.ancoras[nome].get("rot", 0.0))

    def peca(self, modelo, pos=(0, 0), rot=0.0, escala=1.0, cor=None, _cenario=False) -> Coisa:  # noqa: ANN001
        """Acrescenta uma peça pronta (móvel, árvore, casa, carro… Kenney CC0; veja kit.pecas()). Devolve a coisa
        (dá para mover/girar como qualquer outra)."""
        dims = dimensoes()
        if dims and modelo not in dims:
            raise ErroKit(f"peça '{modelo}' não existe (veja kit.pecas())")
        d = dims.get(modelo) or {"tam": [1, 1, 1], "centro": [0, 0, 0.5]}
        e = Ent(self, "peca", modelo, M.v3(pos), float(rot), float(escala), tuple(x / 2 for x in d["tam"]),
                tuple(d["centro"]), {"modelo": modelo, **({"cor": cor} if cor is not None else {})}, cenario=_cenario)
        return self._h(e, Coisa)

    def caixa(self, pos, tam, cor="#CCCCCC") -> Coisa:  # noqa: ANN001
        """Caixa simples (parede, muro, bancada, degrau): `pos` é o CENTRO, `tam` (x, y, z) em metros."""
        if "larg" in (self.mundo.get("interior") or {}) and min(tam[0], tam[1]) < 0.35 < max(tam[0], tam[1]) and tam[2] > 0.4:
            cor = cor_interior(cor_hex(cor))  # placa de parede dentro do cômodo: a mesma cor segura das paredes do kit
        return self._h(self._caixa(pos, tam, cor_hex(cor)), Coisa)

    def _caixa(self, pos, tam, cor, cenario=False) -> Ent:  # noqa: ANN001
        t = M.v3(tam)
        p = M.v3(pos)
        cor_txt = cor if isinstance(cor, str) else cor_hex(cor)
        return Ent(self, "caixa", "parede" if cenario else "caixa", (p[0], p[1], p[2] - t[2] / 2), 0.0, 1.0, (t[0] / 2, t[1] / 2, t[2] / 2),
                   (0.0, 0.0, t[2] / 2), {"tam": list(t), "cor": cor_txt}, cenario=cenario)

    def janela(self, pos, rot=0.0) -> Coisa:  # noqa: ANN001
        """Parede com janela (Kenney)."""
        return self.peca("wallwindow", pos, rot)

    def porta(self, pos, rot=0.0, aberta=False) -> Coisa:  # noqa: ANN001
        """Parede com porta (Kenney)."""
        return self.peca("doorwayopen" if aberta else "doorway", pos, rot)

    def pecas_do_cenario(self, modelo=None) -> list[Coisa]:  # noqa: ANN001
        """As peças prontas já na cena, opcionalmente só as de um modelo."""
        return [self._h(e, Coisa) for e in self.ents if e.tipo in ("peca", "caixa") and (modelo is None or e.nome == modelo)]

    def remover_peca(self, modelo, perto=None, raio=1.5) -> int:  # noqa: ANN001
        """Remove peças do cenário pelo modelo (todas, ou só as a até `raio` m de `perto`). Devolve quantas saíram."""
        alvo = M.v3(perto) if perto is not None else None
        fora = [e for e in self.ents if e.tipo in ("peca", "caixa") and e.nome == modelo and
                (alvo is None or M.norma(M.sub((e.pos.base[0], e.pos.base[1], 0), (alvo[0], alvo[1], 0))) <= raio)]
        for e in fora:
            self.ents.remove(e)
        return len(fora)

    def limpar_area(self, centro, raio=2.0) -> int:  # noqa: ANN001
        """Remove as peças prontas a até `raio` m de `centro` (abre espaço para a ação). Devolve quantas."""
        c = M.v3(centro)
        fora = [e for e in self.ents if e.tipo == "peca" and e.cenario and
                M.norma(M.sub((e.pos.base[0], e.pos.base[1], 0), (c[0], c[1], 0))) <= raio]
        for e in fora:
            self.ents.remove(e)
        return len(fora)

    # -------------------------------------------------- construtores de cenário (E7.9, estilo da fase 1)
    def rua(self, y=0.0, largura=6.0, comprimento=80.0, cor="#5B5F66", faixa="#F4F4F4", calcada="#C9C2B4") -> Coisa:  # noqa: ANN001
        """Rua ao longo de X na linha `y`: asfalto, faixa branca tracejada, meio-fio e calçadas dos dois lados
        (`faixa=None` / `calcada=None` tiram). Pontos: 'meio', 'calcada_frente' (-Y), 'calcada_tras' (+Y)."""
        bp = _K.rua(_num(largura, "largura", 2, 40), _num(comprimento, "comprimento", 4, 300), cor_hex(cor),
                    cor_hex(faixa) if faixa else None, cor_hex(calcada) if calcada else None)
        return self.objeto(bp, (0.0, float(y), 0.0), nome="rua", _cenario=True)

    def casa(self, pos, largura=4.0, profundidade=4.0, altura=3.2, andares=1, cor="#F2C14E", telhado="#D9483B",  # noqa: ANN001
             rot=0.0, janela="#6FB7E8") -> Coisa:
        """Casa de desenho (corpo, telhado de duas águas, janelas com moldura, porta) com a frente para -Y (gire com
        `rot`, em graus: 180 = de frente para +Y). `altura` é a de cada andar. Pontos: 'porta', 'telhado'."""
        bp = _K.casa(_num(largura, "largura", 1.5, 20), _num(profundidade, "profundidade", 1.5, 20),
                     _num(altura, "altura", 2, 6), int(_num(andares, "andares", 1, 4)), cor_hex(cor), cor_hex(telhado),
                     cor_hex(janela))
        return self.objeto(bp, _pos(pos, 0.0), rot=float(rot), nome="casa", _cenario=True)

    def muro(self, de_x, ate_x, y=0.0, altura=2.2, cor="#D8CBB0", topo="#EDE6D6") -> Coisa:  # noqa: ANN001
        """Muro de `de_x` até `ate_x` na linha `y`, com capa e pilares. Pontos: 'topo' (em cima, no meio), 'frente'
        (face -Y) e 'tras' (face +Y) — ex.: muro.ponto('topo') para pôr uma cerca ou um ladrão."""
        a, b = float(de_x), float(ate_x)
        if abs(b - a) < 0.5:
            raise ErroKit("muro: de_x e ate_x precisam estar a pelo menos 0,5 m")
        bp = _K.muro(abs(b - a), _num(altura, "altura", 0.3, 6), 0.22, cor_hex(cor), cor_hex(topo))
        return self.objeto(bp, ((a + b) / 2, float(y), 0.0), nome="muro")

    def comodo(self, largura=5.0, profundidade=4.5, altura=2.8, parede="#F3E3C3", piso1="#E9E4DA",  # noqa: ANN001
               piso2="#C9C2B4", janela_x=None, teto=True, paredes="fundo,esquerda,direita", centro=(0, 0),
               janela="fechada", janela_larg=1.3, janela_alt=1.2, porta=None, porta_aberta=False, porta_y=None) -> Coisa:
        """Cômodo aberto para a câmera (-Y), centrado em `centro`: piso xadrez (piso1/piso2), paredes pedidas
        ('fundo' em +Y, 'esquerda' em -X, 'direita' em +X) com rodapé e teto. Liga a LUZ DE INTERIOR.
        JANELA DE VERDADE na parede do fundo (vão com moldura e folhas de vidro; a rua, as casas e as árvores postas lá
        fora APARECEM por ela): `janela`='aberta' ou 'fechada', `janela_x` = posição x (None = perto da direita; False =
        sem janela), `janela_larg`, `janela_alt`. PORTA opcional: `porta`='esquerda' ou 'direita' (a parede), `porta_y`,
        `porta_aberta`. Abrir e fechar no meio do vídeo: quarto.abrir('janela', em=t), quarto.fechar('porta', em=t).
        Nunca apague uma parede para mostrar a rua: abra a janela ou use v.plano('corte_lateral', ...).
        Pontos: 'centro', 'fundo', 'teto', 'janela' (o vão), 'janela_dentro', 'janela_fora', 'porta' (o vão),
        'porta_dentro', 'porta_fora'."""
        lados = tuple(x.strip() for x in str(paredes).split(",") if x.strip())
        if any(x not in _K.LADOS_COMODO for x in lados):
            raise ErroKit("comodo: paredes = 'fundo', 'esquerda' e/ou 'direita', separadas por vírgula")
        if janela is False or janela is None:
            janela_x = False
        elif janela is True:
            janela = "fechada"
        elif janela not in ("aberta", "fechada"):
            raise ErroKit("comodo: janela = 'aberta' ou 'fechada' (sem janela: janela_x=False)")
        if porta is not None and porta not in ("esquerda", "direita"):
            raise ErroKit("comodo: porta = 'esquerda' ou 'direita' (a parede dela)")
        if porta is not None and porta not in lados:
            raise ErroKit(f"comodo: porta na parede '{porta}', que não está em paredes='{paredes}'")
        lg, pf, alt = _num(largura, "largura", 2, 20), _num(profundidade, "profundidade", 2, 20), _num(altura, "altura", 2, 6)
        if porta is not None and alt < 2.3:
            raise ErroKit("comodo: com porta, a altura precisa ser de pelo menos 2,3 m")
        c = _pos(centro, 0.0)
        claro = [cor_interior(cor_hex(x)) for x in (parede, piso1, piso2)]
        bp = _K.comodo(lg, pf, alt, *claro, None if janela_x is None or janela_x is False else float(janela_x),
                       bool(teto), lados, janela_x is not False, _num(janela_larg, "janela_larg", 0.5, 6),
                       _num(janela_alt, "janela_alt", 0.4, 3), porta, None if porta_y is None else float(porta_y))
        self.mundo["interior"] = {"larg": lg, "prof": pf, "alt": alt, "centro": [c[0], c[1]], "paredes": list(lados),
                                  "teto": bool(teto), "cor": claro[0], "piso1": claro[1], "piso2": claro[2]}
        self.ancoras.setdefault("fundo", {"pos": [c[0], c[1] + pf / 2 - 0.6], "rot": 180})
        h = self.objeto(bp, (c[0], c[1], 0.0), nome="cômodo", _cenario=True)
        for peca, aberta in (("janela", janela == "aberta"), ("porta", bool(porta_aberta))):
            if aberta and peca in (bp.get("aberturas") or {}):
                h.abrir(peca, em=ANTES, dur=0.0)
        return h

    def bancada(self, de_x, ate_x, y, cor="#5FA8D3", tampo="#F2F2F2", pia=True) -> Coisa:  # noqa: ANN001
        """Bancada de cozinha de `de_x` até `ate_x` com a frente para -Y, encostada na linha `y`: armários, tampo,
        pia com torneira (`pia=False` tira) e armário aéreo. Pontos: 'tampo', 'pia', 'torneira'."""
        a, b = float(de_x), float(ate_x)
        if abs(b - a) < 0.6:
            raise ErroKit("bancada: de_x e ate_x precisam estar a pelo menos 0,6 m")
        bp = _K.bancada(abs(b - a), 0.6, 0.9, cor_hex(cor), cor_hex(tampo), pia=bool(pia))
        return self.objeto(bp, ((a + b) / 2, float(y), 0.0), nome="bancada")

    def cabo(self, pontos, cor="#1F1F1F", raio=0.014, brilho=0.0, nome="cabo") -> Coisa:  # noqa: ANN001
        """Cabo/fio/tubo passando pelos `pontos` (posições ou pontos de coisas, lidos no início), com curvas suaves.
        `brilho` 0–1: o cabo acende na própria cor, com halo (cano quente/frio, fio energizado). `nome`: como a
        narração chama o cabo (ex.: 'fio terra' — o ensaio confere que ele aparece quando a frase o cita). Pontos:
        'inicio' e 'fim'."""
        if not isinstance(pontos, (list, tuple)) or len(pontos) < 2:
            raise ErroKit("cabo precisa de pelo menos 2 pontos")
        pts = [M.v3(_pos(p, 0.0)) for p in pontos]
        br = _num(brilho, "brilho", 0.0, 1.0)
        return self.objeto(_K.cabo(pts, cor_hex(cor), _num(raio, "raio", 0.003, 0.3), brilho=br), (0, 0, 0),
                           nome=_texto_curto(nome or "cabo", 24))

    def ondas_calor(self, base, n=3, altura=0.5, cor="#FF7A2F", em=0.0, dur=3.0, durante=None) -> Coisa:  # noqa: ANN001
        """Linhas onduladas laranja subindo de `base` (posição ou ponto): calor saindo. Sobem e somem em ciclo
        enquanto aparecem."""
        a, b = _janela(em, dur, durante, 3.0)
        p = M.v3(_pos(base, a))
        h = self.objeto(_K.ondas_calor(int(_num(n, "n", 1, 8)), _num(altura, "altura", 0.1, 3), cor_hex(cor)), p,
                        nome="ondas de calor")
        e = h._e
        e.destaque = True
        e.vis += [(a, "aparecer", 0.25, "pop"), (b, "sumir", 0.2, "pop")]
        t, sobe = a, 0.12
        while t < b - 0.05 and len(e.pos.segs) < 200:
            fim = min(b, t + 0.8)
            e.pos.add(Seg(t, t, "para", p, "linear", 0))
            e.pos.add(Seg(t, fim, "para", (p[0], p[1], p[2] + sobe * (fim - t) / 0.8), "linear", 0))
            t = fim
        return h

    def faiscas(self, centro, raio=0.35, cor="#FFE14D", em=0.0, dur=0.6, durante=None) -> Coisa:  # noqa: ANN001
        """Raios em zigue-zague saindo de `centro` (posição ou ponto): choque, curto-circuito. Piscam enquanto
        aparecem."""
        a, b = _janela(em, dur, durante, 0.6)
        h = self.objeto(_K.faiscas(7, _num(raio, "raio", 0.05, 2), cor_hex(cor)), M.v3(_pos(centro, a)), nome="faíscas")
        e = h._e
        e.destaque = True
        e.vis += [(a, "aparecer", 0.0, "corte"), (b, "sumir", 0.0, "corte")]
        t = a
        while t < b and len(e.brilhos) < 200:
            e.brilhos.append((t, min(b, t + 0.06), None, 4.0))
            t += 0.12
        return h

    # -------------------------------------------------- objetos
    def objeto(self, blueprint, pos=(0, 0), rot=0.0, escala=1.0, nome=None, _cenario=False) -> Coisa:  # noqa: ANN001
        """Cria um objeto pelo BLUEPRINT (dicionário com partes de primitivas, ou o id de um blueprint enviado com o
        trabalho). Material e cor que faltarem recebem um padrão seguro (com aviso)."""
        if isinstance(blueprint, str):
            if blueprint not in self.blueprints:
                raise ErroKit(f"blueprint '{blueprint}' não veio com o trabalho ({', '.join(self.blueprints) or 'nenhum'})")
            bp = self.blueprints[blueprint]
        elif isinstance(blueprint, dict):
            bp = blueprint
        else:
            raise ErroKit("objeto: 'blueprint' precisa ser um dicionário ou o id de um blueprint do trabalho")
        bp = normalizar_blueprint(bp, self.avisos)
        tam, centro = extensao_blueprint(bp)
        r = M.v3(rot) if isinstance(rot, (list, tuple)) else float(rot)
        e = Ent(self, "objeto", str(nome or bp["id"]), M.v3(pos), r, float(escala), tam, centro, {"blueprint": bp},
                cenario=bool(_cenario))
        return self._h(e, Coisa)

    def personagem(self, ficha, pos=(0, 0), rot=0.0) -> Personagem:  # noqa: ANN001
        """Cria um personagem DA HISTÓRIA pela ficha (id de uma ficha do trabalho ou dicionário com nome, roupa/cores,
        pele, cabelo, acessórios). Começa parado."""
        f = self._ficha(ficha)
        if f.get("tipo") == "animal":
            raise ErroKit(f"'{f.get('nome')}' é um animal: use v.animal(...)")
        vis = visual_boneco(f)
        e = Ent(self, "personagem", vis["nome"], M.v3(pos), float(rot), 1.0, (0.28 * vis["largura"], 0.2, vis["altura"] / 2),
                (0.0, 0.0, vis["altura"] / 2), vis)
        return self._h(e, Personagem)  # type: ignore[return-value]

    def animal(self, ficha, pos=(0, 0), rot=0.0) -> Animal:  # noqa: ANN001
        """Cria um animal da história (ficha com especie e pelagem)."""
        f = self._ficha(ficha)
        esp = str(f.get("especie") or "cachorro").lower()
        esc = float(f.get("escala") or 1.0)
        modelo = ESPECIES_PACOTE.get(esp)
        alt = {"cow": 1.5, "horse": 1.7, "zebra": 1.5, "llama": 1.8, "pig": 0.8, "pug": 0.5, "sheep": 0.9}.get(modelo or "", 0.7)
        vis = {"nome": str(f.get("nome") or esp), "especie": esp, "modelo": modelo, "escala": esc,
               "cores": f.get("cores") or {}, "pelagem": f.get("pelagem")}
        e = Ent(self, "animal", vis["nome"], M.v3(pos), float(rot), esc, (alt * 0.35, alt * 0.6, alt / 2),
                (0.0, 0.0, alt / 2), vis)
        return self._h(e, Animal)  # type: ignore[return-value]

    def _ficha(self, ficha: Any) -> dict[str, Any]:
        if isinstance(ficha, str):
            if ficha not in self.fichas:
                raise ErroKit(f"ficha '{ficha}' não veio com o trabalho ({', '.join(self.fichas) or 'nenhuma'})")
            return dict(self.fichas[ficha])
        if isinstance(ficha, dict):
            return dict(ficha)
        raise ErroKit("a ficha precisa ser o id de uma ficha do trabalho ou um dicionário")

    def _h(self, e: Ent, cls: type) -> Any:
        h = cls(e)
        self._handles[e.id] = h
        return h

    def _ent(self, eid: str) -> Ent:
        return next(e for e in self.ents if e.id == eid)

    def _mao(self, quem_mao: tuple[str, str], t: float) -> M.Vec:
        quem, mao = quem_mao
        e = self._ent(quem)
        p = e.posicao(t)
        r = e.rotacao(t)[2]
        alt = float(e.dados.get("altura", 1.7))
        x = -0.32 if mao == "direita" else 0.32
        return M.soma(p, M.rot_z((x, -0.28, alt * 0.5), r))

    def _mao_mexendo(self, e: Ent, t: float) -> M.Vec:
        """Onde a mão chega no toque da animação 'mexer' (medido no boneco com bpy: mão esquerda, 47 cm à frente)."""
        k = float(e.dados.get("altura", 1.7)) / 1.7
        return M.soma(e.posicao(t), M.rot_z((0.21 * k, -0.47 * k, 0.81 * k), e.rotacao(t)[2]))

    # -------------------------------------------------- efeitos 3D
    def seta(self, de=None, para=None, direcao=None, comprimento=1.5, cor="amarelo", rotulo=None, em=0.0,  # noqa: ANN001
             dur=2.0, durante=None, espessura=0.08) -> Coisa:
        """Seta 3D de `de` até `para` (posições, coisas ou pontos — acompanham o movimento) OU saindo de `de` na
        `direcao` (x, y, z) com `comprimento`. Cresce ao aparecer. `rotulo`: texto curto no meio."""
        a, b = _janela(em, dur, durante, 2.0)
        if de is None:
            raise ErroKit("seta precisa de 'de' (origem)")
        if para is None and direcao is None:
            raise ErroKit("seta precisa de 'para' (destino) ou de 'direcao'")
        dados = {"de": de, "para": para, "direcao": M.unit(M.v3(direcao)) if direcao is not None else None,
                 "comprimento": float(comprimento), "cor": cor_hex(cor), "espessura": float(espessura),
                 "rotulo": _texto_curto(rotulo) if rotulo else None}
        e = Ent(self, "seta", "seta", (0, 0, 0), 0, 1.0, (0.2, 0.2, 0.2), (0, 0, 0), dados)
        e.vis += [(a, "aparecer", 0.35, "corte"), (b, "sumir", 0.2, "corte")]
        h = self._h(e, Coisa)
        if rotulo:
            meio = _PontoSeta(e)
            self.rotulo(rotulo, preso=meio, em=a + 0.2, durante=(a + 0.2, b), cor=cor)
        return h

    def fluxo(self, caminho, cor="amarelo", cor_final=None, densidade=6.0, velocidade=1.5, tamanho=0.07,  # noqa: ANN001
              em=0.0, dur=3.0, durante=None) -> Coisa:
        """Partículas andando por um CAMINHO de pontos (posições, coisas ou pontos; acompanham o movimento): gás em
        tubo, água, eletricidade, nutrientes (AR é v.vento). `densidade` = partículas por metro; `velocidade` m/s; a cor vai de
        `cor` até `cor_final` ao longo do caminho."""
        a, b = _janela(em, dur, durante, 3.0)
        if not isinstance(caminho, (list, tuple)) or len(caminho) < 2:
            raise ErroKit("fluxo precisa de um caminho com pelo menos 2 pontos")
        dados = {"caminho": list(caminho), "cor": cor_hex(cor), "cor_final": cor_hex(cor_final or cor),
                 "densidade": M.clamp(float(densidade), 0.5, 40.0), "velocidade": float(velocidade),
                 "tamanho": M.clamp(float(tamanho), 0.01, 1.0)}
        e = Ent(self, "fluxo", "fluxo", (0, 0, 0), 0, 1.0, (0.2, 0.2, 0.2), (0, 0, 0), dados)
        e.vis += [(a, "aparecer", 0.0, "corte"), (b, "sumir", 0.0, "corte")]
        pts0 = [M.v3(_pos(p, a)) for p in caminho]
        n = int(M.clamp(round(dados["densidade"] * max(0.3, M.comprimento(pts0))), 3, 90))
        dados["n"] = n
        return self._h(e, Coisa)

    def vento(self, pontos, cor="azul", largura=0.25, em=0.0, dur=3.0, durante=None) -> Coisa:  # noqa: ANN001
        """AR que se vê: de 3 a 5 faixas curvas, translúcidas, com listras correndo por elas, passando pelos
        `pontos` (posições, coisas ou pontos; acompanham o movimento), na ordem em que o ar anda. Cor: 'laranja'
        (ar quente) ou 'azul' (ar fresco). `largura` de cada faixa em metros (o kit nunca deixa sumir no celular).
        Ar, vento, sopro e brisa = v.vento; gás em tubo, água e eletricidade = v.fluxo. O ar não atravessa parede,
        janela fechada nem porta fechada, e passa ao lado ou por trás das pessoas. Em plano cuja frase não fala de ar o
        kit apaga o vento sozinho. Ex.: v.vento([ventilador, quarto.ponto('janela'), quarto.ponto('janela_fora')],
        cor='laranja', durante=(t0, t1))."""
        from .vento import CORES_AR, VELOCIDADE

        a, b = _janela(em, dur, durante, 3.0)
        if not isinstance(pontos, (list, tuple)) or len(pontos) < 2 or isinstance(pontos[0], (int, float)):
            raise ErroKit("vento precisa de uma lista com pelo menos 2 pontos, na ordem em que o ar anda")
        for p in pontos:
            _pos(p, a)
        larg = _num(largura, "largura", 0.05, 1.0)
        dados = {"caminho": list(pontos), "cor": cor_hex(CORES_AR.get(str(cor).strip().lower(), cor)), "largura": larg,
                 "n": 3 if larg >= 0.2 else 4 if larg >= 0.12 else 5, "velocidade": VELOCIDADE}
        e = Ent(self, "vento", "vento", (0, 0, 0), 0, 1.0, (0.2, 0.2, 0.2), (0, 0, 0), dados)
        e.vis += [(a, "aparecer", 0.25, "fade"), (b, "sumir", 0.2, "fade")]
        return self._h(e, Coisa)

    def pulso(self, alvo, cor="amarelo", em=0.0, dur=1.5, durante=None, hz=2.0, parte=None) -> Coisa:  # noqa: ANN001
        """Onda de brilho no alvo (anel que se expande + o alvo pisca). `parte`: só uma parte do blueprint."""
        a, b = _janela(em, dur, durante, 1.5)
        dados = {"alvo": alvo, "cor": cor_hex(cor), "hz": float(hz)}
        e = Ent(self, "pulso", "pulso", (0, 0, 0), 0, 1.0, (0.3, 0.3, 0.3), (0, 0, 0), dados)
        e.vis += [(a, "aparecer", 0.0, "corte"), (b, "sumir", 0.0, "corte")]
        if isinstance(alvo, Coisa):
            per = 1.0 / max(0.2, float(hz))
            t = a
            while t < b and len(alvo._e.brilhos) < 400:
                alvo._e.brilhos.append((t, min(b, t + per / 2), parte, 6.0))
                t += per
        return self._h(e, Coisa)

    def rotulo(self, texto, preso, em=0.0, dur=2.0, durante=None, cor="branco", acima=0.35) -> Coisa:  # noqa: ANN001
        """Rótulo curto (até ~24 letras) preso a uma coisa/ponto/posição, sempre virado para a câmera."""
        a, b = _janela(em, dur, durante, 2.0)
        dados = {"texto": _texto_curto(texto), "preso": preso, "cor": cor_hex(cor), "acima": float(acima)}
        e = Ent(self, "rotulo", "rótulo", (0, 0, 0), 0, 1.0, (0.4, 0.05, 0.12), (0, 0, 0), dados)
        e.vis += [(a, "aparecer", 0.25, "pop"), (b, "sumir", 0.15, "pop")]
        return self._h(e, Coisa)

    def sinal(self, simbolo, sobre, em=0.0, dur=1.2, durante=None) -> Coisa:  # noqa: ANN001
        """'?' ou '!' (também 'suor', 'estrelas') colado na cabeça de um personagem/coisa (o kit escolhe o lado). O '?' não
        aparece se o título do mesmo plano já é uma pergunta."""
        if simbolo not in ("?", "!", "suor", "estrelas"):
            raise ErroKit("sinal: '?', '!', 'suor' ou 'estrelas'")
        a, b = _janela(em, dur, durante, 1.2)
        cor = {"?": "#FFD23F", "!": "#FF4D5E", "suor": "#7FD3FF", "estrelas": "#FFD23F"}[simbolo]
        e = Ent(self, "sinal", f"sinal {simbolo}", (0, 0, 0), 0, 1.0, (0.15, 0.05, 0.2), (0, 0, 0),
                {"simbolo": simbolo, "preso": sobre, "cor": cor})
        e.vis += [(a, "aparecer", 0.3, "pop"), (b, "sumir", 0.15, "pop")]
        return self._h(e, Coisa)

    def nunca_faca(self, em=0.0, dur=1.6, durante=None, sobre=None, texto="NUNCA FAÇA") -> Video:  # noqa: ANN001
        """X vermelho grande com o texto 'NUNCA FAÇA' embaixo (na tela ou sobre uma coisa). Só para frase que PROÍBE
        algo. `texto`: outro texto curto (até 16 letras) ou None (só o X: use v.errado)."""
        a, b = _janela(em, dur, durante, 1.6)
        t = None if texto is None or not str(texto).strip() else _texto_curto(str(texto).upper(), 16)
        self.telas.append({"linha": linha_do_programa(), "tipo": "x", "t0": a, "t1": b, "sobre": sobre, "texto": t})
        return self

    def errado(self, em=0.0, dur=1.4, durante=None, sobre=None) -> Video:  # noqa: ANN001
        """X vermelho PURO (sem texto): 'não é assim' — só para uma crença ERRADA que a narração cita (a pergunta em
        vermelho, o X, depois a resposta certa). Na tela ou sobre uma coisa (sem tapar o rosto de ninguém)."""
        a, b = _janela(em, dur, durante, 1.4)
        self.telas.append({"linha": linha_do_programa(), "tipo": "x", "t0": a, "t1": b, "sobre": sobre, "texto": None})
        return self

    def certo(self, em=0.0, dur=1.4, durante=None, sobre=None) -> Video:  # noqa: ANN001
        """✓ verde grande (na tela ou sobre uma coisa)."""
        a, b = _janela(em, dur, durante, 1.4)
        self.telas.append({"linha": linha_do_programa(), "tipo": "certo", "t0": a, "t1": b, "sobre": sobre})
        return self

    def numero(self, valor, de=None, unidade="", icone=None, em=0.0, dur=2.0, durante=None, onde="centro",  # noqa: ANN001
               cor="amarelo") -> Video:
        """Número grande na tela; com `de`, conta de `de` até `valor`. `icone`: raio, gota, fogo, relogio, moeda,
        coracao. `onde`: centro, topo, baixo (no topo com uma caixa_info na tela, fica logo abaixo da caixa)."""
        a, b = _janela(em, dur, durante, 2.0)
        if onde not in ("centro", "topo", "baixo"):
            raise ErroKit("numero: onde = centro, topo ou baixo")
        if icone not in (None, "raio", "gota", "fogo", "relogio", "moeda", "coracao"):
            raise ErroKit("numero: icone = raio, gota, fogo, relogio, moeda ou coracao")
        self.telas.append({"linha": linha_do_programa(), "tipo": "numero", "t0": a, "t1": b, "valor": float(valor),
                           "de": float(de) if de is not None else None, "unidade": _texto_curto(unidade, 10),
                           "icone": icone, "onde": onde, "cor": cor_hex(cor)})
        return self

    def hud(self, texto, em=0.0, dur=3.0, durante=None, cor="branco") -> Video:  # noqa: ANN001
        """Faixa de texto curto no topo da tela (até 2 linhas, separe com '\\n'), ex.: 'TOMADA: 24 h SEM SOLTAR'."""
        a, b = _janela(em, dur, durante, 3.0)
        linhas = [_texto_curto(x, 30) for x in str(texto).split("\n")][:2]
        self.telas.append({"linha": linha_do_programa(), "tipo": "hud", "t0": a, "t1": b, "linhas": linhas, "cor": cor_hex(cor)})
        return self

    def passagem_de_tempo(self, texto="MAIS TARDE", em=0.0, dur=1.2) -> Video:  # noqa: ANN001
        """Cartela rápida de passagem de tempo (relógio girando + texto)."""
        a, b = _janela(em, dur, None, 1.2)
        self.telas.append({"linha": linha_do_programa(), "tipo": "tempo", "t0": a, "t1": b, "texto": _texto_curto(texto, 24)})
        return self

    # -------------------------------------------------- gráficos de tela (E7.9, estilo da fase 1)
    def titulo(self, texto, cor="amarelo", em=0.0, dur=2.0, durante=None) -> Video:  # noqa: ANN001
        """Título GRANDE no alto da tela (até 2 linhas, separe com '\\n'): Inter Black com contorno preto grosso e
        sombra. Cores: amarelo, vermelho, verde, branco (ou #RRGGBB). Ex.: v.titulo('ENERGIZADOR', em=t)."""
        a, b = _janela(em, dur, durante, 2.0)
        linhas = [_texto_curto(x, 18) for x in str(texto).upper().split("\n") if x.strip()][:2]
        if not linhas:
            raise ErroKit("titulo: texto vazio")
        self.telas.append({"linha": linha_do_programa(), "tipo": "titulo", "t0": a, "t1": b, "texto": "\n".join(linhas),
                           "cor": _cor_g(cor), "contorno": "#FFFFFF" if _cor_g(cor) == _G.CORES["vermelho"] else _G.PRETO})
        return self

    def destacar(self, alvo, cor="amarelo", em=0.0, dur=2.0, durante=None, raio=None) -> Video:  # noqa: ANN001
        """Círculo em volta de uma coisa PEQUENA ou de uma peça dela, ACOMPANHANDO o alvo na tela: o kit calcula centro e
        tamanho (o círculo contém o alvo). Só entra quando a frase cita o alvo, na palavra dele: na dúvida, sem círculo.
        Alvo entre 6% e ~30% da largura da tela; `raio` (px de uma tela de 1080) só para um ponto sem peça."""
        a, b = _janela(em, dur, durante, 2.0)
        _pos(alvo, a)
        self.telas.append({"linha": linha_do_programa(), "tipo": "destacar", "t0": a, "t1": b, "alvo": alvo,
                           "cor": _cor_g(cor), "raio": float(raio) if raio is not None else None})
        return self

    def apontar(self, alvo, de="auto", cor="amarelo", em=0.0, dur=2.0, durante=None) -> Video:  # noqa: ANN001
        """Seta 2D grossa (contorno preto) de um canto da tela até a coisa/ponto 3D (a ponta acompanha o alvo).
        `de`: 'auto' (escolhe um canto cuja seta não passa por cima do rosto de ninguém) ou (fx, fy) em frações
        da tela (0–1, de cima à esquerda)."""
        a, b = _janela(em, dur, durante, 2.0)
        _pos(alvo, a)
        if de != "auto":
            if not (isinstance(de, (list, tuple)) and len(de) == 2 and all(0 <= float(x) <= 1 for x in de)):
                raise ErroKit("apontar: de = 'auto' ou (fx, fy) com frações da tela entre 0 e 1")
            de = (float(de[0]), float(de[1]))
        self.telas.append({"linha": linha_do_programa(), "tipo": "apontar", "t0": a, "t1": b, "alvo": alvo, "de": de,
                           "cor": _cor_g(cor)})
        return self

    def caixa_info(self, linhas, em=0.0, dur=3.0, durante=None) -> Video:  # noqa: ANN001
        """Caixa escura arredondada no alto da tela com 1–4 linhas curtas: a 1ª em amarelo, as outras em branco.
        Ex.: v.caixa_info(['TOMADA: 24 h SEM SOLTAR', 'CERCA: 0,01 s'], em=t)."""
        a, b = _janela(em, dur, durante, 3.0)
        if isinstance(linhas, str):
            linhas = linhas.split("\n")
        ls = [_texto_curto(x, 28) for x in list(linhas)[:4] if str(x).strip()]
        if not ls:
            raise ErroKit("caixa_info: precisa de pelo menos 1 linha")
        self.telas.append({"linha": linha_do_programa(), "tipo": "caixa_info", "t0": a, "t1": b, "linhas": ls})
        return self

    def termometro_tela(self, nivel_de=0.3, nivel_ate=0.8, onde="direita", em=0.0, dur=2.5, durante=None) -> Video:  # noqa: ANN001
        """Termômetro desenhado na tela (lateral): o nível sobe (ou desce) de `nivel_de` até `nivel_ate` (0–1).
        `onde`: 'direita', 'esquerda' ou (fx, fy)."""
        a, b = _janela(em, dur, durante, 2.5)
        if not (isinstance(onde, str) and onde in _G.TERMOMETRO) and not (
                isinstance(onde, (list, tuple)) and len(onde) == 2):
            raise ErroKit("termometro_tela: onde = 'direita', 'esquerda' ou (fx, fy)")
        n0, n1 = (M.clamp(float(x), 0.0, 1.0) for x in (nivel_de, nivel_ate))
        self.telas.append({"linha": linha_do_programa(), "tipo": "termometro", "t0": a, "t1": b, "de": n0, "ate": n1,
                           "onde": onde if isinstance(onde, str) else [float(onde[0]), float(onde[1])]})
        return self

    # -------------------------------------------------- câmera
    def plano(self, tipo, alvo=None, em=0.0, angulo=None, movimento="auto", lente=None, distancia=None,  # noqa: ANN001
              elevacao=None, de=None, mostra="", ve=None, punch=True) -> Video:
        """Troca de plano em `em` (corte seco; vale até o próximo). tipo: close_rosto, medio, geral, detalhe, macro,
        plongee, contra_plongee, pov, corte_lateral (o CÔMODO CORTADO visto de lado, como casa de boneca: dentro, a
        janela e a rua no mesmo quadro — use quando o ar entra ou sai; só com v.comodo, e a câmera é toda do kit: só
        ve=[...]; com o ponto 'porta' no ve= o corte passa pela porta e mostra a porta e a janela juntas). `alvo`: coisa, ponto dela ou LISTA delas (nunca um ponto vazio (x, y, z)). `angulo`: frente, tres_quartos, lado, costas
        (ou graus, em volta do alvo). `movimento`: auto (o normal: o kit escolhe um movimento leve,
        sem repetir o do plano anterior), fixa (parada), seguir (acompanha o alvo), aproximar, afastar, orbita (gira em
        volta), travelling (desliza de lado). `punch=False` tira o empurrãozinho de entrada do plano. pov: câmera nos olhos de `de` (personagem) olhando
        para o alvo. Ajustes finos opcionais: `lente` (mm), `distancia` (m), `elevacao` (graus; + = de cima).
        `mostra`: o que a imagem mostra, numa frase (vai para a Lupa e para o CEO). `ve`: lista das coisas/pontos que
        a frase cita (ex.: [ladrao.ponto('mao'), cerca]) — o ensaio confere que estão no quadro e sem nada na frente.
        CÂMERA AUTOMÁTICA (E7.10.3): com `ve=` e SEM `angulo` e `distancia`, o kit escolhe onde pôr a câmera (todos do
        ve= no quadro, grandes, sem nada na frente, de rosto para a câmera). `alvo` também aceita uma LISTA de coisas
        (o grupo: a câmera mira no meio de todos). Sem `alvo`, o alvo é o ve= (um só, ou o grupo)."""
        if tipo not in PLANOS:
            raise ErroKit(f"plano '{tipo}' não existe ({', '.join(PLANOS)})")
        if movimento not in MOVIMENTOS:
            raise ErroKit(f"movimento '{movimento}' não existe ({', '.join(MOVIMENTOS)})")
        auto = angulo is None and distancia is None and bool(ve) and tipo != "pov"
        if angulo is None:
            angulo = "frente"
        if isinstance(angulo, str):
            if angulo not in ANGULOS:
                raise ErroKit(f"ângulo '{angulo}' não existe ({', '.join(ANGULOS)} ou graus)")
            ang = ANGULOS[angulo]
        else:
            ang = float(angulo)
        if tipo == "pov" and not isinstance(de, Personagem):
            raise ErroKit("plano pov precisa de de=<personagem> (de quem são os olhos)")
        if tipo == "corte_lateral" and "larg" not in (self.mundo.get("interior") or {}):
            ln = linha_do_programa()
            self.avisos.append((f"linha {ln}: " if ln else "") + "plano corte_lateral precisa de um cômodo do kit "
                               "(v.comodo) criado antes: virou um geral")
            tipo = "geral"
        if isinstance(alvo, (list, tuple)) and alvo and any(isinstance(x, (Coisa, Ancora)) for x in alvo):
            if not all(isinstance(x, (Coisa, Ancora)) for x in alvo):
                raise ErroKit("plano: alvo em lista = só coisas e pontos (ex.: [lia, ventilador])")
            alvo = Grupo(alvo) if len(alvo) > 1 else alvo[0]
        if ve is not None and not isinstance(ve, (list, tuple)):
            ve = [ve]
        for x in ve or []:
            if not isinstance(x, (Coisa, Ancora)):
                _pos(x, 0.0)
        if alvo is None and ve:  # sem alvo: o assunto é o ve= (um só, ou o grupo das coisas citadas)
            coisas = [x for x in ve if isinstance(x, (Coisa, Ancora))]
            if coisas:
                alvo = Grupo(coisas) if len(coisas) > 1 else coisas[0]
        if alvo is not None and not isinstance(alvo, (Coisa, Ancora, Grupo)):
            _pos(alvo, 0.0)
            ln = linha_do_programa()
            self.avisos.append((f"linha {ln}: " if ln else "") + f"plano {tipo} mira num PONTO VAZIO "
                               f"{tuple(round(float(x), 2) for x in M.v3(_pos(alvo, 0.0)))}: mire numa coisa (ou numa "
                               "lista delas) ou deixe a câmera com o kit (só ve=[...], sem ângulo nem distância)")
        p = Plano(_t(em), tipo, alvo, ang, movimento, float(lente) if lente else None,
                  float(distancia) if distancia else None, float(elevacao) if elevacao is not None else None,
                  de, " ".join(str(mostra or "").split())[:160], list(ve or []))
        p.auto = auto
        p.punch = bool(punch) and tipo != "pov"
        if tipo == "pov":
            de._e.dados.setdefault("olhos", []).append(p)
        self.planos.append(p)
        self.planos.sort(key=lambda p: p.t0)
        return self

    def aplicar_cameras(self, cameras: list[dict[str, Any]] | None) -> None:
        """E7.10.3: aplica as câmeras da busca (kit/cameras.py; achadas por kit/enquadrar.py) — as mesmas no ensaio, na prévia, na folha e no render.
        Cada uma: {"plano": i, "alvo": "pedido"|"grupo"|"ve0", "azimute", "distancia", "elevacao", "lente"[, "tipo"]}.
        Câmera de um plano que não existe (o programa mudou) é ignorada."""
        from .cameras import aplicar

        aplicar(self, list(cameras or []))

    # -------------------------------------------------- consultas para quem consome a cena
    def planos_resolvidos(self) -> list[tuple[float, float, Plano]]:
        """[(início, fim, plano)] cobrindo o vídeo inteiro (sem plano no começo = geral do cenário)."""
        ps = list(self.planos)
        if not ps or ps[0].t0 > 0:
            ps.insert(0, self._plano_inicial())
        out = []
        for i, p in enumerate(ps):
            fim = ps[i + 1].t0 if i + 1 < len(ps) else self.duracao
            if fim > p.t0:
                out.append((p.t0, fim, p))
        return out

    def _plano_inicial(self) -> Plano:
        """O plano geral do cenário antes do 1º plano do programa (o mesmo objeto sempre: a busca pode ajustá-lo)."""
        p0 = getattr(self, "_p0", None)
        if p0 is None:
            p0 = self._p0 = Plano(0.0, "geral", None, 0.0, "auto", None, None, None, None)
            p0.linha = None
        return p0

    def camera(self, t: float) -> dict[str, Any]:
        from .camera import camera_em

        return camera_em(self, t)


class _PontoSeta(Ancora):
    """Meio da seta (para o rótulo da seta acompanhar)."""

    def __init__(self, seta: Ent) -> None:
        super().__init__(seta, "meio")


def pontas_seta(e: Ent, t: float) -> tuple[M.Vec, M.Vec]:
    d = e.dados
    a = M.v3(_pos(d["de"], t))
    if d.get("para") is not None:
        b = M.v3(_pos(d["para"], t))
    else:
        b = M.soma(a, M.esc(d["direcao"], d["comprimento"]))
    return a, b


def _texto_curto(t: Any, limite: int = 28) -> str:
    s = " ".join(str(t or "").split())
    if len(s) > limite:
        raise ErroKit(f"texto '{s[:40]}…' longo demais ({len(s)} letras; máximo {limite}) — rótulo é curto")
    return s


# ====================================================================== blueprint e ficha (sem pydantic)
FORMAS_BP = ("caixa", "cilindro", "esfera", "cone", "toro", "capsula", "perfil", "tubo")
MATERIAL_PADRAO = {"cor": "#B8BEC6", "brilho": 0.3}


def normalizar_blueprint(bp: dict[str, Any], avisos: list[str]) -> dict[str, Any]:
    """Confere o blueprint do jeito do kit: só o essencial é obrigatório (partes com forma). Material ou cor que
    faltarem recebem um PADRÃO seguro, com aviso (nunca erro)."""
    if not isinstance(bp, dict):
        raise ErroKit("blueprint precisa ser um dicionário")
    out = json.loads(json.dumps(bp))  # cópia (e garante que é só dado)
    out.setdefault("id", "objeto")
    partes = out.get("partes")
    if not isinstance(partes, list) or not partes:
        raise ErroKit(f"blueprint '{out['id']}' sem partes")
    if len(partes) > 200:
        raise ErroKit(f"blueprint '{out['id']}' com {len(partes)} partes (máximo 200)")
    mats = out.setdefault("materiais", {})
    if not isinstance(mats, dict):
        raise ErroKit("materiais precisa ser um dicionário")
    for k, m in list(mats.items()):
        if not isinstance(m, dict):
            mats[k] = dict(MATERIAL_PADRAO)
            continue
        if "cor" not in m:
            m["cor"] = MATERIAL_PADRAO["cor"]
            avisos.append(f"blueprint '{out['id']}': material '{k}' sem cor → cinza padrão")
        m["cor"] = cor_hex(m["cor"])
    ids = set()
    for i, p in enumerate(partes):
        if not isinstance(p, dict):
            raise ErroKit(f"blueprint '{out['id']}': parte {i} não é um dicionário")
        p.setdefault("id", f"parte{i}")
        if p["id"] in ids:
            p["id"] = f"{p['id']}_{i}"
        ids.add(p["id"])
        if p.get("forma") not in FORMAS_BP:
            raise ErroKit(f"blueprint '{out['id']}': parte '{p['id']}' com forma '{p.get('forma')}' "
                          f"(use {', '.join(FORMAS_BP)})")
        if "material" not in p or p["material"] not in mats:
            if "cor" in p:
                nome = f"_cor_{cor_hex(p['cor'])[1:]}"
                mats.setdefault(nome, {"cor": cor_hex(p.pop("cor")), "brilho": 0.3})
                p["material"] = nome
            else:
                if "material" in p:
                    avisos.append(f"blueprint '{out['id']}': parte '{p['id']}' usa o material '{p['material']}', que "
                                  "não existe → cinza padrão")
                else:
                    avisos.append(f"blueprint '{out['id']}': parte '{p['id']}' sem material → cinza padrão")
                mats.setdefault("_padrao", dict(MATERIAL_PADRAO))
                p["material"] = "_padrao"
        p.pop("cor", None)
        for chave, n in (("tam", 3), ("pos", 3), ("rot", 3)):
            if chave in p:
                v = p[chave]
                if not isinstance(v, (list, tuple)) or len(v) != n:
                    raise ErroKit(f"blueprint '{out['id']}': parte '{p['id']}': '{chave}' precisa de {n} números")
                p[chave] = [float(x) for x in v]
        if any(x <= 0 for x in p.get("tam", [1, 1, 1])):
            raise ErroKit(f"blueprint '{out['id']}': parte '{p['id']}': tam precisa ser > 0")
        if p["forma"] == "tubo" and ("raio" not in p or not p.get("pontos")):
            raise ErroKit(f"blueprint '{out['id']}': tubo '{p['id']}' precisa de 'pontos' e 'raio'")
        if p["forma"] == "perfil" and len(p.get("pontos") or []) < 3:
            raise ErroKit(f"blueprint '{out['id']}': perfil '{p['id']}' precisa de ≥ 3 pontos")
        if p.get("pai") and p["pai"] not in (out.get("pivos") or {}):
            raise ErroKit(f"blueprint '{out['id']}': parte '{p['id']}' presa ao pivô '{p['pai']}', que não existe")
    if not mats:
        mats["_padrao"] = dict(MATERIAL_PADRAO)
    _normalizar_numeros_blueprint(out)
    return out


def _num_bp(bp_id: str, onde: str, v: Any) -> float:
    """Número de um campo do blueprint (aceita "0,5" e "0.5"). Erro claro, que volta ao Pincel, em vez de quebrar
    dentro do Blender (05/dez: "lado": "-" passou pelo ensaio e derrubou todas as cenas no runner)."""
    if isinstance(v, bool):
        raise ErroKit(f"blueprint '{bp_id}': {onde} precisa ser número, veio {v!r}")
    try:
        return float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise ErroKit(f"blueprint '{bp_id}': {onde} precisa ser número, veio {v!r}") from None


def _vet_bp(bp_id: str, onde: str, v: Any, tamanhos: tuple[int, ...] = (3,)) -> list[float]:
    if not isinstance(v, (list, tuple)) or len(v) not in tamanhos:
        raise ErroKit(f"blueprint '{bp_id}': {onde} precisa de {' ou '.join(map(str, tamanhos))} números, veio {v!r}")
    return [_num_bp(bp_id, onde, x) for x in v]


LADOS_CORTE = {"-": -1, "neg": -1, "negativo": -1, "menos": -1, "tras": -1, "trás": -1, "esquerda": -1,
               "+": 1, "pos": 1, "positivo": 1, "mais": 1, "frente": 1, "direita": 1}


def _lado_corte(bp_id: str, v: Any) -> int:
    if isinstance(v, str) and v.strip().lower() in LADOS_CORTE:
        return LADOS_CORTE[v.strip().lower()]
    return 1 if _num_bp(bp_id, "corte.lado", v) >= 0 else -1


def _normalizar_numeros_blueprint(out: dict[str, Any]) -> None:
    """Deixa no blueprint SÓ o que o Blender lê do mesmo jeito: números de verdade, eixo x/y/z, lado ±1. O ensaio e o
    Blender usam o blueprint já normalizado (o que passa aqui não quebra lá)."""
    bid = str(out.get("id"))
    for p in out["partes"]:
        pid = p["id"]
        for chave in ("arredondar", "raio", "raio_topo"):
            if chave in p:
                p[chave] = _num_bp(bid, f"parte '{pid}'.{chave}", p[chave])
        if "lados" in p:
            p["lados"] = max(3, int(_num_bp(bid, f"parte '{pid}'.lados", p["lados"])))
        if "pontos" in p:
            if not isinstance(p["pontos"], (list, tuple)):
                raise ErroKit(f"blueprint '{bid}': parte '{pid}'.pontos precisa ser uma lista de pontos")
            p["pontos"] = [_vet_bp(bid, f"parte '{pid}'.pontos", q, (2, 3)) for q in p["pontos"]]
    for nome, pv in list((out.get("pivos") or {}).items()):
        if not isinstance(pv, dict):
            raise ErroKit(f"blueprint '{bid}': pivô '{nome}' precisa ser um dicionário com 'pos'")
        pv["pos"] = _vet_bp(bid, f"pivô '{nome}'.pos", pv.get("pos", (0, 0, 0)))
    anc = out.get("ancoras")
    if anc is not None:
        if not isinstance(anc, dict):
            raise ErroKit(f"blueprint '{bid}': ancoras precisa ser um dicionário")
        for nome, a in list(anc.items()):
            anc[nome] = _vet_bp(bid, f"âncora '{nome}'", a)
    for k, m in (out.get("materiais") or {}).items():
        for chave in ("brilho", "emissivo"):
            if chave in m and not isinstance(m[chave], bool):
                m[chave] = _num_bp(bid, f"material '{k}'.{chave}", m[chave])
    corte = out.get("corte")
    if corte is not None:
        if not isinstance(corte, dict):
            raise ErroKit(f"blueprint '{bid}': corte precisa ser um dicionário (eixo, lado, modo)")
        eixo = str(corte.get("eixo", "x")).strip().lower()
        if eixo not in ("x", "y", "z"):
            raise ErroKit(f"blueprint '{bid}': corte.eixo precisa ser 'x', 'y' ou 'z', veio {corte.get('eixo')!r}")
        modo = str(corte.get("modo", "remover")).strip().lower()
        out["corte"] = {**corte, "eixo": eixo, "lado": _lado_corte(bid, corte.get("lado", 1)),
                        "modo": modo if modo in ("remover", "casca", "transparente") else "remover"}


def extensao_blueprint(bp: dict[str, Any], minimo: float = 0.05) -> tuple[M.Vec, M.Vec]:
    """(meia-extensão, centro) da caixa do blueprint (nenhum lado menor que `minimo`)."""
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for p in bp["partes"]:
        pos = p.get("pos") or [0, 0, 0]
        tam = p.get("tam") or [1, 1, 1]
        if p["forma"] in ("perfil", "tubo") and p.get("pontos"):
            for q in p["pontos"]:
                if len(q) == 2:
                    xs.append(pos[0] + q[0])
                    zs.append(pos[2] + q[1])
                    ys += [pos[1] - tam[1] / 2, pos[1] + tam[1] / 2]
                elif len(q) == 3:
                    xs.append(q[0])
                    ys.append(q[1])
                    zs.append(q[2])
            continue
        rot = p.get("rot")
        if rot and any(abs(float(a)) > 1e-6 for a in rot):  # E7.10: a parte girada (arame deitado: rot [0, 90, 0])
            r = (float(rot[0]), float(rot[1]), float(rot[2]))
            for sx in (-0.5, 0.5):
                for sy in (-0.5, 0.5):
                    for sz in (-0.5, 0.5):
                        q = M.rot_xyz((sx * tam[0], sy * tam[1], sz * tam[2]), r)
                        xs.append(pos[0] + q[0])
                        ys.append(pos[1] + q[1])
                        zs.append(pos[2] + q[2])
            continue
        xs += [pos[0] - tam[0] / 2, pos[0] + tam[0] / 2]
        ys += [pos[1] - tam[1] / 2, pos[1] + tam[1] / 2]
        zs += [pos[2] - tam[2] / 2, pos[2] + tam[2] / 2]
    if not xs or not ys or not zs:
        return (0.5, 0.5, 0.5), (0.0, 0.0, 0.5)
    if not ys:
        ys = [0.0]
    tam = (max(minimo, (max(xs) - min(xs)) / 2), max(minimo, (max(ys) - min(ys)) / 2), max(minimo, (max(zs) - min(zs)) / 2))
    centro = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, (max(zs) + min(zs)) / 2)
    return tam, centro


CORES_NOME = {"azul": "#2F6FD6", "azul escuro": "#1C3A73", "azul claro": "#7FB6F0", "vermelho": "#D63A3A",
              "verde": "#3E9E4F", "verde escuro": "#2A6B36", "amarelo": "#F2C230", "laranja": "#EE8A2A",
              "preto": "#26262A", "branco": "#F2F2F2", "cinza": "#8A8F98", "marrom": "#7A4A26", "bege": "#D8BE97",
              "rosa": "#E87AA8", "roxo": "#7B4FBF", "jeans": "#3B5A8A", "caqui": "#B8A57A", "listrado": "#3A3A40"}
PELES = {"clara": "#F2C9A5", "media": "#D9A066", "morena": "#B9784A", "parda": "#A86A3E", "negra": "#6B3F22",
         "escura": "#5A341C"}
CABELOS = {"preto": "#1E1A18", "castanho": "#5A3A22", "loiro": "#E0B95A", "ruivo": "#B8502A", "grisalho": "#A8A8A8",
           "branco": "#EEEEEE"}


def _cor_texto(t: Any, tabela: dict[str, str], padrao: str) -> str:
    if isinstance(t, (list, tuple)) and len(t) == 3:
        # cores lineares (fichas antigas, visual3d) → sRGB
        def srgb(v: float) -> float:
            v = M.clamp(float(v), 0, 1)
            return v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055

        return cor_hex([srgb(x) for x in t])
    s = str(t or "").strip().lower()
    if s.startswith("#"):
        return cor_hex(s)
    for k in sorted(tabela, key=len, reverse=True):
        if k in s:
            return tabela[k]
    return padrao


def visual_boneco(f: dict[str, Any]) -> dict[str, Any]:
    """Ficha da história → visual do boneco (cores de pele, cabelo, camisa, calça, sapato; cabelo; acessórios).

    Aceita a ficha da E7.7a.1 (roupa [{peca, cor}], visual3d com cores lineares) ou um dicionário direto
    {nome, pele, cabelo, estilo_cabelo, camisa, calca, sapato, acessorios, altura, corpo}."""
    v3d = f.get("visual3d") if isinstance(f.get("visual3d"), dict) else {}
    cores3d = v3d.get("cores") or {}
    roupa = f.get("roupa") or []
    def peca(*nomes: str) -> str | None:
        for r in roupa if isinstance(roupa, list) else []:
            if isinstance(r, dict) and any(n in str(r.get("peca", "")).lower() for n in nomes):
                return r.get("cor")
        return None

    macacao = peca("macac")
    camisa = f.get("camisa") or cores3d.get("camisa") or macacao or peca("camis", "blus", "camiset", "jaqueta", "casaco", "moletom")
    calca = f.get("calca") or cores3d.get("calca") or macacao or peca("calç", "calc", "bermuda", "saia", "short")
    sapato = f.get("sapato") or cores3d.get("sapato") or peca("bota", "sapat", "tênis", "tenis", "chinel")
    acess = []
    for a in (f.get("acessorios") or v3d.get("acessorios") or []):
        if isinstance(a, str):
            a = {"tipo": a}
        if isinstance(a, dict) and a.get("tipo") in ACESSORIOS:
            acess.append({"tipo": a["tipo"], "cor": _cor_texto(a.get("cor"), CORES_NOME, ACESSORIOS[a["tipo"]])})
    corpo = str(f.get("corpo") or "").lower()
    idade = str(f.get("faixa_idade") or "").lower()
    altura = float(f.get("altura") or (1.25 if "crian" in idade else 1.72))
    largura = float(f.get("largura") or v3d.get("largura") or (1.15 if any(w in corpo for w in ("forte", "gord", "largo")) else 1.0))
    est = str(f.get("estilo_cabelo") or "").lower() or ("longo" if "female" in str(v3d.get("base", "")) else "curto")
    if est not in ESTILOS_CABELO:
        est = "curto"
    # E7.7a.2 (2/2): roupa de verdade — manga curta na camiseta/regata/polo, listras, macacão com detalhes
    txt_roupa = " ".join(f"{r.get('peca', '')}" for r in roupa if isinstance(r, dict)).lower() if isinstance(roupa, list) else ""
    manga = str(f.get("manga") or "").lower() or (
        "curta" if any(w in txt_roupa for w in ("camiseta", "regata", "polo", "manga curta")) and not macacao else "longa")
    listras = bool(f.get("listras")) or "listr" in txt_roupa
    # E7.9: saia (pernas de pele), bigode e barriga (opcionais), cor das listras
    saia = f.get("saia") or peca("saia", "vestido")
    if f.get("saia") is True:
        saia = calca
    bigode = bool(f.get("bigode")) or "bigod" in str(f.get("detalhes") or "").lower()
    barriga = f.get("barriga")
    if barriga is True:
        barriga = 0.06
    elif barriga is None:
        barriga = 0.06 if any(w in corpo for w in ("barrig", "gord")) else 0.0
    extra = {"saia": _cor_texto(saia, CORES_NOME, "#3A3F8F") if saia else None, "bigode": bigode,
             "barriga": max(0.0, min(0.15, float(barriga))), "largura_ficha": bool(f.get("largura") or v3d.get("largura")),
             "cor_listras": _cor_texto(f.get("cor_listras"), CORES_NOME, "#222222") if f.get("cor_listras") else None}
    return {**extra, "manga": manga if manga in ("curta", "longa") else "longa", "listras": listras, "macacao": bool(macacao),
            "nome": str(f.get("nome") or "personagem"), "id": str(f.get("id") or v3d.get("id") or f.get("nome") or "p"),
            "corpo": "boneca" if est in ("longo", "rabo", "coque") or "female" in str(v3d.get("base", "")) else "boneco",
            "pele": _cor_texto(f.get("pele") or cores3d.get("pele"), PELES, "#D9A066"),
            "cabelo": _cor_texto(f.get("cabelo") or cores3d.get("cabelo"), CABELOS, "#3A2A20"),
            "estilo_cabelo": est,
            "camisa": _cor_texto(camisa, CORES_NOME, "#2F6FD6"), "calca": _cor_texto(calca, CORES_NOME, "#3B5A8A"),
            "sapato": _cor_texto(sapato, CORES_NOME, "#3A2A20"), "acessorios": acess, "altura": altura,
            "largura": largura}


ACESSORIOS = {"oculos": "#26262A", "bone": "#D63A3A", "capacete": "#F2C230", "cracha": "#D63A3A",
              "mascara": "#1E1A18", "cinto": "#5A3A22", "luvas": "#F2C230", "lanterna": "#26262A", "mochila": "#3E9E4F",
              "avental": "#F2F2F2", "chapeu": "#B8A57A"}
ESTILOS_CABELO = ("curto", "longo", "rabo", "coque", "careca", "espetado")


# ====================================================================== gráficos de tela: geometria (E7.9)
def _cor_g(c: Any) -> str:
    try:
        return _G.cor(c)
    except ValueError as e:
        raise ErroKit(str(e)) from None


def tela_xy(cam: dict[str, Any], p: M.Vec) -> tuple[float, float, float]:
    """Ponto do mundo → (x, y) em coordenadas de TELA (altura 2, largura 2 × 9/16) e a profundidade."""
    from .camera import projetar

    x, y, z = projetar(cam, p)
    return x * _G.ASPECTO, y, z


def rostos_na_tela(v: Video, t: float, cam: dict[str, Any], ents: list[Ent] | None = None) -> list[tuple[float, float, float, Ent]]:
    """(x, y, raio, ent) da cabeça de cada personagem visível (ou só dos `ents`), em coordenadas de tela."""
    from .camera import fov

    tv = math.tan(fov(cam["lente"])[1])
    out = []
    for e in ents if ents is not None else v.ents:
        if e.tipo != "personagem" or not e.visivel(t):
            continue
        x, y, z = tela_xy(cam, _ponto_ent(e, "cabeca", t))
        if z <= 0.05:
            continue
        r = 0.15 * float(e.dados.get("altura", 1.7)) * float(e.esc.valor(t, e)[0]) / (z * tv)
        out.append((x, y, r, e))
    return out


def alvo_na_tela(s: dict[str, Any], t: float, cam: dict[str, Any]) -> tuple[float, float, float] | None:
    x, y, z = tela_xy(cam, M.v3(_pos(s["alvo"], t)))
    return (x, y, z) if z > 0 else None


FOLGA_PONTA = 0.012
"""Quanto a ponta da seta de tela para ANTES da borda do alvo (tela; altura = 2)."""


def ponta_apontar(s: dict[str, Any], t: float, cam: dict[str, Any], a: tuple[float, float]
                  ) -> tuple[float, float] | None:
    """E7.10.3: a ponta da seta de tela (v.apontar) chega na BORDA do alvo, sem cobri-lo: entra no retângulo do alvo
    projetado na tela (a caixa 3D, um pouco encolhida: o contorno é menor que a caixa) e para FOLGA_PONTA antes.
    Ponto de uma coisa: um raio de ~5 cm em volta."""
    from .camera import fov

    p = alvo_na_tela(s, t, cam)
    if p is None:
        return None
    alvo = s["alvo"]
    ax, ay = a
    dx, dy = p[0] - ax, p[1] - ay
    L = math.hypot(dx, dy) or 1.0
    if isinstance(alvo, Coisa):
        c, h = alvo._e.caixa(t)
        qs = [tela_xy(cam, (c[0] + i * h[0], c[1] + j * h[1], c[2] + k * h[2]))
              for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
        if all(q[2] > 0 for q in qs):
            enc = 0.8
            x0 = p[0] + (min(q[0] for q in qs) - p[0]) * enc
            x1 = p[0] + (max(q[0] for q in qs) - p[0]) * enc
            y0 = p[1] + (min(q[1] for q in qs) - p[1]) * enc
            y1 = p[1] + (max(q[1] for q in qs) - p[1]) * enc
            ent = 0.0
            for o, d, lo, hi in ((ax, dx, x0, x1), (ay, dy, y0, y1)):
                if abs(d) < 1e-9:
                    continue
                ent = max(ent, min((lo - o) / d, (hi - o) / d))
            if 0.0 < ent < 1.0:
                u = max(0.0, ent - FOLGA_PONTA / L)
                return (ax + dx * u, ay + dy * u)
        return _G.ponta_seta(a, (p[0], p[1]))
    if isinstance(alvo, Ancora) and alvo._e.cenario and alvo.nome.split("_")[0] in ("porta", "janela"):
        return (p[0], p[1])  # E7.10.6: um vão não tem o que cobrir: a ponta fica no MEIO dele
    r = 0.05 / (p[2] * math.tan(fov(cam["lente"])[1]))
    return _G.ponta_seta(a, (p[0], p[1]), min(0.25, r + FOLGA_PONTA))


CIRCULO_MAX = 0.40
CIRCULO_MIN = 0.06
"""E7.10.5: o círculo não passa de 40% da largura da tela, e um alvo com menos de 6% dela não recebe círculo."""
FOLGA_CIRCULO = 1.16
"""Folga em volta do alvo (de 10 a 25%): o menor círculo que contém o alvo × isto."""


def partes_no_ponto(e: Ent, nome: str) -> list[int]:
    """As partes do blueprint que ESTÃO no ponto `nome` (âncora): 'botoes' → botao1, botao2, botao3. Primeiro pelo
    nome; depois pelas partes pequenas coladas no ponto. [] = o ponto não tem peça nenhuma."""
    bp = e.dados.get("blueprint") if e.tipo == "objeto" else None
    if not bp:
        return []

    def raiz(x: str) -> str:
        x = "".join(c for c in x.lower() if c.isalpha())
        for fim, troca in (("oes", "ao"), ("ais", "al"), ("eis", "el"), ("ns", "m"), ("es", "e"), ("s", "")):
            if x.endswith(fim) and len(x) > len(fim) + 2:
                return x[:-len(fim)] + troca
        return x

    partes, r = bp.get("partes") or [], raiz(nome)
    iguais = [k for k, q in enumerate(partes) if raiz(str(q.get("id"))) == r]
    if iguais:
        return iguais
    anc = (bp.get("ancoras") or {}).get(nome)
    if anc is None:
        return []
    perto = []
    for k, q in enumerate(partes):
        h, c = extensao_blueprint({"partes": [q]}, 0.0)
        fora = max(abs(c[a] - float(anc[a])) - h[a] for a in range(3))
        if fora < 0.05:
            perto.append((max(h), k))
    if not perto:
        return []
    menor = min(perto)[0]  # a base do ventilador também encosta no ponto: valem as peças do tamanho da menor
    return [k for m, k in perto if m <= menor * 1.6 + 0.01] if menor < 0.6 else []


def pontos_circulo(s: dict[str, Any], t: float) -> list[M.Vec]:
    """Os cantos 3D do que o círculo tem de conter ([] = um ponto sem tamanho)."""
    alvo = s["alvo"]
    cxs: list[tuple[M.Vec, M.Vec]] = []
    if isinstance(alvo, Coisa):
        cxs = alvo._e.caixas(t, minimo=0.0) if alvo._e.tipo == "objeto" else [alvo._e.caixa(t)]
    elif isinstance(alvo, Ancora):
        e = alvo._e
        if e.tipo in ("personagem", "animal"):
            r = {"cabeca": 0.24, "rosto": 0.2, "topo": 0.15}.get(alvo.nome, 0.12) * float(e.dados.get("altura", 1.7)) / 1.7
            cxs = [(_ponto_ent(e, alvo.nome, t), (r, r, r))]
        else:
            todas = e.caixas(t, minimo=0.0)
            ks = [k for k in partes_no_ponto(e, alvo.nome) if k < len(todas)]
            formas = [str(e.dados["blueprint"]["partes"][k].get("forma")) for k in ks]
            if formas and all(f == "esfera" for f in formas):  # a silhueta da esfera, não os cantos da caixa dela
                u = math.sqrt(0.5)
                dirs = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (u, u, 0), (u, -u, 0), (u, 0, u), (u, 0, -u), (0, u, u), (0, u, -u)]
                return [(c[0] + g * d[0] * h[0], c[1] + g * d[1] * h[1], c[2] + g * d[2] * h[2])
                        for c, h in (todas[k] for k in ks) for d in dirs for g in (-1, 1)]
            cxs = [todas[k] for k in ks]
    return [(c[0] + i * h[0], c[1] + j * h[1], c[2] + k * h[2]) for c, h in cxs
            for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]


def circulo(s: dict[str, Any], t: float, cam: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """E7.10.5: (cx, cy, rx, ry) do círculo de v.destacar na tela: o centro é o da caixa do alvo na tela e a elipse a
    CONTÉM, com folga. None = o alvo está atrás da câmera. Sem tamanho e sem `raio`, rx = 0."""
    pts = [tela_xy(cam, p) for p in pontos_circulo(s, t)]
    pedido = float(s["raio"]) * _G.PX if s.get("raio") else 0.0
    if not pts:
        p = alvo_na_tela(s, t, cam)
        return None if p is None else (p[0], p[1], pedido, pedido * 0.85)
    if any(q[2] <= 0.05 for q in pts):
        return None
    x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
    y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    prop = M.clamp((y1 - y0) / max(1e-6, x1 - x0), 0.7, 1.45)  # quase redondo, acompanhando a forma do alvo
    r = max(math.hypot(q[0] - cx, (q[1] - cy) / prop) for q in pts)
    r = M.clamp(pedido, r * 1.10, r * 1.25) if pedido else r * FOLGA_CIRCULO
    return cx, cy, r, r * prop


def circulo_ruim(s: dict[str, Any], t: float, cam: dict[str, Any]) -> str | None:
    """Por que este círculo não pode ser desenhado em t (None = pode)."""
    c = circulo(s, t, cam)
    if c is None or abs(c[0]) > _G.ASPECTO or abs(c[1]) > 1.0:
        return "o alvo está fora do quadro"
    if c[2] <= 0:
        return "o alvo é um ponto sem nenhuma peça nele: dê raio= (px) ou aponte para uma peça do objeto"
    larg = 2 * c[2] / (2 * _G.ASPECTO)
    if larg > CIRCULO_MAX + 1e-6:
        return (f"o alvo é grande demais: o círculo teria {larg * 100:.0f}% da largura da tela (máximo "
                f"{CIRCULO_MAX * 100:.0f}%) — circule uma peça, use v.apontar, afaste a câmera ou não ponha gráfico")
    alvo = larg / (FOLGA_CIRCULO if not s.get("raio") else 1.0)
    if alvo < CIRCULO_MIN:
        return (f"o alvo tem só {alvo * 100:.0f}% da largura da tela (mínimo {CIRCULO_MIN * 100:.0f}%) — faça um plano "
                "mais perto dele")
    return None


def corpos_na_tela(v: Video, t: float, cam: dict[str, Any]) -> list[tuple[float, float, float, float]]:
    """(cx, cy, meia_l, meia_a) do corpo de cada personagem visível, em coordenadas de tela."""
    out = []
    for e in v.ents:
        if e.tipo != "personagem" or not e.visivel(t):
            continue
        c, h = e.caixa(t)
        xs, ys = [], []
        for dx in (-1, 1):
            for dy in (-1, 1):
                for dz in (-1, 1):
                    x, y, z = tela_xy(cam, (c[0] + dx * h[0], c[1] + dy * h[1], c[2] + dz * h[2]))
                    if z > 0.05:
                        xs.append(x)
                        ys.append(y)
        if len(xs) == 8:
            out.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (max(xs) - min(xs)) / 2 * 0.8,
                        (max(ys) - min(ys)) / 2 * 0.95))
    return out


def origem_seta(v: Video, s: dict[str, Any], t: float, cam: dict[str, Any]) -> tuple[float, float]:
    """De onde sai a seta (coordenadas de tela): o canto pedido ou o 'auto' (não passa por cima de rosto nenhum, nem
    da faixa da legenda, nem — havendo outro canto — do corpo de um personagem)."""
    if s["de"] != "auto":
        return _G.de_fracao(*s["de"])
    alvo = alvo_na_tela(s, t, cam)
    if alvo is None:
        return _G.de_fracao(*_G.CANTOS[0])
    rostos = [(x, y, r) for x, y, r, _e in rostos_na_tela(v, t, cam)]
    outros = [_G.caixa_titulo(o["texto"]) for o in v.telas if o["tipo"] == "titulo" and o["t0"] < s["t1"] and o["t1"] > s["t0"]]
    return _G.escolher_canto((alvo[0], alvo[1]), rostos, outros, corpos_na_tela(v, t, cam))


def ret_x(s: dict[str, Any]) -> tuple[float, float, float, float]:
    """Retângulo (relativo ao centro do X/✓) que o gráfico ocupa, com o texto embaixo do X quando há texto:
    (dx, dy, meia_l, meia_a)."""
    h = _G.TAM[s["tipo"]] * _G.PX / 2
    if s["tipo"] == "x" and s.get("texto"):
        lt = _G.largura_texto(s["texto"], _G.TAM["texto_x"]) / 2
        baixo = h + 0.11 + _G.TAM["texto_x"] * _G.PX * 0.6
        return (0.0, (h - baixo) / 2, max(h, lt), (h + baixo) / 2)
    return (0.0, 0.0, h, h)


def centro_x(s: dict[str, Any], t: float, cam: dict[str, Any]) -> tuple[float, float]:
    """Centro do X/✓ na tela: sobre a coisa (projetada) ou no meio; desviado da faixa da legenda."""
    cx, cy = 0.0, 0.0
    dx, dy, hl, ha = ret_x(s)
    if s.get("sobre") is not None:
        x, y, z = tela_xy(cam, M.v3(_pos(s["sobre"], t)))
        if z > 0:
            # o X inteiro fica dentro do quadro (com margem), nunca cortado na borda
            mx, my = max(0.0, _G.ASPECTO - hl - 0.06), max(0.0, 0.92 - ha)
            cx, cy = M.clamp(x + dx, -mx, mx) - dx, M.clamp(y + dy, -my, my) - dy
    nx, ny = _G.fora_da_legenda((cx + dx, cy + dy, hl, ha))
    return (nx - dx, ny - dy)


def y_numero(s: dict[str, Any]) -> float:
    if s.get("y") is not None:  # E7.10.3: 'topo' com caixa_info na tela → logo abaixo da caixa (ver encaixar_telas)
        return float(s["y"])
    cy = {"centro": 0.0, "topo": 0.55, "baixo": -0.55}[s["onde"]]
    return _G.fora_da_legenda((0.0, cy, 0.4, _G.TAM["numero"] * _G.PX * 0.6))[1]


def encaixar_telas(telas: list[dict[str, Any]]) -> None:
    """E7.10.3: número no 'topo' ao mesmo tempo que uma caixa_info sobe para LOGO ABAIXO da caixa (perto do topo,
    junto da comparação, longe do assunto embaixo). Roda depois do programa (no ensaio e no Blender: o mesmo)."""
    for s in telas:
        if s.get("tipo") != "numero" or s.get("onde") != "topo":
            continue
        for c in telas:
            if c.get("tipo") == "caixa_info" and c["t0"] < s["t1"] and s["t0"] < c["t1"]:
                _cx, cy, _hl, ha = _G.caixa_info(c["linhas"])
                s["y"] = round(cy - ha - 0.03 - _G.TAM["numero"] * _G.PX * 0.6, 4)
                break
    # E7.10.5: um título termina de SAIR antes de o outro entrar (saíam um por cima do outro)
    ts = sorted((s for s in telas if s.get("tipo") == "titulo"), key=lambda s: s["t0"])
    for a, b in zip(ts, ts[1:]):
        if a["t1"] <= b["t0"] - FOLGA_TITULOS + 1e-6:
            continue
        a["t1"] = max(a["t0"] + 0.5, b["t0"] - FOLGA_TITULOS)
        b["t0"] = max(b["t0"], a["t1"] + FOLGA_TITULOS)
        b["t1"] = max(b["t1"], b["t0"] + 0.5)


FOLGA_TITULOS = 0.04


def ret_termometro(s: dict[str, Any]) -> tuple[float, float, float, float]:
    cx, cy, hl, ha = _G.caixa_termometro(s["onde"])
    nx, ny = _G.fora_da_legenda((cx, cy, hl, ha))
    return (nx, ny, hl, ha)


def formas_tela(v: Video, s: dict[str, Any], t: float, cam: dict[str, Any]) -> list[tuple]:
    """Área do gráfico na tela no instante t (para o ensaio conferir se tapa um rosto)."""
    PX = _G.PX
    tp = s["tipo"]
    if tp == "titulo":
        return [("ret", *_G.caixa_titulo(s["texto"]))]
    if tp == "caixa_info":
        return [("ret", *_G.caixa_info(s["linhas"]))]
    if tp == "hud":
        return [("ret", *_G.caixa_info(s["linhas"]))]
    if tp == "termometro":
        return [("ret", *ret_termometro(s))]
    if tp in ("x", "certo"):
        cx, cy = centro_x(s, t, cam)
        dx, dy, hl, ha = ret_x(s)
        return [("ret", cx + dx, cy + dy, hl, ha)]
    if tp == "destacar":
        c = circulo(s, t, cam)
        return [] if c is None or c[2] <= 0 or circulo_ruim(s, t, cam) else [("anel", *c[:3], _G.ESP["circulo"] * PX)]
    if tp == "apontar":
        p = alvo_na_tela(s, t, cam)
        if p is None:
            return []
        a = origem_seta(v, s, s["t0"], v.camera(s["t0"]))
        return [("seg", a, ponta_apontar(s, t, cam, a) or (p[0], p[1]), (_G.ESP["seta"] + 10) * PX)]
    if tp == "numero":
        return [("ret", 0.0, y_numero(s), 0.4, _G.TAM["numero"] * PX * 0.6)]
    return []
