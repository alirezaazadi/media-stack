(() => {
  const regionNames = new Intl.DisplayNames(["en"], { type: "region" });
  const codeByName = {};
  for (let a = 65; a <= 90; a++) {
    for (let b = 65; b <= 90; b++) {
      const code = String.fromCharCode(a, b);
      try {
        const name = regionNames.of(code);
        if (name && name !== code) codeByName[name.toLowerCase()] = code;
      } catch (e) {}
    }
  }
  const flagOf = (code) => String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
  const decorate = () => {
    document.querySelectorAll(".service-block").forEach((block) => {
      const label = block.querySelector(".service-block-label");
      const value = block.querySelector(".service-block-value");
      if (!label || !value || label.textContent.trim().toLowerCase() !== "country") return;
      const country = value.textContent.replace(/^\p{Regional_Indicator}{2}\s*/u, "").trim();
      const code = codeByName[country.toLowerCase()];
      if (!code) return;
      const wanted = `${flagOf(code)} ${country}`;
      if (value.textContent !== wanted) value.textContent = wanted;
    });
  };
  new MutationObserver(decorate).observe(document.body, { childList: true, subtree: true, characterData: true });
  decorate();
})();

const refreshTick = () => { if (document.visibilityState === "visible") window.dispatchEvent(new Event("focus")); };
setInterval(refreshTick, 10000);

const markVpnGuard = () => {
  const tile = document.querySelector('li.service[data-name="VPN (gluetun)"]');
  if (!tile) return;
  tile.querySelectorAll(".service-block").forEach((b) => {
    const text = b.textContent || "";
    if (!/LEAK CHECK/i.test(text)) return;
    b.classList.toggle("vpn-bad", !/Protected/.test(text) || /LEAK found/.test(text));
    b.classList.toggle("vpn-good", /Protected/.test(text) && !/LEAK found/.test(text));
  });
};
setInterval(markVpnGuard, 2000);
