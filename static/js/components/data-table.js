// DataTables for every table.data-table: search, page size, paging, and the
// optional Filters panel (components/table_filters.html) bound via data-filter-table.
(function () {
    document.querySelectorAll('table.data-table').forEach(function (table) {
        var headings = Array.from(table.tHead.rows[0].cells, function (cell) {
            return cell.textContent.trim();
        });
        // Supply labels before pagination detaches rows. Keep cards usable if the CDN is offline.
        if (table.id !== 'cohorts-table') {
            table.classList.add('record-table');
            Array.from(table.tBodies[0].rows).forEach(function (row) {
                Array.from(row.cells).forEach(function (cell, i) {
                    if (i && i < headings.length - 2) cell.dataset.label = headings[i];
                });
            });
        }
        if (!window.DataTable) {
            if (!table.tBodies[0].rows.length) {
                var empty = table.tBodies[0].insertRow().insertCell();
                empty.colSpan = headings.length;
                empty.textContent = table.dataset.emptyMessage;
            }
            return;
        }
        // Scope searches to this history entry, including Back and drawer reloads.
        var key = 'directory:' + table.id;
        var saved = history.state?.[key] || {};
        var fields = [];
        var dataTable = new DataTable(table, {
            search: {search: saved.search || ''},
            pageLength: saved.length || 10,
            lengthMenu: [10, 25, 50, 100],
            autoWidth: false,
            order: saved.order || [],
            columnDefs: [
                { targets: 'actions-column', orderable: false, searchable: false }
            ],
            language: {
                search: '',
                searchPlaceholder: 'Search…',
                lengthMenu: '_MENU_ per page',
                emptyTable: table.dataset.emptyMessage || 'No records yet.',
                zeroRecords: 'No matching records found.'
            }
        });

        var wrapper = dataTable.table().container();
        wrapper.querySelector('.dt-search input').setAttribute('aria-label', 'Search records');

        // The header is hidden in the compact layout. Retain its sort options.
        var sort = document.createElement('select');
        sort.className = 'record-sort';
        sort.setAttribute('aria-label', 'Sort records');
        sort.add(new Option('Default order', ''));
        headings.forEach(function (heading, index) {
            if (table.tHead.rows[0].cells[index].classList.contains('actions-column')) return;
            sort.add(new Option(heading + ' ↑', index + ':asc'));
            sort.add(new Option(heading + ' ↓', index + ':desc'));
        });
        sort.addEventListener('change', function () {
            var parts = sort.value.split(':');
            dataTable.order(sort.value ? [[Number(parts[0]), parts[1]]] : []).draw();
        });
        function syncSort() {
            var first = dataTable.order()[0];
            sort.value = first ? first[0] + ':' + first[1] : '';
        }
        syncSort();
        dataTable.on('order', syncSort);
        wrapper.querySelector('.dt-length').appendChild(sort);

        function restorePage() {
            var last = dataTable.page.info().pages - 1;
            if (saved.page && last > 0) dataTable.page(Math.min(saved.page, last)).draw('page');
        }
        dataTable.on('draw', function () {
            var state = Object.assign({}, history.state);
            state[key] = {
                search: dataTable.search(), length: dataTable.page.len(), page: dataTable.page(),
                order: dataTable.order().map(function (pair) { return [pair[0], pair[1]]; }),
                filters: fields.map(function (field) { return Array.from(field.selected); })
            };
            try { history.replaceState(state, ''); } catch (err) { /* History unavailable. */ }
        });

        var filters = Array.from(document.querySelectorAll('[data-filter-table]')).find(function (control) {
            return control.dataset.filterTable === table.id;
        });
        if (!filters) {
            restorePage();
            return;
        }

        var groups = filters.querySelector('.table-filter-groups');
        var clear = filters.querySelector('[data-filter-clear]');
        var label = filters.querySelector('[data-filter-label]');
        var result = filters.querySelector('.table-filter-result');
        fields = filters.dataset.filterFields.split(',').map(function (name, index) {
            var attribute = 'data-filter-' + name.toLowerCase();
            var rows = new Map();
            var options = new Set();
            dataTable.rows().every(function () {
                var row = this.node();
                var values = [];
                if (row.hasAttribute(attribute)) {
                    values.push(row.getAttribute(attribute));
                }
                row.querySelectorAll('[' + attribute + ']').forEach(function (item) {
                    values.push(item.getAttribute(attribute));
                });
                rows.set(this.index(), values);
                values.forEach(function (value) { options.add(value); });
            });

            var fieldset = document.createElement('fieldset');
            var legend = document.createElement('legend');
            legend.textContent = name;
            fieldset.appendChild(legend);
            var choices = document.createElement('div');
            choices.className = 'table-filter-options';
            fieldset.appendChild(choices);
            Array.from(options).sort(function (a, b) { return a.localeCompare(b); }).forEach(function (value) {
                var option = document.createElement('label');
                var checkbox = document.createElement('input');
                checkbox.type = 'checkbox';
                checkbox.value = value;
                checkbox.checked = saved.filters?.[index]?.includes(value) || false;
                option.appendChild(checkbox);
                option.appendChild(document.createTextNode(value));
                choices.appendChild(option);
            });
            if (!options.size) {
                var empty = document.createElement('p');
                empty.textContent = 'No options available.';
                choices.appendChild(empty);
            }
            groups.appendChild(fieldset);
            return { fieldset: fieldset, rows: rows, selected: new Set() };
        });

        dataTable.search.fixed('page-filters', function (search, data, index) {
            return fields.every(function (field) {
                return !field.selected.size || (field.rows.get(index) || []).some(function (value) {
                    return field.selected.has(value);
                });
            });
        });

        function updateResult() {
            var info = dataTable.page.info();
            result.textContent = info.recordsDisplay + ' of ' + info.recordsTotal + ' records match.';
        }

        function applyFilters() {
            var count = 0;
            fields.forEach(function (field) {
                field.selected = new Set(Array.from(field.fieldset.querySelectorAll('input:checked')).map(function (input) {
                    return input.value;
                }));
                count += field.selected.size;
            });
            label.textContent = count ? 'Filters (' + count + ')' : 'Filters';
            clear.disabled = count === 0;
            dataTable.draw();
        }

        filters.addEventListener('change', applyFilters);
        clear.addEventListener('click', function () {
            filters.querySelectorAll('input:checked').forEach(function (input) { input.checked = false; });
            applyFilters();
        });
        document.addEventListener('click', function (event) {
            if (!filters.contains(event.target)) {
                filters.open = false;
            }
        });
        filters.addEventListener('keydown', function (event) {
            if (event.key === 'Escape') {
                filters.open = false;
                filters.querySelector('summary').focus();
            }
        });
        dataTable.on('draw', updateResult);
        if (saved.filters) applyFilters();
        restorePage();
        updateResult();
        filters.hidden = false;
    });
})();
