// Analytics component – Signals tab.
// Uses the same WebSocket subscription as the market board: subscribing to
// signals.# (or one sector) asks the broker for the analytics service's messages.

(function () {
  let unseen = 0;

  function buildSignalToggles() {
    const box = document.getElementById("signalToggles");
    const sectors = [...new Set(state.stocks.map((s) => s.sector))].sort();
    [{ label: "All signals", pattern: "signals.#" }, ...sectors.map((s) => ({ label: s, pattern: `signals.${s}.*` }))]
      .forEach(({ label, pattern }) => box.appendChild(chip(label, pattern)));
  }

  window.onSignal = function (m) {
    const p = m.payload;
    const li = document.createElement("li");
    li.innerHTML = `<span class="t">${time(m.published_at)}</span>
      <span><span class="sig-${p.signal}">${p.signal === "bullish" ? "▲ bullish" : "▼ bearish"}</span>
      ${p.symbol} at ${fmt(p.price)} · SMA ${fmt(p.sma_short)} / ${fmt(p.sma_long)} · ${m.topic}</span>`;
    const log = document.getElementById("signalLog");
    log.prepend(li);
    while (log.children.length > 40) log.lastChild.remove();

    const onTab = document.querySelector('.tab[data-tab="signals"]').classList.contains("active");
    if (!onTab) {
      unseen++;
      const badge = document.getElementById("signalBadge");
      badge.textContent = unseen;
      badge.classList.remove("hidden");
      toast(`${p.signal === "bullish" ? "▲" : "▼"} ${p.text}`);
    }
  };

  async function refreshAnalytics() {
    try {
      const a = await api("/api/analytics");
      document.getElementById("analyticsHint").textContent =
        `SMA${a.short_window} vs SMA${a.long_window}, over the last ${a.long_window} prices`;
      document.getElementById("smaShortHead").textContent = `SMA${a.short_window}`;
      document.getElementById("smaLongHead").textContent = `SMA${a.long_window}`;
      document.getElementById("signalsSent").textContent = `${a.signals_sent} signals published by analytics-service`;
      document.getElementById("analyticsBody").innerHTML = a.stocks.map((s) => {
        const tr = s.trend === "up" ? '<span class="up">▲ up</span>'
          : s.trend === "down" ? '<span class="down">▼ down</span>'
          : `<span class="hint">warming up (${s.samples}/${a.long_window})</span>`;
        const v = (x, d = 2) => (x === null ? "–" : Number(x).toFixed(d));
        return `<tr><td><b>${s.symbol}</b></td><td class="r mono">${v(s.price)}</td><td class="r mono">${v(s.sma_short)}</td>
          <td class="r mono">${v(s.sma_long)}</td><td class="r mono">${s.volatility_pct === null ? "–" : v(s.volatility_pct, 3) + "%"}</td><td>${tr}</td></tr>`;
      }).join("");
    } catch (e) { /* the page keeps working without analytics */ }
  }

  document.querySelector('.tab[data-tab="signals"]').addEventListener("click", () => {
    unseen = 0;
    document.getElementById("signalBadge").classList.add("hidden");
  });

  // wait until app.js has loaded the stock list
  const ready = setInterval(() => {
    if (state.stocks.length) {
      clearInterval(ready);
      buildSignalToggles();
      refreshAnalytics();
      setInterval(refreshAnalytics, 3000);
    }
  }, 200);
})();
