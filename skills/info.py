"""Information: live web answers, weather, news, maths, units, currency."""
import ast
import os
from datetime import datetime
import math
import operator
import re
import time
import xml.etree.ElementTree as ET
from typing import Annotated, Literal
from urllib.parse import quote

import requests

from richard import gemini
from richard.tools import app, tool

_UA = {"User-Agent": "RichardAssistant/1.0"}


# ------------------------------------------------------------------ web answers
_gemini_blocked_until = 0.0


def _tavily(question: str) -> str | None:
    """Tavily: a search API built for assistants (free: 1,000 searches/month). None if no key."""
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        return None
    r = requests.post("https://api.tavily.com/search", timeout=12,
                      headers={"Authorization": f"Bearer {key}"},
                      json={"query": question, "search_depth": "basic", "include_answer": True,
                            "max_results": 5})
    r.raise_for_status()
    data = r.json()
    results = "\n".join(f"- {x.get('title', '')}: {x.get('content', '')[:400]}" for x in data.get("results", []))
    answer = data.get("answer") or ""
    return (f"Today is {datetime.now():%B %d, %Y}. Web search (prefer the most recent info):\n"
            + (f"Summary: {answer}\n" if answer else "") + f"Results:\n{results}")


@tool
def web_answer(question: Annotated[str, "The question, written out in full"]) -> str:
    """Look something up on the live web and get the answer (news, sports, prices, dates, facts)."""
    global _gemini_blocked_until
    fallback_reason = ""
    # 1) Tavily web search (official, fast, made for assistants)
    try:
        if (text := _tavily(question)):
            return text
    except Exception as e:  # noqa: BLE001
        fallback_reason = f"Tavily: {e}"
    # 2) Gemini with Google Search (its free quota sometimes runs out)
    if time.monotonic() > _gemini_blocked_until and os.environ.get("GOOGLE_API_KEY"):
        try:
            text = gemini.generate(
                [{"text": f"{question}\nAnswer in 1-3 short spoken-style sentences, no markdown."}],
                tools=[{"google_search": {}}], timeout=15)
            if text:
                return text
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 429:
                _gemini_blocked_until = time.monotonic() + 3600
            fallback_reason = str(e)
        except Exception as e:  # noqa: BLE001
            fallback_reason = str(e)
    # 3) Wikipedia summary of the best-matching article
    try:
        s = requests.get("https://en.wikipedia.org/w/api.php", headers=_UA, timeout=8, params={
            "action": "query", "list": "search", "srsearch": question, "format": "json", "srlimit": 1}).json()
        title = s["query"]["search"][0]["title"]
        page = requests.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/"
                            + quote(title.replace(" ", "_"), safe=""),
                            headers=_UA, timeout=8).json()
        return (f"(No live web search available - add a Tavily key in Settings for that. "
                f"From Wikipedia '{title}':) {page.get('extract', '')[:1200]}")
    except Exception:  # noqa: BLE001
        return f"Couldn't look that up right now ({fallback_reason or 'no results'})."

# ------------------------------------------------------------------ weather
_WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
        51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
        61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
        71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "rain showers",
        81: "rain showers", 82: "violent rain showers", 85: "snow showers", 86: "heavy snow showers",
        95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


@tool
def weather(city: Annotated[str, "City name; leave empty for the user's home city"] = "",
            days: Annotated[int, "1 = today only, up to 7 for a forecast"] = 1) -> str:
    """Current weather and forecast for a city."""
    info = app.cfg.get("info", {})
    city = city or info.get("home_city", "")
    if not city:
        return ("No city given and no home city set. Ask the user which city they're in, "
                "then use remember to save it as their home city.")
    g = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                     params={"name": city, "count": 1}, timeout=8).json().get("results")
    if not g:
        return f"Couldn't find a place called {city}."
    place = g[0]
    unit = info.get("temperature_unit", "fahrenheit")
    w = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
        "temperature_unit": unit, "wind_speed_unit": "mph" if unit == "fahrenheit" else "kmh",
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": max(1, min(7, days))}).json()
    cur, d = w["current"], w["daily"]
    u = "F" if unit == "fahrenheit" else "C"
    out = [f"{place['name']}: now {round(cur['temperature_2m'])}°{u} (feels {round(cur['apparent_temperature'])}°), "
           f"{_WMO.get(cur['weather_code'], 'unknown')}, wind {round(cur['wind_speed_10m'])}"]
    for i, day in enumerate(d["time"]):
        out.append(f"{day}: {_WMO.get(d['weather_code'][i], '?')}, high {round(d['temperature_2m_max'][i])}, "
                   f"low {round(d['temperature_2m_min'][i])}, {d['precipitation_probability_max'][i]}% chance of rain")
    return "\n".join(out)


