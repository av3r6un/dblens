<script setup>
import { computed } from "vue";
import { Database } from "@lucide/vue";
import AppSelect from "./AppSelect.vue";

const props = defineProps({
  snapshots: { type: Array, required: true },
  selected: Object,
});
defineEmits(["select"]);
const date = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  year: "numeric",
});
const duplicate = computed(
  () =>
    props.selected &&
    props.snapshots.some(
      (item) =>
        item.name === props.selected.name && item.id !== props.selected.id,
    ),
);
</script>

<template>
  <AppSelect
    :options="snapshots"
    :model-value="selected?.id"
    :icon="Database"
    label="Select database"
    list-label="Databases"
    search-label="Search databases"
    empty-label="No snapshots"
    no-matches="No matching databases"
    @update:model-value="$emit('select', $event)"
  >
    <template #suffix="{ item }">
      <code v-if="duplicate">{{ item.id.slice(0, 6) }}</code>
    </template>
    <template #detail="{ item }">
      <small
        >{{ date.format(item.created * 1000) }} ·
        <code>{{ item.id.slice(0, 6) }}</code></small
      >
    </template>
  </AppSelect>
</template>

<style scoped>
code {
  color: var(--muted);
  font-size: 11px;
}
</style>
