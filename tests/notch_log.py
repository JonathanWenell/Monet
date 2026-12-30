"""Read snapshots while Plasma is still appending to the test session log."""
import json


def notch_states(path):
    # A read can end in the middle of a JSON record or even a UTF-8 character.
    # Commit only newline-terminated records and let malformed records fail.
    for line in reversed(path.read_bytes().split(b"\n")[:-1]):
        _, marker, payload = line.partition(b"MONET_LIVE_STATE ")
        if marker:
            yield json.loads(payload)


def latest_notch_state(path):
    return next(notch_states(path), {})
