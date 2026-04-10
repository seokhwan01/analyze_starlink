#!/usr/bin/env python3
import json
import os
import re
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

path = sys.argv[1] if len(sys.argv) >= 2 else "."
out_dir = os.path.join(path, "analyze_log")
os.makedirs(out_dir, exist_ok=True)

iperf_file = os.path.join(path, "iperf.json")
tcpinfo_file = os.path.join(path, "ss_tcpinfo.log")

# ----------------------------
# iperf.json parsing
# ----------------------------
iperf_times = []
throughputs = []
jitters = []
losses = []
is_udp = False

if os.path.exists(iperf_file):
    with open(iperf_file) as f:
        data = json.load(f)

    is_udp = data.get("start", {}).get("test_start", {}).get("protocol", "").upper() == "UDP"

    for interval in data.get("intervals", []):
        s = interval.get("sum", {})
        t = s.get("end")
        bw = s.get("bits_per_second")
        if t is None or bw is None:
            continue

        iperf_times.append(float(t))
        throughputs.append(float(bw) / 1e6)

        if is_udp:
            jitters.append(float(s.get("jitter_ms", 0.0)))
            losses.append(float(s.get("lost_percent", 0.0)))

    if iperf_times:
        pairs = sorted(zip(iperf_times, throughputs), key=lambda x: x[0])
        iperf_times, throughputs = zip(*pairs)
        iperf_times = list(iperf_times)
        throughputs = list(throughputs)

# ----------------------------
# ss_tcpinfo.log parsing
# ----------------------------
tcp_times = []
cwnds = []
rtts = []

current_time = None
best_entry = None

def parse_metrics(line):
    cwnd = None
    rtt = None
    bytes_sent = -1

    m = re.search(r"cwnd:(\d+)", line)
    if m:
        cwnd = int(m.group(1))

    m = re.search(r"rtt:([0-9.]+)", line)
    if m:
        rtt = float(m.group(1))

    m = re.search(r"bytes_sent:(\d+)", line)
    if m:
        bytes_sent = int(m.group(1))

    return cwnd, rtt, bytes_sent

def flush_best():
    global best_entry
    if best_entry is not None:
        tcp_times.append(best_entry["time"])
        cwnds.append(best_entry["cwnd"])
        rtts.append(best_entry["rtt"])

if os.path.exists(tcpinfo_file):
    with open(tcpinfo_file) as f:
        for line in f:
            line = line.strip()

            if re.match(r"^\d+\.\d+$", line):
                flush_best()
                current_time = float(line)
                best_entry = None
                continue

            if "cwnd:" in line and "rtt:" in line:
                cwnd, rtt, bytes_sent = parse_metrics(line)
                if cwnd is None or rtt is None or current_time is None:
                    continue

                if best_entry is None or bytes_sent > best_entry["bytes_sent"]:
                    best_entry = {
                        "time": current_time,
                        "cwnd": cwnd,
                        "rtt": rtt,
                        "bytes_sent": bytes_sent,
                    }

    flush_best()

    if tcp_times:
        t0 = tcp_times[0]
        tcp_times = [t - t0 for t in tcp_times]

        cwnd_pairs = sorted(zip(tcp_times, cwnds), key=lambda x: x[0])
        tcp_times_cwnd, cwnds = zip(*cwnd_pairs)
        tcp_times_cwnd = list(tcp_times_cwnd)
        cwnds = list(cwnds)

        rtt_pairs = sorted(zip(tcp_times, rtts), key=lambda x: x[0])
        tcp_times_rtt, rtts = zip(*rtt_pairs)
        tcp_times_rtt = list(tcp_times_rtt)
        rtts = list(rtts)
    else:
        tcp_times_cwnd, tcp_times_rtt = [], []
else:
    tcp_times_cwnd, tcp_times_rtt = [], []

