import { createRouter, createWebHashHistory } from "vue-router";
import WorkspaceView from "../views/WorkspaceView.vue";
export default createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: "/:database?/:table?", component: WorkspaceView },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});
