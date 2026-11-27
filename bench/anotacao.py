"""Segundo anotador: planilha cega e concordância com o gabarito.

    python -m bench.anotacao exportar data/anotacoes/fulano.csv
    python -m bench.anotacao concordancia data/anotacoes/fulano.csv [--json relatorio.json]

`exportar` escreve uma planilha com o prompt exato que o modelo recebe, sem
gabarito e sem `pega`, em ordem embaralhada (semente fixa) para que itens da
mesma tarefa não fiquem juntos. O anotador preenche `resposta` como se fosse o
modelo e pode deixar uma `observacao` quando achar o item ambíguo.

`concordancia` corrige cada resposta com o mesmo avaliador usado nos modelos.
A extração tolerante vale aqui também: "acho que é a C" conta como C. Assim a
concordância mede se um falante nativo chega ao gabarito, e não se ele obedece
o formato. Para as tarefas de rótulo fechado (`rotulo` e `alternativa`) também
sai o kappa de Cohen entre o anotador e o gabarito; nas de resposta aberta a
chance de acerto ao acaso é desprezível e o kappa coincidiria com a
concordância bruta, então só ela é reportada.

Respostas em branco contam como não anotadas e ficam fora do cálculo. O
relatório lista as divergências e as observações, que são o material da
adjudicação: corrigir o gabarito (não muda a impressão) ou reescrever o item
(muda, e exige refazer as rodadas).
"""

import argparse
import csv
import io
import json
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .avaliadores import obter
from .dataset import Conjunto, carregar_conjunto
from .grade import corrigir
from .tasks import TASKS

COLUNAS = ("id", "tarefa", "prompt", "resposta", "observacao")
CATEGORICOS = ("rotulo", "alternativa")
SEM_RESPOSTA = "<nenhuma reconhecível>"


def exportar(conjunto: Conjunto, destino: Path, semente: int = 7, substituir: bool = False) -> int:
    if destino.exists() and not substituir:
        raise FileExistsError(f"{destino} já existe; use --substituir para sobrescrever uma planilha que pode ter anotações")
    itens = list(conjunto.itens)
    random.Random(semente).shuffle(itens)
    destino.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig para o Excel abrir os acentos direito.
    with destino.open("w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(COLUNAS)
        for item in itens:
            escritor.writerow([item["id"], item["task"], TASKS[item["task"]].render(item), "", ""])
    return len(itens)


def ler_planilha(texto: str) -> list[dict]:
    """Lê o CSV, aceitando vírgula ou ponto e vírgula (o Excel em português salva com ';')."""
    primeira = texto.splitlines()[0] if texto else ""
    delimitador = ";" if primeira.count(";") > primeira.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    faltando = [c for c in ("id", "resposta") if c not in (leitor.fieldnames or [])]
    if faltando:
        raise ValueError(f"faltam as colunas {', '.join(faltando)}")
    # A importação do Excel às vezes trata o cabeçalho como dado e grava um segundo por cima.
    return [linha for linha in leitor if linha.get("id") != "id"]


def kappa(pares: list[tuple[str, str]]) -> float | None:
    """Kappa de Cohen entre duas listas de categorias. None quando o acaso já explica tudo."""
    if not pares:
        return None
    n = len(pares)
    observada = sum(a == b for a, b in pares) / n
    um, outro = Counter(a for a, _ in pares), Counter(b for _, b in pares)
    acaso = sum(um[c] * outro[c] for c in um) / (n * n)
    if acaso == 1:
        return None
    return (observada - acaso) / (1 - acaso)


@dataclass
class PorTarefa:
    tarefa: str
    total: int
    anotados: int = 0
    concordam: int = 0
    kappa: float | None = None

    @property
    def concordancia(self) -> float | None:
        return self.concordam / self.anotados if self.anotados else None


@dataclass
class Relatorio:
    tarefas: list[PorTarefa]
    divergencias: list[dict] = field(default_factory=list)
    observacoes: list[dict] = field(default_factory=list)
    pendentes: list[str] = field(default_factory=list)

    @property
    def anotados(self) -> int:
        return sum(t.anotados for t in self.tarefas)

    @property
    def concordancia(self) -> float | None:
        return sum(t.concordam for t in self.tarefas) / self.anotados if self.anotados else None

    def como_dict(self) -> dict:
        return {
            "anotados": self.anotados,
            "total": sum(t.total for t in self.tarefas),
            "concordancia": self.concordancia,
            "tarefas": [{**t.__dict__, "concordancia": t.concordancia} for t in self.tarefas],
            "divergencias": self.divergencias,
            "observacoes": self.observacoes,
            "pendentes": self.pendentes,
        }


def concordancia(conjunto: Conjunto, linhas: list[dict]) -> Relatorio:
    por_id = {i["id"]: i for i in conjunto.itens}
    erros: list[str] = []
    vistos: set[str] = set()
    for n, linha in enumerate(linhas, start=2):
        id_ = (linha.get("id") or "").strip()
        if id_ not in por_id:
            erros.append(f"linha {n}: item desconhecido {id_!r}")
        elif id_ in vistos:
            erros.append(f"linha {n}: item {id_} repetido")
        vistos.add(id_)
    if erros:
        raise ValueError("planilha inválida:\n  " + "\n  ".join(erros))

    respostas = {linha["id"].strip(): linha for linha in linhas}
    tarefas = {t: PorTarefa(t, sum(i["task"] == t for i in conjunto.itens)) for t in dict.fromkeys(i["task"] for i in conjunto.itens)}
    pares: dict[str, list[tuple[str, str]]] = {t: [] for t in tarefas}
    relatorio = Relatorio(list(tarefas.values()))

    for item in conjunto.itens:
        linha = respostas.get(item["id"])
        resposta = (linha.get("resposta") or "").strip() if linha else ""
        observacao = (linha.get("observacao") or "").strip() if linha else ""
        task = TASKS[item["task"]]
        gabarito = obter(task.answer_type).gabarito_como_texto(item, task)
        if observacao:
            relatorio.observacoes.append({"id": item["id"], "observacao": observacao, "resposta": resposta, "gabarito": gabarito})
        if not resposta:
            relatorio.pendentes.append(item["id"])
            continue
        nota = corrigir(item, resposta)
        t = tarefas[item["task"]]
        t.anotados += 1
        t.concordam += nota["acertou"]
        if task.answer_type in CATEGORICOS:
            extraido = SEM_RESPOSTA if nota["extraido"] is None else str(nota["extraido"])
            pares[item["task"]].append((extraido, str(item["gabarito"])))
        if not nota["acertou"]:
            relatorio.divergencias.append(
                {"id": item["id"], "resposta": resposta, "extraido": nota["extraido"], "gabarito": gabarito, "pega": item["pega"]}
            )

    for t in tarefas.values():
        if TASKS[t.tarefa].answer_type in CATEGORICOS:
            t.kappa = kappa(pares[t.tarefa])
    return relatorio


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.0%}"


