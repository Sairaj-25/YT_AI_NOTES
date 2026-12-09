/* ═══════════════════════════════════════════════════
   app.js — YT-AI-Note
   ═══════════════════════════════════════════════════ */

// marked v9+ removed setOptions() — use marked.use() for global configuration
marked.use({
    breaks: true,
    gfm: true,
});

/**
 * Sanitize rendered markdown HTML before inserting into the DOM.
 * Uses DOMPurify when available and falls back to strict DOM sanitization.
 */
function sanitizeHtml(dirtyHtml) {
    if (typeof DOMPurify !== 'undefined') {
        return DOMPurify.sanitize(dirtyHtml, {
            FORBID_TAGS: ['script', 'iframe', 'object', 'embed', 'svg', 'style', 'form'],
            FORBID_ATTR: ['onerror', 'onload', 'onclick', 'onmouseover', 'onfocus'],
        });
    }

    const parser = new DOMParser();
    const doc = parser.parseFromString(dirtyHtml, 'text/html');
    const blockedTags = new Set(['SCRIPT', 'IFRAME', 'OBJECT', 'EMBED', 'SVG', 'STYLE', 'LINK', 'META', 'BASE', 'FORM']);
    const urlAttrs = new Set(['href', 'src', 'xlink:href', 'action', 'formaction']);

    doc.body.querySelectorAll('*').forEach(function (el) {
        if (blockedTags.has(el.tagName)) {
            el.remove();
            return;
        }
        Array.from(el.attributes).forEach(function (attr) {
            const name = attr.name.toLowerCase();
            const val = attr.value.trim().toLowerCase();
            if (name.startsWith('on') || name === 'srcdoc') {
                el.removeAttribute(attr.name);
            } else if (urlAttrs.has(name) && /^(javascript|data|vbscript):/i.test(val)) {
                el.removeAttribute(attr.name);
            }
        });
    });

    return doc.body.innerHTML;
}

/**
 * Allow HTMX to display 4xx/5xx error messages in #resultContainer,
 * and redirect to /login if the session expired (401).
 */
document.body.addEventListener('htmx:beforeSwap', function (evt) {
    if (!evt.detail.target || evt.detail.target.id !== 'resultContainer') return;

    if (evt.detail.xhr.status === 401) {
        window.location.href = '/login';
        evt.detail.shouldSwap = false;
        return;
    }

    if (evt.detail.xhr.status >= 400) {
        evt.detail.shouldSwap = true;
        evt.detail.isError = false;
    }
});

/**
 * After HTMX swaps blog_result.html into #resultContainer:
 *  1. Read raw markdown from JSON <script> tag
 *  2. Parse with marked.js & sanitize → inject HTML into #blogContent
 *  3. Run highlight.js manually on code blocks
 *  4. Animate card in & scroll to result
 *  5. Set PDF date labels
 */
