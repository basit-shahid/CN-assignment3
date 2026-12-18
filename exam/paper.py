"""Helpers for the question paper."""


def padded_paper(paper, pad_bytes):
    """Return the paper, optionally with one large filler question.

    Used only by the transport experiments to study large downloads. The
    padded paper must still fit in one protocol frame.
    """
    if pad_bytes <= 0:
        return paper
    return list(paper) + [{"qid": "q-pad", "text": "x" * pad_bytes}]