# ----------------------------
# helpers
# ----------------------------
def get_full_windows(max_time, window=50):
    """
    50초 단위의 '가득 찬 창'만 반환.
    예:
      max_time = 300.9 -> 0-50, 50-100, ..., 250-300
      300-350 같은 창은 생성 안 함
      300-301 같은 찌꺼기 창도 생성 안 함
    """
    last_full_end = int(max_time // window) * window
    if last_full_end == 0:
        return [(0, max_time)] if max_time > 0 else []
    return [(start, start + window) for start in range(0, last_full_end, window)]

def save_full_graph(x, y, ylabel, title, filename):
    if not x or not y:
        return
    plt.figure(figsize=(14, 5))
    plt.plot(x, y, linewidth=1)
    plt.scatter(x, y, s=10)
    plt.xlabel("Time (s)")
    plt.ylabel(ylabel)
    plt.title(title)
    plt.grid()
    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, filename), dpi=150, bbox_inches="tight")
    plt.close()

def save_split_graphs(x, y, ylabel, title_prefix, file_prefix, window=50, tick=1):
    if not x or not y:
        return

    max_time = max(x)
    ranges = get_full_windows(max_time, window)

    for start, end in ranges:
        xs, ys = [], []
        for tx, ty in zip(x, y):
            if start <= tx <= end:
                xs.append(tx)
                ys.append(ty)

        if not xs:
            continue

        plt.figure(figsize=(18, 5))
        plt.plot(xs, ys, linewidth=1)
        plt.scatter(xs, ys, s=10)
        plt.xlim(start, end)

        ax = plt.gca()
        ax.xaxis.set_major_locator(MultipleLocator(tick))
        plt.xticks(rotation=90, fontsize=8)

        plt.xlabel("Time (s)")
        plt.ylabel(ylabel)
        plt.title(f"{title_prefix} ({start:.0f}-{end:.0f}s)")
        plt.grid()
        plt.tight_layout()
        plt.savefig(
            os.path.join(out_dir, f"{file_prefix}_{int(start)}_{int(end)}.png"),
            dpi=150,
            bbox_inches="tight"
        )
        plt.close()

def save_stacked_overview(xt, yt, xc, yc, xr, yr, filename="overview_cwnd_throughput_rtt.png"):
    if not xt or not yt or not xc or not yc or not xr or not yr:
        return

    max_x = max(max(xt), max(xc), max(xr))

    fig, axes = plt.subplots(3, 1, figsize=(18, 12), sharex=True)

    axes[0].plot(xc, yc, linewidth=1)
    axes[0].scatter(xc, yc, s=8)
    axes[0].set_ylabel("cwnd")
    axes[0].set_title("cwnd over Time")
    axes[0].grid()

    axes[1].plot(xt, yt, linewidth=1)
    axes[1].scatter(xt, yt, s=8)
    axes[1].set_ylabel("Throughput (Mbps)")
    axes[1].set_title("Throughput over Time")
    axes[1].grid()

    axes[2].plot(xr, yr, linewidth=1)
    axes[2].scatter(xr, yr, s=8)
    axes[2].set_ylabel("RTT (ms)")
    axes[2].set_title("TCP RTT over Time")
    axes[2].set_xlabel("Time (s)")
    axes[2].grid()

    axes[2].xaxis.set_major_locator(MultipleLocator(5))
    plt.xticks(rotation=90, fontsize=8)

    for ax in axes:
        ax.set_xlim(0, max_x)

    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, filename), dpi=150, bbox_inches="tight")
    plt.close()

