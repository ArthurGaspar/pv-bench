"""Integridade das rodadas publicadas, independente dos escores salvos."""

from copy import deepcopy

import pytest

from bench.build import avisos_vazias, intervalo_bootstrap, linha_placar, preparar_rodadas


ITENS = [
    {"id": "valor-01", "task": "valor", "gabarito": 80},
    {"id": "valor-02", "task": "valor", "gabarito": 20},
]


def rodada():
    return {"modelo": "teste", "respostas": [
        {"id": "valor-01", "task": "valor", "bruto": "80", "acertou": False},
        {"id": "valor-02", "task": "valor", "bruto": "999", "acertou": True},
    ]}


def test_recalcula_notas_a_partir_do_texto():
    original = rodada()
    copia = deepcopy(original)
    respostas = preparar_rodadas([original], ITENS)[0]["respostas"]
    assert [r["acertou"] for r in respostas] == [True, False]
    assert all(r["formato_ok"] for r in respostas)
    assert original == copia


def test_exclui_rodada_parcial():
    r = rodada()
    r["respostas"].pop()
    assert preparar_rodadas([r], ITENS) == []


def test_rejeita_duplicata_com_contagem_de_rodada_completa():
    r = rodada()
    r["respostas"][1] = r["respostas"][0].copy()
    with pytest.raises(ValueError, match="item repetido"):
        preparar_rodadas([r], ITENS)


@pytest.mark.parametrize("campo,valor,erro", [
    ("id", "inexistente", "item desconhecido"),
    ("task", "contagem", "tarefa inconsistente"),
])
def test_rejeita_resposta_incompativel(campo, valor, erro):
    r = rodada()
    r["respostas"][0][campo] = valor
    with pytest.raises(ValueError, match=erro):
        preparar_rodadas([r], ITENS)


def test_rejeita_modelo_repetido():
    with pytest.raises(ValueError, match="modelo repetido"):
        preparar_rodadas([rodada(), rodada()], ITENS)


def test_preserva_erro_do_provedor_sem_contar_acerto():
    r = rodada()
    r["respostas"][0].update(bruto="", erro_formato="TimeoutError: indisponível")
    resposta = preparar_rodadas([r], ITENS)[0]["respostas"][0]
    assert resposta["erro_formato"] == "TimeoutError: indisponível"
    assert not resposta["acertou"] and not resposta["formato_ok"]


def execucao(n, brutos):
    return {"modelo": "teste", "execucao": n, "rodadoEm": f"2026-11-0{n}T00:00:00+00:00", "segundos": 2.0,
            "origem": {"tipo": "local"}, "config": {"temperatura": 0.7},
            "respostas": [{"id": i["id"], "task": "valor", "bruto": b} for i, b in zip(ITENS, brutos)]}


def test_mesmo_modelo_em_execucoes_diferentes_e_aceito():
    completas = preparar_rodadas([execucao(1, ["80", "20"]), execucao(2, ["80", "0"])], ITENS)
    assert len(completas) == 2
    with pytest.raises(ValueError, match="execução 2"):
        preparar_rodadas([execucao(2, ["80", "20"]), execucao(2, ["80", "20"])], ITENS)


def test_placar_junta_execucoes():
    completas = preparar_rodadas([execucao(1, ["80", "20"]), execucao(2, ["80", "0"]), execucao(3, ["0", "0"])], ITENS)
    p = linha_placar(completas)
    assert p["execucoes"] == 3 and p["acertosPorExecucao"] == [2, 1, 0]
    assert p["acertos"] == 1 and p["desvio"] == 1 and p["total"] == 2
    assert p["rodadoEm"].startswith("2026-11-03") and p["temperatura"] == 0.7
    assert 0 <= p["ic95"][0] <= 0.5 <= p["ic95"][1] <= 1


def test_uma_execucao_nao_tem_desvio():
    p = linha_placar(preparar_rodadas([execucao(1, ["80", "20"])], ITENS))
    assert p["desvio"] is None and p["acertos"] == 2 and p["ic95"] == [1, 1]


def test_bootstrap_deterministico_e_ordenado():
    dados = [1, 0, 1, 1, 0, 0.5] * 10
    assert intervalo_bootstrap(dados) == intervalo_bootstrap(dados)
    lo, hi = intervalo_bootstrap(dados)
    assert lo < sum(dados) / len(dados) < hi


def test_avisa_falhas_e_respostas_vazias_separadamente():
    falhou = execucao(1, ["80", ""])
    falhou["respostas"][1]["erro_formato"] = "ServiceUnavailableError: 503"
    completas = preparar_rodadas([falhou, execucao(2, ["", "20"])], ITENS)
    falha, vazia = avisos_vazias({"teste": completas})
    assert "1 falhas do provedor (1, 0 por execução)" in falha and "--pular-prontos" in falha
    assert "1 respostas vazias do próprio modelo (0, 1 por execução)" in vazia and "--pular-prontos" not in vazia
    assert avisos_vazias({"teste": preparar_rodadas([execucao(1, ["80", "20"])], ITENS)}) == []
