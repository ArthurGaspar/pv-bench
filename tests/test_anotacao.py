"""Segundo anotador: planilha cega e concordância. O cálculo vai para o artigo, então precisa estar certo."""

import csv
import json

import pytest

from bench import anotacao
from bench.avaliadores import AVALIADORES
from bench.dataset import carregar_conjunto
from bench.tasks import TASKS

CONJUNTO = carregar_conjunto()


def gabarito_texto(item):
    task = TASKS[item["task"]]
    return AVALIADORES[task.answer_type].gabarito_como_texto(item, task)


def preencher(caminho, resposta, delimitador=","):
    """Lê a planilha exportada e devolve o CSV com `resposta(item)` em cada linha."""
    por_id = {i["id"]: i for i in CONJUNTO.itens}
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.DictReader(f))
    for linha in linhas:
        linha["resposta"] = resposta(por_id[linha["id"]])
    with caminho.open("w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=anotacao.COLUNAS, delimiter=delimitador)
        escritor.writeheader()
        escritor.writerows(linhas)


class TestKappa:
    def test_concordancia_perfeita(self):
        assert anotacao.kappa([("a", "a"), ("b", "b")]) == 1

    def test_valor_conhecido(self):
        # 20 itens: 7 sim/sim, 5 não/não, 8 discordâncias (po = 0,6; pe = 0,5) -> kappa 0,2
        pares = [("s", "s")] * 7 + [("n", "n")] * 5 + [("s", "n")] * 3 + [("n", "s")] * 5
        assert anotacao.kappa(pares) == pytest.approx(0.2)

    def test_indefinido_quando_so_ha_uma_categoria(self):
        assert anotacao.kappa([("a", "a"), ("a", "a")]) is None
        assert anotacao.kappa([]) is None


class TestPlanilha:
    def test_exporta_cega_e_embaralhada(self, tmp_path):
        destino = tmp_path / "anot.csv"
        assert anotacao.exportar(CONJUNTO, destino) == len(CONJUNTO.itens)
        texto = destino.read_text(encoding="utf-8-sig")
        linhas = anotacao.ler_planilha(texto)
        assert [l["id"] for l in linhas] != [i["id"] for i in CONJUNTO.itens]
        assert sorted(l["id"] for l in linhas) == sorted(i["id"] for i in CONJUNTO.itens)
        assert all(l["resposta"] == "" for l in linhas)
        assert texto.splitlines()[0] == ",".join(anotacao.COLUNAS)
        assert not any(i["pega"] in texto for i in CONJUNTO.itens)

    def test_mesma_semente_mesma_ordem(self, tmp_path):
        anotacao.exportar(CONJUNTO, tmp_path / "a.csv")
        anotacao.exportar(CONJUNTO, tmp_path / "b.csv")
        assert (tmp_path / "a.csv").read_bytes() == (tmp_path / "b.csv").read_bytes()

    def test_nao_sobrescreve_anotacoes(self, tmp_path):
        destino = tmp_path / "anot.csv"
        anotacao.exportar(CONJUNTO, destino)
        with pytest.raises(FileExistsError):
            anotacao.exportar(CONJUNTO, destino)
        assert anotacao.main(["exportar", str(destino)]) == 2


class TestConcordancia:
    def test_gabarito_concorda_com_ele_mesmo(self, tmp_path):
        destino = tmp_path / "anot.csv"
        anotacao.exportar(CONJUNTO, destino)
        preencher(destino, gabarito_texto, delimitador=";")  # como o Excel em português salva
        rel = anotacao.concordancia(CONJUNTO, anotacao.ler_planilha(destino.read_text(encoding="utf-8-sig")))
        assert rel.concordancia == 1 and rel.anotados == len(CONJUNTO.itens)
        assert not rel.divergencias and not rel.pendentes
        kappas = {t.tarefa: t.kappa for t in rel.tarefas}
        assert kappas["intencao"] == pytest.approx(1) and kappas["pedido"] == pytest.approx(1)
        assert kappas["valor"] is None  # resposta aberta: só concordância bruta

    def test_divergencia_observacao_e_pendente(self):
        intencao = [i for i in CONJUNTO.itens if i["task"] == "intencao"]
        certo, errado, vazio = intencao[0], intencao[1], intencao[2]
        outro = next(r for r in TASKS["intencao"].rotulos if r != errado["gabarito"])
        linhas = [
            {"id": certo["id"], "resposta": f"acho que é {certo['gabarito']}", "observacao": ""},
            {"id": errado["id"], "resposta": outro, "observacao": "ambíguo"},
            {"id": vazio["id"], "resposta": "  ", "observacao": ""},
        ]
        rel = anotacao.concordancia(CONJUNTO, linhas)
        t = next(t for t in rel.tarefas if t.tarefa == "intencao")
        assert (t.anotados, t.concordam) == (2, 1)
        assert [d["id"] for d in rel.divergencias] == [errado["id"]]
        assert rel.observacoes[0]["observacao"] == "ambíguo"
        assert vazio["id"] in rel.pendentes and len(rel.pendentes) == len(CONJUNTO.itens) - 2

    def test_junta_os_erros(self):
        item = CONJUNTO.itens[0]
        linhas = [{"id": "nao-existe", "resposta": "x"}, {"id": item["id"], "resposta": "x"}, {"id": item["id"], "resposta": "y"}]
        with pytest.raises(ValueError) as e:
            anotacao.concordancia(CONJUNTO, linhas)
        assert "desconhecido" in str(e.value) and "repetido" in str(e.value)

    def test_falta_coluna(self):
        with pytest.raises(ValueError, match="resposta"):
            anotacao.ler_planilha("id,tarefa\nvalor-01,valor\n")

    def test_ignora_cabecalho_repetido_pelo_excel(self):
        linhas = anotacao.ler_planilha("﻿id;tarefa;resposta\nid;tarefa;resposta\nvalor-01;valor;1500\n".lstrip("﻿"))
        assert [l["id"] for l in linhas] == ["valor-01"]

    def test_relatorio_em_json(self, tmp_path):
        destino = tmp_path / "anot.csv"
        anotacao.exportar(CONJUNTO, destino)
        preencher(destino, gabarito_texto)
        saida = tmp_path / "rel.json"
        assert anotacao.main(["concordancia", str(destino), "--json", str(saida)]) == 0
        dados = json.loads(saida.read_text(encoding="utf-8"))
        assert dados["conjunto"]["versao"] == CONJUNTO.versao and dados["concordancia"] == 1
