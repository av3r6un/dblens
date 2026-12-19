<script setup>
import { ref } from "vue";
import { ArrowRight } from "@lucide/vue";
import { api } from "../services/api";
import { setSession, expired } from "../store";
const username = ref(""),
  password = ref(""),
  error = ref(""),
  busy = ref(false);
async function login() {
  busy.value = true;
  try {
    setSession(
      await api("/auth/login", {
        username: username.value,
        password: password.value,
      }),
    );
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
    password.value = "";
  }
}
</script>
<template>
  <main class="center">
    <form class="login stack" @submit.prevent="login">
      <strong class="brand"><img src="/mark.svg" alt="" />DBLens</strong>
      <div>
        <h1>Sign in</h1>
        <p>Browse your verified database snapshots.</p>
      </div>
      <label
        >Username<input
          v-model.trim="username"
          required
          autofocus
          autocomplete="username"
      /></label>
      <label
        >Password<input
          v-model="password"
          type="password"
          required
          autocomplete="current-password"
      /></label>
      <span v-if="error || expired" role="alert">{{
        error || "Your session expired. Sign in again."
      }}</span>
      <button class="primary" :disabled="busy">
        {{ busy ? "Signing in…" : "Sign in" }}<ArrowRight />
      </button>
    </form>
  </main>
</template>
