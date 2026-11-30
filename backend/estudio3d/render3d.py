"""Provedores do render 3D: `local` (Blender no PC/no container) e `github` (GitHub Actions).

Os dois recebem a MESMA lista de cenas (estudio3d.cena) e devolvem {id da cena: caminho do MP4/PNG}. O resto do
vídeo (legendas, telas, closes de objeto 2D, áudio, mixagem, concatenação) continua no motor 2D, no PC.

RENDER_3D=github (padrão) | local. No PC de 8 GB o local é lento e pesado (aviso); no runner do GitHub o Blender
roda sem GPU (EEVEE por software, ver README: renderizador escolhido e tempos medidos)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from . import assets

SCRIPT = Path(__file__).resolve().parent / "blender" / "cena_blender.py"
BLENDER_VERSAO = "4.5.15"
"""Versão fixa (LTS) — a mesma do workflow do GitHub e do Dockerfile (BLENDER=1)."""

Progresso = Callable[[float, str], None]


class Erro3D(RuntimeError):
    """Falha do render 3D com causa legível (vai para o CEO)."""

    def __init__(self, msg: str, causa: str = "render3d", dados: dict[str, Any] | None = None) -> None:
        super().__init__(msg)
        self.causa = causa
        self.dados = dados or {}
        """E7.6: detalhes estruturados (ex.: o orçamento de minutos) para o backend decidir."""


class Provedor3D(Protocol):
    nome: str

    def renderizar(self, cenas: list[dict[str, Any]], pasta: Path, progresso: Progresso | None = None) -> dict[str, Path]: ...


@dataclass
class Config3D:
    provedor: str = "github"
    motor: str = "eevee"
    amostras: int = 2
    res: tuple[int, int] = (720, 1280)
    res_render: tuple[int, int] | None = None
    """E7.6: resolução do Blender (RES_3D_RENDER, padrão 540 quando a saída é 720); o FFmpeg aumenta para `res`."""
    partes: int = 4
    """E7.6: em quantas partes paralelas (jobs da matrix) o trabalho vai ao GitHub (RENDER_3D_PARTES)."""
    blender: str | None = None
    timeout_s: int = 90 * 60
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def de(cls, d: dict[str, Any] | None) -> Config3D:
        d = d or {}
        from .catalogo import RESOLUCOES

        res = RESOLUCOES.get(str(d.get("res", "720")), (720, 1280))
        rr_txt = str(d.get("res_render") or ("540" if res == (720, 1280) else ""))
        rr = RESOLUCOES.get(rr_txt) if rr_txt not in ("", "0", "igual") else None
        if rr is not None and rr[0] >= res[0]:
            rr = None
        return cls(provedor=str(d.get("provedor", "github")), motor=str(d.get("motor", "eevee")),
                   amostras=int(d.get("amostras", 2)), res=res, res_render=rr, partes=max(1, int(d.get("partes") or 4)),
                   blender=d.get("blender"), timeout_s=int(d.get("timeout_min", 90)) * 60,
                   extra={k: v for k, v in d.items() if k not in ("provedor", "motor", "amostras", "res", "res_render")})


def achar_blender(preferido: str | None = None) -> str | None:
    for c in (preferido, os.environ.get("BLENDER_BIN"), shutil.which("blender"), "/opt/blender/blender"):
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    return None


@dataclass
class ResultadoBlender:
    """O que o Blender entregou, mesmo que tenha parado no meio (E7.6: nada pronto se perde)."""

    saidas: dict[str, Path] = field(default_factory=dict)
    info: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Por cena: montar_s, render_s, codificar_s, quadros, s_por_quadro."""
    erros: dict[str, str] = field(default_factory=dict)
    """Cenas que falharam (motivo) — as outras seguiram."""
    erro: str | None = None
    """Falha geral (tempo-limite, Blender morto), com a cena em andamento."""
    causa: str | None = None
    em_andamento: str | None = None

    def faltam(self, cenas: list[dict[str, Any]]) -> list[str]:
        return [c["id"] for c in cenas if c["id"] not in self.saidas]


