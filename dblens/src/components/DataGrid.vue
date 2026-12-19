<script setup>
import { computed, ref, onMounted } from "vue";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Filter,
  RefreshCw,
  Table2,
  Columns3,
  KeyRound,
  X,
  Expand,
} from "@lucide/vue";
import { api } from "../services/api";
import { display, operators } from "../services/display";
import AppSelect from "./AppSelect.vue";
import ModalPanel from "./ModalPanel.vue";
const props = defineProps({ table: Object, objects: Array, database: String });
const schema = ref(false),
  loading = ref(true),
  error = ref(""),
  row = ref(),
  page = ref();
const size = ref(50),
  previous = ref([]),
  cursor = ref(""),
  sort = ref(""),
  dir = ref("asc");
const filter = ref(null),
  editing = ref(false),
  field = ref(""),
  op = ref("eq"),
  value = ref("");
const choices = computed(() => props.table.columns.filter((c) => c.comparable));
const selected = computed(() =>
  choices.value.find((c) => c.id === field.value),
);
const ops = {
  eq: "Equals",
  gt: "Greater than",
  lt: "Less than",
  contains: "Contains",
  null: "Is null",
};
const pageSizes = [25, 50, 100, 200].map((id) => ({
  id,
  name: id + " / page",
}));
const conditions = computed(() =>
  operators(selected.value).map((id) => ({ id, name: ops[id] })),
);

function changeSize(n) {
  size.value = n;
  load(true);
}
function changeField(id) {
  field.value = id;
  op.value = conditions.value[0].id;
}

