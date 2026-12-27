(function () {
    function initialize(root) {
        root.querySelectorAll('[data-flash-message]').forEach(function (toast) {
            const stack = toast.parentElement;
            function dismiss() {
                clearTimeout(timer);
                toast.remove();
                if (!stack.childElementCount) stack.remove();
            }
            const timer = setTimeout(dismiss, 10000);
            toast.querySelector('[data-dismiss-message]').addEventListener('click', dismiss);
        });
    }

    initialize(document);
    document.addEventListener('drawer:rendered', event => initialize(event.target));
})();
