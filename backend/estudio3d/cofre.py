"""E7.6.1: cifra simétrica (Fernet) do render em repositório PÚBLICO.

No repositório público de render tudo o que tem conteúdo do vídeo anda cifrado com a RENDER_CHAVE (a mesma no .env do
escritório e nos Secrets do repositório público):
- ida: `trabalhos/<id>/trabalho.enc` (o escritório cifra; o runner decifra para um arquivo local que nunca é enviado);
- volta: cada arquivo do artifact (MP4, PNG, resumos, fachos, anotações) vira `<nome>.enc` antes do upload.

Roda nos DOIS lados (escritório e runner) e não importa nada do resto do projeto: só `cryptography`.

    python -m estudio3d.cofre gerar                       # imprime UMA chave nova
    python -m estudio3d.cofre decifrar entrada.enc saida  # chave em RENDER_CHAVE (variável de ambiente)
    python -m estudio3d.cofre cifrar-pasta saida/         # cifra o que vai no artifact e apaga o resto

Nenhum comando imprime a chave nem o conteúdo (só contagens)."""

from __future__ import annotations

import base64
import binascii
import fnmatch
import os
import sys
from pathlib import Path

SUFIXO = ".enc"
VAI_NO_ARTIFACT = ("*.mp4", "*.png", "resumo_parte_*.json", "*_fachos.json", "*_anotacoes.json")
"""O que o runner devolve (cifrado). Todo o resto da pasta de saída (job3d.json, temporários) é apagado."""


class ErroCofre(RuntimeError):
    """Chave ausente, inválida ou que não abre o arquivo. A mensagem nunca contém a chave."""


def _fernet(chave: str | bytes | None):  # noqa: ANN202 - o tipo vem do cryptography (import tardio)
    if not chave:
        raise ErroCofre("RENDER_CHAVE não configurada")
    bruta = chave.strip().encode() if isinstance(chave, str) else bytes(chave).strip()
    try:
        if len(bruta) != 44 or len(base64.urlsafe_b64decode(bruta)) != 32:
            raise ValueError
    except (ValueError, binascii.Error):
        raise ErroCofre("RENDER_CHAVE inválida (precisa ser uma chave Fernet de 44 caracteres; gere com "
                        "scripts/gerar_chave_render.py)") from None
    from cryptography.fernet import Fernet

    return Fernet(bruta)


def chave_valida(chave: str | bytes | None) -> bool:
    try:
        _fernet(chave)
    except ErroCofre:
        return False
    return True


def gerar_chave() -> str:
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode()


def cifrar(dados: bytes, chave: str | bytes | None) -> bytes:
    return _fernet(chave).encrypt(dados)


def decifrar(dados: bytes, chave: str | bytes | None) -> bytes:
    from cryptography.fernet import InvalidToken

    f = _fernet(chave)
    try:
        return f.decrypt(dados)
    except InvalidToken:
        raise ErroCofre("a RENDER_CHAVE não abre o arquivo (chave diferente da que cifrou?)") from None


def cifrar_pasta(pasta: Path, chave: str | bytes | None) -> list[Path]:
    """Cifra os arquivos que vão no artifact (VAI_NO_ARTIFACT) e APAGA todos os outros arquivos da pasta: no fim só
    sobram `.enc`. Devolve os .enc criados."""
    f = _fernet(chave)
    feitos: list[Path] = []
    for p in sorted(pasta.rglob("*")):
        if not p.is_file() or p.name.endswith(SUFIXO):
            continue
        if p.parent == pasta and any(fnmatch.fnmatch(p.name, m) for m in VAI_NO_ARTIFACT):
            alvo = p.with_name(p.name + SUFIXO)
            alvo.write_bytes(f.encrypt(p.read_bytes()))
            feitos.append(alvo)
        p.unlink()
    return feitos


def main(argv: list[str] | None = None) -> int:
    a = list(argv if argv is not None else sys.argv[1:])
    if not a or a[0] in ("-h", "--help"):
        print(__doc__.split("\n\n")[-2] if __doc__ else "")
        return 0
    try:
        if a[0] == "gerar":
            print(gerar_chave())
            return 0
        chave = os.environ.get("RENDER_CHAVE", "")
        if a[0] == "decifrar" and len(a) == 3:
            Path(a[2]).write_bytes(decifrar(Path(a[1]).read_bytes(), chave))
            print("trabalho decifrado")
            return 0
        if a[0] == "cifrar-pasta" and len(a) == 2:
            pasta = Path(a[1])
            pasta.mkdir(parents=True, exist_ok=True)
            print(f"{len(cifrar_pasta(pasta, chave))} arquivo(s) cifrado(s) para o artifact")
            return 0
    except ErroCofre as e:
        print(f"cofre: {e}", file=sys.stderr)
        return 5
    print("uso: python -m estudio3d.cofre gerar | decifrar ENTRADA SAIDA | cifrar-pasta PASTA", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
