//! Direct monotonic clock helpers (`CLOCK_MONOTONIC` on Linux, ~15 ns vDSO).

/// Returns current host monotonic time in microseconds.
#[inline]
pub fn monotonic_us() -> u64 {
    monotonic_ns() / 1_000
}

/// Returns current host monotonic time in nanoseconds.
#[inline]
pub fn monotonic_ns() -> u64 {
    #[cfg(target_os = "linux")]
    {
        let mut ts = libc::timespec {
            tv_sec: 0,
            tv_nsec: 0,
        };
        // SAFETY: `ts` is a valid mutable pointer to `libc::timespec`.
        let rc = unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, &mut ts) };
        if rc == 0 {
            let secs = ts.tv_sec.max(0) as u64;
            let nsecs = ts.tv_nsec.max(0) as u64;
            return secs.saturating_mul(1_000_000_000).saturating_add(nsecs);
        }
        0
    }
    #[cfg(not(target_os = "linux"))]
    {
        use std::sync::OnceLock;
        use std::time::Instant;
        static ORIGIN: OnceLock<Instant> = OnceLock::new();
        let origin = ORIGIN.get_or_init(Instant::now);
        origin.elapsed().as_nanos() as u64
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn monotonic_clock_advances_and_is_nonzero() {
        let t0 = monotonic_ns();
        let u0 = monotonic_us();
        std::thread::sleep(std::time::Duration::from_millis(2));
        let t1 = monotonic_ns();
        let u1 = monotonic_us();
        assert!(t0 > 0);
        assert!(u0 > 0);
        assert!(t1 > t0);
        assert!(u1 >= u0 + 1_000);
    }
}
