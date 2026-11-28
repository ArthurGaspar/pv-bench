export interface Tarefa {
  id: string;
  titulo: string;
  descricao: string;
  tipo: string;
  rotulos: string[];
}

export interface Item {
  id: string;
  task: string;
  mensagem: string;
  contexto: Record<string, string>;
  alternativas: Record<string, string> | null;
  gabarito: string | number | Record<string, string>;
  pega: string;
  prompt: string;
}

interface LinhaPlacar {
  modelo: string;
  rodadoEm: string;
  /** Média por execução. */
  segundos: number | null;
  origem: "local" | "importado";
  temperatura: number | null;
  execucoes: number;
  /** Média entre execuções; inteiro quando há uma só. */
  acertos: number;
  acertosPorExecucao: number[];
  /** Desvio-padrão dos acertos entre execuções; null com uma execução. */
  desvio: number | null;
  /** IC de 95% da taxa de acerto, por bootstrap sobre os itens. */
  ic95: [number, number];
  total: number;
  formatoOk: number;
  segundosPorItem: number | null;
}

export interface Resposta {
  modelo: string;
  /** As páginas mostram uma execução por modelo, normalmente a 1. */
  execucao: number;
  id: string;
  task: string;
  bruto: string;
  segundos: number | null;
  extraido: unknown;
  acertou: boolean;
  formato_ok: boolean;
  erro_formato: string | null;
}

export interface Benchmark {
  geradoEm: string;
  conjunto: { nome: string; versao: string; impressao: string };
  tarefas: Tarefa[];
  itens: Item[];
  placar: LinhaPlacar[];
  respostas: Resposta[];
}

let promessa: Promise<Benchmark> | null = null;

export function carregar(): Promise<Benchmark> {
  if (!promessa) {
    const url = `${import.meta.env.BASE_URL}data/benchmark.json`;
    promessa = fetch(url)
      .then((r) => {
        if (!r.ok)
          throw new Error(
            "Os resultados estão indisponíveis. Tente recarregar a página.",
          );
        return r.json();
      })
      .catch(() => {
        promessa = null;
        throw new Error(
          "Os resultados estão indisponíveis. Tente recarregar a página.",
        );
      });
  }
  return promessa;
}

export const nomeCurto = (modelo: string) => modelo.replace(/^[^/]+\//, "");

export const gabaritoTexto = (g: Item["gabarito"]) =>
  typeof g === "object" && g !== null
    ? Object.entries(g)
        .map(([k, v]) => `${k}: ${v}`)
        .join(" · ")
    : String(g);

export const segundosTexto = (s: number | null, casas = 1) =>
  s === null ? "-" : `${s.toFixed(casas).replace(".", ",")} s`;

export const pct = (parte: number, total: number) =>
  total ? `${Math.round((parte / total) * 100)}%` : "-";

export const decimal = (x: number, casas = 1) =>
  x.toFixed(casas).replace(".", ",");

/** "± 1,2 p.p." a partir do desvio em itens; vazio sem repetições. */
export const desvioTexto = (desvio: number | null, total: number) =>
  desvio === null || !total ? "" : `± ${decimal((desvio / total) * 100)} p.p.`;

export const repetido = (dados: Benchmark) =>
  dados.placar.some((p) => p.execucoes > 1);

export const CORES = [
  "var(--c-1)",
  "var(--c-2)",
  "#8566aa",
  "#9b741e",
  "#327fa2",
];

export function respostasPorItem(dados: Benchmark) {
  const indice = new Map<string, Resposta[]>();
  for (const r of dados.respostas)
    indice.set(r.id, [...(indice.get(r.id) ?? []), r]);
  return indice;
}

export function linkRespostas(params: Record<string, string>) {
  return `#/respostas?${new URLSearchParams(params)}`;
}

export function baixarCSV(itens: Item[], respostas: Resposta[]) {
  const campo = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const porId = new Map(itens.map((i) => [i.id, i]));
  const linhas: unknown[][] = [
    [
      "item",
      "tarefa",
      "mensagem",
      "gabarito",
      "modelo",
      "execucao",
      "resposta",
      "extraido",
      "acertou",
      "formato_ok",
      "segundos",
    ],
  ];
  for (const r of respostas) {
    const i = porId.get(r.id);
    if (i)
      linhas.push([
        i.id,
        i.task,
        i.mensagem,
        gabaritoTexto(i.gabarito),
        r.modelo,
        r.execucao,
        r.bruto,
        JSON.stringify(r.extraido),
        r.acertou,
        r.formato_ok,
        r.segundos,
      ]);
  }
  const url = URL.createObjectURL(
    new Blob(
      ["\ufeff", linhas.map((l) => l.map(campo).join(",")).join("\r\n")],
      { type: "text/csv;charset=utf-8" },
    ),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "recado-bench-respostas.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
