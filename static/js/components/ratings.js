(function () {
    function initialize(root) {
        var fields = Array.from(root.querySelectorAll('.rating-scale[data-rating]'));
        if (!fields.length) return;
        var output = document.createElement('output');
        output.className = 'role-chip rating-average';
        fields[0].closest('form').querySelector('.form-actions').prepend(output);
        function update() {
            var scores = [];
            fields.forEach(function (field) {
                var hint = field.closest('.form-field').querySelector('.rating-hint');
                var choice = field.querySelector('input:checked');
                hint.textContent = choice ? JSON.parse(field.dataset.rating)[Number(choice.value) - 1] : '';
                if (choice) scores.push(Number(choice.value));
            });
            var total = scores.reduce(function (a, b) { return a + b; }, 0);
            output.textContent = 'Average ' + (scores.length ? (total / scores.length).toFixed(2) : '—') +
                ' / 5 · ' + scores.length + ' of ' + fields.length + ' rated';
        }
        fields.forEach(function (field) { field.addEventListener('change', update); });
        update();
    }
    initialize(document);
    document.addEventListener('drawer:rendered', function (event) { initialize(event.target); });
})();
