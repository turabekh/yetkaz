<script setup lang="ts" generic="Row extends { id: string }">
export interface DataColumn {
  key: string
  label: string
  numeric?: boolean
}

defineProps<{ columns: readonly DataColumn[]; rows: readonly Row[]; selectedId?: string | null; stacked?: boolean }>()
const emit = defineEmits<{ rowClick: [row: Row] }>()
</script>

<template>
  <div class="data-table" :class="{ 'data-table--stacked': stacked }" data-test="data-table">
    <table class="data-table__table">
      <thead>
        <tr>
          <th
            v-for="column in columns"
            :key="column.key"
            scope="col"
            :class="{ 'data-table__num': column.numeric }"
          >
            {{ column.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="row in rows"
          :key="row.id"
          class="data-table__row"
          :class="{ 'data-table__row--selected': row.id === selectedId }"
          tabindex="0"
          data-test="data-row"
          @click="emit('rowClick', row)"
          @keydown.enter="emit('rowClick', row)"
        >
          <td v-for="column in columns" :key="column.key" :class="{ 'data-table__num': column.numeric }" :data-label="column.label">
            <slot :name="`cell-${column.key}`" :row="row" />
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.data-table {
  overflow: auto;
  max-height: 70vh;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.data-table__table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.data-table__table th {
  position: sticky;
  top: 0;
  z-index: 1;
  height: 44px;
  padding: 0 var(--space-3);
  background: var(--surface-2);
  color: var(--ink-2);
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
  border-bottom: 1px solid var(--line-strong);
}
.data-table__table td {
  height: 44px;
  padding: 0 var(--space-3);
  white-space: nowrap;
  border-bottom: 1px solid var(--line);
  color: var(--ink);
}
.data-table__row { cursor: pointer; }
.data-table__row:hover, .data-table__row:focus-visible { background: var(--surface-2); outline: none; }
.data-table__row--selected { background: var(--primary-tint); }
.data-table__num { text-align: right; font-variant-numeric: tabular-nums; }
@media (max-width: 599px) {
  .data-table--stacked { max-height: none; overflow: visible; }
  .data-table--stacked .data-table__table, .data-table--stacked tbody { display: block; }
  .data-table--stacked thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .data-table--stacked .data-table__row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2) var(--space-3); padding: var(--space-3); border-bottom: 1px solid var(--line); }
  .data-table--stacked .data-table__row:last-child { border-bottom: 0; }
  .data-table--stacked .data-table__table td { display: block; height: auto; min-width: 0; padding: 0; border: 0; white-space: normal; text-align: left; overflow-wrap: anywhere; }
  .data-table--stacked .data-table__table td::before { content: attr(data-label); display: block; font-size: var(--text-xs); color: var(--ink-2); }
  .data-table--stacked .data-table__table td:first-child { grid-column: 1 / -1; font-size: var(--text-md); font-weight: 700; }
  .data-table--stacked .data-table__table td:first-child::before { display: none; }
}
</style>
