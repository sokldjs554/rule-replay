"""Run the original tests against the integrated release decision."""

from rule_replay.release.gate import Approval, Check, Decision, Reason, Request, Status, evaluate

__all__ = ["Approval", "Check", "Decision", "Reason", "Request", "Status", "evaluate"]
