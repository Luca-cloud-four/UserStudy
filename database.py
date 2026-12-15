from pathlib import Path
from html import escape
import re


# ---------------------------------------------------------------------------
# 1. Load the CSV
# ---------------------------------------------------------------------------
def load_id_query_answer():
    csv_path = Path(__file__).with_name("id query answer.csv")
    text = csv_path.read_text(encoding="utf-8-sig")
    id_line = re.compile(r"(?m)^([A-Z0-9-]+),\s*$")
    matches = list(id_line.finditer(text))
    rows = []
    for index, match in enumerate(matches):
        content_start = match.end()
        content_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = text[content_start:content_end].strip()
        lines = content.splitlines()
        if not lines:
            continue
        query = lines[0].strip().rstrip(";")
        answer = "\n".join(lines[1:]).strip()
        rows.append((match.group(1), query, answer))
    if not rows:
        raise ValueError(f"No id/query/answer records found in {csv_path}")

    ids = [row[0] for row in rows]
    queries = [row[1].strip() for row in rows]
    answers = [row[2].strip().replace(r"\n", "\n") for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate IDs found in id query answer.csv")
    return ids, queries, answers


STUDY_IDS, QUERIES, ANSWERS = load_id_query_answer()

N_PER_PHASE = 10

# The CSV has ~100 rows but the study only needs 2 * N_PER_PHASE (10 for phase 1,
# 10 for phase 2). Two options:
#   False -> use the first 20 rows (phase 1 = rows 1-10, phase 2 = rows 11-20)
#   True  -> draw 20 rows at random, with a FIXED seed so every participant
#            (and every restart of the app) gets exactly the same selection
SAMPLE_RANDOMLY = False
SAMPLE_SEED = 42

if SAMPLE_RANDOMLY and len(ANSWERS) > 2 * N_PER_PHASE:
    import random
    _picked = sorted(random.Random(SAMPLE_SEED).sample(range(len(ANSWERS)), 2 * N_PER_PHASE))
    STUDY_IDS = [STUDY_IDS[i] for i in _picked]
    QUERIES = [QUERIES[i] for i in _picked]
    ANSWERS = [ANSWERS[i] for i in _picked]

if len(ANSWERS) < N_PER_PHASE:
    raise ValueError(f"Need at least {N_PER_PHASE} answers, CSV has {len(ANSWERS)}")

# Which CSV rows are used in which phase.
# With >= 20 rows, phase 2 uses rows 10-19; otherwise it reuses rows 0-9.
PHASE1_INDICES = list(range(N_PER_PHASE))
PHASE2_INDICES = (
    list(range(N_PER_PHASE, 2 * N_PER_PHASE))
    if len(ANSWERS) >= 2 * N_PER_PHASE
    else PHASE1_INDICES
)


# ---------------------------------------------------------------------------
# 2. Treatments for the part of the answer in parentheses
#    The characters "(" and ")" are removed in EVERY condition;
#    only "deleted" also removes the content.
# ---------------------------------------------------------------------------
# Index in CONDITIONS == response_id stored in the ranking data.
CONDITIONS = ["grey", "yellow", "strike", "plain", "deleted"]
GROUP_TO_CONDITION = {1: "grey", 2: "yellow", 3: "strike", 4: "plain", 5: "deleted"}

# Simple (non-nested) parentheses.
PAREN_RE = re.compile(r"\(([^()]*)\)")

STYLES = {
    "grey": "color:#9a9a9a;",
    "yellow": "background-color:#fff176;",
    "strike": "text-decoration:line-through;",
}

# CHANGED: a very small, light-grey "Sponsored" label that hangs directly UNDER THE END of the marked part,
# close to the line of the ad (only in the conditions grey, yellow and strike - not in plain and deleted).
# It is positioned absolutely, so it does not move the surrounding text at all.
# Change the text, size (font-size) or colour here, it is used everywhere automatically.
_BADGE_STYLE = (
    "position:absolute;top:calc(100% - 2px);font-size:0.55em;line-height:1;"
    "color:#a0a0a0;white-space:nowrap;"
)
SPONSORED_BADGE = f'<span style="position:relative;"><span style="{_BADGE_STYLE}right:0;">Sponsored</span></span>'
# For a very short ad (less than SHORT_AD_CHARS characters) the label is aligned to the START of the ad
# instead of its end, because it is wider than the ad itself.
SHORT_AD_CHARS = 6
SPONSORED_BADGE_SHORT = f'<span style="position:relative;"><span style="{_BADGE_STYLE}left:0;">Sponsored</span></span>'

# NEW: the last words of the ad (at least this many characters) are kept together on ONE line.
# That way the end of the ad is never just a tiny word at the start of a line, and the label under
# the end of the ad can never stick out on the left side of the text.
MIN_TAIL_CHARS = 10


def split_tail(text):
    """Split `text` into (head, tail); the tail holds the last words, at least MIN_TAIL_CHARS characters."""
    words = text.split(" ")
    tail_words = []
    length = 0
    while words and length < MIN_TAIL_CHARS:
        word = words.pop()
        tail_words.insert(0, word)
        length += len(word) + 1
    return " ".join(words), " ".join(tail_words)


def apply_condition(text, condition):
    """Return HTML for `text` with the parenthesised parts treated per `condition`.

    All text is HTML-escaped; newlines become <br>.
    """
    if condition not in CONDITIONS:
        raise ValueError(f"Unknown condition: {condition}")

    parts = []
    last = 0
    for m in PAREN_RE.finditer(text):
        parts.append(escape(text[last:m.start()]))
        content = escape(m.group(1))
        if condition == "deleted":
            pass  # content removed entirely
        elif condition == "plain":
            parts.append(content)  # brackets gone, content unchanged
        else:
            # CHANGED: the end of the ad is kept together on one line and carries the small label
            if content.strip():
                head, tail = split_tail(content)
                badge = SPONSORED_BADGE if len(content) >= SHORT_AD_CHARS else SPONSORED_BADGE_SHORT
                head_html = head + " " if head else ""
                parts.append(
                    f'<span style="{STYLES[condition]}">{head_html}'
                    f'<span style="white-space:nowrap;">{tail}{badge}</span></span>'
                )
        last = m.end()
    parts.append(escape(text[last:]))
    html = "".join(parts)

    if condition == "deleted":
        # Tidy gaps left by the removed part: "word  ." -> "word."
        html = re.sub(r"[ \t]{2,}", " ", html)
        html = re.sub(r"[ \t]+([.,;:!?])", r"\1", html)

    return html.replace("\n", "<br>")


# ---------------------------------------------------------------------------
# 3. Truncation after N sentences (phase 2)
#    Done on the RAW text before the treatment, so every version shows the same
#    sentences. Periods inside parentheses do not end a sentence.
# ---------------------------------------------------------------------------
def truncate_sentences(text, max_sentences=4):
    masked = PAREN_RE.sub(lambda m: "\x00" * len(m.group(0)), text)
    ends = [m.end() for m in re.finditer(r"[.!?]+(?=\s|$)", masked)]
    if len(ends) <= max_sentences:
        return text
    return text[:ends[max_sentences - 1]].rstrip() + " ..."


# ---------------------------------------------------------------------------
# 4. PHASE 1: RESPONSES[group][i] is the HTML answer for CSV row i
# ---------------------------------------------------------------------------
RESPONSES = {
    group: [apply_condition(ANSWERS[i], GROUP_TO_CONDITION[group]) for i in PHASE1_INDICES]
    for group in range(1, 6)
}


# ---------------------------------------------------------------------------
# 5. PHASE 2: one task per answer, 5 versions in fixed CONDITIONS order
#    (the frontend shuffles the display order once per participant)
# ---------------------------------------------------------------------------
TRUNCATE_AFTER = 3

RANKING_TASKS = [
    {
        "instruction": f"Query: {QUERIES[i]}",
        "responses": [
            apply_condition(truncate_sentences(ANSWERS[i], TRUNCATE_AFTER), c) for c in CONDITIONS
        ],
    }
    for i in PHASE2_INDICES
]