def rodar_blender_parcial(blender: str, job: dict[str, Any], pasta: Path, *, progresso: Progresso | None = None,
                          timeout_s: int = 90 * 60, threads: int | None = None) -> ResultadoBlender:
    """Executa o cena_blender.py num subprocesso e lê o progresso (linhas '@@ {json}'). Não levanta erro por falha
    de cena nem por tempo: devolve o que ficou pronto (o tempo-limite é vigiado por um temporizador, mesmo sem saída)."""
    import threading

    pasta.mkdir(parents=True, exist_ok=True)
    caminho_job = pasta / "job3d.json"
    caminho_job.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1"]
    if threads:
        cmd += ["-t", str(threads)]
    cmd += ["-P", str(SCRIPT), "--", str(caminho_job), str(pasta)]
    avisar = progresso or (lambda _p, _f: None)
    res = ResultadoBlender()
    ultimas: list[str] = []
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert proc.stdout is not None
    estourou = threading.Event()

    def matar() -> None:
        estourou.set()
        proc.kill()

    relogio = threading.Timer(max(1, timeout_s), matar)
    relogio.daemon = True
    relogio.start()
    erro_script = None
    try:
        for linha in proc.stdout:
            if not linha.startswith("@@ "):
                if linha.strip() and "EGL" not in linha and not linha.startswith(("Fra:", "Append frame", "Time:")):
                    ultimas = (ultimas + [linha.strip()])[-12:]
                continue
            try:
                d = json.loads(linha[3:])
            except json.JSONDecodeError:
                continue
            fase = d.get("fase")
            if fase == "cena_pronta":
                res.saidas[d["cena"]] = pasta / d["arquivo"]
                res.info[d["cena"]] = {k: d[k] for k in ("montar_s", "render_s", "codificar_s", "quadros", "s_por_quadro")
                                       if k in d}
                res.em_andamento = None
                avisar(float(d.get("progresso", 0)), f"cena {d['cena']} pronta")
            elif fase == "cena":
                res.em_andamento = d["cena"]
                avisar(len(res.saidas) / max(1, int(d.get("total_cenas", 1))), f"cena {d['cena']}")
            elif fase == "cena_erro":
                res.erros[d["cena"]] = str(d.get("erro") or "falhou")
                res.em_andamento = None
            elif fase == "erro":
                erro_script = d.get("erro")
    finally:
        codigo = proc.wait()
        relogio.cancel()
    if estourou.is_set():
        res.erro = f"o Blender passou do tempo limite ({timeout_s // 60} min)" + \
            (f" durante a cena {res.em_andamento}" if res.em_andamento else "")
        res.causa = "tempo"
    elif erro_script or (codigo != 0 and not res.erros):
        detalhe = erro_script or " | ".join(ultimas[-4:]) or f"código {codigo}"
        res.erro = f"o Blender falhou: {detalhe}"[:400]
        res.causa = "memoria" if codigo in (-9, 137) else "render3d"
    if res.em_andamento and res.em_andamento not in res.erros:
        res.erros[res.em_andamento] = res.erro or "o Blender parou nesta cena"
    return res


def rodar_blender(blender: str, job: dict[str, Any], pasta: Path, *, progresso: Progresso | None = None,
                  timeout_s: int = 90 * 60, threads: int | None = None) -> dict[str, Path]:
    """Como rodar_blender_parcial, mas levanta Erro3D se faltar qualquer cena."""
    r = rodar_blender_parcial(blender, job, pasta, progresso=progresso, timeout_s=timeout_s, threads=threads)
    faltam = r.faltam(job["cenas"])
    if r.erro:
        raise Erro3D(r.erro, r.causa or "render3d")
    if faltam:
        motivos = "; ".join(f"{c}: {r.erros.get(c, 'não entregue')}" for c in faltam[:3])
        raise Erro3D(f"o Blender não entregou as cenas {', '.join(faltam[:5])} ({motivos})"[:400])
    return r.saidas


def nucleos() -> int:
    """Núcleos que este processo pode usar (E7.6.1: o runner padrão de repositório público tem 4; o privado, 2)."""
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def resumo_de(r: ResultadoBlender, cenas: list[dict[str, Any]], segundos: float, parte: int | None = None) -> dict[str, Any]:
    """resumo_parte_<k>.json: cenas feitas, tempo por cena e segundos por quadro (render puro, sem montar/codificar)."""
    feitas = [c for c in cenas if c["id"] in r.saidas]
    q = sum(int(r.info.get(c["id"], {}).get("quadros") or c["frames"]) for c in feitas)
    render_s = sum(float(r.info.get(c["id"], {}).get("render_s") or 0) for c in feitas)
    fps = int(cenas[0]["fps"]) if cenas else 15
    return {"parte": parte, "cenas": {c["id"]: r.saidas[c["id"]].name for c in feitas},
            "por_cena": {k: v for k, v in r.info.items()}, "erros": r.erros, "erro": r.erro, "causa": r.causa,
            "faltam": r.faltam(cenas), "segundos": round(segundos, 1), "quadros": q, "fps": fps,
            "s_por_quadro": round(render_s / q, 3) if q else None,
            "s_por_s_video": round(segundos / max(1e-6, q / max(1, fps)), 2) if q else None, "nucleos": nucleos()}


