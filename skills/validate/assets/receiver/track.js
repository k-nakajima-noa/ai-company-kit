// 紹介ページに読み込ませるプログラム。<script src="track.js" data-api="https://受け取り先" defer></script>
// 登録のフォーム：<form data-signup>。選択肢：<input type="radio" name="choice" data-event="signup" checked なし>。
// 同意の文：data-consent を付けた部品の文を、登録と一緒に残す。結果を出す場所：<p data-result role="status">
(() => {
  const api = document.currentScript.dataset.api;
  let visitor;
  try {
    visitor = localStorage.getItem("visitor") ?? crypto.randomUUID();
    localStorage.setItem("visitor", visitor);
  } catch {
    visitor = crypto.randomUUID(); // 保存できない設定の端末では、開くたびに別の人として数える
  }
  const source = new URLSearchParams(location.search).get("s") ?? "不明"; // 知らせる場所ごとに ?s=X のように付ける
  const send = (path, body) => fetch(api + path, { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify({ visitor, source, ...body }) });
  send("/v1/events", { event: "visit" }).catch((e) => console.warn("見た記録を送れませんでした", e));

  const form = document.querySelector("form[data-signup]");
  const result = document.querySelector("[data-result]");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const choice = form.querySelector("[data-event]:checked")?.dataset.event;
    if (!choice) {
      result.textContent = "どちらかを選んでください。";
      return;
    }
    const button = form.querySelector("button");
    button.disabled = true;
    result.textContent = "送っています。";
    try {
      const r = await send("/v1/signups", { email: form.email.value, choice, consentText: form.querySelector("[data-consent]").textContent.trim().replace(/\s+/g, " ") });
      if (r.ok) {
        form.reset();
        result.textContent = "登録しました。";
        return;
      }
      result.textContent = (await r.json()).message;
    } catch {
      result.textContent = "送れませんでした。通信を確かめて、もう一度押してください。";
    }
    button.disabled = false;
  });
})();
