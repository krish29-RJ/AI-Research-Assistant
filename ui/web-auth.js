/* Private web login, CSRF headers and long-running research polling. */
(() => {
  const nativeFetch = window.fetch.bind(window);
  const unsafeMethods = new Set(["POST", "PUT", "PATCH", "DELETE"]);
  let overlay;
  let errorNode;
  let loginForm;
  let loginButton;
  let loginInProgress = false;

  function cookie(name) {
    const prefix = name + "=";
    const entry = document.cookie.split("; ").find(item => item.startsWith(prefix));
    return entry ? decodeURIComponent(entry.slice(prefix.length)) : "";
  }

  function ensureLoginUi() {
    if (overlay) return;
    const style = document.createElement("style");
    style.textContent = [
      ".private-web-login{position:fixed;inset:0;z-index:99999;display:none;align-items:center;justify-content:center;padding:24px;background:rgba(8,15,30,.82);backdrop-filter:blur(12px)}",
      ".private-web-login.is-visible{display:flex}",
      ".private-web-login-card{width:min(100%,420px);padding:30px;border-radius:20px;background:#fff;color:#172033;box-shadow:0 24px 80px rgba(0,0,0,.35);font-family:Inter,system-ui,sans-serif}",
      ".private-web-login-card h1{margin:0 0 8px;font-size:1.55rem}",
      ".private-web-login-card p{margin:0 0 22px;color:#5b6474;line-height:1.5}",
      ".private-web-login-card label{display:block;margin:14px 0 6px;font-weight:600;font-size:.9rem}",
      ".private-web-login-card input{box-sizing:border-box;width:100%;padding:12px 13px;border:1px solid #cbd5e1;border-radius:9px;font:inherit}",
      ".private-web-login-card button{width:100%;margin-top:20px;padding:12px 16px;border:0;border-radius:9px;background:#2449a5;color:#fff;font-weight:700;font:inherit;cursor:pointer}",
      ".private-web-login-card button:disabled{opacity:.65;cursor:wait}",
      ".private-web-login-error{min-height:1.3em;margin-top:12px;color:#b42318;font-size:.9rem}",
      ".private-web-logout{margin-left:10px;padding:8px 12px;border:1px solid #cbd5e1;border-radius:8px;background:transparent;color:inherit;cursor:pointer}",
      "#page-settings,[data-page-link='settings']{display:none!important}"
    ].join("");
    document.head.appendChild(style);

    overlay = document.createElement("div");
    overlay.id = "privateWebLogin";
    overlay.className = "private-web-login";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-labelledby", "privateWebLoginTitle");
    overlay.innerHTML = [
      "\"section class=\"private-web-login-card\">",
      "\"h1 id=\"privateWebLoginTitle\">Sign in to your research workspace",
      "\"p>This is a private, single-owner workspace. Sign in to access your research history and uploaded PDFs.",
      "\"form id=\"privateWebLoginForm\" autocomplete=\"on\">",
      "\"label for=\"privateWebUsername\">Username",
      "\"input id=\"privateWebUsername\" name=\"username\" autocomplete=\"username\" required maxlength=\"120\">",
      "\"label for=\"privateWebPassword\">Password",
      "\"input id=\"privateWebPassword\" name=\"password\" type=\"password\" autocomplete=\"current-password\" required maxlength=\"1024\">",
      "\"button id=\"privateWebLoginButton\" type=\"submit\">Sign in",
      "\"div id=\"privateWebLoginError\" class=\"private-web-login-error\" role=\"alert\" aria-live=\"polite\">",
      "\"/form>/section>"
    ].join("");
    document.body.appendChild(overlay);

    errorNode = document.getElementById("privateWebLoginError");
    loginForm = document.getElementById("privateWebLoginForm");
    loginButton = document.getElementById("privateWebLoginButton");
    loginForm.addEventListener("submit", submitLogin);

    const header = document.querySelector("header");
    if (header) {
      const logout = document.createElement("button");
      logout.type = "button";
      logout.className = "private-web-logout";
      logout.textContent = "Sign out";
      logout.addEventListener("click", async () => {
        logout.disabled = true;
        try {
          await nativeFetch("/api/auth/logout", {
            method: "POST",
            credentials: "same-origin",
            headers: { "X-CSRF-Token": cookie("ara_csrf") }
          });
        } finally {
          window.location.reload();
        }
      });
      header.appendChild(logout);
    }

    enhanceWebCopy();
  }

  function enhanceWebCopy() {
    const footer = document.querySelector(".sidebar-footer");
    if (footer) footer.innerHTML = "Private research workspace Stored on this server";

    const eyebrow = document.querySelector(".workspace-eyebrow");
    if (eyebrow) eyebrow.textContent = "Private web workspace";

    const privacy = document.querySelector(".privacy-chip");
    if (privacy) {
      privacy.textContent = "Uploaded PDFs and research history are stored in this private server workspace.";
    }

    const intro = document.querySelector("#page-research .workspace-intro p");
    if (intro) {
      intro.textContent = "Research academic literature, analyze PDFs stored in your private workspace, and create source-linked reports.";
    }

    const modeDescriptions = document.querySelectorAll(".mode-card-desc");
    if (modeDescriptions.length >= 3) {
      modeDescriptions[0].textContent = "Search academic literature through arXiv and Crossref.";
      modeDescriptions[1].textContent = "Analyze PDFs uploaded to your private server library, with page-specific citations.";
      modeDescriptions[2].textContent = "Private server PDF evidence plus academic search after your approval.";
    }

    const aboutCards = document.querySelectorAll("#page-about .card p");
    aboutCards.forEach(node => {
      if (/PDF files stay on this device|local PDFs|on this computer/i.test(node.textContent)) {
        node.textContent = "Uploaded PDFs, research history and generated reports are stored on the hosting server in the private application data directory. Hybrid mode sends only the approved research query and short document-derived topic to arXiv and Crossref; the complete PDF is not sent to those academic providers.";
      }
    });

    const uploadLabel = document.querySelector("label[for=\"pdfFileInput\"]");
    if (uploadLabel) uploadLabel.textContent = "Upload Research PDF to your private workspace";

    const uploadStatus = document.getElementById("uploadStatusText");
    if (uploadStatus) uploadStatus.textContent = "Select a PDF to upload it to your private server library";

    window.confirm = ((originalConfirm) => (message) => {
      const adjusted = String(message || "").replace(
        /keeps your PDF file and full text on this device/gi,
        "stores your uploaded PDF privately on this server"
      ).replace(
        /These providers do not receive the PDF file, full text or local evidence passages\./gi,
        "The complete PDF and full text are not sent to those providers."
      );
      return originalConfirm(adjusted);
    })(window.confirm.bind(window));
  }

  function showLogin(message) {
    ensureLoginUi();
    overlay.classList.add("is-visible");
    if (message && errorNode) errorNode.textContent = message;
    const username = document.getElementById("privateWebUsername");
    if (username) username.focus();
  }

  async function submitLogin(event) {
    event.preventDefault();
    if (loginInProgress) return;
    loginInProgress = true;
    loginButton.disabled = true;
    loginButton.textContent = "Signing in…";
    errorNode.textContent = "";
    const payload = {
      username: document.getElementById("privateWebUsername").value.trim(),
      password: document.getElementById("privateWebPassword").value
    };
    try {
      const response = await nativeFetch("/api/auth/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Sign-in failed.");
      document.getElementById("privateWebPassword").value = "";
      window.location.reload();
    } catch (error) {
      errorNode.textContent = error.message || "Sign-in failed.";
    } finally {
      loginInProgress = false;
      loginButton.disabled = false;
      loginButton.textContent = "Sign in";
    }
  }

  async function pollResearchJob(jobId) {
    for (let attempt = 0; attempt  1800; attempt += 1) {
      await new Promise(resolve => window.setTimeout(resolve, 2000));
      const response = await nativeFetch(
        "/api/research/jobs/" + encodeURIComponent(jobId),
        { credentials: "same-origin" }
      );
      if (response.status === 401) {
        showLogin("Your session expired. Sign in again to continue.");
        return response;
      }
      if (!response.ok) return response;
      const job = await response.json();
      if (job.status === "completed") {
        return new Response(JSON.stringify(job.report), {
          status: 200,
          headers: { "Content-Type": "application/json" }
        });
      }
      if (job.status === "failed") {
        return new Response(JSON.stringify({ detail: job.error || "Research failed." }), {
          status: 500,
          headers: { "Content-Type": "application/json" }
        });
      }
    }
    return new Response(JSON.stringify({
      detail: "The research job is still running. Refresh the Research History page before starting another run."
    }), {
      status: 504,
      headers: { "Content-Type": "application/json" }
    });
  }

  window.fetch = async (input, options = {}) => {
    const url = typeof input === "string" ? input : input.url;
    const method = String(options.method || (typeof input !== "string" ? input.method : "GET")).toUpperCase();
    const headers = new Headers(options.headers || (typeof input !== "string" ? input.headers : undefined));
    if (unsafeMethods.has(method) && !url.includes("/api/auth/login")) {
      const csrf = cookie("ara_csrf");
      if (csrf) headers.set("X-CSRF-Token", csrf);
    }
    const response = await nativeFetch(input, {
      ...options,
      credentials: "same-origin",
      headers
    });

    if (response.status === 401 && !url.includes("/api/auth/session") && !url.includes("/api/auth/login")) {
      showLogin("Your session has expired. Sign in again.");
      return response;
    }

    if (url.includes("/api/research/run") && response.status === 202) {
      const queued = await response.json();
      if (queued && queued.job_id) return pollResearchJob(queued.job_id);
      return new Response(JSON.stringify({ detail: "The server did not return a research job ID." }), {
        status: 502,
        headers: { "Content-Type": "application/json" }
      });
    }
    return response;
  };

  ensureLoginUi();
  nativeFetch("/api/auth/session", { credentials: "same-origin" })
    .then(response => response.ok ? response.json() : null)
    .then(session => {
      if (!session || !session.authenticated) {
        showLogin("Sign in to open your private research workspace.");
      }
    })
    .catch(() => showLogin("The private web server could not be reached. Refresh the page to retry."));
})();
