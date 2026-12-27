// Location -> cohort role picker (components/forms/assignment_picker.html).
// All checkboxes stay in the form; only the chosen location's group is shown.
(function () {
    function initialize(picker) {
        var location = picker.querySelector('[data-picker-location]');
        if (!location) { return; }

        var groups = Array.from(picker.querySelectorAll('[data-picker-group]'));
        var summary = picker.querySelector('.assignment-summary');
        var summaryList = picker.querySelector('[data-picker-summary-list]');

        function showGroup() {
            groups.forEach(function (group) { group.hidden = group.dataset.pickerGroup !== location.value; });
        }

        function updateSummary() {
            summaryList.textContent = '';
            picker.querySelectorAll('input[data-picker-summary]:checked').forEach(function (input) {
                var item = document.createElement('li');
                item.textContent = input.dataset.pickerSummary;
                summaryList.appendChild(item);
            });
            summary.hidden = !summaryList.children.length;
        }

        var first = picker.querySelector('input[data-picker-summary]:checked');
        location.hidden = false;
        if (first) location.value = first.closest('[data-picker-group]').dataset.pickerGroup;
        showGroup();
        updateSummary();

        location.addEventListener('change', showGroup);
        picker.addEventListener('change', function (event) {
            if (event.target.matches('input[data-picker-summary]')) { updateSummary(); }
        });
    }

    document.querySelectorAll('[data-assignment-picker]').forEach(initialize);
    document.addEventListener('drawer:rendered', function (event) {
        event.target.querySelectorAll('[data-assignment-picker]').forEach(initialize);
    });
})();
