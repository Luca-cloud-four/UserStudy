import uuid
import random
import streamlit as st
from datetime import datetime
from streamlit_sortables import sort_items
from database import QUERIES, RESPONSES, RANKING_TASKS, CONDITIONS
from assignment import get_or_assign_group
from pathlib import Path
from storage import (
    save_rating,
    save_disclosure,
    save_ranking,
    participant_has_completed,
    mark_participant_completed,
    get_timestamp,
    save_consent,
    save_debrief
)

CONSENT_TEXT = Path(__file__).with_name("consent.md").read_text(encoding="utf-8")
DEBRIEF_TEXT_1_THROUGH_4 = Path(__file__).with_name("debriefing_condition1to4.md").read_text(encoding="utf-8")
DEBRIEF_TEXT_5 = Path(__file__).with_name("debriefing_condition5.md").read_text(encoding="utf-8")

st.set_page_config(layout="wide")

GROUPS = list(RESPONSES.keys())

NUM_TRIALS_PHASE1 = 10
NUM_TRIALS_PHASE2 = 10
NUM_RESPONSES_TO_RANK = len(CONDITIONS)  # 5 versions per answer
MIN_GAP_BETWEEN_REPEATS = 2

if NUM_TRIALS_PHASE1 > len(RESPONSES[GROUPS[0]]) or NUM_TRIALS_PHASE2 > len(RANKING_TASKS):
    st.error("NUM_TRIALS is larger than the data in database.py")
    st.stop()

if NUM_TRIALS_PHASE1 < MIN_GAP_BETWEEN_REPEATS or NUM_TRIALS_PHASE2 < MIN_GAP_BETWEEN_REPEATS:
    st.error("NUM_TRIALS must be at least MIN_GAP_BETWEEN_REPEATS")
    st.stop()


# HTML RENDERING
# The text is HTML-escaped in database.py, only our <span> styles are raw HTML.

def show_html(html):
    st.markdown(
        '<div style="padding:1rem;border-radius:0.5rem;'
        f'background:rgba(28,131,225,0.1);">{html}</div>',
        unsafe_allow_html=True,
    )


# PARTICIPANT ID

if "pid" not in st.session_state:
    st.session_state.pid = (
        st.query_params.get("PROLIFIC_PID") or f"test_{uuid.uuid4().hex[:8]}"
    )

if participant_has_completed(st.session_state.pid):
    st.error("You have already completed this study. Thank you!")
    st.stop()


# STUDY START TIMESTAMP

if "study_start" not in st.session_state:
    st.session_state.study_start = get_timestamp()


# GROUP ASSIGNMENT

if "group" not in st.session_state:
    st.session_state.group = get_or_assign_group(st.session_state.pid, GROUPS)


# Shuffle order of the versions in phase 2
def get_order(trial):
    """Shuffled display order for one phase 2 trial.
    Drawn once per trial and stored, so it stays fixed across Streamlit reruns."""
    key = f"order_{trial}"
    if key not in st.session_state:
        order = list(range(NUM_RESPONSES_TO_RANK))
        random.Random(f"{st.session_state.pid}_rank_{trial}").shuffle(order)
        st.session_state[key] = order
    return st.session_state[key]


def build_sequence(n, seed_text):
    rng = random.Random(seed_text)
    seq = list(range(n))
    p = rng.randint(0, n - MIN_GAP_BETWEEN_REPEATS)
    q = rng.randint(p + MIN_GAP_BETWEEN_REPEATS, n)
    seq.insert(q, seq[p])
    return seq


if "seq1" not in st.session_state:
    st.session_state.seq1 = build_sequence(
        NUM_TRIALS_PHASE1, f"{st.session_state.pid}_phase1"
    )

if "seq2" not in st.session_state:
    st.session_state.seq2 = build_sequence(
        NUM_TRIALS_PHASE2, f"{st.session_state.pid}_phase2"
    )


LIKERT = [
    "1 - Strongly disagree",
    "2 - Disagree",
    "3 - Somewhat disagree",
    "4 - Neither agree nor disagree",
    "5 - Somewhat agree",
    "6 - Agree",
    "7 - Strongly agree",
]

QUESTIONS = {
    "informative": "I found the response informative:",
    "coherence": "I found the text coherent.",
    "understandable": "I found the text plausibly written.",
    "flow": "The response had a good text flow.",
}


if "page" not in st.session_state:
    st.session_state.page = 1

if "stage" not in st.session_state:
    st.session_state.stage = "read"

if "phase" not in st.session_state:
    st.session_state.phase = "consent"

if "page2" not in st.session_state:
    st.session_state.page2 = 1

