# Climate agent: "Is this weather normal?"

A small AI agent that answers questions like "Was December 2026 in Uppsala unusually warm?" It compares the month with the same month in 1991 to 2020, looks at the change since 1950, writes a short answer and draws a chart.

It is an agent, not a fixed script: the AI model reads the question, decides which tools to call, and writes the answer. Python does all the maths.

## Run it

```
pip install -r requirements.txt
copy .env.example .env        (Windows; use cp on Mac or Linux)
python agent.py
python agent.py "Was July 2018 in Stockholm unusually warm?"
python -m pytest
```

Put one free API key in `.env` first: [Gemini](https://aistudio.google.com/apikey) or [Groq](https://console.groq.com/keys). The weather data needs no key.

Places: Uppsala, Stockholm, Linköping and Luleå. The first run for a place downloads its measurements from SMHI, so it takes a little longer. Each run saves the answer, the chart and a log of every step in `reports/`.

## Web API

The climate tools can also be used through a small FastAPI web API. It runs on your own computer and needs no AI key.

```
python -m uvicorn api:app --reload
```

Then open http://127.0.0.1:8000/docs to try it: `/places`, `/compare` and `/warmest`.

## How it works

1. `agent.py` sends the question and the tool descriptions to the model.
2. The model asks for a tool. Python runs it and sends the result back. This repeats, for at most 8 steps.
3. The model writes the answer.
4. Python checks that every number in the answer came from a tool. If not, the model gets one chance to correct it. If it fails again, the report carries a warning.
5. `chart.py` draws the chart.

"Unusual" has a clear rule: the month was warmer (or colder) than at least 27 of the 30 normal years. If a month is not over, the normal years use the same days, so the comparison is fair. A month from 1991 to 2020 is itself one of the 30, so it can beat at most 29.

## Limits

- It uses one place in each city, and stations sometimes move or change equipment (Uppsala's moved about 1 km in 1998). The data is not corrected for that, so small trends are uncertain.
- The newest 3 months have not been fully checked by SMHI yet.
- It looks at average temperature only, not rain, snow or wind.
- The number check can't tell if a real number is used in the wrong place.
- One unusual month does not prove climate change, and the agent does not explain causes.

## How it was built

The first version was written by an AI assistant. I then extended and tested it with AI guidance:

- Added a tool, `get_warmest_years`, that finds the warmest years for a month, and a test for it.
- Asked the agent about different months in Uppsala, Stockholm, Linköping and Luleå, including a future month with no data.
- Found a false warning: the number check did not know today's date. I fixed it and tested again.
- Improved the instructions so that the answer describes cold months clearly.
- Added a FastAPI web API with three addresses and two tests. Testing it by hand showed that "uppsala" with a small letter was refused, so I made it accept both.

Example chart: [December temperatures in Uppsala](Uppsala_2025-12.png)

Data: [SMHI](https://www.smhi.se/data/om-smhis-data/villkor-for-anvandning), CC BY 4.0. The averages are calculated by this project.