function edit() {
  field.value = filter.value?.filter || choices.value[0].id;
  op.value = filter.value?.op ?? conditions.value[0].id;
  value.value = filter.value?.value || "";
  editing.value = true;
}
function apply(reset = false) {
  filter.value = reset
    ? null
    : {
        filter: field.value,
        op: op.value,
        value: op.value === "null" ? "" : value.value,
      };
  editing.value = false;
  load(true);
}
function order(col) {
  if (sort.value !== col.id) {
    sort.value = col.id;
    dir.value = "asc";
  } else if (dir.value === "asc") dir.value = "desc";
  else sort.value = "";
  load(true);
}
function move(forward) {
  if (forward) {
    previous.value.push(cursor.value);
    cursor.value = page.value.next;
  } else cursor.value = previous.value.pop();
  load();
}
let version = 0;
async function load(reset = false) {
  if (reset) {
    previous.value = [];
    cursor.value = "";
  }
  const request = ++version;
  const params = new URLSearchParams({ limit: size.value, ...filter.value });
  if (sort.value) {
    params.set("sort", sort.value);
    params.set("dir", dir.value);
  }
  if (cursor.value) params.set("cursor", cursor.value);
  loading.value = true;
  error.value = "";
  try {
    const result = await api(
      "/api/databases/" +
        props.database +
        "/tables/" +
        props.table.id +
        "/rows?" +
        params,
    );
    if (version === request) page.value = result;
  } catch (e) {
    if (version === request) error.value = e.message;
  } finally {
    if (version === request) loading.value = false;
  }
}
onMounted(load);
</script>
<template>
  <div class="toolbar">
    <button :class="{ tab: true, current: !schema }" @click="schema = false">
      <Table2 />Data
    </button>
    <button :class="{ tab: true, current: schema }" @click="schema = true">
      <Columns3 />Schema
    </button>
    <template v-if="!schema">
      <button
        class="push"
        :class="{ accent: filter }"
        :disabled="!choices.length"
        @click="edit"
      >
        <Filter />Filter{{ filter ? " · 1" : "" }}
      </button>
      <button
        v-if="filter"
        class="icon"
        aria-label="Clear filter"
        @click="apply(true)"
      >
        <X />
      </button>
      <button class="icon" aria-label="Reload rows" @click="load()">
        <RefreshCw />
      </button>
    </template>
  </div>
  <div v-if="schema" class="schema stack pad">
    <p v-if="table.physical && table.physical !== table.name">
      Stored as <code>{{ table.physical }}</code>
    </p>
    <p v-if="table.packed">
      This wide table uses packed rows. Original columns are shown below.
    </p>
    <h2>{{ table.columns.length }} columns</h2>
    <div v-for="c in table.columns" :key="c.id" class="definition">
      <b
        >{{ c.name
        }}<small v-if="!table.packed && c.physical && c.physical !== c.name">
          · stored as {{ c.physical }}</small
        ></b
      ><code>{{ c.declared || "Undeclared" }}</code
      ><span
        >{{ c.mapping }}{{ c.pk ? " · PK " + c.pk : ""
        }}{{ c.generated ? " · generated" : ""
        }}{{ c.required ? " · required" : "" }}</span
      >
    </div>
    <h2 v-if="table.foreignKeys.length">Foreign keys</h2>
    <code v-for="fk in table.foreignKeys" :key="fk.id + '-' + fk.seq"
      >{{ fk.from }} → {{ fk.table }}.{{ fk.to || "primary key" }}</code
    >
    <h2>Source definitions</h2>
    <pre>{{ table.sql }}</pre>
    <details
      v-for="o in objects.filter(
        (o) => o.table === table.name || o.kind === 'view',
      )"
      :key="o.kind + o.name"
    >
      <summary>{{ o.kind }} · {{ o.name }}</summary>
      <pre>{{ o.sql }}</pre>
    </details>
  </div>
  <template v-else>
    <div v-if="loading" class="center">Loading rows…</div>
    <div v-else-if="error" class="center">
      <p role="alert">{{ error }}</p>
      <button @click="load(true)">Retry</button>
    </div>
    <div v-else-if="page" class="grid" tabindex="0" aria-label="Table rows">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th
              v-for="c in table.columns"
              :key="c.id"
              :aria-sort="
                sort === c.id
                  ? dir === 'asc'
                    ? 'ascending'
                    : 'descending'
                  : 'none'
              "
            >
              <button
                :disabled="!c.sortable"
                :title="
                  c.sortable
                    ? 'Sort by ' + c.name
                    : 'Sorting unavailable for this column'
                "
                @click="order(c)"
              >
                <KeyRound v-if="c.pk" class="key" /><b class="clip">{{
                  c.name
                }}</b>
                <small>{{ c.declared || c.mapping }}</small>
                <component
                  :is="
                    sort === c.id
                      ? dir === 'asc'
                        ? ArrowUp
                        : ArrowDown
                      : ArrowUpDown
                  "
                  v-if="c.sortable"
                  class="push"
                  :class="{ accent: sort === c.id }"
                />
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in page.rows" :key="r.ordinal" @click="row = r">
            <td>
              <button :aria-label="'Inspect row ' + r.ordinal">
                {{ r.ordinal }}<Expand />
              </button>
            </td>
            <td v-for="(cell, i) in r.cells" :key="i" :class="cell.type">
              {{ display(cell) }}
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="!page.total" class="center">
        {{ filter ? "No matching rows" : "This table is empty" }}
      </div>
    </div>
    <footer v-if="page && !error" class="paging" :aria-busy="loading">
      <span
        >{{ page.total ? page.start + 1 : 0 }}–{{
          page.start + page.rows.length
        }}
        of {{ page.total.toLocaleString() }} rows</span
      >
      <AppSelect
        class="push"
        label="Rows per page"
        compact
        :model-value="size"
        :options="pageSizes"
        @update:model-value="changeSize"
      />
      <button
        class="icon"
        aria-label="Previous page"
        :disabled="loading || !previous.length"
        @click="move(false)"
      >
        <ChevronLeft />
      </button>
      <button
        class="icon"
        aria-label="Next page"
        :disabled="loading || !page.next"
        @click="move(true)"
      >
        <ChevronRight />
      </button>
    </footer>
  </template>
  <ModalPanel v-if="row" :title="'Row ' + row.ordinal" side @close="row = null">
    <div v-for="(c, i) in table.columns" :key="c.id" class="detail">
      <div class="line">
        <b>{{ c.name }}</b><small>{{ row.cells[i].type }}</small>
      </div>
      <pre>{{ display(row.cells[i]) }}</pre>
      <span v-if="row.cells[i].truncated">Preview truncated</span>
    </div>
  </ModalPanel>
  <ModalPanel v-if="editing" title="Filter rows" @close="editing = false">
    <form class="stack" @submit.prevent="apply()">
      <div class="filter-field">
        Column
        <AppSelect
          label="Column"
          search-label="Search columns"
          no-matches="No matching columns"
          :model-value="field"
          :options="choices"
          @update:model-value="changeField"
        />
      </div>
      <div class="filter-field">
        Condition
        <AppSelect label="Condition" v-model="op" :options="conditions" />
      </div>
      <label v-if="op !== 'null'"
        >Value<input
          v-model="value"
          maxlength="512"
          :required="selected.mapping !== 'text'"
      /></label>
      <button class="primary">Apply filter</button>
    </form>
  </ModalPanel>
</template>
