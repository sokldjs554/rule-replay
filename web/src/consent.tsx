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

function ConsentTrace({ report }: { report: Report }) {
  const [index, select] = useState(1);
  const run = report.runs[index];
  const [selected, setSelected] = useState(0);
  const event = run.events[selected];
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
              setSelected(0);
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
            <small>{run.events.length}개 사건</small>
          </div>
          <ol>
            {run.events.map((e, i) => (
              <li key={e.seq}>
                <button
                  aria-pressed={selected === i}
                  onClick={() => setSelected(i)}
                >
                  <code>{String(e.seq).padStart(2, "0")}</code>
                  <span className={e.kind}>{kinds[e.kind]}</span>
                  <b>{e.purpose ? purposes[e.purpose] : "전체 목적"}</b>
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
            <small>8개 경로</small>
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
          <p>
            ‘없음’은 해당 경로에서 값을 찾지 못했다는 뜻입니다. 공급사의 취소
            응답이 없으면 미확인으로 남습니다.
          </p>
        </section>
      </div>
      <p className="travel-scope">
        {report.family} · 같은 합성 기록의 {report.runs.length}가지 조건입니다.
        사용 위반과 삭제 완료는 실습 31에서 따로 판정합니다. 배포 승인 근거에는
        포함하지 않습니다.
      </p>
    </section>
  );
}
