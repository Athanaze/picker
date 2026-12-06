//! Pure-Rust on-demand 90° clockwise JPEG pixel orientation for LLM observations & snapshots.
//!
//! Live `/ws/cam/{name}` streams stay 100% zero-copy raw JPEG (browser `<canvas>` rotates at
//! 0 ms GPU cost), while LLM observations and `/cameras/{name}/snapshot.jpg` call
//! [`rotate_jpeg_cw`] only when `rotation_deg != 0` (and pass through untouched when `0`).
//!
//! Uses pure-Rust `image` (`default-features = false, features = ["jpeg"]`) with zero C deps
//! for effortless `aarch64-unknown-linux-musl` static cross-compilation.

use std::io::Cursor;
use std::sync::Arc;

use bytes::Bytes;
use image::codecs::jpeg::JpegEncoder;
use image::{DynamicImage, GenericImageView, ImageFormat, ImageReader};
use thiserror::Error;

use crate::serial_port::parse_jpeg_dimensions;

/// Baseline JPEG encoding quality used when re-encoding rotated frames (`90 | 180 | 270`).
pub const DEFAULT_ORIENTED_JPEG_QUALITY: u8 = 85;

/// Errors returned while rotating or decoding a JPEG frame.
#[derive(Debug, Error)]
pub enum JpegRotateError {
    #[error("unsupported rotation angle {0} (expected 0, 90, 180, or 270)")]
    InvalidRotation(u16),
    #[error("failed to decode JPEG frame: {0}")]
    Decode(String),
    #[error("failed to encode rotated JPEG frame: {0}")]
    Encode(String),
}

/// Oriented JPEG snapshot ready for HTTP responses or LLM multimodal prompts.
#[derive(Debug, Clone)]
pub struct OrientedFrame {
    pub jpeg: Bytes,
    pub width: u16,
    pub height: u16,
    pub seq: u64,
    pub capture_us: u64,
    pub rotation_deg: u16,
}

/// Zero-copy `Bytes` owner wrapping an existing `Arc<Vec<u8>>` without copying pixels.
struct ArcBytes(Arc<Vec<u8>>);

impl AsRef<[u8]> for ArcBytes {
    #[inline]
    fn as_ref(&self) -> &[u8] {
        self.0.as_slice()
    }
}

/// Wraps an `Arc<Vec<u8>>` in `Bytes` with zero allocation or memcpy.
#[inline]
pub(crate) fn bytes_from_arc_vec(buf: Arc<Vec<u8>>) -> Bytes {
    Bytes::from_owner(ArcBytes(buf))
}

/// Returns `true` when `deg` is a valid canonical 90° clockwise increment (`0`, `90`, `180`, `270`).
#[inline]
pub const fn is_valid_rotation_deg(deg: u16) -> bool {
    matches!(deg, 0 | 90 | 180 | 270)
}

/// Rotates a JPEG image clockwise by `0`, `90`, `180`, or `270` degrees.
///
/// - `deg == 0`: fast pass-through (no full decode/re-encode); extracts `(width, height)` from
///   the JPEG SOF header.
/// - `deg == 90 | 180 | 270`: decodes pixels, applies exact clockwise rotation matching HTML5
///   `<canvas>` `ctx.rotate(+deg * Math.PI / 180)`, and encodes a clean baseline JPEG (Q85) with
///   updated `(width, height)` (swapped for `90°` and `270°`, never relying on EXIF tags).
pub fn rotate_jpeg_cw(jpeg: &[u8], deg: u16) -> Result<(Bytes, u16, u16), JpegRotateError> {
    if !is_valid_rotation_deg(deg) {
        return Err(JpegRotateError::InvalidRotation(deg));
    }

    if deg == 0 {
        let (w, h) = extract_jpeg_dimensions(jpeg)?;
        return Ok((Bytes::copy_from_slice(jpeg), w, h));
    }

    let img = image::load_from_memory_with_format(jpeg, ImageFormat::Jpeg)
        .map_err(|e| JpegRotateError::Decode(e.to_string()))?;

    let rotated = match deg {
        90 => img.rotate90(),
        180 => img.rotate180(),
        270 => img.rotate270(),
        _ => unreachable!(),
    };

    // Baseline JPEG encoder supports Luma8 (grayscale) and Rgb8 directly; normalize any other color type.
    let enc_img = match rotated {
        DynamicImage::ImageLuma8(_) | DynamicImage::ImageRgb8(_) => rotated,
        other => DynamicImage::ImageRgb8(other.to_rgb8()),
    };

    let (w, h) = enc_img.dimensions();
    let mut out = Vec::with_capacity(jpeg.len().max(4096));
    let mut encoder = JpegEncoder::new_with_quality(&mut out, DEFAULT_ORIENTED_JPEG_QUALITY);
    encoder
        .encode_image(&enc_img)
        .map_err(|e| JpegRotateError::Encode(e.to_string()))?;

    Ok((
        Bytes::from(out),
        w.min(u32::from(u16::MAX)) as u16,
        h.min(u32::from(u16::MAX)) as u16,
    ))
}

