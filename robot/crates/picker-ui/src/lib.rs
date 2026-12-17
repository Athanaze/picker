//! Embedded, zero-dependency Mission Control UI crate for the Picker robot harness.
//!
//! All HTML, CSS, and modular ES-module JavaScript assets are compiled straight into the
//! static `picker-server` binary via `include_str!` — zero Node/npm build step, zero
//! external CDNs, 100% offline-capable over Tailscale on a Raspberry Pi 3B.
//!
//! Also exports the shared 24-byte binary WebSocket camera frame encoder
//! ([`CAM_FRAME_MAGIC`] + [`encode_ws_cam_frame`]) so `picker-server` and the browser
//! `<canvas>` `createImageBitmap` renderer share a single authoritative framing spec.

use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::Router;
use http::{header, HeaderMap, HeaderValue, StatusCode};

pub mod assembly_assets;

/// 4-byte ASCII magic header (`"PKJF"` = Picker JPEG Frame) at offset `0..4` of every
/// binary `/ws/cam/{name}` WebSocket message.
pub const CAM_FRAME_MAGIC: [u8; 4] = *b"PKJF";

/// Fixed little-endian binary header size in bytes preceding the raw JPEG payload.
pub const CAM_FRAME_HEADER_LEN: usize = 24;

const INDEX_HTML: &str = include_str!("../assets/index.html");
const MISSION_CONTROL_CSS: &str = include_str!("../assets/css/mission_control.css");
const ASSEMBLY_GUIDE_CSS: &str = include_str!("../assets/css/assembly_guide.css");
const PLOTS_CSS: &str = include_str!("../assets/css/plots.css");
const APP_JS: &str = include_str!("../assets/js/app.js");
const ASSEMBLY_GUIDE_JS: &str = include_str!("../assets/js/assembly_guide.js");
const CAM_STREAM_JS: &str = include_str!("../assets/js/cam_stream.js");
const TELEMETRY_WS_JS: &str = include_str!("../assets/js/telemetry_ws.js");
const ARM_PANEL_JS: &str = include_str!("../assets/js/arm_panel.js");
const CAM_ARM_PANEL_JS: &str = include_str!("../assets/js/cam_arm_panel.js");
const SENSORS_PANEL_JS: &str = include_str!("../assets/js/sensors_panel.js");
const LLM_PANEL_JS: &str = include_str!("../assets/js/llm_panel.js");
const SAFETY_BAR_JS: &str = include_str!("../assets/js/safety_bar.js");
const ZURICH_FORMAT_JS: &str = include_str!("../assets/js/zurich_format.js");
const PCB_STREAM_JS: &str = include_str!("../assets/js/pcb_stream.js");
const STRIP_CHART_JS: &str = include_str!("../assets/js/strip_chart.js");
const RECORDINGS_PANEL_JS: &str = include_str!("../assets/js/recordings_panel.js");
const PLOTS_VIEW_JS: &str = include_str!("../assets/js/plots_view.js");

/// Decoded 24-byte header of a `/ws/cam/{name}` binary WebSocket frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CamFrameHeader {
    pub seq: u32,
    pub capture_ts_us: u64,
    pub width: u16,
    pub height: u16,
    pub wire_ms: u16,
    pub fps_x10: u16,
}

