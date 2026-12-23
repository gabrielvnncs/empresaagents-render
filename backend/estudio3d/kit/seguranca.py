"""Execução SEGURA do programa do Pincel (código gerado por IA = não confiável).

Antes de executar (no ensaio do escritório e de novo no runner, dentro do Blender):
1. análise da AST com LISTA BRANCA:
   - só `import kit` / `from kit import ...` (nenhum outro módulo);
   - só os nós de sintaxe de um roteiro simples (atribuição, if, for, while, funções, listas, dicionários, contas);
     nada de class, try/with, global/nonlocal, async, yield, lambda com default mutável etc.;
   - NOMES proibidos: open, eval, exec, compile, __import__, globals, locals, vars, getattr, setattr, delattr, input,
     breakpoint, type, super, object, memoryview, help, exit, quit, os, sys, subprocess, socket, builtins…;
   - nenhum nome, atributo ou texto com "__"; nenhum atributo começando com "_";
   - ATRIBUTOS só da lista branca (a API pública do kit + poucos métodos de lista/dicionário/texto): fecha as
     escadas clássicas (gi_frame, f_globals, tb_frame, format…);
   - potências e repetições de lista com números grandes são recusadas (bomba de memória).
2. execução com builtins mínimos, limite de TEMPO e de OPERAÇÕES (linhas executadas do programa) — laços sem fim
   param com erro claro.

No runner, além disso, o passo que roda o Blender não tem o secret no ambiente (ver publico/render.yml)."""

from __future__ import annotations

import ast
import sys
import time
import traceback
from typing import Any

from .tempo import ErroKit

ARQUIVO = "<programa>"
LIMITE_S = 20.0
LIMITE_OPS = 2_000_000
LIMITE_TAMANHO = 60_000
"""Caracteres do programa."""

NOMES_PROIBIDOS = frozenset({
    "open", "eval", "exec", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "hasattr", "input", "breakpoint", "type", "super", "object", "memoryview", "help", "exit", "quit", "dir", "id",
    "classmethod", "staticmethod", "property", "bytearray", "bytes", "os", "sys", "subprocess", "socket", "builtins",
    "importlib", "shutil", "pathlib", "ctypes", "pickle", "marshal", "signal", "threading", "multiprocessing", "bpy",
    "mathutils", "requests", "urllib", "http", "asyncio", "inspect", "gc", "code", "codecs", "io", "tempfile",
    "__builtins__", "__loader__", "__spec__", "license", "credits", "copyright", "iter", "next", "aiter", "anext",
})
BUILTINS_OK = {
    "range": range, "len": len, "min": min, "max": max, "abs": abs, "round": round, "int": int, "float": float,
    "str": str, "bool": bool, "list": list, "dict": dict, "tuple": tuple, "set": set, "enumerate": enumerate,
    "zip": zip, "sorted": sorted, "reversed": reversed, "sum": sum, "any": any, "all": all, "divmod": divmod,
    "isinstance": isinstance, "map": map, "filter": filter, "True": True, "False": False, "None": None,
    "ValueError": ValueError,
}
METODOS_COMUNS = frozenset({
    "append", "extend", "insert", "pop", "remove", "clear", "copy", "count", "index", "reverse", "sort", "get",
    "items", "keys", "values", "update", "setdefault", "upper", "lower", "strip", "lstrip", "rstrip", "split", "join",
    "replace", "startswith", "endswith", "title", "capitalize", "real", "imag", "is_integer",
})
NOS_OK = (
    ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Name, ast.Load, ast.Store, ast.Del,
    ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
    ast.If, ast.For, ast.While, ast.Break, ast.Continue, ast.Pass, ast.Call, ast.keyword, ast.Attribute, ast.Subscript,
    ast.Slice, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Lambda, ast.ListComp, ast.DictComp,
    ast.SetComp, ast.GeneratorExp, ast.comprehension, ast.JoinedStr, ast.FormattedValue, ast.Import, ast.ImportFrom,
    ast.alias, ast.Starred, ast.Assert, ast.Delete,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot,
)


