"""Use the real quote calculation with fictional token prices."""

from budget import Event, check_budget

from rule_replay.experiments.quote import Plan, Rates, estimate

PLAN = Plan(
    repeats=3,
    calls_per_run=1,
    retries=1,
    input_tokens=1000,
    output_tokens=250,
    baseline=Rates(input_nusd=1000, output_nusd=4000),
    candidate=Rates(input_nusd=2000, output_nusd=8000),
)
EVENTS = (
    Event("first", "reserve", 500_000),
    Event("waiting", "reserve", 400_000),
    Event("first", "settle", 250_000),
    Event("first", "settle", 250_000),
)


def main():
    quote = estimate(PLAN)
    print(
        f"가상 단가 · {quote.cases}건 · 최대 {quote.max_calls}회 · {quote.max_microusd} microUSD"
    )
    try:
        print(check_budget(1_000_000, EVENTS, quote.max_microusd))
    except NotImplementedError as error:
        print(error)


if __name__ == "__main__":
    main()