/// Encodes a single binary WebSocket camera frame with the exact 24-byte little-endian
/// `PKJF` header followed immediately by the raw JPEG bytes:
///
/// | Offset | Size | Field           | Type      |
/// |--------|------|-----------------|-----------|
/// | `0`    | 4    | `magic`         | `[u8; 4]` (`b"PKJF"`) |
/// | `4`    | 4    | `seq`           | `u32` LE  |
/// | `8`    | 8    | `capture_ts_us` | `u64` LE  |
/// | `16`   | 2    | `width`         | `u16` LE  |
/// | `18`   | 2    | `height`        | `u16` LE  |
/// | `20`   | 2    | `wire_ms`       | `u16` LE  |
/// | `22`   | 2    | `fps_x10`       | `u16` LE  |
/// | `24`   | N    | `jpeg`          | raw JPEG bytes |
pub fn encode_ws_cam_frame(
    seq: u32,
    capture_ts_us: u64,
    width: u16,
    height: u16,
    wire_ms: u16,
    fps_x10: u16,
    jpeg: &[u8],
) -> Vec<u8> {
    let mut buf = Vec::with_capacity(CAM_FRAME_HEADER_LEN + jpeg.len());
    buf.extend_from_slice(&CAM_FRAME_MAGIC);
    buf.extend_from_slice(&seq.to_le_bytes());
    buf.extend_from_slice(&capture_ts_us.to_le_bytes());
    buf.extend_from_slice(&width.to_le_bytes());
    buf.extend_from_slice(&height.to_le_bytes());
    buf.extend_from_slice(&wire_ms.to_le_bytes());
    buf.extend_from_slice(&fps_x10.to_le_bytes());
    buf.extend_from_slice(jpeg);
    buf
}

/// Parses a binary `/ws/cam/{name}` frame encoded by [`encode_ws_cam_frame`].
///
/// Returns `None` if the packet is shorter than 24 bytes or does not start with
/// [`CAM_FRAME_MAGIC`].
pub fn decode_ws_cam_frame(packet: &[u8]) -> Option<(CamFrameHeader, &[u8])> {
    if packet.len() < CAM_FRAME_HEADER_LEN || packet[0..4] != CAM_FRAME_MAGIC {
        return None;
    }
    let header = CamFrameHeader {
        seq: u32::from_le_bytes([packet[4], packet[5], packet[6], packet[7]]),
        capture_ts_us: u64::from_le_bytes([
            packet[8], packet[9], packet[10], packet[11], packet[12], packet[13], packet[14],
            packet[15],
        ]),
        width: u16::from_le_bytes([packet[16], packet[17]]),
        height: u16::from_le_bytes([packet[18], packet[19]]),
        wire_ms: u16::from_le_bytes([packet[20], packet[21]]),
        fps_x10: u16::from_le_bytes([packet[22], packet[23]]),
    };
    Some((header, &packet[CAM_FRAME_HEADER_LEN..]))
}

/// Builds the state-agnostic Axum router serving Mission Control's embedded static assets.
///
/// Mount directly onto `picker-server`'s router via `.merge(picker_ui::router())`.
pub fn router<S: Clone + Send + Sync + 'static>() -> Router<S> {
    Router::new()
        .route("/", get(serve_index))
        .route("/favicon.ico", get(serve_favicon))
        .route("/ui/mission_control.css", get(serve_css))
        .route("/ui/assembly_guide.css", get(serve_assembly_css))
        .route("/ui/plots.css", get(serve_plots_css))
        .route("/ui/app.js", get(serve_app_js))
        .route("/ui/assembly_guide.js", get(serve_assembly_js))
        .route("/ui/assembly/{file}", get(assembly_assets::serve_assembly_image))
        .route("/ui/cam_stream.js", get(serve_cam_stream_js))
        .route("/ui/telemetry_ws.js", get(serve_telemetry_ws_js))
        .route("/ui/arm_panel.js", get(serve_arm_panel_js))
        .route("/ui/cam_arm_panel.js", get(serve_cam_arm_panel_js))
        .route("/ui/sensors_panel.js", get(serve_sensors_panel_js))
        .route("/ui/llm_panel.js", get(serve_llm_panel_js))
        .route("/ui/safety_bar.js", get(serve_safety_bar_js))
        .route("/ui/zurich_format.js", get(serve_zurich_format_js))
        .route("/ui/pcb_stream.js", get(serve_pcb_stream_js))
        .route("/ui/strip_chart.js", get(serve_strip_chart_js))
        .route("/ui/recordings_panel.js", get(serve_recordings_panel_js))
        .route("/ui/plots_view.js", get(serve_plots_view_js))
}

