import { useState } from "react";
import { Timer } from "lucide-react";
import type { ExperimentReport } from "./api";
import "./latency.css";

const percentiles = ["p50", "p95", "p99"] as const;
export const ms = (us: number | null) =>
  us === null
    ? "계산 불가"
    : (us > 0 ? "+" : "") + (us / 1000).toFixed(3) + " ms";

// Connect the server's percentiles to original rows, including equal values.
function samples(report: ExperimentReport) {
  const observations = report.capture.observations;
  const samples = report.cases.flatMap((c) => {
    const rows = observations.filter((o) => o.case_id === c.id);
    return rows
      .filter((o) => o.arm === "B")
      .flatMap((b) => {
        const e = rows.find((o) => o.arm === "E" && o.repeat === b.repeat);
        return e
          ? [
              {
                id: c.id,
                repeat: b.repeat,
                b: b.latency_us,
                e: e.latency_us,
                delta: e.latency_us - b.latency_us,
              },
            ]
          : [];
      });
  });
  return samples.sort((a, b) => a.delta - b.delta);
}

export function ModelLatency({ report }: { report: ExperimentReport }) {
  const stats = report.paired_latency.BE;
  const series = samples(report);
  const [selected, select] = useState<number | null>(null);
  const position = (p: (typeof percentiles)[number]) =>
    series.findIndex((row) => row.delta === stats[`${p}_delta_us`]);
  const index = selected ?? position("p50");
  const match = series[index];
  const scale = Math.max(1, ...series.map((s) => Math.abs(s.delta)));
  return (
    <section className="paired-time" aria-label="검색 시간 차이">
      <div className="time-title">
        <strong>
          <Timer />
          검색 시간 차이 · E − B
        </strong>
        <small>
          비교 {stats.paired}/{stats.planned}쌍 · 누락 {stats.incomplete}쌍
        </small>
      </div>
      <p>같은 주문과 회차에서 E가 더 빠르면 음수, 더 느리면 양수입니다.</p>
      <div className="time-grid">
        <div>
          <div
            className="time-choices"
            role="group"
            aria-label="백분위수별 기록"
          >
            {percentiles.map((p) => (
              <button
                type="button"
                key={p}
                aria-pressed={index >= 0 && index === position(p)}
                disabled={position(p) < 0}
                onClick={() => select(position(p))}
              >
                {p}
                <b>{ms(stats[`${p}_delta_us`])}</b>
              </button>
            ))}
          </div>
          <div className="time-row" aria-live="polite">
            {match ? (
              <>
                <b>
                  {match.id} · {match.repeat + 1}회차
                </b>
                <span>
                  B {(match.b / 1000).toFixed(3)} ms · E{" "}
                  {(match.e / 1000).toFixed(3)} ms
                </span>
                <b>{ms(match.delta)}</b>
              </>
            ) : (
              "비교할 기록이 없습니다."
            )}
          </div>
        </div>
        <div>
          <div className="time-bars" aria-hidden="true">
            {series.map((row) => (
              <div
                key={row.id + "-" + row.repeat}
                data-current={row === match}
                data-direction={Math.sign(row.delta)}
              >
                <i
                  style={{
                    height:
                      Math.max(2, 46 * Math.sqrt(Math.abs(row.delta) / scale)) +
                      "%",
                  }}
                />
              </div>
            ))}
          </div>
          {match && (
            <input
              className="time-picker"
              type="range"
              aria-label="검색 시간 차이 순위"
              min={1}
              max={series.length}
              value={index + 1}
              aria-valuetext={`${index + 1}번째, ${match.id}, ${ms(match.delta)}`}
              onChange={(event) =>
                select(Number(event.currentTarget.value) - 1)
              }
            />
          )}
          <div className="time-legend">
            <span>빠름 {stats.faster}쌍</span>
            <span>동일 {stats.tied}쌍</span>
            <span>느림 {stats.slower}쌍</span>
          </div>
        </div>
      </div>
      <small>
        저장된 CPU 검색 시간 차이를 작은 값부터 정렬했습니다. 막대 높이는 차이의
        절댓값에 제곱근 눈금을 적용했습니다. 백분위수나 슬라이더로 원본 기록을
        확인하세요.
      </small>
    </section>
  );
}
