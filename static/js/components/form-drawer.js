(function () {
    var drawer = document.getElementById('form-drawer');
    if (!drawer || !drawer.showModal) return;
    var uploadFallback = document.querySelector('[data-upload-fallback]');
    if (uploadFallback && window.location.hash !== '#add-resources') uploadFallback.remove();
    var content = drawer.querySelector('.form-drawer-content');
    var body = drawer.querySelector('.form-drawer-body');
    var headingTitle = drawer.querySelector('[data-drawer-heading-title]');
    var headingDetails = drawer.querySelector('[data-drawer-heading-details]');
    var headerToggle = drawer.querySelector('[data-toggle-drawer-header]');
    var error = drawer.querySelector('.form-drawer-error');
    var loader = drawer.querySelector('.form-drawer-loader');
    var close = drawer.querySelector('[data-close-drawer]');
    var resourcePrefix = drawer.dataset.resourcePrefix;
    var controller;
    var opener;
    var saving = false;
    var resourcesChanged = false;
    var discard = document.getElementById('discard-changes');
    var edited = false;

    function trackEdit(event) {
        var form = event.target.form;
        if (form && form.method === 'post' && event.target.name) edited = true;
    }
    content.addEventListener('input', trackEdit);
    content.addEventListener('change', trackEdit);

    async function canLeave() {
        if (!edited) return true;
        if (discard.open) return false;
        discard.returnValue = 'cancel';
        discard.showModal();
        await new Promise(function (resolve) {
            discard.addEventListener('close', resolve, {once: true});
        });
        return discard.returnValue === 'discard';
    }

    function minimizeHeader(minimized, persist) {
        drawer.classList.toggle('form-drawer--minimized', minimized);
        headerToggle.setAttribute('aria-expanded', String(!minimized));
        headerToggle.querySelector('[data-drawer-toggle-label]').textContent = minimized ? 'Maximize' : 'Minimize';
        if (persist) {
            try { localStorage.setItem('lud-drawer-heading-minimized', String(minimized)); } catch (err) {}
        }
    }

    var minimized = false;
    try { minimized = localStorage.getItem('lud-drawer-heading-minimized') === 'true'; } catch (err) {}
    minimizeHeader(minimized, false);
    headerToggle.addEventListener('click', function () {
        minimizeHeader(!drawer.classList.contains('form-drawer--minimized'), true);
    });

    function render(html) {
        var fragment = document.createElement('template');
        fragment.innerHTML = html;
        var heading = fragment.content.querySelector('[data-drawer-heading]');
        if (!heading) throw new Error('Unexpected form');
        var title = heading.querySelector('[data-drawer-title]');
        headingTitle.textContent = title ? title.textContent : 'Form';
        headingDetails.replaceChildren();
        heading.querySelectorAll('[data-drawer-header-detail]').forEach(function (item) {
            headingDetails.appendChild(item);
        });
        heading.remove();
        content.replaceChildren(fragment.content);
        initializeContent();
    }

    function initializeContent() {
        edited = !!content.querySelector('.field-error, .errorlist, [aria-invalid="true"]');
        drawer.setAttribute('aria-labelledby', 'form-drawer-title');
        body.scrollTop = 0;
        content.dispatchEvent(new CustomEvent('drawer:rendered', {bubbles: true}));
        if (content.querySelector('[data-resource-drawer-page]')) return;
        var actions = content.querySelector('.form-actions');
        if (actions) {
            var cancel = document.createElement('button');
            cancel.type = 'button';
            cancel.className = 'button button--secondary';
            cancel.textContent = 'Cancel';
            cancel.addEventListener('click', dismiss);
            actions.appendChild(cancel);
        }
        var field = content.querySelector('[aria-invalid="true"]:not([hidden])') ||
            content.querySelector('input:not([type="hidden"], [hidden], :disabled), select:not([hidden], :disabled), textarea:not(:disabled)');
        if (!field || (field.matches('[role=combobox]') && !field.hasAttribute('aria-invalid'))) field = headingTitle;
        field.focus({preventScroll: true});
    }

    function isResourceURL(url) {
        return url.origin === window.location.origin && (url.pathname === resourcePrefix || (
            url.pathname.startsWith(resourcePrefix) && /^(location|chapter|cohort)\/\d+\/$/.test(url.pathname.slice(resourcePrefix.length))
        ));
    }

    function showError(message) {
        body.scrollTop = 0;
        error.textContent = message || 'Unable to load or save. Please try again.';
        error.hidden = false;
        error.focus();
    }

    function goToAnchor(url) {
        if (!url.hash) return;
        var id;
        try { id = decodeURIComponent(url.hash.slice(1)); } catch (err) { return; }
        var target = Array.from(content.querySelectorAll('[id]')).find(function (item) { return item.id === id; });
        if (target) target.scrollIntoView({block: 'start'});
    }

    async function request(url, options) {
        var response = await fetch(url, Object.assign({headers: {'X-Form-Drawer': 'true'}, signal: controller.signal}, options));
        if (!response.ok || response.redirected) throw new Error('Unexpected response');
        return response;
    }

    async function load(url) {
        if (controller) controller.abort();
        controller = new AbortController();
        var current = controller;
        content.innerHTML = '';
        headingTitle.textContent = 'Loading…';
        headingDetails.replaceChildren();
        loader.hidden = false;
        content.setAttribute('aria-busy', 'true');
        drawer.setAttribute('aria-labelledby', 'form-drawer-loading-title');
        error.hidden = true;
        try {
            var response = await request(url);
            var html = await response.text();
            if (current !== controller) return;
            render(html);
            goToAnchor(url);
        } catch (err) {
            if (err.name !== 'AbortError' && current === controller) showError();
        } finally {
            if (current === controller) {
                loader.hidden = true;
                content.removeAttribute('aria-busy');
            }
        }
    }

    async function dismiss() {
        if (saving || !(await canLeave())) return;
        edited = false;
        if (controller) controller.abort();
        controller = null;
        loader.hidden = true;
        content.removeAttribute('aria-busy');
        drawer.close();
        content.replaceChildren();
        if (resourcesChanged) window.location.reload();
        else if (opener) opener.focus();
    }

    drawer.addEventListener('cancel', function (event) {
        event.preventDefault();
        dismiss();
    });
    close.addEventListener('click', dismiss);

    // Without JavaScript these remain ordinary expandable forms.
    document.querySelectorAll('details[data-inline-drawer]').forEach(function (details) {
        if (details.open) return; // A full-page POST returned validation errors.
        var summary = details.querySelector('summary');
        var button = document.createElement('button');
        button.type = 'button';
        button.className = summary.className;
        button.setAttribute('aria-haspopup', 'dialog');
        button.replaceChildren(...summary.childNodes);
        details.replaceWith(button);
        button.addEventListener('click', function () {
            opener = button;
            resourcesChanged = false;
            controller = new AbortController();
            error.hidden = true;
            headingTitle.textContent = details.dataset.title || button.textContent.trim();
            headingDetails.replaceChildren();
            content.replaceChildren(details.querySelector('.form-card, form').cloneNode(true));
            drawer.showModal();
            initializeContent();
        });
    });

    document.addEventListener('click', async function (event) {
        var link = event.target.closest('a[href]');
        if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.target === '_blank') return;
        var url = new URL(link.href);
        var inside = drawer.contains(link);
        var resourcePage = content.querySelector('[data-resource-drawer-page]');
        if (inside && link.getAttribute('href').startsWith('#')) {
            event.preventDefault();
            goToAnchor(url);
            return;
        }
        if (url.origin !== window.location.origin) return;
        if (!(link.hasAttribute('data-form-drawer') || (isResourceURL(url) && (link.hasAttribute('data-resource-drawer') || (inside && resourcePage))))) return;
        event.preventDefault();
        if (saving) return;
        if (drawer.open && !(await canLeave())) return;
        if (!drawer.open) {
            opener = link.closest('[popover]')?.parentElement.querySelector('[popovertarget]') || link;
            resourcesChanged = false;
            drawer.showModal();
        }
        await load(url);
    });

    drawer.addEventListener('submit', async function (event) {
        var form = event.target;
        if (!form.matches('form')) return;
        event.preventDefault();
        event.stopPropagation();
        if (saving) return;
        if (form.method.toLowerCase() === 'get') {
            if (!(await canLeave())) return;
            var url = new URL(form.action);
            url.search = new URLSearchParams(new FormData(form)).toString();
            await load(url);
            return;
        }
        saving = true;
        error.hidden = true;
        var submit = form.querySelector('[type="submit"]');
        var label = submit ? Array.from(submit.childNodes) : [];
        if (submit) {
            submit.disabled = true;
            submit.textContent = 'Saving…';
        }
        close.disabled = true;
        try {
            var response = await request(form.action, {method: 'POST', body: new FormData(form)});
            if ((response.headers.get('content-type') || '').includes('application/json')) {
                var result = await response.json();
                if (result.errors) {
                    showError(result.errors.join(' '));
                    return;
                }
                if (!result.saved) throw new Error('Save failed');
                edited = false;
                if (result.resource_url) {
                    resourcesChanged = true;
                    await load(new URL(result.resource_url, window.location.origin));
                } else window.location.reload();
            } else {
                render(await response.text());
                edited = true;
                var invalid = content.querySelector('[aria-invalid="true"], .errorlist');
                if (invalid) invalid.scrollIntoView({block: 'center'});
            }
        } catch (err) {
            if (err.name !== 'AbortError') showError();
        } finally {
            saving = false;
            if (submit) {
                submit.disabled = false;
                submit.replaceChildren(...label);
            }
            close.disabled = false;
        }
    });
})();
