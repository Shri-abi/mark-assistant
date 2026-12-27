"""SIEM Lab API client."""
try:
    import requests
except ImportError as e:
    raise ImportError(f"Missing dependency 'requests': {e}. Run: pip install requests")

DEFAULT_BASE_URL = "http://localhost:8000"


class SiemClient:
    def __init__(self, base_url=DEFAULT_BASE_URL):
        self.base_url = base_url.rstrip("/")

    def _get(self, path, params=None):
        try:
            resp = requests.get(f"{self.base_url}{path}", params=params, timeout=5)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            return {"error": f"SIEM Lab unreachable at {self.base_url}{path}: {e}"}

    def get_stats(self):
        """Total logs, threats, alerts, threat rate."""
        return self._get("/stats")

    def get_alerts(self, limit=10, severity=None):
        params = {"limit": limit}
        if severity:
            params["severity"] = severity
        return self._get("/alerts", params=params)

    def get_top_threats(self, limit=10):
        return self._get("/threats/top", params={"limit": limit})

    def get_anomalies(self, limit=10):
        return self._get("/anomalies", params={"limit": limit})

    def get_logs(self, limit=20, flagged=None):
        params = {"limit": limit}
        if flagged is not None:
            params["flagged"] = flagged
        return self._get("/logs", params=params)

    def get_graph_nodes(self):
        return self._get("/graph/nodes")

    def get_timeline(self):
        return self._get("/threats/timeline")

    def get_health(self):
        return self._get("/health")

    def get_full_briefing(self):
        """Combine stats, top threats, alerts, anomalies into one briefing."""
        return {
            "stats": self.get_stats(),
            "top_threats": self.get_top_threats(5),
            "critical_alerts": self.get_alerts(limit=5, severity="critical"),
            "anomalies": self.get_anomalies(5),
        }

    def is_ip_in_siem(self, ip):
        """Check whether a specific IP appears in SIEM alerts."""
        alerts = self.get_alerts(limit=100)
        if isinstance(alerts, dict) and alerts.get("error"):
            return alerts
        items = alerts if isinstance(alerts, list) else alerts.get("alerts", [])
        matches = [a for a in items if ip in str(a)]
        return {"ip": ip, "found": len(matches) > 0, "matches": matches}


_default_client = SiemClient()

get_stats = _default_client.get_stats
get_alerts = _default_client.get_alerts
get_top_threats = _default_client.get_top_threats
get_anomalies = _default_client.get_anomalies
get_logs = _default_client.get_logs
get_graph_nodes = _default_client.get_graph_nodes
get_timeline = _default_client.get_timeline
get_health = _default_client.get_health
get_full_briefing = _default_client.get_full_briefing
is_ip_in_siem = _default_client.is_ip_in_siem
