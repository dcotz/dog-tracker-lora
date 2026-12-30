// One feed per dashboard. The caller owns the DOM and refreshes its access
// controls. Only reads reconnect automatically, never a submitted command.
export function createFeed({ onSnapshot, onDisconnect, refreshAccess, loginRequired, showLogin }) {
  let socket, receivedAt;
  const isOpen = () => socket?.readyState === WebSocket.OPEN;
  const isLive = () => isOpen() && performance.now() - receivedAt < 20000;

  function checkHeartbeat() {
    // Allow two server heartbeat intervals before using the normal close path.
    if (isOpen() && !isLive()) socket.close();
  }

  async function login(token) {
    const response = await fetch("/api/login", { method: "POST", body: token });
    return response.ok;
  }

  async function api(path,method = "GET",body) {
    const response = await fetch("/api"+path,{method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    if (response.status === 401 && !loginRequired()) showLogin();
    if (response.status === 403 && path !== "/access") refreshAccess().catch(() => {});
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      const fallback = response.status === 422 ? "Invalid input. Check the supplied values."
        : response.status >= 500 ? "Server error. Check the dashboard service."
        : "Check access and input values";
      const failure = new Error(typeof error.detail === "string" ? error.detail : fallback);
      failure.status = response.status;
      throw failure;
    }
    return response.json();
  }

  function update(data) {
    receivedAt = performance.now();
    onSnapshot(data, receivedAt);
  }

  async function connect() {
    try {
      update(await api("/state"));
      await refreshAccess();
      socket = new WebSocket("ws://" + location.host + "/live");
      socket.onmessage = event => update(JSON.parse(event.data));
      socket.onclose = () => {
        onDisconnect();
        setTimeout(connect, 2500);
      };
    } catch {
      if (!loginRequired()) setTimeout(connect, 2500);
    }
  }

  return { api, login, connect, checkHeartbeat, isOpen, isLive };
}
