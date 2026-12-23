"""Tempo preso à narração: os timestamps de cada palavra (vindos da Voz) e as funções que o programa usa para agendar
tudo pela fala (`na_palavra`, `entre_palavras`, `apos`)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


class ErroKit(Exception):
    """Erro no uso do kit (vai para o Pincel com a linha do programa)."""


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


class Palavra:
    __slots__ = ("indice", "texto", "ini", "fim")

    def __init__(self, indice: int, texto: str, ini: float, fim: float) -> None:
        self.indice = indice
        self.texto = texto
        self.ini = float(ini)
        self.fim = max(float(fim), float(ini) + 0.05)

    def __repr__(self) -> str:
        return f"Palavra({self.indice}, {self.texto!r}, {self.ini:.2f}–{self.fim:.2f})"


class Narracao:
    """Lista de palavras com tempos (s). Aceita [{texto|palavra|p, ini, fim}] ou só textos (tempos estimados a
    2,6 palavras/s, para o ensaio antes da Voz)."""

    def __init__(self, palavras: list[Any] | None = None, duracao: float | None = None) -> None:
        self.palavras: list[Palavra] = []
        t = 0.0
        for i, p in enumerate(palavras or []):
            if isinstance(p, dict):
                texto = str(p.get("texto") or p.get("palavra") or p.get("p") or "")
                ini = float(p.get("ini", t))
                fim = float(p.get("fim", ini + 0.38))
            else:
                texto, ini, fim = str(p), t, t + 0.38
            self.palavras.append(Palavra(i, texto, ini, fim))
            t = fim
        fim_fala = self.palavras[-1].fim if self.palavras else 0.0
        self.duracao = float(duracao) if duracao else round(fim_fala + 0.6, 2) if self.palavras else 0.0

    @classmethod
    def de(cls, d: dict[str, Any] | list[Any] | None) -> Narracao:
        if isinstance(d, Narracao):
            return d
        if isinstance(d, dict):
            return cls(d.get("palavras") or [], d.get("duracao"))
        return cls(list(d or []))

    def __len__(self) -> int:
        return len(self.palavras)

    def achar(self, palavra: str | int, n: int = 1) -> Palavra:
        if isinstance(palavra, int) and not isinstance(palavra, bool):
            if not 0 <= palavra < len(self.palavras):
                raise ErroKit(f"a narração tem {len(self.palavras)} palavras (índices 0 a {len(self.palavras) - 1}); "
                              f"não existe a palavra {palavra}")
            return self.palavras[palavra]
        alvo = normalizar(palavra)
        achadas = [p for p in self.palavras if normalizar(p.texto) == alvo]
        if not achadas:  # aceita prefixo ("puls" acha "pulsos")
            achadas = [p for p in self.palavras if alvo and normalizar(p.texto).startswith(alvo)]
        if not achadas:
            raise ErroKit(f"a palavra '{palavra}' não está na narração")
        if n < 1 or n > len(achadas):
            raise ErroKit(f"a palavra '{palavra}' aparece {len(achadas)} vez(es) na narração; pedida a {n}ª")
        return achadas[n - 1]
