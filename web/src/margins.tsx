import { ProjectLink } from "./project-link";
import { useEffect, useState } from "react";
import { ChevronDown, SlidersHorizontal } from "lucide-react";
import { request, type ExperimentReport } from "./api";
import "./margins.css";

type Arm = "B" | "E";
type Clause = "standard" | "fresh";
type Scores = {
  digest: string;
  models: Record<Arm, string>;
  repeats: number;
  curves: Record<Arm, Point[]>;
  rows: {
    arm: Arm;
    case_id: string;
    repeat: number;
    expected: Clause;
    prediction: Clause;
    standard: number;
    fresh: number;
    correct: boolean;
    margin: number;
  }[];
};
type Cases = ExperimentReport["cases"];
const names = { standard: "일반 상품", fresh: "신선식품" };
const decimal = (n: number) => (n / 1_000_000).toFixed(6);
const url = "/v1/experiments/margins";

type Point = {
  cutoff: number;
  answered: number;
  correct: number;
  wrong: number;
  abstained: number;
  coverage: number;
  accuracy: number | null;
  failure_rate: number;
};

const percent = (n: number | null) =>
  n === null ? "산출 불가" : (n * 100).toFixed(1) + "%";

function Curve({
  points,
  cutoff,
  adjust,
}: {
  points: Point[];
  cutoff: number;
  adjust: (n: number) => void;
}) {
  // Between two change points the previous point still describes the selection.
  const current = points.reduce((prev, p) => (p.cutoff <= cutoff ? p : prev));
  const total = points[0].answered;
  const metrics = [
    [
      "판정 정확도",
      percent(current.accuracy),
      current.answered
        ? "정답 " + current.correct + " / " + current.answered
        : "판정 0회",
    ],
    [
      "판정 가능 비율",
      percent(current.coverage),
      "판정 " + current.answered + " / " + total,
    ],
    [
      "전체 실패율",
      percent(current.failure_rate),
      "오답·보류 " + (current.wrong + current.abstained) + " / " + total,
    ],
  ];
  return (
    <section className="mg-curve" aria-label="전체 회차 집계">
      <div className="mg-totals" aria-live="polite" aria-atomic="true">
        {metrics.map(([label, value, count]) => (
          <div key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
            <small>{count}</small>
          </div>
        ))}
      </div>
      <div className="mg-legend">
        <b>전체 {total}회</b>
        <span>정답 {current.correct}</span>
        <span>오답 {current.wrong}</span>
        <span>보류 {current.abstained}</span>
      </div>
      <div
        className="mg-bars"
        role="group"
        aria-label="판정 결과가 달라지는 기준"
      >
        {points.map((p) => {
          const label =
            "기준 " +
            decimal(p.cutoff) +
            " · 정답 " +
            p.correct +
            " · 오답 " +
            p.wrong +
            " · 보류 " +
            p.abstained;
          return (
            <button
              key={p.cutoff}
              title={label}
              aria-label={label}
              aria-pressed={p === current}
              onClick={() => adjust(p.cutoff)}
            >
              <span style={{ flex: p.abstained }} />
              <span style={{ flex: p.wrong }} />
              <span style={{ flex: p.correct }} />
            </button>
          );
        })}
      </div>
      <div className="mg-axis">
        <span>0</span>
        <span>막대를 선택해 기준 변경</span>
        <span>{decimal(points[points.length - 1].cutoff)}</span>
      </div>
    </section>
  );
}

