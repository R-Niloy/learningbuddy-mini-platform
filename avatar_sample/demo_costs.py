"""Inert accounting adapter for the standalone coordination sample."""
from contextlib import contextmanager


@contextmanager
def scope(_folder):
    yield


def begin(*_args, **_kwargs):
    return None


def gpu_result(*_args, **_kwargs):
    return None
