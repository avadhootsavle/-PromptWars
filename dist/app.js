import { parseInventoryCsv } from "./csv-import.mjs";
import { summarizeLedgerByMethod } from "./ledger-summary.mjs";
const $ = (s) => document.querySelector(s),
  money = (n) =>
    new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(n),
  date = (d) => {
    const x = new Date();
    x.setDate(x.getDate() + d);
    return x.toLocaleDateString("en-CA");
  },
  esc = (s) =>
    String(s).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
let items = [];
let workspace = { shop: "", area: "", ledger: [] };
let promo = null;
function status(p, today) {
  if (!today) {
    today = new Date();
    today.setHours(0, 0, 0, 0);
  }
  const days = Math.ceil((new Date(p.expiry + "T00:00:00") - today) / 864e5);
  if (days < 0) return ["Expired", "Remove from sale", "red"];
  if (p.qty === 0) return ["Out of stock", "Reorder now", "red"];
  if (days <= 3)
    return ["Near expiry", `${p.qty} units · expires in ${days} days`, "red"];
  if (p.daily > 0 && p.qty / p.daily < 2)
    return ["Low stock", `Less than 2 days of stock`, "red"];
  if (p.qty > 0 && (p.daily === 0 || p.qty / p.daily > 21))
    return [
      "Overstock",
      `${p.daily ? Math.round(p.qty / p.daily) + " days of stock" : "No recent sales"}`,
      "",
    ];
  return ["Healthy", "Stock is on track", ""];
}
function toast(t) {
  $("#toast").textContent = t;
  $("#toast").style.display = "block";
  setTimeout(() => ($("#toast").style.display = "none"), 3000);
}
let saving = false;
let confirmedItems = [];
async function save() {
  if (saving) return false;
  saving = true;
  document
    .querySelectorAll(
      '[data-sell],#item-form button[type="submit"],#item-form .primary',
    )
    .forEach((b) => (b.disabled = true));
  try {
    await api("/api/items", { items });
    confirmedItems = structuredClone(items);
    render();
    return true;
  } catch (e) {
    items = structuredClone(confirmedItems);
    render();
    toast(e.message);
    return false;
  } finally {
    saving = false;
    document
      .querySelectorAll("#item-form button")
      .forEach((b) => (b.disabled = false));
  }
}
function view(v) {
  $("#page-label").textContent = {
    overview: "Overview",
    inventory: "Inventory",
    sales: "Sales & customers",
    money: "Money & payments",
    promotions: "Promotion studio",
    campaigns: "Email campaigns",
    khata: "Customer khata",
    restock: "Suppliers & restock",
    profile: "Shop profile",
  }[v];
  document
    .querySelectorAll("main>section")
    .forEach((s) => (s.hidden = s.id !== v));
  document.querySelectorAll("nav button").forEach((b) => {
    const active = b.dataset.view === v;
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  if (v === "profile") fillProfile();
}
document
  .querySelectorAll("[data-view]")
  .forEach((b) => (b.onclick = () => view(b.dataset.view)));
function render() {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const stockStatuses = new Map(
    items.map((product) => [product.id, status(product, today)]),
  );
  renderDashboard(stockStatuses);
  renderIndia(stockStatuses);
  renderCampaigns();
  renderSales();
  renderLedger(false);
  const issues = [];
  let risk = 0;
  let inventoryValue = 0;
  for (const product of items) {
    const label = stockStatuses.get(product.id)[0];
    if (label !== "Healthy") issues.push(product);
    if (["Near expiry", "Expired"].includes(label))
      risk += product.qty * product.cost;
    inventoryValue += product.qty * product.price;
  }
  $("#stats").innerHTML = [
    ["Inventory value", money(inventoryValue), "At current selling prices"],
    ["Products tracked", items.length, "Across your shelves"],
    ["Needs attention", issues.length, "Actionable stock signals"],
    ["Expiry exposure", money(risk), "At cost · not realized loss"],
  ]
    .map(
      ([a, b, c]) =>
        `<div class="stat">${a}<strong>${b}</strong><small>${c}</small></div>`,
    )
    .join("");
  $("#alerts").innerHTML =
    issues
      .map((p) => {
        const [s, why, c] = stockStatuses.get(p.id);
        return `<div class="alert"><div><span class="tag ${c}">${s}</span><br><strong>${esc(p.name)}</strong><p>${why}</p></div><button data-act="${p.id}">${["Near expiry", "Overstock"].includes(s) ? "Create offer" : "View stock"}</button></div>`;
      })
      .join("") ||
    (items.length
      ? "<p>No stock alerts right now.</p>"
      : "<p>Add your first product to see stock alerts and expiry exposure.</p>");
  renderInventoryRows(stockStatuses);
  $("#sale-product").innerHTML = items
    .filter((p) => p.qty > 0 && stockStatuses.get(p.id)[0] !== "Expired")
    .map(
      (p) =>
        `<option value="${p.id}">${esc(p.name)} · ${p.qty} available · ${money(p.price)}</option>`,
    )
    .join("");
  $("#campaign-product").innerHTML = items
    .map((p) => `<option value="${p.id}">${esc(p.name)}</option>`)
    .join("");
  $("#product").innerHTML = items
    .filter((p) => p.qty > 0 && stockStatuses.get(p.id)[0] !== "Expired")
    .map((p) => `<option value="${p.id}">${esc(p.name)}</option>`)
    .join("");
  document.querySelectorAll("[data-act]").forEach(
    (b) =>
      (b.onclick = () => {
        const p = items.find((p) => p.id === +b.dataset.act);
        if (["Near expiry", "Overstock"].includes(status(p)[0])) {
          view("promotions");
          $("#product").value = p.id;
        } else view("inventory");
      }),
  );
  updateCampaignPreview();
}
function renderInventoryRows(stockStatuses) {
  const query = $("#search").value.toLocaleLowerCase();
  $("#rows").innerHTML = items
    .filter((product) => product.name.toLocaleLowerCase().includes(query))
    .map((product) => {
      const [label] = stockStatuses?.get(product.id) || status(product);
      const unavailable = product.qty === 0 || label === "Expired";
      return `<tr><td><strong>${esc(product.name)}</strong></td><td>${product.qty}</td><td>${money(product.price)}</td><td>${esc(product.expiry)}</td><td>${label}</td><td><button data-sell="${product.id}" ${unavailable ? "disabled" : ""}>Record sale</button></td></tr>`;
    })
    .join("");
  document
    .querySelectorAll("[data-sell]")
    .forEach(
      (button) => (button.onclick = () => openSale(+button.dataset.sell)),
    );
}
let pendingLogoData = "";
function applyShopBranding() {
  $("#shop-name").textContent = workspace.shop || "";
  $("#poster-shop").textContent = workspace.shop || "";
  $("#shop-area").textContent = workspace.area || "";
  const logo = workspace.logo_data || "";
  for (const img of [$("#shop-logo-mini")]) {
    img.hidden = !logo;
    if (logo) img.src = logo;
    else img.removeAttribute("src");
  }
}
function fillProfile() {
  const f = $("#profile-form");
  f.elements.owner_name.value = workspace.owner_name || "";
  f.elements.shop.value = workspace.shop || "";
  f.elements.area.value = workspace.area || "";
  f.elements.phone.value = workspace.phone || "";
  f.elements.email.value = workspace.email || "";
  pendingLogoData = workspace.logo_data || "";
  paintProfileLogo();
}
function paintProfileLogo() {
  const has = Boolean(pendingLogoData);
  $("#profile-logo-preview").hidden = !has;
  $("#profile-logo-empty").hidden = has;
  $("#remove-logo").hidden = !has;
  if (has) $("#profile-logo-preview").src = pendingLogoData;
  else $("#profile-logo-preview").removeAttribute("src");
}
$("#profile-logo").onchange = (e) => {
  const file = e.target.files[0];
  if (!file) return;
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
    e.target.value = "";
    $("#profile-error").textContent = "Choose a PNG, JPEG, or WebP image.";
    return;
  }
  if (file.size > 400000) {
    e.target.value = "";
    $("#profile-error").textContent = "Logo images must be 400 KB or smaller.";
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    pendingLogoData = String(reader.result);
    $("#profile-error").textContent = "";
    paintProfileLogo();
  };
  reader.onerror = () => {
    $("#profile-error").textContent =
      "Could not read that image. Try another file.";
  };
  reader.readAsDataURL(file);
};
$("#remove-logo").onclick = () => {
  pendingLogoData = "";
  $("#profile-logo").value = "";
  paintProfileLogo();
};
$("#profile-form").onsubmit = async (e) => {
  e.preventDefault();
  const button = $("#save-profile");
  button.disabled = true;
  $("#profile-error").textContent = "";
  try {
    const data = Object.fromEntries(new FormData(e.target));
    data.logo_data = pendingLogoData;
    await api("/api/profile", data);
    workspace = await api("/api/workspace");
    items = workspace.items;
    confirmedItems = structuredClone(items);
    applyShopBranding();
    $("#area").value = workspace.area || "";
    render();
    toast("Shop profile saved");
  } catch (err) {
    $("#profile-error").textContent = err.message;
  } finally {
    button.disabled = false;
  }
};
$("#import").onclick = () => $("#import-file").click();
$("#import-file").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  if (file.size > 1000000) {
    toast("CSV file must be 1 MB or smaller.");
    e.target.value = "";
    return;
  }
  try {
    const parsed = parseInventoryCsv(await file.text()),
      known = new Set(items.map((p) => p.name.trim().toLocaleLowerCase())),
      additions = parsed.filter((p) => !known.has(p.name.toLocaleLowerCase()));
    if (items.length + additions.length > 5000)
      throw new Error("This import would exceed the 5,000-product limit.");
    if (!additions.length)
      throw new Error(
        "Every product in this CSV is already in your inventory.",
      );
    const firstId = Math.max(Date.now(), ...items.map((p) => p.id + 1));
    items.push(...additions.map((p, i) => ({ ...p, id: firstId + i })));
    if (await save())
      toast(
        `${additions.length} products imported${parsed.length > additions.length ? `; ${parsed.length - additions.length} existing products skipped` : ""}.`,
      );
  } catch (err) {
    toast(err.message);
  } finally {
    e.target.value = "";
  }
};
$("#search").oninput = () => renderInventoryRows();
$("#studio").onclick = () => view("promotions");
$("#add").onclick = $("#add-top").onclick = () => $("#dialog").showModal();
$("#cancel").onclick = () => $("#dialog").close();
$("#item-form").onsubmit = async (e) => {
  e.preventDefault();
  if (saving) return;
  const d = Object.fromEntries(new FormData(e.target));
  items.push({
    ...d,
    id: Date.now(),
    qty: +d.qty,
    price: +d.price,
    cost: +d.cost,
    daily: +d.daily,
  });
  if (await save()) {
    e.target.reset();
    $("#dialog").close();
    toast("Product added");
  }
};
$("#promo-form").onsubmit = (e) => {
  e.preventDefault();
  const p = items.find((p) => p.id === +$("#product").value);
  if (!p) return toast("Add an available product first");
  const off = +$("#discount").value,
    price = Math.round(p.price * (1 - off / 100) * 100) / 100,
    area = $("#area").value.trim();
  promo = { p, price, off, area };
  $("#message").value =
    $("#language").value === "Hindi"
      ? `${area} के पड़ोसियों के लिए खास ऑफर!\n${p.name} अब सिर्फ ${money(price)} (${off}% छूट)।\n${workspace.shop} पर उपलब्ध। केवल ${p.qty} यूनिट। ऑफर ${p.expiry} तक या स्टॉक रहने तक।\nअपने पड़ोस की दुकान से खरीदें!`
      : `Hello, ${area}! A little treat from your neighborhood shop.\n\n${p.name}: ${money(price)} each (${off}% off ${money(p.price)}).\n\nVisit ${workspace.shop}. Only ${p.qty} units available. Valid until ${p.expiry} or while stocks last.\n\nShop close. Support local.`;
  if ($("#language").value === "Marathi")
    $("#message").value =
      `नमस्कार ${area}!\n${workspace.shop} मध्ये खास ऑफर.\n${p.name}: फक्त ${money(price)} (${off}% सूट).\nफक्त ${p.qty} नग उपलब्ध. ऑफर ${p.expiry} पर्यंत किंवा साठा असेपर्यंत.\nआपल्या परिसरातील दुकानातून खरेदी करा!`;
  const occasionLabels = {
    everyday: {
      English: "Your neighborhood offer",
      Hindi: "आपके पड़ोस की खास पेशकश",
      Marathi: "आपल्या परिसरातील खास ऑफर",
    },
    weekend: {
      English: "Weekend special",
      Hindi: "वीकेंड की खास पेशकश",
      Marathi: "वीकेंडची खास ऑफर",
    },
    festival: {
      English: "Festival offer",
      Hindi: "त्योहार की खास पेशकश",
      Marathi: "सणाची खास ऑफर",
    },
    fresh: {
      English: "Fresh stock special",
      Hindi: "नए स्टॉक की खास पेशकश",
      Marathi: "नवीन साठ्याची खास ऑफर",
    },
  };
  $("#message").value =
    occasionLabels[$("#occasion").value][$("#language").value] +
    "\n\n" +
    $("#message").value;
  $("#margin").textContent =
    `Margin per unit: ${money(price - p.cost)}. ${price < p.cost ? "This offer is below cost. Adjust the discount before sharing." : "Based on the cost you entered."}`;
};
$("#copy").onclick = async () => {
  if (!$("#message").value) return toast("Create a promotion first");
  try {
    await navigator.clipboard.writeText($("#message").value);
    toast("Message copied");
  } catch {
    toast("Select the message and copy it manually");
  }
};
function download(data, name, type) {
  const u = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a");
  a.href = u;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
}
$("#download").onclick = () => {
  if (!promo) return toast("Create a promotion first");
  const { p, price, off, area } = promo;
  if (
    !items.some(
      (item) =>
        item.id === p.id && item.qty > 0 && status(item)[0] !== "Expired",
    )
  )
    return toast(
      "This product is no longer available. Create a new promotion.",
    );
  const brand = workspace.logo_data
    ? `<image href="${esc(workspace.logo_data)}" x="350" y="35" width="100" height="72" preserveAspectRatio="xMidYMid meet"/><text x="400" y="145" font-size="24" textLength="650" lengthAdjust="spacingAndGlyphs">${esc(workspace.shop)}</text>`
    : `<text x="400" y="100" font-size="24" textLength="650" lengthAdjust="spacingAndGlyphs">${esc(workspace.shop)}</text>`;
  download(
    `<svg xmlns="http://www.w3.org/2000/svg" width="800" height="1000"><rect width="800" height="1000" fill="#182c42"/><g fill="#f2efe8" font-family="Arial" text-anchor="middle">${brand}<text x="400" y="240" font-size="34">Your neighborhood special</text><text x="400" y="370" font-size="32" textLength="680" lengthAdjust="spacingAndGlyphs">${esc(p.name)}</text><text x="400" y="510" font-size="90">${esc(money(price))}</text><text x="400" y="590" font-size="30">${off}% OFF</text><text x="400" y="740" font-size="25">${esc(area)}</text><text x="400" y="810" font-size="20">Until ${esc(p.expiry)} · While stocks last</text><text x="400" y="920" font-size="22">SHOP CLOSE. SUPPORT LOCAL.</text></g></svg>`,
    "shopsense-offer.svg",
    "image/svg+xml",
  );
};
$("#export").onclick = () =>
  download(
    "name,qty,price,cost,daily,expiry\n" +
      items
        .map((p) =>
          [p.name, p.qty, p.price, p.cost, p.daily, p.expiry]
            .map(
              (v) =>
                '"' +
                String(v)
                  .replace(/^[=+@-]/, "'")
                  .replaceAll('"', '""') +
                '"',
            )
            .join(","),
        )
        .join("\n"),
    "inventory.csv",
    "text/csv",
  );

