<script setup>
import { computed, nextTick, ref, useId, watch } from "vue";
import { Check, ChevronsUpDown, Search } from "@lucide/vue";

const props = defineProps({
  options: { type: Array, required: true },
  modelValue: [String, Number],
  label: { type: String, required: true },
  listLabel: String,
  searchLabel: String,
  emptyLabel: { type: String, default: "No options" },
  noMatches: { type: String, default: "No matching options" },
  icon: [Object, Function],
  compact: Boolean,
});
const emit = defineEmits(["update:modelValue"]);
const root = ref(null);
const trigger = ref(null);
const search = ref(null);
const list = ref(null);
const listId = useId();
const expanded = ref(false);
const query = ref("");
const highlighted = ref();
const position = ref({});
const selected = computed(() =>
  props.options.find((item) => item.id === props.modelValue),
);
const matches = computed(() => {
  const term = query.value.trim().toLowerCase();
  if (!term) return props.options;
  return props.options.filter(
    (item) =>
      item.name.toLowerCase().includes(term) ||
      String(item.id).toLowerCase().includes(term),
  );
});
const active = computed(
  () =>
    matches.value.find((item) => item.id === highlighted.value) ??
    matches.value[0],
);
const activeId = computed(() =>
  active.value ? listId + active.value.id : undefined,
);

// Keep the popup inside its owning dialog, but position it beyond scrollable content.
function place() {
  const rect = trigger.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const top = viewport?.offsetTop ?? 0;
  const bottom = top + (viewport?.height ?? window.innerHeight);
  const below = bottom - rect.bottom;
  const above = rect.top - top;
  const upward = below < 300 && above > below;
  const width = Math.max(132, rect.width + 8);
  position.value = {
    width: width + "px",
    left: Math.max(8, rect.right + 4 - width) + "px",
    maxHeight: Math.max(0, (upward ? above : below) - 13) + "px",
    ...(upward
      ? { bottom: window.innerHeight - rect.top + 5 + "px" }
      : { top: rect.bottom + 5 + "px" }),
  };
}

function close(restoreFocus = false) {
  expanded.value = false;
  if (restoreFocus) trigger.value.focus();
}

function escape(event) {
  if (!expanded.value) return;
  event.preventDefault();
  event.stopPropagation();
  close(true);
}

async function show(event) {
  query.value = "";
  highlighted.value = props.modelValue;
  place();
  expanded.value = true;
  await nextTick();
  // Avoid opening the soft keyboard on a touch selection.
  if (search.value && event.pointerType !== "touch") search.value.focus();
  else if (!search.value) list.value?.focus({ preventScroll: true });
  reveal();
}

function reveal() {
  if (activeId.value)
    document
      .getElementById(activeId.value)
      ?.scrollIntoView({ block: "nearest" });
}

function move(step) {
  const items = matches.value;
  if (!items.length) return;
  const index = items.indexOf(active.value);
  highlighted.value = items[(index + step + items.length) % items.length].id;
  nextTick(reveal);
}

function choose(item) {
  if (!item) return;
  close(true);
  if (item.id !== props.modelValue) emit("update:modelValue", item.id);
}

watch(query, (term) => {
  highlighted.value = term.trim() ? undefined : props.modelValue;
  nextTick(reveal);
});
watch(
  () => props.modelValue,
  () => close(),
);
watch(expanded, (open, _, onCleanup) => {
  if (!open) return;
  function dismiss(event) {
    if (!root.value.contains(event.target)) close();
  }
  const controller = new AbortController();
  const options = { signal: controller.signal, capture: true };
  document.addEventListener("pointerdown", dismiss, options);
  document.addEventListener("focusin", dismiss, options);
  window.addEventListener("resize", place, options);
  window.visualViewport?.addEventListener("resize", place, options);
  window.visualViewport?.addEventListener("scroll", place, options);
  root.value
    .closest("dialog")
    ?.addEventListener("scroll", place, { signal: controller.signal });
  onCleanup(() => controller.abort());
});
</script>

