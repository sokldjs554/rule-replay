import { useEffect, useRef, useState } from "react";
import { mountPairs } from "../showcase/policy-panel.js";
import "../showcase/policy-panel.css";
import { mountRepairs } from "../showcase/repair-panel.js";
import "../showcase/repair-panel.css";
import { Experiment } from "./evidence";

function Results({ data, repair }: { data: unknown; repair: boolean }) {
  const root = useRef<HTMLElement>(null);
  useEffect(() => {
    const node = root.current!;
    if (repair) mountRepairs(node, data);
    else mountPairs(node, data);
    return () => node.replaceChildren();
  }, [data, repair]);
  return (
    <section
      className={repair ? "rp-panel" : "pp-panel"}
      aria-label={repair ? "입력 변경 실험" : "정책별 생성 모델 비교"}
      ref={root}
    />
  );
}

export function PolicyPanel() {
  const [repair, setRepair] = useState(false);
  const name = repair ? "policy-repairs" : "policy-pairs";
  return (
    <>
      <div
        className="travel-switch"
        role="group"
        aria-label="생성 모델 비교 방식"
      >
        <button aria-pressed={!repair} onClick={() => setRepair(false)}>
          정책별 판정
        </button>
        <button aria-pressed={repair} onClick={() => setRepair(true)}>
          입력 변경
        </button>
      </div>
      <Experiment<unknown>
        key={name}
        name={name}
        label={repair ? "입력 변경 실험" : "생성 모델 비교"}
      >
        {(data) => <Results data={data} repair={repair} />}
      </Experiment>
    </>
  );
}
