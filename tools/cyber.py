"""Wrappers around Kali tools. Scans ask for confirmation while safe_mode is on.

All active scanning functions enforce a confirmation prompt when safe_mode is
enabled in config.json. Destructive commands are never executed.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime

try:
    import requests
except ImportError as e:
    raise ImportError(f"Missing dependency 'requests': {e}. Run: pip install requests")

HOME = os.path.expanduser("~")
MARK_DIR = os.path.join(HOME, "mark")
LOG_DIR = os.path.join(MARK_DIR, "logs")
COMMAND_LOG = os.path.join(LOG_DIR, "commands.log")
CONFIG_PATH = os.path.join(MARK_DIR, "config.json")

os.makedirs(LOG_DIR, exist_ok=True)

DESTRUCTIVE_PATTERNS = [
    r"\brm\s+-rf\b", r"\bdd\b", r"\bmkfs\b", r"\bformat\b", r"\bfdisk\b",
    r"\bshred\b", r">\s*/dev/sd", r"\bmkswap\b",
]

_session_timeline = []


def _load_config():
    try:
        with open(CONFIG_PATH, "r") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"safe_mode": True, "siem_api": "http://localhost:8000"}


def _log_command(command):
    timestamp = datetime.now().isoformat()
    try:
        with open(COMMAND_LOG, "a") as f:
            f.write(f"[{timestamp}] {command}\n")
    except OSError:
        pass
    _session_timeline.append({"timestamp": timestamp, "command": command})


def _is_destructive(command):
    return any(re.search(p, command, re.IGNORECASE) for p in DESTRUCTIVE_PATTERNS)


def _confirm(action_description):
    """Prompt for confirmation if safe_mode is enabled. Returns True/False."""
    config = _load_config()
    if not config.get("safe_mode", True):
        return True
    print(f"\n[MARK] WARNING: about to run: {action_description}")
    answer = input("Confirm? (yes/no): ").strip().lower()
    return answer in ("yes", "y")


def valid_target(target):
    """Hostnames, IPs, CIDR ranges and URLs only, never something read as a flag."""
    return bool(re.fullmatch(r"(https?://)?[A-Za-z0-9][A-Za-z0-9.\-]*(:\d+)?(/[\w./%\-]*)?", target or ""))


def _run(command_list, timeout=120):
    """Run a subprocess command list safely, checking for destructive patterns."""
    joined = " ".join(command_list)
    if _is_destructive(joined):
        return {"error": f"Refused to execute potentially destructive command: {joined}"}
    if shutil.which(command_list[0]) is None:
        return {"error": f"'{command_list[0]}' is not installed or not on PATH."}
    _log_command(joined)
    try:
        result = subprocess.run(
            command_list, capture_output=True, text=True, timeout=timeout
        )
        return {"stdout": result.stdout, "stderr": result.stderr, "returncode": result.returncode}
    except subprocess.TimeoutExpired:
        return {"error": f"Command timed out after {timeout}s: {joined}"}
    except OSError as e:
        return {"error": f"Failed to execute {joined}: {e}"}


def nmap_scan(target, flags="-sV"):
    """Run nmap with given flags against target, parse XML output."""
    if not valid_target(target):
        return {"error": f"Not a valid target: {target}"}
    if not _confirm(f"nmap {flags} {target}"):
        return {"cancelled": True, "message": "Scan cancelled."}
    xml_path = f"/tmp/mark_nmap_{datetime.now().strftime('%Y%m%d%H%M%S')}.xml"
    flag_list = flags.split()
    result = _run(["nmap"] + flag_list + ["-oX", xml_path, target], timeout=300)
    if result.get("error"):
        return result
    findings = _parse_nmap_xml(xml_path)
    try:
        os.remove(xml_path)
    except OSError:
        pass
    return findings


def _parse_nmap_xml(xml_path):
    try:
        tree = ET.parse(xml_path)
    except (ET.ParseError, OSError) as e:
        return {"error": f"Failed to parse nmap output: {e}"}
    root = tree.getroot()
    hosts = []
    for host in root.findall("host"):
        addr_elem = host.find("address")
        addr = addr_elem.get("addr") if addr_elem is not None else "unknown"
        status_elem = host.find("status")
        status = status_elem.get("state") if status_elem is not None else "unknown"
        ports = []
        ports_elem = host.find("ports")
        if ports_elem is not None:
            for port in ports_elem.findall("port"):
                state_elem = port.find("state")
                service_elem = port.find("service")
                ports.append({
                    "port": port.get("portid"),
                    "protocol": port.get("protocol"),
                    "state": state_elem.get("state") if state_elem is not None else "unknown",
                    "service": service_elem.get("name") if service_elem is not None else "unknown",
                    "version": service_elem.get("product", "") + " " + service_elem.get("version", "")
                    if service_elem is not None else "",
                })
        os_elem = host.find("os")
        os_matches = []
        if os_elem is not None:
            for match in os_elem.findall("osmatch"):
                os_matches.append({"name": match.get("name"), "accuracy": match.get("accuracy")})
        hosts.append({"address": addr, "status": status, "ports": ports, "os_matches": os_matches})
    return {"hosts": hosts}


def port_scan(target):
    """Quick top-1000-ports scan."""
    return nmap_scan(target, flags="-T4 --top-ports 1000")


def ping_sweep(subnet):
    """Find live hosts on a subnet, e.g. 192.168.1.0/24."""
    if not valid_target(subnet):
        return {"error": f"Not a valid target: {subnet}"}
    if not _confirm(f"ping sweep (nmap -sn) on {subnet}"):
        return {"cancelled": True, "message": "Scan cancelled."}
    result = _run(["nmap", "-sn", subnet], timeout=120)
    if result.get("error"):
        return result
    hosts = re.findall(r"Nmap scan report for ([\w.\-]+(?:\s\([\d.]+\))?)", result.get("stdout", ""))
    return {"live_hosts": hosts, "raw": result["stdout"]}


def service_detection(target):
    """Detailed service version detection."""
    return nmap_scan(target, flags="-sV")


def os_detection(target):
    """OS fingerprinting scan."""
    return nmap_scan(target, flags="-O")


def vuln_scan(target):
    """Automated vulnerability scripts via nmap NSE."""
    return nmap_scan(target, flags="--script vuln")


def full_scan(target):
    """Comprehensive aggressive scan."""
    return nmap_scan(target, flags="-A -sV -sC -O")


def capture_traffic(interface="wlan0", duration=30):
    """Capture packets via scapy and summarize protocols."""
    if not _confirm(f"capture traffic on {interface} for {duration}s"):
        return {"cancelled": True, "message": "Scan cancelled."}
    try:
        from scapy.all import sniff
    except ImportError as e:
        return {"error": f"scapy not available: {e}"}
    _log_command(f"capture_traffic interface={interface} duration={duration}")
    try:
        packets = sniff(iface=interface, timeout=duration)
    except (OSError, PermissionError) as e:
        return {"error": f"Capture failed (try running with elevated privileges): {e}"}
    proto_counts = {}
    for pkt in packets:
        proto = pkt.lastlayer().name if pkt.layers() else "Unknown"
        proto_counts[proto] = proto_counts.get(proto, 0) + 1
    return {"interface": interface, "duration": duration, "packet_count": len(packets), "protocols": proto_counts}


def analyze_pcap(filepath):
    """Analyze a saved pcap file."""
    if not os.path.exists(filepath):
        return {"error": f"File not found: {filepath}"}
    try:
        from scapy.all import rdpcap
    except ImportError as e:
        return {"error": f"scapy not available: {e}"}
    try:
        packets = rdpcap(filepath)
    except Exception as e:
        return {"error": f"Failed to read pcap: {e}"}
    proto_counts = {}
    src_ips = {}
    for pkt in packets:
        proto = pkt.lastlayer().name if pkt.layers() else "Unknown"
        proto_counts[proto] = proto_counts.get(proto, 0) + 1
        if pkt.haslayer("IP"):
            src = pkt["IP"].src
            src_ips[src] = src_ips.get(src, 0) + 1
    top_talkers = sorted(src_ips.items(), key=lambda x: x[1], reverse=True)[:10]
    return {"packet_count": len(packets), "protocols": proto_counts, "top_talkers": top_talkers}


def detect_suspicious(interface, duration=60):
    """Flag ARP spoofing, port scans, SYN floods from live traffic."""
    if not _confirm(f"suspicious traffic detection on {interface} for {duration}s"):
        return {"cancelled": True, "message": "Scan cancelled."}
    try:
        from scapy.all import sniff, ARP, TCP, IP
    except ImportError as e:
        return {"error": f"scapy not available: {e}"}
    _log_command(f"detect_suspicious interface={interface} duration={duration}")
    arp_replies = {}
    syn_counts = {}
    findings = []

    def handle(pkt):
        if pkt.haslayer(ARP) and pkt[ARP].op == 2:
            ip = pkt[ARP].psrc
            mac = pkt[ARP].hwsrc
            if ip in arp_replies and arp_replies[ip] != mac:
                findings.append(f"Possible ARP spoofing: {ip} claimed by both {arp_replies[ip]} and {mac}")
            arp_replies[ip] = mac
        if pkt.haslayer(TCP) and pkt[TCP].flags == "S" and pkt.haslayer(IP):
            src = pkt[IP].src
            syn_counts[src] = syn_counts.get(src, 0) + 1

    try:
        sniff(iface=interface, timeout=duration, prn=handle, store=False)
    except (OSError, PermissionError) as e:
        return {"error": f"Capture failed (try running with elevated privileges): {e}"}

    for src, count in syn_counts.items():
        if count > 100:
            findings.append(f"Possible SYN flood / port scan from {src}: {count} SYN packets")

    return {"findings": findings, "syn_counts": syn_counts}


def search_cve(service, version):
    """Query NVD API and CISA KEV for known CVEs."""
    results = {"service": service, "version": version, "nvd": [], "cisa_kev": []}
    try:
        resp = requests.get(
            "https://services.nvd.nist.gov/rest/json/cves/2.0",
            params={"keywordSearch": f"{service} {version}", "resultsPerPage": 10},
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            for item in data.get("vulnerabilities", []):
                cve = item.get("cve", {})
                results["nvd"].append({
                    "id": cve.get("id"),
                    "description": (cve.get("descriptions") or [{}])[0].get("value", ""),
                })
        else:
            results["nvd_error"] = f"NVD returned status {resp.status_code}"
    except requests.RequestException as e:
        results["nvd_error"] = str(e)

    try:
        resp = requests.get(
            "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            for vuln in data.get("vulnerabilities", []):
                if service.lower() in vuln.get("product", "").lower():
                    results["cisa_kev"].append(vuln)
    except requests.RequestException as e:
        results["kev_error"] = str(e)

    return results


def searchsploit_query(term):
    """Run searchsploit and parse results."""
    if shutil.which("searchsploit") is None:
        return {"error": "searchsploit not installed."}
    _log_command(f"searchsploit {term}")
    result = _run(["searchsploit", "--json", term], timeout=30)
    if result.get("error"):
        return result
    try:
        data = json.loads(result["stdout"])
        exploits = data.get("RESULTS_EXPLOIT", [])
        return {"term": term, "exploits": exploits[:20]}
    except json.JSONDecodeError:
        return {"term": term, "raw": result["stdout"]}


def check_ip_reputation(ip):
    """Check an IP against Emerging Threats, Feodo, and ThreatFox feeds."""
    findings = {"ip": ip, "malicious": False, "sources": []}
    feeds = {
        "emerging_threats": "https://rules.emergingthreats.net/blockrules/compromised-ips.txt",
        "feodo": "https://feodotracker.abuse.ch/downloads/ipblocklist.txt",
    }
    for name, url in feeds.items():
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200 and ip in resp.text:
                findings["malicious"] = True
                findings["sources"].append(name)
        except requests.RequestException:
            continue
    try:
        resp = requests.post(
            "https://threatfox-api.abuse.ch/api/v1/",
            json={"query": "search_ioc", "search_term": ip},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("query_status") == "ok" and data.get("data"):
                findings["malicious"] = True
                findings["sources"].append("threatfox")
                findings["threatfox_data"] = data["data"]
    except requests.RequestException:
        pass
    return findings


def check_url_safety(url):
    """Analyze URL structure and check against URLhaus feed."""
    findings = {"url": url, "suspicious_structure": False, "in_urlhaus": False, "flags": []}
    if re.search(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", url):
        findings["flags"].append("IP address used instead of domain")
        findings["suspicious_structure"] = True
    if len(url) > 100:
        findings["flags"].append("Unusually long URL")
    if url.count("-") > 4:
        findings["flags"].append("Excessive hyphens in domain")
    if any(kw in url.lower() for kw in ["login", "secure", "verify", "account", "update"]):
        findings["flags"].append("Contains phishing-pattern keywords")
        findings["suspicious_structure"] = True
    try:
        resp = requests.post(
            "https://urlhaus-api.abuse.ch/v1/url/",
            data={"url": url},
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("query_status") == "ok":
                findings["in_urlhaus"] = True
                findings["urlhaus_data"] = data
    except requests.RequestException:
        pass
    return findings


HASH_PATTERNS = [
    (r"^[a-f0-9]{32}$", "MD5"),
    (r"^[a-f0-9]{40}$", "SHA1"),
    (r"^[a-f0-9]{64}$", "SHA256"),
    (r"^[a-f0-9]{128}$", "SHA512"),
    (r"^\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}$", "bcrypt"),
    (r"^[a-f0-9]{32}:[a-f0-9]+$", "NTLM (with salt)"),
    (r"^[A-Fa-f0-9]{32}$", "NTLM or MD5"),
    (r"^\$6\$", "SHA512crypt"),
    (r"^\$1\$", "MD5crypt"),
]


def identify_hash(hash_string):
    """Detect likely hash type based on format."""
    hash_string = hash_string.strip()
    matches = []
    for pattern, name in HASH_PATTERNS:
        if re.match(pattern, hash_string, re.IGNORECASE):
            matches.append(name)
    return {"hash": hash_string, "possible_types": matches or ["Unknown"]}


def crack_hash(hash_value, wordlist="/usr/share/wordlists/rockyou.txt"):
    """Run hashcat against a hash using a wordlist (requires confirmation)."""
    if not _confirm(f"hashcat crack attempt on hash using {wordlist}"):
        return {"cancelled": True, "message": "Scan cancelled."}
    if shutil.which("hashcat") is None:
        return {"error": "hashcat not installed."}
    if not os.path.exists(wordlist):
        return {"error": f"Wordlist not found: {wordlist}"}
    hash_file = "/tmp/mark_hash.txt"
    with open(hash_file, "w") as f:
        f.write(hash_value + "\n")
    info = identify_hash(hash_value)
    mode_map = {"MD5": "0", "SHA1": "100", "SHA256": "1400", "SHA512": "1700", "bcrypt": "3200"}
    mode = "0"
    for t in info["possible_types"]:
        if t in mode_map:
            mode = mode_map[t]
            break
    _log_command(f"hashcat -m {mode} {hash_file} {wordlist}")
    result = _run(["hashcat", "-m", mode, "-a", "0", hash_file, wordlist, "--quiet"], timeout=300)
    try:
        os.remove(hash_file)
    except OSError:
        pass
    return result


def generate_password(length=20, symbols=True):
    """Generate a cryptographically secure password."""
    import secrets
    import string
    alphabet = string.ascii_letters + string.digits
    if symbols:
        alphabet += "!@#$%^&*()-_=+"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def check_password_strength(password):
    """Score password strength and give recommendations."""
    score = 0
    recommendations = []
    if len(password) >= 12:
        score += 2
    elif len(password) >= 8:
        score += 1
    else:
        recommendations.append("Use at least 12 characters")
    if re.search(r"[A-Z]", password):
        score += 1
    else:
        recommendations.append("Add uppercase letters")
    if re.search(r"[a-z]", password):
        score += 1
    else:
        recommendations.append("Add lowercase letters")
    if re.search(r"\d", password):
        score += 1
    else:
        recommendations.append("Add numbers")
    if re.search(r"[!@#$%^&*()\-_=+]", password):
        score += 1
    else:
        recommendations.append("Add symbols")
    if re.search(r"(.)\1{2,}", password):
        score -= 1
        recommendations.append("Avoid repeated characters")
    labels = {0: "Very Weak", 1: "Weak", 2: "Weak", 3: "Moderate", 4: "Strong", 5: "Strong", 6: "Very Strong"}
    score = max(0, min(score, 6))
    return {"score": score, "rating": labels[score], "recommendations": recommendations}


def whatweb_scan(target):
    """Technology fingerprinting via whatweb."""
    if not valid_target(target):
        return {"error": f"Not a valid target: {target}"}
    if not _confirm(f"whatweb scan of {target}"):
        return {"cancelled": True, "message": "Scan cancelled."}
    result = _run(["whatweb", "--log-json=-", target], timeout=60)
    if result.get("error"):
        return result
    try:
        lines = [l for l in result["stdout"].splitlines() if l.strip()]
        data = [json.loads(l) for l in lines]
        return {"target": target, "results": data}
    except json.JSONDecodeError:
        return {"target": target, "raw": result["stdout"]}


def check_security_headers(url):
    """Analyze security-relevant HTTP response headers."""
    try:
        resp = requests.get(url, timeout=10, allow_redirects=True)
    except requests.RequestException as e:
        return {"error": f"Failed to fetch {url}: {e}"}
    headers = resp.headers
    checks = {
        "Content-Security-Policy": headers.get("Content-Security-Policy"),
        "Strict-Transport-Security": headers.get("Strict-Transport-Security"),
        "X-Frame-Options": headers.get("X-Frame-Options"),
        "X-Content-Type-Options": headers.get("X-Content-Type-Options"),
        "Referrer-Policy": headers.get("Referrer-Policy"),
        "Permissions-Policy": headers.get("Permissions-Policy"),
    }
    missing = [k for k, v in checks.items() if not v]
    return {"url": url, "headers_present": checks, "missing": missing, "status_code": resp.status_code}


def gobuster_scan(target, wordlist="/usr/share/wordlists/dirb/common.txt"):
    """Directory enumeration via gobuster (requires confirmation)."""
    if not valid_target(target):
        return {"error": f"Not a valid target: {target}"}
    if not _confirm(f"gobuster dir scan of {target} using {wordlist}"):
        return {"cancelled": True, "message": "Scan cancelled."}
    if not os.path.exists(wordlist):
        return {"error": f"Wordlist not found: {wordlist}"}
    result = _run(["gobuster", "dir", "-u", target, "-w", wordlist, "-q"], timeout=180)
    if result.get("error"):
        return result
    found = [line.strip() for line in result["stdout"].splitlines() if line.strip()]
    return {"target": target, "found": found}


def ssl_analyze(domain):
    """Certificate details, expiry, cipher suites via openssl."""
    if not valid_target(domain):
        return {"error": f"Not a valid target: {domain}"}
    if shutil.which("openssl") is None:
        return {"error": "openssl not installed."}
    _log_command(f"openssl s_client {domain}")
    try:
        handshake = subprocess.run(
            ["openssl", "s_client", "-connect", f"{domain}:443", "-servername", domain],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
        )
        result = subprocess.run(
            ["openssl", "x509", "-noout", "-dates", "-subject", "-issuer"],
            input=handshake.stdout, capture_output=True, text=True, timeout=20,
        )
        return {"domain": domain, "details": result.stdout.strip() or result.stderr.strip()}
    except subprocess.TimeoutExpired:
        return {"error": f"SSL check timed out for {domain}"}


SUSPICIOUS_PATTERNS = {
    "failed_login": r"Failed password|authentication failure|FAILED LOGIN",
    "sql_injection": r"(\%27)|(\')|(\-\-)|(\%23)|(#)|union.*select|select.*from",
    "xss_attempt": r"<script|javascript:|onerror=|onload=",
    "path_traversal": r"\.\./\.\./|%2e%2e%2f",
    "port_scan_indicator": r"nmap|masscan",
}


def analyze_log(filepath):
    """Parse a log file and flag attacks/anomalies/patterns."""
    if not os.path.exists(filepath):
        return {"error": f"File not found: {filepath}"}
    findings = {pattern_name: 0 for pattern_name in SUSPICIOUS_PATTERNS}
    sample_matches = {pattern_name: [] for pattern_name in SUSPICIOUS_PATTERNS}
    try:
        with open(filepath, "r", errors="ignore") as f:
            for line in f:
                for name, pattern in SUSPICIOUS_PATTERNS.items():
                    if re.search(pattern, line, re.IGNORECASE):
                        findings[name] += 1
                        if len(sample_matches[name]) < 3:
                            sample_matches[name].append(line.strip())
    except OSError as e:
        return {"error": f"Failed to read {filepath}: {e}"}
    return {"filepath": filepath, "counts": findings, "samples": sample_matches}


def parse_auth_log():
    """Analyze /var/log/auth.log for brute force and failed logins."""
    path = "/var/log/auth.log"
    if not os.path.exists(path):
        return {"error": f"{path} not found (may require sudo or not exist on this system)."}
    try:
        with open(path, "r", errors="ignore") as f:
            lines = f.readlines()
    except PermissionError:
        return {"error": f"Permission denied reading {path}. Try running with sudo."}
    failed_ips = {}
    for line in lines:
        if "Failed password" in line:
            match = re.search(r"from (\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})", line)
            if match:
                ip = match.group(1)
                failed_ips[ip] = failed_ips.get(ip, 0) + 1
    suspicious = {ip: count for ip, count in failed_ips.items() if count >= 5}
    return {"total_failed_attempts": sum(failed_ips.values()), "by_ip": failed_ips, "brute_force_suspects": suspicious}


def parse_syslog():
    """Analyze /var/log/syslog for suspicious events."""
    path = "/var/log/syslog"
    if not os.path.exists(path):
        return {"error": f"{path} not found on this system."}
    try:
        with open(path, "r", errors="ignore") as f:
            lines = f.readlines()
    except PermissionError:
        return {"error": f"Permission denied reading {path}. Try running with sudo."}
    error_lines = [l.strip() for l in lines if re.search(r"error|fail|denied|critical", l, re.IGNORECASE)]
    return {"total_lines": len(lines), "error_count": len(error_lines), "samples": error_lines[-20:]}


def correlate_with_siem(ip):
    """Cross-reference an IP with the SIEM Lab API."""
    from tools import siem
    return siem.is_ip_in_siem(ip)


def generate_pdf_report(findings, title, output_path):
    """Write a PDF report from findings."""
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
    except ImportError as e:
        return {"error": f"reportlab not available: {e}"}
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(output_path, pagesize=letter)
    story = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
    story.append(Paragraph(f"Generated: {datetime.now().isoformat()}", styles["Normal"]))
    story.append(Spacer(1, 12))
    findings_text = json.dumps(findings, indent=2, default=str)
    for line in findings_text.splitlines():
        story.append(Paragraph(line.replace(" ", "&nbsp;"), styles["Code"] if "Code" in styles else styles["Normal"]))
    try:
        doc.build(story)
        return {"output_path": output_path}
    except Exception as e:
        return {"error": f"Failed to generate PDF: {e}"}


def save_markdown_report(findings, filename):
    """Save findings as a markdown report."""
    path = os.path.join(LOG_DIR, filename if filename.endswith(".md") else f"{filename}.md")
    try:
        with open(path, "w") as f:
            f.write(f"# Security Report\n\nGenerated: {datetime.now().isoformat()}\n\n")
            f.write("```json\n")
            f.write(json.dumps(findings, indent=2, default=str))
            f.write("\n```\n")
        return {"output_path": path}
    except OSError as e:
        return {"error": f"Failed to write markdown report: {e}"}


def show_session_timeline():
    """Return all commands and findings logged this session."""
    return list(_session_timeline)