class ProvedorLocal:
    """Blender no próprio computador (RENDER_3D=local). Lento num PC de 8 GB: cada cena abre o Blender na memória."""

    nome = "local"

    def __init__(self, cfg: Config3D | None = None, avisar: Callable[[str], None] | None = None) -> None:
        self.cfg = cfg or Config3D(provedor="local")
        self.avisar = avisar or (lambda _m: None)

    def renderizar(self, cenas: list[dict[str, Any]], pasta: Path, progresso: Progresso | None = None) -> dict[str, Path]:
        blender = achar_blender(self.cfg.blender)
        if blender is None:
            raise Erro3D("o Blender não está instalado neste computador (RENDER_3D=local precisa do Blender "
                         f"{BLENDER_VERSAO}; use RENDER_3D=github ou construa a imagem com BLENDER=1)", "sem_blender")
        self.avisar("render 3D LOCAL: lento num PC de 8 GB (o Blender usa ~1–2 GB por cena); o padrão é o GitHub Actions")
        from .cache_cenas import juntar, separar

        cache = cache_de(self.cfg)
        prontas, faltam = separar(cache, cenas, pasta)
        self.do_cache = len(prontas)
        if not faltam:
            return juntar(cenas, prontas)
        job = {"versao": 1, "assets_dir": str(assets.diretorio()), "cenas": faltam}
        r = rodar_blender_parcial(blender, job, pasta, progresso=progresso, timeout_s=self.cfg.timeout_s)
        guardar_no_cache(cache, faltam, r.saidas, pasta, origem="local")
        if r.erro and not r.saidas:
            raise Erro3D(r.erro, r.causa or "render3d")
        faltando = r.faltam(faltam)
        if faltando:  # E7.6: tenta só as cenas que faltaram, uma vez
            job2 = {**job, "cenas": [c for c in faltam if c["id"] in faltando]}
            r2 = rodar_blender_parcial(blender, job2, pasta, progresso=progresso, timeout_s=self.cfg.timeout_s)
            guardar_no_cache(cache, job2["cenas"], r2.saidas, pasta, origem="local (2ª tentativa)")
            r.saidas.update(r2.saidas)
            if r2.faltam(job2["cenas"]):
                c = r2.faltam(job2["cenas"])[0]
                raise Erro3D(f"a cena {c} falhou duas vezes: {r2.erros.get(c) or r2.erro or 'sem motivo'}"[:400],
                             r2.causa or "render3d")
        return juntar(cenas, prontas, r.saidas)


def cache_de(cfg: Config3D) -> Any:
    """CacheCenas do volume de dados (cfg.extra['cache_dir']); None sem pasta (testes antigos)."""
    pasta = cfg.extra.get("cache_dir")
    if not pasta:
        return None
    from .cache_cenas import CacheCenas

    return CacheCenas(pasta, assets_dir=assets.diretorio(), limite_gb=float(cfg.extra.get("cache_gb") or 3.0))


def guardar_no_cache(cache: Any, cenas: list[dict[str, Any]], saidas: dict[str, Path], pasta: Path, *,
                     origem: str = "") -> list[str]:
    """Guarda no cache as cenas prontas (arquivo completo); devolve os ids que ficaram incompletos."""
    ruins = []
    por_id = {c["id"]: c for c in cenas}
    for cid, arq in list(saidas.items()):
        c = por_id.get(cid)
        if c is None:
            continue
        if cache is None:
            continue
        h = cache.guardar(c, arq, origem=origem, fachos=pasta / f"{cid}_fachos.json")
        if h is None:
            ruins.append(cid)
            saidas.pop(cid, None)
    return ruins


