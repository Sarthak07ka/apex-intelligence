"""Isolated correction proposal. Not integrated or independently adjudicated."""
from research.events import seconds, classify


def classify_reviewed(candidate, context, session, reviewed_monaco_keys):
    """Require exact externally reviewed keys to inherit Monaco corroboration."""
    if seconds(candidate.get('date')) is None:
        return 'unresolved', 'invalid_timestamp', None
    result = classify(candidate, context, session)
    key = (candidate['date'],candidate.get('overtaking_driver_number'),
           candidate.get('overtaken_driver_number'),candidate.get('position'))
    if session == 9523 and result[0] == 'corroborated_on_track_pass' and key not in reviewed_monaco_keys:
        return 'unresolved', 'unreviewed_candidate_key', None
    return result
