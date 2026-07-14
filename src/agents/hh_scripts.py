from __future__ import annotations

HH_SCROLL_RESULTS_SCRIPT = r"""
        async () => {
            const selectors = [
                '[data-qa="vacancy-serp__vacancy"]',
                '.vacancy-serp-item',
                '[class*="vacancy-card"]',
                '[data-qa*="vacancy-serp__vacancy"]',
            ];
            const countCards = () => document.querySelectorAll(selectors.join(', ')).length;
            const wait = (timeoutMs) => new Promise((resolve) => setTimeout(resolve, timeoutMs));
            let previousCount = countCards();
            let stableIterations = 0;

            for (let index = 0; index < 8; index += 1) {
                window.scrollTo(0, document.body.scrollHeight);
                await wait(700);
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
            window.scrollTo(0, 0);
            return countCards();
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
                if (!card || seenCards.has(card)) continue;
                seenUrls.add(key);
                seenCards.add(card);
                cards.push(card);
                if (cards.length >= 50) break;
            }

            const pickText = (root, selectors) => {
                for (const selector of selectors) {
                    const element = root.querySelector(selector);
                    const value = normalizeText(element?.innerText);
                    if (value) return value;
                }
                return '';
            };

            const pickLink = (root) => {
                const link = root.querySelector(
                    'a[data-qa="serp-item__title"], a[href*="/vacancy/"]'
                );
                return link?.href || '';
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
                if (!card || seenCards.has(card)) continue;
                seenUrls.add(key);
                seenCards.add(card);
                cards.push(card);
                if (cards.length >= 50) break;
            }

            const pickText = (root, selectors) => {
                for (const selector of selectors) {
                    const element = root.querySelector(selector);
                    const value = normalizeText(element?.innerText);
                    if (value) return { value, selector };
                }
                return { value: '', selector: null };
            };

            const pickLink = (root) => {
                const selectors = [
                    'a[data-qa="serp-item__title"]',
                    'a[href*="/vacancy/"]',
                ];
                for (const selector of selectors) {
                    const element = root.querySelector(selector);
                    const value = element?.href || '';
                    if (value) return { value, selector };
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
