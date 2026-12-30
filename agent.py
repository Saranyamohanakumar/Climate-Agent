"""Climate agent: answers "Is this weather normal?" for one place and month.

Run:  python agent.py                             (Uppsala, this month)
      python agent.py "Was July 2018 in Stockholm unusually warm?"
"""

import argparse
import datetime as dt
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import APIError, BadRequestError, OpenAI

from chart import draw_chart
from tools import TOOL_DESCRIPTIONS, TOOLS

# Two free services. The agent uses the first one that has a key in the .env file.
SERVICES = {
    "GEMINI_API_KEY": ("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "gemini-3.5-flash-lite"),
    "GROQ_API_KEY": ("Groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
}
MAX_STEPS = 8  # stops the agent from looping forever

INSTRUCTIONS = """You are a climate assistant. Answer the question about the temperature of a month.

How to work:
- First compare the month with normal.
- Then get the long-term trend for the same month.
- If the question asks about the warmest years, also find them. Give each year with its temperature.
- If a tool gives an error, fix your request or say plainly what is missing.

How to write:
- At most 120 words, in plain English. Start with a direct answer, using the tool's verdict.
- Use only numbers that a tool returned. Copy them exactly. Do not calculate new ones.
- Write "7.3 degrees C colder than normal" or "2.3 degrees C warmer than normal", never "-7.3 degrees C compared to normal".
- If the month is not complete, say which days were used.
- Explain the long-term trend in one sentence.
- One warm or cold month does not prove or disprove climate change. Never say climate change caused it."""


def choose_service():
    """Return the service name, address, model and key."""
    for key_name, service in SERVICES.items():
        key = os.getenv(key_name, "").strip()
        if key and "paste_your" not in key:
            return *service, key
    raise SystemExit("No key found. Put GEMINI_API_KEY or GROQ_API_KEY in a file called .env (see README.md).")


def copy_call(call):
    """Copy a tool call into the message history."""
    copy = {"id": call.id, "type": "function",
            "function": {"name": call.function.name, "arguments": call.function.arguments}}
    # Gemini adds a signature to its tool calls and refuses the next request without it.
    extra = getattr(call, "extra_content", None)
    if extra:
        copy["extra_content"] = extra
    return copy


def run_tool(name, arguments):
    """Run one tool. Errors go back to the model as text so it can react."""
    try:
        return TOOLS[name](**json.loads(arguments or "{}"))
    except Exception as error:
        return {"error": f"{type(error).__name__}: {error}"}


# A minus sign counts only at the start of a number, so "1991-2020" is two plain years.
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


def unsupported_numbers(summary, evidence):
    """Return numbers in the summary that are not in the evidence.

    -2.1 in the evidence may be written as "2.1 colder", but 2.1 may not be written as -2.1.
    It can't tell if a real number is used in the wrong place.
    """
    summary = summary.replace("\u2212", "-")  # some models write a special minus sign
    known = {float(n) for n in NUMBER.findall(evidence)}
    known |= {abs(n) for n in known}
    return [n for n in NUMBER.findall(summary) if float(n) not in known]


def ask_model(client, model, messages):
    """The model sometimes writes a broken tool call and the service answers 400, so try once more."""
    for attempt in (1, 2):
        try:
            return client.chat.completions.create(
                model=model, messages=messages, tools=TOOL_DESCRIPTIONS,
            ).choices[0].message
        except BadRequestError:
            if attempt == 2:
                raise


def run_agent(client, model, question):
    """The agent loop: the model picks a tool, Python runs it, repeat until it writes the summary."""
    task = f"Today is {dt.date.today():%d %B %Y}. Question: {question}"
    messages = [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": task}]
    evidence = task
    log = []
    corrected = False

    for _ in range(MAX_STEPS):
        reply = ask_model(client, model, messages)

        if reply.tool_calls:
            messages.append({"role": "assistant", "content": reply.content or "", "tool_calls": [
                copy_call(c) for c in reply.tool_calls]})
            for call in reply.tool_calls:
                print(f"  tool: {call.function.name} {call.function.arguments}")
                result = run_tool(call.function.name, call.function.arguments)
                text = json.dumps(result)
                if "error" not in result:
                    evidence += "\n" + text
                log.append({"tool": call.function.name, "arguments": call.function.arguments, "result": result})
                messages.append({"role": "tool", "tool_call_id": call.id, "content": text})
            continue

        summary = (reply.content or "").strip()
        bad = unsupported_numbers(summary, evidence)
        log.append({"summary": summary, "unsupported_numbers": bad})
        if summary and not bad:
            return summary, log, True
        if corrected:
            return summary, log, False
        print(f"  check failed, asking for a correction: {bad or 'empty answer'}")
        corrected = True
        messages += [{"role": "assistant", "content": summary}, {"role": "user", "content":
                     f"These numbers did not come from a tool: {bad}. Rewrite the summary using only tool numbers."}]

    return "The agent stopped because it used too many steps.", log, False


def find_month(log):
    """The place, year and month of the last comparison that worked. The chart uses them."""
    for step in reversed(log):
        if step.get("tool") == "compare_month_with_normal" and "error" not in step["result"]:
            chosen = json.loads(step["arguments"])
            return chosen["place"], int(chosen["year"]), int(chosen["month"])
    return None


def main():
    parser = argparse.ArgumentParser(description="Is this weather normal?")
    parser.add_argument("question", nargs="?", default="Is this month in Uppsala unusually warm or cold?")
    question = parser.parse_args().question

    load_dotenv()
    service, address, model, key = choose_service()
    client = OpenAI(api_key=key, base_url=address, max_retries=5)

    print(f"Question: {question} (using {service})")
    try:
        summary, log, checked = run_agent(client, model, question)
    except APIError as error:
        details = getattr(getattr(error, "response", None), "text", "")
        raise SystemExit(f"{service} gave an error: {error}\n{details}")
    if not checked:
        summary = "WARNING: this answer did not pass the number check.\n\n" + summary
    print("\n" + summary)

    folder = Path("reports")
    folder.mkdir(exist_ok=True)
    found = find_month(log)
    if found:
        place, year, month = found
        name = f"{place}_{year}-{month:02d}"
        draw_chart(place, year, month, folder / f"{name}.png")
        chart = f"![Chart]({name}.png)\n\n"
    else:
        name, chart = "no_result", ""
    source = "Data: SMHI, CC BY 4.0. Averages calculated by this project."
    (folder / f"{name}.md").write_text(f"# {question}\n\n{summary}\n\n{chart}{source}\n", encoding="utf-8")
    (folder / f"{name}_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(f"\nSaved in {folder / name}.md")


if __name__ == "__main__":
    main()
