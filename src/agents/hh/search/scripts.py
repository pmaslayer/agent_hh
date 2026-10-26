from __future__ import annotations

HH_CARD_SELECTORS = (
    '[data-qa="vacancy-serp__vacancy"]',
    ".vacancy-serp-item",
    '[class*="vacancy-card"]',
    '[data-qa*="vacancy-serp__vacancy"]',
)

HH_NEXT_PAGE_URL_SCRIPT = r"""
        () => {
            const selectors = [
                'a[data-qa="pager-next"]',
                'a[rel="next"]',
                'a[href*="page="][data-qa*="pager"]',
            ];
            const normalizeText = (value) => (value || '').trim().replace(/\s+/g, ' ');
            const nextText = '\u0434\u0430\u043b\u044c\u0448\u0435';
            const followingText = '\u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0430\u044f';
            const isElementVisible = (element, boundary = document.body) => {
                let current = element;
                while (current && current !== document && current.nodeType === Node.ELEMENT_NODE) {
                    if (current.getAttribute('aria-hidden') === 'true') return false;
                    const style = window.getComputedStyle(current);
                    if (
                        style.display === 'none'
                        || style.visibility === 'hidden'
                        || style.visibility === 'collapse'
                        || Number(style.opacity) === 0
                    ) {
                        return false;
                    }
                    const rect = current.getBoundingClientRect();
                    if (rect.width <= 0 || rect.height <= 0) return false;
                    if (current === boundary || current === document.body) break;
                    current = current.parentElement;
                }
                return true;
            };
            const isDisabled = (element) => (
                element.getAttribute('aria-disabled') === 'true'
                || element.getAttribute('disabled') !== null
                || String(element.className || '').includes('disabled')
            );

            for (const selector of selectors) {
                for (const link of Array.from(document.querySelectorAll(selector))) {
                    if (!link.href || isDisabled(link) || !isElementVisible(link)) continue;
                    if (selector.includes('page=')) {
                        const text = normalizeText(link.innerText).toLowerCase();
                        const label = normalizeText(link.getAttribute('aria-label')).toLowerCase();
                        const textMatches = text.includes(nextText)
                            || text.includes(followingText);
                        const labelMatches = label.includes(nextText)
                            || label.includes(followingText);
                        if (!textMatches && !labelMatches) {
                            continue;
                        }
                    }
                    return link.href;
                }
            }
            return null;
        }
"""
