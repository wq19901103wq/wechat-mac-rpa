"""Capture draft material and bind RPA tracing for in-process DH review."""

import json
from contextlib import contextmanager
from functools import partial

if __package__:
    from . import pipeline_log
    from .dh_review import default_repository, load_review

    _review = load_review(default_repository())
    ContextPrefetch = partial(_review.ContextPrefetch, trace=pipeline_log)
    ReviewPrefetch = partial(_review.ReviewPrefetch, trace=pipeline_log)
    review_replies = partial(_review.review_replies, trace=pipeline_log)
    shared_review_prompt = _review.shared_review_prompt


class _RecordingClient:
    def __init__(self, client, messages, on_messages):
        self._client, self._messages = client, messages
        self._on_messages = on_messages

    def __getattr__(self, name):
        return getattr(self._client, name)

    def chat(self, messages, *args, **kwargs):
        self._messages[:] = json.loads(json.dumps(messages, ensure_ascii=False))
        if self._on_messages is not None:
            self._on_messages(self._messages)
        return self._client.chat(messages, *args, **kwargs)


@contextmanager
def capture_generation(clients, on_messages=None):
    messages = []
    original = dict(clients)
    try:
        clients.update({key: _RecordingClient(client, messages, on_messages) for key, client in original.items()})
        yield messages
    finally:
        clients.update(original)
