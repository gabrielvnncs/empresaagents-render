"""Manifesto dos modelos 3D (assets/3d/manifesto.json): só pacotes CC0, conferidos por SHA-256.

Os arquivos ficam NO REPOSITÓRIO (≈ 6 MB de GLB + 4 texturas pequenas): menos que o limite de 100 MB por arquivo do
GitHub, sem Git LFS (cota de banda pequena no plano Free) e o runner do Actions já recebe tudo no checkout."""

from __future__ import annotations

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any


def diretorio() -> Path:
    for c in (os.environ.get("ASSETS_3D_DIR"), "/app/assets/3d", str(Path(__file__).resolve().parents[2] / "assets" / "3d")):
        if c and (Path(c) / "manifesto.json").is_file():
            return Path(c)
    return Path(__file__).resolve().parents[2] / "assets" / "3d"


@lru_cache(maxsize=4)
def _manifesto(raiz: str) -> dict[str, Any]:
    return json.loads((Path(raiz) / "manifesto.json").read_text(encoding="utf-8"))


def manifesto(raiz: Path | None = None) -> dict[str, Any]:
    return _manifesto(str(raiz or diretorio()))


def modelos(raiz: Path | None = None) -> dict[str, dict[str, Any]]:
    return manifesto(raiz)["modelos"]


def existe(mid: str) -> bool:
    return mid in modelos()


def conferir(raiz: Path | None = None) -> list[str]:
    """Arquivos ausentes ou com SHA-256 diferente do manifesto (lista vazia = tudo certo)."""
    raiz = raiz or diretorio()
    m = manifesto(raiz)
    erros = []
    itens = [(v["arquivo"], v["sha256"]) for v in m["modelos"].values()] + list((m.get("texturas") or {}).items())
    for rel, sha in itens:
        p = raiz / rel
        if not p.is_file():
            erros.append(f"falta {rel}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            erros.append(f"checksum diferente: {rel}")
    return erros
