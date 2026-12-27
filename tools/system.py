"""System monitoring tool using psutil."""
import time

try:
    import psutil
except ImportError as e:
    raise ImportError(f"Missing dependency 'psutil': {e}. Run: pip install psutil")


def get_cpu():
    """CPU usage%, per-core, frequency, temperature if available."""
    usage = psutil.cpu_percent(interval=0.5)
    per_core = psutil.cpu_percent(interval=0.5, percpu=True)
    freq = psutil.cpu_freq()
    temp = None
    try:
        temps = psutil.sensors_temperatures()
        for name in ("coretemp", "k10temp", "cpu_thermal"):
            if name in temps and temps[name]:
                temp = temps[name][0].current
                break
        if temp is None and temps:
            first_key = next(iter(temps))
            if temps[first_key]:
                temp = temps[first_key][0].current
    except (AttributeError, OSError):
        temp = None
    return {
        "usage_pct": usage,
        "per_core_pct": per_core,
        "freq_mhz": freq.current if freq else None,
        "temp_c": temp,
    }


def get_ram():
    """RAM total/used/free/usage%."""
    mem = psutil.virtual_memory()
    return {
        "total_gb": round(mem.total / (1024 ** 3), 2),
        "used_gb": round(mem.used / (1024 ** 3), 2),
        "free_gb": round(mem.available / (1024 ** 3), 2),
        "usage_pct": mem.percent,
    }


def get_disk():
    """Usage for all partitions plus IO speed sample."""
    partitions = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            continue
        partitions.append({
            "mountpoint": part.mountpoint,
            "device": part.device,
            "fstype": part.fstype,
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "used_gb": round(usage.used / (1024 ** 3), 2),
            "usage_pct": usage.percent,
        })

    io1 = psutil.disk_io_counters()
    time.sleep(0.3)
    io2 = psutil.disk_io_counters()
    read_speed = (io2.read_bytes - io1.read_bytes) / 0.3 / 1024 if io1 and io2 else 0
    write_speed = (io2.write_bytes - io1.write_bytes) / 0.3 / 1024 if io1 and io2 else 0

    return {
        "partitions": partitions,
        "read_kbs": round(read_speed, 1),
        "write_kbs": round(write_speed, 1),
    }


def get_network():
    """Bytes sent/recv, active connections, interface stats."""
    io = psutil.net_io_counters()
    try:
        connections = len(psutil.net_connections())
    except (PermissionError, OSError):
        connections = -1
    interfaces = {}
    for name, stats in psutil.net_if_stats().items():
        interfaces[name] = {"up": stats.isup, "speed_mbps": stats.speed}
    return {
        "bytes_sent_mb": round(io.bytes_sent / (1024 ** 2), 2),
        "bytes_recv_mb": round(io.bytes_recv / (1024 ** 2), 2),
        "active_connections": connections,
        "interfaces": interfaces,
    }


def get_uptime():
    """Formatted uptime string."""
    boot_time = psutil.boot_time()
    uptime_seconds = int(time.time() - boot_time)
    days, remainder = divmod(uptime_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, _ = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def get_processes(top=10):
    """Top CPU-consuming processes."""
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
        try:
            procs.append(p.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda p: p.get("cpu_percent") or 0, reverse=True)
    return procs[:top]


def get_temperature():
    """CPU temperature if a sensor is available."""
    return get_cpu().get("temp_c")


def get_full_status():
    """All system stats combined."""
    return {
        "cpu": get_cpu(),
        "ram": get_ram(),
        "disk": get_disk(),
        "network": get_network(),
        "uptime": get_uptime(),
        "top_processes": get_processes(5),
    }
