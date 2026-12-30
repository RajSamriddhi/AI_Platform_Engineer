"""End-to-end evaluation script for the Nimbus Retail sample dataset.

Runs:
1. Initial sync on a temporary copy of drive_upload/
2. All 11 sample questions (plus restricted-access check & cache-hit check)
3. Applies sync_changes/:
   - EDIT: replaces Policies/Refund_Policy.pdf with sync_changes/Refund_Policy.pdf (same doc_id)
   - RENAME: renames SOPs/IT_Security_SOP.txt -> SOPs/SOP-SEC-014.txt (same doc_id)
   - DELETE: removes HR/Leave_Policy.docx
4. Incremental sync (verifies updated, renamed, deleted, unchanged counts)
5. Repeats key questions and saves full results to SAMPLE_QA.md
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api.pipeline import RAGPipeline  # noqa: E402
from connectors import LocalDirectoryConnector  # noqa: E402
from search import MetadataAndVectorStore, QueryCache  # noqa: E402

SAMPLE_ROOT = Path("/Users/samriddhiraj/Downloads/nimbus_sample_data")

SAMPLE_QUESTIONS = [
    "What is our refund policy?",
    "What are our company policies on compliance?",
    "How many earned leaves does an intern get?",
    "What is the hotel limit for grade G7 in a Tier 2 city?",
    "What should I do if I lose my laptop?",
    "What does SOP-SEC-014 cover?",
    "What is the annual learning budget?",
    "What are the payment terms with Kaveri Logistics?",
    "When are supplier deliveries?",
    "What is the CEO's salary?",
    "What is our stock option policy?",
]


def _stable_id(rel_posix: str) -> str:
    return "local_" + hashlib.sha1(rel_posix.encode("utf-8")).hexdigest()[:16]


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="nimbus_eval_") as tmp:
        tmp_path = Path(tmp)
        work_dir = tmp_path / "drive_mirror"
        shutil.copytree(SAMPLE_ROOT / "drive_upload", work_dir)

        store = MetadataAndVectorStore(
            db_path=str(tmp_path / "rag_state.sqlite3"),
            faiss_index_path=str(tmp_path / "faiss.index"),
        )
        cache = QueryCache(enabled=True, ttl_seconds=3600)
        connector = LocalDirectoryConnector(str(work_dir), source_label="gdrive")
        pipeline = RAGPipeline(connector=connector, store=store, cache=cache)

        lines: list[str] = []
        lines.append("# Nimbus Retail — Sample Queries & Outputs\n")
        lines.append("Generated end-to-end against `/Users/samriddhiraj/Downloads/nimbus_sample_data`.\n")

        # --- Phase 1: Initial sync ---
        print("Running initial sync...")
        sync1 = pipeline.sync()
        lines.append("## 1. Initial Sync Summary\n")
        lines.append(
            f"- **Added:** {sync1['added']} | **Skipped:** {sync1['skipped']} | "
            f"**Failed:** {sync1['failed']} | **Duplicates:** {sync1['duplicates']} | "
            f"**Total chunks:** {sync1['total_chunks_indexed']} | "
            f"**Duration:** {sync1['duration_seconds']}s\n"
        )
        lines.append("| File | Folder | Action | Chunks | Reason |")
        lines.append("| --- | --- | --- | ---: | --- |")
        for ev in sync1["events"]:
            lines.append(
                f"| `{ev['file_name']}` | `{ev['folder_path']}` | `{ev['action']}` | "
                f"{ev['chunks']} | {ev['reason'] or '-'} |"
            )
        lines.append("")

        # --- Phase 2: Initial Q&A ---
        lines.append("## 2. Sample Questions (Before `sync_changes`)\n")
        for q in SAMPLE_QUESTIONS:
            res = pipeline.ask(q, top_k=5, include_restricted=False)
            lines.append(f"### Q: {q}\n")
            lines.append(f"- **Sources:** `{res['sources']}`")
            lines.append(f"- **Provider:** `{res['provider']}` | **Cached:** `{res['cached']}`")
            lines.append(f"\n{res['answer']}\n")

        # Restricted query check with explicit flag.
        restricted_res = pipeline.ask("What is the CEO's salary?", top_k=3, include_restricted=True)
        lines.append("### Q (with `include_restricted=true`): What is the CEO's salary?\n")
        lines.append(f"- **Sources:** `{restricted_res['sources']}`\n")
        lines.append(f"{restricted_res['answer']}\n")

        # Cache hit check.
        cached_check = pipeline.ask("What is our refund policy?", top_k=5, include_restricted=False)
        print(f"Cache hit verification: cached={cached_check['cached']}")
        lines.append(f"> **Cache verification:** repeating `What is our refund policy?` returned `cached={cached_check['cached']}`.\n")

        # --- Phase 3: Apply sync_changes ---
        print("Applying sync_changes (EDIT, RENAME, DELETE)...")
        shutil.copy2(SAMPLE_ROOT / "sync_changes" / "Refund_Policy.pdf", work_dir / "Policies" / "Refund_Policy.pdf")
        old_sop_rel = "SOPs/IT_Security_SOP.txt"
        new_sop_rel = "SOPs/SOP-SEC-014.txt"
        old_sop_id = _stable_id(old_sop_rel)
        (work_dir / old_sop_rel).rename(work_dir / new_sop_rel)
        (work_dir / "HR" / "Leave_Policy.docx").unlink()

        connector2 = LocalDirectoryConnector(
            str(work_dir),
            source_label="gdrive",
            doc_id_overrides={new_sop_rel: old_sop_id},
        )
        pipeline._connector = connector2
        sync2 = pipeline.sync()

        lines.append("## 3. Incremental Sync Summary (After `sync_changes`)\n")
        lines.append(
            f"- **Updated:** {sync2['updated']} | **Renamed:** {sync2['renamed']} | "
            f"**Deleted:** {sync2['deleted']} | **Unchanged:** {sync2['unchanged']} | "
            f"**Total chunks:** {sync2['total_chunks_indexed']} | "
            f"**Duration:** {sync2['duration_seconds']}s\n"
        )
        changed_events = [e for e in sync2["events"] if e["action"] != "unchanged"]
        lines.append("| File | Folder | Action | Chunks | Reason |")
        lines.append("| --- | --- | --- | ---: | --- |")
        for ev in changed_events:
            lines.append(
                f"| `{ev['file_name']}` | `{ev['folder_path']}` | `{ev['action']}` | "
                f"{ev['chunks']} | {ev['reason'] or '-'} |"
            )
        lines.append("")

        # --- Phase 4: Post-sync Q&A ---
        lines.append("## 4. Verification Questions (After `sync_changes`)\n")
        post_questions = [
            "What is our refund policy?",
            "What does SOP-SEC-014 cover?",
            "How many earned leaves does an intern get?",
        ]
        for q in post_questions:
            res = pipeline.ask(q, top_k=5, include_restricted=False)
            lines.append(f"### Q: {q}\n")
            lines.append(f"- **Sources:** `{res['sources']}` | **Cached:** `{res['cached']}`\n")
            lines.append(f"{res['answer']}\n")

        out_path = ROOT / "SAMPLE_QA.md"
        out_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"Wrote evaluation report to {out_path}")
        store.close()


if __name__ == "__main__":
    main()
