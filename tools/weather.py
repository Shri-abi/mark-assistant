"""Weather tool using wttr.in (no API key required)."""
try:
    import requests
except ImportError as e:
    raise ImportError(f"Missing dependency 'requests': {e}. Run: pip install requests")

BASE_URL = "https://wttr.in"


def _fetch_json(location):
    url = f"{BASE_URL}/{location}?format=j1"
    resp = requests.get(url, timeout=10, headers={"User-Agent": "curl/8.0"})
    resp.raise_for_status()
    return resp.json()


def get_weather(location="New York"):
    """Current weather conditions for location."""
    try:
        data = _fetch_json(location)
        current = data["current_condition"][0]
        return {
            "temp_f": int(current["temp_F"]),
            "temp_c": int(current["temp_C"]),
            "feels_like": int(current["FeelsLikeF"]),
            "conditions": current["weatherDesc"][0]["value"],
            "humidity": int(current["humidity"]),
            "wind_mph": int(current["windspeedMiles"]),
            "visibility": current.get("visibility", "N/A"),
            "location": location,
            "error": None,
        }
    except (requests.RequestException, KeyError, IndexError, ValueError) as e:
        return {"error": f"Weather lookup failed: {e}", "location": location}


def get_forecast(location="New York", days=3):
    """3-day forecast for location."""
    try:
        data = _fetch_json(location)
        forecast = []
        for day in data["weather"][:days]:
            forecast.append({
                "date": day["date"],
                "max_temp_f": day["maxtempF"],
                "min_temp_f": day["mintempF"],
                "conditions": day["hourly"][4]["weatherDesc"][0]["value"],
                "chance_of_rain": day["hourly"][4].get("chanceofrain", "0"),
            })
        return {"forecast": forecast, "error": None}
    except (requests.RequestException, KeyError, IndexError, ValueError) as e:
        return {"error": f"Forecast lookup failed: {e}", "forecast": []}


def get_weather_brief():
    """One-line weather summary for the dashboard."""
    w = get_weather()
    if w.get("error"):
        return "Weather unavailable"
    return f"{w['temp_f']}°F {w['conditions']} · Humidity {w['humidity']}% · Wind {w['wind_mph']}mph"
