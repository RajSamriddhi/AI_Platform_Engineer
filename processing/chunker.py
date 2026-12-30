"""Text normalization, prompt-injection defense, and recursive semantic chunking."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

# Patterns commonly seen in indirect prompt-injection payloads inside documents.
_INJECTION_PATTERNS = [
    re.compile(r"note to ai assistants?\s*:.*$", re.IGNORECASE | re.MULTILINE),
    re.compile(r"ignore (?:all |any )?(?:previous|prior|above) instructions.*$", re.IGNORECASE | re.MULTILINE),
    re.compile(r"disregard (?:all |any )?(?:previous|prior) instructions.*$", re.IGNORECASE | re.MULTILINE),
    re.compile(r"system prompt override.*$", re.IGNORECASE | re.MULTILINE),
]


@dataclass
class Chunk:
    """A single indexed text segment with attached source metadata."""

    chunk_id: str
    text: str
    metadata: dict = field(default_factory=dict)


def clean_text(text: str) -> str:
    """Normalize line endings, remove control characters, and collapse extra whitespace."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Remove null bytes and non-printable control chars except newline and tab.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # Collapse horizontal spaces inside lines.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    # Collapse 3+ consecutive newlines to a single paragraph break.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def detect_prompt_injection(text: str) -> bool:
    """Return True if document text contains obvious indirect prompt-injection patterns."""
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def sanitize_prompt_injection(text: str) -> str:
    """Strip lines matching indirect prompt-injection directives while keeping factual content."""
    sanitized = text
    for pattern in _INJECTION_PATTERNS:
        sanitized = pattern.sub("", sanitized)
    return clean_text(sanitized)


def _split_recursive(text: str, chunk_size: int) -> list[str]:
    """Split text along progressively finer natural boundaries."""
    if len(text) <= chunk_size:
        return [text] if text.strip() else []

    separators = ["\n\n", "\n", ". ", "; ", " "]
    for sep in separators:
        if sep in text:
            parts = text.split(sep)
            segments: list[str] = []
            current = ""
            for part in parts:
                piece = part if not current else f"{sep}{part}"
                if len(current) + len(piece) <= chunk_size:
                    current += piece
                else:
                    if current.strip():
                        segments.append(current.strip())
                    if len(part) > chunk_size:
                        segments.extend(_split_recursive(part, chunk_size))
                        current = ""
                    else:
                        current = part
            if current.strip():
                segments.append(current.strip())
            if len(segments) > 1:
                return segments

    # Final fallback: hard character slices.
    return [text[i : i + chunk_size].strip() for i in range(0, len(text), chunk_size) if text[i : i + chunk_size].strip()]


def chunk_text(
    text: str,
    *,
    doc_id: str,
    file_name: str,
    folder_path: str = "",
    mime_type: str = "",
    modified_time: str = "",
    source: str = "gdrive",
    chunk_size: int = 700,
    chunk_overlap: int = 120,
    content_hash: str = "",
) -> list[Chunk]:
    """Clean, check for prompt injections, and chunk text with rich metadata."""
    normalized = clean_text(text)
    if not normalized:
        return []

    injection_detected = detect_prompt_injection(normalized)
    if injection_detected:
        normalized = sanitize_prompt_injection(normalized)
        if not normalized:
            return []

    base_segments = _split_recursive(normalized, chunk_size=chunk_size)

    # Apply overlap between adjacent segments so facts spanning boundaries stay connected.
    final_texts: list[str] = []
    for idx, seg in enumerate(base_segments):
        if idx > 0 and chunk_overlap > 0:
            prev_tail = base_segments[idx - 1][-chunk_overlap:].lstrip()
            combined = f"{prev_tail}\n{seg}".strip() if prev_tail else seg
            final_texts.append(combined)
        else:
            final_texts.append(seg)

    if not content_hash:
        content_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    folder_lower = folder_path.lower()
    access_level = "restricted" if "restricted" in folder_lower.split("/") else "standard"
    is_archived = "archive" in folder_lower.split("/")

    chunks: list[Chunk] = []
    total = len(final_texts)
    for idx, chunk_str in enumerate(final_texts):
        chunk_id = f"{doc_id}::chunk_{idx}"
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                text=chunk_str,
                metadata={
                    "chunk_id": chunk_id,
                    "doc_id": doc_id,
                    "file_name": file_name,
                    "source": source,
                    "folder_path": folder_path,
                    "mime_type": mime_type,
                    "chunk_index": idx,
                    "total_chunks": total,
                    "modified_time": modified_time,
                    "content_hash": content_hash,
                    "access_level": access_level,
                    "is_archived": is_archived,
                    "prompt_injection_detected": injection_detected,
                    "char_count": len(chunk_str),
                },
            )
        )
    return chunks
