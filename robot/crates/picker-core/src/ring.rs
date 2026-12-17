//! Lock-free single-producer multi-consumer seqlock ring buffer for `Copy` telemetry samples.
//!
//! Designed for 500-1000 Hz STM32G431 telemetry ingestion with zero heap allocation
//! and zero mutex blocking on the serial RX hot path.

use std::cell::UnsafeCell;
use std::sync::atomic::{AtomicU64, Ordering};

struct Slot<T: Copy> {
    /// Even = stable data, odd = write in progress.
    seq: AtomicU64,
    val: UnsafeCell<T>,
}

// SAFETY: `Slot<T>` synchronizes concurrent reads against the single writer via
// acquire/release atomic sequence counters (`seq`) and `T: Copy + Send`.
unsafe impl<T: Copy + Send> Sync for Slot<T> {}
unsafe impl<T: Copy + Send> Send for Slot<T> {}

/// Fixed-capacity (`N` must be a power of 2) lock-free latest-history telemetry ring.
pub struct TelemetryRing<T: Copy, const N: usize> {
    write_idx: AtomicU64,
    slots: [Slot<T>; N],
}

impl<T: Copy + Default, const N: usize> Default for TelemetryRing<T, N> {
    fn default() -> Self {
        Self::new(T::default())
    }
}

impl<T: Copy, const N: usize> TelemetryRing<T, N> {
    /// Creates a ring pre-initialized with `init`. `N` must be a non-zero power of 2.
    pub fn new(init: T) -> Self {
        assert!(N > 0 && N.is_power_of_two(), "TelemetryRing capacity must be a power of 2");
        Self {
            write_idx: AtomicU64::new(0),
            slots: std::array::from_fn(|_| Slot {
                seq: AtomicU64::new(0),
                val: UnsafeCell::new(init),
            }),
        }
    }

    /// Publishes a new sample with zero allocation and zero blocking (single-producer).
    #[inline]
    pub fn push(&self, value: T) {
        let idx = self.write_idx.load(Ordering::Relaxed);
        let slot = &self.slots[(idx as usize) & (N - 1)];
        let s = slot.seq.load(Ordering::Relaxed);
        // Mark write in progress (odd).
        slot.seq.store(s.wrapping_add(1), Ordering::Release);
        // SAFETY: Single producer owns writes while `slot.seq` is odd.
        unsafe {
            *slot.val.get() = value;
        }
        // Publish complete (even).
        slot.seq.store(s.wrapping_add(2), Ordering::Release);
        self.write_idx.store(idx.wrapping_add(1), Ordering::Release);
    }

    /// Number of slots; readers must treat indices older than `count() - capacity()` as lost.
    #[inline]
    pub const fn capacity(&self) -> usize {
        N
    }

    /// Total number of samples published since creation.
    #[inline]
    pub fn count(&self) -> u64 {
        self.write_idx.load(Ordering::Acquire)
    }

    /// Reads the newest published sample lock-free (returns `None` if empty).
    #[inline]
    pub fn latest(&self) -> Option<T> {
        let total = self.write_idx.load(Ordering::Acquire);
        if total == 0 {
            return None;
        }
        self.read_index(total - 1)
    }

    /// Reads a sample at a specific monotonic index if still valid and uncorrupted.
    pub fn read_index(&self, index: u64) -> Option<T> {
        let slot = &self.slots[(index as usize) & (N - 1)];
        for _ in 0..8 {
            let s1 = slot.seq.load(Ordering::Acquire);
            if s1 & 1 == 1 {
                std::hint::spin_loop();
                continue;
            }
            // SAFETY: Torn reads are detected by re-checking `slot.seq` after copying `T`.
            let val = unsafe { std::ptr::read_volatile(slot.val.get()) };
            std::sync::atomic::fence(Ordering::Acquire);
            let s2 = slot.seq.load(Ordering::Acquire);
            if s1 == s2 {
                return Some(val);
            }
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::telemetry::PcbTelemetry;

    #[test]
    fn ring_pushes_and_wraps_lock_free() {
        let ring: TelemetryRing<PcbTelemetry, 8> = TelemetryRing::new(PcbTelemetry::nominal(0, 0, 0));
        assert!(ring.latest().is_none());

        for seq in 1..=25u32 {
            ring.push(PcbTelemetry::nominal(seq, seq as u64 * 1000, seq as u64 * 2000));
        }
        assert_eq!(ring.count(), 25);
        let latest = ring.latest().expect("latest sample");
        assert_eq!(latest.seq, 25);
        assert_eq!(latest.uptime_us, 25_000);
    }
}
