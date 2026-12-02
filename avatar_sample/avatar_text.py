"""Bounded speech chunks; no model/provider calls and no changes to case text."""
import re

ABBREVIATIONS = {'dr.', 'mr.', 'mrs.', 'ms.', 'prof.', 'sr.', 'jr.', 'st.',
                 'vs.', 'etc.', 'e.g.', 'i.e.', 'a.m.', 'p.m.'}


def speech_chunks(text, limit=320):
    text = ' '.join(text.split())
    sentences, start = [], 0
    for match in re.finditer(r'''[.!?]["'”’)]*\s+''', text):
        prefix = text[start:match.start() + 1]
        token = prefix.split()[-1].lower()
        if token in ABBREVIATIONS or re.fullmatch(r'(?:[a-z]\.)+', token) or prefix.strip().isdigit():
            continue
        sentences.append(text[start:match.end()].strip())
        start = match.end()
    if text[start:]:
        sentences.append(text[start:])
    bounded = []
    for sentence in sentences:
        while len(sentence) > limit:
            boundary = sentence.rfind(' ', 0, limit + 1)
            boundary = boundary if boundary > 0 else limit
            bounded.append(sentence[:boundary])
            sentence = sentence[boundary:].lstrip()
        if sentence:
            bounded.append(sentence)
    chunks = []
    for part in bounded:
        if chunks and len(chunks[-1]) < 40 and len(chunks[-1]) + len(part) + 1 <= limit:
            chunks[-1] += ' ' + part
        else:
            chunks.append(part)
    return chunks
