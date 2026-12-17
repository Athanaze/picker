//! Start/stop hand PCB sensor recordings, named and indexed by Europe/Zurich time.
//!
//! Layout (one folder per Zurich calendar day, files sort chronologically by name):
//! ```text
//! <dir>/2026-12-17/2026-12-17_20-37-10_grip-test.csv    full-rate samples (~500 Hz)
//! <dir>/2026-12-17/2026-12-17_20-37-10_grip-test.json   RecordingMeta (start/end, counts)
//! ```
//! A dedicated writer thread drains the lock-free PCB telemetry ring every 10 ms, so
//! recording adds zero work to the serial RX / crash-supervisor hot path. Samples the
//! writer could not read before the ring wrapped are counted in `dropped_samples`.

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::fs::{self, File};
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use picker_core::{monotonic_us, unix_ms_now, PcbTelemetry, ZurichDateTime, ZURICH_TZ};
use picker_pcb::PcbTelemetryHub;
use serde::{Deserialize, Serialize};
use thiserror::Error;
use tracing::{info, warn};

/// CSV header; every row is one PCB sample in integer engineering units.
pub const CSV_COLUMNS: [&str; 25] = [
    "t_s",
    "time_zurich",
    "seq",
    "device_us",
    "fsr1_mN",
    "fsr2_mN",
    "fsr3_mN",
    "fsr4_mN",
    "fsr1_raw",
    "fsr2_raw",
    "fsr3_raw",
    "fsr4_raw",
    "ax_mg",
    "ay_mg",
    "az_mg",
    "gx_mdps",
    "gy_mdps",
    "gz_mdps",
    "mic_rms",
    "mic_band",
    "vdda_mV",
    "vbus_mV",
    "temp_C",
    "crash",
    "flags",
];
/// Columns `[SERIES_FIRST, SERIES_END)` are plottable numeric channels (`fsr1_mN` ..= `crash`).
const SERIES_FIRST: usize = 4;
const SERIES_END: usize = 24;

const WRITER_POLL: Duration = Duration::from_millis(10);
const META_REFRESH: Duration = Duration::from_secs(5);
/// Do not read ring slots this close to being overwritten by the producer.
const RING_SAFETY_MARGIN: u64 = 32;
const MAX_LABEL_CHARS: usize = 80;
const MAX_SERIES_POINTS: usize = 4000;

/// Metadata sidecar (`<id>.json`), also returned by the REST API and `/state`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RecordingMeta {
    /// `2026-12-17_20-37-10` or `2026-12-17_20-37-10_<label-slug>` (Zurich local time).
    pub id: String,
    pub label: Option<String>,
    /// Zurich calendar day of the start, `YYYY-MM-DD`.
    pub date: String,
    pub tz: String,
    pub start_unix_ms: i64,
    pub start_zurich: String,
    pub end_unix_ms: Option<i64>,
    pub end_zurich: Option<String>,
    pub duration_s: f64,
    pub samples: u64,
    pub dropped_samples: u64,
    pub bytes: u64,
    /// CSV path relative to the recordings directory.
    pub csv_file: String,
    pub active: bool,
    /// The server stopped (crash/power loss) before this recording was finalized.
    #[serde(default)]
    pub interrupted: bool,
}

/// Min/max envelope per bucket for plotting a finished recording.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Envelope {
    pub min: Vec<Option<f32>>,
    pub max: Vec<Option<f32>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RecordingSeries {
    pub id: String,
    pub t0_unix_ms: i64,
    pub duration_s: f64,
    pub points: usize,
    /// Bucket start, seconds since recording start.
    pub t_s: Vec<f64>,
    pub channels: BTreeMap<String, Envelope>,
}

