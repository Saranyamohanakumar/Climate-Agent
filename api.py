"""A small web API for the climate tools. Run: python -m uvicorn api:app --reload"""

from fastapi import FastAPI, HTTPException

import tools

app = FastAPI(title="Climate API")


@app.get("/places")
def places():
    """The places you can ask about."""
    return list(tools.PLACES)


@app.get("/compare")
def compare(place: str, year: int, month: int):
    """Compare one month with the same month in 1991 to 2020."""
    try:
        return tools.compare_month_with_normal(place.capitalize(), year, month)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

@app.get("/warmest")
def warmest(place: str, month: int, count: int = 5):
    """Find the warmest years for one month since 1950."""
    try:
        return tools.get_warmest_years(place.capitalize(), month, count)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))