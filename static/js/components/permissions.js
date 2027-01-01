(function () {
    const form = document.getElementById('permissions-matrix-form');
    const fields = Array.from(form.querySelectorAll('.perm-checkbox'));
    const status = document.getElementById('permission-changes');

    function update() {
        const changed = fields.filter(field => field.checked !== field.defaultChecked);
        status.textContent = changed.length ? changed.length + ' unsaved change' + (changed.length === 1 ? '' : 's') : '';
        fields.forEach(field => field.closest('td').classList.toggle('permission-changed', field.checked !== field.defaultChecked));
    }
    form.addEventListener('change', update);
    form.addEventListener('click', function (event) {
        const button = event.target.closest('button[data-role]');
        if (!button) return;
        button.closest('section').querySelectorAll('.perm-checkbox').forEach(function (field) {
            field.checked = button.classList.contains('check-all-btn');
        });
        update();
    });
    update();
})();
