// Drawer links stay on this page, so dismiss their popover when selected.
document.getElementById('cohorts-table').addEventListener('click', function (event) {
    const link = event.target.closest('.cohort-options a');
    if (link) link.closest('.cohort-options').hidePopover();
});
