import { useState } from "react";
import { ListFilter, Plane, ShieldCheck } from "lucide-react";
import { Experiment } from "./evidence";
import "./trace-overlap.css";

const splits = { dev: "개발", calibration: "보정", locked: "잠금" };
type Domain = "travel" | "consent";
type Trace = {
  id: string;
  domain: Domain;
  split: keyof typeof splits;
  tokens: string[];
};
type Pair = { left: string; right: string; common: number; total: number };
type Report = {
  traces: Trace[];
  exact_groups: string[][];
  threshold: number;
  pairs: Pair[];
};
const labels: Record<string, string> = {
  issue: "발권",
  book: "예약",
  cancel: "취소",
  issued: "발권 확인",
  booked: "예약 확인",
  cancelled: "취소 확인",
  grant: "동의",
  withdraw: "철회",
  schedule: "예약",
  read: "조회",
  blocked: "차단",
  delete: "전체 삭제",
  recommend: "추천",
  support: "상담",
  clear: "잔존 없음",
};
function describe(token: string) {
  const [kind, action, version, state, id] = token.split(":");
  if (kind === "ledger") return "원장 " + labels[action];
  if (kind === "notice") return labels[state] + " #" + id;
  if (kind === "proof") return labels[action];
  if (kind === "delete") return labels.delete;
  return labels[action] + " " + labels[kind] + " v" + version;
}

export function TraceOverlap() {
  const [domain, choose] = useState<Domain>("travel");
  const [raw, toggle] = useState(false);
  const [limit, setLimit] = useState(90);
  return (
    <section className="rg-run overlap" aria-label="실행 이력 중복 검사">
      <h2>
        <ListFilter />
        실행 이력 중복 검사<small>공개 연습</small>
      </h2>
      <p>
        같은 실행을 다른 평가 분할에 넣으면 결과를 과대평가할 수 있습니다.
        식별자만 바꾼 기록과 사건 하나를 뺀 기록을 비교해 보세요.
      </p>
      <div className="overlap-controls">
        <div role="group" aria-label="이력 비교 업무">
          <button
            aria-pressed={domain === "travel"}
            onClick={() => choose("travel")}
          >
            <Plane />
            항공·호텔
          </button>
          <button
            aria-pressed={domain === "consent"}
            onClick={() => choose("consent")}
          >
            <ShieldCheck />
            기억·동의
          </button>
        </div>
        <label>
          유사도 기준
          <select
            aria-label="이력 유사도 기준"
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value))}
          >
            {[90, 93, 95, 100].map((n) => (
              <option key={n} value={n}>
                {n}% 이상
              </option>
            ))}
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={raw}
            onChange={(e) => toggle(e.target.checked)}
          />
          토큰 원문
        </label>
      </div>
      <Experiment<Report>
        key={limit}
        name={`trace-overlap?threshold=${limit}`}
        label="실행 이력"
      >
        {(data) => <TraceRows data={data} domain={domain} raw={raw} />}
      </Experiment>
    </section>
  );
}

function TraceRows({
  data,
  domain,
  raw,
}: {
  data: Report;
  domain: Domain;
  raw: boolean;
}) {
  const rows = data.traces.filter((t) => t.domain === domain);
  const groups = data.exact_groups.filter((group) =>
    rows.some((t) => group.includes(t.id)),
  );
  const pairs = data.pairs.filter((pair) =>
    rows.some((row) => row.id === pair.left),
  );
  return (
    <>
      <div aria-live="polite">
        {rows.map((row) => (
          <article key={row.id} aria-label={row.id}>
            <div className="overlap-key">
              <b>{splits[row.split]}</b>
              <code>{row.id}</code>
              <small>{row.tokens.length}개</small>
            </div>
            <ol>
              {row.tokens.map((token, i) => (
                <li key={i} title={token} className={token.split(":")[0]}>
                  {raw ? token : describe(token)}
                </li>
              ))}
            </ol>
          </article>
        ))}
        <div className="overlap-match">
          <b>정확히 일치</b>
          {groups.map((group) => (
            <code key={group[0]}>{group.join(" · ")}</code>
          ))}
        </div>
        <div
          className="overlap-results"
          role="group"
          aria-label="유사도 검토 후보"
        >
          <div className="overlap-summary">
            <b>검토 후보 {pairs.length}쌍</b>
            <small>유사도 {data.threshold}% 이상 · 정확 일치 포함</small>
          </div>
          <div className="overlap-pairs">
            {pairs.map(({ left, right, common, total }) => (
              <div key={left + "." + right}>
                <div>
                  <code>
                    {left} ↔ {right}
                  </code>
                  <b>{Number(((200 * common) / total).toFixed(2))}%</b>
                </div>
                <small>
                  공통 수열 {common}개 · 두 이력 합계 {total}개
                </small>
              </div>
            ))}
          </div>
        </div>
        <p>
          {domain === "travel"
            ? "같은 번호는 같은 알림의 재수신입니다. 원장과 알림은 각각 기록된 순서로 나열합니다."
            : "사건 번호를 제외하고 목적과 버전을 유지합니다. 마지막 토큰은 삭제 후 확인 결과입니다."}{" "}
          유사도는 순서를 유지한 공통 수열 길이의 두 배를 전체 길이로 나눈
          값입니다. 후보는 사람이 검토합니다.
        </p>
      </div>
      <small>
        세 분할을 모두 공개 예시로 구성했습니다. 비공개 후보와 배포 승인에는
        연결되지 않습니다.
      </small>
    </>
  );
}
