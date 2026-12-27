"""Exceptions shared by the core layer."""


class SourceError(Exception):
    """A source problem whose message is safe to show directly to the user."""


class Cancelled(Exception):
    """Raised internally when a running search has been superseded/cancelled."""
