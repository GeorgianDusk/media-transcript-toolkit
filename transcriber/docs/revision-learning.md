# Revision Learning

Revision learning turns recurring human corrections into local replacement rules.

## Workflow

1. Generate a transcript normally.
2. Copy the original Markdown transcript into `reviews/raw/`.
3. Save the human-corrected version under the same filename in `reviews/final/`.
4. Run:

   ```powershell
   .\run_learn_from_reviews.ps1
   ```

The learner compares matching pairs and updates correction memory under `tooling/transcriber/corrections/`. A later transcription can apply sufficiently repeated, safely shaped replacements while preserving capitalization and enforcing application limits.

## Important behavior

- this is correction-memory learning, not Whisper model fine-tuning
- a replacement must occur at least twice by default
- unchanged review pairs are tracked so reruns do not double-count them
- numeric-only, punctuation-only, and otherwise unsafe replacements are discarded
- correction application is capped to prevent a bad rule set from rewriting too much text

Review pairs and generated correction memory are ignored by Git because they may contain private transcript content.