async function api(path, data) {
  const r = await fetch(path, {
    method: data ? "POST" : "GET",
    headers: { "Content-Type": "application/json" },
    body: data ? JSON.stringify(data) : undefined,
  });
  const text = await r.text();
  let value = {};
  if (text) {
    try {
      value = JSON.parse(text);
    } catch {
      if (r.ok) throw new Error("Unexpected server response.");
      value = {
        error: r.status >= 500 ? "Server error. Please try again." : text,
      };
    }
  }
  if (!r.ok) {
    const error = new Error(value.error || "Unable to save");
    error.status = r.status;
    throw error;
  }
  return value;
}
async function load() {
  try {
    workspace = await api("/api/workspace");
    items = workspace.items;
    confirmedItems = structuredClone(items);
    document.body.classList.add("signed-in");
    $("#skip-link").href = "#app-main";
    applyShopBranding();
    $("#area").value = workspace.area;
    render();
    view("overview");
    if (!workspace.onboarded) startTour();
  } catch (e) {
    document.body.classList.remove("signed-in");
    $("#skip-link").href = "#auth";
    if (e.status !== 401) $("#auth-error").textContent = e.message;
  } finally {
    $("#loading").hidden = true;
  }
}
$("#auth-form").onsubmit = async (e) => {
  e.preventDefault();
  const d = Object.fromEntries(new FormData(e.target));
  $("#auth-submit").disabled = true;
  try {
    await api($("#signup-fields").hidden ? "/api/login" : "/api/signup", d);
    await load();
  } catch (err) {
    $("#auth-error").textContent = err.message;
  } finally {
    $("#auth-submit").disabled = false;
  }
};
$("#auth-toggle").onclick = () => {
  const f = $("#signup-fields");
  f.hidden = !f.hidden;
  $("#auth-heading").textContent = f.hidden
    ? "Welcome back."
    : "Make it yours.";
  $("#auth-intro").textContent = f.hidden
    ? "Pick up where you left off."
    : "Create a workspace for your business.";
  $("#password").autocomplete = f.hidden ? "current-password" : "new-password";
  $("#auth-submit").textContent = f.hidden ? "Sign in" : "Create workspace";
  $("#auth-toggle").textContent = f.hidden
    ? "New here? Create an account"
    : "Already have an account? Sign in";
  $("#auth-error").textContent = "";
};
$("#logout").onclick = async () => {
  try {
    await api("/api/logout", {});
    items = [];
    confirmedItems = [];
    workspace = {};
    promo = null;
    pendingLogoData = "";
    $("#message").value = "";
    $("#campaign-body").value = "";
    $("#campaign-subject").value = "";
    $("#margin").textContent = "";
    $("#search").value = "";
    $("#sales-search").value = "";
    $("#item-form").reset();
    $("#ledger-form").reset();
    $("#khata-form").reset();
    $("#supplier-form").reset();
    $("#contact-form").reset();
    $("#campaign-form").reset();
    $("#profile-form").reset();
    $("#sale-form").reset();
    $("#order-message").value = "";
    $("#khata-search").value = "";
    $("#auth-form").reset();
    [
      "#auth-error",
      "#profile-error",
      "#contact-error",
      "#campaign-error",
      "#khata-error",
      "#supplier-error",
      "#sale-error",
      "#tour-error",
    ].forEach((s) => {
      if ($(s)) $(s).textContent = "";
    });
    khataFields();
    document.body.classList.remove("signed-in");
    $("#skip-link").href = "#auth";
  } catch (e) {
    toast(e.message);
  }
};

