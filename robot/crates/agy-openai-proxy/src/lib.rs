pub mod agy;
pub mod config;
pub mod images;
pub mod openai;
pub mod prompt;
pub mod server;

use std::sync::Arc;

use agy::{AgyManager, WorkerKey};
use config::{ProxyConfig, ProxyMode};
use server::{build_router, AppState};

/// Construct the initialized `AppState` and Axum `Router` from `ProxyConfig`.
pub fn create_app(config: ProxyConfig) -> std::io::Result<(Arc<AgyManager>, axum::Router)> {
    let image_root = config.resolve_image_root()?;
    let agy = AgyManager::new(config.clone(), image_root);

    if config.mode == ProxyMode::Persistent && config.prewarm && config.max_warm_sessions > 0 {
        agy.spawn_prewarm(WorkerKey {
            model: config.default_model.clone(),
            effort: config.effort,
            json_schema: None,
            sandbox: config.sandbox,
        });
    }

    let router = build_router(AppState {
        agy: Arc::clone(&agy),
    });
    Ok((agy, router))
}