def imprimir(rel: Relatorio) -> None:
    print(f"{'tarefa':16s} {'anotados':>9s} {'concord.':>9s} {'kappa':>6s}")
    for t in rel.tarefas:
        k = "—" if t.kappa is None else f"{t.kappa:.2f}"
        print(f"{t.tarefa:16s} {t.anotados:>4d}/{t.total:<4d} {_pct(t.concordancia):>9s} {k:>6s}")
    total = sum(t.total for t in rel.tarefas)
    print(f"{'total':16s} {rel.anotados:>4d}/{total:<4d} {_pct(rel.concordancia):>9s}")
    if rel.divergencias:
        print(f"\nDivergências ({len(rel.divergencias)}):")
        for d in rel.divergencias:
            print(f"  {d['id']}: anotador {d['resposta']!r}, gabarito {d['gabarito']!r}")
    if rel.observacoes:
        print(f"\nObservações do anotador ({len(rel.observacoes)}):")
        for o in rel.observacoes:
            print(f"  {o['id']}: {o['observacao']}")
    if rel.pendentes:
        print(f"\n{len(rel.pendentes)} itens sem resposta.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="comando", required=True)
    exp = sub.add_parser("exportar", help="escreve a planilha cega para o anotador")
    exp.add_argument("destino", type=Path)
    exp.add_argument("--semente", type=int, default=7, help="semente do embaralhamento (padrão: 7)")
    exp.add_argument("--substituir", action="store_true", help="sobrescreve a planilha se ela já existir")
    con = sub.add_parser("concordancia", help="compara a planilha preenchida com o gabarito")
    con.add_argument("planilha", type=Path)
    con.add_argument("--json", type=Path, help="grava o relatório completo neste arquivo")
    for p in (exp, con):
        p.add_argument("--plugins", nargs="*", default=[], help="módulos com avaliadores ou tarefas extras")
    args = parser.parse_args(argv)

    conjunto = carregar_conjunto(plugins=args.plugins)
    if args.comando == "exportar":
        try:
            n = exportar(conjunto, args.destino, args.semente, args.substituir)
        except FileExistsError as e:
            print(e, file=sys.stderr)
            return 2
        print(f"{args.destino}: {n} itens, conjunto {conjunto.versao}")
        return 0

    try:
        rel = concordancia(conjunto, ler_planilha(args.planilha.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as e:
        print(f"{args.planilha}: {e}", file=sys.stderr)
        return 2
    imprimir(rel)
    if args.json:
        dados = {"conjunto": conjunto.cabecalho(), "planilha": args.planilha.name, **rel.como_dict()}
        args.json.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n  gravado {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
