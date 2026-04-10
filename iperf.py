#!/usr/bin/env python3
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

path = sys.argv[1] if len(sys.argv) >= 2 else "."
json_file = os.path.join(path, "iperf.json")
out_dir = os.path.join(path, "analyze_log")
os.makedirs(out_dir, exist_ok=True)

if not os.path.exists(json_file):
    print(f"[WARN] Missing {json_file}", file=sys.stderr)
    sys.exit(0)

with open(json_file) as f:
    data = json.load(f)

times = []
throughputs = []
jitters = []
losses = []

is_udp = data.get("start", {}).get("test_start", {}).get("protocol", "").upper() == "UDP"

for interval in data.get("intervals", []):
    s = interval.get("sum", {})
    t = s.get("end")
    bw = s.get("bits_per_second")
    if t is None or bw is None:
        continue

    times.append(float(t))
    throughputs.append(float(bw) / 1e6)

    if is_udp:
        jitters.append(float(s.get("jitter_ms", 0.0)))
        losses.append(float(s.get("lost_percent", 0.0)))

if not times:
    print("[WARN] No iperf interval data found", file=sys.stderr)
    sys.exit(0)

pairs = sorted(zip(times, throughputs), key=lambda x: x[0])
times, throughputs = zip(*pairs)
times = list(times)
throughputs = list(throughputs)

def save_full_graph(x, y, ylabel, title, filename):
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
    if not x:
        return

    max_time = max(x)
    start = 0

    while start < max_time:
        end = min(start + window, max_time)

        xs = []
        ys = []
        for tx, ty in zip(x, y):
            if start <= tx <= end:
                xs.append(tx)
                ys.append(ty)

        if xs:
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

        start += window

save_full_graph(times, throughputs, "Throughput (Mbps)", "Throughput over Time", "iperf3.png")
save_split_graphs(times, throughputs, "Throughput (Mbps)", "Throughput over Time", "iperf3", window=50, tick=1)

if is_udp:
    jt = times[:len(jitters)]
    ls = times[:len(losses)]

    save_full_graph(jt, jitters, "Jitter (ms)", "Server UDP Jitter over Time", "server_udp_jitter.png")
    save_split_graphs(jt, jitters, "Jitter (ms)", "Server UDP Jitter over Time", "server_udp_jitter", window=50, tick=1)

    save_full_graph(ls, losses, "Loss (%)", "Server UDP Loss over Time", "server_udp_loss.png")
    save_split_graphs(ls, losses, "Loss (%)", "Server UDP Loss over Time", "server_udp_loss", window=50, tick=1)