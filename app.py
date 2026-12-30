import uuid
import random
import streamlit as st
from datetime import datetime
from database import QUERIES, RESPONSES, RANKING_TASKS, CONDITIONS   # CHANGED: streamlit_sortables is not needed anymore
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

# NEW: TEST MODE. True = every phase shows only 2 examples, no attention check, and a banner is shown.
# In test mode there is also NO attention check (repeated question). Set it back to False before the real study!
TEST_MODE = True

NUM_TRIALS_PHASE1 = 2 if TEST_MODE else 10   # CHANGED: only 2 examples in test mode
NUM_TRIALS_PHASE2 = 2 if TEST_MODE else 10   # CHANGED: only 2 examples in test mode
NUM_RESPONSES_TO_RANK = len(CONDITIONS)  # 5 versions per answer
MIN_GAP_BETWEEN_REPEATS = 2

if NUM_TRIALS_PHASE1 > len(RESPONSES[GROUPS[0]]) or NUM_TRIALS_PHASE2 > len(RANKING_TASKS):
    st.error("NUM_TRIALS is larger than the data in database.py")
    st.stop()

if not TEST_MODE and (NUM_TRIALS_PHASE1 < MIN_GAP_BETWEEN_REPEATS or NUM_TRIALS_PHASE2 < MIN_GAP_BETWEEN_REPEATS):   # CHANGED: not needed in test mode
    st.error("NUM_TRIALS must be at least MIN_GAP_BETWEEN_REPEATS")
    st.stop()


# HTML RENDERING
# The text is HTML-escaped in database.py, only our <span> styles are raw HTML.

def show_html(html):
    st.markdown(
        '<div style="padding:1rem;border-radius:0.5rem;line-height:1.7;'   # CHANGED: line-height gives the small label room
        f'background:rgba(28,131,225,0.1);">{html}</div>',
        unsafe_allow_html=True,
    )


# NEW: CSS that keeps the right column (the response) in view while the participant scrolls
# through the rating questions on the left. It only has a visual effect; if a browser does not
# support it, the page simply scrolls normally.
STICKY_CSS = """
<style>
div[data-testid="stColumn"]:has(.sticky-marker),
div[data-testid="column"]:has(.sticky-marker) {
    position: sticky;
    top: 3.5rem;
    align-self: flex-start;
}
</style>
"""


# NEW: scrolls the page back to the top. It is called once per run with a "token" that changes
# whenever a NEW page is shown (new phase, new trial, new stage). Because the token is part of the
# script, the browser only runs it when the page really changes - not when a participant just clicks
# an answer, so the page does not jump while rating or ranking.
def scroll_to_top(token):
    js = f"""<script>
    // page: {token}
    const goTop = () => {{
        // inside an iframe (old Streamlit) the page is window.parent, otherwise it is the document itself
        const doc = (window.parent && window.parent !== window) ? window.parent.document : document;
        // the scrolling part of the page has a different tag/name in different Streamlit versions
        const selectors = ['[data-testid="stMain"]', 'section.main', '.main', '[data-testid="stAppViewContainer"]'];
        selectors.forEach((sel) => {{
            const el = doc.querySelector(sel);
            if (el) {{ el.scrollTo(0, 0); }}
        }});
        window.scrollTo(0, 0);
    }};
    goTop();
    setTimeout(goTop, 150);
    </script>"""
    if hasattr(st, "iframe"):   # current Streamlit versions
        st.iframe(js, height=1)
    else:   # older Streamlit versions
        import streamlit.components.v1 as components
        components.html(js, height=0)


# PARTICIPANT ID

if "pid" not in st.session_state:
    if TEST_MODE:   # NEW: in test mode always use a fresh test ID, so tests never block each other
        st.session_state.pid = f"test_{uuid.uuid4().hex[:8]}"
    else:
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
    seq = list(range(n))
    if TEST_MODE:   # NEW: in test mode there is no attention check (no repeated question)
        return seq
    rng = random.Random(seed_text)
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


