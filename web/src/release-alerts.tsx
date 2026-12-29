import { useEffect, useState } from "react";
import { Bell, ChevronDown, ArrowUpRight } from "lucide-react";
import { request } from "./api";
import "./release-alerts.css";

const titles = {
  blocked: "배포 차단",
  incident: "이상 감지 · v7 복구",
  gap: "관측 공백",
  degraded: "성능 저하",
  restored: "v7 복구",
};
const delivery = {
  local: "화면 전용",
  queued: "Slack 대기",
  sending: "Slack 전송 중",
  sent: "Slack 수신 확인",
  paused: "전송 보류",
  unknown: "수신 미확인",
  retry: "재시도 대기",
  stopped: "재시도 중단",
};
type AlertRow = {
  release_id: string;
  revision: number;
  at: number;
  kind: keyof typeof titles;
  delivery: keyof typeof delivery;
  attempts: number;
  http_status: number | null;
  retry_at_ms: number | null;
};
const date = new Intl.DateTimeFormat("ko-KR", {
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

function DeliveryDetails({ row }: { row: AlertRow }) {
  const due =
    row.delivery === "retry" && row.retry_at_ms != null
      ? new Date(row.retry_at_ms)
      : null;
  return (
    <span className="ra-delivery">
      <span data-state={row.delivery}>{delivery[row.delivery]}</span>
      {row.attempts > 0 && (
        <small>
          {row.attempts}/4회
          {row.http_status != null && " · HTTP " + row.http_status}
        </small>
      )}
      {due && (
        <time aria-label="재시도 가능 시각" dateTime={due.toISOString()}>
          {date.format(due)} 이후
        </time>
      )}
      {row.delivery === "unknown" && <small>채널 확인 필요</small>}
    </span>
  );
}

export function ReleaseAlerts({
  current,
  revision,
  busy,
  active,
  open,
}: {
  current?: string;
  revision?: number;
  busy: boolean;
  active: boolean;
  open: (id: string) => void;
}) {
  const [rows, setRows] = useState<AlertRow[]>([]);
  const [expanded, toggle] = useState(false);
  const [status, connect] = useState<"loading" | "live" | "offline">("loading");
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const stop = new AbortController();
    let timer: number;
    async function refresh() {
      try {
        const incoming = await request<AlertRow[]>("/v1/alerts", {
          signal: AbortSignal.any([stop.signal, AbortSignal.timeout(8000)]),
        });
        if (stop.signal.aborted) return;
        setRows(incoming);
        connect("live");
      } catch {
        if (stop.signal.aborted) return;
        connect("offline");
        setRows([]);
      }
      timer = window.setTimeout(refresh, 3000);
    }
    void refresh();
    return () => {
      stop.abort();
      window.clearTimeout(timer);
    };
  }, [current, revision, attempt]);
  const latest = rows[0];
  return (
    <section aria-label="프로젝트 배포 알림" className="release-alerts">
      <div className="ra-bar">
        <button
          aria-expanded={expanded}
          aria-controls="ra-list"
          onClick={() => toggle(!expanded)}
        >
          <Bell size={17} />
          최근 알림
          <ChevronDown size={15} />
        </button>
        <span className="ra-last" aria-live="polite" aria-atomic="true">
          {status === "offline" ? (
            "연결 중단"
          ) : status === "loading" ? (
            "알림 조회 중"
          ) : latest ? (
            <>
              <b data-kind={latest.kind}>{titles[latest.kind]}</b>{" "}
              {latest.release_id.slice(0, 8)} · {delivery[latest.delivery]}
            </>
          ) : (
            "아직 배포 알림이 없습니다"
          )}
        </span>
        {status === "offline" ? (
          <button
            onClick={() => {
              connect("loading");
              retry((x) => x + 1);
            }}
          >
            다시 연결
          </button>
        ) : (
          status === "live" && <small>3초마다 갱신</small>
        )}
      </div>
      <div hidden={!expanded} id="ra-list">
        <p>
          현재 프로젝트의 최근 10건 ·{" "}
          {active
            ? "카나리 진행 중에는 현재 검증만 열 수 있습니다."
            : "알림을 열면 해당 검증의 최신 판정을 조회합니다."}
        </p>
        <ol>
          {rows.map((row) => (
            <li key={row.release_id + "/" + row.revision}>
              <button
                disabled={busy || (active && current !== row.release_id)}
                onClick={() => open(row.release_id)}
              >
                <b data-kind={row.kind}>{titles[row.kind]}</b>
                <span>
                  {row.release_id.slice(0, 8)} · r{row.revision}
                </span>
                <time dateTime={new Date(row.at * 1000).toISOString()}>
                  {date.format(row.at * 1000)}
                </time>
                <DeliveryDetails row={row} />
                <ArrowUpRight size={16} />
              </button>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
