<script setup>
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  PanelLeft,
  Database,
  Search,
  Upload,
  LockKeyhole,
  History,
  Table2,
  LogOut,
  ChevronRight,
  ShieldCheck,
  DatabaseBackup,
} from "@lucide/vue";
import { user, clear } from "../store";
import { api } from "../services/api";
import DatabaseSelector from "../components/DatabaseSelector.vue";
import DataGrid from "../components/DataGrid.vue";
import ImportBox from "../components/ImportBox.vue";
import ModalPanel from "../components/ModalPanel.vue";
const route = useRoute(),
  router = useRouter();
const snapshots = ref([]),
  history = ref([]),
  catalog = ref(),
  search = ref(""),
  panel = ref(""),
  jobId = ref("");
const busy = ref(true),
  error = ref(""),
  drawer = ref(),
  collapsed = ref(false);
const mobile = window.matchMedia("(max-width: 800px)");
const narrow = ref(mobile.matches);
const database = computed(() =>
  snapshots.value.find((d) => d.id === route.params.database),
);
const table = computed(() =>
  catalog.value?.tables.find((t) => t.id === route.params.table),
);
const tables = computed(() =>
  catalog.value?.tables.filter((t) =>
    t.name.toLowerCase().includes(search.value.toLowerCase()),
  ),
);
const recent = computed(() =>
  history.value.find((j) => !["failed", "ready"].includes(j.stage)),
);
function resize() {
  drawer.value?.close?.();
  narrow.value = mobile.matches;
}
function toggle() {
  if (narrow.value) drawer.value.showModal();
  else collapsed.value = !collapsed.value;
}
function report(id = "") {
  drawer.value?.close?.();
  jobId.value = id;
  panel.value = "import";
}
function open(id, tid = "") {
  drawer.value?.close?.();
  panel.value = "";
  router.push("/" + id + (tid ? "/" + tid : ""));
}
async function refresh() {
  [snapshots.value, history.value] = await Promise.all([
    api("/api/databases"),
    api("/api/imports"),
  ]);
}
let generation = 0;
const poll = setInterval(async () => {
  if (!recent.value || panel.value === "import") return;
  try {
    await refresh();
    if (!database.value && snapshots.value.length) await load();
  } catch (e) {
    error.value = e.message;
  }
}, 2000);
onUnmounted(() => clearInterval(poll));
async function load(initial = false) {
  const version = ++generation;
  busy.value = true;
  error.value = "";
  try {
    if (initial || !database.value) await refresh();
    if (version !== generation) return;
    if (initial && recent.value) report(recent.value.id);
    const id = database.value?.id || snapshots.value[0]?.id;
    if (!id) {
      catalog.value = null;
      return;
    }
    const data = await api("/api/databases/" + id + "/tables");
    if (version !== generation) return;
    catalog.value = data;
    search.value = "";
    if (!table.value || !database.value)
      await router.replace("/" + id + "/" + data.tables[0].id);
  } catch (e) {
    error.value = e.message;
  } finally {
    if (version === generation) busy.value = false;
  }
}
watch(
  () => route.params.database,
  () => load(),
);
watch(
  () => route.params.table,
  () => {
    if (!table.value && !busy.value) load();
  },
);
onMounted(() => {
  mobile.addEventListener("change", resize);
  load(true);
});
onUnmounted(() => mobile.removeEventListener("change", resize));
async function logout() {
  try {
    await api("/auth/logout", {});
    clear();
  } catch (e) {
    error.value = e.message;
  }
}
async function showHistory() {
  drawer.value?.close?.();
  try {
    await refresh();
    panel.value = "history";
    await nextTick();
  } catch (e) {
    error.value = e.message;
  }
}
function closed() {
  panel.value = "";
  refresh()
    .then(() => {
      if (!database.value && snapshots.value.length) load();
    })
    .catch((e) => (error.value = e.message));
}
</script>
<template>
  <div class="workspace">
    <component
      :is="narrow ? 'dialog' : 'aside'"
      v-show="narrow || !collapsed"
      ref="drawer"
      class="sidebar"
      aria-label="Database navigation"
      @click.self="narrow && drawer.close()"
    >
      <nav>
        <header>
          <strong class="brand"><img src="/mark.svg" alt="" />DBLens</strong
          ><button
            class="icon push"
            aria-label="Close navigation"
            @click="narrow ? drawer.close() : toggle()"
          >
            <PanelLeft />
          </button>
        </header>
        <div class="navbody">
          <button class="primary" @click="report()">
            <Upload />Import database
          </button>
          <small>Database</small>
          <DatabaseSelector
            :snapshots="snapshots"
            :selected="database"
            @select="open"
          />
          <small
            >Tables <span>{{ catalog?.tables.length || 0 }}</span></small
          >
          <div class="search">
            <Search /><input
              v-model="search"
              aria-label="Search tables"
              placeholder="Search tables"
              type="search"
            />
          </div>
          <div class="tables">
            <button
              v-for="t in tables"
              :key="t.id"
              :class="{ active: t === table }"
              @click="open(database.id, t.id)"
            >
              <Table2 /><span class="clip">{{ t.name }}</span
              ><span class="push">{{ t.count.toLocaleString() }}</span>
            </button>
            <p v-if="search && !tables?.length">No matching tables</p>
          </div>
        </div>
        <button class="history" @click="showHistory">
          <History />Import history<span v-if="recent" class="push accent"
            >{{ recent.progress }}%</span
          >
        </button>
        <footer>
          <span class="avatar">{{ user?.charAt(0).toUpperCase() }}</span><span
            class="clip"
            >{{ user }}</span
          ><button
            aria-label="Sign out"
            title="Sign out"
            class="push icon"
            @click="logout"
          >
            <LogOut />
          </button>
        </footer>
      </nav>
    </component>
    <main class="content">
      <header class="crumb">
        <button
          v-if="collapsed || narrow"
          class="icon"
          aria-label="Open navigation"
          @click="toggle"
        >
          <PanelLeft />
        </button>
        <template v-if="database"
          ><Database class="desktop" /><span class="clip desktop">{{
            database.name
          }}</span
          ><ChevronRight class="desktop" /><Table2 /><b class="clip">{{
            table?.name
          }}</b>
          <button
            class="verified push"
            title="View verification report"
            @click="report(database.id)"
          >
            <ShieldCheck />Verified
          </button>
        </template>
        <b v-else>Table viewer</b>
        <span class="line desktop" :class="{ push: !database }"
          ><LockKeyhole />Read only</span
        >
      </header>
      <div v-if="error" class="center">
        <p role="alert">{{ error }}</p>
        <button @click="load(true)">Retry</button>
      </div>
      <div v-else-if="busy" class="center">Loading database…</div>
      <DataGrid
        v-else-if="table"
        :key="table.id"
        :table="table"
        :objects="catalog.objects"
        :database="database.id"
      />
      <div v-else class="center empty">
        <DatabaseBackup />
        <h1>Import your first database</h1>
        <p>Choose a SQLite backup to verify and explore its tables.</p>
        <button class="primary" @click="report()">
          <Upload />Choose a backup
        </button>
      </div>
    </main>
    <ImportBox
      v-if="panel === 'import'"
      :job-id="jobId"
      @queued="report"
      @ready="refresh"
      @close="closed"
      @open="open"
    />
    <ModalPanel
      v-if="panel === 'history'"
      title="Import history"
      @close="panel = ''"
    >
      <p v-if="!history.length">No uploads yet.</p>
      <button
        v-for="j in history"
        :key="j.id"
        class="job"
        @click="report(j.id)"
      >
        <span class="clip"
          >{{ j.name }}<br />{{
            new Date(j.created * 1000).toLocaleString()
          }}</span
        ><span class="push">{{ j.stage }}</span
        ><ChevronRight />
      </button>
    </ModalPanel>
  </div>
</template>
