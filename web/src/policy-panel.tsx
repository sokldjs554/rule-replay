import { useEffect, useRef } from "react";
import { mountPairs } from "../showcase/policy-panel.js";
import "../showcase/policy-panel.css";
import { Experiment } from "./evidence";

function Results({ data }: { data: unknown }) {
  const root = useRef<HTMLElement>(null);
  useEffect(() => {
    const node = root.current!;
    mountPairs(node, data);
    return () => node.replaceChildren();
  }, [data]);
  return (
    <section
      className="pp-panel"
      aria-label="정책별 생성 모델 비교"
      ref={root}
    />
  );
}

export function PolicyPanel() {
  return (
    <Experiment<unknown> name="policy-pairs" label="생성 모델 비교">
      {(data) => <Results data={data} />}
    </Experiment>
  );
}