#[derive(Debug, Error)]
pub enum RecorderError {
    #[error("a recording is already running: {0}")]
    AlreadyRecording(String),
    #[error("no recording is running")]
    NotRecording,
    #[error("recording '{0}' not found")]
    NotFound(String),
    #[error("invalid recording id")]
    InvalidId,
    #[error("recording I/O error: {0}")]
    Io(#[from] io::Error),
}

#[derive(Default)]
struct Counters {
    samples: AtomicU64,
    dropped: AtomicU64,
    bytes: AtomicU64,
}

struct ActiveRecording {
    meta: RecordingMeta,
    start_mono_us: u64,
    counters: Arc<Counters>,
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<io::Result<()>>>,
}

impl ActiveRecording {
    fn live_meta(&self) -> RecordingMeta {
        let mut m = self.meta.clone();
        m.samples = self.counters.samples.load(Ordering::Relaxed);
        m.dropped_samples = self.counters.dropped.load(Ordering::Relaxed);
        m.bytes = self.counters.bytes.load(Ordering::Relaxed);
        m.duration_s = monotonic_us().saturating_sub(self.start_mono_us) as f64 / 1e6;
        m
    }
}

/// Owns the recordings directory and at most one active recording.
pub struct Recorder {
    dir: RwLock<PathBuf>,
    hub: Arc<PcbTelemetryHub>,
    active: Mutex<Option<ActiveRecording>>,
}

/// Default recordings directory: `$PICKER_RECORDINGS_DIR`, else `~/picker-recordings`.
pub fn default_recordings_dir() -> PathBuf {
    if let Some(dir) = std::env::var_os("PICKER_RECORDINGS_DIR") {
        return PathBuf::from(dir);
    }
    match std::env::var_os("HOME") {
        Some(home) => PathBuf::from(home).join("picker-recordings"),
        None => PathBuf::from("picker-recordings"),
    }
}

fn slugify(label: &str) -> String {
    let mut slug = String::new();
    for ch in label.chars() {
        if ch.is_ascii_alphanumeric() {
            slug.push(ch.to_ascii_lowercase());
        } else if !slug.ends_with('-') && !slug.is_empty() {
            slug.push('-');
        }
        if slug.len() >= 40 {
            break;
        }
    }
    slug.trim_end_matches('-').to_string()
}

fn valid_id(id: &str) -> bool {
    id.len() >= 19
        && id.len() <= 80
        && id.is_char_boundary(10)
        && id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

fn write_json_atomic(path: &Path, meta: &RecordingMeta) -> io::Result<()> {
    let tmp = path.with_extension("json.tmp");
    let body = serde_json::to_vec_pretty(meta).map_err(io::Error::other)?;
    fs::write(&tmp, body)?;
    fs::rename(&tmp, path)
}

/// Appends one CSV row for `s`; `t0_*` anchor host monotonic time to wall-clock time.
fn format_row(out: &mut String, s: &PcbTelemetry, t0_mono_us: u64, t0_unix_ms: i64) {
    let rel_us = s.recv_us as i64 - t0_mono_us as i64;
    let z = ZurichDateTime::from_unix_ms(t0_unix_ms + rel_us.div_euclid(1000));
    let _ = write!(
        out,
        "{:.6},{:04}-{:02}-{:02} {:02}:{:02}:{:02}.{:03},{},{},",
        rel_us as f64 / 1e6,
        z.year,
        z.month,
        z.day,
        z.hour,
        z.minute,
        z.second,
        z.millis,
        s.seq,
        s.uptime_us
    );
    let f = &s.fsr_force_mn;
    let r = &s.fsr_raw12;
    let a = &s.accel_mg;
    let g = &s.gyro_mdps;
    let _ = writeln!(
        out,
        "{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{:.1},{},{}",
        f[0],
        f[1],
        f[2],
        f[3],
        r[0],
        r[1],
        r[2],
        r[3],
        a[0],
        a[1],
        a[2],
        g[0],
        g[1],
        g[2],
        s.mic_rms_lsb,
        s.mic_band_rms,
        s.vdda_mv,
        s.vbus_mv,
        f32::from(s.temp_c_x10) / 10.0,
        u8::from(s.imu_crash_latched),
        s.flags
    );
}

#[allow(clippy::too_many_arguments)]
fn writer_loop(
    hub: Arc<PcbTelemetryHub>,
    csv_path: PathBuf,
    json_path: PathBuf,
    meta: RecordingMeta,
    t0_mono_us: u64,
    start_index: u64,
    counters: Arc<Counters>,
    stop: Arc<AtomicBool>,
) -> io::Result<()> {
    let ring = Arc::clone(&hub.ring);
    let capacity = ring.capacity() as u64;
    let mut out = BufWriter::with_capacity(1 << 16, File::create(&csv_path)?);
    let mut line = String::with_capacity(512);
    line.push_str(&CSV_COLUMNS.join(","));
    line.push('\n');
    out.write_all(line.as_bytes())?;
    let mut bytes = line.len() as u64;

    let mut next = start_index;
    let mut last_meta = Instant::now();
    loop {
        // Read the stop flag BEFORE draining so the final drain includes every sample
        // published up to the moment `stop()` was requested.
        let stopping = stop.load(Ordering::Acquire);
        let count = ring.count();
        let oldest_safe = count.saturating_sub(capacity - RING_SAFETY_MARGIN);
        if next < oldest_safe {
            counters
                .dropped
                .fetch_add(oldest_safe - next, Ordering::Relaxed);
            next = oldest_safe;
        }
        while next < count {
            let sample = ring.read_index(next);
            // A slot read can race the producer lapping the ring; re-check afterwards.
            let lapped = ring.count().saturating_sub(next) >= capacity;
            match sample {
                Some(s) if !lapped => {
                    line.clear();
                    format_row(&mut line, &s, t0_mono_us, meta.start_unix_ms);
                    out.write_all(line.as_bytes())?;
                    bytes += line.len() as u64;
                    counters.samples.fetch_add(1, Ordering::Relaxed);
                }
                _ => {
                    counters.dropped.fetch_add(1, Ordering::Relaxed);
                }
            }
            next += 1;
        }
        counters.bytes.store(bytes, Ordering::Relaxed);
        if stopping {
            break;
        }
        if last_meta.elapsed() >= META_REFRESH {
            last_meta = Instant::now();
            out.flush()?;
            let mut m = meta.clone();
            m.samples = counters.samples.load(Ordering::Relaxed);
            m.dropped_samples = counters.dropped.load(Ordering::Relaxed);
            m.bytes = bytes;
            m.duration_s = monotonic_us().saturating_sub(t0_mono_us) as f64 / 1e6;
            write_json_atomic(&json_path, &m)?;
        }
        thread::sleep(WRITER_POLL);
    }
    out.flush()?;
    out.into_inner().map_err(|e| e.into_error())?.sync_all()
}

impl Recorder {
    pub fn new(dir: PathBuf, hub: Arc<PcbTelemetryHub>) -> Arc<Self> {
        Arc::new(Self {
            dir: RwLock::new(dir),
            hub,
            active: Mutex::new(None),
        })
    }

    pub fn dir(&self) -> PathBuf {
        self.dir.read().map(|d| d.clone()).unwrap_or_default()
    }

    pub fn set_dir(&self, dir: PathBuf) {
        if let Ok(mut d) = self.dir.write() {
            *d = dir;
        }
    }

    /// Starts recording all PCB samples from now on.
    pub fn start(&self, label: Option<String>) -> Result<RecordingMeta, RecorderError> {
        let mut active = self
            .active
            .lock()
            .map_err(|_| io::Error::other("poisoned"))?;
        if let Some(a) = active.as_ref() {
            return Err(RecorderError::AlreadyRecording(a.meta.id.clone()));
        }
        let label = label
            .map(|l| l.trim().chars().take(MAX_LABEL_CHARS).collect::<String>())
            .filter(|l| !l.is_empty());

        let t0_mono_us = monotonic_us();
        // Everything published from this instant on belongs to the recording, even samples
        // that arrive before the writer thread is scheduled.
        let start_index = self.hub.ring.count();
        let start_unix_ms = unix_ms_now();
        let z = ZurichDateTime::from_unix_ms(start_unix_ms);
        let date = z.date_string();
        let day_dir = self.dir().join(&date);
        fs::create_dir_all(&day_dir)?;

        let mut base = z.file_stem();
        if let Some(slug) = label.as_deref().map(slugify).filter(|s| !s.is_empty()) {
            base.push('_');
            base.push_str(&slug);
        }
        let mut id = base.clone();
        let mut n = 2;
        while day_dir.join(format!("{id}.csv")).exists()
            || day_dir.join(format!("{id}.json")).exists()
        {
            id = format!("{base}-{n}");
            n += 1;
        }
        let csv_path = day_dir.join(format!("{id}.csv"));
        let json_path = day_dir.join(format!("{id}.json"));

        let meta = RecordingMeta {
            id: id.clone(),
            label,
            date: date.clone(),
            tz: ZURICH_TZ.to_string(),
            start_unix_ms,
            start_zurich: z.rfc3339(),
            end_unix_ms: None,
            end_zurich: None,
            duration_s: 0.0,
            samples: 0,
            dropped_samples: 0,
            bytes: 0,
            csv_file: format!("{date}/{id}.csv"),
            active: true,
            interrupted: false,
        };
        write_json_atomic(&json_path, &meta)?;

        let counters = Arc::new(Counters::default());
        let stop = Arc::new(AtomicBool::new(false));
        let thread = {
            let hub = Arc::clone(&self.hub);
            let meta = meta.clone();
            let counters = Arc::clone(&counters);
            let stop = Arc::clone(&stop);
            thread::Builder::new()
                .name("pcb-recorder".to_string())
                .spawn(move || {
                    writer_loop(
                        hub,
                        csv_path,
                        json_path,
                        meta,
                        t0_mono_us,
                        start_index,
                        counters,
                        stop,
                    )
                })?
        };
        info!(id = %id, "recording started");
        *active = Some(ActiveRecording {
            meta: meta.clone(),
            start_mono_us: t0_mono_us,
            counters,
            stop,
            thread: Some(thread),
        });
        Ok(meta)
    }

    /// Stops the active recording, flushes the CSV and finalizes its metadata.
    pub fn stop(&self) -> Result<RecordingMeta, RecorderError> {
        let mut rec = {
            let mut active = self
                .active
                .lock()
                .map_err(|_| io::Error::other("poisoned"))?;
            active.take().ok_or(RecorderError::NotRecording)?
        };
        rec.stop.store(true, Ordering::Release);
        let end_unix_ms = unix_ms_now();
        let writer_result = rec
            .thread
            .take()
            .map(|t| {
                t.join()
                    .unwrap_or_else(|_| Err(io::Error::other("writer panicked")))
            })
            .unwrap_or(Ok(()));
        let mut meta = rec.live_meta();
        meta.active = false;
        meta.end_unix_ms = Some(end_unix_ms);
        meta.end_zurich = Some(ZurichDateTime::from_unix_ms(end_unix_ms).rfc3339());
        meta.duration_s = (end_unix_ms - meta.start_unix_ms).max(0) as f64 / 1000.0;
        let json_path = self
            .dir()
            .join(&meta.date)
            .join(format!("{}.json", meta.id));
        write_json_atomic(&json_path, &meta)?;
        if let Err(err) = writer_result {
            warn!(id = %meta.id, error = %err, "recording writer reported an error");
            meta.interrupted = true;
        }
        info!(id = %meta.id, samples = meta.samples, dropped = meta.dropped_samples, "recording stopped");
        Ok(meta)
    }

    /// Live metadata of the running recording, if any.
    pub fn active(&self) -> Option<RecordingMeta> {
        self.active
            .lock()
            .ok()?
            .as_ref()
            .map(ActiveRecording::live_meta)
    }

    /// Finished (and interrupted) recordings, newest first; excludes the active one.
    pub fn list(&self) -> io::Result<Vec<RecordingMeta>> {
        let dir = self.dir();
        let active_id = self.active().map(|m| m.id);
        let mut out = Vec::new();
        let days = match fs::read_dir(&dir) {
            Ok(d) => d,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(out),
            Err(e) => return Err(e),
        };
        for day in days.flatten() {
            if !day.file_type().map(|t| t.is_dir()).unwrap_or(false) {
                continue;
            }
            for entry in fs::read_dir(day.path())?.flatten() {
                let path = entry.path();
                if path.extension().and_then(|e| e.to_str()) != Some("json") {
                    continue;
                }
                let Ok(body) = fs::read(&path) else { continue };
                let Ok(mut meta) = serde_json::from_slice::<RecordingMeta>(&body) else {
                    continue;
                };
                if active_id.as_deref() == Some(meta.id.as_str()) {
                    continue;
                }
                if meta.active {
                    // Left "active" by a server that never called stop(): report what is on disk.
                    meta.active = false;
                    meta.interrupted = true;
                    if let Ok(md) = fs::metadata(dir.join(&meta.csv_file)) {
                        meta.bytes = md.len();
                    }
                }
                out.push(meta);
            }
        }
        out.sort_by(|a, b| b.start_unix_ms.cmp(&a.start_unix_ms));
        Ok(out)
    }

    fn meta_for(&self, id: &str) -> Result<RecordingMeta, RecorderError> {
        if !valid_id(id) {
            return Err(RecorderError::InvalidId);
        }
        if let Some(active) = self.active().filter(|m| m.id == id) {
            return Ok(active);
        }
        let path = self.dir().join(&id[..10]).join(format!("{id}.json"));
        let body = fs::read(&path).map_err(|_| RecorderError::NotFound(id.to_string()))?;
        serde_json::from_slice(&body).map_err(|_| RecorderError::NotFound(id.to_string()))
    }

    /// Absolute CSV path for a recording id (validated against path traversal).
    pub fn csv_path(&self, id: &str) -> Result<PathBuf, RecorderError> {
        let meta = self.meta_for(id)?;
        let path = self.dir().join(&meta.date).join(format!("{}.csv", meta.id));
        if path.is_file() {
            Ok(path)
        } else {
            Err(RecorderError::NotFound(id.to_string()))
        }
    }

    /// Downsamples a recording into `points` min/max buckets per channel.
    pub fn series(&self, id: &str, points: usize) -> Result<RecordingSeries, RecorderError> {
        let meta = self.meta_for(id)?;
        let path = self.csv_path(id)?;
        let points = points.clamp(10, MAX_SERIES_POINTS);
        let duration_s = meta.duration_s.max(1e-3);
        let n_ch = SERIES_END - SERIES_FIRST;
        let mut mins = vec![vec![f32::INFINITY; points]; n_ch];
        let mut maxs = vec![vec![f32::NEG_INFINITY; points]; n_ch];

        let reader = BufReader::with_capacity(1 << 16, File::open(path)?);
        let mut lines = reader.lines();
        let _header = lines.next();
        for line in lines {
            let line = line?;
            let mut fields = line.split(',');
            let Some(t) = fields.next().and_then(|v| v.parse::<f64>().ok()) else {
                continue;
            };
            let bucket = ((t / duration_s) * points as f64)
                .floor()
                .clamp(0.0, (points - 1) as f64) as usize;
            for (i, field) in fields.skip(SERIES_FIRST - 1).take(n_ch).enumerate() {
                if let Ok(v) = field.parse::<f32>() {
                    let (lo, hi) = (&mut mins[i][bucket], &mut maxs[i][bucket]);
                    *lo = lo.min(v);
                    *hi = hi.max(v);
                }
            }
        }

        let finite = |v: f32| v.is_finite().then_some(v);
        let channels = CSV_COLUMNS[SERIES_FIRST..SERIES_END]
            .iter()
            .enumerate()
            .map(|(i, name)| {
                (
                    (*name).to_string(),
                    Envelope {
                        min: mins[i].iter().copied().map(finite).collect(),
                        max: maxs[i].iter().copied().map(finite).collect(),
                    },
                )
            })
            .collect();
        Ok(RecordingSeries {
            id: meta.id,
            t0_unix_ms: meta.start_unix_ms,
            duration_s: meta.duration_s,
            points,
            t_s: (0..points)
                .map(|i| i as f64 * duration_s / points as f64)
                .collect(),
            channels,
        })
    }

    /// Finalizes any running recording (graceful shutdown).
    pub fn shutdown(&self) {
        if self.active().is_some() {
            if let Err(err) = self.stop() {
                warn!(error = %err, "failed to finalize recording on shutdown");
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "picker-rec-test-{tag}-{}-{}",
            std::process::id(),
            monotonic_us()
        ));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn slug_and_id_validation() {
        assert_eq!(
            slugify("  Grip test #3 (TPU berry)! "),
            "grip-test-3-tpu-berry"
        );
        assert_eq!(slugify("%%%"), "");
        assert!(valid_id("2026-12-17_20-37-10_grip-test"));
        assert!(!valid_id("../../etc/passwd"));
        assert!(!valid_id("2026-12-17/../x_aaaaaaaa"));
    }

    #[test]
    fn records_every_sample_lists_and_downsamples() {
        let dir = temp_dir("rec");
        let hub = Arc::new(PcbTelemetryHub::new());
        let rec = Recorder::new(dir.clone(), Arc::clone(&hub));

        let meta = rec.start(Some("Grip test".into())).unwrap();
        assert!(meta.id.ends_with("_grip-test"));
        assert!(meta.start_zurich.contains('T'));
        assert!(matches!(
            rec.start(None),
            Err(RecorderError::AlreadyRecording(_))
        ));

        // Producer at ~5 kHz bursts (10x real rate) to exercise ring draining.
        for i in 0..1500u32 {
            let mut s = PcbTelemetry::nominal(i, u64::from(i) * 2000, monotonic_us());
            s.fsr_force_mn = [i as u16, 0, 0, 0];
            s.gyro_mdps = [-(i as i32), 0, 0];
            hub.publish(&s);
            if i % 50 == 0 {
                thread::sleep(Duration::from_millis(10));
            }
        }
        thread::sleep(Duration::from_millis(30));
        assert_eq!(rec.active().unwrap().id, meta.id);
        let done = rec.stop().unwrap();
        assert!(!done.active && done.end_zurich.is_some());
        assert_eq!(done.samples + done.dropped_samples, 1500);
        assert_eq!(
            done.dropped_samples, 0,
            "writer must keep up with bursty input"
        );
        assert!(matches!(rec.stop(), Err(RecorderError::NotRecording)));

        let csv = fs::read_to_string(rec.csv_path(&done.id).unwrap()).unwrap();
        let mut lines = csv.lines();
        assert_eq!(lines.next().unwrap(), CSV_COLUMNS.join(","));
        let first: Vec<&str> = lines.next().unwrap().split(',').collect();
        assert_eq!(first.len(), CSV_COLUMNS.len());
        assert_eq!(first[2], "0"); // seq
        assert_eq!(csv.lines().count(), 1501);

        let listed = rec.list().unwrap();
        assert_eq!(listed.len(), 1);
        assert_eq!(listed[0], done);

        let series = rec.series(&done.id, 20).unwrap();
        assert_eq!(series.points, 20);
        let fsr1 = &series.channels["fsr1_mN"];
        let max_seen = fsr1.max.iter().flatten().fold(0.0f32, |a, &b| a.max(b));
        assert_eq!(max_seen, 1499.0);
        let gx_min = series.channels["gx_mdps"]
            .min
            .iter()
            .flatten()
            .fold(0.0f32, |a, &b| a.min(b));
        assert_eq!(gx_min, -1499.0);
        assert!(matches!(
            rec.series("../x", 10),
            Err(RecorderError::InvalidId)
        ));

        fs::remove_dir_all(dir).ok();
    }

    #[test]
    fn unfinalized_recording_is_listed_as_interrupted() {
        let dir = temp_dir("int");
        let hub = Arc::new(PcbTelemetryHub::new());
        {
            let rec = Recorder::new(dir.clone(), Arc::clone(&hub));
            let meta = rec.start(None).unwrap();
            // Simulate a crash: forget the writer without calling stop().
            let mut guard = rec.active.lock().unwrap();
            let active = guard.take().unwrap();
            active.stop.store(true, Ordering::Release);
            drop(guard);
            let _ = active.thread.map(|t| t.join());
            let fresh = Recorder::new(dir.clone(), Arc::clone(&hub));
            let listed = fresh.list().unwrap();
            assert_eq!(listed.len(), 1);
            assert_eq!(listed[0].id, meta.id);
            assert!(listed[0].interrupted && !listed[0].active);
        }
        fs::remove_dir_all(dir).ok();
    }
}
