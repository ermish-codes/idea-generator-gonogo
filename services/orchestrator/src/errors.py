"""Orchestrator domain exceptions."""

from __future__ import annotations


class WorkflowError(Exception):
    """Raised when a workflow step encounters an unrecoverable error."""


class BudgetExceeded(Exception):
    """Raised when a run exceeds its configured budget limits."""


class UserDeclined(Exception):
    """Raised when a user declines a required human-in-the-loop approval."""


class InputRejected(WorkflowError):
    """Raised when user input fails the M12 input rail."""
