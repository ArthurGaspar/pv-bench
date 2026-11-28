"""Junta os resultados num JSON só, para o site ler.

    python -m bench.build

Offline: lê data/items.json e data/resultados/*.json, que são versionados, e
escreve web/public/data. É o passo que o CI roda, já que o CI não tem modelo.

Um modelo com várias execuções completas vira uma linha do placar com a média,
o desvio-padrão entre execuções e um intervalo de 95% por bootstrap sobre os
itens. As páginas de respostas mostram a execução 1, para ter uma resposta por
item e modelo; as outras ficam nos arquivos de data/resultados.
"""

import json
import random
import statistics
from collections import defaultdict
from datetime import datetime, timezone

from .dataset import RAIZ, carregar_conjunto
from .esquema import conferir_estrutura_rodada, conferir_rodada, falha_do_provedor, migrar_rodada
from .tasks import TASKS

RESULTADOS = RAIZ / "data" / "resultados"
SAIDA = RAIZ / "web" / "public" / "data"
REAMOSTRAS = 2000


def preparar_rodadas(rodadas: list[dict], itens: list[dict], conjunto: dict | None = None) -> list[dict]:
    vistas: set[tuple[str, int]] = set()
    completas = []
    for rodada in rodadas:
        rodada = migrar_rodada(rodada)
        chave = (rodada.get("modelo"), rodada.get("execucao", 1))
        if chave in vistas:
            raise ValueError(f"modelo repetido: {chave[0]}" + (f" (execução {chave[1]})" if chave[1] != 1 else ""))
        vistas.add(chave)
        respostas, faltando = conferir_rodada(rodada, itens, conjunto)
        if not faltando:
            completas.append({**rodada, "respostas": respostas})
    return completas


def intervalo_bootstrap(acertos_por_item: list[float], reamostras: int = REAMOSTRAS, semente: int = 0) -> tuple[float, float]:
    """IC de 95% da taxa de acerto, reamostrando itens. Semente fixa: o build é determinístico."""
    n = len(acertos_por_item)
    sorteio = random.Random(semente)
    medias = sorted(sum(sorteio.choices(acertos_por_item, k=n)) / n for _ in range(reamostras))
    return medias[int(0.025 * reamostras)], medias[int(0.975 * reamostras) - 1]


def avisos_vazias(por_modelo: dict[str, list[dict]]) -> list[str]:
    """Falhas do provedor contam como erro e derrubam a nota sem dizer nada do modelo; respostas vazias do modelo, não."""
    avisos = []
    for modelo, execucoes in por_modelo.items():
        execucoes = sorted(execucoes, key=lambda r: r["execucao"])
        falhas = [sum(1 for x in r["respostas"] if falha_do_provedor(x)) for r in execucoes]
        vazias = [sum(1 for x in r["respostas"] if not x["bruto"] and not falha_do_provedor(x)) for r in execucoes]
        if any(falhas):
            avisos.append(
                f"{modelo}: {sum(falhas)} falhas do provedor ({', '.join(map(str, falhas))} por execução), contadas como erro; "
                "rode o lote de novo com --pular-prontos para refazer só essas"
            )
        if any(vazias):
            avisos.append(f"{modelo}: {sum(vazias)} respostas vazias do próprio modelo ({', '.join(map(str, vazias))} por execução), contadas como erro")
    return avisos


def linha_placar(execucoes: list[dict]) -> dict:
    """Junta as execuções completas de um modelo numa linha do placar."""
    execucoes = sorted(execucoes, key=lambda r: r["execucao"])
    total = len(execucoes[0]["respostas"])
    acertos = [sum(x["acertou"] for x in r["respostas"]) for r in execucoes]
    formato = [sum(x["formato_ok"] for x in r["respostas"]) for r in execucoes]
    segundos = [r["segundos"] for r in execucoes]
    por_item: dict[str, list[bool]] = defaultdict(list)
    for r in execucoes:
        for x in r["respostas"]:
            por_item[x["id"]].append(x["acertou"])
    lo, hi = intervalo_bootstrap([sum(v) / len(v) for v in por_item.values()])
    media_segundos = None if None in segundos else statistics.fmean(segundos)
    return {
        "modelo": execucoes[0]["modelo"],
        "rodadoEm": max(r["rodadoEm"] for r in execucoes),
        "segundos": None if media_segundos is None else round(media_segundos, 1),
        "origem": execucoes[0]["origem"]["tipo"],
        "temperatura": (execucoes[0].get("config") or {}).get("temperatura"),
        "execucoes": len(execucoes),
        "acertos": round(statistics.fmean(acertos), 2),
        "acertosPorExecucao": acertos,
        "desvio": round(statistics.stdev(acertos), 2) if len(acertos) > 1 else None,
        "ic95": [round(lo, 4), round(hi, 4)],
        "total": total,
        "formatoOk": round(statistics.fmean(formato), 2),
        "segundosPorItem": None if media_segundos is None else round(media_segundos / max(1, total), 2),
    }