function renderLedger(refreshDashboard = true) {
  if (refreshDashboard) {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    renderDashboard(
      new Map(items.map((product) => [product.id, status(product, today)])),
    );
    renderDaybook();
  }
  const rows = workspace.ledger || [];
  $("#ledger-balance").textContent = money(
    rows.reduce((n, r) => n + (r.kind === "payment" ? r.amount : -r.amount), 0),
  );
  $("#ledger-rows").innerHTML =
    rows
      .map(
        (r) =>
          `<tr><td>${esc(r.date)}</td><td>${esc(r.kind)}</td><td>${esc(r.note)}</td><td>${esc(r.method || "unspecified")}</td><td>${money(r.amount)}</td></tr>`,
      )
      .join("") ||
    '<tr><td colspan="5">No entries yet. Record your first payment or cash movement.</td></tr>';
}
$("#ledger-form").onsubmit = async (e) => {
  e.preventDefault();
  const submit = e.target.querySelector("button");
  if (submit.disabled) return;
  submit.disabled = true;
  try {
    await api("/api/ledger", Object.fromEntries(new FormData(e.target)));
    workspace = await api("/api/workspace");
    renderLedger();
    e.target.reset();
    toast("Entry saved");
  } catch (err) {
    toast(err.message);
  } finally {
    submit.disabled = false;
  }
};

