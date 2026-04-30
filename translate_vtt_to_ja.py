#!/usr/bin/env python3
"""Translate English WebVTT subtitle text into Japanese while preserving VTT structure."""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from typing import List

from openai import OpenAI

TIMECODE_RE = re.compile(r"\d{2}:\d{2}:\d{2}\.\d{3}\s+-->\s+\d{2}:\d{2}:\d{2}\.\d{3}")
NUMERIC_CUE_RE = re.compile(r"^\d+$")
BLOCK_HEADER_RE = re.compile(r"^(NOTE|STYLE|REGION)(?:\s+.*)?$")


@dataclass
class Cue:
    text_indices: List[int]


def parse_vtt(lines: List[str]) -> List[Cue]:
    """Return cue text line indexes that should be translated."""
    cues: List[Cue] = []
    i = 0
    n = len(lines)

    while i < n:
        raw = lines[i]
        stripped = raw.strip()

        if stripped == "" or stripped == "WEBVTT":
            i += 1
            continue

        # Skip NOTE/STYLE/REGION blocks completely (do not translate)
        if BLOCK_HEADER_RE.match(stripped):
            i += 1
            while i < n and lines[i].strip() != "":
                i += 1
            continue

        # Optional cue id line
        cue_id_seen = False
        if NUMERIC_CUE_RE.match(stripped):
            cue_id_seen = True
            i += 1
            if i >= n:
                break
            stripped = lines[i].strip()

        # Timecode line (possibly with settings)
        if "-->" in stripped and TIMECODE_RE.search(stripped):
            i += 1
            text_indices: List[int] = []
            while i < n and lines[i].strip() != "":
                if not BLOCK_HEADER_RE.match(lines[i].strip()):
                    text_indices.append(i)
                i += 1
            if text_indices:
                cues.append(Cue(text_indices=text_indices))
            continue

        # Non-standard cue id support (string id preceding timecode)
        if not cue_id_seen and stripped and i + 1 < n:
            next_stripped = lines[i + 1].strip()
            if "-->" in next_stripped and TIMECODE_RE.search(next_stripped):
                i += 2
                text_indices = []
                while i < n and lines[i].strip() != "":
                    text_indices.append(i)
                    i += 1
                if text_indices:
                    cues.append(Cue(text_indices=text_indices))
                continue

        i += 1

    return cues


def translate_text(client: OpenAI, text: str, model: str) -> str:
    prompt = (
        "Translate the following subtitle text from English to natural Japanese. "
        "Keep line breaks exactly as they are. "
        "Return only the translated text."
    )
    response = client.responses.create(
        model=model,
        input=[
            {
                "role": "system",
                "content": "You are a professional subtitle translator.",
            },
            {
                "role": "user",
                "content": f"{prompt}\n\n---\n{text}\n---",
            },
        ],
        temperature=0,
    )
    return response.output_text.strip("\n")


def translate_vtt(input_path: str, output_path: str, model: str) -> None:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set.")

    client = OpenAI(api_key=api_key)

    with open(input_path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()

    cues = parse_vtt(lines)

    for cue in cues:
        original = "\n".join(lines[i] for i in cue.text_indices)
        translated = translate_text(client, original, model)
        translated_lines = translated.split("\n")

        if len(translated_lines) != len(cue.text_indices):
            # Fall back: preserve line count by joining/splitting conservatively
            translated_lines = [translated] if len(cue.text_indices) == 1 else translated.splitlines()
            if len(translated_lines) != len(cue.text_indices):
                # Final fallback: map one translated line across original count to avoid VTT corruption
                translated_lines = [translated] + [""] * (len(cue.text_indices) - 1)

        for idx, line_no in enumerate(cue.text_indices):
            lines[line_no] = translated_lines[idx]

    with open(output_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Translate English .vtt subtitles into Japanese while preserving VTT structure.",
    )
    parser.add_argument("input_vtt", help="Path to source English VTT file")
    parser.add_argument("output_vtt", help="Path to destination Japanese VTT file")
    parser.add_argument(
        "--model",
        default="gpt-4.1-mini",
        help="OpenAI model name (default: gpt-4.1-mini)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        translate_vtt(args.input_vtt, args.output_vtt, args.model)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Translated VTT saved to: {args.output_vtt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
