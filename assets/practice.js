/* AI for Legal Work: the practice lab (spot the fake citation, and Can I use AI for this?).
   Everything runs in the browser. Nothing is saved or sent. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ROOT = document.body.dataset.root || "../../";
  const lesson = (slug, title) => `<a href="${ROOT}lessons/${slug}/">${esc(title)}</a>`;

  // ---------- Spot the fake citation ----------
  const citeForm = $("#cite-form");
  if (citeForm) {
    const data = JSON.parse($("#cite-data").textContent);
    const libSearch = $("#lib-search"), libCount = $("#lib-count"), cases = $$(".lib-case");
    libSearch.addEventListener("input", () => {
      const q = libSearch.value.trim().toLowerCase();
      let shown = 0;
      cases.forEach(li => { const hit = !q || li.dataset.search.includes(q); li.hidden = !hit; if (hit) shown++; });
      libCount.textContent = q ? (shown ? `${shown} matching case${shown === 1 ? "" : "s"}` : "No case in the library matches that search.") : "";
    });
    citeForm.addEventListener("submit", e => {
      e.preventDefault();
      const groups = $$(".cite-q", citeForm);
      const picked = groups.map(g => ($("input:checked", g) || {}).value);
      const missing = picked.filter(v => !v).length;
      if (missing) {
        $("#cite-result").textContent = `Pick an answer for all five citations first. ${missing} still need${missing === 1 ? "s" : ""} an answer.`;
        $("#cite-result").className = "cite-result bad";
        return;
      }
      let right = 0;
      groups.forEach((g, i) => {
        const ok = picked[i] === data.answers[i]; if (ok) right++;
        const fb = $(".cite-feedback", g);
        fb.hidden = false;
        fb.className = `cite-feedback ${ok ? "ok" : "bad"}`;
        fb.innerHTML = `<strong>${ok ? "Right." : `Not quite. The answer is: ${esc(data.labels[data.answers[i]])}.`}</strong> ${esc(data.why[i])}`;
        $$("input", g).forEach(x => { x.disabled = true; });
      });
      const r = $("#cite-result");
      r.className = `cite-result ${right === groups.length ? "ok" : ""}`;
      r.textContent = right === groups.length
        ? "5 of 5. You caught every problem. That routine is what keeps fake citations out of real filings."
        : `${right} of ${groups.length} right. Read the explanations above, then try again.`;
      $("#cite-reset").hidden = false;
      $(".cite-feedback", groups[0]).scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    $("#cite-reset").addEventListener("click", () => {
      citeForm.reset();
      $$(".cite-feedback", citeForm).forEach(f => { f.hidden = true; f.textContent = ""; });
      $$("input", citeForm).forEach(x => { x.disabled = false; });
      $("#cite-result").textContent = "";
      $("#cite-reset").hidden = true;
      $("input", citeForm).focus();
    });
  }

  // ---------- Can I use AI for this? ----------
  const dgForm = $("#dg-form");
  if (dgForm) {
    const qs = $$(".dg-q", dgForm), result = $("#dg-result");
    const val = id => ($(`input[name="${id}"]:checked`, dgForm) || {}).value;
    const applies = q => {
      const w = q.dataset.when; if (!w) return true;
      const m = w.match(/^(\w+)(==|!=)(\w+)$/); if (!m) return true;
      const v = val(m[1]); if (!v) return false;
      return m[2] === "==" ? v === m[3] : v !== m[3];
    };
    const refresh = () => qs.forEach(q => { q.hidden = !applies(q); });
    dgForm.addEventListener("change", refresh);
    refresh();

    function decide(a) {
      const stop = [], wait = [], steps = [];
      const clientInfo = a.info && a.info !== "public";
      if (a.info === "restricted" && a.tool !== "approved")
        stop.push(`Documents under a protective order, sealing order or confidentiality agreement may only be used as that order or agreement allows. Do not load them into a tool your employer has not approved. See ${lesson("document-review-and-summaries", "Document review, summaries and timelines")}.`);
      if (a.info === "restricted" && a.tool === "approved")
        steps.push("Check that the protective order, sealing order or confidentiality agreement allows this use before you load anything.");
      if (clientInfo && a.tool === "consumer")
        stop.push(`A free or personal account is not the place for client information. It may keep, read or train on what you type. See ${lesson("confidentiality-and-privilege", "Confidentiality and privilege")}.`);
      if (clientInfo && a.tool === "unsure")
        wait.push("Find out whether the tool is approved for client information. Ask your supervising lawyer or your IT team.");
      if (clientInfo && a.tool === "business")
        wait.push("Get the tool approved under your employer's policy before client information goes into it.");
      if (clientInfo && a.retention === "yes") {
        if (a.info === "privileged") stop.push(`Putting privileged material into a tool that keeps or shares it risks waiving the privilege. See ${lesson("confidentiality-and-privilege", "Confidentiality and privilege")}.`);
        else wait.push("Before you put client information into a tool that may learn from it or share it, you generally need the client's informed consent. Standard engagement letter wording is not enough.");
      }
      if (clientInfo && a.retention === "unknown")
        wait.push("Read the tool's terms on training, how long it keeps data and who can see it, before client information goes in.");
      if (!clientInfo && a.tool === "consumer")
        steps.push("Keep it that way: use made-up names and leave out client details.");
      if (a.output === "court") {
        if (a.courtrules === "notyet") wait.push(`Check the court's local rules and the judge's standing orders on AI before you file. See ${lesson("courts-and-ai", "Courts, candor and AI rules")}.`);
        if (a.courtrules === "applies") steps.push("Follow the court's AI disclosure or certification rule exactly.");
        steps.push("Find and read every case and quote yourself. Your signature vouches for the filing.");
      }
      if (a.output === "client")
        steps.push(`Have a person read it before it is sent, and tell the client about AI use when it matters to them. See ${lesson("client-communication-and-intake", "Client communication and intake")}.`);
      if (a.output === "decision")
        wait.push(`AI that helps decide who gets hired, a loan or benefits can trigger bias-audit and notice laws. Talk to your legal team first. See ${lesson("when-ai-is-unfair", "When AI is unfair")}.`);
      if (a.checker === "none")
        wait.push("Decide who will check every fact, date and authority before anyone relies on the result.");
      if (a.checker === "other")
        steps.push(`If you supervise or sign the work, you stay responsible for it. Ask how it was checked. See ${lesson("supervising-ai-use", "Supervising AI use on a legal team")}.`);
      steps.push("Check every fact, date and authority against the source before anyone relies on it.");
      const verdict = stop.length ? ["no", "No, not like this."] : wait.length ? ["notyet", "Not yet."] : ["yes", steps.length > 1 ? "Yes, if you take these steps." : "Yes."];
      return { verdict, stop, wait, steps };
    }

    dgForm.addEventListener("submit", e => {
      e.preventDefault();
      refresh();
      const live = qs.filter(q => !q.hidden), a = {};
      const missing = live.filter(q => !val(q.dataset.id));
      if (missing.length) {
        $("#dg-missing").textContent = `Answer every question first. ${missing.length} still need${missing.length === 1 ? "s" : ""} an answer.`;
        $("#dg-missing").className = "cite-result bad";
        $("input", missing[0]).focus();
        return;
      }
      $("#dg-missing").textContent = "";
      live.forEach(q => { a[q.dataset.id] = val(q.dataset.id); });
      const d = decide(a);
      const list = (title, items, cls) => items.length ? `<h3>${title}</h3><ul class="${cls}">${items.map(x => `<li>${x}</li>`).join("")}</ul>` : "";
      result.className = `dg-result v-${d.verdict[0]}`;
      result.innerHTML = `<p class="label">Your answer</p><h2>${esc(d.verdict[1])}</h2>`
        + list("What stops you", d.stop, "dg-stop")
        + list("What to do first", d.wait, "dg-wait")
        + list(d.stop.length || d.wait.length ? "Then, before you rely on the result" : "Steps to take", d.steps, "dg-steps")
        + `<p class="muted">General education, not legal advice. Your state's rules, your court's rules and your employer's policy control.</p>`;
      result.hidden = false;
      $("#dg-reset").hidden = false;
      result.focus();
    });
    $("#dg-reset").addEventListener("click", () => {
      dgForm.reset(); refresh(); result.hidden = true; result.innerHTML = "";
      $("#dg-reset").hidden = true; $("#dg-missing").textContent = "";
      $("input", dgForm).focus();
    });
  }
})();
