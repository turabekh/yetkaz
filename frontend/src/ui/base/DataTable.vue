<script setup lang="ts" generic="Row extends { id: string }">
export interface DataColumn {
  key: string
  label: string
  numeric?: boolean
}

defineProps<{ columns: readonly DataColumn[]; rows: readonly Row[]; selectedId?: string | null }>()
const emit = defineEmits<{ rowClick: [row: Row] }>()
</script>

<template>
  <div class="data-table" data-test="data-table">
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
          <td v-for="column in columns" :key="column.key" :class="{ 'data-table__num': column.numeric }">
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
</style>
