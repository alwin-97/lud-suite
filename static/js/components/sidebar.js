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

    function setExpandedLabel() {
        var collapsed = root.classList.contains('sidebar-collapsed');
        toggle.setAttribute('aria-expanded', String(!collapsed));
        toggle.setAttribute('aria-label', collapsed ? 'Expand sidebar' : 'Collapse sidebar');
    }

    function adaptSidebar() {
        root.classList.toggle('sidebar-collapsed', narrowViewport.matches || preferredCollapsed);
        setExpandedLabel();
    }

    adaptSidebar();
    narrowViewport.addEventListener('change', adaptSidebar);

    toggle.addEventListener('click', function () {
        var collapsed = root.classList.toggle('sidebar-collapsed');
        preferredCollapsed = collapsed;
        try {
            localStorage.setItem(STORAGE_KEY, collapsed ? 'collapsed' : 'expanded');
        } catch (e) {}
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
