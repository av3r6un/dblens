import { clear, user } from "../store";
export async function api(url, body) {
  const init = { cache: "no-store", credentials: "same-origin" };
  if (body) {
    init.method = "POST";
    if (body instanceof FormData) init.body = body;
    else {
      init.body = JSON.stringify(body);
      init.headers = { "Content-Type": "application/json" };
    }
  }
  const response = await fetch(url, init);
  if (response.status === 401 && user.value) clear(true);
  const data = await response.json().catch(() => {
    throw new Error("Unexpected server response.");
  });
  if (!response.ok) throw new Error(data.error || "Request failed.");
  return data;
}
