# Mark

A voice assistant that runs on my own Kali Linux machine. I ask it something out loud or from the desktop, and it checks my [SIEM lab](https://github.com/Shri-abi/siem-lab), runs a scan, or answers with a local model through Ollama.

## What it does

- **SIEM alerts:** checks the SIEM API every 30 seconds, then shows and reads out new critical alerts.
- **Security tools:** runs Nmap, WhatWeb, Gobuster, Hashcat and packet capture, reads auth logs for brute force attempts, and looks up CVEs.
- **Voice:** listens for "hey mark" (openWakeWord), turns speech into text with faster-whisper, and answers with Piper.
- **Everything else:** news, markets, weather and system status on a desktop dashboard.

## Keeping it safe

An assistant that can run security tools needs limits.

- Scans, packet capture and hash cracking ask for a typed yes first. Without a terminal to answer in, they don't run.
- Scan targets must look like a host, an IP range or a URL, so a target can't add command flags.
- Requests are matched to tools by keywords in code. The language model's answers never run commands.

## Access control (`iam/`)

This is a separate piece I'm building so that each action needs permission. The policy engine denies by default, a deny always beats an allow, sensitive actions are blocked by voice, and destructive ones need a confirmation tied to the exact arguments. Each audit entry includes a hash of the one before it, so an edited entry can be spotted.

**It is not connected to the assistant yet.** The policy engine, database models and audit log work and have 34 tests. Login and sessions are not built.

## Run it

It is made for Kali with an XFCE desktop. The paths expect it in `~/mark`.

```bash
git clone https://github.com/Shri-abi/mark-assistant ~/mark
cd ~/mark && less install.sh   # installs packages and user services, so read it first
./install.sh
python3 main.py
```

Set your name, city and feeds in `config.json`. Turning off `safe_mode` removes the confirmation step.

Tests: run `pytest` here for the scan checks, and `pytest` inside `iam/` for access control.

Only scan systems you own or have permission to test.
