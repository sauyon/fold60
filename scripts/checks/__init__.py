"""Shared diagnostics for the release checks."""


class VerificationError(ValueError):
    pass


def fail(message):
    raise VerificationError(message)


def ok(msg):
    print(f"  [PASS] {msg}")
