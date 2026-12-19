<script setup>
import { ref, watch } from "vue";
import { WifiOff } from "@lucide/vue";
import { useRouter } from "vue-router";
import { api } from "./services/api";
import { online, user, clear, setSession } from "./store";
import LoginView from "./views/LoginView.vue";
const router = useRouter();
const loading = ref(true);
const problem = ref("");
async function restore() {
  if (!online.value) return;
  try {
    const before = user.value;
    const identity = await api("/auth/me");
    if (before !== user.value) return;
    if (online.value) setSession(identity);
    problem.value = "";
  } catch (e) {
    problem.value = e.message === "Sign in to continue." ? "" : e.message;
  } finally {
    loading.value = false;
  }
}
watch(user, (name) => {
  if (!name) router.replace("/");
});
window.addEventListener("offline", () => {
  online.value = false;
  clear();
});
window.addEventListener("online", () => {
  online.value = true;
  loading.value = true;
  restore();
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted) location.reload();
});
window.addEventListener("pagehide", () => clear());
setInterval(() => {
  if (user.value) restore();
}, 30000);
restore();
</script>
<template>
  <div v-if="!online" class="center">
    <WifiOff />
    <h1>You’re offline</h1>
    <p>Reconnect to view your databases.</p>
  </div>
  <div v-else-if="loading" class="center">Restoring session…</div>
  <div v-else-if="problem" class="center">
    <p role="alert">{{ problem }}</p>
    <button @click="restore">Retry</button>
  </div>
  <RouterView v-else-if="user" :key="user" />
  <LoginView v-else />
</template>
