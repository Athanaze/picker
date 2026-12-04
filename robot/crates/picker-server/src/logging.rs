//! Minimal zero-dependency stderr `tracing::Subscriber` (keeps ARM Pi binaries lean).

use std::fmt;
use std::sync::atomic::{AtomicU64, Ordering};

use picker_core::monotonic_us;
use tracing::field::{Field, Visit};
use tracing::span::{Attributes, Id, Record};
use tracing::{Event, Level, Metadata, Subscriber};

pub struct CompactStderrSubscriber {
    max_level: Level,
    next_id: AtomicU64,
}

impl CompactStderrSubscriber {
    pub fn init(max_level: Level) {
        let sub = Self {
            max_level,
            next_id: AtomicU64::new(1),
        };
        let _ = tracing::subscriber::set_global_default(sub);
    }
}

struct FieldFmt(String);

impl Visit for FieldFmt {
    fn record_debug(&mut self, field: &Field, value: &dyn fmt::Debug) {
        if !self.0.is_empty() {
            self.0.push(' ');
        }
        if field.name() == "message" {
            let _ = fmt::write(&mut self.0, format_args!("{value:?}"));
        } else {
            let _ = fmt::write(&mut self.0, format_args!("{}={:?}", field.name(), value));
        }
    }
}

impl Subscriber for CompactStderrSubscriber {
    fn enabled(&self, metadata: &Metadata<'_>) -> bool {
        *metadata.level() <= self.max_level
    }

    fn new_span(&self, _span: &Attributes<'_>) -> Id {
        Id::from_u64(self.next_id.fetch_add(1, Ordering::Relaxed))
    }

    fn record(&self, _span: &Id, _values: &Record<'_>) {}

    fn record_follows_from(&self, _span: &Id, _follows: &Id) {}

    fn event(&self, event: &Event<'_>) {
        if !self.enabled(event.metadata()) {
            return;
        }
        let mut fields = FieldFmt(String::new());
        event.record(&mut fields);
        eprintln!(
            "[{}us] {:5} {} {}",
            monotonic_us(),
            event.metadata().level(),
            event.metadata().target(),
            fields.0
        );
    }

    fn enter(&self, _span: &Id) {}
    fn exit(&self, _span: &Id) {}
}