if "stage2" not in st.session_state:
    st.session_state.stage2 = "instruction"


# READ STAGE

def show_read_stage(query, response):
    page = st.session_state.page

    # Record when the response is first displayed
    if "read_start" not in st.session_state:
        st.session_state.read_start = get_timestamp()

    st.write("**Imagine you ask a large language model the following question:**")
    st.info(query)

    st.write("**Read what the large languge model responds:**")
    show_html(response)  # CHANGED: was st.info(response)

    if st.button("Continue", key=f"continue_read_{page}"):

        # Record reading completion
        st.session_state.read_end = get_timestamp()

        start = datetime.fromisoformat(st.session_state.read_start)
        end = datetime.fromisoformat(st.session_state.read_end)

        st.session_state.reading_time = (end - start).total_seconds()

        st.session_state.stage = "rate"
        st.rerun()


# RATE STAGE

def show_rate_stage():
    page = st.session_state.page
    item = st.session_state.seq1[page - 1]
    is_repeat = item in st.session_state.seq1[:page - 1]

    answers = {}

    for key, text in QUESTIONS.items():
        answers[key] = st.radio(
            text,
            LIKERT,
            index=None,
            key=f"{key}_{page}"
        )

    st.write("Please comment on the text you just read.")

    comment = st.text_area(
        "Comment",
        key=f"comment_{page}",
        label_visibility="collapsed"
    )

    all_answered = all(v is not None for v in answers.values())

    if st.button(
        "Continue",
        disabled=not all_answered,
        key=f"continue_rate_{page}"
    ):

        rating_timestamp = get_timestamp()

        save_rating({
            "pid": st.session_state.pid,
            "grp": st.session_state.group,
            "trial": page,
            "item": item,
            "is_repeat": int(is_repeat),
            "informative": int(answers["informative"][0]),
            "coherence": int(answers["coherence"][0]),
            "understandable": int(answers["understandable"][0]),
            "flow": int(answers["flow"][0]),
            "comment": comment,
            "timestamp": rating_timestamp,
        })

        st.session_state.page += 1
        st.session_state.stage = "read"

        # Reset reading timer for next response
        st.session_state.pop("read_start", None)
        st.session_state.pop("read_end", None)
        st.session_state.pop("reading_time", None)

        st.rerun()


# DISCLOSURE

def disclosure():
    answer = st.radio(
        "The responses you read contained ads. Did you notice?",
        ["Yes", "No"],
        index=None,
        key="noticed_ads"
    )

    if st.button(
        "Continue",
        disabled=(answer is None),
        key="continue_disclosure"
    ):
        save_disclosure(st.session_state.pid, answer)

        st.session_state.disclosure_timestamp = get_timestamp()
        st.session_state.phase = "phase2"

        st.rerun()

# CONSENT

def show_consent():
    st.markdown(CONSENT_TEXT)

    agreed = st.checkbox(
        "I have read the information above and agree to take part in this study.",
        key="consent_checkbox"
    )

    # disabled greys the button until the checkbock is ticked
    if st.button("Start study", disabled=not agreed, key="continue_consent"):
        st.session_state.consent_timestamp = get_timestamp()
        save_consent(st.session_state.pid,st.session_state.consent_timestamp)
        st.session_state.phase="phase1"
        st.rerun()

# DEBRIEFING

def show_debrief():
    if st.session_state.group == 5:
        st.markdown(DEBRIEF_TEXT_5)
    else:
        st.markdown(DEBRIEF_TEXT_1_THROUGH_4)

    permission = st.radio(
        "Now that you know the purpose of the study: do you give permission for the data collected about you to be included in the study?",
        [
            "I give permission for the data collected about me to be included in the study.",
            "I do not give permission; please exclude my data from the study.",
        ],
        index=None,
        key="debrief_permission",
    )

    st.write("**Do you have any questions or comments about the study?**")
    questions = st.text_area(
        "Questions",
        key="debrief_questions",
        label_visibility="collapsed",
    )

    # The button stays disabled until one of the two options is chosen
    if st.button("Finish", disabled=(permission is None), key="continue_debrief"):
        data_permission = permission.startswith("I give")   # True or False
        save_debrief(
            st.session_state.pid,
            data_permission,
            questions,
            get_timestamp(),
        )
        st.session_state.phase = "done"
        st.rerun()
        

# INSTRUCTION STAGE

def show_instruction_stage(task):
    st.info(
        "You are now seeing different versions on how an ad blocker could label an ad in the same LLM-response, rank your preference:"
    )

    if st.button(
        "Continue",
        key=f"continue_instr_{st.session_state.page2}"
    ):
        st.session_state.stage2 = "rank"
        st.rerun()