$("#show-password").onclick = () => {
  const p = $("#password"),
    show = p.type === "password";
  p.type = show ? "text" : "password";
  $("#show-password").textContent = show ? "Hide" : "Show";
  $("#show-password").setAttribute("aria-pressed", String(show));
  $("#show-password").setAttribute(
    "aria-label",
    show ? "Hide password" : "Show password",
  );
};

const tourSteps = [
  {
    title: "A home for your business.",
    copy: "This overview brings your stock, recorded cash activity, and next actions together. It starts empty and grows with your records.",
    art: "Apni dukaan / Apna hisaab / Apna mohalla",
  },
  {
    title: "Start with what’s on your shelf.",
    copy: "Add a product with its quantity, price, cost, and expiry. Stock alerts help you spot items to reorder or promote. Your daily sales estimate powers stock coverage.",
    art: "Add product → See stock → Take action",
  },
  {
    title: "Keep your money in view.",
    copy: "Record a payment, expense, or cash withdrawal. Track Cash, UPI, Card and Bank entries. Customer khata repayments appear here automatically. Recording an inventory sale changes stock; add its payment separately.",
    art: "Received / Expenses / Withdrawals",
  },
  {
    title: "Give your stock a local audience.",
    copy: "Choose an available product, set an offer, and create an editable neighborhood message. Review it, then copy the message or download a poster.",
    art: "Choose stock → Create offer → Share yourself",
  },
];
let tourIndex = 0;
function startTour() {
  tourIndex = 0;
  drawTour();
  if (!$("#tour").open) $("#tour").showModal();
}
function drawTour() {
  const s = tourSteps[tourIndex];
  $("#tour-title").textContent = s.title;
  $("#tour-copy").textContent = s.copy;
  $("#tour-art").textContent = s.art;
  $("#tour-progress").textContent =
    `Step ${tourIndex + 1} of ${tourSteps.length}`;
  $("#tour-back").disabled = tourIndex === 0;
  $("#tour-next").textContent =
    tourIndex === tourSteps.length - 1 ? "Start using ShopSense" : "Next";
  $("#tour-error").textContent = "";
}
async function finishTour() {
  try {
    await api("/api/onboarding", {});
    workspace.onboarded = true;
    $("#tour").close();
    $("#add-top").focus();
  } catch (e) {
    $("#tour-error").textContent = e.message;
  }
}
$("#tour-next").onclick = () => {
  if (tourIndex === tourSteps.length - 1) finishTour();
  else {
    tourIndex++;
    drawTour();
  }
};
$("#tour-back").onclick = () => {
  if (tourIndex > 0) {
    tourIndex--;
    drawTour();
  }
};
$("#tour-skip").onclick = finishTour;
$("#tour").addEventListener("cancel", (e) => {
  e.preventDefault();
  finishTour();
});
$("#replay-tour").onclick = startTour;
$("#quick-payment").onclick = () => {
  view("money");
  $("#ledger-form select").value = "payment";
  $("#ledger-form input").focus();
};
$("#quick-stock").onclick = () => view("inventory");
$("#quick-offer").onclick = () => view("promotions");
$("#chart-details").onclick = () => view("money");
function renderDashboard(stockStatuses = new Map()) {
  $("#dashboard-shop").textContent = workspace.shop || "YOUR DAILY BRIEF";
  $("#today-label").textContent = new Date().toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
  const ledger = workspace.ledger || [],
    hasStock = items.length > 0,
    hasMoney = ledger.length > 0;
  $("#setup-guide").hidden = hasStock && hasMoney;
  $("#setup-steps").innerHTML =
    `<button id="setup-stock">${hasStock ? "Inventory added" : "Add your first product"}<small>${hasStock ? items.length + " products tracked" : "Start with one item on your shelf"}</small></button><button id="setup-money">${hasMoney ? "First entry recorded" : "Record your first payment"}<small>${hasMoney ? "Your cash chart is ready" : "Build a clear view of cash activity"}</small></button>`;
  $("#setup-stock").onclick = () =>
    hasStock ? view("inventory") : $("#dialog").showModal();
  $("#setup-money").onclick = () => view("money");
  const labels = [
    "Healthy",
    "Near expiry",
    "Low stock",
    "Overstock",
    "Out of stock",
    "Expired",
  ];
  const stockCounts = new Map(labels.map((label) => [label, 0]));
  for (const product of items) {
    const [label] = stockStatuses.get(product.id) || status(product);
    stockCounts.set(label, (stockCounts.get(label) || 0) + 1);
  }
  $("#stock-chart").innerHTML = hasStock
    ? labels
        .map((label) => {
          const count = stockCounts.get(label) || 0;
          return `<div class="stock-bar-row"><div><span>${label}</span><strong>${count}</strong></div><div class="stock-track" aria-hidden="true"><span style="width:${(count / items.length) * 100}%" class="${label === "Healthy" ? "healthy" : ""}"></span></div></div>`;
        })
        .join("")
    : '<div class="chart-empty"><strong>Your shelf story starts here.</strong><p>Add products to see healthy stock and items needing attention.</p></div>';
  const today = new Date(`${indiaDay()}T00:00:00+05:30`);
  const dateKeyFormatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const shortDateFormatter = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
  });
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(today.getTime() - (6 - i) * 864e5);
    return {
      key: dateKeyFormatter.format(d),
      label: shortDateFormatter.format(d),
      incoming: 0,
      outgoing: 0,
    };
  });
  const activityByDay = new Map(days.map((day) => [day.key, day]));
  for (const entry of ledger) {
    const day = activityByDay.get(entry.date);
    if (!day) continue;
    if (entry.kind === "payment") day.incoming += entry.amount;
    else day.outgoing += entry.amount;
  }
  const incoming = days.reduce((n, d) => n + d.incoming, 0),
    outgoing = days.reduce((n, d) => n + d.outgoing, 0),
    max = Math.max(1, ...days.flatMap((d) => [d.incoming, d.outgoing]));
  $("#cash-summary").textContent =
    `${money(incoming)} received · ${money(outgoing)} out`;
  $("#cash-chart").innerHTML =
    !incoming && !outgoing
      ? '<div class="chart-empty"><strong>A fresh page for your cash activity.</strong><p>No entries in the last seven days. Record a payment or expense to start the chart.</p></div>'
      : `<div class="cash-bars" role="img" aria-label="Seven-day cash activity. Exact amounts are in the table below.">${days.map((d) => `<div class="cash-day"><div class="bar-pair"><span style="height:${(d.incoming / max) * 100}%"></span><span class="outgoing" style="height:${(d.outgoing / max) * 100}%"></span></div><small>${d.label}</small></div>`).join("")}</div><details class="chart-data"><summary>Show exact amounts</summary><table><caption class="visually-hidden">Daily cash activity details.</caption><thead><tr><th scope="col">Date</th><th scope="col">Received</th><th scope="col">Out</th></tr></thead><tbody>${days.map((d) => `<tr><td>${d.label}</td><td>${money(d.incoming)}</td><td>${money(d.outgoing)}</td></tr>`).join("")}</tbody></table></details>`;
}
load();

