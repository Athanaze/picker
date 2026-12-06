//! Lightweight non-blocking Linux / Raspberry Pi system monitor.
//!
//! Periodically refreshes CPU usage (`/proc/stat`), RAM usage (`/proc/meminfo`),
//! SoC temperature (`/sys/class/thermal/thermal_zone0/temp`), hostname
//! (`/proc/sys/kernel/hostname`), and Raspberry Pi power/thermal throttle bits
//! (`vcgencmd get_throttled`) on a dedicated background thread every ~2 seconds so
//! `/ws/telemetry` and `/state` reads are strictly non-blocking (`< 1 us`).

use std::fs;
use std::io::ErrorKind;
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, RwLock};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use picker_core::monotonic_us;
use serde::{Deserialize, Serialize};

/// Non-blocking host / Raspberry Pi 3B system health snapshot consumed by Mission Control.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SystemSnapshot {
    pub hostname: String,
    pub ram_used_mb: f32,
    pub ram_total_mb: f32,
    pub cpu_pct: f32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cpu_temp_c: Option<f32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub throttled_hex: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub throttled: Option<u32>,
    pub updated_us: u64,
}

impl Default for SystemSnapshot {
    fn default() -> Self {
        Self {
            hostname: "unknown".to_string(),
            ram_used_mb: 0.0,
            ram_total_mb: 0.0,
            cpu_pct: 0.0,
            cpu_temp_c: None,
            throttled_hex: None,
            throttled: None,
            updated_us: 0,
        }
    }
}

#[derive(Debug, Clone, Copy, Default)]
struct CpuTimes {
    total: u64,
    idle: u64,
}

