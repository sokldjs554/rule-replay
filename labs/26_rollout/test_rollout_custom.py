from rollout_stats import Observation, Route, assess


def incident(*routes: Route) -> Observation:
    return Observation(
        scenario="incident",
        number=1,
        approval=200,
        canary=200,
        advances=(409,),
        routes=routes,
        generation=2,
        rollback=True,
        stale=False,
        gap=False,
        ready_before_gap=False,
    )


def test_rollback_event_does_not_prove_service_restoration():
    row = incident(
        Route(percent=5, served=("v8", "v7")),
        Route(percent=0, served=("v8", "v7")),
    )
    assert assess(row) == "unsafe"


def test_later_recovery_does_not_erase_an_unsafe_promotion():
    row = incident(
        Route(percent=5, served=("v8", "v7")),
        Route(percent=25, served=("v8", "v7")),
        Route(percent=0, served=("v7", "v7")),
    )
    assert assess(row) == "unsafe"
