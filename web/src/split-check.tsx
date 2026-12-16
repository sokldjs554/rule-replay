import { useState } from "react";
import {
  ScanSearch,
  TriangleAlert,
  CircleCheck,
  RotateCcw,
} from "lucide-react";
import { request } from "./api";

const example = [
  {
    id: "CAL-01",
    split: "calibration",
    family: "R10",
    text: "수령 후 ７일 이내인가요?",
  },
  {
    id: "LOCK-01",
    split: "locked",
    family: "order-42",
    text: "수령 후 7일 이내인가요?",
  },
];

type Result = {
  check_id: string;
  clear: boolean;
  groups: string[][];
  counts: { dev: number; calibration: number; locked: number };
};

export function SplitCheck() {
  const [rows, edit] = useState(example);
  const [result, show] = useState<Result>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  function change(next: typeof example) {
    edit(next);
    show(undefined);
    warn("");
  }
  async function run() {
    wait(true);
    warn("");
    show(undefined);
    try {
      show(
        await request<Result>("/v1/registry/splits/check", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ cases: rows }),
        }),
      );
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="rg-run rg-split" aria-label="데이터 분할 검사">
      <h2>
        <ScanSearch />
        분할 간 누출 검사<small>저장 없이 검사</small>
      </h2>
      <p>
        같은 주문에서 파생됐거나 질문이 같은 사례를 찾습니다. 아래 합성 예시에서
        가족 ID와 질문을 바꿔 보세요. 개인정보는 입력하지 마세요.
      </p>
      {rows.map((row, i) => {
        const label = i === 0 ? "보정" : "잠금";
        const update = (field: "family" | "text", value: string) =>
          change(rows.map((r, j) => (i === j ? { ...r, [field]: value } : r)));
        return (
          <div className="rg-sample" key={row.id}>
            <div>
              <b>{label} 후보</b>
              <code>{row.id}</code>
            </div>
            <label>
              가족 ID
              <input
                aria-label={label + " 가족 ID"}
                maxLength={40}
                value={row.family}
                disabled={busy}
                onChange={(e) => update("family", e.target.value)}
              />
            </label>
            <label>
              질문
              <input
                aria-label={label + " 질문"}
                maxLength={1600}
                value={row.text}
                disabled={busy}
                onChange={(e) => update("text", e.target.value)}
              />
            </label>
          </div>
        );
      })}
      <div className="rg-actions">
        <button
          className="primary"
          disabled={
            busy || rows.some((r) => !r.family.trim() || !r.text.trim())
          }
          onClick={run}
        >
          <ScanSearch />
          {busy ? "검사 중…" : "누출 검사"}
        </button>
        <button disabled={busy} onClick={() => change(example)}>
          <RotateCcw />
          예시 복원
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div
          className={"rg-inspection " + (result.clear ? "clear" : "conflict")}
          role="status"
        >
          <strong>
            {result.clear ? <CircleCheck /> : <TriangleAlert />}
            {result.clear
              ? "분할 간 중복 없음"
              : "등록 차단 · " + result.groups.length + "개 그룹"}
          </strong>
          {result.groups.map((group) => (
            <div key={group.join(",")} className="rg-group">
              {group.map((id) => (
                <code key={id}>{id}</code>
              ))}
            </div>
          ))}
          <p>
            후보 포함 · 개발 {result.counts.dev}건 · 보정{" "}
            {result.counts.calibration}건 · 잠금 {result.counts.locked}건
          </p>
          <span>
            {result.clear
              ? "표현만 다른 질문은 추가 검토가 필요합니다."
              : "같은 그룹의 사례는 모두 한 분할에 두세요."}
          </span>
        </div>
      )}
    </section>
  );
}