/// Background Linux/Pi system monitor with lock-free-style cached snapshots.
pub struct SystemMonitor {
    snapshot: Arc<RwLock<SystemSnapshot>>,
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl SystemMonitor {
    /// Spawns a background sampler thread refreshed every `interval` (default `2 s`).
    /// Captures one synchronous initial sample before returning so `snapshot()` is warm at `t=0`.
    pub fn spawn(interval: Duration) -> std::io::Result<Self> {
        let interval = interval.max(Duration::from_millis(250));
        let hostname = read_hostname();
        let mut prev_cpu = read_proc_stat_cpu();
        let mut vcgencmd_enabled = true;
        let initial = sample_once(&hostname, &mut prev_cpu, &mut vcgencmd_enabled);

        let snapshot = Arc::new(RwLock::new(initial));
        let stop = Arc::new(AtomicBool::new(false));

        let snap_t = Arc::clone(&snapshot);
        let stop_t = Arc::clone(&stop);

        let handle = thread::Builder::new()
            .name("picker-sysmon".to_string())
            .spawn(move || {
                while !stop_t.load(Ordering::Acquire) {
                    sleep_interruptible(&stop_t, interval);
                    if stop_t.load(Ordering::Acquire) {
                        break;
                    }
                    let next = sample_once(&hostname, &mut prev_cpu, &mut vcgencmd_enabled);
                    if let Ok(mut guard) = snap_t.write() {
                        *guard = next;
                    }
                }
            })?;

        Ok(Self {
            snapshot,
            stop,
            thread: Some(handle),
        })
    }

    /// Returns the latest cached system telemetry snapshot without any filesystem or subprocess I/O.
    pub fn snapshot(&self) -> SystemSnapshot {
        self.snapshot
            .read()
            .map(|g| g.clone())
            .unwrap_or_default()
    }

    /// Signals the background sampler thread to stop and joins it cleanly.
    pub fn shutdown(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(h) = self.thread.take() {
            let _ = h.join();
        }
    }
}

impl Drop for SystemMonitor {
    fn drop(&mut self) {
        self.shutdown();
    }
}

fn sleep_interruptible(stop: &AtomicBool, dur: Duration) {
    let step = Duration::from_millis(50);
    let mut rem = dur;
    while !rem.is_zero() && !stop.load(Ordering::Acquire) {
        let s = rem.min(step);
        thread::sleep(s);
        rem = rem.saturating_sub(s);
    }
}

fn sample_once(
    hostname: &str,
    prev_cpu: &mut Option<CpuTimes>,
    vcgencmd_enabled: &mut bool,
) -> SystemSnapshot {
    let cur_cpu = read_proc_stat_cpu();
    let cpu_pct = match (*prev_cpu, cur_cpu) {
        (Some(prev), Some(cur)) => compute_cpu_pct(prev, cur),
        _ => 0.0,
    };
    if cur_cpu.is_some() {
        *prev_cpu = cur_cpu;
    }

    let (ram_used_mb, ram_total_mb) = read_meminfo_mb().unwrap_or((0.0, 0.0));
    let cpu_temp_c = read_thermal_zone0_c();
    let throttled = if *vcgencmd_enabled {
        match read_vcgencmd_throttled() {
            VcgencmdResult::Bits(bits) => Some(bits),
            VcgencmdResult::NotFound => {
                *vcgencmd_enabled = false;
                None
            }
            VcgencmdResult::Unavailable => None,
        }
    } else {
        None
    };

    SystemSnapshot {
        hostname: hostname.to_string(),
        ram_used_mb,
        ram_total_mb,
        cpu_pct,
        cpu_temp_c,
        throttled_hex: throttled.map(|b| format!("0x{b:x}")),
        throttled,
        updated_us: monotonic_us(),
    }
}

fn read_hostname() -> String {
    for path in ["/proc/sys/kernel/hostname", "/etc/hostname"] {
        if let Ok(raw) = fs::read_to_string(path) {
            let trimmed = raw.trim();
            if !trimmed.is_empty() {
                return trimmed.to_string();
            }
        }
    }
    "unknown".to_string()
}

fn read_proc_stat_cpu() -> Option<CpuTimes> {
    let raw = fs::read_to_string("/proc/stat").ok()?;
    parse_proc_stat_cpu(&raw)
}

fn parse_proc_stat_cpu(raw: &str) -> Option<CpuTimes> {
    let first_line = raw.lines().find(|line| line.starts_with("cpu "))?;
    let mut parts = first_line.split_whitespace();
    let _label = parts.next()?;
    let nums: Vec<u64> = parts.filter_map(|p| p.parse::<u64>().ok()).collect();
    if nums.len() < 4 {
        return None;
    }
    let idle = nums[3].saturating_add(nums.get(4).copied().unwrap_or(0));
    let total = nums.iter().copied().fold(0u64, u64::saturating_add);
    Some(CpuTimes { total, idle })
}

fn compute_cpu_pct(prev: CpuTimes, cur: CpuTimes) -> f32 {
    let d_total = cur.total.saturating_sub(prev.total);
    let d_idle = cur.idle.saturating_sub(prev.idle);
    if d_total == 0 {
        return 0.0;
    }
    let busy = d_total.saturating_sub(d_idle);
    ((busy as f32 / d_total as f32) * 100.0).clamp(0.0, 100.0)
}

fn read_meminfo_mb() -> Option<(f32, f32)> {
    let raw = fs::read_to_string("/proc/meminfo").ok()?;
    parse_meminfo_mb(&raw)
}

fn parse_meminfo_mb(raw: &str) -> Option<(f32, f32)> {
    let mut total_kb: Option<u64> = None;
    let mut avail_kb: Option<u64> = None;
    let mut free_kb: u64 = 0;
    let mut buffers_kb: u64 = 0;
    let mut cached_kb: u64 = 0;

    for line in raw.lines() {
        let mut parts = line.split_whitespace();
        let Some(key) = parts.next() else { continue };
        let Some(val) = parts.next().and_then(|v| v.parse::<u64>().ok()) else {
            continue;
        };
        match key {
            "MemTotal:" => total_kb = Some(val),
            "MemAvailable:" => avail_kb = Some(val),
            "MemFree:" => free_kb = val,
            "Buffers:" => buffers_kb = val,
            "Cached:" => cached_kb = val,
            _ => {}
        }
    }

    let total = total_kb?;
    let avail = avail_kb.unwrap_or_else(|| free_kb.saturating_add(buffers_kb).saturating_add(cached_kb));
    let used = total.saturating_sub(avail);
    Some((used as f32 / 1024.0, total as f32 / 1024.0))
}

fn read_thermal_zone0_c() -> Option<f32> {
    let raw = fs::read_to_string("/sys/class/thermal/thermal_zone0/temp").ok()?;
    let milli_c: i64 = raw.trim().parse().ok()?;
    Some(milli_c as f32 / 1000.0)
}

enum VcgencmdResult {
    Bits(u32),
    NotFound,
    Unavailable,
}

fn read_vcgencmd_throttled() -> VcgencmdResult {
    let out = match Command::new("vcgencmd").arg("get_throttled").output() {
        Ok(o) => o,
        Err(err) if err.kind() == ErrorKind::NotFound => return VcgencmdResult::NotFound,
        Err(_) => return VcgencmdResult::Unavailable,
    };
    if !out.status.success() {
        return VcgencmdResult::Unavailable;
    }
    let text = String::from_utf8_lossy(&out.stdout);
    match parse_vcgencmd_throttled(&text) {
        Some(bits) => VcgencmdResult::Bits(bits),
        None => VcgencmdResult::Unavailable,
    }
}

fn parse_vcgencmd_throttled(text: &str) -> Option<u32> {
    let trimmed = text.trim();
    let hex = trimmed.strip_prefix("throttled=").unwrap_or(trimmed).trim();
    let hex = hex
        .strip_prefix("0x")
        .or_else(|| hex.strip_prefix("0X"))
        .unwrap_or(hex);
    u32::from_str_radix(hex, 16).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_proc_stat_meminfo_and_vcgencmd() {
        let stat_a = "cpu  100 0 50 850 0 0 0 0 0 0\ncpu0 50 0 25 425 0 0 0 0 0 0\n";
        let stat_b = "cpu  130 0 70 900 0 0 0 0 0 0\ncpu0 65 0 35 450 0 0 0 0 0 0\n";
        let a = parse_proc_stat_cpu(stat_a).unwrap();
        let b = parse_proc_stat_cpu(stat_b).unwrap();
        let pct = compute_cpu_pct(a, b);
        assert!((pct - 50.0).abs() < 0.01, "expected 50%, got {pct}");

        let mem = "MemTotal:       948224 kB\nMemFree:        120000 kB\nMemAvailable:   614400 kB\n";
        let (used_mb, total_mb) = parse_meminfo_mb(mem).unwrap();
        assert!((total_mb - 926.0).abs() < 0.1);
        assert!((used_mb - 326.0).abs() < 0.1);

        assert_eq!(parse_vcgencmd_throttled("throttled=0x0\n"), Some(0));
        assert_eq!(parse_vcgencmd_throttled("throttled=0x50005\n"), Some(0x50005));
    }
}
