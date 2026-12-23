"""E7.7a.2 — KIT DE CENA: o Pincel ESCREVE UM PROGRAMA por vídeo usando esta API pequena. O kit garante o estilo
(mundo 3D de dia, bonecos CC0 com rosto, efeitos de explicação, câmera por planos); o programa dá a liberdade.

- `nucleo`: grafo de cena + linha do tempo + avaliador (Python puro);
- `camera`: planos → posição/mira/lente; projeção na tela;
- `seguranca`: lista branca da AST e execução com limites (o programa é código de IA: não confiável);
- `ensaio`: roda o programa em segundos SEM Blender e mede (palavra sem imagem nova, plano repetido, alvo fora do
  quadro, tapado, tela vazia, duração, legibilidade);
- `publico`: a fachada que o programa recebe em `import kit`;
- `doc`: gera o KIT.md (vai no prompt do Pincel) a partir das docstrings.

Dentro do Blender (runner) a pasta `kit/` é importada como pacote `kit` pelo blender/kit_blender.py; no escritório,
como `estudio3d.kit`. Nada aqui importa pydantic nem bpy."""

from __future__ import annotations

from typing import Any

from .nucleo import VERSAO_KIT, Video
from .tempo import ErroKit, Narracao

__all__ = ["VERSAO_KIT", "Video", "ErroKit", "Narracao", "rodar", "video_do_trabalho"]


def video_do_trabalho(cena: dict[str, Any]) -> Video:
    """O Video vazio de um trabalho do tipo 'programa' (narração, fps, duração, fichas e blueprints)."""
    return Video(cena.get("narracao") or [], fps=int(cena.get("fps") or 15), duracao=cena.get("duracao"),
                 fichas=cena.get("fichas") or {}, blueprints=cena.get("blueprints") or {})


def rodar(programa: str, cena: dict[str, Any], **limites: Any) -> tuple[Video, dict[str, Any]]:
    """Executa o programa (seguro) num Video novo. Devolve (video, resultado da execução)."""
    from .publico import criar
    from .seguranca import executar

    v = video_do_trabalho(cena)
    r = executar(programa, criar(v), **limites)
    v._congelado = True
    if r.get("ok"):
        from .nucleo import encaixar_telas

        encaixar_telas(v.telas)  # E7.10.3: o programa terminou: as caixas por instante podem ficar em cache
    if r.get("ok"):
        from .vida import resolver_movimentos, resolver_vida

        resolver_movimentos(v)  # E7.10.4: movimento="auto" → um movimento leve por plano
        resolver_vida(v)
    if r.get("ok") and cena.get("cameras"):  # E7.10.3: as câmeras da busca (as mesmas em todo lugar)
        v.aplicar_cameras(cena["cameras"])
    if r.get("ok"):
        from .cameras import parede_da_frente

        parede_da_frente(v)  # E7.10.4: câmera dentro do cômodo → o lado aberto (-Y) fecha nesses planos
    return v, r
