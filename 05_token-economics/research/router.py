"""Model routing: which model answers which question.

Two strategies (research/configs.py chooses between them):

- route(question): a router. Decides BEFORE running, from the question alone, and runs one model.
  It may not look at the dataset's metadata (category, answerable): in production nobody labels the questions.
- needs_escalation(result): a cascade. The cheap model answers first; cheap checks in code decide whether the answer
  is good enough, and if not, the same question runs again on the stronger model. A cascade pays twice for every
  question it escalates, so the checks must be cheap and must not escalate too often.

The checks may use what the run recorded (result["citations"], result["fetched"], result["report"]), never the
expected answer: in production there is none.
"""
import re

from research.corpus import corpus
from research.llm import GAP, split_parts
from research.pricing import HAIKU, SONNET


def route(question: str) -> str:
    """Returns the model for this question: HAIKU for questions a small model handles well, SONNET otherwise.
    Start by running the all-Haiku configuration (python bench.py --config haiku) and reading, per category,
    where Haiku fails. Then write rules that send those questions to Sonnet. Look at the questions themselves
    (evals/tasks.jsonl): what do the hard ones have in common?"""
    # 1. several parts: Haiku answers a multi-part question as if it had one part (synthesis: y01, m05)
    if len(split_parts(question)) > 1:
        return SONNET
    # 2. prices, fees and warranty periods: the documents that were superseded (price list 2024, warranty 2023),
    #    and Haiku half the time cites the old one (stale: t01, m06)
    if STALE_PRONE.search(question):
        return SONNET
    return HAIKU


# words of questions whose answer lives in a document that has an older, superseded version
STALE_PRONE = re.compile(r"מחיר|עולה|עלות|דמי |תוספת|אחריות|מחירון")


def needs_escalation(result: dict) -> tuple[bool, str]:
    """After the cheap model answered: should the question run again on the stronger model?
    Returns (True/False, the reason). Used by the "cascade" configuration (step 3b)."""
    question, report = result["question"], result["report"]
    cited = [c["doc_id"] for c in result["citations"]]
    docs = corpus().docs
    # 1. a citation of a page it never opened: invented
    ghosts = [d for d in cited if d not in result["fetched"]]
    if ghosts:
        return True, f"cited without fetching: {', '.join(ghosts)}"
    # 2. a superseded document, when the question does not ask about its period (its year is not in the question)
    stale = [d for d in cited if d in docs and docs[d].status == "superseded"
             and not any(y in question for y in re.findall(r"20\d\d", docs[d].title + d))]
    if stale:
        return True, f"cites superseded: {', '.join(stale)}"
    # 3. a multi-part question answered with fewer claims than parts
    parts = len(split_parts(question))
    claims = len(re.findall(r"\[\d+\]\.", report.partition("מקורות:")[0])) + report.count(GAP)
    if parts > 1 and claims < parts:
        return True, f"{parts} parts, {claims} claims"
    # 4. neither a citation nor an explicit "not found": an empty answer
    if not cited and GAP not in report:
        return True, "no citations and no gap statement"
    return False, ""
