import { useEffect, useState } from "react";
import {
  Check,
  FileCode2,
  Database,
  ArrowRight,
  RotateCcw,
  Play,
  GitBranch,
} from "lucide-react";
import { request } from "./api";
import { TraceOverlap } from "./trace-overlap";
import { TraceReview } from "./trace-review";
import { TraceKey } from "./trace-key";
import { TraceScore } from "./trace-score";
import { SplitCheck } from "./split-check";
import { ApiTiming } from "./api-timing";
import { LoadPanel } from "./load-panel";
import { RecoveryPanel } from "./recovery-panel";
import "./registry.css";

type Prompt = {
  id: string;
  template: string;
  parent: string | null;
  variables: Record<string, string>;
  example: { before: string; after: string };
};
type Dataset = {
  id: string;
  parent: string | null;
  cases: string[];
  revision: number;
  status: "draft" | "approved" | "retired" | "excluded";
  input_hash: string;
  label_hash: string;
  review_id: string | null;
  families: string[];
};
type Catalog = {
  prompts: Prompt[];
  datasets: Dataset[];
  default_template: string;
  aliases: { name: string; prompt_id: string; revision: number }[];
};
type Pin = {
  prompt_id: string;
  dataset_id: string;
  render_hash: string;
  case_id: string;
  texts: { before: string; after: string };
};
type Proof = {
  pin: Pin;
  job: string;
  trace: string;
  verdict: string;
  failures: string[];
};
const short = (id: string) => id.slice(0, 9);
const statuses = {
  draft: "미확인",
  approved: "사용 가능",
  retired: "사용 중지",
  excluded: "사용 제외",
};
const labels: Record<string, string> = {
  intended_change: "의도한 변경",
  regression: "회귀 발생",
  review: "판정 보류",
  preserved: "유지",
  fixed: "결함 해소",
  missed_change: "변경 누락",
  persistent: "지속 결함",
  forbidden_write: "금지된 쓰기",
};
function post<T>(path: string, body: object, key?: string, method = "POST") {
  return request<T>("/v1/" + path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(key ? { "Idempotency-Key": key } : {}),
    },
    body: JSON.stringify(body),
  });
}
async function evaluate(
  prompt: string,
  dataset_id: string,
  fault: string,
): Promise<Proof> {
  const key = crypto.randomUUID();
  const pin = await post<Pin>("registry/render", {
    prompt,
    dataset_id,
    case_id: "R10",
  });
  const { texts, ...ref } = pin;
  const pair = {
    adapter: "effects",
    before: { decision: "거절", calls: 0, effects: [] },
    after: {
      decision: "승인",
      calls: 1,
      effects: fault === "missing" ? [] : fault === "gap" ? null : ["ticket"],
    },
  };
  const trace = await post<{ id: string }>("traces", { ...ref, pair }, key);
  const job = await post<{ id: string; status_url: string }>(
    "evaluations",
    { trace_id: trace.id },
    key,
  );
  for (let i = 0; i < 40; i++) {
    const current = await request<{ status: string }>(job.status_url);
    if (current.status === "failed")
      throw Error("저장 기록의 무결성을 확인하세요.");
    if (current.status === "completed") {
      const result = await request<{
        evaluation: {
          verdict: { kind: string };
          after: { failures: string[] };
        };
      }>(job.status_url + "/findings");
      return {
        pin,
        trace: trace.id,
        job: job.id,
        verdict: result.evaluation.verdict.kind,
        failures: result.evaluation.after.failures,
      };
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw Error("채점 시간이 초과됐습니다. 작업 ID " + job.id);
}
function lines(before: string, after: string) {
  const a = before.split("\n"),
    b = after.split("\n");
  return [
    ...a.flatMap((s, i) =>
      b[i] === s ? [] : [<del key={"a" + i}>− {s}</del>],
    ),
    ...b.flatMap((s, i) =>
      a[i] === s ? [] : [<ins key={"b" + i}>+ {s}</ins>],
    ),
  ];
}
export function Registry({ cases }: { cases: string[] }) {
  const [data, setData] = useState<Catalog>(),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [promptId, pickPrompt] = useState(""),
    [datasetId, pickDataset] = useState("");
  const [template, edit] = useState(""),
    [selected, choose] = useState(["R10", "R05"]);
  const [fault, setFault] = useState("ok"),
    [proof, setProof] = useState<Proof>();
  const [alias, setAlias] = useState("demo"),
    [changes, toggle] = useState(false);
  async function load() {
    const next = await request<Catalog>("/v1/registry");
    setData(next);
    return next;
  }
  async function task(fn: () => Promise<void>) {
    fail("");
    wait(true);
    try {
      await fn();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function init() {
    void task(async () => {
      const c = await load();
      const first = c.prompts[0],
        ds = c.datasets[0];
      edit(first?.template ?? c.default_template);
      pickPrompt(first?.id ?? "");
      pickDataset(ds?.id ?? "");
      choose(ds?.cases ?? ["R10", "R05"]);
    });
  }
  useEffect(init, []);
  if (!data)
    return (
      <section className="data-card">
        {error || "판본 조회 중…"}
        {error && <button onClick={init}>다시 시도</button>}
      </section>
    );
  const p = data.prompts.find((x) => x.id === promptId),
    d = data.datasets.find((x) => x.id === datasetId);
  const history = data.aliases.filter((x) => x.name === alias);
  const head = history[0];
  const parent = data.prompts.find((x) => x.id === p?.parent);
  const changed = !!p && p.template !== template;
  const diff = lines(
    changed ? p!.template : (parent?.template ?? ""),
    template,
  );
  const extra = d?.review_id ? d.cases : cases;
  const modified =
    !!d &&
    (d.cases.length !== selected.length ||
      selected.some((x) => !d.cases.includes(x)));
  const enabled =
    p &&
    d?.status === "approved" &&
    !modified &&
    !changed &&
    d.cases.includes("R10");
  function selectPrompt(id: string) {
    pickPrompt(id);
    edit(
      data!.prompts.find((x) => x.id === id)?.template ??
        data!.default_template,
    );
    toggle(false);
  }
  return (
    <div className="rg">
      {error && (
        <div className="rg-error" role="alert">
          {error}
          <button
            onClick={() =>
              task(async () => {
                await load();
              })
            }
          >
            다시 조회
          </button>
        </div>
      )}
      <div inert={busy} aria-busy={busy}>
        <div className="rg-grid">
          <section>
            <h2>
              <FileCode2 />
              프롬프트 <small>{data.prompts.length}개 판본</small>
            </h2>
            <label className="rg-choose">
              기준 버전
              <select
                value={promptId}
                onChange={(e) => selectPrompt(e.target.value)}
              >
                <option value="">새 템플릿</option>
                {data.prompts.map((x) => (
                  <option key={x.id} value={x.id}>
                    {short(x.id)} {head?.prompt_id === x.id ? "· " + alias : ""}
                  </option>
                ))}
              </select>
            </label>
            <div className="rg-caption">
              <b>템플릿</b>
              <label>
                <input
                  type="checkbox"
                  checked={changes}
                  onChange={(e) => toggle(e.target.checked)}
                />
                변경 줄만
              </label>
            </div>
            {changes ? (
              <div className="rg-diff">{diff.length ? diff : "변경 없음"}</div>
            ) : (
              <textarea
                aria-label="프롬프트 템플릿"
                maxLength={2400}
                value={template}
                onChange={(e) => edit(e.target.value)}
              />
            )}
            <p>
              필수 변수 <code>{"{policy}"}</code> <code>{"{question}"}</code> ·
              합성 문장만 입력하세요.
            </p>
            <div className="rg-actions">
              <button
                className="primary"
                disabled={!!p && !changed}
                onClick={() =>
                  task(async () => {
                    const res = await post<Prompt>("artifacts", {
                      template,
                      parent: p?.id ?? null,
                    });
                    await load();
                    pickPrompt(res.id);
                    toggle(false);
                  })
                }
              >
                새 버전 저장
              </button>
              <button onClick={() => selectPrompt(promptId)}>
                <RotateCcw />
                편집 취소
              </button>
            </div>
            {p && (
              <details>
                <summary>저장된 변수 형식과 R10 예시</summary>
                <p>
                  {Object.entries(p.variables)
                    .map(([k, v]) => k + " · " + v)
                    .join(" / ")}
                </p>
                <pre>{p.example.after}</pre>
                <code>{p.id}</code>
              </details>
            )}
            <div className="rg-alias">
              <b>
                <GitBranch />
                별칭
              </b>
              <input
                aria-label="프롬프트 별칭"
                maxLength={40}
                value={alias}
                onChange={(e) => setAlias(e.target.value)}
              />
              <button
                disabled={!p || changed || head?.prompt_id === p?.id || !alias}
                onClick={() =>
                  task(async () => {
                    await post(
                      "aliases/" + encodeURIComponent(alias),
                      { revision: head?.revision ?? 0, prompt_id: p!.id },
                      undefined,
                      "PUT",
                    );
                    await load();
                  })
                }
              >
                별칭 연결
              </button>
            </div>
            <p>
              {head
                ? "현재 " +
                  alias +
                  " → " +
                  short(head.prompt_id) +
                  " · 변경 " +
                  head.revision +
                  "회"
                : "별칭에 연결된 버전이 없습니다."}
            </p>
            {history.length > 1 && (
              <details>
                <summary>연결 이력</summary>
                {history.map((x) => (
                  <button
                    key={x.revision}
                    onClick={() => selectPrompt(x.prompt_id)}
                  >
                    #{x.revision} · {short(x.prompt_id)} 불러오기
                  </button>
                ))}
              </details>
            )}
          </section>
          <section>
            <h2>
              <Database />
              평가 데이터 <small>개발 전용</small>
            </h2>
            <label className="rg-choose">
              스냅샷
              <select
                value={datasetId}
                onChange={(e) => {
                  const id = e.target.value;
                  pickDataset(id);
                  choose(
                    data.datasets.find((x) => x.id === id)?.cases ?? [
                      "R10",
                      "R05",
                    ],
                  );
                }}
              >
                <option value="">새 데이터</option>
                {data.datasets.map((x) => (
                  <option key={x.id} value={x.id}>
                    {short(x.id)} · {statuses[x.status]}
                  </option>
                ))}
              </select>
            </label>
            <div className="rg-caption">
              <b>반품 사례</b>
              <span>
                {selected.length} / {extra.length} 선택
              </span>
            </div>
            <div className="rg-cases">
              {extra.map((id) => (
                <button
                  key={id}
                  aria-pressed={selected.includes(id)}
                  onClick={() =>
                    choose(
                      selected.includes(id)
                        ? selected.filter((x) => x !== id)
                        : [...selected, id],
                    )
                  }
                >
                  {selected.includes(id) && <Check />}
                  {id}
                </button>
              ))}
            </div>
            <p>
              출처 ·{" "}
              {d?.review_id
                ? "검토 회차 " + short(d.review_id)
                : "반품 정답표 초안 r1"}
            </p>
            <div className="rg-actions">
              <button
                className="primary"
                disabled={
                  !selected.length ||
                  (!!d && !modified && d.status !== "retired")
                }
                onClick={() =>
                  task(async () => {
                    const next = await post<Dataset>("datasets", {
                      cases: selected,
                      parent: d?.id ?? null,
                      review_id: d?.review_id ?? null,
                    });
                    await load();
                    pickDataset(next.id);
                  })
                }
              >
                스냅샷 저장
              </button>
              {d && d.status !== "retired" && d.status !== "excluded" && (
                <button
                  disabled={modified}
                  onClick={() =>
                    task(async () => {
                      const action =
                        d.status === "draft" ? "approve" : "retire";
                      if (
                        action === "retire" &&
                        !confirm(
                          "이 판본의 신규 채점을 중지할까요? 다시 사용하려면 새 판본이 필요합니다.",
                        )
                      )
                        return;
                      await post("datasets/" + d.id + "/decisions", {
                        revision: d.revision,
                        action,
                      });
                      await load();
                    })
                  }
                >
                  {d.status === "draft" ? "개발용 사용 확인" : "사용 중지"}
                </button>
              )}
            </div>
            {d && (
              <div className="rg-hashes">
                <span>
                  입력 해시 <code>{short(d.input_hash)}</code>
                </span>
                <span>
                  정답 해시 <code>{short(d.label_hash)}</code>
                </span>
                <span>
                  가족 수 <b>{d.families.length}개</b>
                </span>
              </div>
            )}
            <p>
              새 판본마다 사용 확인이 필요합니다. 개발용 확인은 독립 검수로
              집계하지 않습니다.
            </p>
          </section>
        </div>
        <SplitCheck />
        <TraceOverlap />
        <TraceReview />
        <TraceKey />
        <TraceScore />
        <section className="rg-run">
          <h2>
            <Play />
            고정 기록 채점 <small>R10 · 합성 실행</small>
          </h2>
          <p>
            프롬프트를 기록에 고정하고 접수 상태를 정답과 비교합니다. 모델 호출
            없이 저장 결과만 바꿉니다.
          </p>
          <div className="rg-actions">
            <select
              aria-label="접수 관측"
              value={fault}
              onChange={(e) => setFault(e.target.value)}
            >
              <option value="ok">접수 1건</option>
              <option value="missing">저장 누락</option>
              <option value="gap">관측 불가</option>
            </select>
            <button
              disabled={!enabled}
              className="primary"
              onClick={() =>
                task(async () =>
                  setProof(await evaluate(promptId, datasetId, fault)),
                )
              }
            >
              선택 판본 채점 <ArrowRight />
            </button>
            {!enabled && (
              <small>
                프롬프트 저장과 R10을 포함한 데이터의 사용 확인이 필요합니다.
              </small>
            )}
          </div>
          {proof && (
            <div className="rg-proof" role="status">
              <strong>
                최근 판정 · {labels[proof.verdict] ?? proof.verdict}
              </strong>
              <p>
                프롬프트 {short(proof.pin.prompt_id)} · 데이터{" "}
                {short(proof.pin.dataset_id)} · 추적 {short(proof.trace)}
              </p>
              <details>
                <summary>고정된 입력과 작업 ID</summary>
                <pre>
                  {proof.pin.texts.before}
                  {"\n\n"}
                  {proof.pin.texts.after}
                </pre>
                <code>{proof.job}</code>
              </details>
            </div>
          )}
        </section>
      </div>
      <ApiTiming />
      <LoadPanel />
      <RecoveryPanel />
    </div>
  );
}
