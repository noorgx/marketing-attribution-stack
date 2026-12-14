"""Errors shared by use cases and adapters."""


class RetryableError(Exception):
    """Temporary failure: network, timeout, 429, 5xx. The queue redelivers with backoff."""


class PermanentError(Exception):
    """The message can never succeed as is (bad payload, rejected by the API). Goes to the DLQ at once."""
