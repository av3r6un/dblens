<script setup>
import { ref, onMounted, onBeforeUnmount } from "vue";
import { X } from "@lucide/vue";
defineProps({ title: String, side: Boolean });
defineEmits(["close"]);
const dialog = ref();
onMounted(() => dialog.value.showModal());
onBeforeUnmount(() => dialog.value.close());
</script>
<template>
  <dialog
    ref="dialog"
    :class="{ side }"
    :aria-label="title"
    @cancel.prevent="$emit('close')"
    @click.self="$emit('close')"
  >
    <section>
      <header>
        <h2>{{ title }}</h2>
        <button class="icon" aria-label="Close" @click="$emit('close')">
          <X />
        </button>
      </header>
      <div class="stack pad"><slot /></div>
    </section>
  </dialog>
</template>