document.body.addEventListener('htmx:afterSwap', function (evt) {
    if (evt.detail.target.id !== 'resultContainer') return;

    const rawDataEl  = document.getElementById('rawMarkdownData');
    const rawEl      = document.getElementById('rawMarkdown');
    const contentDiv = document.getElementById('blogContent');
    const resultCard = document.getElementById('resultCard');

    if (!rawDataEl || !contentDiv || !resultCard) return;

    // ── Safely decode the JSON-encoded markdown ────────────
    let markdown = '';
    try {
        markdown = JSON.parse(rawDataEl.textContent);
    } catch (e) {
        console.error('Failed to parse rawMarkdownData JSON:', e);
        return;
    }

    // Populate hidden #rawMarkdown div for copy/PDF handlers
    if (rawEl) rawEl.textContent = markdown;

    // ── Render markdown → sanitized HTML ──────────────────
    contentDiv.innerHTML = sanitizeHtml(marked.parse(markdown));

    // ── Syntax highlight code blocks (manual, since highlight
    //    option no longer exists in marked v5+) ─────────────
    if (typeof hljs !== 'undefined') {
        contentDiv.querySelectorAll('pre code').forEach(function (block) {
            hljs.highlightElement(block);
        });
    }

    // ── Style chapter banner h2 ────────────────────────────
    styleChapterBanner(contentDiv);

    // ── Animate card in ────────────────────────────────────
    requestAnimationFrame(() => {
        requestAnimationFrame(() => {
            resultCard.classList.remove('opacity-0', 'translate-y-5');
            resultCard.classList.add('opacity-100', 'translate-y-0');
        });
    });

    // ── Scroll to result ───────────────────────────────────
    setTimeout(() => {
        resultCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 100);

    // ── PDF date stamps ────────────────────────────────────
    const now = new Date().toLocaleDateString('en-US', {
        year: 'numeric', month: 'long', day: 'numeric'
    });
    const pdfDate       = document.getElementById('pdfDate');
    const pdfFooterDate = document.getElementById('pdfFooterDate');
    if (pdfDate)       pdfDate.textContent       = now;
    if (pdfFooterDate) pdfFooterDate.textContent = now;
});


/* ── Chapter banner styler (DOM-safe, no innerHTML interpolation) ── */
function styleChapterBanner(container) {
    const h2 = container.querySelector('h2');
    if (!h2) return;

    const text = h2.textContent.trim();
    const match = text.match(/^(Chapter\s*[·•]\s*\d+)\s+([\s\S]+)$/i);
    if (match) {
        const label = match[1].trim();
        const title = match[2].replace(/\u00a0/g, ' ').trim();

        const labelSpan = document.createElement('span');
        labelSpan.style.fontWeight = '900';
        labelSpan.style.marginRight = '16px';
        labelSpan.style.whiteSpace = 'nowrap';
        labelSpan.textContent = label;

        const titleSpan = document.createElement('span');
        titleSpan.style.fontWeight = '600';
        titleSpan.textContent = title;

        h2.textContent = '';
        h2.appendChild(labelSpan);
        h2.appendChild(titleSpan);
    }
}


/* ── Copy handler ─────────────────────────────────────────── */
function handleCopy(btn) {
    const raw = document.getElementById('rawMarkdown');
    if (!raw) return;

    navigator.clipboard.writeText(raw.textContent.trim()).then(() => {
        btn.classList.add('!text-green-400', '!bg-green-500/10', '!border-green-500/30');
        const copyText = document.getElementById('copyText');
        const icon = btn.querySelector('i');
        if (copyText) copyText.textContent = 'Copied!';
        if (icon) icon.className = 'fa-solid fa-check';

        setTimeout(() => {
            btn.classList.remove('!text-green-400', '!bg-green-500/10', '!border-green-500/30');
            if (copyText) copyText.textContent = 'Copy';
            if (icon) icon.className = 'fa-regular fa-copy';
        }, 2000);
    });
}


/* ── PDF download handler ─────────────────────────────────── */
function handleDownloadPDF(btn) {
    const printArea = document.getElementById('pdf-print-area');
    const icon      = btn.querySelector('i');
    const label     = btn.querySelector('span');

    const blogContent = document.getElementById('blogContent');
    const pdfBody     = document.getElementById('pdfBody');
    if (blogContent && pdfBody) {
        pdfBody.innerHTML = sanitizeHtml(blogContent.innerHTML);
    }

    if (icon)  icon.className  = 'fa-solid fa-spinner fa-spin';
    if (label) label.textContent = 'Preparing…';
    if (printArea) printArea.style.display = 'block';

    setTimeout(() => {
        window.print();
        if (printArea) printArea.style.display = 'none';
        if (icon)  icon.className  = 'fa-solid fa-file-arrow-down';
        if (label) label.textContent = 'PDF';
    }, 350);
}


/* ── HTMX error handler ───────────────────────────────────── */
document.body.addEventListener('htmx:responseError', function (evt) {
    console.error('HTMX error:', evt.detail.xhr.responseText);
});