# CHANGED: the scale is now shown ONCE as a header row on top of the rating page.
# Every statement then only gets the options 1-7.
LIKERT_LABELS = [
    "Strongly disagree",
    "Disagree",
    "Somewhat disagree",
    "Neither agree nor disagree",
    "Somewhat agree",
    "Agree",
    "Strongly agree",
]
LIKERT_VALUES = [1, 2, 3, 4, 5, 6, 7]

# NEW: makes the 7 options of every statement sit in 7 equally wide cells, exactly under the
# header labels (an orderly grid without any lines).
LIKERT_CSS = """
<style>
.likert-head {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    text-align: center;
    font-size: 0.75rem;
    line-height: 1.2;
    opacity: 0.75;
    padding-bottom: 0.3rem;
}
div[class*="st-key-lk_"],
div[class*="st-key-lk_"] [data-testid="stRadio"] {
    width: 100% !important;
}
div[class*="st-key-lk_"] div[role="radiogroup"] {
    display: grid !important;
    grid-template-columns: repeat(7, 1fr);
    gap: 0;
    width: 100%;
}
div[class*="st-key-lk_"] div[role="radiogroup"] label {
    margin-right: 0;
}
div[class*="st-key-lk_"] div[role="radiogroup"] label > div {
    justify-content: center !important;
}
/* invisible spacer as wide as the circle + its gap: puts the NUMBER exactly in the middle of the cell,
   directly under the centre of the header label (the circle sits to the left of the number) */
div[class*="st-key-lk_"] div[role="radiogroup"] label > div::after {
    content: "";
    flex: 0 0 14px;
}
</style>
"""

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