def ler_rodadas(arquivos) -> list[dict]:
    rodadas, erros = [], []
    for f in arquivos:
        try:
            rodada = migrar_rodada(json.loads(f.read_text(encoding="utf-8")))
        except ValueError as e:
            erros.append(f"{f.name}: {e}")
            continue
        erros += [f"{f.name}: {e}" for e in conferir_estrutura_rodada(rodada)]
        rodadas.append(rodada)
    if erros:
        raise ValueError("rodadas com estrutura inválida:\n  " + "\n  ".join(erros))
    return rodadas


def escrever(nome: str, dados) -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    caminho = SAIDA / nome
    caminho.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  {caminho.relative_to(RAIZ)} ({caminho.stat().st_size / 1024:.0f} KB)")


def main() -> None:
    conjunto = carregar_conjunto()
    itens = conjunto.itens
    arquivos = sorted(RESULTADOS.glob("*.json"))
    if not arquivos:
        raise SystemExit("Sem resultados em data/resultados; rode `python -m bench.run` primeiro.")
    completas = preparar_rodadas(ler_rodadas(arquivos), itens, conjunto.cabecalho())
    if not completas:
        raise SystemExit("Nenhuma rodada cobriu todos os itens; rode `python -m bench.run` sem --tarefas.")

    por_modelo: dict[str, list[dict]] = defaultdict(list)
    for r in completas:
        por_modelo[r["modelo"]].append(r)
    placar = [linha_placar(execucoes) for execucoes in por_modelo.values()]
    avisos = avisos_vazias(por_modelo)
    placar.sort(key=lambda p: (-p["acertos"], p["segundosPorItem"] is None, p["segundosPorItem"] or 0))

    # Uma resposta por item e modelo: a da menor execução completa (normalmente a 1).
    respostas = []
    for execucoes in por_modelo.values():
        r = min(execucoes, key=lambda r: r["execucao"])
        for resposta in r["respostas"]:
            respostas.append({"modelo": r["modelo"], "execucao": r["execucao"], **resposta})

    escrever(
        "benchmark.json",
        {
            "geradoEm": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "conjunto": conjunto.cabecalho(),
            "tarefas": [
                {"id": t.id, "titulo": t.titulo, "descricao": t.descricao, "tipo": t.answer_type, "rotulos": list(t.rotulos)}
                for t in TASKS.values()
            ],
            "itens": [
                {
                    "id": i["id"],
                    "task": i["task"],
                    "mensagem": i["mensagem"],
                    "contexto": {k: v for k, v in i["contexto"].items() if k != "diadasemana"},
                    "alternativas": i.get("alternativas"),
                    "gabarito": i["gabarito"],
                    "pega": i["pega"],
                    "prompt": TASKS[i["task"]].render(i),
                }
                for i in itens
            ],
            "placar": placar,
            "respostas": respostas,
        },
    )
    for p in placar:
        variacao = f" ± {p['desvio']:.1f} em {p['execucoes']} execuções" if p["desvio"] is not None else ""
        print(
            f"  {p['modelo']:28s} {p['acertos']:6.1f}/{p['total']} ({p['acertos'] / p['total']:.0%}){variacao}"
            f"  IC95 {p['ic95'][0]:.0%}-{p['ic95'][1]:.0%}  formato {p['formatoOk'] / p['total']:.0%}"
        )
    for aviso in avisos:
        print(f"  aviso: {aviso}")


if __name__ == "__main__":
    main()
