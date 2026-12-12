# Clip Match Graph

## Purpose
Clip Match Graph converts verified pairwise audio-offset evidence into a relative start-time map for individual media clips. It is a pure analysis module: no media reads, writes, Premiere calls, or automatic timeline edits.

## Offset convention
For an edge A -> B, a positive offset means B starts later: start(B) = start(A) + offset_seconds.

## Verification rules
- Every clip must be reachable from the selected reference clip.
- Every accepted edge must have status `ok` and meet the configured confidence threshold.
- Duplicate clip pairs, unknown IDs, self-edges, non-finite offsets, and malformed evidence are rejected.
- Redundant paths are checked for cycle consistency. An inconsistent cycle requires manual review.
- The output always declares `source_policy=read_only` and `automatic_timeline_alignment=false`.

## Current limitation
This module only evaluates supplied pairwise evidence. It does not yet extract audio for every clip, discover overlaps, handle same-camera clip sequencing, or build a Premiere timeline. A disconnected graph remains unresolved rather than guessing positions. Clip start offsets are relative to the reference clip, not absolute camera clock or wall-clock timestamps.
