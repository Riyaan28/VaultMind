"""
Pure unit tests for chunking and text extraction -- no DB, no HTTP.
"""

import pytest

from app.ingestion.chunking import InvalidChunkConfigError, chunk_text
from app.ingestion.extract import EmptyExtractionError, UnsupportedFileTypeError, extract_text


class TestChunkText:
    def test_short_text_produces_one_chunk(self):
        spans = chunk_text("Hello world, this is a short document.", chunk_size=1000, overlap=100)
        assert len(spans) == 1
        assert spans[0].index == 0
        assert spans[0].text == "Hello world, this is a short document."

    def test_long_text_produces_multiple_overlapping_chunks(self):
        text = "A" * 2500
        spans = chunk_text(text, chunk_size=1000, overlap=200)
        # stride = 800, so starts at 0, 800, 1600 -> 4 chunks to cover 2500 chars
        assert len(spans) >= 3
        # verify overlap: chunk 1 should start before chunk 0 ends
        assert spans[1].char_start < spans[0].char_end

    def test_chunk_indices_are_sequential(self):
        spans = chunk_text("A" * 3000, chunk_size=500, overlap=50)
        indices = [s.index for s in spans]
        assert indices == list(range(len(spans)))

    def test_char_spans_are_consistent_with_original_text(self):
        text = "The quick brown fox jumps over the lazy dog. " * 20
        spans = chunk_text(text, chunk_size=100, overlap=20)
        for span in spans:
            assert text[span.char_start:span.char_end] == span.text

    def test_empty_text_produces_no_chunks(self):
        assert chunk_text("", chunk_size=500, overlap=50) == []

    def test_whitespace_only_text_produces_no_chunks(self):
        assert chunk_text("   \n\n   \t  ", chunk_size=500, overlap=50) == []

    def test_rejects_zero_chunk_size(self):
        with pytest.raises(InvalidChunkConfigError):
            chunk_text("some text", chunk_size=0, overlap=0)

    def test_rejects_overlap_greater_than_or_equal_to_chunk_size(self):
        with pytest.raises(InvalidChunkConfigError):
            chunk_text("some text", chunk_size=100, overlap=100)

    def test_rejects_negative_overlap(self):
        with pytest.raises(InvalidChunkConfigError):
            chunk_text("some text", chunk_size=100, overlap=-5)


class TestExtractText:
    def test_extracts_plain_txt(self):
        content = b"This is a plain text policy document."
        text = extract_text("policy.txt", content)
        assert text == "This is a plain text policy document."

    def test_extracts_markdown(self):
        content = b"# Policy\n\nSome **bold** content."
        text = extract_text("policy.md", content)
        assert "Policy" in text

    def test_rejects_unsupported_extension(self):
        with pytest.raises(UnsupportedFileTypeError):
            extract_text("policy.docx", b"irrelevant bytes")

    def test_rejects_extensionless_file(self):
        with pytest.raises(UnsupportedFileTypeError):
            extract_text("policy", b"irrelevant bytes")

    def test_rejects_empty_txt_file(self):
        with pytest.raises(EmptyExtractionError):
            extract_text("empty.txt", b"")

    def test_rejects_whitespace_only_txt_file(self):
        with pytest.raises(EmptyExtractionError):
            extract_text("whitespace.txt", b"   \n\n\t  ")

    def test_txt_handles_non_utf8_bytes_without_crashing(self):
        # Malformed bytes should be replaced, not raise -- ingestion
        # shouldn't crash on a slightly corrupt file.
        content = b"Valid text \xff\xfe more text"
        text = extract_text("odd.txt", content)
        assert "Valid text" in text