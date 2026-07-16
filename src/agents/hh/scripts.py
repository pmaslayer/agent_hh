from __future__ import annotations

import json


def build_hh_scroll_results_script(options: dict[str, bool | float | int]) -> str:
    return HH_SCROLL_RESULTS_SCRIPT.replace("__HH_SCROLL_OPTIONS__", json.dumps(options))


HH_SCROLL_RESULTS_SCRIPT = r"""
        async () => {
            const options = __HH_SCROLL_OPTIONS__;
            const selectors = [
                '[data-qa="vacancy-serp__vacancy"]',
                '.vacancy-serp-item',
                '[class*="vacancy-card"]',
                '[data-qa*="vacancy-serp__vacancy"]',
            ];
            const countCards = () => document.querySelectorAll(selectors.join(', ')).length;
            const wait = (timeoutMs) => new Promise((resolve) => setTimeout(resolve, timeoutMs));
            const randomInt = (min, max) => {
                const low = Math.min(min, max);
                const high = Math.max(min, max);
                return Math.floor(Math.random() * (high - low + 1)) + low;
            };
            let previousCount = countCards();
            let stableIterations = 0;
            const maxIterations = options.human_scroll_enabled ? randomInt(8, 14) : 12;
            const middlePauseIteration = Math.floor(maxIterations * randomInt(40, 60) / 100);
            let didMiddlePause = false;

            for (let index = 0; index < maxIterations; index += 1) {
                if (options.human_scroll_enabled) {
                    const direction = Math.random() < options.reverse_scroll_chance ? -1 : 1;
                    const distance = direction * randomInt(
                        options.scroll_step_min_px,
                        options.scroll_step_max_px,
                    );
                    window.scrollBy(0, distance);

                    const shouldPauseNearMiddle = !didMiddlePause
                        && index >= middlePauseIteration
                        && Math.random() < options.mid_page_pause_chance;
                    if (shouldPauseNearMiddle) {
                        didMiddlePause = true;
                        await wait(randomInt(
                            options.mid_page_delay_min_ms,
                            options.mid_page_delay_max_ms,
                        ));
                    } else {
                        await wait(randomInt(options.delay_min_ms, options.delay_max_ms));
                    }
                } else {
                    window.scrollTo(0, document.body.scrollHeight);
                    await wait(700);
                }

                const currentCount = countCards();
                if (currentCount >= 50) break;
                if (currentCount === previousCount) {
                    stableIterations += 1;
                } else {
                    stableIterations = 0;
                    previousCount = currentCount;
                }
                if (stableIterations >= 2) break;
            }
            if (!options.human_scroll_enabled) {
                window.scrollTo(0, 0);
            } else if (Math.random() < options.reverse_scroll_chance) {
                window.scrollBy(0, -randomInt(
                    options.scroll_step_min_px,
                    options.scroll_step_max_px,
                ));
            }
            return countCards();
        }
"""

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

HH_EXTRACT_VACANCIES_SCRIPT = r"""
        () => {
            const cardSelectors = [
                '[data-qa="vacancy-serp__vacancy"]',
                '.vacancy-serp-item',
                '[class*="vacancy-card"]',
                '[data-qa*="vacancy-serp__vacancy"]',
            ];
            const titleSelectors = [
                'a[data-qa="serp-item__title"]',
                'a[href*="/vacancy/"]',
            ];

            const normalizeText = (value) => (value || '').trim().replace(/\s+/g, ' ');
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

            const vacancyUrlKey = (url) => {
                try {
                    const parsed = new URL(url, window.location.href);
                    const match = parsed.pathname.match(/\/vacancy\/(\d+)/);
                    if (match) return `${parsed.origin}/vacancy/${match[1]}`;
                    return `${parsed.origin}${parsed.pathname}`.replace(/\/$/, '');
                } catch {
                    return (url || '').split('?')[0].replace(/\/$/, '');
                }
            };

            const hasVacancyUrl = (element) => {
                const href = element?.getAttribute?.('href') || element?.href || '';
                return /\/vacancy\/\d+/.test(href);
            };

            const applyButtonText = '\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443'
                + '\u0442\u044c\u0441\u044f';
            const hasApplyAction = (element) => normalizeText(element?.innerText)
                .includes(applyButtonText);

            const closestVacancyCard = (link) => {
                const candidates = [];
                let current = link.parentElement;
                while (current && current !== document.body) {
                    if (cardSelectors.some((selector) => current.matches(selector))) {
                        candidates.push(current);
                    }
                    current = current.parentElement;
                }
                return candidates.find(hasApplyAction) || candidates[0] || link.parentElement;
            };

            const seenCards = new Set();
            const seenUrls = new Set();
            const cards = [];
            for (const link of Array.from(document.querySelectorAll(titleSelectors.join(', ')))) {
                if (!hasVacancyUrl(link)) continue;
                const key = vacancyUrlKey(link.href);
                if (seenUrls.has(key)) continue;
                const card = closestVacancyCard(link);
                if (!card || !isElementVisible(link, card) || !isElementVisible(card)) continue;
                if (seenCards.has(card)) continue;
                seenUrls.add(key);
                seenCards.add(card);
                cards.push(card);
                if (cards.length >= 50) break;
            }

            const pickText = (root, selectors) => {
                for (const selector of selectors) {
                    for (const element of Array.from(root.querySelectorAll(selector))) {
                        if (!isElementVisible(element, root)) continue;
                        const value = normalizeText(element?.innerText);
                        if (value) return value;
                    }
                }
                return '';
            };

            const pickLink = (root) => {
                const selectors = [
                    'a[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ];
                for (const selector of selectors) {
                    for (const link of Array.from(root.querySelectorAll(selector))) {
                        if (!hasVacancyUrl(link) || !isElementVisible(link, root)) continue;
                        return link.href || '';
                    }
                }
                return '';
            };

            return cards.map((card) => ({
                title: pickText(card, [
                    '[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ]),
                company: pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-employer"]',
                    '[data-qa="vacancy-serp__vacancy-employer-text"]',
                    '[class*="company"]',
                ]),
                salary: pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-compensation"]',
                    '[class*="compensation"]',
                    '[class*="salary"]',
                ]),
                location: pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-address"]',
                    '[class*="address"]',
                ]),
                url: pickLink(card),
            })).filter((item) => item.title && item.url && /\/vacancy\/\d+/.test(item.url));
        }
"""

