//! Europe/Zurich civil time (CET/CEST) without a timezone database dependency.
//!
//! Switzerland follows the EU daylight-saving rule: CEST (UTC+2) from the last Sunday of
//! March 01:00 UTC until the last Sunday of October 01:00 UTC, otherwise CET (UTC+1).
//! Used to name recordings and timestamp logs so they are easy to find by local date/time.

use std::time::{SystemTime, UNIX_EPOCH};

/// IANA name of the timezone every recording/log timestamp is expressed in.
pub const ZURICH_TZ: &str = "Europe/Zurich";

/// Broken-down Europe/Zurich local time.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ZurichDateTime {
    pub year: i32,
    pub month: u8,
    pub day: u8,
    pub hour: u8,
    pub minute: u8,
    pub second: u8,
    pub millis: u16,
    /// Offset from UTC in minutes (`60` for CET, `120` for CEST).
    pub utc_offset_min: i16,
}

/// Current wall-clock time as Unix milliseconds.
pub fn unix_ms_now() -> i64 {
    match SystemTime::now().duration_since(UNIX_EPOCH) {
        Ok(d) => d.as_millis() as i64,
        Err(e) => -(e.duration().as_millis() as i64),
    }
}

/// Days since 1970-01-01 for a proleptic Gregorian date (H. Hinnant's algorithm).
fn days_from_civil(y: i32, m: u8, d: u8) -> i64 {
    let y = i64::from(y) - i64::from(m <= 2);
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let m = i64::from(m);
    let doy = (153 * (m + if m > 2 { -3 } else { 9 }) + 2) / 5 + i64::from(d) - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

/// Inverse of [`days_from_civil`].
fn civil_from_days(z: i64) -> (i32, u8, u8) {
    let z = z + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u8;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u8;
    let y = (yoe + era * 400 + i64::from(m <= 2)) as i32;
    (y, m, d)
}

/// Unix ms of 01:00 UTC on the last Sunday of `month` in `year` (EU DST switch instant).
fn last_sunday_0100_utc_ms(year: i32, month: u8) -> i64 {
    // Last day of March and October is always the 31st.
    let last = days_from_civil(year, month, 31);
    let weekday = (last + 4).rem_euclid(7); // 1970-01-01 was a Thursday; 0 = Sunday
    (last - weekday) * 86_400_000 + 3_600_000
}

/// UTC offset (minutes) in force in Zurich at the given instant.
pub fn zurich_utc_offset_min(unix_ms: i64) -> i16 {
    let (year, _, _) = civil_from_days(unix_ms.div_euclid(86_400_000));
    let dst_start = last_sunday_0100_utc_ms(year, 3);
    let dst_end = last_sunday_0100_utc_ms(year, 10);
    if (dst_start..dst_end).contains(&unix_ms) {
        120
    } else {
        60
    }
}

impl ZurichDateTime {
    /// Converts a Unix millisecond timestamp into Zurich local time.
    pub fn from_unix_ms(unix_ms: i64) -> Self {
        let offset = zurich_utc_offset_min(unix_ms);
        let local_ms = unix_ms + i64::from(offset) * 60_000;
        let days = local_ms.div_euclid(86_400_000);
        let ms_of_day = local_ms.rem_euclid(86_400_000);
        let (year, month, day) = civil_from_days(days);
        Self {
            year,
            month,
            day,
            hour: (ms_of_day / 3_600_000) as u8,
            minute: (ms_of_day / 60_000 % 60) as u8,
            second: (ms_of_day / 1000 % 60) as u8,
            millis: (ms_of_day % 1000) as u16,
            utc_offset_min: offset,
        }
    }

    pub fn now() -> Self {
        Self::from_unix_ms(unix_ms_now())
    }

    /// `CET` or `CEST`.
    pub fn tz_abbrev(&self) -> &'static str {
        if self.utc_offset_min == 120 {
            "CEST"
        } else {
            "CET"
        }
    }

    /// `2026-12-17`
    pub fn date_string(&self) -> String {
        format!("{:04}-{:02}-{:02}", self.year, self.month, self.day)
    }

    /// `2026-12-17_20-37-10` (sortable and safe in file names).
    pub fn file_stem(&self) -> String {
        format!(
            "{:04}-{:02}-{:02}_{:02}-{:02}-{:02}",
            self.year, self.month, self.day, self.hour, self.minute, self.second
        )
    }

    /// `2026-12-17 20:37:10.123` (local, for CSV rows).
    pub fn local_ms_string(&self) -> String {
        format!(
            "{:04}-{:02}-{:02} {:02}:{:02}:{:02}.{:03}",
            self.year, self.month, self.day, self.hour, self.minute, self.second, self.millis
        )
    }

    /// RFC 3339 with offset, e.g. `2026-12-17T20:37:10.123+01:00`.
    pub fn rfc3339(&self) -> String {
        format!(
            "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}.{:03}+{:02}:{:02}",
            self.year,
            self.month,
            self.day,
            self.hour,
            self.minute,
            self.second,
            self.millis,
            self.utc_offset_min / 60,
            self.utc_offset_min % 60
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn utc_ms(y: i32, mo: u8, d: u8, h: i64, mi: i64) -> i64 {
        days_from_civil(y, mo, d) * 86_400_000 + h * 3_600_000 + mi * 60_000
    }

    #[test]
    fn civil_roundtrip_and_epoch() {
        assert_eq!(days_from_civil(1970, 1, 1), 0);
        assert_eq!(civil_from_days(0), (1970, 1, 1));
        for z in [-800_000_i64, -1, 0, 59, 11_016, 20_439, 2_932_896] {
            let (y, m, d) = civil_from_days(z);
            assert_eq!(days_from_civil(y, m, d), z);
        }
        assert_eq!(civil_from_days(days_from_civil(2024, 2, 29)), (2024, 2, 29));
    }

    #[test]
    fn winter_is_cet() {
        // 2026-12-17 19:37:10.123 UTC -> 20:37:10.123 CET
        let ms = utc_ms(2026, 12, 17, 19, 37) + 10_123;
        let z = ZurichDateTime::from_unix_ms(ms);
        assert_eq!(z.rfc3339(), "2026-12-17T20:37:10.123+01:00");
        assert_eq!(z.file_stem(), "2026-12-17_20-37-10");
        assert_eq!(z.date_string(), "2026-12-17");
        assert_eq!(z.local_ms_string(), "2026-12-17 20:37:10.123");
        assert_eq!(z.tz_abbrev(), "CET");
    }

    #[test]
    fn summer_is_cest_and_midnight_rolls_date() {
        // 2026-07-01 22:30 UTC -> 2026-07-02 00:30 CEST
        let z = ZurichDateTime::from_unix_ms(utc_ms(2026, 7, 1, 22, 30));
        assert_eq!(z.rfc3339(), "2026-07-02T00:30:00.000+02:00");
        assert_eq!(z.tz_abbrev(), "CEST");
    }

    #[test]
    fn dst_transitions_match_eu_rule() {
        // 2026: DST starts Sun 29 March 01:00 UTC, ends Sun 25 October 01:00 UTC.
        let start = utc_ms(2026, 3, 29, 1, 0);
        assert_eq!(zurich_utc_offset_min(start - 1), 60);
        assert_eq!(zurich_utc_offset_min(start), 120);
        assert_eq!(ZurichDateTime::from_unix_ms(start).hour, 3); // 02:00 CET jumps to 03:00 CEST
        let end = utc_ms(2026, 10, 25, 1, 0);
        assert_eq!(zurich_utc_offset_min(end - 1), 120);
        assert_eq!(zurich_utc_offset_min(end), 60);
        assert_eq!(ZurichDateTime::from_unix_ms(end).hour, 2); // 03:00 CEST falls back to 02:00 CET
                                                               // 2025: 30 March / 26 October.
        assert_eq!(zurich_utc_offset_min(utc_ms(2025, 3, 30, 1, 0)), 120);
        assert_eq!(zurich_utc_offset_min(utc_ms(2025, 3, 30, 0, 59)), 60);
        assert_eq!(zurich_utc_offset_min(utc_ms(2025, 10, 26, 0, 59)), 120);
        assert_eq!(zurich_utc_offset_min(utc_ms(2025, 10, 26, 1, 0)), 60);
    }
}
