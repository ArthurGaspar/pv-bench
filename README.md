# Recado bench

Um caderno de avaliação de compreensão de mensagens em português brasileiro informal: abreviações, pedidos indiretos, valores, datas e contas dentro de uma conversa.

**160 itens · 8 tarefas · 8 modelos × 3 execuções · correção por regra · respostas brutas publicadas**

[Explorar as rodadas](https://arthurgaspar.github.io/pv-bench/)

![Visão geral do Recado bench](docs/placar.png)

## Usar o caderno

- **Visão geral:** resultados por modelo e matriz de acerto ou formato. Cada marca abre o item correspondente.
- **Inspecionar:** busca por mensagem, ID, observação ou resposta; filtros por tarefa, modelo, erro, divergência e formato. O endereço preserva o recorte para compartilhar.
- **Exportar CSV:** baixa as respostas do recorte atual, com gabarito, texto original, valor extraído e tempo.
- **Conjunto e método:** exemplos com contexto, critérios de correção e registro das rodadas.

![Inspeção de um item e comparação das respostas](docs/respostas.png)

## Rodadas incluídas

Conjunto 1.1.0, rodado entre 26 e 28/11/2026. Cada modelo respondeu os 160 itens três vezes, em temperatura 0,7, com o raciocínio no mínimo que o provedor permite. Os locais rodaram via Ollama numa CPU comum; os de API, nos planos gratuitos do Google AI Studio e do Groq. Especificações em `lotes/artigo-local.json` e `lotes/artigo-api.json`.

| Modelo | Onde | Acerto (média) | Desvio entre execuções | IC 95% | Formato limpo | Tempo / item |
|---|---|---|---|---|---|---|
| gemma-4-31b-it | Google | 99,4% | 0,0 p.p. | 98–100% | 99% | 38,6 s |
| gemini-3.1-flash-lite | Google | 98,3% | 0,4 p.p. | 96–100% | 100% | 2,3 s |
| gpt-oss-120b | Groq | 96,2% | 1,1 p.p. | 93–99% | 100% | 0,4 s |
| qwen3.8-27b | Groq | 90,2% | 0,4 p.p. | 86–94% | 100% | 0,4 s |
| qwen2.5:7b | local | 67,3% | 1,8 p.p. | 60–74% | 100% | 4,9 s |
| gemma3:4b | local | 60,2% | 0,7 p.p. | 52–67% | 98% | 3,2 s |
| llama3.1:8b | local | 59,8% | 1,9 p.p. | 52–67% | 95% | 5,1 s |
| qwen3 (8B) | local | 57,3% | 0,4 p.p. | 50–65% | 99% | 5,8 s |

O desvio é o desvio-padrão dos acertos entre as três execuções. O IC 95% vem de bootstrap sobre os itens e mede a incerteza de o conjunto ser uma amostra finita. São fontes de incerteza diferentes.

O conjunto separa bem os modelos de API dos modelos locais pequenos, mas não os melhores entre si: os três primeiros têm intervalos sobrepostos. A diferença vem quase toda de quatro tarefas, em que os locais acertam bem menos: contagem (15% contra 92% nos de API), compromisso (35% contra 93%), data relativa (46% contra 92%) e valor (53% contra 96%). Em intenção e pedido indireto, os dois grupos ficam acima de 90%. Nenhum item ficou sem acerto em todas as execuções.

O item `pedido-08` tem um defeito de redação: pela situação, quem pediu o favor foi você, mas a mensagem de "alô" vem do colega, e o gabarito só faz sentido se a mensagem fosse sua. Os outros sete modelos marcam o gabarito; o Gemma 4 raciocina sobre a contradição até esgotar os tokens e devolve resposta vazia, que conta como erro. É o único erro dele. O item fica como está nesta versão para não invalidar as rodadas e será corrigido na próxima.

Esses achados descrevem as rodadas incluídas. Um item vale 0,625 ponto percentual.

## Executar

Python 3.12 e Node.js 22. Para execução local, instale o Ollama e baixe o modelo escolhido. A montagem do site e os testes não chamam modelos.

```powershell
python -m venv .venv
.venv/Scripts/Activate.ps1
# No Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# Opcional: gerar uma nova rodada com um modelo instalado
python -m bench.run --modelos ollama/qwen2.5:7b
# Três execuções em temperatura 0,7, para medir a variação
python -m bench.run --modelos ollama/qwen2.5:7b --execucoes 3 --temperatura 0.7

# Conferir e montar os resultados versionados
python -m pytest -q
python -m bench.build

cd web
npm ci
npm run dev
```

`python -m bench.run --tarefas valor contagem` limita a execução a essas tarefas. Rodadas parciais ficam fora do placar. Cada execução tem seu arquivo em `data/resultados/` (`modelo.json`, `modelo__e2.json`, ...), e rodar de novo a mesma execução substitui o arquivo.

Outros provedores podem ser usados pelo LiteLLM, passando o nome com `--modelos` e a chave no ambiente ou num `.env` na raiz (ignorado pelo git). Isso pode gerar cobrança do provedor; os planos gratuitos têm limite por minuto, que `--intervalo` respeita.

### Lotes, retomada e importação

```powershell
# Vários modelos, cada um com sua configuração (veja lotes/exemplo.json)
python -m bench.lote lotes/exemplo.json --so-validar
python -m bench.lote lotes/exemplo.json --pular-prontos
python -m bench.lote lotes/artigo-local.json --pular-prontos --apenas qwen3   # um modelo por vez

# Respostas geradas fora deste harness: JSON, JSONL ou o CSV exportado pelo site
python -m bench.importar respostas.jsonl --modelo provedor/modelo --so-validar
python -m bench.importar respostas.jsonl --modelo provedor/modelo
```

Cada resposta é gravada em `data/resultados/.parcial/` assim que chega. Se uma execução for interrompida, o mesmo comando retoma de onde parou e refaz só as chamadas que falharam no provedor (uma resposta vazia do próprio modelo conta como erro e não é refeita); `--do-zero` descarta o parcial. Falhas passageiras, como limite de pedidos, ganham até duas novas tentativas na hora. `--paralelo N` faz N chamadas simultâneas, útil em APIs remotas.

A importação recorrige tudo a partir do texto bruto e não aceita notas de fora; divergências aparecem como aviso. Item desconhecido, tarefa trocada, duplicata, campo com tipo errado ou prompts de outra versão do conjunto impedem a gravação, e nenhum arquivo é gravado se qualquer rodada do arquivo tiver erro. Resultado existente só é substituído com `--substituir`.

### Plugins de avaliador

Cada tipo de resposta tem um avaliador (`bench/avaliadores.py`): `extrair` tira o valor do texto, `conferir` compara com o gabarito e `validar_item` confere o gabarito ao carregar o conjunto. Um plugin registra avaliadores novos com `registrar_avaliador` e tarefas com `registrar_tarefa`. Ele é carregado por `--plugins modulo`, pela variável `RECADO_PLUGINS`, pelo entry point `recado_bench.avaliadores` ou pelo campo `plugins` do conjunto; este último é o que vale para o CI, que monta o site sem argumentos. Exemplo em `exemplos/plugin_hora.py`.

Para compilar o site: `cd web` e `npm run build`. O GitHub Actions testa o harness e publica o site a partir dos resultados versionados.

## Correção e integridade

**Versões.** `data/items.json` tem cabeçalho com `esquema`, `nome` e `versao`, e cada rodada nova grava o conjunto com que foi feita, incluindo a impressão: um hash dos prompts exatos enviados ao modelo. Uma rodada cuja impressão não bate com o conjunto atual é recusada na montagem e na importação. Gabarito e `pega` ficam fora do hash, porque as notas sempre são recalculadas; mudar mensagem, contexto ou template exige rodar de novo. Rodadas anteriores ao esquema não têm impressão e passam só pela conferência item a item. Os formatos estão descritos em `bench/esquema.py`.

**Acerto** compara o valor extraído com o gabarito. A extração tolera texto adicional. Respostas com vários campos precisam acertar todos; não há crédito parcial.

**Formato limpo** verifica o formato aceito pelo parser, separadamente do acerto. Espaços externos e cercas de Markdown são removidos antes da verificação. Uma resposta errada pode ter formato limpo.

O parser numérico aceita formatos brasileiros e ingleses: `1.500` é interpretado como 1500; `1,5`, como 1.5. Os detalhes da extração estão em `bench/grade.py`.

A montagem recalcula as notas a partir das respostas brutas, verifica a identidade e a tarefa de cada item e rejeita duplicatas de itens ou modelos. Apenas rodadas com cobertura exata do conjunto entram no site. Novas execuções preservam o texto completo retornado pelo modelo.

Os testes cobrem parsers, coerência dos gabaritos, distribuição das alternativas e integridade das rodadas publicadas.

**Segundo anotador.** `python -m bench.anotacao exportar` gera uma planilha cega, só com os prompts, e `concordancia` compara as respostas de uma pessoa com o gabarito usando os mesmos avaliadores. A anotação do conjunto 1.1.0 está em `data/anotacoes/`: concordância de 94% (151/160), com kappa de Cohen de 0,94 a 1,00 nas tarefas de rótulo fechado.

## Estrutura

```text
bench/tasks.py      prompts e tipos de resposta das oito tarefas
bench/grade.py      extração e comparação com o gabarito
bench/avaliadores.py interface e registro dos avaliadores, carga de plugins
bench/esquema.py    esquemas versionados do conjunto e das rodadas
bench/dataset.py    carregamento e validação dos itens
bench/run.py        execução via LiteLLM, paralelismo e retomada
bench/lote.py       execução em lote a partir de uma especificação
bench/importar.py   importação validada de resultados externos
bench/anotacao.py   planilha do segundo anotador e concordância
bench/build.py      validação das rodadas e geração do JSON do site
data/items.json     conjunto versionado
data/anotacoes/     anotação cega e relatório de concordância
lotes/              especificações de lote
exemplos/           plugin de exemplo
data/resultados/    rodadas incluídas no projeto
web/src/            interface React e estilos
tests/              testes do corretor, conjunto e publicação
```

Arquitetura, formatos de arquivo, regras do conjunto, operação e plugins estão descritos em [`docs/`](docs/README.md).

## Limites

- Mensagens sintéticas, sem amostragem representativa de conversas, regiões ou grupos sociais. Os 64 itens originais foram escritos à mão; os 96 da versão 1.1.0 foram escritos com auxílio de um modelo de linguagem e conferidos por anotação humana às cegas.
- Três execuções por modelo: o desvio entre execuções é uma estimativa grosseira.
- Os modelos de API ficam perto do teto; o conjunto não ordena com segurança os melhores modelos.
- Um item com defeito conhecido (`pedido-08`), descrito acima.
- Respostas curtas e verificáveis; o teste não avalia escrita, diálogo aberto ou toda a compreensão do português.
- O parser também pode falhar. Prompts, respostas brutas e valores extraídos permitem examinar a correção.
- Itens públicos podem aparecer em dados de treino futuros.
- Tempos sem controle de hardware; não são um ranking de velocidade.

Criado por [Arthur Gaspar](https://github.com/arthurgaspar).
