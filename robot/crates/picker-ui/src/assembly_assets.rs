//! Embedded compressed CAD renders for the offline Mission Control Assembly Guide.
//!
//! All 23 WebP renders are compiled directly into `picker-server` via `include_bytes!`
//! (total ~746 KB across all 5 mechanical kits and the K2 Plus print sheets)
//! and served at `/ui/assembly/{file}` with long-lived `Cache-Control` headers.

use axum::extract::Path;
use axum::response::{IntoResponse, Response};
use http::{header, HeaderMap, HeaderValue, StatusCode};

/// Cache-Control header applied to immutable embedded assembly renders (24 hours).
pub const ASSEMBLY_IMAGE_CACHE_CONTROL: &str = "public, max-age=86400";

/// All embedded assembly guide images as `(filename, content_type, bytes)`.
pub const ASSEMBLY_IMAGES: &[(&str, &str, &[u8])] = &[
    // 1. Buggy / Rover Cage (4 renders)
    (
        "cage_assembly_hero.webp",
        "image/webp",
        include_bytes!("../assets/assembly/cage_assembly_hero.webp"),
    ),
    (
        "cage_exploded_detail.webp",
        "image/webp",
        include_bytes!("../assets/assembly/cage_exploded_detail.webp"),
    ),
    (
        "cage_detail_closeup.webp",
        "image/webp",
        include_bytes!("../assets/assembly/cage_detail_closeup.webp"),
    ),
    (
        "cage_print_layout.webp",
        "image/webp",
        include_bytes!("../assets/assembly/cage_print_layout.webp"),
    ),
    // 2. Camera Mast (5 renders)
    (
        "mast_assembly_hero.webp",
        "image/webp",
        include_bytes!("../assets/assembly/mast_assembly_hero.webp"),
    ),
    (
        "mast_exploded_coupler.webp",
        "image/webp",
        include_bytes!("../assets/assembly/mast_exploded_coupler.webp"),
    ),
    (
        "mast_camera_heads.webp",
        "image/webp",
        include_bytes!("../assets/assembly/mast_camera_heads.webp"),
    ),
    (
        "mast_parts_closeup.webp",
        "image/webp",
        include_bytes!("../assets/assembly/mast_parts_closeup.webp"),
    ),
    (
        "mast_print_layout.webp",
        "image/webp",
        include_bytes!("../assets/assembly/mast_print_layout.webp"),
    ),
    // 3. Hand Saddle & Wrist Cam (5 renders)
    (
        "saddle_hero.webp",
        "image/webp",
        include_bytes!("../assets/assembly/saddle_hero.webp"),
    ),
    (
        "saddle_exploded.webp",
        "image/webp",
        include_bytes!("../assets/assembly/saddle_exploded.webp"),
    ),
    (
        "saddle_closeup.webp",
        "image/webp",
        include_bytes!("../assets/assembly/saddle_closeup.webp"),
    ),
    (
        "saddle_underside_cutaway.webp",
        "image/webp",
        include_bytes!("../assets/assembly/saddle_underside_cutaway.webp"),
    ),
    (
        "saddle_print_layout.webp",
        "image/webp",
        include_bytes!("../assets/assembly/saddle_print_layout.webp"),
    ),
    // 4. FSR Fingertip Pucks (2 renders)
    (
        "puck_assembly_hero.webp",
        "image/webp",
        include_bytes!("../assets/assembly/puck_assembly_hero.webp"),
    ),
    (
        "puck_cross_section_and_print.webp",
        "image/webp",
        include_bytes!("../assets/assembly/puck_cross_section_and_print.webp"),
    ),
    // 5. Hyperboloid Cam Arm (5 renders)
    (
        "hyper_arm_assembly_order.webp",
        "image/webp",
        include_bytes!("../assets/assembly/hyper_arm_assembly_order.webp"),
    ),
    (
        "hyper_arm_hero.webp",
        "image/webp",
        include_bytes!("../assets/assembly/hyper_arm_hero.webp"),
    ),
    (
        "hyper_arm_exploded_base.webp",
        "image/webp",
        include_bytes!("../assets/assembly/hyper_arm_exploded_base.webp"),
    ),
    (
        "hyper_arm_lattice_closeup.webp",
        "image/webp",
        include_bytes!("../assets/assembly/hyper_arm_lattice_closeup.webp"),
    ),
    (
        "hyper_arm_print_layout.webp",
        "image/webp",
        include_bytes!("../assets/assembly/hyper_arm_print_layout.webp"),
    ),
    // 6. K2 Plus 7-Plate Reference Sheets (2 renders)
    (
        "k2plus_7plates_contact_sheet.webp",
        "image/webp",
        include_bytes!("../assets/assembly/k2plus_7plates_contact_sheet.webp"),
    ),
    (
        "k2plus_7plates_bed_toolpaths.webp",
        "image/webp",
        include_bytes!("../assets/assembly/k2plus_7plates_bed_toolpaths.webp"),
    ),
];

/// Looks up an embedded assembly image by exact basename (never touches the filesystem).
pub fn lookup(file: &str) -> Option<(&'static str, &'static [u8])> {
    ASSEMBLY_IMAGES
        .iter()
        .find(|&&(name, _, _)| name == file)
        .map(|&(_, content_type, bytes)| (content_type, bytes))
}

/// Axum handler for `GET /ui/assembly/{file}`.
pub async fn serve_assembly_image(Path(file): Path<String>) -> Response {
    match lookup(&file) {
        Some((content_type, bytes)) => {
            let mut headers = HeaderMap::new();
            headers.insert(header::CONTENT_TYPE, HeaderValue::from_static(content_type));
            headers.insert(
                header::CACHE_CONTROL,
                HeaderValue::from_static(ASSEMBLY_IMAGE_CACHE_CONTROL),
            );
            headers.insert(
                header::X_CONTENT_TYPE_OPTIONS,
                HeaderValue::from_static("nosniff"),
            );
            (StatusCode::OK, headers, bytes).into_response()
        }
        None => StatusCode::NOT_FOUND.into_response(),
    }
}