def save_split_stacked_overview(
    xt, yt, xc, yc, xr, yr,
    file_prefix="overview_cwnd_throughput_rtt",
    window=50,
    tick=1
):
    """
    위에서부터:
      1) cwnd
      2) throughput
      3) RTT

    50초 단위 full window만 생성.
    300~301 같은 찌꺼기 구간은 생성 안 함.
    """
    if not xt or not yt or not xc or not yc or not xr or not yr:
        return

    max_x = min(max(xt), max(xc), max(xr))
    ranges = get_full_windows(max_x, window)

    for start, end in ranges:
        xt_sub, yt_sub = [], []
        xc_sub, yc_sub = [], []
        xr_sub, yr_sub = [], []

        for t, v in zip(xt, yt):
            if start <= t <= end:
                xt_sub.append(t)
                yt_sub.append(v)

        for t, v in zip(xc, yc):
            if start <= t <= end:
                xc_sub.append(t)
                yc_sub.append(v)

        for t, v in zip(xr, yr):
            if start <= t <= end:
                xr_sub.append(t)
                yr_sub.append(v)

        if not xt_sub or not xc_sub or not xr_sub:
            continue

        fig, axes = plt.subplots(3, 1, figsize=(18, 12), sharex=True)

        axes[0].plot(xc_sub, yc_sub, linewidth=1)
        axes[0].scatter(xc_sub, yc_sub, s=8)
        axes[0].set_ylabel("cwnd")
        axes[0].set_title(f"cwnd over Time ({start}-{end}s)")
        axes[0].grid()

        axes[1].plot(xt_sub, yt_sub, linewidth=1)
        axes[1].scatter(xt_sub, yt_sub, s=8)
        axes[1].set_ylabel("Throughput (Mbps)")
        axes[1].set_title(f"Throughput over Time ({start}-{end}s)")
        axes[1].grid()

        axes[2].plot(xr_sub, yr_sub, linewidth=1)
        axes[2].scatter(xr_sub, yr_sub, s=8)
        axes[2].set_ylabel("RTT (ms)")
        axes[2].set_title(f"TCP RTT over Time ({start}-{end}s)")
        axes[2].set_xlabel("Time (s)")
        axes[2].grid()

        axes[2].xaxis.set_major_locator(MultipleLocator(tick))
        plt.xticks(rotation=90, fontsize=8)

        for ax in axes:
            ax.set_xlim(start, end)

        plt.tight_layout()
        plt.savefig(
            os.path.join(out_dir, f"{file_prefix}_{int(start)}_{int(end)}.png"),
            dpi=150,
            bbox_inches="tight"
        )
        plt.close()

# ----------------------------
# save basic graphs
# ----------------------------
save_full_graph(iperf_times, throughputs, "Throughput (Mbps)", "Throughput over Time", "iperf3.png")
save_full_graph(tcp_times_cwnd, cwnds, "cwnd", "cwnd over Time", "cwnd.png")
save_full_graph(tcp_times_rtt, rtts, "RTT (ms)", "TCP RTT over Time", "tcp_rtt.png")

# ----------------------------
# save 50s split graphs
# ----------------------------
save_split_graphs(iperf_times, throughputs, "Throughput (Mbps)", "Throughput over Time", "iperf3", window=50, tick=1)
save_split_graphs(tcp_times_cwnd, cwnds, "cwnd", "cwnd over Time", "cwnd", window=50, tick=1)
save_split_graphs(tcp_times_rtt, rtts, "RTT (ms)", "TCP RTT over Time", "tcp_rtt", window=50, tick=1)

# ----------------------------
# save overview graphs
# ----------------------------
save_stacked_overview(
    iperf_times, throughputs,
    tcp_times_cwnd, cwnds,
    tcp_times_rtt, rtts,
    filename="overview_cwnd_throughput_rtt.png"
)

save_split_stacked_overview(
    iperf_times, throughputs,
    tcp_times_cwnd, cwnds,
    tcp_times_rtt, rtts,
    file_prefix="overview_cwnd_throughput_rtt",
    window=50,
    tick=1
)

# ----------------------------
# UDP extra graphs
# ----------------------------
if is_udp and iperf_times:
    jt = iperf_times[:len(jitters)]
    ls = iperf_times[:len(losses)]

    save_full_graph(jt, jitters, "Jitter (ms)", "Server UDP Jitter over Time", "server_udp_jitter.png")
    save_full_graph(ls, losses, "Loss (%)", "Server UDP Loss over Time", "server_udp_loss.png")

    save_split_graphs(jt, jitters, "Jitter (ms)", "Server UDP Jitter over Time", "server_udp_jitter", window=50, tick=1)
    save_split_graphs(ls, losses, "Loss (%)", "Server UDP Loss over Time", "server_udp_loss", window=50, tick=1)

print(f"[OK] Saved graphs to: {out_dir}")