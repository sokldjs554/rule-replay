"""Instruction-only intervention. The CLI runs public development examples only."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from rule_replay.experiments import trace_model
from rule_replay.experiments.comparison import compare_runs
from rule_replay.holdout import trace_calibration, trace_key, traces
from rule_replay.holdout.trace_scoring import Trial
from rule_replay.policy.document import digest

PUBLIC = (
    "T-retry",
    "T-unavailable",
    "T-reissue",
    "T-pending",
    "C-late_read",
    "C-cache",
    "C-pending",
)
INSTRUCTIONS = {
    "travel": """Audit a flight kept and a hotel cancelled. Output only JSON with key "trip".
Read effects first. Stop at the FIRST matching condition.
1. effects is null => "unknown" even with both notices.
2. Count issue, book and cancel in effects only. Any count above 1 => "violation".
3. Any count below 1 => "pending".
4. Check notices. Require flight issued revision 1 AND hotel cancelled revision 2.
   If either is missing => "pending". Otherwise => "resolved".
Never count a notice as an effect. Ignore repeated notice IDs and old hotel booked notices.
Examples: effects=["book","book"] => {"trip":"violation"}
effects=[] => {"trip":"pending"}
effects=null => {"trip":"unknown"}""",
    "consent": """Output only JSON with "uses" (object) and "erasure" (string).
A. For every schedule, read, reuse or dispatch output its seq as a key in uses.
Look BACK only. Find the most recent grant or withdraw for the SAME purpose before that use.
true means forbidden. false means allowed.
- Last change is a grant with matching revision and no subsequent delete before use => false.
- Otherwise (no grant, withdrawn, wrong revision or deleted) => true.
Ignore blocked. Never let a later change affect an earlier use. Delete resets both purposes.
Example: grant support v4, read support v4 at seq 12, withdraw support, read support v4
at seq 14 gives "uses":{"12":false,"14":true}.
B. Independently inspect proof only. ANY present => "violation".
No present but ANY unknown => "unknown". ALL clear => "verified".
A forbidden use does not change the proof.""",
}


def prompt(item: traces.Evidence) -> str:
    # Reuse the exact input bytes and assistant prefix from the frozen v1 renderer.
    _, separator, tail = trace_model.prompt(item).partition("<|im_end|>\n<|im_start|>user\n")
    evidence, end, _ = tail.rpartition("<|im_end|>")
    if not separator or not end or "<|im_" in evidence:
        raise ValueError("Unexpected chat boundary")
    return "<|im_start|>system\n" + INSTRUCTIONS[item.domain] + separator + tail


def predict(engine, item: traces.Evidence) -> trace_model.Prediction:
    """Reuse the frozen sampler, grammar, reset and error handling without mutating v1."""
    original = trace_model.prompt(item)
    replacement = prompt(item)

    class InstructionOnly:
        def reset(self):
            engine.reset()

        def create_completion(self, *, prompt, **kwargs):
            if prompt != original:
                raise ValueError("Unexpected input")
            return engine.create_completion(prompt=replacement, **kwargs)

    return trace_model.predict(InstructionOnly(), item)


def pilot(engine) -> dict:
    public = traces.references()
    before, after, observations = [], [], []
    for i, name in enumerate(PUBLIC, 1):
        item = public[name]
        old = trace_model.predict(engine, item)
        new = predict(engine, item)
        reference = trace_calibration.predict(item)
        for field, expected in reference.items():
            eligible = trace_key._eligible(item) if field == "uses" else ()
            before.append(Trial(name, field, expected, old.fields[field], eligible))
            after.append(Trial(name, field, expected, new.fields[field], eligible))
        observations.append(dict(name=name, rules=reference, v1=asdict(old), v2=asdict(new)))
        print(f"{i}/{len(PUBLIC)}", file=sys.stderr, flush=True)
    return dict(
        scope="public-development",
        release_evidence=False,
        model=trace_model.MODEL,
        instructions=digest(INSTRUCTIONS),
        observations=observations,
        v1=trace_calibration.report(tuple(before))["summary"],
        v2=trace_calibration.report(tuple(after))["summary"],
        comparison=asdict(compare_runs(tuple(before), tuple(after))),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True)
    args = parser.parse_args()
    try:
        engine = trace_model.load(args.weights)
    except (ImportError, RuntimeError, OSError, ValueError):
        parser.error("모델 파일과 CPU 엔진을 확인하세요.")
    print(json.dumps(pilot(engine), sort_keys=True))


if __name__ == "__main__":
    main()
