import { ref } from "vue";
export const user = ref(null);
export const uploadLimit = ref(0);
export const online = ref(navigator.onLine);
export const expired = ref(false);
export function setSession(identity) {
  user.value = identity.username;
  uploadLimit.value = identity.uploadLimit;
  expired.value = false;
}
export function clear(timeout = false) {
  expired.value = timeout;
  user.value = null;
  uploadLimit.value = 0;
}
