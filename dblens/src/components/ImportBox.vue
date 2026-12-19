<script setup>
import { ref, onUnmounted, watch } from "vue";
import { UploadCloud, CheckCircle2, File, ArrowRight } from "@lucide/vue";
import ModalPanel from "./ModalPanel.vue";
import { api } from "../services/api";
import { uploadLimit } from "../store";
const props = defineProps({ jobId: String });
const emit = defineEmits(["close", "ready", "open", "queued"]);
const file = ref(),
  job = ref(),
  busy = ref(false),
  error = ref(""),
  over = ref(false);
let timer,
  disposed = false;
onUnmounted(() => {
  disposed = true;
  clearTimeout(timer);
});
async function status(id) {
  try {
    const result = await api("/api/imports/" + id);
    if (disposed) return;
    job.value = result;
    if (result.stage === "ready") emit("ready");
    else if (result.stage !== "failed")
      timer = setTimeout(() => status(id), 650);
  } catch (e) {
    error.value = e.message;
  }
}
watch(
  () => props.jobId,
  (id) => {
    if (id) status(id);
  },
  { immediate: true },
);
async function submit() {
  busy.value = true;
  error.value = "";
  try {
    const form = new FormData();
    form.append("file", file.value);
    const { id } = await api("/api/imports", form);
    emit("queued", id);
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <ModalPanel
    :title="jobId ? 'Import report' : 'Import database'"
    @close="$emit('close')"
  >
    <p v-if="error" role="alert">{{ error }}</p>
    <template v-if="!jobId">
      <label
        class="drop"
        :class="{ over }"
        @dragover.prevent="over = true"
        @dragleave="over = false"
        @drop.prevent="
          over = false;
          file = $event.dataTransfer.files[0];
        "
      >
        <File v-if="file" /><UploadCloud v-else /><b>{{
          file?.name || "Choose a SQLite file"
        }}</b>
        <span>{{
          file
            ? file.size.toLocaleString() + " bytes"
            : `or drop a backup here · Up to ${uploadLimit / 1024 ** 2} MiB`
        }}</span>
        <input
          type="file"
          aria-label="SQLite file"
          @change="file = $event.target.files[0]"
        />
      </label>
      <p v-if="file?.size > uploadLimit" role="alert">
        This file exceeds the {{ uploadLimit / 1024 ** 2 }} MiB limit.
      </p>
      <p>
        Use a standalone SQLite backup. Copying a live database file alone can
        omit committed changes in the WAL. Missing sidecars can’t always be
        detected.
      </p>
      <button
        class="primary"
        :disabled="!file || busy || file.size > uploadLimit"
        @click="submit"
      >
        {{ busy ? "Uploading…" : "Import snapshot" }}<ArrowRight />
      </button>
    </template>
    <template v-else-if="job">
      <b>{{ job.name }}</b>
      <div class="line" role="status">
        <CheckCircle2 v-if="job.stage === 'ready'" class="accent" />{{
          job.stage === "ready" ? "Verified" : job.stage
        }}
        <span class="push">{{ job.progress }}%</span>
      </div>
      <progress :value="job.progress" max="100" />
      <p v-if="job.error" role="alert">{{ job.error }}</p>
      <template v-if="job.storage"
        ><small>Stored database</small><code>{{ job.storage }}</code></template
      >
      <small>File SHA-256</small><code>{{ job.sha256 }}</code>
      <details v-for="item in job.report" :key="item.name">
        <summary>
          {{ item.name }} · {{ item.count.toLocaleString() }} rows verified
        </summary>
        <code>{{ item.digest }}</code>
      </details>
      <button
        v-if="job.stage === 'ready'"
        class="primary"
        @click="$emit('open', job.id)"
      >
        Browse database<ArrowRight />
      </button>
    </template>
    <p v-else-if="!error">Loading report…</p>
  </ModalPanel>
</template>
