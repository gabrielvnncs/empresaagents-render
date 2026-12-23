"""A fachada que o programa recebe em `import kit`: só funções da API (nenhum módulo, nenhum atributo interno)."""

from __future__ import annotations

from typing import Any

from . import nucleo


class KitPublico:
    """O kit de cena, visto pelo programa do Pincel (`import kit`)."""

    def __init__(self, video: nucleo.Video) -> None:
        self._v = video

    def video(self) -> nucleo.Video:
        """O vídeo deste trabalho (narração, duração, fichas e blueprints já carregados). Comece por aqui:
        `v = kit.video()`."""
        return self._v

    def na_palavra(self, palavra, n=1, fim=False) -> nucleo.Tempo:  # noqa: ANN001
        """Instante (s) em que a palavra é dita (texto ou índice; a n-ésima vez). fim=True: quando termina."""
        return self._v.na_palavra(palavra, n, fim)

    def entre_palavras(self, i, j) -> tuple[nucleo.Tempo, nucleo.Tempo]:  # noqa: ANN001
        """(início, fim) da palavra i até a palavra j (índices ou textos) — use em durante=..."""
        return self._v.entre_palavras(i, j)

    def palavras(self) -> list[tuple[int, str, float, float]]:
        """[(índice, texto, início, fim)] da narração inteira."""
        return self._v.palavras()

    def duracao(self) -> float:
        """Duração do vídeo em segundos."""
        return self._v.duracao

    @staticmethod
    def animacoes() -> list[str]:
        """Animações dos personagens (Personagem.animar)."""
        return list(nucleo.ANIMACOES)

    @staticmethod
    def animacoes_animal() -> list[str]:
        """Animações dos animais (Animal.animar)."""
        return list(nucleo.ANIMACOES_ANIMAL)

    @staticmethod
    def expressoes() -> list[str]:
        """Expressões do rosto (Personagem.expressao)."""
        return list(nucleo.EXPRESSOES)

    @staticmethod
    def cenarios() -> dict[str, list[str]]:
        """Cenários-base: {id: [âncoras]}."""
        return {k: list((c.get("ancoras") or {})) for k, c in nucleo.cenarios_base().items()}

    @staticmethod
    def pecas() -> list[str]:
        """Peças prontas (Kenney CC0) para v.peca(...)."""
        return sorted(nucleo.dimensoes())

    @staticmethod
    def planos() -> list[str]:
        """Tipos de plano de câmera."""
        return list(nucleo.PLANOS)

    @staticmethod
    def curvas() -> list[str]:
        """Curvas de velocidade dos movimentos."""
        from .mat import CURVAS

        return list(CURVAS)


def criar(video: nucleo.Video) -> KitPublico:
    return KitPublico(video)


def _publicos(obj: Any) -> list[str]:
    return [n for n in dir(obj) if not n.startswith("_")]