function indiaDay() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}
function customerBalances() {
  const map = new Map();
  const today = indiaDay();
  for (const entry of workspace.khata || []) {
    const key = entry.customer.toLocaleLowerCase();
    if (!map.has(key))
      map.set(key, { name: entry.customer, cents: 0, charges: [], paid: 0 });
    const c = map.get(key);
    if (entry.kind === "credit") {
      c.cents += Math.round(entry.amount * 100);
      c.charges.push(entry);
    } else {
      c.cents -= Math.round(entry.amount * 100);
      c.paid += Math.round(entry.amount * 100);
    }
  }
  return [...map.values()]
    .map((c) => {
      let paid = c.paid,
        overdue = 0;
      for (const entry of c.charges) {
        const charge = Math.round(entry.amount * 100),
          left = Math.max(0, charge - paid);
        paid = Math.max(0, paid - charge);
        if (entry.due && entry.due < today) overdue += left;
      }
      return { ...c, balance: c.cents / 100, overdue: overdue / 100 };
    })
    .sort((a, b) => b.balance - a.balance);
}
async function copyText(text) {
  if (!text.trim()) return toast("Prepare a message first");
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied. Review and share when ready.");
  } catch {
    toast("Copy is unavailable. Select the text and copy it manually.");
  }
}
async function refreshIndia() {
  workspace = await api("/api/workspace");
  items = workspace.items;
  confirmedItems = structuredClone(items);
  render();
}
function renderIndia(stockStatuses = new Map()) {
  const balances = customerBalances(),
    total = balances.reduce((n, c) => n + c.balance, 0),
    overdue = balances.reduce((n, c) => n + c.overdue, 0);
  $("#india-brief").innerHTML =
    `<div><span class="eyebrow">BAAKI HISAAB</span><strong>${money(total)}</strong><span>Customer dues</span></div><div><span class="eyebrow">TODAY’S NEXT STEP</span><p>${overdue > 0 ? `${money(overdue)} of customer credit is past its due date. Review your khata before drafting reminders.` : "Keep your customer dues, payments, and supplier plans in one place."}</p></div><button id="open-khata">Open customer khata</button>`;
  $("#open-khata").onclick = () => view("khata");
  $("#khata-summary").innerHTML =
    `<div><small>Outstanding dues</small><strong>${money(total)}</strong></div><div><small>Past due</small><strong>${money(overdue)}</strong></div><div><small>Customers with a balance</small><strong>${balances.filter((c) => c.balance > 0).length}</strong></div>`;
  const query = $("#khata-search").value.toLocaleLowerCase();
  $("#customer-list").innerHTML =
    balances
      .filter((c) => c.name.toLocaleLowerCase().includes(query))
      .map((c) => {
        const index = balances.indexOf(c);
        return `<article class="customer-row"><div><strong>${esc(c.name)}</strong><p>${c.overdue > 0 ? money(c.overdue) + " past due" : "No overdue balance"}</p></div><div class="customer-amount">${money(c.balance)}<div class="customer-actions"><button data-settle="${index}" ${c.balance <= 0 ? "disabled" : ""}>Record repayment</button><button data-remind="${index}" ${c.balance <= 0 ? "disabled" : ""}>Copy reminder</button></div></div></article>`;
      })
      .join("") ||
    '<p class="empty-note">No matching customers. Add a credit entry to start a khata.</p>';
  $("#customer-names").innerHTML = balances
    .map((c) => `<option value="${esc(c.name)}"></option>`)
    .join("");
  $("#khata-rows").innerHTML =
    [...(workspace.khata || [])]
      .reverse()
      .map(
        (r) =>
          `<tr><td>${esc(r.date)}</td><td>${esc(r.customer)}</td><td>${r.kind === "credit" ? "Udhaar / credit" : "Jama / repayment"}</td><td>${money(r.amount)}</td><td>${esc(r.note)}</td></tr>`,
      )
      .join("") || '<tr><td colspan="5">No khata entries yet.</td></tr>';
  document.querySelectorAll("[data-settle]").forEach(
    (b) =>
      (b.onclick = () => {
        const c = balances[+b.dataset.settle],
          form = $("#khata-form");
        form.elements.customer.value = c.name;
        form.elements.kind.value = "repayment";
        form.elements.amount.value = c.balance.toFixed(2);
        form.elements.note.value = "Khata repayment";
        khataFields();
        form.elements.amount.focus();
      }),
  );
  document.querySelectorAll("[data-remind]").forEach(
    (b) =>
      (b.onclick = () => {
        const c = balances[+b.dataset.remind];
        copyText(
          `Namaste ${c.name}, a friendly reminder from ${workspace.shop}: our records show ${money(c.balance)} outstanding on your khata. Please contact us if you have already paid or if anything needs correcting. Thank you for shopping with us.`,
        );
      }),
  );
  const oldSupplier = $("#order-supplier").value;
  $("#order-supplier").innerHTML =
    '<option value="">Choose a supplier</option>' +
    (workspace.suppliers || [])
      .map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`)
      .join("");
  $("#order-supplier").value = oldSupplier;
  $("#supplier-list").innerHTML = (workspace.suppliers || [])
    .map(
      (s) =>
        `<div class="supplier-row"><strong>${esc(s.name)}</strong><span>${esc(s.category || "Supplier")} ${s.phone ? "· +91 " + esc(s.phone) : ""}</span></div>`,
    )
    .join("");
  renderRestock(stockStatuses);
  renderDaybook();
}
function khataFields() {
  const repayment = $("#khata-kind").value === "repayment";
  $("#khata-method-label").hidden = !repayment;
  $("#khata-due-label").hidden = repayment;
}
$("#khata-kind").onchange = khataFields;
$("#khata-search").oninput = renderIndia;
$("#khata-form").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.target.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  $("#khata-error").textContent = "";
  try {
    await api("/api/khata", Object.fromEntries(new FormData(e.target)));
    e.target.reset();
    khataFields();
    await refreshIndia();
    toast("Khata entry saved. Repayments are included in Money & payments.");
  } catch (err) {
    $("#khata-error").textContent = err.message;
  } finally {
    button.disabled = false;
  }
};
$("#supplier-form").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.target.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  $("#supplier-error").textContent = "";
  try {
    await api("/api/suppliers", Object.fromEntries(new FormData(e.target)));
    e.target.reset();
    await refreshIndia();
    toast("Supplier saved");
  } catch (err) {
    $("#supplier-error").textContent = err.message;
  } finally {
    button.disabled = false;
  }
};
function renderRestock(stockStatuses = new Map()) {
  const days = Math.min(90, Math.max(1, +$("#coverage").value || 7));
  $("#restock-rows").innerHTML =
    items
      .map((p) => {
        const expired = (stockStatuses.get(p.id) || status(p))[0] === "Expired";
        const units = Math.max(
          0,
          Math.ceil(p.daily * days) - (expired ? 0 : p.qty),
        );
        return `<tr><td><input type="checkbox" data-order="${p.id}" aria-label="Include ${esc(p.name)}" ${units ? "checked" : ""}></td><td>${esc(p.name)}</td><td>${p.qty}${expired ? " (expired; excluded)" : ""}</td><td>${p.daily ? ((expired ? 0 : p.qty) / p.daily).toFixed(1) : "No sales estimate"}</td><td><input type="number" min="1" max="1000000" step="1" value="${Math.max(1, units)}" data-units="${p.id}" aria-label="Order units for ${esc(p.name)}"></td><td>${money(units * p.cost)} suggested</td></tr>`;
      })
      .join("") ||
    '<tr><td colspan="6">Add inventory to build your reorder list.</td></tr>';
}
$("#coverage").oninput = renderRestock;
$("#draft-order").onclick = () => {
  const supplier = (workspace.suppliers || []).find(
    (s) => s.id === $("#order-supplier").value,
  );
  if (!supplier) return toast("Add or select a supplier first");
  const selected = [...document.querySelectorAll("[data-order]:checked")];
  if (!selected.length) return toast("Select at least one product");
  let total = 0;
  const lines = [];
  for (const check of selected) {
    const p = items.find((p) => p.id === +check.dataset.order),
      qty = +document.querySelector(`[data-units="${p.id}"]`).value;
    if (!Number.isInteger(qty) || qty < 1 || qty > 1000000)
      return toast("Enter whole order quantities between 1 and 10,00,000");
    total += qty * p.cost;
    lines.push(
      `${p.name}: ${qty} units (last recorded cost ${money(p.cost)}/unit)`,
    );
  }
  $("#order-message").value =
    `Namaste ${supplier.name},\nPlease confirm availability and your current prices for ${workspace.shop}:\n\n${lines.join("\n")}\n\nEstimated total at recorded costs: ${money(total)}.\nDelivery area: ${workspace.area || "To be confirmed"}.\nPlease confirm final prices, delivery charges, and delivery date before we place the order. Thank you.`;
};
$("#copy-order").onclick = () => copyText($("#order-message").value);
$("#daybook-date").value = indiaDay();
$("#daybook-date").onchange = renderDaybook;
function renderDaybook() {
  const day = $("#daybook-date").value || indiaDay();
  const totals = summarizeLedgerByMethod(workspace.ledger || [], day);
  $("#method-summary").innerHTML = [
    "cash",
    "upi",
    "card",
    "bank",
    "unspecified",
  ]
    .map((method) => {
      const bucket = totals.get(method);
      if (method === "unspecified" && !bucket) return "";
      const { incoming = 0, outgoing = 0 } = bucket || {};
      return `<div><strong>${method === "upi" ? "UPI" : method[0].toUpperCase() + method.slice(1)}</strong><span>${money(incoming)} in</span><small>${money(outgoing)} out</small></div>`;
    })
    .join("");
}
$("#daybook-export").onclick = () => {
  const day = $("#daybook-date").value;
  if (!day) return toast("Choose a date");
  const rows = (workspace.ledger || []).filter((r) => r.date === day);
  if (!rows.length) return toast("No recorded entries for this date");
  download(
    "date,type,method,description,amount\n" +
      rows
        .map((r) =>
          [r.date, r.kind, r.method || "unspecified", r.note, r.amount]
            .map(
              (v) =>
                '"' +
                String(v)
                  .replace(/^[=+@-]/, "'")
                  .replaceAll('"', '""') +
                '"',
            )
            .join(","),
        )
        .join("\n"),
    `shopsense-hisaab-${day}.csv`,
    "text/csv",
  );
};

function renderCampaigns() {
  if (!$("#campaigns")) return;
  const contacts = workspace.contacts || [],
    campaigns = workspace.campaigns || [];
  $("#contact-list").innerHTML =
    contacts
      .map(
        (c) =>
          `<div class="supplier-row"><strong>${esc(c.name)}</strong><span>${esc(c.email)} · ${c.demo ? "Demo only · no email consent" : c.opted_in ? "Opted in" : "Opted out"}${c.opted_in ? ` · <button type="button" data-campaign-optout="${esc(c.id)}">Opt out</button>` : ""}</span></div>`,
      )
      .join("") ||
    '<p class="empty-note">No contacts yet. Add customers who agreed to receive offers.</p>';
  $("#recipient-list").innerHTML =
    '<button type="button" id="select-all-recipients">Select all opted-in</button><span class="recipient-count">' +
      contacts.filter((c) => c.opted_in).length +
      " opted-in</span>" +
      contacts
        .map(
          (c) =>
            `<label class="recipient-option"><input type="checkbox" value="${esc(c.id)}" ${c.opted_in ? "checked" : ""}${c.opted_in ? "" : "disabled"}><span>${esc(c.name)} <small>${esc(c.email)}${c.demo ? " · demo only, email disabled" : ""}</small></span></label>`,
        )
        .join("") ||
    "<p>Add an opted-in customer before preparing a campaign.</p>";
  document.querySelectorAll("[data-campaign-optout]").forEach(
    (b) =>
      (b.onclick = async () => {
        try {
          await api("/api/contact-preference", {
            id: b.dataset.campaignOptout,
            opted_in: false,
          });
          await refreshIndia();
          toast("Customer opted out of future campaigns");
        } catch (e) {
          toast(e.message);
        }
      }),
  );
  const all = $("#select-all-recipients");
  if (all)
    all.onclick = () =>
      document
        .querySelectorAll("#recipient-list input:not(:disabled)")
        .forEach((x) => (x.checked = true));
  $("#campaign-list").innerHTML =
    campaigns
      .map(
        (c) =>
          `<div class="supplier-row"><strong>${esc(c.subject)}</strong><span>${esc(c.item)} · ${esc(c.date)} · ${c.sent} sent · ${c.failed} failed</span></div>`,
      )
      .join("") || "<p>No campaigns sent yet.</p>";
  $("#sale-product").innerHTML = items
    .filter((p) => p.qty > 0)
    .map(
      (p) =>
        `<option value="${p.id}">${esc(p.name)} · ${p.qty} available · ${money(p.price)}</option>`,
    )
    .join("");
  $("#campaign-product").innerHTML = items
    .map(
      (p) =>
        `<option value="${p.id}">${esc(p.name)} · ${money(p.price)}</option>`,
    )
    .join("");
}
function updateCampaignPreview() {
  const product = items.find((p) => p.id === +$("#campaign-product").value),
    old = +$("#old-price").value,
    next = +$("#new-price").value;
  $("#preview-shop").textContent = workspace.shop || "Your shop";
  $("#preview-area").textContent = workspace.area || "Your neighbourhood";
  const logo = $("#campaign-preview-logo");
  logo.hidden = !workspace.logo_data;
  if (workspace.logo_data) logo.src = workspace.logo_data;
  $("#preview-product").textContent = product
    ? product.name
    : "Choose a product";
  $("#preview-price").hidden = !(product && old > 0 && next > 0 && next < old);
  if (!$("#preview-price").hidden) {
    $("#preview-was").textContent = money(old);
    $("#preview-now").textContent = money(next);
    $("#preview-saving").textContent =
      `SAVE ${Math.round(((old - next) / old) * 100)}%`;
  }
  if (product && old > 0 && next > 0) {
    $("#campaign-subject").value =
      `Price drop: ${product.name} is now ${money(next)}`;
    $("#campaign-body").value =
      `Namaste! Good news from ${workspace.shop}.\n\nDrop by ${workspace.shop}${workspace.area ? ", " + workspace.area : ""} and ask us about ${product.name}. Availability depends on stock at the shop.`;
  }
  $("#preview-subject").textContent =
    $("#campaign-subject").value || "Your subject will appear here";
  $("#preview-body").textContent =
    $("#campaign-body").value || "Your message preview will appear here.";
}
$("#campaign-product").onchange = updateCampaignPreview;
$("#old-price").oninput = updateCampaignPreview;
$("#new-price").oninput = updateCampaignPreview;
$("#campaign-subject").oninput = () =>
  ($("#preview-subject").textContent =
    $("#campaign-subject").value || "Your subject will appear here");
$("#campaign-body").oninput = () =>
  ($("#preview-body").textContent =
    $("#campaign-body").value || "Your message preview will appear here.");
updateCampaignPreview();
$("#contact-form").onsubmit = async (e) => {
  e.preventDefault();
  if (!e.target.elements.consent.checked) return;
  const b = e.target.querySelector("button");
  b.disabled = true;
  try {
    const data = Object.fromEntries(new FormData(e.target));
    data.consent = e.target.elements.consent.checked;
    await api("/api/contacts", data);
    e.target.reset();
    await refreshIndia();
    toast("Opted-in customer added");
  } catch (err) {
    $("#contact-error").textContent = err.message;
  } finally {
    b.disabled = false;
  }
};
let pendingCampaign = null;
$("#campaign-form").onsubmit = (e) => {
  e.preventDefault();
  const recipients = [
    ...document.querySelectorAll("#recipient-list input:checked"),
  ].map((x) => x.value);
  if (!recipients.length) {
    $("#campaign-error").textContent = "Select at least one opted-in customer.";
    return;
  }
  const item = items.find((p) => p.id === +$("#campaign-product").value);
  if (!item) {
    $("#campaign-error").textContent = "Add a product first.";
    return;
  }
  if (+$("#new-price").value >= +$("#old-price").value) {
    $("#campaign-error").textContent =
      "For a price-drop email, the new price must be below the previous price.";
    return;
  }
  pendingCampaign = {
    item_id: item.id,
    old_price: +$("#old-price").value,
    new_price: +$("#new-price").value,
    subject: $("#campaign-subject").value.trim(),
    body: $("#campaign-body").value.trim(),
    contact_ids: recipients,
  };
  $("#send-confirm-copy").textContent =
    `“${pendingCampaign.subject}” will go to ${recipients.length} selected customer${recipients.length === 1 ? "" : "s"}.`;
  $("#send-confirm").showModal();
};
$("#cancel-send").onclick = () => $("#send-confirm").close();
$("#confirm-send").onclick = async () => {
  if (!pendingCampaign) return;
  const b = $("#confirm-send");
  b.disabled = true;
  try {
    const result = await api("/api/campaign", pendingCampaign);
    $("#send-confirm").close();
    pendingCampaign = null;
    await refreshIndia();
    toast(
      `${result.campaign.sent} emails sent${result.campaign.failed ? `, ${result.campaign.failed} failed` : ""}`,
    );
  } catch (err) {
    $("#send-confirm").close();
    $("#campaign-error").textContent = err.message;
    toast(err.message);
  } finally {
    b.disabled = false;
  }
};

function openSale(itemId) {
  $("#sale-product").value = String(
    itemId || items.find((p) => p.qty > 0)?.id || "",
  );
  $("#sale-form").elements.qty.value = "1";
  $("#sale-error").textContent = "";
  $("#sale-dialog").showModal();
  updateSaleTotal();
}
function updateSaleTotal() {
  const p = items.find((x) => x.id === +$("#sale-product").value);
  $("#sale-total").textContent = p
    ? `Total: ${money(p.price * (+$("#sale-form").elements.qty.value || 0))}`
    : "";
}
$("#new-sale").onclick = () => openSale();
$("#sale-cancel").onclick = () => $("#sale-dialog").close();
$("#sale-product").onchange = updateSaleTotal;
$("#sale-form").elements.qty.oninput = updateSaleTotal;
$("#sale-form").onsubmit = async (e) => {
  e.preventDefault();
  const b = e.target.querySelector("button");
  b.disabled = true;
  try {
    await api("/api/sale", {
      customer: e.target.elements.customer.value.trim(),
      item_id: +e.target.elements.item_id.value,
      qty: +e.target.elements.qty.value,
      method: e.target.elements.method.value,
    });
    e.target.reset();
    $("#sale-dialog").close();
    await refreshIndia();
    view("sales");
    toast("Sale recorded with customer purchase history");
  } catch (err) {
    $("#sale-error").textContent = err.message;
  } finally {
    b.disabled = false;
  }
};
$("#sales-search").oninput = () => renderSalesRows();
function renderSales() {
  const rows = workspace.sales || [];
  const customers = new Set(rows.map((r) => r.customer.toLowerCase()));
  $("#sales-summary").innerHTML =
    `<div><small>Sales recorded</small><strong>${rows.length}</strong></div><div><small>Customers</small><strong>${customers.size}</strong></div><div><small>Recorded sales total</small><strong>${money(rows.reduce((n, r) => n + r.total, 0))}</strong></div>`;
  renderSalesRows(rows);
  $("#sale-customers").innerHTML = [
    ...new Set([
      ...(workspace.contacts || []).map((c) => c.name),
      ...(workspace.khata || []).map((k) => k.customer),
      ...rows.map((r) => r.customer),
    ]),
  ]
    .map((x) => `<option value="${esc(x)}"></option>`)
    .join("");
}
function renderSalesRows(rows = workspace.sales || []) {
  const query = $("#sales-search").value.toLocaleLowerCase();
  const filtered = rows.filter(
    (row) =>
      row.customer.toLocaleLowerCase().includes(query) ||
      row.product.toLocaleLowerCase().includes(query),
  );
  $("#sales-rows").innerHTML =
    filtered
      .map(
        (row) =>
          `<tr><td>${esc(row.date)}</td><td><strong>${esc(row.customer)}</strong></td><td>${esc(row.product)}</td><td>${row.qty}</td><td>${money(row.total)}</td><td>${esc(row.method)}</td></tr>`,
      )
      .join("") ||
    '<tr><td colspan="6">No matching purchase history yet. Record a sale to start a customer book.</td></tr>';
}
