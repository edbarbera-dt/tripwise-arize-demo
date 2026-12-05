"""Plain-text LLM-as-judge helper shared by evals.py and experiments.py.

Plain text (not tool calling) so it works with weak/free judge models. See evals.py.
"""

import re
import time

from openai import OpenAI, RateLimitError

import tracing

JUDGE_FORMAT = (
    "Think briefly, then reply in exactly this format and nothing else:\n"
    "LABEL: <one of the allowed labels>\n"
    "EXPLANATION: <one sentence>"
)


def judge(client: OpenAI, prompt: str, labels: dict[str, float]) -> dict:
    """Return {label, score, explanation}; label/score are None if the judge fails."""
    for attempt in range(6):
        try:
            resp = client.chat.completions.create(
                model=tracing.MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=3000,
            )
            break
        except RateLimitError:
            time.sleep(2**attempt)
    else:
        return {"label": None, "score": None, "explanation": "judge rate limited"}

    text = resp.choices[0].message.content or ""
    m = re.search(r"LABEL:\s*([A-Za-z_]+)", text)
    label = m.group(1).lower() if m else None
    e = re.search(r"EXPLANATION:\s*(.+)", text, re.S)
    if label not in labels:
        return {"label": None, "score": None, "explanation": f"unparseable judge output: {text[:200]}"}
    return {
        "label": label,
        "score": labels[label],
        "explanation": e.group(1).strip() if e else "",
    }