function Explorer({ cases }: { cases: Cases }) {
  const [scores, setScores] = useState<Scores>();
  const [failed, fail] = useState(false);
  const [revision, retry] = useState(0);
  const [arm, selectArm] = useState<Arm>("E");
  const [repeat, selectRepeat] = useState(0);
  const [id, selectCase] = useState("R05");
  const [cutoff, adjust] = useState(25000);

  useEffect(() => {
    let active = true;
    request<Scores>(url)
      .then((data) => {
        if (active) setScores(data);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [revision]);

  if (!scores)
    return (
      <div className="mg-loading" role="status">
        {failed ? (
          <>
            조항 점수를 불러올 수 없습니다.{" "}
            <button
              onClick={() => {
                fail(false);
                retry((n) => n + 1);
              }}
            >
              다시 시도
            </button>
          </>
        ) : (
          "검색 기록을 확인하고 있습니다…"
        )}
      </div>
    );
  const rows = scores.rows
    .filter((row) => row.arm === arm && row.repeat === repeat)
    .sort((a, b) => a.margin - b.margin || a.case_id.localeCompare(b.case_id));
  const current = rows.find((row) => row.case_id === id) ?? rows[0];
  const max = Math.max(...scores.rows.map((r) => r.margin)) + 1;
  const state = (row: Scores["rows"][number]) =>
    row.margin < cutoff ? "보류" : row.correct ? "정답" : "오답";
  return (
    <section className="mg-panel" aria-label="검색 보류 실험">
      <p>
        두 조항의 코사인 유사도 차이가 기준보다 작으면 판정을 보류합니다. 같은
        값은 판정합니다. 점수 차이는 정답 확률이 아니며 모델별로 분포가
        다릅니다.
      </p>
      <div className="mg-controls">
        <div role="group" aria-label="점수 측정 모델">
          {(["B", "E"] as const).map((key) => (
            <button
              key={key}
              aria-pressed={arm === key}
              onClick={() => selectArm(key)}
            >
              {key} · {scores.models[key]}
            </button>
          ))}
        </div>
        <small>
          사례 {rows.length}개 × {scores.repeats}회 반복
        </small>
      </div>
      <div className="mg-slider">
        <label>
          보류 기준 <strong>{decimal(cutoff)}</strong>
          <input
            type="range"
            min={0}
            max={max}
            step={1}
            value={cutoff}
            aria-label="보류 기준"
            aria-valuetext={decimal(cutoff)}
            onChange={(e) => adjust(Number(e.target.value))}
          />
        </label>
        <button onClick={() => adjust(0)}>모두 판정</button>
        <button onClick={() => adjust(max)}>모두 보류</button>
      </div>
      <Curve points={scores.curves[arm]} cutoff={cutoff} adjust={adjust} />
      <div className="mg-controls mg-cases">
        <b>회차별 판정</b>
        <select
          aria-label="점수 측정 회차"
          value={repeat}
          onChange={(e) => selectRepeat(Number(e.target.value))}
        >
          {Array.from({ length: scores.repeats }, (_, i) => (
            <option key={i} value={i}>
              {i + 1}회차
            </option>
          ))}
        </select>
      </div>
      <div className="mg-grid" role="group" aria-label="점수 차이가 작은 순서">
        {rows.map((row) => (
          <button
            key={row.case_id}
            onClick={() => selectCase(row.case_id)}
            aria-pressed={row === current}
            data-result={state(row)}
          >
            <b>{row.case_id}</b>
            <span className="mg-scale" aria-hidden>
              <i style={{ width: (row.margin / max) * 100 + "%" }} />
              <em style={{ left: (cutoff / max) * 100 + "%" }} />
            </span>
            <span>{state(row)}</span>
          </button>
        ))}
      </div>
      <small>
        왼쪽부터 점수 차이가 작은 순서입니다. 세로선은 현재 보류 기준입니다.
      </small>
      <div className="mg-proof" aria-live="polite">
        <strong>
          {current.case_id} ·{" "}
          {cases.find((c) => c.id === current.case_id)?.question}
        </strong>
        <dl>
          <div>
            <dt>일반 상품</dt>
            <dd>{decimal(current.standard)}</dd>
          </div>
          <div>
            <dt>신선식품</dt>
            <dd>{decimal(current.fresh)}</dd>
          </div>
          <div>
            <dt>점수 차이</dt>
            <dd>{decimal(current.margin)}</dd>
          </div>
          <div>
            <dt>최종 판정</dt>
            <dd>{state(current)}</dd>
          </div>
        </dl>
        <span>
          1위 {names[current.prediction]} · 정답 {names[current.expected]} ·
          보류 전 {current.correct ? "정답" : "오답"}
        </span>
        <div className="mg-edges">
          <button onClick={() => adjust(current.margin)}>
            점수 차이와 같게
          </button>
          <button onClick={() => adjust(current.margin + 1)}>
            점수 차이보다 0.000001 높게
          </button>
        </div>
      </div>
      <footer>
        <small>
          별도 CPU 측정 · 사례 {rows.length}개 × {scores.repeats}회 ·{" "}
          {scores.digest.slice(0, 12)}
        </small>
        <ProjectLink href={url} download="rule-replay-scores.json">
          점수 다운로드
        </ProjectLink>
      </footer>
    </section>
  );
}

export function MarginPanel({ cases }: { cases: Cases }) {
  const [opened, setOpened] = useState(false);
  return (
    <details className="mg" onToggle={(e) => setOpened(e.currentTarget.open)}>
      <summary>
        <SlidersHorizontal aria-hidden />
        검색 보류 기준 실험
        <ChevronDown aria-hidden />
      </summary>
      {opened && <Explorer cases={cases} />}
    </details>
  );
}
