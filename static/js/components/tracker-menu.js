(function () {
    function revealSession() {
        const session = document.getElementById(location.hash.slice(1));
        if (session?.matches('details.tracker-record')) session.open = true;
    }
    revealSession();
    window.addEventListener('hashchange', revealSession);
    const menu = document.querySelector('.tracker-score-menu');
    if (!menu) return;
    document.addEventListener('click', event => {
        if (!menu.contains(event.target) || event.target.closest('a')) menu.open = false;
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && menu.open) {
            menu.open = false;
            menu.querySelector('summary').focus();
        }
    });
})();