def _atributos_api() -> frozenset[str]:
    """Nomes públicos da API do kit (métodos e propriedades) — a única coisa que o programa pode acessar com '.'."""
    from . import nucleo
    from .publico import KitPublico

    nomes: set[str] = set(METODOS_COMUNS)
    for cls in (KitPublico, nucleo.Video, nucleo.Coisa, nucleo.Personagem, nucleo.Animal, nucleo.Ancora):
        nomes |= {n for n in dir(cls) if not n.startswith("_")}
    proibidos = {"ents", "planos", "telas", "fichas", "blueprints", "narracao", "avisos", "mundo", "chao", "luzes",
                 "ancoras", "camera", "planos_resolvidos", "cenario_id"}
    return frozenset(nomes - proibidos)


class Problema(Exception):
    pass


def verificar(codigo: str) -> list[str]:
    """Problemas de segurança do programa (lista vazia = pode executar). Cada item cita a linha."""
    if not isinstance(codigo, str):
        return ["o programa precisa ser texto"]
    if len(codigo) > LIMITE_TAMANHO:
        return [f"programa grande demais ({len(codigo)} caracteres; máximo {LIMITE_TAMANHO})"]
    try:
        arvore = ast.parse(codigo, ARQUIVO, "exec")
    except SyntaxError as e:
        return [f"linha {e.lineno}: erro de sintaxe: {e.msg}"]
    attrs = _atributos_api()
    probs: list[str] = []

    def p(no: ast.AST, msg: str) -> None:
        probs.append(f"linha {getattr(no, 'lineno', '?')}: {msg}")

    for no in ast.walk(arvore):
        if not isinstance(no, NOS_OK):
            p(no, f"'{type(no).__name__}' não é permitido no programa (só roteiro simples com o kit)")
            continue
        if isinstance(no, ast.Import):
            for a in no.names:
                if a.name != "kit":
                    p(no, f"import '{a.name}' proibido (só 'import kit')")
        elif isinstance(no, ast.ImportFrom):
            if no.module != "kit" or no.level:
                p(no, f"import de '{no.module}' proibido (só 'from kit import ...')")
            for a in no.names:
                if a.name == "*" or a.name.startswith("_"):
                    p(no, "use 'import kit' ou importe nomes públicos do kit")
        elif isinstance(no, ast.Name):
            if no.id in NOMES_PROIBIDOS or "__" in no.id:
                p(no, f"'{no.id}' é proibido no programa")
        elif isinstance(no, ast.Attribute):
            if no.attr.startswith("_") or no.attr not in attrs:
                p(no, f"atributo '.{no.attr}' não é da API do kit")
        elif isinstance(no, ast.Constant) and isinstance(no.value, str) and "__" in no.value:
            p(no, "texto com '__' é proibido")
        elif isinstance(no, ast.Constant) and isinstance(no.value, bytes):
            p(no, "bytes são proibidos")
        elif isinstance(no, (ast.FunctionDef, ast.Lambda)):
            nome = getattr(no, "name", "lambda")
            if "__" in nome or nome in NOMES_PROIBIDOS:
                p(no, f"nome de função '{nome}' proibido")
            if isinstance(no, ast.FunctionDef) and no.decorator_list:
                p(no, "decoradores são proibidos")
        elif isinstance(no, ast.arg):
            if "__" in no.arg or no.arg in NOMES_PROIBIDOS:
                p(no, f"parâmetro '{no.arg}' proibido")
        elif isinstance(no, ast.keyword):
            if no.arg is None:
                p(no, "'**dicionário' em chamada é proibido")
            elif "__" in no.arg:
                p(no, f"argumento '{no.arg}' proibido")
        elif isinstance(no, ast.BinOp) and isinstance(no.op, ast.Pow):
            if not (isinstance(no.right, ast.Constant) and isinstance(no.right.value, (int, float))
                    and abs(no.right.value) <= 6):
                p(no, "potência só com expoente numérico pequeno (≤ 6)")
        elif isinstance(no, ast.BinOp) and isinstance(no.op, ast.Mult):
            for lado, outro in ((no.left, no.right), (no.right, no.left)):
                if isinstance(lado, (ast.List, ast.Tuple, ast.ListComp)) or (
                        isinstance(lado, ast.Constant) and isinstance(lado.value, str)):
                    if not (isinstance(outro, ast.Constant) and isinstance(outro.value, int) and outro.value <= 1000):
                        p(no, "repetição de lista/texto só por número pequeno (≤ 1000)")
        elif isinstance(no, ast.JoinedStr):
            for v in no.values:
                if isinstance(v, ast.FormattedValue) and v.format_spec is not None:
                    for s in ast.walk(v.format_spec):
                        if isinstance(s, ast.FormattedValue):
                            p(no, "formato aninhado em f-string é proibido")
    return probs