HH_EXTRACT_VACANCIES_DEBUG_SCRIPT = r"""
        () => {
            const cardSelectors = [
                '[data-qa="vacancy-serp__vacancy"]',
                '.vacancy-serp-item',
                '[class*="vacancy-card"]',
                '[data-qa*="vacancy-serp__vacancy"]',
            ];
            const titleSelectors = [
                'a[data-qa="serp-item__title"]',
                'a[href*="/vacancy/"]',
            ];

            const normalizeText = (value) => (value || '').trim().replace(/\s+/g, ' ');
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

            const vacancyUrlKey = (url) => {
                try {
                    const parsed = new URL(url, window.location.href);
                    const match = parsed.pathname.match(/\/vacancy\/(\d+)/);
                    if (match) return `${parsed.origin}/vacancy/${match[1]}`;
                    return `${parsed.origin}${parsed.pathname}`.replace(/\/$/, '');
                } catch {
                    return (url || '').split('?')[0].replace(/\/$/, '');
                }
            };

            const hasVacancyUrl = (element) => {
                const href = element?.getAttribute?.('href') || element?.href || '';
                return /\/vacancy\/\d+/.test(href);
            };

            const applyButtonText = '\u041e\u0442\u043a\u043b\u0438\u043a\u043d\u0443'
                + '\u0442\u044c\u0441\u044f';
            const hasApplyAction = (element) => normalizeText(element?.innerText)
                .includes(applyButtonText);

            const closestVacancyCard = (link) => {
                const candidates = [];
                let current = link.parentElement;
                while (current && current !== document.body) {
                    if (cardSelectors.some((selector) => current.matches(selector))) {
                        candidates.push(current);
                    }
                    current = current.parentElement;
                }
                return candidates.find(hasApplyAction) || candidates[0] || link.parentElement;
            };

            const seenCards = new Set();
            const seenUrls = new Set();
            const cards = [];
            for (const link of Array.from(document.querySelectorAll(titleSelectors.join(', ')))) {
                if (!hasVacancyUrl(link)) continue;
                const key = vacancyUrlKey(link.href);
                if (seenUrls.has(key)) continue;
                const card = closestVacancyCard(link);
                if (!card || !isElementVisible(link, card) || !isElementVisible(card)) continue;
                if (seenCards.has(card)) continue;
                seenUrls.add(key);
                seenCards.add(card);
                cards.push(card);
                if (cards.length >= 50) break;
            }

            const pickText = (root, selectors) => {
                for (const selector of selectors) {
                    for (const element of Array.from(root.querySelectorAll(selector))) {
                        if (!isElementVisible(element, root)) continue;
                        const value = normalizeText(element?.innerText);
                        if (value) return { value, selector };
                    }
                }
                return { value: '', selector: null };
            };

            const pickLink = (root) => {
                const selectors = [
                    'a[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ];
                for (const selector of selectors) {
                    for (const element of Array.from(root.querySelectorAll(selector))) {
                        if (!hasVacancyUrl(element) || !isElementVisible(element, root)) continue;
                        const value = element?.href || '';
                        if (value) return { value, selector };
                    }
                }
                return { value: '', selector: null };
            };

            const findCardSelector = (card) => {
                for (const selector of cardSelectors) {
                    if (card.matches(selector)) return selector;
                }
                return null;
            };

            const rows = cards.map((card, index) => {
                const title = pickText(card, [
                    '[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ]);
                const company = pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-employer"]',
                    '[data-qa="vacancy-serp__vacancy-employer-text"]',
                    '[class*="company"]',
                ]);
                const salary = pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-compensation"]',
                    '[class*="compensation"]',
                    '[class*="salary"]',
                ]);
                const location = pickText(card, [
                    '[data-qa="vacancy-serp__vacancy-address"]',
                    '[class*="address"]',
                ]);
                const url = pickLink(card);
                const hasValidUrl = Boolean(url.value && /\/vacancy\/\d+/.test(url.value));
                const included = Boolean(title.value && hasValidUrl);
                const missing = [];
                if (!title.value) missing.push('title');
                if (!url.value) missing.push('url');
                if (url.value && !hasValidUrl) missing.push('vacancy url');

                return {
                    index: index + 1,
                    card_selector: findCardSelector(card),
                    title,
                    company,
                    salary,
                    location,
                    url,
                    included,
                    drop_reason: included ? null : `missing ${missing.join(', ')}`,
                    raw_text: normalizeText(card.innerText).slice(0, 600),
                };
            });

            return {
                cards_found: cards.length,
                rows_before_filter: rows.length,
                rows_after_filter: rows.filter((row) => row.included).length,
                rows,
            };
        }
"""