fn static_asset(content_type: &'static str, body: &'static str) -> Response {
    let mut headers = HeaderMap::new();
    headers.insert(header::CONTENT_TYPE, HeaderValue::from_static(content_type));
    headers.insert(header::CACHE_CONTROL, HeaderValue::from_static("no-cache"));
    headers.insert(
        header::X_CONTENT_TYPE_OPTIONS,
        HeaderValue::from_static("nosniff"),
    );
    (StatusCode::OK, headers, body).into_response()
}

async fn serve_index() -> Response {
    static_asset("text/html; charset=utf-8", INDEX_HTML)
}

async fn serve_favicon() -> Response {
    StatusCode::NO_CONTENT.into_response()
}

async fn serve_css() -> Response {
    static_asset("text/css; charset=utf-8", MISSION_CONTROL_CSS)
}

async fn serve_assembly_css() -> Response {
    static_asset("text/css; charset=utf-8", ASSEMBLY_GUIDE_CSS)
}

async fn serve_plots_css() -> Response {
    static_asset("text/css; charset=utf-8", PLOTS_CSS)
}

async fn serve_app_js() -> Response {
    static_asset("application/javascript; charset=utf-8", APP_JS)
}

async fn serve_assembly_js() -> Response {
    static_asset("application/javascript; charset=utf-8", ASSEMBLY_GUIDE_JS)
}

async fn serve_cam_stream_js() -> Response {
    static_asset("application/javascript; charset=utf-8", CAM_STREAM_JS)
}

async fn serve_telemetry_ws_js() -> Response {
    static_asset("application/javascript; charset=utf-8", TELEMETRY_WS_JS)
}

async fn serve_arm_panel_js() -> Response {
    static_asset("application/javascript; charset=utf-8", ARM_PANEL_JS)
}

async fn serve_cam_arm_panel_js() -> Response {
    static_asset("application/javascript; charset=utf-8", CAM_ARM_PANEL_JS)
}

async fn serve_sensors_panel_js() -> Response {
    static_asset("application/javascript; charset=utf-8", SENSORS_PANEL_JS)
}

async fn serve_llm_panel_js() -> Response {
    static_asset("application/javascript; charset=utf-8", LLM_PANEL_JS)
}

async fn serve_safety_bar_js() -> Response {
    static_asset("application/javascript; charset=utf-8", SAFETY_BAR_JS)
}

async fn serve_zurich_format_js() -> Response {
    static_asset("application/javascript; charset=utf-8", ZURICH_FORMAT_JS)
}

async fn serve_pcb_stream_js() -> Response {
    static_asset("application/javascript; charset=utf-8", PCB_STREAM_JS)
}

async fn serve_strip_chart_js() -> Response {
    static_asset("application/javascript; charset=utf-8", STRIP_CHART_JS)
}

async fn serve_recordings_panel_js() -> Response {
    static_asset("application/javascript; charset=utf-8", RECORDINGS_PANEL_JS)
}

