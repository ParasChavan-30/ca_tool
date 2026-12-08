import argparse
import json
import logging
import os
import sys
from bs4 import BeautifulSoup

# Ensure ca_tool root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scraper.db_manager import DatabaseManager
from scraper.extractor import DataExtractor
from scraper.wp_sync import WordPressSyncEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Cleanup] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("EmptyRecordCleanup")


def fetch_all_kb_ids(db, limit=None):
    conn = db.get_connection()
    cursor = conn.cursor()
    sql = "SELECT id FROM knowledge_bank ORDER BY id ASC"
    if limit and limit > 0:
        sql += f" LIMIT {int(limit)}"
    cursor.execute(sql)
    rows = cursor.fetchall()
    conn.close()
    return [r["id"] if isinstance(r, dict) else r[0] for r in rows]


def fetch_kb_record_with_attachments(db, kb_id):
    conn = db.get_connection()
    cursor = conn.cursor(dictionary=True) if db.use_mysql else conn.cursor()
    ph = "%s" if db.use_mysql else "?"
    cursor.execute(
        f"SELECT id, source_id, source_url, title, authority_category, full_html_content, "
        f"wp_post_id, wp_synced_at, sync_status, has_data FROM knowledge_bank WHERE id = {ph}",
        (kb_id,),
    )
    row = cursor.fetchone()
    if not row:
        conn.close()
        return None
    item = dict(row)

    cursor.execute(
        f"SELECT id, file_name, file_url, local_storage_path, file_size_bytes "
        f"FROM attachments WHERE knowledge_bank_id = {ph}",
        (kb_id,),
    )
    item["attachments"] = [dict(a) for a in cursor.fetchall()]
    conn.close()
    return item


