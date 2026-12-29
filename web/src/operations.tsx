import { useEffect, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Clock3,
  Server,
  TriangleAlert,
} from "lucide-react";
import { request } from "./api";
import "./operations.css";

type Hit = {
  id: string;
  route: string;
  status: number;
  ms: number;
  at_ms: number;
};
type Metrics = {
  observed_ms: number;
  http: {
    requests: number;
    client_errors: number;
    server_errors: number;
    p95_ms: number | null;
    truncated: boolean;
    buckets: { count: number; errors: number }[];
    recent: Hit[];
  };
  queue: Record<string, number>;
  alerts: Record<string, number>;
  held_microusd: number;
  limit_microusd: number;
  traces: { sampled: number; without_spans: number; with_error: number };
};
const format = new Intl.DateTimeFormat("ko-KR", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});
const ms = (v: number | null) =>
  v == null
    ? "—"
    : v.toLocaleString("ko-KR", { maximumFractionDigits: 2 }) + " ms";
const sum = (values: Record<string, number>, ...names: string[]) =>
  names.reduce((a, k) => a + (values[k] ?? 0), 0);

export default function Operations({
  select,
}: {
  select: (n: number) => void;
}) {
  const [data, show] = useState<Metrics>();
  const [refresh, change] = useState(0);
  const [error, fail] = useState(false);
  const [paused, pause] = useState(false);
  const [filter, pick] = useState("all");
  useEffect(() => {
    if (paused) return;
    let timer: number;
    const stop = new AbortController();
    async function fetchNow() {
      try {
        const result = await request<Metrics>("/v1/operations", {
          signal: AbortSignal.any([stop.signal, AbortSignal.timeout(8000)]),
        });
        if (stop.signal.aborted) return;
        show(result);
        fail(false);
      } catch {
        if (stop.signal.aborted) return;
        fail(true);
        show(undefined);
      }
      timer = window.setTimeout(fetchNow, 3000);
    }
    void fetchNow();
    return () => {
      window.clearTimeout(timer);
      stop.abort();
    };
  }, [refresh, paused]);
  if (error)
    return (
      <section className="ops-card" role="alert">
        운영 지표를 불러오지 못했습니다. 연결과 읽기 권한을 확인하세요.{" "}
        <button
          onClick={() => {
            fail(false);
            change((x) => x + 1);
          }}
        >
          다시 연결
        </button>
      </section>
    );
  if (!data)
    return <p role="status">현재 프로젝트의 기록을 확인하고 있습니다.</p>;
  const { http, queue, alerts, traces } = data;
  const peak = Math.max(1, ...http.buckets.map((b) => b.count));
  const visible = http.recent.filter(
    (h) => filter === "all" || h.status >= 400,
  );
  const cards = [
    ["API 요청", http.requests + "건", "최근 5분", Activity],
    ["응답 지연 p95", ms(http.p95_ms), "응답 헤더까지", Clock3],
    [
      "서버 오류",
      http.server_errors + "건",
      "4xx 응답 " + http.client_errors + "건",
      TriangleAlert,
    ],
    [
      "평가 작업",
      sum(queue, "queued", "running", "retry") + "건",
      "대기 · 실행 · 재시도",
      Server,
    ],
  ] as const;
  return (
    <section className="ops" aria-label="현재 프로젝트 운영 지표">
      <div className="ops-head">
        <span data-paused={paused}>
          {paused ? "갱신 정지" : "3초마다 갱신"} ·{" "}
          {format.format(data.observed_ms)}
        </span>
        <button onClick={() => pause(!paused)}>
          {paused ? "갱신 재개" : "일시 정지"}
        </button>
      </div>
      <div className="ops-kpis">
        {cards.map(([title, value, note, Icon]) => (
          <div className="ops-card" key={title}>
            <span>
              <Icon size={16} />
              {title}
            </span>
            <strong>{value}</strong>
            <small>{note}</small>
          </div>
        ))}
      </div>
      <div className="ops-grid">
        <section className="ops-card">
          <h2>
            요청 추이 <small>15초 간격 · 5xx는 빨간색</small>
          </h2>
          <div
            className="ops-chart"
            role="img"
            aria-label={`5분간 요청 ${http.requests}건 중 서버 오류 ${http.server_errors}건`}
          >
            {http.buckets.map((bucket, i) => (
              <div
                key={i}
                title={`${(20 - i) * 15}초 전부터 요청 ${bucket.count}건, 5xx ${bucket.errors}건`}
              >
                <i style={{ height: (100 * bucket.count) / peak + "%" }} />
                <em style={{ height: (100 * bucket.errors) / peak + "%" }} />
              </div>
            ))}
          </div>
          <div className="ops-scale">
            <span>5분 전</span>
            <span>
              최대 {Math.max(...http.buckets.map((b) => b.count))}건 / 구간
            </span>
            <span>집계 시점</span>
          </div>
          <p>
            {http.truncated
              ? "512건 초과 · 최신 512건만 표시"
              : "최근 512건 이내"}{" "}
            · 지표 및 알림 조회, 권한 거절, 미등록 경로 제외
          </p>
        </section>
        <section className="ops-card">
          <h2>
            처리 현황 <small>프로젝트 DB 기준</small>
          </h2>
          <dl>
            <dt>평가 실패</dt>
            <dd>{queue.failed ?? 0}건</dd>
            <dt>알림 재시도 대기</dt>
            <dd>{alerts.retry ?? 0}건</dd>
            <dt>수신 미확인</dt>
            <dd>{alerts.unknown ?? 0}건</dd>
            <dt>모의 예산 예약</dt>
            <dd>
              {(data.held_microusd / 1e6).toFixed(3)} /{" "}
              {data.limit_microusd / 1e6} USD
            </dd>
          </dl>
          <button onClick={() => select(7)}>
            배포 관제 열기 <ArrowUpRight size={15} />
          </button>
        </section>
      </div>
      <div className="ops-card ops-traces">
        <b>실행 기록</b>
        <span>조회 대상 {traces.sampled}건</span>
        <span>구간 기록 없음 {traces.without_spans}건</span>
        <span>오류 포함 {traces.with_error}건</span>
        <button onClick={() => select(10)}>
          버전 관리 <ArrowUpRight size={15} />
        </button>
      </div>
      <section className="ops-card">
        <div className="ops-log">
          <h2>
            최근 요청 <small>최대 20건</small>
          </h2>
          <select
            aria-label="최근 요청 필터"
            value={filter}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="all">전체 응답</option>
            <option value="errors">4xx · 5xx</option>
          </select>
        </div>
        {!visible.length ? (
          <p>해당하는 요청이 없습니다.</p>
        ) : (
          visible.map((h) => (
            <details key={h.id}>
              <summary>
                <time>{format.format(h.at_ms)}</time>
                <code>{h.route}</code>
                <b data-error={h.status >= 400}>{h.status}</b>
                <span>{ms(h.ms)}</span>
              </summary>
              <p>
                요청 ID <code>{h.id}</code>
              </p>
            </details>
          ))
        )}
      </section>
      <p>
        요청 지표는 현재 API 인스턴스가 재시작되면 초기화됩니다. 실행 기록은
        최근 20개 SDK 추적 중 사용 제외된 데이터를 뺍니다. 모의 예산은 실제
        요금과 별도로 집계합니다.
      </p>
    </section>
  );
}