fn extract_jpeg_dimensions(jpeg: &[u8]) -> Result<(u16, u16), JpegRotateError> {
    if let Some((w, h)) = parse_jpeg_dimensions(jpeg) {
        return Ok((w, h));
    }
    let reader = ImageReader::with_format(Cursor::new(jpeg), ImageFormat::Jpeg);
    let (w, h) = reader
        .into_dimensions()
        .map_err(|e| JpegRotateError::Decode(e.to_string()))?;
    Ok((
        w.min(u32::from(u16::MAX)) as u16,
        h.min(u32::from(u16::MAX)) as u16,
    ))
}

/// Builds a valid asymmetric RGB baseline JPEG (`width x height`) with a bright red marker block
/// in the top-left corner on a dark blue background — useful for deterministic orientation tests.
pub fn build_asymmetric_test_jpeg(width: u32, height: u32) -> Vec<u8> {
    let mut img = image::RgbImage::from_pixel(width, height, image::Rgb([10, 20, 180]));
    let marker_w = (width / 4).max(1).min(width);
    let marker_h = (height / 2).max(1).min(height);
    for y in 0..marker_h {
        for x in 0..marker_w {
            img.put_pixel(x, y, image::Rgb([245, 15, 15]));
        }
    }
    let mut out = Vec::new();
    let mut encoder = JpegEncoder::new_with_quality(&mut out, 95);
    encoder
        .encode_image(&DynamicImage::ImageRgb8(img))
        .expect("encode test JPEG");
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgb;

    fn build_asymmetric_marker_jpeg() -> Vec<u8> {
        build_asymmetric_test_jpeg(64, 32)
    }

    fn is_red(px: Rgb<u8>) -> bool {
        px[0] > 180 && px[1] < 80 && px[2] < 80
    }

    fn is_blue(px: Rgb<u8>) -> bool {
        px[2] > 120 && px[0] < 80
    }

    #[test]
    fn rotate_jpeg_cw_swaps_dimensions_and_maps_marker_corner_exactly() {
        let src = build_asymmetric_marker_jpeg();

        // 0°: pass-through preserves exact bytes, dimensions (64x32), marker at top-left (4, 4).
        let (b0, w0, h0) = rotate_jpeg_cw(&src, 0).expect("0 deg");
        assert_eq!(b0.as_ref(), src.as_slice());
        assert_eq!((w0, h0), (64, 32));
        let d0 = image::load_from_memory_with_format(&b0, ImageFormat::Jpeg)
            .unwrap()
            .to_rgb8();
        assert!(is_red(*d0.get_pixel(4, 4)));
        assert!(is_blue(*d0.get_pixel(59, 4)));
        assert!(is_blue(*d0.get_pixel(4, 27)));
        assert!(is_blue(*d0.get_pixel(59, 27)));

        // 90° CW: dimensions swap to (32x64), top-left marker moves to top-right (27, 4).
        let (b90, w90, h90) = rotate_jpeg_cw(&src, 90).expect("90 deg");
        assert_eq!((w90, h90), (32, 64));
        assert_eq!(parse_jpeg_dimensions(&b90), Some((32, 64)));
        let d90 = image::load_from_memory_with_format(&b90, ImageFormat::Jpeg)
            .unwrap()
            .to_rgb8();
        assert_eq!(d90.dimensions(), (32, 64));
        assert!(is_red(*d90.get_pixel(27, 4)), "90° CW marker expected top-right");
        assert!(is_blue(*d90.get_pixel(4, 4)));
        assert!(is_blue(*d90.get_pixel(4, 59)));
        assert!(is_blue(*d90.get_pixel(27, 59)));

        // 180° CW: dimensions remain (64x32), top-left marker moves to bottom-right (59, 27).
        let (b180, w180, h180) = rotate_jpeg_cw(&src, 180).expect("180 deg");
        assert_eq!((w180, h180), (64, 32));
        assert_eq!(parse_jpeg_dimensions(&b180), Some((64, 32)));
        let d180 = image::load_from_memory_with_format(&b180, ImageFormat::Jpeg)
            .unwrap()
            .to_rgb8();
        assert_eq!(d180.dimensions(), (64, 32));
        assert!(
            is_red(*d180.get_pixel(59, 27)),
            "180° CW marker expected bottom-right"
        );
        assert!(is_blue(*d180.get_pixel(4, 4)));
        assert!(is_blue(*d180.get_pixel(59, 4)));
        assert!(is_blue(*d180.get_pixel(4, 27)));

        // 270° CW: dimensions swap to (32x64), top-left marker moves to bottom-left (4, 59).
        let (b270, w270, h270) = rotate_jpeg_cw(&src, 270).expect("270 deg");
        assert_eq!((w270, h270), (32, 64));
        assert_eq!(parse_jpeg_dimensions(&b270), Some((32, 64)));
        let d270 = image::load_from_memory_with_format(&b270, ImageFormat::Jpeg)
            .unwrap()
            .to_rgb8();
        assert_eq!(d270.dimensions(), (32, 64));
        assert!(
            is_red(*d270.get_pixel(4, 59)),
            "270° CW marker expected bottom-left"
        );
        assert!(is_blue(*d270.get_pixel(4, 4)));
        assert!(is_blue(*d270.get_pixel(27, 4)));
        assert!(is_blue(*d270.get_pixel(27, 59)));

        // Invalid angles rejected cleanly.
        assert!(matches!(
            rotate_jpeg_cw(&src, 45),
            Err(JpegRotateError::InvalidRotation(45))
        ));
        assert!(matches!(
            rotate_jpeg_cw(&src, 360),
            Err(JpegRotateError::InvalidRotation(360))
        ));
    }
}