class Estouro(BaseException):
    """Limite de tempo/operações (BaseException: um 'except Exception' do programa não segura — e try nem é
    permitido)."""


def _importador(kit_publico: Any):  # noqa: ANN202
    def importar(nome, globais=None, locais=None, lista=(), nivel=0):  # noqa: ANN001, ANN202, ARG001
        if nome == "kit" and not nivel:
            return kit_publico
        raise ImportError(f"import '{nome}' proibido (só 'import kit')")

    return importar


def executar(codigo: str, kit_publico: Any, *, limite_s: float = LIMITE_S, limite_ops: int = LIMITE_OPS) -> dict[str, Any]:
    """Verifica e executa o programa. Devolve {'ok', 'erro', 'linha', 'saida', 'ops', 'segundos'} — nunca levanta
    (a não ser KeyboardInterrupt)."""
    t0 = time.monotonic()
    probs = verificar(codigo)
    if probs:
        return {"ok": False, "erro": "programa recusado pela análise de segurança", "problemas": probs, "linha": None,
                "saida": [], "ops": 0, "segundos": 0.0}
    saida: list[str] = []

    def imprimir(*a, **_k) -> None:  # noqa: ANN002, ANN003
        if len(saida) < 200:
            saida.append(" ".join(str(x) for x in a)[:300])

    builtins = dict(BUILTINS_OK)
    builtins["print"] = imprimir
    builtins["__import__"] = _importador(kit_publico)
    globais: dict[str, Any] = {"__builtins__": builtins, "__name__": "programa"}
    cont = [0]
    fim = t0 + limite_s

    def rastro(frame, evento, arg):  # noqa: ANN001, ANN202, ARG001
        if frame.f_code.co_filename != ARQUIVO:
            return None
        if evento == "line":
            cont[0] += 1
            if cont[0] > limite_ops:
                raise Estouro(f"o programa passou de {limite_ops} operações (laço sem fim?)")
            if cont[0] % 256 == 0 and time.monotonic() > fim:
                raise Estouro(f"o programa passou de {limite_s:.0f} s")
        return rastro

    codigo_obj = compile(ast.parse(codigo, ARQUIVO, "exec"), ARQUIVO, "exec")
    antigo = sys.gettrace()
    erro = linha = None
    try:
        sys.settrace(rastro)
        exec(codigo_obj, globais)  # noqa: S102 - verificado pela lista branca acima, builtins mínimos
    except Estouro as e:
        erro = str(e)
        linha = _linha(e)
    except ErroKit as e:
        erro = str(e)
        linha = _linha(e)
    except RecursionError as e:
        erro = "recursão demais"
        linha = _linha(e)
    except Exception as e:  # noqa: BLE001
        erro = f"{type(e).__name__}: {e}"[:400]
        linha = _linha(e)
    finally:
        sys.settrace(antigo)
    if erro and linha:
        erro = f"linha {linha}: {erro}"
    return {"ok": erro is None, "erro": erro, "linha": linha, "saida": saida, "ops": cont[0],
            "segundos": round(time.monotonic() - t0, 3), "problemas": []}


def _linha(e: BaseException) -> int | None:
    linha = None
    for fr in traceback.extract_tb(e.__traceback__):
        if fr.filename == ARQUIVO:
            linha = fr.lineno
    return linha