<template>
  <div ref="root" class="picker" :class="{ compact }" @keydown.esc="escape">
    <button
      ref="trigger"
      type="button"
      class="trigger"
      :disabled="!options.length"
      aria-haspopup="listbox"
      :aria-expanded="expanded"
      :aria-controls="expanded ? listId : undefined"
      :aria-label="selected ? label + ', ' + selected.name : label"
      :title="selected?.name"
      @click="expanded ? close() : show($event)"
      @keydown.down.prevent="show"
      @keydown.up.prevent="show"
    >
      <component :is="icon" v-if="icon" class="leading" />
      <span class="clip">{{
        selected?.name ?? (options.length ? label : emptyLabel)
      }}</span>
      <slot v-if="selected" name="suffix" :item="selected" />
      <ChevronsUpDown class="push" />
    </button>
    <div
      v-if="expanded"
      class="popover"
      :style="position"
      @keydown.down.prevent="move(1)"
      @keydown.up.prevent="move(-1)"
      @keydown.enter.prevent="choose(active)"
    >
      <div v-if="searchLabel" class="search">
        <Search />
        <input
          ref="search"
          v-model="query"
          role="combobox"
          :aria-label="searchLabel"
          aria-expanded="true"
          aria-autocomplete="list"
          :aria-controls="listId"
          :aria-activedescendant="activeId"
          :placeholder="searchLabel"
          autocomplete="off"
          spellcheck="false"
        />
      </div>
      <div
        ref="list"
        :id="listId"
        role="listbox"
        :aria-label="listLabel || label"
        class="options"
        :tabindex="searchLabel ? undefined : -1"
        :aria-activedescendant="searchLabel ? undefined : activeId"
        @keydown.space.prevent="choose(active)"
        @keydown.home.prevent="
          highlighted = matches[0]?.id;
          nextTick(reveal);
        "
        @keydown.end.prevent="
          highlighted = matches.at(-1)?.id;
          nextTick(reveal);
        "
      >
        <div
          v-for="item in matches"
          :id="listId + item.id"
          :key="item.id"
          role="option"
          :aria-selected="item.id === modelValue"
          :class="{ highlighted: item === active }"
          :title="item.name"
          @mousedown.prevent
          @click="choose(item)"
        >
          <component :is="icon" v-if="icon" class="leading" />
          <div class="label">
            <div class="clip">{{ item.name }}</div>
            <slot name="detail" :item="item" />
          </div>
          <Check v-if="item.id === modelValue" class="push accent" />
        </div>
      </div>
      <p v-if="!matches.length" role="status">{{ noMatches }}</p>
    </div>
  </div>
</template>

<style scoped>
.picker,
.label {
  min-width: 0;
}
.trigger {
  width: 100%;
  justify-content: flex-start;
}
.trigger svg,
.leading {
  color: var(--muted);
}
.trigger[aria-expanded="true"] {
  border-color: var(--mint);
}
.trigger:enabled .leading,
[aria-selected="true"] .leading {
  color: var(--mint);
}
.popover {
  position: fixed;
  z-index: 5;
  display: flex;
  flex-direction: column;
  padding: 5px;
  color: var(--ink);
  font-size: 13px;
  background: var(--surface);
  border: 1px solid #393c41;
  border-radius: 8px;
  box-shadow: 0 8px 24px #0007;
}
.search {
  margin-bottom: 5px;
}
.options {
  max-height: 275px;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.options:focus-visible {
  outline: none;
}
[role="option"] {
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 8px;
  min-height: 34px;
  border-radius: 5px;
}
[role="option"]:hover,
.highlighted {
  background: #292c30;
}
[aria-selected="true"] {
  background: #1d3730;
  color: #9af3d6;
}
.options:focus-visible .highlighted {
  outline: 1px solid var(--mint);
  outline-offset: -1px;
}
p {
  padding: 10px 8px;
  text-align: center;
}
.compact {
  flex: none;
}
.compact .trigger {
  height: 28px;
  font-size: 12px;
  gap: 6px;
  padding: 0 7px;
}
form .trigger {
  height: 39px;
}
@media (max-width: 800px) {
  .trigger,
  [role="option"] {
    min-height: 40px;
  }
  .compact .trigger {
    min-height: 34px;
  }
  .search input {
    height: 40px;
    font-size: 16px;
  }
}
</style>
