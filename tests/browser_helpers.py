"""Synchronize native forms and navigate visible workspace disclosures."""


def submit_native(page, button, *, key=None):
    """Wait for this native form's replacement document, including same-URL POSTs."""
    page.wait_for_load_state('load')
    with page.expect_event('load'):
        if key is None:
            button.click()
        else:
            button.press(key)


def open_navigation_group(page, group):
    page.wait_for_load_state('load')
    menu = page.locator('[data-menu]')
    if page.evaluate('innerWidth <= 800') and menu.is_visible() and menu.get_attribute('aria-expanded') != 'true':
        menu.click()
    disclosure = page.locator(f'[data-navigation-group="{group}"]')
    if not disclosure.evaluate('element => element.open'):
        disclosure.locator('summary').click()


def reveal_navigation(page, path):
    link = page.locator(f'#main-navigation a[href="{path}"]')
    group = link.evaluate('element => element.closest("[data-navigation-group]")?.dataset.navigationGroup')
    if group:
        open_navigation_group(page, group)
    return link


def open_application(page):
    from playwright.sync_api import expect
    page.get_by_role('link',name='Open application →',exact=True).click()
    expect(page.locator('.application-workspace')).to_be_visible()


def update_application_stage(page, stage):
    panel=page.locator('#application')
    order=['Applied','Screening','Interviewing','Offer']
    target=order.index(stage.capitalize())
    current=order.index(panel.locator('[aria-current=step]').inner_text().split('·')[0].strip())
    assert current < target
    for label in order[current+1:target+1]:
        submit_native(page,panel.get_by_role('button',name=f'Proceed to {label} →',exact=True))