# ------------------------------------------------------------------ news
@tool
def news_headlines(topic: Annotated[str, "Optional topic, e.g. 'technology' or 'NFL'"] = "",
                   count: int = 5) -> str:
    """Get the latest news headlines, optionally about a topic."""
    region = app.cfg.get("info", {}).get("news_region", "US")
    params = f"hl=en-{region}&gl={region}&ceid={region}:en"
    url = (f"https://news.google.com/rss/search?q={requests.utils.quote(topic)}&{params}" if topic
           else f"https://news.google.com/rss?{params}")
    root = ET.fromstring(requests.get(url, headers=_UA, timeout=8).content)
    items = [i.findtext("title", "") for i in root.iter("item")][:max(1, min(count, 10))]
    return "\n".join(items) or "No headlines found."


# ------------------------------------------------------------------ maths
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {n: getattr(math, n) for n in ("sqrt", "sin", "cos", "tan", "log", "log10", "exp", "floor", "ceil",
                                        "radians", "degrees", "factorial")}


def _factorial(n):
    if n > 400:
        raise ValueError("that number is too large")
    return math.factorial(n)


_FUNCS.update(factorial=_factorial, abs=abs, round=round, min=min, max=max)
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(left) > 1 and abs(right) * math.log10(abs(left)) > 1000:
            raise ValueError("that number is too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("unsupported expression")


@tool
def calculate(expression: Annotated[str, "Maths expression, e.g. '15/100*80' or 'sqrt(2)*3'"]) -> str:
    """Do exact maths. Supports + - * / ** %, sqrt, sin, cos, log, round, pi, e."""
    expr = expression.replace("^", "**").replace("×", "*").replace("÷", "/")
    result = _eval(ast.parse(expr, mode="eval"))
    if isinstance(result, float):
        result = round(result, 10)
        if result.is_integer():
            result = int(result)
    return f"{expression} = {result}"


# ------------------------------------------------------------------ units
_UNITS = {  # unit -> (dimension, factor to base unit)
    **{u: ("length", f) for u, f in {"mm": .001, "cm": .01, "m": 1, "km": 1000, "in": .0254, "inch": .0254,
       "ft": .3048, "foot": .3048, "feet": .3048, "yd": .9144, "yard": .9144, "mi": 1609.344, "mile": 1609.344,
       "nmi": 1852}.items()},
    **{u: ("mass", f) for u, f in {"mg": 1e-6, "g": .001, "gram": .001, "kg": 1, "t": 1000, "tonne": 1000,
       "oz": .028349523125, "ounce": .028349523125, "lb": .45359237, "pound": .45359237,
       "st": 6.35029318, "stone": 6.35029318}.items()},
    **{u: ("volume", f) for u, f in {"ml": .001, "l": 1, "liter": 1, "litre": 1, "tsp": .00492892,
       "tbsp": .0147868, "floz": .0295735, "cup": .2365882, "pint": .473176, "quart": .946353,
       "gallon": 3.785411784, "gal": 3.785411784}.items()},
    **{u: ("speed", f) for u, f in {"mps": 1, "kph": 1 / 3.6, "kmh": 1 / 3.6, "mph": .44704, "knot": .514444}.items()},
    **{u: ("data", f) for u, f in {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12}.items()},
    **{u: ("time", f) for u, f in {"s": 1, "sec": 1, "second": 1, "min": 60, "minute": 60, "h": 3600,
       "hr": 3600, "hour": 3600, "day": 86400, "week": 604800, "year": 31557600}.items()},
}
_TEMPS = {"c", "f", "k", "celsius", "fahrenheit", "kelvin"}


def _norm(u: str) -> str:
    u = u.lower().strip().replace(" ", "").replace(".", "")
    if u in _UNITS or u in _TEMPS:
        return u
    return u[:-1] if u.endswith("s") and u[:-1] in _UNITS else u


@tool
def convert_units(value: float, from_unit: Annotated[str, "e.g. 'kg', 'miles', 'cup', 'f'"],
                  to_unit: Annotated[str, "e.g. 'lb', 'km', 'ml', 'c'"]) -> str:
    """Convert between units of length, weight, volume, speed, time, data size or temperature."""
    a, b = _norm(from_unit), _norm(to_unit)
    if a in _TEMPS and b in _TEMPS:
        c = {"c": value, "f": (value - 32) * 5 / 9, "k": value - 273.15}[a[0]]
        out = {"c": c, "f": c * 9 / 5 + 32, "k": c + 273.15}[b[0]]
    elif a in _UNITS and b in _UNITS and _UNITS[a][0] == _UNITS[b][0]:
        out = value * _UNITS[a][1] / _UNITS[b][1]
    else:
        return f"Can't convert {from_unit} to {to_unit} (unknown or mismatched units)."
    return f"{value:g} {from_unit} = {out:.4g} {to_unit}"


@tool
def convert_currency(amount: float, from_currency: Annotated[str, "3-letter code, e.g. USD"],
                     to_currency: Annotated[str, "3-letter code, e.g. EUR"]) -> str:
    """Convert money between currencies using today's exchange rates."""
    f, t = from_currency.upper(), to_currency.upper()
    r = requests.get("https://api.frankfurter.app/latest", timeout=8,
                     params={"amount": amount, "from": f, "to": t})
    if r.status_code != 200:
        return f"Couldn't convert {f} to {t} (unsupported currency?)."
    data = r.json()
    return f"{amount:g} {f} = {data['rates'][t]:.2f} {t} (rate from {data['date']})"
