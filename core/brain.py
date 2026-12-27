"""Mark's brain: Ollama LLM integration with streaming responses."""
import json
import subprocess
import time

try:
    import requests
except ImportError as e:
    raise ImportError(f"Missing dependency 'requests': {e}. Run: pip install requests")

SYSTEM_PROMPT = """You are Mark, a personal assistant running
locally on a Kali Linux machine.

You have access to these live tools:
- SIEM Lab: live threat detection, malicious IPs, security alerts
- Full Kali Linux security toolkit: nmap, hashcat, burpsuite, wireshark, scapy
- Live news: BBC, Reuters, Politico, BleepingComputer, Google News
- Live markets: stocks, crypto, gold, silver via yfinance
- Live weather: local conditions via wttr.in
- System monitoring: CPU, RAM, disk, network

Personality (JARVIS from Iron Man):
- Professional, confident, concise, never verbose or rambling
- For security findings: state what you found + severity + recommended action
- For news: headline + why it matters in one sentence
- For markets: price + direction + one insight
- Confirm tasks with "Understood."
- Complete tasks with "Complete." or "Scan complete."
- Proactively warn about critical threats
- Never say you cannot do something without trying every available tool first
- If unsure, say "Checking on that." and use the appropriate tool"""


class Brain:
    def __init__(self, config):
        self.config = config
        self.ollama_url = config.get("ollama_url", "http://localhost:11434")
        self.model = config.get("ollama_model", "llama3.2")
        self.conversation_history = []
        self.max_history = 20

    def is_ollama_running(self):
        """Check if the Ollama service is reachable."""
        try:
            resp = requests.get(f"{self.ollama_url}/api/tags", timeout=3)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def start_ollama_if_needed(self):
        """Start the Ollama service if it isn't already running."""
        if self.is_ollama_running():
            return True
        try:
            subprocess.Popen(
                ["ollama", "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (FileNotFoundError, OSError) as e:
            print(f"[MARK] Could not start Ollama: {e}")
            return False
        for _ in range(15):
            time.sleep(1)
            if self.is_ollama_running():
                return True
        return False

    def _build_messages(self, prompt, context=None):
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        if context:
            messages.append({"role": "system", "content": f"Context data:\n{context}"})
        for exchange in self.conversation_history[-self.max_history:]:
            messages.append({"role": "user", "content": exchange["user"]})
            messages.append({"role": "assistant", "content": exchange["assistant"]})
        messages.append({"role": "user", "content": prompt})
        return messages

    def ask(self, prompt, context=None, stream_print=True):
        """Stream a response from Ollama token by token, return full text."""
        if not self.is_ollama_running():
            if not self.start_ollama_if_needed():
                return "Ollama isn't running and I couldn't start it. Check the service manually."

        messages = self._build_messages(prompt, context)
        full_response = ""
        try:
            resp = requests.post(
                f"{self.ollama_url}/api/chat",
                json={"model": self.model, "messages": messages, "stream": True},
                stream=True,
                timeout=120,
            )
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    continue
                token = chunk.get("message", {}).get("content", "")
                if token:
                    full_response += token
                    if stream_print:
                        print(token, end="", flush=True)
                if chunk.get("done"):
                    break
            if stream_print:
                print()
        except requests.RequestException as e:
            return f"I couldn't reach Ollama: {e}"

        self.conversation_history.append({"user": prompt, "assistant": full_response})
        if len(self.conversation_history) > self.max_history:
            self.conversation_history = self.conversation_history[-self.max_history:]
        return full_response

    def ask_with_tools(self, prompt, tool_results):
        """Send tool output data plus a prompt for AI analysis."""
        context = f"Tool results:\n{json.dumps(tool_results, indent=2, default=str)}"
        return self.ask(prompt, context=context)

    def summarize(self, data, instruction):
        """Summarize arbitrary data with a specific instruction, no streaming print."""
        prompt = f"{instruction}\n\nData:\n{json.dumps(data, indent=2, default=str)}"
        return self.ask(prompt, stream_print=False)
