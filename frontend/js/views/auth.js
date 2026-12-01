import { api, getApiUrl, setApiUrl, setSession } from "../api.js";
import { esc, toast } from "../utils.js";

export function renderAuthView(root, onSuccess) {
  const currentUrl = getApiUrl();

  root.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card">
        <div class="brand" style="padding:0 0 18px">
          <div class="brand-logo">C</div>
          <div>
            <div class="brand-title">CLUTCH CS2</div>
            <div class="brand-sub">MOBILE STATS TERMINAL</div>
          </div>
        </div>

        <div id="auth-error" class="alert-error hidden"></div>

        <form id="auth-form">
          <div class="form-group">
            <label class="form-label" for="api-url-input">URL backend-сервера API</label>
            <input id="api-url-input" class="input input-full" type="url"
              placeholder="https://clutchcs2-web-api.onrender.com"
              value="${esc(currentUrl)}" required />
            <div class="form-hint">
              Адрес развёрнутого Python-сервера ClutchCS2 (Render, VPS или локальный IP ПК в Direct-режиме).
            </div>
          </div>

          <div class="form-group">
            <label class="form-label" for="user-input">Логин</label>
            <input id="user-input" class="input input-full" type="text"
              autocomplete="username" placeholder="player" required />
          </div>

          <div class="form-group">
            <label class="form-label" for="pass-input">Пароль</label>
            <input id="pass-input" class="input input-full" type="password"
              autocomplete="current-password" placeholder="••••••••" required />
          </div>

          <button id="auth-submit" type="submit" class="btn btn-primary btn-full">
            Войти в статистику
          </button>
        </form>

        <button id="btn-check-public" type="button" class="btn btn-secondary btn-full" style="margin-top:10px">
          Проверить подключение к серверу
        </button>
      </div>
    </div>
  `;

  const errEl = root.querySelector("#auth-error");
  const showErr = (msg) => {
    errEl.textContent = msg;
    errEl.classList.remove("hidden");
  };

  root.querySelector("#btn-check-public").addEventListener("click", async () => {
    const url = root.querySelector("#api-url-input").value.trim();
    errEl.classList.add("hidden");
    try {
      const h = await api.health(url);
      setApiUrl(url);
      if (!h.auth_required) {
        toast("Подключено (публичный режим чтения)", "success");
        onSuccess();
      } else {
        toast(`Сервер доступен (${h.mode} · матчей: ${h.total_matches}). Введите логин и пароль.`, "success");
      }
    } catch (err) {
      showErr(err.message);
    }
  });

  root.querySelector("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    errEl.classList.add("hidden");
    const btn = root.querySelector("#auth-submit");
    const url = root.querySelector("#api-url-input").value.trim();
    const username = root.querySelector("#user-input").value.trim();
    const password = root.querySelector("#pass-input").value;

    btn.disabled = true;
    btn.textContent = "Подключение...";
    try {
      const res = await api.login(username, password, url);
      setApiUrl(url);
      setSession(res.access_token, res.username);
      toast(`Добро пожаловать, ${res.username}`, "success");
      onSuccess();
    } catch (err) {
      showErr(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Войти в статистику";
    }
  });
}
