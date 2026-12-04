use clap::Parser;
use tokio::net::TcpListener;
use tracing::info;
use tracing_subscriber::EnvFilter;

use agy_openai_proxy::config::ProxyConfig;
use agy_openai_proxy::create_app;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    tracing_subscriber::fmt()
        .with_writer(std::io::stderr)
        .with_env_filter(
            EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| EnvFilter::new("agy_openai_proxy=info,tower_http=warn")),
        )
        .with_target(false)
        .compact()
        .init();

    let config = ProxyConfig::parse();
    let listen_addr = config.listen;

    info!(
        listen = %listen_addr,
        agy_bin = %config.agy_bin,
        default_model = %config.default_model,
        effort = %config.effort.as_str(),
        mode = %config.mode.as_str(),
        sandbox = config.sandbox,
        timeout_secs = config.timeout_secs,
        max_warm_sessions = config.max_warm_sessions,
        max_turns_per_session = config.max_turns_per_session,
        prewarm = config.prewarm,
        "starting agy-openai-proxy"
    );

    let (agy_mgr, router) = create_app(config)?;
    let listener = TcpListener::bind(listen_addr).await?;
    let bound_addr = listener.local_addr()?;
    info!(addr = %bound_addr, "listening for OpenAI-compatible HTTP requests");

    let shutdown_mgr = agy_mgr.clone();
    axum::serve(listener, router)
        .with_graceful_shutdown(async move {
            shutdown_signal().await;
            info!("shutdown signal received; closing warm agy sessions");
            shutdown_mgr.shutdown().await;
        })
        .await?;

    Ok(())
}

async fn shutdown_signal() {
    let ctrl_c = async {
        let _ = tokio::signal::ctrl_c().await;
    };

    #[cfg(unix)]
    let terminate = async {
        if let Ok(mut sig) =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
        {
            sig.recv().await;
        }
    };

    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();

    tokio::select! {
        _ = ctrl_c => {}
        _ = terminate => {}
    }
}