def show_rate_stage(query, response):   # CHANGED: now also gets the question and the response
    page = st.session_state.page
    item = st.session_state.seq1[page - 1]
    is_repeat = item in st.session_state.seq1[:page - 1]

    st.markdown(STICKY_CSS, unsafe_allow_html=True)   # NEW: activates the "stay in view" style

    left, right = st.columns([5, 4], gap="small")   # CHANGED: left part is wider and fills its space, so there is no big gap to the response

    with right:   # NEW: the response stays visible on the right while rating
        st.markdown('<div class="sticky-marker"></div>', unsafe_allow_html=True)   # marks this column for the CSS
        st.write("**The question:**")
        st.info(query)
        st.write("**The response:**")
        show_html(response)

    with left:   # CHANGED: everything of the old rate stage is now inside the left column
        st.markdown(LIKERT_CSS, unsafe_allow_html=True)   # NEW: grid style for the rating rows

        # NEW: header row with the descriptions of the scale (shown only once, on top)
        head_label, head_scale = st.columns([3, 7])
        with head_scale:
            st.markdown(
                '<div class="likert-head">'
                + "".join(f"<div>{label}</div>" for label in LIKERT_LABELS)
                + "</div>",
                unsafe_allow_html=True,
            )

        # CHANGED: one row per statement: the statement on the left, the options 1-7 next to it
        answers = {}

        for key, text in QUESTIONS.items():
            label_col, scale_col = st.columns([3, 7], vertical_alignment="center")
            with label_col:
                st.write(text)
            with scale_col:
                answers[key] = st.radio(
                    text,
                    LIKERT_VALUES,
                    index=None,
                    horizontal=True,
                    key=f"lk_{page}_{key}",
                    label_visibility="collapsed",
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
                "informative": int(answers["informative"]),
                "coherence": int(answers["coherence"]),
                "understandable": int(answers["understandable"]),
                "flow": int(answers["flow"]),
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

# NEW: called when a rank button is clicked. Clicking the rank an answer already has removes it again.
def set_rank(page2, shown_pos, r):
    ranks = st.session_state[f"ranks_{page2}"]
    ranks[shown_pos] = None if ranks[shown_pos] == r else r


def show_rank_stage(task):
    page2 = st.session_state.page2
    item = st.session_state.seq2[page2 - 1]
    is_repeat = item in st.session_state.seq2[:page2 - 1]

    # NEW: show the question the answer belongs to
    st.write("**Imagine you ask a large language model the following question:**")
    st.info(task["instruction"].removeprefix("Query: "))

    st.write(   # CHANGED: new explanation (no more dragging)
        f"**Rank the {NUM_RESPONSES_TO_RANK} responses: click a rank under each response. "
        f"1 = best, {NUM_RESPONSES_TO_RANK} = worst. Every rank can only be used once; "
        "click a chosen rank again to take it back.**"
    )

    order = get_order(page2)

    letters = [
        chr(ord("A") + i)
        for i in range(NUM_RESPONSES_TO_RANK)
    ]

    # NEW: the chosen rank of every response (None = not chosen yet), remembered per round
    if f"ranks_{page2}" not in st.session_state:
        st.session_state[f"ranks_{page2}"] = [None] * NUM_RESPONSES_TO_RANK
    ranks = st.session_state[f"ranks_{page2}"]

    # CHANGED: the responses are shown in rows of 3 (A B C / D E), each one in its own framed box
    # with the letter on top and the rank buttons below, and a gap between the rows.
    NUM_COLS = 3

    for row_start in range(0, NUM_RESPONSES_TO_RANK, NUM_COLS):
        cols = st.columns(NUM_COLS)

        for offset in range(NUM_COLS):
            shown_pos = row_start + offset
            if shown_pos >= NUM_RESPONSES_TO_RANK:
                break

            with cols[offset]:
                with st.container(border=True):   # NEW: frame, so the letter clearly belongs to its text
                    st.write(f"**Response {letters[shown_pos]}**")
                    show_html(task["responses"][order[shown_pos]])

                    st.write("Your rank:")
                    button_cols = st.columns(NUM_RESPONSES_TO_RANK)

                    for r in range(1, NUM_RESPONSES_TO_RANK + 1):
                        # a rank that another response already has is greyed out
                        taken_by_other = any(
                            ranks[j] == r
                            for j in range(NUM_RESPONSES_TO_RANK)
                            if j != shown_pos
                        )
                        button_cols[r - 1].button(
                            str(r),
                            key=f"rk_{page2}_{shown_pos}_{r}",
                            type="primary" if ranks[shown_pos] == r else "secondary",
                            disabled=taken_by_other,
                            on_click=set_rank,
                            args=(page2, shown_pos, r),
                            use_container_width=True,
                        )

        # NEW: empty space between the rows
        st.markdown('<div style="height:1.5rem"></div>', unsafe_allow_html=True)

    valid = (
        all(r is not None for r in ranks)
        and len(set(ranks)) == NUM_RESPONSES_TO_RANK
    )   # CHANGED: valid = every response has a rank and no rank is used twice

    if not valid:
        st.caption("Please choose a rank for every response.")

    if st.button(
        "Continue",
        disabled=not valid,
        key=f"continue_rank_{page2}"
    ):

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
                "rank": ranks[shown_pos],   # CHANGED: rank comes from the buttons
                "timestamp": ranking_timestamp,
            })

        save_ranking(rows)

        st.session_state.page2 += 1

        st.rerun()


# MAIN APP

st.title("User Study")

if TEST_MODE:   # NEW: orange banner so you never forget that test mode is on
    st.warning("TEST MODE: only 2 examples per phase and no attention check. Set TEST_MODE = False in app.py before the real study.")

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
            show_rate_stage(query, response)   # CHANGED: passes question and response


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


# NEW: every new page starts at the top. The token changes whenever the participant gets to a new page.
scroll_to_top(
    f"{st.session_state.phase}|{st.session_state.page}|{st.session_state.stage}"
    f"|{st.session_state.page2}|{st.session_state.stage2}"
)