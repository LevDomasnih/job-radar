"""Navigate the grouped workspace through its visible disclosure controls."""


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
