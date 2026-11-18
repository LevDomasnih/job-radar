"""Owner-scoped configuration readiness for Overview; never mutates or checks providers."""
from job_radar.platform import scheduling
from job_radar.platform.bot import controller
from job_radar.web.search_setup import current_search


def configuration_checklist(store, user_id, settings):
    credentials = store.secret_status(user_id)
    checks = {r['kind']: r['status'] for r in store.db.execute(
        'SELECT kind,status,secret_updated_at FROM connection_checks WHERE user_id=?', (user_id,))
        if credentials.get(r['kind']) == r['secret_updated_at']}
    unusable = {'invalid', 'expired', 'insufficient_funds', 'budget_exhausted', 'blocked'}
    paid = settings.screening != 'rules' or settings.summaries
    workspace = store.db.execute('SELECT setup_complete FROM workspace_state WHERE user_id=?', (user_id,)).fetchone()
    profile_saved = not workspace or bool(workspace['setup_complete'])
    search_chosen = store.search_initialized(user_id)
    active_search = any(s.enabled for s in settings.searches)
    schedule = scheduling.get(store, user_id)

    def row(ident, title, url, complete=True, state='Ready', missing='Missing', detail=''):
        return {'id': ident, 'title': title, 'url': url, 'complete': bool(complete),
                'state': state if complete else missing, 'detail': detail}

    search = [
        row('cv', 'Upload your CV', '/preferences/cv', settings.cv_context is not None),
        row('target-role', 'Describe your target role', '/preferences/target-role', len(settings.target_roles.strip()) >= 3 and profile_saved,
            missing='Save your target role' if len(settings.target_roles.strip()) >= 3 else 'Missing'),
        row('location', 'Location & attendance', '/preferences/location',
            detail='; '.join(p['name'] + ': ' + p['value'] for p in current_search(settings)['locations'])),
        row('search-preferences', 'Collection preferences', '/preferences/search',
            state='Saved preferences', detail=f'Employment, posting languages and posting age · {settings.queue_max_age_days} days maximum.'),
        row('search-plan', 'Choose your search', '/searches#search-start', search_chosen,
            state='Active' if active_search else 'Saved · paused', missing='Choose a search',
            detail='Use presets, generate from your profile or save manual queries. Previewing alone does not activate a search.' if not search_chosen else ''),
    ]
    matching = [
        row('criteria', 'Evaluation criteria', '/criteria', state=f'{len(settings.active_criteria())} enabled'),
        row('weights', 'Ranking weights', '/weights', state='Saved weights'),
        row('compensation', 'Compensation', '/preferences/compensation',
            state=f'{settings.currency} {settings.salary_min:,} annual base target' if settings.salary_min else 'Optional · no base target'),
        row('products', 'Product preferences', '/preferences/products',
            state='Saved' if settings.product_interests.strip() or settings.product_anti_interests.strip() else 'Optional · not added'),
        row('filtering', 'Filtering notes', '/preferences/filtering',
            state='Saved' if settings.filtering_notes.strip() else 'Optional · not added'),
    ]
    connections = [
        row('openrouter', 'OpenRouter key', '/connections?section=keys',
            not paid or 'openrouter' in credentials and checks.get('openrouter') not in unusable,
            state='Saved' if paid else 'Not needed · rules only',
            missing='Needs attention' if 'openrouter' in credentials else 'Missing',
            detail='Your key pays for enabled AI review. A saved key does not confirm provider credit.' if paid else ''),
        row('budget', 'AI budget', '/connections?section=ai',
            not paid or settings.run_budget > 0 and store.spending(user_id) < settings.monthly_budget,
            state=f'${settings.run_budget:.2f} per run · ${settings.monthly_budget:.2f} monthly' if paid else 'Not needed · rules only',
            missing='No available allowance'),
    ]
    telegram_ok = 'telegram' in credentials and checks.get('telegram') not in unusable
    email_owner = store.db.execute('SELECT email_verified_at FROM users WHERE id=?', (user_id,)).fetchone()
    notifications_ok = (not settings.telegram_enabled or telegram_ok and bool(settings.telegram_chat.strip('-0'))) and (
        not settings.email_enabled or bool(email_owner and email_owner['email_verified_at']))
    channels = [name for enabled, name in [(settings.email_enabled, 'Email'), (settings.telegram_enabled, 'Telegram')] if enabled]
    connections.append(row('notifications', 'Notifications', '/connections?section=notifications', notifications_ok,
        state=', '.join(channels) if channels else 'Optional · website only', missing='Finish enabled channels'))
    if settings.telegram_commands_enabled:
        connections.append(row('telegram-commands', 'Telegram commands', '/connections?section=telegram',
            telegram_ok and bool(controller(settings)),
            state='Configured', missing='Link a private controller'))
    execution = [
        row('execution', 'Pipeline evaluation & limits', '/connections?section=ai',
            state={'rules': 'Rules screening', 'jev': 'Jev screening', 'llm': 'Text model review'}[settings.screening] +
                (' · AI briefs' if settings.summaries or settings.screening == 'llm' else ' · no AI briefs'),
            detail=f'{settings.max_jobs} evaluations per run · {settings.collection_limit} postings per segment.'),
        row('schedule', 'Pipeline schedule', '/connections?section=schedule',
            state=f'Every {schedule["interval_days"]} day(s)' if schedule['enabled'] else 'Manual runs only',
            detail='Use Run pipeline on Overview, or enable an automatic interval. Scheduling is optional.'),
    ]
    groups = [{'id': ident, 'title': title, 'rows': rows} for ident, title, rows in [
        ('search', 'Profile & search', search), ('matching', 'Filtering & ranking', matching),
        ('connections', 'Connections & budget', connections), ('execution', 'Pipeline execution', execution)]]
    rows = [r for group in groups for r in group['rows']]
    complete = sum(r['complete'] for r in rows)
    return {'groups': groups, 'complete': complete, 'total': len(rows), 'ready': complete == len(rows)}
