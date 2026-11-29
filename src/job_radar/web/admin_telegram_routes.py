"""Administrator management routes for the deployment-level shared Telegram bot."""
from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response

from job_radar.platform import shared_telegram
from job_radar.platform.store import Store


def install(app, auth, db_path, forms, recent_auth, vault):
    @app.get('/admin/telegram-bot/icon')
    def shared_bot_icon(request: Request):
        auth(request, True)
        with Store(db_path) as store:
            icon = shared_telegram.current_icon_bytes(store)
        if not icon:
            raise HTTPException(404, 'No bot icon is set.')
        raw, _source = icon
        return Response(
            content=raw,
            media_type='image/jpeg',
            headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'},
        )

    @app.post('/admin/telegram-bot/token')
    async def save_shared_bot_token(request: Request, data=Depends(forms.authenticated)):
        actor = auth(request, True)
        async with forms.password_slot():
            await run_in_threadpool(recent_auth, request, data)
        action = str(data.get('action', 'save')).strip()
        if action == 'delete':
            def remove():
                with Store(db_path) as store:
                    shared_telegram.remove_bot(store, vault, actor['id'])
            await run_in_threadpool(remove)
            return RedirectResponse('/admin?view=telegram&removed=1', 303)

        token = str(data.get('token', '')).strip()
        if not token:
            raise HTTPException(400, 'Enter a Telegram bot token from @BotFather.')

        check_result = await shared_telegram.check_bot(token, app.state.connection_transport)
        if check_result['status'] == 'invalid':
            raise HTTPException(400, 'Telegram rejected this bot token. Verify it in @BotFather and try again.')
        if check_result['status'] != 'valid':
            raise HTTPException(400, 'Could not verify this bot token with Telegram right now. Try again shortly.')

        profile_info = await shared_telegram.fetch_bot_profile(token, app.state.connection_transport)
        apply_defaults = data.get('apply_defaults') == 'on'
        icon_source = None
        sync_warning = False
        if apply_defaults:
            try:
                await shared_telegram.set_bot_photo(token, shared_telegram.default_icon_bytes(), app.state.connection_transport)
                icon_source = 'default'
            except (shared_telegram.SharedBotAPIError, ValueError):
                sync_warning = True
            desired_name = profile_info.get('name') or shared_telegram.DEFAULT_BOT_NAME
            desired_short = profile_info.get('short_description') or shared_telegram.DEFAULT_SHORT_DESCRIPTION
            desired_desc = profile_info.get('description') or shared_telegram.DEFAULT_DESCRIPTION
            if (desired_name, desired_short, desired_desc) != (
                profile_info.get('name', ''),
                profile_info.get('short_description', ''),
                profile_info.get('description', ''),
            ):
                try:
                    await shared_telegram.update_bot_profile(
                        token,
                        name=desired_name,
                        short_description=desired_short,
                        description=desired_desc,
                        transport=app.state.connection_transport,
                    )
                    profile_info.update({
                        'name': desired_name,
                        'short_description': desired_short,
                        'description': desired_desc,
                    })
                except (shared_telegram.SharedBotAPIError, ValueError):
                    sync_warning = True

        def persist():
            with Store(db_path) as store:
                shared_telegram.apply_token_change(
                    store,
                    vault,
                    actor['id'],
                    token,
                    check_result,
                    profile_info=profile_info,
                    icon_source=icon_source,
                )

        await run_in_threadpool(persist)
        suffix = '&sync_warning=1' if sync_warning else ''
        return RedirectResponse('/admin?view=telegram&saved=1' + suffix, 303)

    @app.post('/admin/telegram-bot/check')
    async def check_shared_bot(request: Request, data=Depends(forms.authenticated)):
        auth(request, True)

        def load_token():
            with Store(db_path) as store:
                return store.app_secret(shared_telegram.SECRET_KIND, vault), store.app_secret_status(shared_telegram.SECRET_KIND)

        token, revision = await run_in_threadpool(load_token)
        if not token or not revision:
            raise HTTPException(400, 'Save a shared Telegram bot token first.')

        check_result = await shared_telegram.check_bot(token, app.state.connection_transport)
        profile_info = None
        if check_result['status'] == 'valid':
            profile_info = await shared_telegram.fetch_bot_profile(token, app.state.connection_transport)

        def save_check():
            with Store(db_path) as store, store.transaction():
                if store.app_secret_status(shared_telegram.SECRET_KIND) != revision:
                    return
                meta = shared_telegram.get_meta(store)
                meta['check_status'] = check_result['status']
                from job_radar.storage.repository import now
                meta['checked_at'] = now()
                meta['secret_updated_at'] = revision
                if check_result['status'] == 'valid':
                    meta['username'] = check_result.get('username') or meta.get('username') or ''
                    meta['bot_id'] = check_result.get('bot_id') or meta.get('bot_id')
                if profile_info:
                    meta['webhook_active'] = bool(profile_info.get('webhook_active'))
                    meta['name'] = profile_info.get('name', meta.get('name', ''))
                    meta['short_description'] = profile_info.get('short_description', meta.get('short_description', ''))
                    meta['description'] = profile_info.get('description', meta.get('description', ''))
                shared_telegram.save_meta(store, meta)

        await run_in_threadpool(save_check)
        return RedirectResponse('/admin?view=telegram&checked=1', 303)

    @app.post('/admin/telegram-bot/profile')
    async def update_shared_bot_profile(request: Request, data=Depends(forms.authenticated)):
        actor = auth(request, True)
        async with forms.password_slot():
            await run_in_threadpool(recent_auth, request, data)

        def load_token():
            with Store(db_path) as store:
                return store.app_secret(shared_telegram.SECRET_KIND, vault), store.app_secret_status(shared_telegram.SECRET_KIND)

        token, revision = await run_in_threadpool(load_token)
        if not token or not revision:
            raise HTTPException(400, 'Save a shared Telegram bot token first.')

        action = str(data.get('action', 'save')).strip()
        if action == 'defaults':
            name = shared_telegram.DEFAULT_BOT_NAME
            short_description = shared_telegram.DEFAULT_SHORT_DESCRIPTION
            description = shared_telegram.DEFAULT_DESCRIPTION
        else:
            name = str(data.get('name', '')).strip()
            short_description = str(data.get('short_description', '')).strip()
            description = str(data.get('description', '')).strip()

        try:
            await shared_telegram.update_bot_profile(
                token,
                name=name,
                short_description=short_description,
                description=description,
                transport=app.state.connection_transport,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        except shared_telegram.SharedBotAPIError as exc:
            if exc.code == 'invalid':
                def mark_inv():
                    with Store(db_path) as store:
                        shared_telegram.mark_check_status(store, revision, 'invalid')
                await run_in_threadpool(mark_inv)
            raise HTTPException(400, str(exc)) from None

        def persist():
            with Store(db_path) as store:
                shared_telegram.save_profile_meta(
                    store,
                    actor['id'],
                    name=name,
                    short_description=short_description,
                    description=description,
                )

        await run_in_threadpool(persist)
        return RedirectResponse('/admin?view=telegram&profile_saved=1', 303)

    @app.post('/admin/telegram-bot/icon')
    async def update_shared_bot_icon(request: Request, data=Depends(forms.authenticated_upload)):
        try:
            actor = auth(request, True)
            async with forms.password_slot():
                await run_in_threadpool(recent_auth, request, data)

            def load_token():
                with Store(db_path) as store:
                    return store.app_secret(shared_telegram.SECRET_KIND, vault), store.app_secret_status(shared_telegram.SECRET_KIND)

            token, revision = await run_in_threadpool(load_token)
            if not token or not revision:
                raise HTTPException(400, 'Save a shared Telegram bot token first.')

            action = str(data.get('action', 'upload')).strip()
            if action == 'remove':
                try:
                    await shared_telegram.remove_bot_photo(token, app.state.connection_transport)
                except shared_telegram.SharedBotAPIError as exc:
                    if exc.code == 'invalid':
                        def mark_inv():
                            with Store(db_path) as store:
                                shared_telegram.mark_check_status(store, revision, 'invalid')
                        await run_in_threadpool(mark_inv)
                    raise HTTPException(400, str(exc)) from None

                def persist_remove():
                    with Store(db_path) as store:
                        shared_telegram.save_icon_meta(store, actor['id'], source='none')

                await run_in_threadpool(persist_remove)
                return RedirectResponse('/admin?view=telegram&icon_saved=1', 303)

            if action == 'default':
                raw_bytes = shared_telegram.default_icon_bytes()
                source = 'default'
            else:
                upload = data.get('icon_file')
                if upload is None or not hasattr(upload, 'read'):
                    raise HTTPException(400, 'Choose a JPEG (.jpg) icon image to upload.')
                raw_bytes = await upload.read()
                source = 'custom'

            try:
                shared_telegram.validate_jpeg_icon(raw_bytes)
                await shared_telegram.set_bot_photo(token, raw_bytes, app.state.connection_transport)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            except shared_telegram.SharedBotAPIError as exc:
                if exc.code == 'invalid':
                    def mark_inv():
                        with Store(db_path) as store:
                            shared_telegram.mark_check_status(store, revision, 'invalid')
                    await run_in_threadpool(mark_inv)
                raise HTTPException(400, str(exc)) from None

            def persist_icon():
                with Store(db_path) as store:
                    shared_telegram.save_icon_meta(
                        store,
                        actor['id'],
                        source=source,
                        raw_bytes=raw_bytes if source == 'custom' else None,
                    )

            await run_in_threadpool(persist_icon)
            return RedirectResponse('/admin?view=telegram&icon_saved=1', 303)
        finally:
            await data.close()