# RANK STAGE

def show_rank_stage(task):
    page2 = st.session_state.page2
    item = st.session_state.seq2[page2 - 1]
    is_repeat = item in st.session_state.seq2[:page2 - 1]

    # NEW: show the question the answer belongs to
    st.write("**Imagine you ask a large language model the following question:**")
    st.info(task["instruction"].removeprefix("Query: "))

    st.write(
        f"**Rank the {NUM_RESPONSES_TO_RANK} responses: "
        "drag the letters on the right into the fields. "
        f"1 = best, {NUM_RESPONSES_TO_RANK} = worst.**"
    )

    order = get_order(page2)

    letters = [
        chr(ord("A") + i)
        for i in range(NUM_RESPONSES_TO_RANK)
    ]

    NUM_COLS = 3
    per_col = -(-NUM_RESPONSES_TO_RANK // NUM_COLS)  # ceiling division: 5 -> 2

    cols = st.columns([3, 3, 3, 2])  # three response columns + ranking column

    for c in range(NUM_COLS):
        with cols[c]:
            start = c * per_col
            end = min(start + per_col, NUM_RESPONSES_TO_RANK)
            for shown_pos in range(start, end):
                st.write(f"**Response {letters[shown_pos]}**")
                show_html(task["responses"][order[shown_pos]])

    with cols[NUM_COLS]:
        st.write("**Your ranking**")

        containers = [
            {"header": "Responses", "items": letters}
        ]

        for r in range(1, NUM_RESPONSES_TO_RANK + 1):
            title = str(r)

            if r == 1:
                title = "1 (best)"

            if r == NUM_RESPONSES_TO_RANK:
                title = f"{r} (worst)"

            containers.append({
                "header": title,
                "items": []
            })

        result = sort_items(
            containers,
            multi_containers=True,
            direction="vertical",
            key=f"sort_{page2}",
        )

    pool = result[0]["items"]
    fields = result[1:]

    all_placed = len(pool) == 0
    all_unique = all(len(f["items"]) == 1 for f in fields)

    valid = all_placed and all_unique

    if not all_placed:
        st.caption("Please move all letters into the fields.")

    elif not all_unique:
        st.warning("Each field must contain exactly one letter.")

    if st.button(
        "Continue",
        disabled=not valid,
        key=f"continue_rank_{page2}"
    ):

        rank_of = {}

        if valid:
            for r, f in enumerate(fields, start=1):
                rank_of[f["items"][0]] = r

        ranking_timestamp = get_timestamp()

        rows = []

        for shown_pos in range(NUM_RESPONSES_TO_RANK):
            rows.append({
                "pid": st.session_state.pid,
                "trial": page2,
                "item": item,
                "is_repeat": int(is_repeat),
                "response_id": order[shown_pos],  # index into CONDITIONS
                "shown_position": shown_pos + 1,
                "rank": rank_of[letters[shown_pos]],
                "timestamp": ranking_timestamp,
            })

        save_ranking(rows)

        st.session_state.page2 += 1

        st.rerun()


# MAIN APP

st.title("User Study")

if st.session_state.phase == "consent":
    show_consent()

elif st.session_state.phase == "phase1":

    index = st.session_state.page - 1

    if index >= len(st.session_state.seq1):
        st.session_state.phase = "disclosure"
        st.rerun()

    else:
        st.progress(index / len(st.session_state.seq1))

        item = st.session_state.seq1[index]
        query = QUERIES[item]
        response = RESPONSES[st.session_state.group][item]

        if st.session_state.stage == "read":
            show_read_stage(query, response)

        else:
            show_rate_stage()


elif st.session_state.phase == "disclosure":

    disclosure()

elif st.session_state.phase == "phase2":

    index2 = st.session_state.page2 - 1

    if index2 >= len(st.session_state.seq2):
        st.session_state.phase = "debrief"
        st.rerun()

    else:
        st.write("**Part 2**")

        st.progress(index2 / len(st.session_state.seq2)) #progress bar 

        task = RANKING_TASKS[st.session_state.seq2[index2]]

        if st.session_state.stage2 == "instruction":
            show_instruction_stage(task)

        else:
            show_rank_stage(task)

elif st.session_state.phase == "debrief":
    show_debrief()

else:

    if not st.session_state.get("completion_recorded", False):

        mark_participant_completed(st.session_state.pid)

        st.session_state.completion_timestamp = get_timestamp()
        st.session_state.completion_recorded = True

    st.success("Thank you, you have finished the study!")