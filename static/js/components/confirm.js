// Intercept before drawer handlers, then replay the original submitter exactly once.
(function () {
    const dialog = document.getElementById('confirm-dialog');
    let approvedForm = null;

    document.addEventListener('submit', function (event) {
        const form = event.target;
        const button = event.submitter;
        const message = button?.dataset.confirm || form.dataset.confirm;
        if (!message || form === approvedForm || event.defaultPrevented) return;
        if (!dialog?.showModal || !form.requestSubmit) {
            if (window.confirm(message)) return;
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }

        event.preventDefault();
        event.stopImmediatePropagation();
        if (dialog.open) return;
        dialog.querySelector('#confirm-message').textContent = message;
        dialog.querySelector('[value="confirm"]').textContent = button?.textContent.trim() || 'Confirm';
        dialog.returnValue = 'cancel';
        dialog.addEventListener('close', function () {
            if (dialog.returnValue !== 'confirm' || !form.isConnected) return;
            if (button && (button.form !== form || button.disabled)) return;
            approvedForm = form;
            try {
                if (button) form.requestSubmit(button);
                else form.requestSubmit();
            } finally {
                approvedForm = null;
            }
        }, {once: true});
        dialog.showModal();
    }, true);
})();