def criar_provedor(cfg: Config3D, *, avisar: Callable[[str], None] | None = None,
                   cliente_github: Any = None) -> Provedor3D:
    if cfg.provedor == "local":
        return ProvedorLocal(cfg, avisar)
    if cfg.provedor == "github":
        from .github import ProvedorGitHub

        return ProvedorGitHub(cfg, avisar=avisar, cliente=cliente_github)
    raise Erro3D(f"RENDER_3D '{cfg.provedor}' desconhecido (use github ou local)")


def cenas_da_parte(job: dict[str, Any], k: int | None) -> list[dict[str, Any]]:
    """Cenas da parte k (job['partes']); sem partes (trabalho antigo) ou k=None → todas."""
    if not k or not job.get("partes"):
        return list(job["cenas"])
    p = next((x for x in job["partes"] if int(x["k"]) == int(k)), None)
    if p is None:
        raise SystemExit(f"parte {k} não existe no trabalho")
    ids = set(p["cenas"])
    return [c for c in job["cenas"] if c["id"] in ids]


USO = "uso: python -m estudio3d.render3d trabalho.json saida/ [--parte k] [--so-job]"


def main(argv: list[str] | None = None) -> int:
    """Usado pelo workflow do GitHub: `python -m estudio3d.render3d trabalho.json saida/ [--parte k] [--so-job]`.

    Grava saida/resumo_parte_<k>.json SEMPRE (mesmo com falha ou tempo estourado): o backend usa as cenas prontas.

    E7.6.1 — RENDER_PUBLICO=1 (runner de repositório público, log visível para qualquer pessoa): só imprime contagens,
    ids de cena, quadros, tempos e núcleos. Nunca o texto de erro do Blender (pode citar nomes do trabalho) nem nada do
    trabalho: o detalhe vai no resumo, que sai cifrado no artifact."""
    argv = list(argv if argv is not None else sys.argv[1:])
    if "-h" in argv or "--help" in argv:
        print(USO)
        return 0
    publico = os.environ.get("RENDER_PUBLICO") == "1"
    parte = None
    so_job = "--so-job" in argv
    if so_job:
        argv.remove("--so-job")
    if "--parte" in argv:
        i = argv.index("--parte")
        parte = int(argv[i + 1])
        del argv[i:i + 2]
    if len(argv) < 2:
        print(USO, file=sys.stderr)
        return 2
    job = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    cenas = cenas_da_parte(job, parte)
    job = {**job, "cenas": cenas, "assets_dir": str(assets.diretorio())}
    if so_job:
        if publico:  # o job inteiro tem o conteúdo do vídeo: nunca no log público
            print("--so-job desativado com RENDER_PUBLICO=1", file=sys.stderr)
            return 2
        print(json.dumps(job, ensure_ascii=False))
        return 0
    erros = assets.conferir()
    if erros:
        print("assets com problema: " + "; ".join(erros[:5]), file=sys.stderr)
        return 3
    blender = achar_blender()
    if not blender:
        print("Blender não encontrado (BLENDER_BIN)", file=sys.stderr)
        return 4
    t0 = time.monotonic()

    def prog(p: float, fase: str) -> None:
        print(json.dumps({"progresso": round(p, 3), "fase": fase, "s": round(time.monotonic() - t0, 1)}), flush=True)

    saida = Path(argv[1])
    r = rodar_blender_parcial(blender, job, saida, progresso=prog, timeout_s=int(os.environ.get("TIMEOUT_S", "5400")))
    resumo = resumo_de(r, cenas, time.monotonic() - t0, parte)
    (saida / f"resumo_parte_{parte or 1}.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1),
                                                          encoding="utf-8")
    campos = ("parte", "quadros", "segundos", "s_por_quadro", "nucleos", "faltam") + (("causa",) if publico else ("erro",))
    print(json.dumps({k: resumo[k] for k in campos}, ensure_ascii=False), flush=True)
    for cid, info in r.info.items():
        print(f"  {cid}: montar {info.get('montar_s')} s · render {info.get('render_s')} s "
              f"({info.get('s_por_quadro')} s/quadro) · codificar {info.get('codificar_s')} s", flush=True)
    if resumo["faltam"]:
        motivo = (r.causa or "erro na cena") if publico else (r.erro or "; ".join(r.erros.values()))
        print(f"faltaram: {', '.join(resumo['faltam'])} — {motivo}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