async fn serve_plots_view_js() -> Response {
    static_asset("application/javascript; charset=utf-8", PLOTS_VIEW_JS)
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;

    use axum::body::Body;
    use http::Request;
    use http_body_util::BodyExt;
    use tower::ServiceExt;

    use super::*;

    const ALL_ROUTES: &[(&str, &str)] = &[
        ("/", "text/html; charset=utf-8"),
        ("/ui/mission_control.css", "text/css; charset=utf-8"),
        ("/ui/assembly_guide.css", "text/css; charset=utf-8"),
        ("/ui/plots.css", "text/css; charset=utf-8"),
        ("/ui/app.js", "application/javascript; charset=utf-8"),
        ("/ui/assembly_guide.js", "application/javascript; charset=utf-8"),
        ("/ui/cam_stream.js", "application/javascript; charset=utf-8"),
        ("/ui/telemetry_ws.js", "application/javascript; charset=utf-8"),
        ("/ui/arm_panel.js", "application/javascript; charset=utf-8"),
        ("/ui/cam_arm_panel.js", "application/javascript; charset=utf-8"),
        ("/ui/sensors_panel.js", "application/javascript; charset=utf-8"),
        ("/ui/llm_panel.js", "application/javascript; charset=utf-8"),
        ("/ui/safety_bar.js", "application/javascript; charset=utf-8"),
        ("/ui/zurich_format.js", "application/javascript; charset=utf-8"),
        ("/ui/pcb_stream.js", "application/javascript; charset=utf-8"),
        ("/ui/strip_chart.js", "application/javascript; charset=utf-8"),
        ("/ui/recordings_panel.js", "application/javascript; charset=utf-8"),
        ("/ui/plots_view.js", "application/javascript; charset=utf-8"),
    ];

    /// Every embedded ES module, for the offline / import-resolution checks below.
    const ALL_JS: &[(&str, &str)] = &[
        ("app.js", APP_JS),
        ("assembly_guide.js", ASSEMBLY_GUIDE_JS),
        ("cam_stream.js", CAM_STREAM_JS),
        ("telemetry_ws.js", TELEMETRY_WS_JS),
        ("arm_panel.js", ARM_PANEL_JS),
        ("cam_arm_panel.js", CAM_ARM_PANEL_JS),
        ("sensors_panel.js", SENSORS_PANEL_JS),
        ("llm_panel.js", LLM_PANEL_JS),
        ("safety_bar.js", SAFETY_BAR_JS),
        ("zurich_format.js", ZURICH_FORMAT_JS),
        ("pcb_stream.js", PCB_STREAM_JS),
        ("strip_chart.js", STRIP_CHART_JS),
        ("recordings_panel.js", RECORDINGS_PANEL_JS),
        ("plots_view.js", PLOTS_VIEW_JS),
    ];

    #[tokio::test]
    async fn all_ui_routes_return_200_with_exact_content_type_and_cache_control() {
        let app: Router = router::<()>();
        for &(path, expected_ct) in ALL_ROUTES {
            let req = Request::builder()
                .uri(path)
                .body(Body::empty())
                .expect("build request");
            let resp = app.clone().oneshot(req).await.expect("route response");
            assert_eq!(
                resp.status(),
                StatusCode::OK,
                "route {path} must return 200 OK"
            );
            assert_eq!(
                resp.headers()
                    .get(header::CONTENT_TYPE)
                    .and_then(|v| v.to_str().ok()),
                Some(expected_ct),
                "route {path} Content-Type mismatch"
            );
            assert_eq!(
                resp.headers()
                    .get(header::CACHE_CONTROL)
                    .and_then(|v| v.to_str().ok()),
                Some("no-cache"),
                "route {path} Cache-Control mismatch"
            );
            let bytes = resp
                .into_body()
                .collect()
                .await
                .expect("read body")
                .to_bytes();
            assert!(!bytes.is_empty(), "route {path} body must not be empty");
        }
    }

    #[tokio::test]
    async fn router_is_state_generic_and_merges_with_arc_state() {
        let app = Router::new()
            .merge(router::<Arc<String>>())
            .with_state(Arc::new("mock".to_string()));
        let resp = app
            .oneshot(Request::builder().uri("/").body(Body::empty()).unwrap())
            .await
            .unwrap();
        assert_eq!(resp.status(), StatusCode::OK);
    }

    #[test]
    fn zero_external_cdn_or_remote_urls_in_html_and_css() {
        let html_lower = INDEX_HTML.to_ascii_lowercase();
        let css_lower = MISSION_CONTROL_CSS.to_ascii_lowercase();
        let ag_css_lower = ASSEMBLY_GUIDE_CSS.to_ascii_lowercase();
        let plots_css_lower = PLOTS_CSS.to_ascii_lowercase();

        for forbidden in ["http://", "https://", "//cdn.", "fonts.googleapis", "unpkg.com", "jsdelivr"] {
            assert!(
                !html_lower.contains(forbidden),
                "index.html must be 100% offline (found forbidden reference '{forbidden}')"
            );
            assert!(
                !css_lower.contains(forbidden),
                "mission_control.css must be 100% offline (found forbidden reference '{forbidden}')"
            );
            assert!(
                !ag_css_lower.contains(forbidden),
                "assembly_guide.css must be 100% offline (found forbidden reference '{forbidden}')"
            );
            assert!(
                !plots_css_lower.contains(forbidden),
                "plots.css must be 100% offline (found forbidden reference '{forbidden}')"
            );
        }

        // Verify index.html references our embedded CSS and main ES module entrypoint.
        assert!(INDEX_HTML.contains(r#"href="/ui/mission_control.css""#));
        assert!(INDEX_HTML.contains(r#"href="/ui/assembly_guide.css""#));
        assert!(INDEX_HTML.contains(r#"href="/ui/plots.css""#));
        assert!(INDEX_HTML.contains(r#"src="/ui/app.js""#));
    }

    #[test]
    fn js_assets_contain_no_external_script_imports() {
        for &(name, src) in ALL_JS {
            assert!(
                !src.contains("https://cdn") && !src.contains("unpkg.com") && !src.contains("esm.sh"),
                "{name} must not reference external CDN scripts"
            );
        }
    }

    #[test]
    fn encode_and_decode_ws_cam_frame_exact_24_byte_le_roundtrip() {
        let fake_jpeg = [0xFF, 0xD8, 0xFF, 0xE0, 0x11, 0x22, 0x33, 0xFF, 0xD9];
        let seq = 0x1234_5678u32;
        let capture_ts_us = 0x0001_2345_6789_ABCDu64;
        let width = 640u16;
        let height = 480u16;
        let wire_ms = 49u16;
        let fps_x10 = 188u16;

        let packet = encode_ws_cam_frame(
            seq,
            capture_ts_us,
            width,
            height,
            wire_ms,
            fps_x10,
            &fake_jpeg,
        );

        assert_eq!(packet.len(), CAM_FRAME_HEADER_LEN + fake_jpeg.len());
        assert_eq!(&packet[0..4], b"PKJF");
        assert_eq!(&packet[4..8], &seq.to_le_bytes());
        assert_eq!(&packet[8..16], &capture_ts_us.to_le_bytes());
        assert_eq!(&packet[16..18], &width.to_le_bytes());
        assert_eq!(&packet[18..20], &height.to_le_bytes());
        assert_eq!(&packet[20..22], &wire_ms.to_le_bytes());
        assert_eq!(&packet[22..24], &fps_x10.to_le_bytes());
        assert_eq!(&packet[24..], &fake_jpeg);

        let (hdr, payload) = decode_ws_cam_frame(&packet).expect("valid frame");
        assert_eq!(
            hdr,
            CamFrameHeader {
                seq,
                capture_ts_us,
                width,
                height,
                wire_ms,
                fps_x10,
            }
        );
        assert_eq!(payload, &fake_jpeg);
    }

    #[test]
    fn decode_ws_cam_frame_rejects_short_or_bad_magic() {
        assert!(decode_ws_cam_frame(&[0u8; 23]).is_none());
        let mut bad = encode_ws_cam_frame(1, 2, 320, 240, 10, 100, &[0xFF, 0xD8, 0xFF, 0xD9]);
        bad[0] = b'X';
        assert!(decode_ws_cam_frame(&bad).is_none());
    }

    #[test]
    fn encode_ws_cam_frame_handles_boundary_values_and_empty_payload() {
        let packet = encode_ws_cam_frame(u32::MAX, u64::MAX, u16::MAX, 0, u16::MAX, 600, &[]);
        assert_eq!(packet.len(), CAM_FRAME_HEADER_LEN);
        let (hdr, payload) = decode_ws_cam_frame(&packet).expect("valid empty-payload frame");
        assert_eq!(hdr.seq, u32::MAX);
        assert_eq!(hdr.capture_ts_us, u64::MAX);
        assert_eq!(hdr.width, u16::MAX);
        assert_eq!(hdr.height, 0);
        assert_eq!(hdr.wire_ms, u16::MAX);
        assert_eq!(hdr.fps_x10, 600);
        assert!(payload.is_empty());
    }

    #[test]
    fn all_es_module_imports_resolve_to_registered_ui_routes() {
        let registered: Vec<&str> = ALL_ROUTES.iter().map(|(p, _)| *p).collect();
        for &(name, src) in ALL_JS {
            for line in src.lines() {
                if let Some(idx) = line.find("\"/ui/") {
                    let rest = &line[idx + 1..];
                    if let Some(end) = rest.find('"') {
                        let target = &rest[..end];
                        assert!(
                            registered.contains(&target),
                            "{name} imports unregistered route '{target}'"
                        );
                    }
                }
            }
        }
    }

    #[tokio::test]
    async fn all_embedded_assembly_images_return_200_webp_with_cache_control() {
        let app: Router = router::<()>();
        assert_eq!(
            assembly_assets::ASSEMBLY_IMAGES.len(),
            23,
            "expected all 23 compressed CAD renders embedded"
        );

        let mut total_bytes: usize = 0;
        for &(file, expected_ct, embedded_bytes) in assembly_assets::ASSEMBLY_IMAGES {
            let path = format!("/ui/assembly/{file}");
            let req = Request::builder()
                .uri(&path)
                .body(Body::empty())
                .expect("build image request");
            let resp = app.clone().oneshot(req).await.expect("image response");
            assert_eq!(
                resp.status(),
                StatusCode::OK,
                "assembly image {path} must return 200 OK"
            );
            assert_eq!(
                resp.headers()
                    .get(header::CONTENT_TYPE)
                    .and_then(|v| v.to_str().ok()),
                Some(expected_ct),
                "assembly image {path} Content-Type mismatch"
            );
            assert_eq!(
                resp.headers()
                    .get(header::CACHE_CONTROL)
                    .and_then(|v| v.to_str().ok()),
                Some(assembly_assets::ASSEMBLY_IMAGE_CACHE_CONTROL),
                "assembly image {path} Cache-Control mismatch"
            );
            assert_eq!(
                resp.headers()
                    .get(header::X_CONTENT_TYPE_OPTIONS)
                    .and_then(|v| v.to_str().ok()),
                Some("nosniff"),
                "assembly image {path} X-Content-Type-Options mismatch"
            );

            let body = resp
                .into_body()
                .collect()
                .await
                .expect("read image body")
                .to_bytes();
            assert!(!body.is_empty(), "assembly image {path} must not be empty");
            assert_eq!(body.len(), embedded_bytes.len());
            // Verify RIFF....WEBP magic bytes for WebP assets.
            assert!(
                body.len() >= 12 && &body[0..4] == b"RIFF" && &body[8..12] == b"WEBP",
                "assembly image {path} must have valid WebP header"
            );
            total_bytes += body.len();
        }

        assert!(
            total_bytes <= 1_600_000,
            "total embedded assembly images ({total_bytes} B) exceeded 1.6 MB budget"
        );
    }

    #[tokio::test]
    async fn unknown_assembly_image_returns_404() {
        let app: Router = router::<()>();
        for bad in ["/ui/assembly/nonexistent.webp", "/ui/assembly/.."] {
            let req = Request::builder()
                .uri(bad)
                .body(Body::empty())
                .expect("build request");
            let resp = app.clone().oneshot(req).await.expect("response");
            assert_eq!(resp.status(), StatusCode::NOT_FOUND, "{bad} must 404");
        }
    }

    #[test]
    fn every_webp_referenced_in_assembly_guide_js_is_embedded() {
        let mut checked = 0usize;
        for token in ASSEMBLY_GUIDE_JS.split('"') {
            if token.ends_with(".webp") {
                assert!(
                    assembly_assets::lookup(token).is_some(),
                    "assembly_guide.js references missing embedded asset '{token}'"
                );
                checked += 1;
            }
        }
        assert!(
            checked >= 23,
            "expected at least 23 .webp references in assembly_guide.js"
        );
        for &(file, _, _) in assembly_assets::ASSEMBLY_IMAGES {
            assert!(
                ASSEMBLY_GUIDE_JS.contains(file),
                "embedded assembly image '{file}' is not referenced in assembly_guide.js"
            );
        }
    }
}
