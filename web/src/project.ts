// Credentials live in this document only. Switching projects tears down the entire React tree.
type Access = { name: string; token: string };
let access: Access | undefined;
export const projectName = () => access?.name;
export const storageKey = (key: string) =>
  access ? key + "." + access.name : key;
export class ProjectRequired extends Error {}

export async function projectFetch(
  path: string,
  init?: RequestInit,
  login = access,
) {
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin || !url.pathname.startsWith("/v1/"))
    throw Error("잘못된 API 주소입니다.");
  const headers = new Headers(init?.headers);
  if (login) {
    headers.set("X-Project", login.name);
    headers.set("Authorization", "Bearer " + login.token);
  }
  const response = await fetch(url, {
    signal: AbortSignal.timeout(12000),
    ...init,
    headers,
    redirect: "error",
    cache: "no-store",
  });
  if (response.status === 403 && !login && path === "/v1/workspace")
    throw new ProjectRequired();
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => null))?.detail ||
        "서버에 연결할 수 없습니다.",
    );
  if (
    login &&
    (response.headers.get("X-Project") !== login.name ||
      !response.headers.has("X-Project-Role"))
  )
    throw Error("프로젝트를 확인할 수 없습니다.");
  return response;
}

export async function openProject(name: string, token: string) {
  const next = { name, token };
  const data = await (await projectFetch("/v1/workspace", {}, next)).json();
  access = next;
  return data;
}
