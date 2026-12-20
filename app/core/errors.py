"""Domain exceptions shared by the iAnal controller, gates and API layer."""

from __future__ import annotations


class IAnalError(Exception):
    """Base error with a machine code, optional findings and HTTP status hint."""

    http_status = 400
    code = "ianal_error"

    def __init__(self, message: str, *, code: str | None = None, findings: list | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.findings = findings or []
        self.details = details or {}


class NotFoundError(IAnalError):
    http_status = 404
    code = "not_found"


class ValidationError(IAnalError):
    http_status = 422
    code = "validation_error"


class StoreError(IAnalError):
    http_status = 500
    code = "store_error"


class ConflictError(IAnalError):
    """State / revision / idempotency conflicts (HTTP 409)."""

    http_status = 409
    code = "conflict"


class StateTransitionError(ConflictError):
    code = "illegal_transition"


class GateRejected(IAnalError):
    """Request rejected by a deterministic gate (HTTP 422)."""

    http_status = 422
    code = "gate_rejected"


class CandidateFreezeError(GateRejected):
    code = "candidate_freeze_failed"


class BudgetExhausted(ConflictError):
    code = "budget_exhausted"

    def __init__(self, violations: list[str], message: str = "budget exhausted"):
        super().__init__(message, code="budget_exhausted", details={"violations": violations})
        self.violations = violations


class RecoveryError(ConflictError):
    code = "recovery_failed"

    def __init__(self, report: dict, message: str = "recovery reconciliation failed"):
        super().__init__(message, code="recovery_failed", details={"report": report})
        self.report = report


class InputChangedError(ConflictError):
    code = "input_changed"