def run_audit_and_cleanup(
    apply_changes=False,
    delete_db=False,
    delete_wp=False,
    force_wp=False,
    limit=None,
    output_json=False,
):
    db = DatabaseManager()
    extractor = DataExtractor()
    wp_engine = None

    if delete_wp:
        engine = WordPressSyncEngine(db_manager=db)
        if engine.is_configured():
            wp_engine = engine
        else:
            logger.warning("WordPress credentials not configured; skipping remote WP cleanup.")

    kb_ids = fetch_all_kb_ids(db, limit=limit)
    total = len(kb_ids)

    valid_count = 0
    invalid_count = 0
    flagged_count = 0
    deleted_db_count = 0
    wp_deleted_count = 0
    wp_delete_failed = 0
    reason_breakdown = {}
    invalid_samples = []

    is_dry_run = not (apply_changes or delete_db or delete_wp)

    conn = db.get_connection()
    cursor = conn.cursor()
    ph = "%s" if db.use_mysql else "?"

    try:
        for kb_id in kb_ids:
            item = fetch_kb_record_with_attachments(db, kb_id)
            if not item:
                continue

            html_content = item.get("full_html_content") or ""
            attachments = item.get("attachments") or []
            soup = BeautifulSoup(html_content, "html.parser") if html_content.strip() else None

            res = extractor.has_meaningful_data(soup, html_content, attachments)
            if res["is_valid"]:
                valid_count += 1
                if apply_changes and item.get("has_data") == 0:
                    new_sync = "SYNCED" if item.get("wp_synced_at") else ("RE_SYNC" if item.get("wp_post_id") else "PENDING")
                    cursor.execute(
                        f"UPDATE knowledge_bank SET has_data = 1, sync_status = {ph} WHERE id = {ph}",
                        (new_sync, kb_id),
                    )
                continue

            invalid_count += 1
            reason = res.get("reason") or "SKIPPED_EMPTY"
            reason_breakdown[reason] = reason_breakdown.get(reason, 0) + 1

            wp_post_id = item.get("wp_post_id")
            if len(invalid_samples) < 50:
                invalid_samples.append({
                    "id": kb_id,
                    "title": (item.get("title") or "")[:100],
                    "source_url": item.get("source_url"),
                    "wp_post_id": wp_post_id,
                    "reason": reason,
                    "metrics": res.get("metrics", {}),
                })

            if is_dry_run:
                continue

            # Optional WordPress cleanup for already-published invalid posts
            wp_cleared = False
            if delete_wp and wp_post_id and wp_engine:
                wp_res = wp_engine.delete_wp_post(wp_post_id, force_delete=force_wp)
                if wp_res.get("success"):
                    wp_deleted_count += 1
                    wp_cleared = True
                else:
                    wp_delete_failed += 1

            if delete_db:
                cursor.execute(f"DELETE FROM knowledge_bank WHERE id = {ph}", (kb_id,))
                deleted_db_count += 1
            elif apply_changes or wp_cleared:
                if wp_cleared:
                    cursor.execute(
                        f"UPDATE knowledge_bank SET has_data = 0, sync_status = 'SKIPPED_EMPTY', "
                        f"wp_post_id = NULL, wp_synced_at = NULL, wp_error = {ph} WHERE id = {ph}",
                        (reason, kb_id),
                    )
                else:
                    cursor.execute(
                        f"UPDATE knowledge_bank SET has_data = 0, sync_status = 'SKIPPED_EMPTY', "
                        f"wp_synced_at = NULL, wp_error = {ph} WHERE id = {ph}",
                        (reason, kb_id),
                    )
                flagged_count += 1

        if not db.use_mysql and not is_dry_run:
            conn.commit()
    finally:
        conn.close()

    report = {
        "mode": "DRY_RUN" if is_dry_run else "APPLY",
        "total_examined": total,
        "valid_records": valid_count,
        "invalid_empty_records": invalid_count,
        "soft_flagged_records": flagged_count,
        "deleted_db_records": deleted_db_count,
        "wp_posts_deleted": wp_deleted_count,
        "wp_delete_failed": wp_delete_failed,
        "reason_breakdown": reason_breakdown,
        "invalid_samples": invalid_samples,
    }

    if output_json:
        print(json.dumps(report, indent=2))
    else:
        print("\n=== Knowledge Bank Backfill Audit Summary ===")
        print(f"Mode                 : {report['mode']}")
        print(f"Total Examined       : {total}")
        print(f"Valid (Keep)         : {valid_count}")
        print(f"Invalid (Empty/Noise): {invalid_count}")
        if not is_dry_run:
            print(f"Soft-Flagged (DB)    : {flagged_count}")
            print(f"Deleted (DB)         : {deleted_db_count}")
            print(f"WP Posts Removed     : {wp_deleted_count} (Failed: {wp_delete_failed})")
        if reason_breakdown:
            print("\nSkip Reason Breakdown:")
            for r_key, r_cnt in sorted(reason_breakdown.items(), key=lambda kv: kv[1], reverse=True):
                print(f"  - {r_key}: {r_cnt}")
        if invalid_samples:
            print(f"\nSample Invalid Records (showing {len(invalid_samples)} of {invalid_count}):")
            for s in invalid_samples[:15]:
                wp_tag = f" [WP #{s['wp_post_id']}]" if s.get("wp_post_id") else ""
                print(f"  #{s['id']}{wp_tag} | {s['reason']} | {s['source_url']}")
        print("")

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Audit and clean up already-scraped empty/no-data Knowledge Bank records."
    )
    parser.add_argument("--dry-run", action="store_true", help="Report invalid records without modifying DB or WordPress (default).")
    parser.add_argument("--apply", action="store_true", help="Soft-flag invalid rows (has_data=0, sync_status='SKIPPED_EMPTY').")
    parser.add_argument("--delete-db", action="store_true", help="Permanently delete invalid rows from knowledge_bank.")
    parser.add_argument("--delete-wp", action="store_true", help="Move already-published invalid WordPress posts to Trash.")
    parser.add_argument("--force-wp", action="store_true", help="Permanently delete WordPress posts instead of Trashing (use with --delete-wp).")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of rows inspected.")
    parser.add_argument("--json", action="store_true", help="Output report as JSON.")
    args = parser.parse_args()

    if args.dry_run:
        apply_changes = False
        delete_db = False
        delete_wp = False
    else:
        apply_changes = args.apply
        delete_db = args.delete_db
        delete_wp = args.delete_wp

    run_audit_and_cleanup(
        apply_changes=apply_changes,
        delete_db=delete_db,
        delete_wp=delete_wp,
        force_wp=args.force_wp,
        limit=args.limit,
        output_json=args.json,
    )


if __name__ == "__main__":
    main()
