(function () {
    const button = document.querySelector('.password-toggle');
    const input = document.getElementById('password');
    if (!button || !input) return;

    button.hidden = false;
    button.addEventListener('click', function () {
        const show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
        button.querySelector('i').className = show ? 'fi fi-rr-eye-off' : 'fi fi-rr-eye';
    });
})();
