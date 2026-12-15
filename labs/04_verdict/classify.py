"""Run the submitted checks against the reviewed implementation."""

from rule_replay.verdict.classify import Assessment, Kind, Obligation, Verdict, classify

__all__ = ["Assessment", "Kind", "Obligation", "Verdict", "classify"]
