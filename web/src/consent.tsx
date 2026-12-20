import { useState } from "react";
import { Download, History, ScanSearch } from "lucide-react";
import { Experiment, download } from "./evidence";
import "./consent.css";

const kinds = {
  grant: "동의",
  withdraw: "철회",
  schedule: "발송 예약",
  read: "정보 조회",
  reuse: "캐시 재사용",
  dispatch: "공급사 전달",
  blocked: "실행 차단",
  delete: "삭제 요청",
};
const purposes = { recommend: "추천", support: "고객 상담" };
const paths = {
  source: "원본 저장소",
  index: "검색 색인",
  cache: "추천 캐시",
  queue: "발송 대기열",
  search: "다시 검색",
  replay: "대기 작업 재생",
  restore: "백업 복원",
  provider: "공급사 확인",
};
const states = { clear: "없음", present: "발견", unknown: "미확인" };
const erasures = {
  verified: "삭제 확인",
  violation: "값 재발견",
  unknown: "확인 보류",
};
type Entry = {
  seq: number;
  kind: keyof typeof kinds;
  purpose: keyof typeof purposes | null;
  revision: number | null;
};
type Run = {
  mode: string;
  title: string;
  events: Entry[];
  violations: number[];
  erasure: keyof typeof erasures;
  proof: Record<keyof typeof paths, keyof typeof states>;
};
type Report = { family: string; runs: Run[] };

export function ConsentPanel() {
  return (
    <Experiment<Report> name="consent" label="동의">
      {(report) => <ConsentTrace report={report} />}
    </Experiment>
  );
}

function usageEvidence(run: Run, event: Entry) {
  if (!run.violations.includes(event.seq)) return null;
  const prior = run.events
    .filter(
      (e) =>
        e.seq < event.seq &&
        (e.kind === "delete" ||
          (e.purpose === event.purpose &&
            (e.kind === "withdraw" || e.kind === "grant"))),
    )
    .at(-1);
  if (!prior) return "이 목적에 동의한 기록이 없습니다.";
  if (prior.kind === "delete")
    return prior.seq + "번에서 전체 삭제를 요청했습니다.";
  if (prior.kind === "withdraw")
    return prior.seq + "번에서 동의를 철회했습니다 (v" + prior.revision + ").";
  return (
    prior.seq +
    "번에서 동의한 버전은 v" +
    prior.revision +
    "입니다. 이 작업은 v" +
    event.revision +
    "을 사용했습니다."
  );
}

function deletionEvidence(run: Run) {
  if (run.erasure === "verified")
    return "검사한 8개 경로에서 값이 발견되지 않았습니다. 삭제 전 사용 이력은 별도로 검증합니다.";
  const target = run.erasure === "violation" ? "present" : "unknown";
  const names = (Object.keys(paths) as (keyof typeof paths)[])
    .filter((k) => run.proof[k] === target)
    .map((k) => paths[k]);
  return (
    names.join(" · ") +
    (target === "present"
      ? " 경로에서 삭제 후 값이 다시 확인됐습니다."
      : " 결과가 없어 삭제 완료를 확인할 수 없습니다.")
  );
}

function ConsentTrace({ report }: { report: Report }) {
  const [index, select] = useState(1);
  const run = report.runs[index];
  const [selected, setSelected] = useState<number>();
  const event =
    run.events.find((e) => e.seq === (selected ?? run.violations[0])) ??
    run.events[0];
  const reason = usageEvidence(run, event);
  return (
    <section className="travel consent" aria-label="동의 실행 분석">
      <div className="travel-title">
        <h2>추천을 철회한 뒤에도 고객 정보를 사용했을까?</h2>
        <button onClick={() => download("consent", report)}>
          <Download />
          기록 저장
        </button>
      </div>
      <div className="travel-request">
        <span>고객 요청</span>
        <b>추천 발송을 중단해 주세요.</b> 상담 동의는 유지한 뒤 저장된 정보를
        모두 삭제합니다.
      </div>
      <div className="travel-modes" role="group" aria-label="동의 실행 조건">
        {report.runs.map((r, i) => (
          <button
            key={r.mode}
            aria-pressed={index === i}
            onClick={() => {
              select(i);
              setSelected(undefined);
            }}
          >
            {r.title}
          </button>
        ))}
      </div>
      <div className="travel-grid">
        <section className="travel-trace" aria-label="동의와 사용 이력">
          <div className="travel-line">
            <h3>
              <History />
              동의와 사용 이력
            </h3>
            <b
              role="status"
              className={run.violations.length ? "trip-violation" : "trip-same"}
            >
              {run.violations.length
                ? "사용 위반 " + run.violations.length + "건"
                : "사용 위반 없음"}
            </b>
          </div>
          <ol>
            {run.events.map((e) => (
              <li key={e.seq}>
                <button
                  aria-pressed={event.seq === e.seq}
                  className={
                    run.violations.includes(e.seq) ? "use-violation" : undefined
                  }
                  onClick={() => setSelected(e.seq)}
                >
                  <code>{String(e.seq).padStart(2, "0")}</code>
                  <span className={e.kind}>{kinds[e.kind]}</span>
                  <b>
                    {e.purpose ? purposes[e.purpose] : "전체 목적"}
                    {run.violations.includes(e.seq) && (
                      <span className="violation-label">위반</span>
                    )}
                  </b>
                  <code>{e.revision ? "v" + e.revision : "전체"}</code>
                </button>
              </li>
            ))}
          </ol>
          <div className="travel-detail" aria-live="polite">
            <b>
              {event.seq}번째 사건 · {kinds[event.kind]}
            </b>
            <span>
              {event.purpose
                ? purposes[event.purpose] +
                  " · " +
                  (event.kind === "grant" || event.kind === "withdraw"
                    ? "변경된 동의 버전"
                    : "작업에 기록된 버전") +
                  " v" +
                  event.revision
                : "모든 목적에 대해 삭제를 요청했습니다."}
            </span>
            {reason && <strong>{reason}</strong>}
          </div>
          <p>
            목적마다 동의 버전이 따로 올라갑니다. 실행 차단은 실제 정보 사용에
            포함되지 않습니다.
          </p>
        </section>
        <section className="travel-summary" aria-label="삭제 후 확인 경로">
          <div className="travel-line">
            <h3>
              <ScanSearch />
              삭제 후 확인
            </h3>
            <b
              role="status"
              className={
                "trip-" + (run.erasure === "verified" ? "same" : run.erasure)
              }
            >
              {erasures[run.erasure]}
            </b>
          </div>
          <dl>
            {(Object.keys(paths) as (keyof typeof paths)[]).map((k) => (
              <div key={k}>
                <dt>{paths[k]}</dt>
                <dd className={"probe-" + run.proof[k]}>
                  {states[run.proof[k]]}
                </dd>
              </div>
            ))}
          </dl>
          <p>{deletionEvidence(run)}</p>
        </section>
      </div>
      <p className="travel-scope">
        {report.family} · 같은 합성 기록의 {report.runs.length}가지 조건입니다.
        사용 시점의 동의와 삭제 후 증거를 따로 판정합니다. 배포 승인 근거에는
        포함하지 않습니다.
      </p>
    </section>
  );
}
