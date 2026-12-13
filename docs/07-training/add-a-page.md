# How to add a page

1. **Route:** add the page path + ready signal to `domain/routes/` for the panel and module.
2. **Locators:** `ui/pages/<panel>/<module>/<page>_locators.py`; one scope per section, one
   fingerprint per element (label → role → placeholder → near text → css). Look at the real page
   first (Claude in Chrome or Playwright codegen), never guess.
3. **Page object:** `ui/pages/<panel>/<module>/<page>_page.py` extending `BasePage`. One user action
   per method, `@step(needs, does, result)`, verified actions and widget helpers only.
4. **Components:** a reusable region (dialog, card) becomes `<name>_component.py` + its locators.
5. **Messages:** expected toasts/validation texts go to `domain/messages/`.
6. **Use it** from a flow in `ui/flows/<panel>/<module>/`.
7. **Docs:** add the page to `docs/04-modules/<module>.md` §3.
8. Run the quality checks and the related tests.
