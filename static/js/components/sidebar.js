// Sidebar collapse (persisted in localStorage 'lud-admin-sidebar') and group toggles.
(function () {
    var toggle = document.getElementById('sidebarToggle');
    if (!toggle) {
        return;
    }

    var root = document.documentElement;
    var STORAGE_KEY = 'lud-admin-sidebar';
    var narrowViewport = window.matchMedia('(max-width: 640px)');
    var preferredCollapsed = false;
    try { preferredCollapsed = localStorage.getItem(STORAGE_KEY) === 'collapsed'; } catch (e) {}

    var sidebar = document.getElementById('sidebar');
    var shell = sidebar.parentElement;
    var menu = document.getElementById('mobile-navigation');

    function setExpandedLabel() {
        var mobile = narrowViewport.matches;
        var expanded = mobile ? menu.open : !preferredCollapsed;
        toggle.setAttribute('aria-expanded', String(expanded));
        toggle.setAttribute('aria-label', mobile ? 'Open navigation' : expanded ? 'Collapse sidebar' : 'Expand sidebar');
        toggle.setAttribute('aria-controls', mobile ? menu.id : sidebar.id);
    }

    function adaptSidebar() {
        // Reuse the same links, group state and active section at every width.
        if (narrowViewport.matches) {
            menu.appendChild(sidebar);
            toggle.setAttribute('aria-haspopup', 'dialog');
        } else {
            if (menu.open) menu.close();
            shell.prepend(sidebar);
            toggle.removeAttribute('aria-haspopup');
        }
        root.classList.toggle('sidebar-collapsed', !narrowViewport.matches && preferredCollapsed);
        setExpandedLabel();
    }

    adaptSidebar();
    narrowViewport.addEventListener('change', adaptSidebar);
    menu.addEventListener('close', setExpandedLabel);
    menu.addEventListener('click', function (event) {
        if (event.target.closest('a')) menu.close();
        // Also support browsers without dialog closedby="any".
        if (event.target === menu && event.clientX > menu.getBoundingClientRect().right) menu.close();
    });

    toggle.addEventListener('click', function () {
        if (narrowViewport.matches) {
            menu.showModal();
        } else {
            preferredCollapsed = root.classList.toggle('sidebar-collapsed');
            try {
                localStorage.setItem(STORAGE_KEY, preferredCollapsed ? 'collapsed' : 'expanded');
            } catch (e) {}
        }
        setExpandedLabel();
    });

    // Highlight deep links within the member dashboard, including browser history.
    var links = Array.from(document.querySelectorAll('.sidebar-nav a')).filter(function (link) {
        return link.pathname === window.location.pathname;
    });
    if (links.some(function (link) { return link.hash; })) {
        function updateSection() {
            var selected = links.find(function (link) { return link.hash === location.hash; })
                || links.find(function (link) { return !link.hash; });
            links.forEach(function (link) {
                link.classList.toggle('active', link === selected);
                if (link === selected) link.setAttribute('aria-current', link.hash ? 'location' : 'page');
                else link.removeAttribute('aria-current');
            });
            var group = selected && selected.closest('.sidebar-group');
            if (group) group.querySelector('.sidebar-group-link').classList.add('active');
        }
        updateSection();
        window.addEventListener('hashchange', updateSection);
    }

    document.querySelectorAll('.sidebar-group-toggle').forEach(function (groupToggle) {
        groupToggle.addEventListener('click', function () {
            var group = groupToggle.closest('.sidebar-group');
            if (!group) {
                return;
            }
            var open = group.classList.toggle('open');
            groupToggle.setAttribute('aria-expanded', String(open));
        });
    });
})();
