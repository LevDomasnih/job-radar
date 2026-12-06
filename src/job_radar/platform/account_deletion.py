"""Disable immediately; erase private data only after owner work/senders have drained."""
from job_radar.storage.repository import now


def request(store,user_id):
    with store.transaction():

        owner=store.db.execute('SELECT * FROM users WHERE id=? AND active=1',(user_id,)).fetchone()
        if not owner:raise ValueError('Account access is inactive.')
        if owner['is_admin'] and not store.db.execute("SELECT 1 FROM users WHERE id!=? AND is_admin=1 AND active=1 AND approval_status='approved'",(user_id,)).fetchone():
            raise ValueError('Add another active administrator before deleting this account.')
        store.db.execute('INSERT INTO account_deletions VALUES (?,?)',(user_id,now()))
        store.db.execute("UPDATE users SET active=0,approval_status='disabled' WHERE id=?",(user_id,))
        store.db.execute('DELETE FROM sessions WHERE user_id=?',(user_id,))
        store.db.execute('DELETE FROM session_devices WHERE user_id=?',(user_id,))
        store.db.execute('DELETE FROM oauth_transactions WHERE user_id=?',(user_id,))
        store.db.execute('DELETE FROM mcp_oauth_grants WHERE user_id=?',(user_id,))
        store.db.execute('DELETE FROM telegram_links WHERE user_id=?',(user_id,))
        store.db.execute('DELETE FROM telegram_track_drafts WHERE user_id=?',(user_id,))
        store.db.execute('DELETE FROM telegram_command_accounts WHERE user_id=?',(user_id,))
        store.db.execute('UPDATE pipeline_schedules SET enabled=0,next_run_at=NULL WHERE user_id=?',(user_id,))
        store.db.execute("UPDATE app_runs SET status='cancelled',ended_at=? WHERE user_id=? AND status='queued'",(now(),user_id))
        store.db.execute("UPDATE app_runs SET status='cancel_requested' WHERE user_id=? AND status='running'",(user_id,))
        for table in ('approval_emails','email_deliveries','deliveries','telegram_command_updates','admin_pending_notifications'):
            store.db.execute(f"UPDATE {table} SET status='cancelled' WHERE user_id=? AND status='queued'",(user_id,))
        store.db.execute("UPDATE admin_pending_notifications SET status='cancelled' WHERE applicant_id=? AND status='queued'",(user_id,))
        # In-flight sends must stay visible to the purge drain guard.
        for table in ('password_resets','email_verifications'):
            store.db.execute(f"UPDATE {table} SET invalidated_at=?,token_ciphertext=NULL,status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END WHERE user_id=?",(now(),user_id))


def purge_one(store):
    """Called only by the exclusive worker between runs. Foreign keys check the purge."""
    if not store.db.execute('SELECT 1 FROM account_deletions LIMIT 1').fetchone():
        return None
    with store.transaction():

        rows=store.db.execute('SELECT user_id FROM account_deletions ORDER BY requested_at').fetchall()
        for row in rows:
            uid=row['user_id']
            if store.db.execute("SELECT 1 FROM app_runs WHERE user_id=? AND status IN ('running','cancel_requested')",(uid,)).fetchone():continue
            if any(store.db.execute(f"SELECT 1 FROM {t} WHERE user_id=? AND status='sending'",(uid,)).fetchone()
                   for t in ('approval_emails','email_deliveries','deliveries','telegram_command_updates','password_resets','email_verifications','admin_pending_notifications')):continue
            if store.db.execute("SELECT 1 FROM admin_pending_notifications WHERE applicant_id=? AND status='sending'",(uid,)).fetchone():continue
            # Cyclic historical delivery/run pointers are deleted together.
            store.db.execute('PRAGMA defer_foreign_keys=ON')
            store.db.execute('DELETE FROM admin_pending_notifications WHERE applicant_id=?',(uid,))
            store.db.execute('DELETE FROM run_results WHERE run_id IN (SELECT id FROM app_runs WHERE user_id=?)',(uid,))
            store.db.execute('DELETE FROM ingestion_pages WHERE run_id IN (SELECT i.id FROM ingestion_runs i JOIN app_runs r ON r.id=i.app_run_id WHERE r.user_id=?)',(uid,))
            store.db.execute('DELETE FROM ingestion_runs WHERE app_run_id IN (SELECT id FROM app_runs WHERE user_id=?)',(uid,))
            store.db.execute('DELETE FROM ingestion_pages WHERE run_id IN (SELECT r.id FROM ingestion_runs r JOIN searches s ON s.id=r.search_id WHERE s.owner_id=?)',(uid,))
            store.db.execute('DELETE FROM ingestion_runs WHERE search_id IN (SELECT id FROM searches WHERE owner_id=?)',(uid,))
            store.db.execute('DELETE FROM job_search_matches WHERE search_id IN (SELECT id FROM searches WHERE owner_id=?)',(uid,))
            store.db.execute('DELETE FROM searches WHERE owner_id=?',(uid,))
            store.db.execute('DELETE FROM admin_operation_events WHERE actor_id=?',(uid,))
            # Every private entity declares user_id or owner_id. Fail atomically
            # on any unexpected inbound FK rather than orphaning another tenant.
            for table in store.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
                name=table[0]
                columns={c['name'] for c in store.db.execute(f'PRAGMA table_info("{name}")')}
                for column in ('user_id','owner_id'):
                    if column in columns:store.db.execute(f'DELETE FROM "{name}" WHERE "{column}"=?',(uid,))
            store.db.execute('DELETE FROM bootstrap_invitations WHERE email=(SELECT email FROM users WHERE id=?)',(uid,))
            store.db.execute('DELETE FROM users WHERE id=?',(uid,))
            return True
    return False
