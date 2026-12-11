#!/bin/sh
# Start the local-only Ollama server, fetch only the configured primary model, and publish
# a small read-only resource snapshot for the application dashboard.
set -u

mkdir -p /telemetry
ollama serve &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true; wait "$server_pid" 2>/dev/null || true' TERM INT

until ollama list >/dev/null 2>&1; do
  sleep 1
done

model_present() {
  ollama list 2>/dev/null | awk -v model="$1" 'NR > 1 && $1 == model { found = 1 } END { exit !found }'
}

if ! model_present "${OLLAMA_MODEL:-qwen3:1.7b}"; then
  ollama pull "${OLLAMA_MODEL:-qwen3:1.7b}" || true
fi

read_cpu_usec() {
  if [ -r /sys/fs/cgroup/cpu.stat ]; then
    value=$(awk '$1 == "usage_usec" { print $2; found = 1 } END { if (!found) exit 1 }' /sys/fs/cgroup/cpu.stat 2>/dev/null) || value=
    if [ -n "$value" ]; then printf '%s' "$value"; return; fi
  fi
  if [ -r /sys/fs/cgroup/cpuacct/cpuacct.usage ]; then
    awk '{ printf "%.0f", $1 / 1000 }' /sys/fs/cgroup/cpuacct/cpuacct.usage 2>/dev/null
  fi
}

read_cpu_limit_cores() {
  if [ -r /sys/fs/cgroup/cpu.max ]; then
    awk '$1 == "max" { print 1; found = 1; exit } $1 != "max" && $2 > 0 { printf "%.6f", $1 / $2; found = 1; exit } END { if (!found) exit 1 }' /sys/fs/cgroup/cpu.max 2>/dev/null && return
  fi
  if [ -r /sys/fs/cgroup/cpu/cpu.cfs_quota_us ] && [ -r /sys/fs/cgroup/cpu/cpu.cfs_period_us ]; then
    quota=$(cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us 2>/dev/null)
    period=$(cat /sys/fs/cgroup/cpu/cpu.cfs_period_us 2>/dev/null)
    if [ "${quota:-0}" -gt 0 ] && [ "${period:-0}" -gt 0 ]; then
      awk -v quota="$quota" -v period="$period" 'BEGIN { printf "%.6f", quota / period }'
    elif [ "${quota:-0}" -eq -1 ]; then
      getconf _NPROCESSORS_ONLN 2>/dev/null
    fi
  fi
}

previous_cpu_usec=$(read_cpu_usec)
previous_time=$(awk '{ print $1 }' /proc/uptime)

while kill -0 "$server_pid" 2>/dev/null; do
  sampled_at=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
  if [ -r /sys/fs/cgroup/memory.current ]; then
    memory_bytes=$(cat /sys/fs/cgroup/memory.current 2>/dev/null || true)
  elif [ -r /sys/fs/cgroup/memory/memory.usage_in_bytes ]; then
    memory_bytes=$(cat /sys/fs/cgroup/memory/memory.usage_in_bytes 2>/dev/null || true)
  else
    memory_bytes=
  fi
  current_cpu_usec=$(read_cpu_usec)
  current_time=$(awk '{ print $1 }' /proc/uptime)
  cpu_quota=$(read_cpu_limit_cores)
  cpu_percent=null
  if [ -n "$previous_cpu_usec" ] && [ -n "$current_cpu_usec" ] && [ -n "$cpu_quota" ]; then
    cpu_percent=$(awk -v old="$previous_cpu_usec" -v now="$current_cpu_usec" -v old_t="$previous_time" -v now_t="$current_time" -v cores="$cpu_quota" 'BEGIN { elapsed = now_t - old_t; if (elapsed > 0 && cores > 0 && now >= old) printf "%.1f", ((now - old) / (elapsed * 1000000 * cores)) * 100; else print "null" }')
  fi
  [ -n "$memory_bytes" ] || memory_bytes=null

  gpu_util=null
  gpu_memory=null
  gpu_total=null
  if command -v nvidia-smi >/dev/null 2>&1; then
    gpu_values=$(nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits 2>/dev/null | head -n 1 || true)
    if [ -n "$gpu_values" ]; then
      gpu_util=$(printf '%s' "$gpu_values" | cut -d, -f1 | tr -d ' ')
      gpu_memory=$(printf '%s' "$gpu_values" | cut -d, -f2 | tr -d ' ')
      gpu_total=$(printf '%s' "$gpu_values" | cut -d, -f3 | tr -d ' ')
    fi
  fi

  temporary_file="/telemetry/runtime.$$.json"
  printf '{"sampled_at":"%s","cpu_percent_of_limit":%s,"ram_bytes":%s,"gpu_utilization_percent":%s,"gpu_memory_mib":%s,"gpu_total_mib":%s}\n' \
    "$sampled_at" "$cpu_percent" "$memory_bytes" "$gpu_util" "$gpu_memory" "$gpu_total" > "$temporary_file"
  mv "$temporary_file" /telemetry/runtime.json
  previous_cpu_usec=$current_cpu_usec
  previous_time=$current_time
  sleep 1
done &
metrics_pid=$!

wait "$server_pid"
server_status=$?
kill "$metrics_pid" 2>/dev/null || true
wait "$metrics_pid" 2>/dev/null || true
exit "$server_status"
