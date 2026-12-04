use std::path::{Path, PathBuf};
use std::time::Instant;

use base64::engine::general_purpose::{STANDARD, STANDARD_NO_PAD};
use base64::Engine;
use thiserror::Error;
use tracing::warn;

/// Metadata for a single decoded image written to RAM tmpfs for the current request.
#[derive(Debug, Clone)]
pub struct DecodedImage {
    pub index: usize,
    pub path: PathBuf,
    pub mime: String,
    pub bytes: usize,
    pub detail: Option<String>,
}

/// RAII guard owning a per-request directory under the RAM-backed image root
/// (e.g. `/dev/shm/agy-openai-proxy/<req_id>`). Automatically deletes the entire
/// request directory and all decoded frame files when dropped.
#[derive(Debug)]
pub struct TempImageDir {
    dir: PathBuf,
    created: bool,
}

impl TempImageDir {
    pub fn new(root: &Path, request_id: &str) -> Self {
        Self {
            dir: root.join(request_id),
            created: false,
        }
    }

    pub fn dir(&self) -> &Path {
        &self.dir
    }

    pub fn has_files(&self) -> bool {
        self.created
    }

    /// Decode a `data:image/<fmt>;base64,<payload>` URI and write it straight to
    /// `<dir>/frame_<index>.<ext>`.
    pub fn write_data_uri(
        &mut self,
        index: usize,
        uri: &str,
        detail: Option<String>,
        max_bytes: usize,
    ) -> Result<DecodedImage, ImageDecodeError> {
        let (mime, ext, b64_payload) = parse_image_data_uri(uri)?;

        // Fast upper-bound rejection before allocating decoded buffer.
        let cleaned_len = b64_payload.len();
        let estimated_bytes = (cleaned_len / 4).saturating_mul(3) + 3;
        if estimated_bytes > max_bytes.saturating_add(4096) {
            return Err(ImageDecodeError::TooLarge {
                limit_bytes: max_bytes,
            });
        }

        let bytes = decode_base64_flexible(b64_payload)?;
        if bytes.is_empty() {
            return Err(ImageDecodeError::EmptyPayload);
        }
        if bytes.len() > max_bytes {
            return Err(ImageDecodeError::TooLarge {
                limit_bytes: max_bytes,
            });
        }

        if !self.created {
            std::fs::create_dir_all(&self.dir).map_err(ImageDecodeError::Io)?;
            self.created = true;
        }

        let filename = format!("frame_{index}.{ext}");
        let path = self.dir.join(filename);
        std::fs::write(&path, &bytes).map_err(ImageDecodeError::Io)?;

        Ok(DecodedImage {
            index,
            path,
            mime: mime.to_string(),
            bytes: bytes.len(),
            detail,
        })
    }
}

impl Drop for TempImageDir {
    fn drop(&mut self) {
        if self.created || self.dir.exists() {
            if let Err(err) = std::fs::remove_dir_all(&self.dir) {
                warn!(
                    dir = %self.dir.display(),
                    error = %err,
                    "failed to remove per-request image directory on drop"
                );
            }
        }
    }
}

/// Output of extracting all image URLs from an incoming OpenAI request.
#[derive(Debug)]
pub struct ExtractedImages {
    pub guard: TempImageDir,
    pub images: Vec<DecodedImage>,
    pub decode_us: u64,
}

impl ExtractedImages {
    pub fn start(root: &Path, request_id: &str) -> ImageExtractor {
        ImageExtractor {
            guard: TempImageDir::new(root, request_id),
            images: Vec::new(),
            decode_us: 0,
        }
    }
}

pub struct ImageExtractor {
    guard: TempImageDir,
    images: Vec<DecodedImage>,
    decode_us: u64,
}

impl ImageExtractor {
    pub fn add_url(
        &mut self,
        url: &str,
        detail: Option<String>,
        max_bytes: usize,
    ) -> Result<DecodedImage, ImageDecodeError> {
        let t0 = Instant::now();
        let idx = self.images.len();
        let decoded = self.guard.write_data_uri(idx, url, detail, max_bytes)?;
        self.decode_us = self
            .decode_us
            .saturating_add(t0.elapsed().as_micros() as u64);
        self.images.push(decoded.clone());
        Ok(decoded)
    }

    pub fn finish(self) -> ExtractedImages {
        ExtractedImages {
            guard: self.guard,
            images: self.images,
            decode_us: self.decode_us,
        }
    }
}

#[derive(Debug, Error)]
pub enum ImageDecodeError {
    #[error("unsupported image_url format: only base64 data URIs (data:image/...;base64,...) are supported")]
    UnsupportedUrlFormat,
    #[error("unsupported image MIME type: {0}")]
    UnsupportedMime(String),
    #[error("invalid base64 image payload: {0}")]
    InvalidBase64(String),
    #[error("image payload is empty")]
    EmptyPayload,
    #[error("decoded image exceeds maximum allowed size ({limit_bytes} bytes)")]
    TooLarge { limit_bytes: usize },
    #[error("failed writing decoded image to RAM directory: {0}")]
    Io(#[from] std::io::Error),
}

fn parse_image_data_uri(uri: &str) -> Result<(&str, &'static str, &str), ImageDecodeError> {
    let rest = uri
        .strip_prefix("data:")
        .ok_or(ImageDecodeError::UnsupportedUrlFormat)?;
    let (meta, payload) = rest
        .split_once(',')
        .ok_or(ImageDecodeError::UnsupportedUrlFormat)?;

    let mut parts = meta.split(';');
    let mime = parts.next().unwrap_or("").trim();
    let is_base64 = parts.any(|p| p.trim().eq_ignore_ascii_case("base64"));
    if !is_base64 {
        return Err(ImageDecodeError::UnsupportedUrlFormat);
    }

    let ext = match mime.to_ascii_lowercase().as_str() {
        "image/jpeg" | "image/jpg" => "jpg",
        "image/png" => "png",
        "image/webp" => "webp",
        "image/gif" => "gif",
        "image/bmp" => "bmp",
        other => return Err(ImageDecodeError::UnsupportedMime(other.to_string())),
    };

    Ok((mime, ext, payload.trim()))
}

fn decode_base64_flexible(input: &str) -> Result<Vec<u8>, ImageDecodeError> {
    if !input.bytes().any(|b| b.is_ascii_whitespace()) {
        return STANDARD
            .decode(input)
            .or_else(|_| STANDARD_NO_PAD.decode(input))
            .map_err(|e| ImageDecodeError::InvalidBase64(e.to_string()));
    }

    let stripped: String = input.chars().filter(|c| !c.is_ascii_whitespace()).collect();
    STANDARD
        .decode(&stripped)
        .or_else(|_| STANDARD_NO_PAD.decode(&stripped))
        .map_err(|e| ImageDecodeError::InvalidBase64(e.to_string()))
}
